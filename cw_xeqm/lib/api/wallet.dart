import 'dart:async';
import 'dart:ffi';
import 'dart:isolate';
import 'dart:math';

import 'package:cw_core/utils/print_verbose.dart';
import 'package:cw_xeqm/api/account_list.dart';
import 'package:cw_xeqm/api/exceptions/setup_wallet_exception.dart';
import 'package:cw_xeqm/api/xeqm_bindings.dart' as xeqm;
import 'package:mutex/mutex.dart';

/// Funds become spendable after this many confirmations
/// (xeqm-core cryptonote_config.h DEFAULT_TX_SPENDABLE_AGE, used by consensus).
const xeqmSpendableAge = 6;

/// XEQM targets 1-minute blocks (DIFFICULTY_TARGET_V2 = 60).
const xeqmBlocksPerDay = 1440;

int getSyncingHeight() => xeqm.Wallet_blockChainHeight(wptr!);

/// True while the wallet's background refresh holds the wallet lock. Never blocks.
///
/// XEQM's (Oxen) WalletImpl takes the refresh lock (m_refreshMutex2) in almost every call,
/// including blockChainHeight/balance/history, and the refresh thread holds it for a whole
/// refresh pass incl. daemon RPCs. A wallet call from the UI isolate during a refresh blocks
/// the UI thread ("app not responding"). Check this first and skip non-urgent work.
bool isRefreshingNow() {
  if (wptr == null) return false;
  return xeqm.Wallet_isRefreshing(wptr!, maxWaitMs: 0);
}

bool isNeededToRefresh() {
  final ret = xeqm.cw_WalletListener_isNeedToRefresh(getWlptr());
  xeqm.cw_WalletListener_resetNeedToRefresh(getWlptr());
  return ret;
}

bool isNewTransactionExist() {
  final ret = xeqm.cw_WalletListener_isNewTransactionExist(getWlptr());
  xeqm.cw_WalletListener_resetIsNewTransactionExist(getWlptr());
  return ret;
}

String getFilename() => xeqm.Wallet_filename(wptr!);

/// The 25-word seed. A seed entered on restore is kept in the wallet cache
/// ("cakewallet.seed"), so it can be shown exactly as entered.
String getSeed() {
  final cached = xeqm.Wallet_getCacheAttribute(wptr!, key: "cakewallet.seed");
  if (cached.isNotEmpty) return cached;
  final seed = xeqm.Wallet_seed(wptr!);
  // Wallet_status is sticky: it can still hold an error from an earlier, unrelated call (such
  // as "no tx keys found for this txid" from a received transaction's key lookup). Never put
  // that in front of a valid seed, or the Recovery Phrase page shows extra words.
  if (seed.isNotEmpty) return seed;
  return xeqm.Wallet_status(wptr!) != 0 ? xeqm.Wallet_errorString(wptr!) : seed;
}

String getSeedLanguage() => xeqm.Wallet_getSeedLanguage(wptr!);

String getPassphrase() => xeqm.Wallet_getCacheAttribute(wptr!, key: "cakewallet.passphrase");

Map<int, Map<int, Map<int, String>>> addressCache = {};

String getAddress({int accountIndex = 0, int addressIndex = 1}) {
  while (xeqm.Wallet_numSubaddresses(wptr!, accountIndex: accountIndex) - 1 < addressIndex) {
    printV("adding subaddress");
    xeqm.Wallet_addSubaddress(wptr!, accountIndex: accountIndex, label: '');
  }
  addressCache[wptr!.address] ??= {};
  addressCache[wptr!.address]![accountIndex] ??= {};
  addressCache[wptr!.address]![accountIndex]![addressIndex] ??=
      xeqm.Wallet_address(wptr!, accountIndex: accountIndex, addressIndex: addressIndex);
  return addressCache[wptr!.address]![accountIndex]![addressIndex]!;
}

int getFullBalance({int accountIndex = 0}) {
  if (wptr == null) return 0;
  return xeqm.Wallet_balance(wptr!, accountIndex: accountIndex);
}

