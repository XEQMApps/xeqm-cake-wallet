import 'dart:async';
import 'dart:ffi';
import 'dart:isolate';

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
  if (xeqm.Wallet_status(wptr!) != 0) {
    final err = xeqm.Wallet_errorString(wptr!);
    return seed.isNotEmpty ? "$err\n\n$seed" : err;
  }
  return seed;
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

int getCurrentHeight() {
  if (wptr == null) return 0;
  return xeqm.Wallet_blockChainHeight(wptr!);
}

int cachedNodeHeight = 0;
int getNodeHeightSync() {
  if (wptr == null) return 0;
  (() async {
    final wptrAddress = wptr!.address;
    cachedNodeHeight = await Isolate.run(() async {
      return xeqm.Wallet_daemonBlockChainHeight(Pointer.fromAddress(wptrAddress));
    });
  })();
  return cachedNodeHeight;
}

bool isConnectedSync() {
  if (wptr == null) return false;
  return xeqm.Wallet_connected(wptr!) == 1; // 0 disconnected, 1 connected, 2 wrong version
}

/// Points the wallet at an XEQM daemon RPC endpoint (host:port, default port 9231).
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
  final synchronized = await Isolate.run(() {
    return xeqm.Wallet_synchronized(Pointer.fromAddress(addr));
  });
  // While catching up on a long sync, only store every 5000 blocks.
  if (lastStorePointer == wptr!.address &&
      lastStoreHeight + 5000 > xeqm.Wallet_blockChainHeight(wptr!) &&
      !synchronized) {
    return;
  }
  lastStorePointer = wptr!.address;
  lastStoreHeight = xeqm.Wallet_blockChainHeight(wptr!);
  await storeMutex.acquire();
  try {
    await Isolate.run(() {
      xeqm.Wallet_store(Pointer.fromAddress(addr), path: '');
    });
  } finally {
    storeMutex.release();
  }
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
  SyncListener(this.onNewBlock, this.onNewTransaction)
      : _cachedBlockchainHeight = 0,
        _lastKnownBlockHeight = 0,
        _initialSyncHeight = 0;

  void Function(int, int, double) onNewBlock;
  void Function() onNewTransaction;

  Timer? _updateSyncInfoTimer;
  int _cachedBlockchainHeight;
  int _lastKnownBlockHeight;
  int _initialSyncHeight;

  Future<int> getNodeHeightOrUpdate(int baseHeight) async {
    if (_cachedBlockchainHeight < baseHeight || _cachedBlockchainHeight == 0) {
      _cachedBlockchainHeight = await getNodeHeight();
    }

    return _cachedBlockchainHeight;
  }

  void start() {
    _cachedBlockchainHeight = 0;
    _lastKnownBlockHeight = 0;
    _initialSyncHeight = 0;
    _updateSyncInfoTimer ??= Timer.periodic(Duration(milliseconds: 1200), (_) async {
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

      final bchHeight = await getNodeHeightOrUpdate(syncHeight);

      if (_lastKnownBlockHeight == syncHeight) {
        return;
      }

      _lastKnownBlockHeight = syncHeight;
      final track = bchHeight - _initialSyncHeight;
      final diff = track - (bchHeight - syncHeight);
      final ptc = diff <= 0 ? 0.0 : diff / track;
      final left = bchHeight - syncHeight;

      if (syncHeight < 0 || left < 0) {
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
        void Function(int, int, double) onNewBlock, void Function() onNewTransaction) =>
    SyncListener(onNewBlock, onNewTransaction);

Future<void> setupNode(
        {required String address, String? login, String? password, bool useSSL = false}) =>
    setupNodeSync(address: address, login: login, password: password, useSSL: useSSL);

void startRefresh() => startRefreshSync();

Future<void> store() => storeSync();

Future<bool> isConnected() async => isConnectedSync();

Future<int> getNodeHeight() async => getNodeHeightSync();

void rescanBlockchainAsync() => xeqm.Wallet_rescanBlockchainAsync(wptr!);

String getSubaddressLabel(int accountIndex, int addressIndex) => xeqm.Wallet_getSubaddressLabel(
    wptr!,
    accountIndex: accountIndex,
    addressIndex: addressIndex);

Future<void> setTrustedDaemon(bool trusted) async =>
    xeqm.Wallet_setTrustedDaemon(wptr!, trusted: trusted);

Future<bool> trustedDaemon() async => xeqm.Wallet_trustedDaemon(wptr!);

/// Signs with the wallet's primary spend key (XEQM's API has no per-address signing).
String signMessage(String message) => xeqm.Wallet_signMessage(wptr!, message: message);

bool verifyMessage(String message, String address, String signature) =>
    xeqm.Wallet_verifySignedMessage(wptr!,
        message: message, address: address, signature: signature);