int getUnlockedBalance({int accountIndex = 0}) {
  if (wptr == null) return 0;
  return xeqm.Wallet_unlockedBalance(wptr!, accountIndex: accountIndex);
}

/// Balances of every account, read in a background isolate.
///
/// Why off the UI isolate: Wallet_balance / Wallet_unlockedBalance take the wallet lock, and the
/// engine holds that lock during daemon RPCs (a sync pass's connection check, a fee estimate).
/// With a node that accepts connections but never answers, those RPCs wait for their timeout
/// and a balance read on the UI isolate froze the whole app (reproduced 2026-12-01 with
/// test/integration/lib/mock_node.py in silent mode). Here the isolate waits instead.
///
/// Returns [accountCount, full0, unlocked0, full1, unlocked1, ...] (atomic units), or null if no
/// wallet is open. Concurrent callers share one read.
Future<List<int>?> getBalanceSnapshot() {
  if (wptr == null) return Future.value(null);
  final inFlight = _balanceSnapshotInFlight;
  if (inFlight != null) return inFlight;
  final addr = wptr!.address;
  final f = Isolate.run(() {
    final w = Pointer<Void>.fromAddress(addr);
    final n = xeqm.Wallet_numSubaddressAccounts(w);
    final out = <int>[n];
    for (var i = 0; i < n; i++) {
      out.add(xeqm.Wallet_balance(w, accountIndex: i));
      out.add(xeqm.Wallet_unlockedBalance(w, accountIndex: i));
    }
    return out;
  }).then<List<int>?>((v) => v).catchError((Object e) {
    printV('xeqm: balance snapshot failed: $e');
    return null;
  }).whenComplete(() => _balanceSnapshotInFlight = null);
  _balanceSnapshotInFlight = f;
  return f;
}

Future<List<int>?>? _balanceSnapshotInFlight;

/// True while something holds the wallet lock (a sync pass, a fee estimate, a store...). A
/// lock-taking wallet call made now on the UI isolate would wait for it, freezing the app, so
/// automatic UI-isolate work checks this first and skips a round instead. Non-blocking.
bool isWalletBusy() => isRefreshingNow();

int getCurrentHeight() {
  if (wptr == null) return 0;
  return xeqm.Wallet_blockChainHeight(wptr!);
}

int cachedNodeHeight = 0;
Future<int>? _nodeHeightInFlight;

/// Fetches the daemon height off the UI isolate. Concurrent callers share one request.
Future<int> refreshNodeHeight() {
  if (wptr == null) return Future.value(0);
  final inFlight = _nodeHeightInFlight;
  if (inFlight != null) return inFlight;
  final wptrAddress = wptr!.address;
  final f = Isolate.run(() => xeqm.Wallet_daemonBlockChainHeight(Pointer.fromAddress(wptrAddress)))
      .then((h) {
    cachedNodeHeight = h;
    return h;
  }).catchError((Object _) {
    // A failed request means no node height, not the previous node's one.
    cachedNodeHeight = 0;
    return 0;
  }).whenComplete(() => _nodeHeightInFlight = null);
  _nodeHeightInFlight = f;
  return f;
}

/// Forget the daemon height, e.g. when switching nodes: the old node's height says nothing
/// about the new one.
void resetNodeHeight() => cachedNodeHeight = 0;

/// Last known daemon height without waiting (may be stale or 0); also starts a refresh.
int getNodeHeightSync() {
  if (wptr == null) return 0;
  unawaited(refreshNodeHeight());
  return cachedNodeHeight;
}

bool isConnectedSync() {
  if (wptr == null) return false;
  return xeqm.Wallet_connected(wptr!) == 1; // 0 disconnected, 1 connected, 2 wrong version
}

/// Points the wallet at an XEQM daemon RPC endpoint (host:port; public nodes use 9232).
/// XEQM's wallet API has no SOCKS proxy support, so Tor is not available for XEQM.
Future<bool> setupNodeSync(
    {required String address, String? login, String? password, bool useSSL = false}) async {
  printV("xeqm setupNode: $address ssl=$useSSL");
  final addr = wptr!.address;
  final ok = await Isolate.run(() {
    return xeqm.Wallet_init(Pointer.fromAddress(addr),
        daemonAddress: address,
        upperTransactionSizeLimit: 0,
        daemonUsername: login ?? '',
        daemonPassword: password ?? '',
        useSsl: useSSL);
  });

  final status = xeqm.Wallet_status(wptr!);
  if (!ok || status != 0) {
    final error = xeqm.Wallet_errorString(wptr!);
    printV("xeqm setupNode error: $error");
    throw SetupWalletException(message: error);
  }
  return true;
}

void startRefreshSync() => xeqm.Wallet_startRefresh(wptr!);

void setRefreshFromBlockHeight({required int height}) =>
    xeqm.Wallet_setRefreshFromBlockHeight(wptr!, height: height);

void setRecoveringFromSeed({required bool isRecovery}) =>
    xeqm.Wallet_setRecoveringFromSeed(wptr!, recovering: isRecovery);

final storeMutex = Mutex();

int lastStorePointer = 0;
int lastStoreHeight = 0;

Future<void> storeSync() async {
  final addr = wptr!.address;
  // Both calls run off the UI isolate: blockChainHeight takes the wallet lock (see isRefreshingNow).
  // (no records here: cw_xeqm's SDK constraint predates Dart 3)
  final info = await Isolate.run(() {
    final w = Pointer<Void>.fromAddress(addr);
    return <int>[xeqm.Wallet_synchronized(w) ? 1 : 0, xeqm.Wallet_blockChainHeight(w)];
  });
  final synchronized = info[0] == 1;
  final height = info[1];
  // While catching up on a long sync, only store every 5000 blocks.
  if (lastStorePointer == addr && lastStoreHeight + 5000 > height && !synchronized) {
    return;
  }
  lastStorePointer = addr;
  lastStoreHeight = height;
  await storeMutex.acquire();
  try {
    await Isolate.run(() {
      xeqm.Wallet_store(Pointer.fromAddress(addr), path: '');
    });
  } finally {
    storeMutex.release();
  }
}

/// Rewrites the wallet's keys file by setting the (same) password, off the UI isolate.
/// Needed to persist the refresh-from height: it lives in the keys file ("refresh_height"),
/// which a normal store() does not rewrite, so a rescan height would revert on next open.
Future<void> persistKeysFile(String password) async {
  if (wptr == null) return;
  final addr = wptr!.address;
  await Isolate.run(() => xeqm.Wallet_setPassword(Pointer.fromAddress(addr), password: password));
}

void setPasswordSync(String password) {
  xeqm.Wallet_setPassword(wptr!, password: password);

  final status = xeqm.Wallet_status(wptr!);
  if (status != 0) {
    throw Exception(xeqm.Wallet_errorString(wptr!));
  }
}

void closeCurrentWallet() => xeqm.Wallet_pauseRefresh(wptr!);

String getSecretViewKey() => xeqm.Wallet_secretViewKey(wptr!);

String getPublicViewKey() => xeqm.Wallet_publicViewKey(wptr!);

String getSecretSpendKey() => xeqm.Wallet_secretSpendKey(wptr!);

String getPublicSpendKey() => xeqm.Wallet_publicSpendKey(wptr!);

class SyncListener {
  SyncListener(this.onNewBlock, this.onNewTransaction, {this.onLostConnection})
      : _cachedBlockchainHeight = 0,
        _lastKnownBlockHeight = 0,
        _initialSyncHeight = 0;

  void Function(int, int, double) onNewBlock;
  void Function() onNewTransaction;

  /// Called once when the node has given no height for [lostAfter]; sync resumes (and
  /// onNewBlock fires again) as soon as the node answers. cw_monero has no such signal, so a
  /// dead node there keeps showing the last state; XEQM's sync panel shows OFFLINE instead.
  void Function()? onLostConnection;
  static const Duration lostAfter = Duration(seconds: 15);
  static const int _probeEveryTicks = 4; // about every 5 s
  DateTime _lastNodeAnswer = DateTime.now();
  bool _lost = false;
  int _ticksSinceProbe = 0;

  /// Asks the node for its height (off the UI isolate) and records whether it answered.
  void _probeNode() {
    unawaited(refreshNodeHeight().then((h) {
      if (h > 0) {
        _lastNodeAnswer = DateTime.now();
        _lost = false;
        if (h > _cachedBlockchainHeight) _cachedBlockchainHeight = h;
      }
    }));
  }

  /// True (and reports it once) when the node has not answered for [lostAfter].
  bool _nodeIsLost() {
    if (DateTime.now().difference(_lastNodeAnswer) < lostAfter) return false;
    _cachedBlockchainHeight = 0; // no stale heights while the node is gone
    if (!_lost) {
      _lost = true;
      printV("xeqm: node gave no height for ${lostAfter.inSeconds}s: lost connection");
      onLostConnection?.call();
    }
    return true;
  }

  /// After a node switch: drop the old node's height and give the new node a fresh
  /// [lostAfter] to answer.
  void resetNode() {
    _cachedBlockchainHeight = 0;
    _lastKnownNodeHeight = 0;
    _ticksSinceEmit = 0;
    _lastNodeAnswer = DateTime.now();
    _lost = false;
    _ticksSinceProbe = _probeEveryTicks; // probe on the next tick
  }

  Timer? _updateSyncInfoTimer;
  int _cachedBlockchainHeight;
  int _lastKnownBlockHeight;
  int _initialSyncHeight;
  int _lastKnownNodeHeight = 0;
  int _ticksSinceEmit = 0;
  static const int _heartbeatTicks = 5;

  Future<int> getNodeHeightOrUpdate(int baseHeight) async {
    if (_cachedBlockchainHeight < baseHeight || _cachedBlockchainHeight == 0) {
      _cachedBlockchainHeight = await getNodeHeight();
    }

    return _cachedBlockchainHeight;
  }

  void start() {
    _cachedBlockchainHeight = 0;
    _lastKnownBlockHeight = 0;
    _lastKnownNodeHeight = 0;
    _ticksSinceEmit = 0;
    _initialSyncHeight = 0;
    _lastNodeAnswer = DateTime.now();
    _lost = false;
    _ticksSinceProbe = _probeEveryTicks;
    _updateSyncInfoTimer ??= Timer.periodic(Duration(milliseconds: 1200), (_) async {
      // Node health: probe every few ticks, whatever the sync state. Without this the
      // cached height of a node that has gone away (or of the previous node) is reused forever.
      if (++_ticksSinceProbe >= _probeEveryTicks) {
        _ticksSinceProbe = 0;
        _probeNode();
      }
      if (_nodeIsLost()) return;

      // Don't touch the wallet from the UI isolate while a refresh holds its lock;
      // the new-transaction flag stays set and is handled on a later tick.
      // A long catch-up is one refresh pass, so still report progress from lock-free values:
      // the listener's last newBlock height and the cached daemon height (refreshed in an isolate).
      if (isRefreshingNow()) {
        final listenerHeight = xeqm.cw_WalletListener_height(getWlptr());
        final nodeHeight = cachedNodeHeight;
        unawaited(refreshNodeHeight());
        final left = nodeHeight - listenerHeight;
        // Only while clearly still syncing: that branch of onNewBlock makes no wallet calls.
        if (listenerHeight > 0 && nodeHeight > 0 && left >= 100) {
          if (_initialSyncHeight <= 0) _initialSyncHeight = listenerHeight;
          final track = nodeHeight - _initialSyncHeight;
          final ptc = track <= 0 ? 0.0 : (listenerHeight - _initialSyncHeight) / track;
          onNewBlock.call(listenerHeight, left, ptc.clamp(0.0, 1.0));
        }
        return;
      }

      if (isNewTransactionExist()) {
        onNewTransaction();
      }

      var syncHeight = getSyncingHeight();

      if (syncHeight <= 0) {
        syncHeight = getCurrentHeight();
      }

      if (_initialSyncHeight <= 0) {
        _initialSyncHeight = syncHeight;
      }

      // Same guards as cw_monero's SyncListener:
      // - no node height yet (not connected / first fetch pending): retry next tick, and do
      //   NOT mark this wallet height as handled, or a synced wallet never reports;
      // - node height can trail the wallet by a block, so clamp with max();
      // - re-emit every few ticks even when nothing changed (heartbeat).
      final nodeHeight = await getNodeHeightOrUpdate(syncHeight);
      if (nodeHeight == 0) {
        return;
      }
      final bchHeight = max(nodeHeight, syncHeight);

      _ticksSinceEmit++;
      final nothingChanged =
          _lastKnownBlockHeight == syncHeight && _lastKnownNodeHeight == nodeHeight;
      if (nothingChanged && _ticksSinceEmit < _heartbeatTicks) {
        return;
      }
      _ticksSinceEmit = 0;

      _lastKnownBlockHeight = syncHeight;
      _lastKnownNodeHeight = nodeHeight;
      final track = bchHeight - _initialSyncHeight;
      final diff = track - (bchHeight - syncHeight);
      final ptc = diff <= 0 ? 0.0 : diff / track;
      final left = bchHeight - syncHeight;

      if (syncHeight < 0 || left < 0) {
        printV("xeqm: not calling onNewBlock: syncHeight: $syncHeight, left: $left");
        return;
      }

      // 1. Actual new height; 2. Blocks left to finish; 3. Progress in percents;
      onNewBlock.call(syncHeight, left, ptc);
    });
  }

  void stop() {
    _updateSyncInfoTimer?.cancel();
    _updateSyncInfoTimer = null;
  }
}

SyncListener setListeners(
        void Function(int, int, double) onNewBlock, void Function() onNewTransaction,
        {void Function()? onLostConnection}) =>
    SyncListener(onNewBlock, onNewTransaction, onLostConnection: onLostConnection);

Future<void> setupNode(
        {required String address, String? login, String? password, bool useSSL = false}) =>
    setupNodeSync(address: address, login: login, password: password, useSSL: useSSL);

void startRefresh() => startRefreshSync();

Future<void> store() => storeSync();

/// Wallet_connected takes the wallet lock and makes a daemon RPC, so run it off the UI isolate.
Future<bool> isConnected() async {
  if (wptr == null) return false;
  final addr = wptr!.address;
  return await Isolate.run(() => xeqm.Wallet_connected(Pointer.fromAddress(addr))) == 1;
}

/// Current daemon height. Waits for a fresh value: returning the stale cache here made the
/// sync listener compute a negative "blocks left" for a fully synced wallet and stall.
Future<int> getNodeHeight() => refreshNodeHeight();

void rescanBlockchainAsync() => xeqm.Wallet_rescanBlockchainAsync(wptr!);

String getSubaddressLabel(int accountIndex, int addressIndex) => xeqm.Wallet_getSubaddressLabel(
    wptr!,
    accountIndex: accountIndex,
    addressIndex: addressIndex);

/// Off the UI isolate: setTrustedDaemon takes the wallet lock (see getBalanceSnapshot).
Future<void> setTrustedDaemon(bool trusted) async {
  if (wptr == null) return;
  final addr = wptr!.address;
  await Isolate.run(() => xeqm.Wallet_setTrustedDaemon(Pointer.fromAddress(addr), trusted: trusted));
}

Future<bool> trustedDaemon() async => xeqm.Wallet_trustedDaemon(wptr!);

/// Signs with the wallet's primary spend key (XEQM's API has no per-address signing).
String signMessage(String message) => xeqm.Wallet_signMessage(wptr!, message: message);

bool verifyMessage(String message, String address, String signature) =>
    xeqm.Wallet_verifySignedMessage(wptr!,
        message: message, address: address, signature: signature);
