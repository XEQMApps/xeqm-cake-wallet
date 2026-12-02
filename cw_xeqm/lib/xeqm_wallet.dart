import 'dart:async';
import 'dart:ffi';
import 'dart:io';
import 'dart:isolate';

import 'package:cw_core/account.dart';
import 'package:cw_core/amount/money.dart';
import 'package:cw_core/crypto_currency.dart';
import 'package:cw_core/monero_transaction_priority.dart';
import 'package:cw_core/monero_wallet_keys.dart';
import 'package:cw_core/node.dart';
import 'package:cw_core/pathForWallet.dart';
import 'package:cw_core/pending_transaction.dart';
import 'package:cw_core/sync_status.dart';
import 'package:cw_core/transaction_direction.dart';
import 'package:cw_core/transaction_priority.dart';
import 'package:cw_core/utils/print_verbose.dart';
import 'package:cw_core/wallet_base.dart';
import 'package:cw_core/wallet_info.dart';
import 'package:cw_core/xeqm_amount_format.dart';
import 'package:cw_xeqm/api/account_list.dart';
import 'package:cw_xeqm/api/structs/pending_transaction.dart';
import 'package:cw_xeqm/api/transaction_history.dart' as transaction_history;
import 'package:cw_xeqm/api/wallet.dart' as xeqm_wallet;
import 'package:cw_xeqm/api/wallet_manager.dart';
import 'package:cw_xeqm/api/xeqm_bindings.dart' as xeqm;
import 'package:cw_xeqm/api/xeqm_output.dart';
import 'package:cw_core/output_info.dart';
import 'package:cw_xeqm/exceptions/xeqm_transaction_creation_exception.dart';
import 'package:cw_xeqm/pending_xeqm_transaction.dart';
import 'package:cw_xeqm/xeqm_service_fee.dart';
import 'package:cw_xeqm/xeqm_balance.dart';
import 'package:cw_xeqm/xeqm_transaction_creation_credentials.dart';
import 'package:cw_xeqm/xeqm_transaction_history.dart';
import 'package:cw_xeqm/xeqm_transaction_info.dart';
import 'package:cw_xeqm/xeqm_wallet_addresses.dart';
import 'package:cw_xeqm/xeqm_wallet_utils.dart';
import 'package:flutter/foundation.dart';
import 'package:mobx/mobx.dart';

part 'xeqm_wallet.g.dart';

// not sure if this should just be 0 but setting it higher feels safer / should catch more cases:
const MIN_RESTORE_HEIGHT = 1000;

class XeqmWallet = XeqmWalletBase with _$XeqmWallet;

abstract class XeqmWalletBase
    extends WalletBase<XeqmBalance, XeqmTransactionHistory, XeqmTransactionInfo> with Store {
  XeqmWalletBase(
      {required WalletInfo walletInfo,
      required DerivationInfo derivationInfo,
      required String password})
      // 0 until init() reads the balances in a background isolate (see _refreshBalances).
      : balance = ObservableMap<CryptoCurrency, XeqmBalance>.of({
          CryptoCurrency.xeqm: XeqmBalance(
            fullBalance: Money.fromInt(0, CryptoCurrency.xeqm),
            unlockedBalance: Money.fromInt(0, CryptoCurrency.xeqm),
          )
        }),
        _isTransactionUpdating = false,
        _hasSyncAfterStartup = false,
        _password = password,
        isEnabledAutoGenerateSubaddress = true,
        syncStatus = NotConnectedSyncStatus(),
        super(walletInfo, derivationInfo) {
    transactionHistory = XeqmTransactionHistory();
    walletAddresses = XeqmWalletAddresses(walletInfo, transactionHistory);

    _onAccountChangeReaction = reaction((_) => walletAddresses.account, (Account? account) {
      if (account == null) return;

      // The last snapshot's numbers for this account at once, then a fresh background read.
      final snap = _lastBalanceSnapshot;
      final known = snap != null && account.id < snap[0];
      balance = ObservableMap<CryptoCurrency, XeqmBalance>.of(<CryptoCurrency, XeqmBalance>{
        currency: XeqmBalance(
          fullBalance: Money.fromInt(known ? snap[1 + 2 * account.id] : 0, CryptoCurrency.xeqm),
          unlockedBalance:
              Money.fromInt(known ? snap[2 + 2 * account.id] : 0, CryptoCurrency.xeqm),
        )
      });
      _askForUpdateBalance();
      _updateSubAddress(isEnabledAutoGenerateSubaddress, account: account);
      _askForUpdateTransactionHistory();
    });

    reaction((_) => isEnabledAutoGenerateSubaddress, (bool enabled) {
      _updateSubAddress(enabled, account: walletAddresses.account);
    });

    _onTxHistoryChangeReaction = reaction((_) => transactionHistory, (__) {
      _updateSubAddress(isEnabledAutoGenerateSubaddress, account: walletAddresses.account);
    });
  }

  static const int _autoSaveInterval = 30;

  void Function(FlutterErrorDetails)? onError;

  @override
  late XeqmWalletAddresses walletAddresses;

  @override
  @observable
  bool isEnabledAutoGenerateSubaddress;

  @override
  @observable
  SyncStatus syncStatus;

  /// Height the wallet has scanned up to, and the daemon's chain height, as last seen
  /// by the sync listener. Shown in the home-screen sync status panel.
  @observable
  int walletHeight = 0;

  @observable
  int nodeHeight = 0;

  @override
  @observable
  ObservableMap<CryptoCurrency, XeqmBalance> balance;

  @override
  String get seed => xeqm_wallet.getSeed();

  String get password => _password;

  @override
  String get passphrase => xeqm_wallet.getPassphrase();

  String _password;

  @override
  bool get hasRescan => true;

  // XEQM's wallet API has no coin control (no Coins / unspent outputs interface).
  @override
  bool get hasCoinControl => false;

  @override
  bool get hasAccountsSupport => true;

  @override
  MoneroWalletKeys get keys => MoneroWalletKeys(
      primaryAddress: xeqm_wallet.getAddress(accountIndex: 0, addressIndex: 0),
      privateSpendKey: xeqm_wallet.getSecretSpendKey(),
      privateViewKey: xeqm_wallet.getSecretViewKey(),
      publicSpendKey: xeqm_wallet.getPublicSpendKey(),
      publicViewKey: xeqm_wallet.getPublicViewKey(),
      passphrase: xeqm_wallet.getPassphrase());

  int? get restoreHeight =>
      transactionHistory.transactions.values.firstOrNull?.height ??
      xeqm.Wallet_getRefreshFromBlockHeight(wptr!);

  xeqm_wallet.SyncListener? _listener;
  ReactionDisposer? _onAccountChangeReaction;
  ReactionDisposer? _onTxHistoryChangeReaction;
  bool _isTransactionUpdating;
  bool _hasSyncAfterStartup;
  Timer? _autoSaveTimer;

  /// Fee estimates from XEQM's own estimator, by priority raw value (0-4). Filled in the
  /// background (the native estimate may query the daemon), see [updateEstimatedFeesParams].
  final Map<int, int> _estimatedFees = {};

  Future<void> init() async {
    await walletAddresses.init();
    // Start at 0 and fill in from a background snapshot: reading balances here on the UI
    // isolate could wait on the wallet lock (see _refreshBalances). Login waits at most 3 s for
    // it; a busy wallet shows its balance as soon as the snapshot returns.
    balance = ObservableMap<CryptoCurrency, XeqmBalance>.of(<CryptoCurrency, XeqmBalance>{
      currency: XeqmBalance(
        fullBalance: Money.fromInt(0, CryptoCurrency.xeqm),
        unlockedBalance: Money.fromInt(0, CryptoCurrency.xeqm),
      )
    });
    await _refreshBalances().timeout(const Duration(seconds: 3), onTimeout: () {});
    _setListeners();
    await updateTransactions();

    if (walletInfo.isRecovery) {
      xeqm_wallet.setRecoveringFromSeed(isRecovery: walletInfo.isRecovery);

      if (xeqm_wallet.getCurrentHeight() <= 1) {
        xeqm_wallet.setRefreshFromBlockHeight(height: walletInfo.restoreHeight);
      }
    }

    _autoSaveTimer =
        Timer.periodic(Duration(seconds: _autoSaveInterval), (_) async => await save());
  }

  @override
  Future<void>? updateBalance() => null;

  @override
  Future<bool> checkNodeHealth() async {
    try {
      if (!await xeqm_wallet.isConnected()) return false;
      final nodeHeight = await xeqm_wallet.getNodeHeight();
      return nodeHeight > 0;
    } catch (e) {
      return false;
    }
  }

  @override
  Future<void> close({bool shouldCleanup = false}) async {
    _listener?.stop();
    _onAccountChangeReaction?.reaction.dispose();
    _onTxHistoryChangeReaction?.reaction.dispose();
    _autoSaveTimer?.cancel();
  }

  @override
  Future<void> connectToNode({required Node node}) async {
    // No Tor / SOCKS proxy for XEQM: its wallet API has no proxy support.
    try {
      syncStatus = ConnectingSyncStatus();
      // A new node starts unknown: drop the previous node's height, so the sync panel shows
      // CONNECTING... rather than the old node's numbers, and the new node gets a fresh
      // window to answer before it is reported as lost.
      nodeHeight = 0;
      xeqm_wallet.resetNodeHeight();
      _listener?.resetNode();
      await xeqm_wallet.setupNode(
          address: node.uri.toString(),
          login: node.login,
          password: node.password,
          useSSL: node.isSSL);

      await xeqm_wallet.setTrustedDaemon(node.trusted);
      syncStatus = ConnectedSyncStatus();
    } catch (e) {
      syncStatus = FailedSyncStatus();
      printV(e);
    }
  }

  @override
  Future<void> startSync() async {
    try {
      _assertInitialHeight();
    } catch (_) {
      // our restore height wasn't correct, so lets see if using the backup works:
      try {
        await resetXeqmCache(name);
        _assertInitialHeight();
      } catch (e) {
        // we still couldn't get a valid height from the backup?!:
        // try to use the date instead:
        try {
          _setHeightFromDate();
        } catch (_) {
          // we still couldn't get a valid sync height :/
        }
      }
    }

    _restoreHeightChecked = false;

    try {
      syncStatus = AttemptingSyncStatus();
      xeqm_wallet.startRefresh();
      _setListeners();
      _listener?.start();
      unawaited(updateEstimatedFeesParams(null));
    } catch (e) {
      syncStatus = FailedSyncStatus();
      printV(e);
      rethrow;
    }
  }

  @override
  Future<PendingTransaction> createTransaction(Object credentials) async {
    final _credentials = credentials as XeqmTransactionCreationCredentials;
    final outputs = _credentials.outputs;
    final hasMultiDestination = outputs.length > 1;
    // Read in a background isolate (takes the wallet lock; see _refreshBalances).
    final accountIndex = walletAddresses.account!.id;
    final snap = await xeqm_wallet.getBalanceSnapshot();
    if (snap == null || accountIndex >= snap[0]) {
      throw XeqmTransactionCreationException('Could not read the wallet balance. Try again.');
    }
    final unlockedBalance = snap[2 + 2 * accountIndex];

    PendingTransactionDescription pendingTransactionDescription;

    if (!(syncStatus is SyncedSyncStatus)) {
      throw XeqmTransactionCreationException('The wallet is not synced.');
    }

    // Optional XEQMApps tip (see xeqm_service_fee.dart): one extra output in the same tx.
    if (_credentials.includeTip) {
      return _createTransactionWithTip(_credentials, unlockedBalance);
    }

    if (hasMultiDestination) {
      if (outputs.any((item) => item.sendAll || item.cryptoAmount.amount <= BigInt.zero)) {
        throw XeqmTransactionCreationException('You do not have enough XEQM to send this amount.');
      }

      final totalAmount = outputs.fold(0, (acc, value) => acc + value.cryptoAmount.amount.toInt());
      if (unlockedBalance < totalAmount) {
        throw XeqmTransactionCreationException('You do not have enough XEQM to send this amount.');
      }

      final xeqmOutputs = outputs.map((output) {
        final outputAddress = output.isParsedAddress ? output.extractedAddress : output.address;
        return XeqmOutput(address: outputAddress!, amount: output.cryptoAmount.toString());
      }).toList();

      pendingTransactionDescription = await transaction_history.createTransactionMultDest(
          outputs: xeqmOutputs,
          priorityRaw: _credentials.priority.serialize(),
          accountIndex: walletAddresses.account!.id);
    } else {
      final output = outputs.first;
      final address = output.isParsedAddress ? output.extractedAddress : output.address;
      final amount = output.sendAll ? null : output.cryptoAmount.toString();
      final formattedAmount = output.sendAll ? null : output.cryptoAmount.amount.toInt();

      if ((formattedAmount != null && unlockedBalance < formattedAmount) ||
          (formattedAmount == null && unlockedBalance <= 0)) {
        final formattedBalance = xeqmAmountToString(amount: unlockedBalance);
        throw XeqmTransactionCreationException(
            'You do not have enough unlocked balance. Unlocked: $formattedBalance. Transaction amount: ${output.cryptoAmount}.');
      }

      pendingTransactionDescription = await transaction_history.createTransaction(
          address: address!,
          amount: amount,
          priorityRaw: _credentials.priority.serialize(),
          accountIndex: walletAddresses.account!.id);
    }

    return PendingXeqmTransaction(pendingTransactionDescription);
  }

  /// Builds the send with the XEQMApps tip as an extra output (always the multi-destination
  /// path). For "send all" the tip comes out of the amount: recipient gets
  /// unlocked - network fee - tip.
  Future<PendingTransaction> _createTransactionWithTip(
      XeqmTransactionCreationCredentials credentials, int unlockedBalance) async {
    final outputs = credentials.outputs;
    final priorityRaw = credentials.priority.serialize();
    final accountIndex = walletAddresses.account!.id;
    String addressOf(OutputInfo o) => (o.isParsedAddress ? o.extractedAddress : o.address)!;

    if (outputs.any((o) => o.sendAll)) {
      if (outputs.length > 1) {
        throw XeqmTransactionCreationException(
            'Send all can only be used with a single recipient.');
      }
      // wallet2's sweep goes to one address, but the tip needs a second output, so the amount
      // is worked out here. The fee depends on the transaction's size, not its amounts:
      // 1. build once with a safe margin (2x the estimate + 0.001) to learn the exact fee;
      // 2. rebuild spending exactly balance - fee: amount = largest fit, tip = the rest
      //    (see xeqmSendAllSplit), so nothing is left behind as change ("dust").
      // If the rebuild's fee differs, retry with that fee; failing that, send the first build
      // (which leaves about one fee as change) rather than fail.
      final waddr = wptr!.address;
      final estimatedFee = await Isolate.run(() => xeqm.Wallet_estimateTransactionFee(
          Pointer.fromAddress(waddr),
          priority: priorityRaw,
          recipients: 2));
      final reserve = estimatedFee * 2 + 1000000;
      final probeAmount = xeqmSendAllAmount(unlockedBalance - reserve);
      if (probeAmount == null) {
        throw XeqmTransactionCreationException(
            'You do not have enough unlocked balance to send.');
      }
      Future<PendingTransactionDescription> build(int amount, int tip) =>
          transaction_history.createTransactionMultDest(
              outputs: [
                XeqmOutput(address: addressOf(outputs.first), amount: xeqmAtomicToString(amount)),
                XeqmOutput(address: xeqmServiceFeeAddress, amount: xeqmAtomicToString(tip)),
              ],
              priorityRaw: priorityRaw,
              accountIndex: accountIndex);

      final probeTip = xeqmServiceFeeFor(probeAmount);
      final probe = await build(probeAmount, probeTip);
      var fee = probe.fee;
      for (var attempt = 0; attempt < 3; attempt++) {
        final split = xeqmSendAllSplit(unlockedBalance - fee);
        if (split == null) break;
        PendingTransactionDescription exact;
        try {
          exact = await build(split[0], split[1]);
        } catch (e) {
          printV('xeqm send-all: exact rebuild failed ($e); keeping the first build');
          break;
        }
        if (exact.fee == fee) {
          transaction_history.disposeTransaction(probe.pointerAddress);
          printV('xeqm send-all: exact split amount ${split[0]} tip ${split[1]} fee $fee');
          return PendingXeqmTransaction(exact, serviceFeeAtomic: split[1]);
        }
        // The rebuild costs a different fee (e.g. other inputs picked): try again with it.
        printV('xeqm send-all: fee changed $fee -> ${exact.fee}, retrying');
        fee = exact.fee;
        transaction_history.disposeTransaction(exact.pointerAddress);
      }
      printV('xeqm send-all: falling back to the margin build (leaves about one fee as change)');
      return PendingXeqmTransaction(probe, serviceFeeAtomic: probeTip);
    }

    if (outputs.any((o) => o.cryptoAmount.amount <= BigInt.zero)) {
      throw XeqmTransactionCreationException('You do not have enough XEQM to send this amount.');
    }
    final total = outputs.fold<int>(0, (acc, o) => acc + o.cryptoAmount.amount.toInt());
    final tip = xeqmServiceFeeFor(total);
    if (unlockedBalance < total + tip) {
      final formattedBalance = xeqmAmountToString(amount: unlockedBalance);
      throw XeqmTransactionCreationException(
          'You do not have enough unlocked balance. Unlocked: $formattedBalance. '
          'Amount ${xeqmAtomicToString(total)} + tip ${xeqmAtomicToString(tip)} XEQM.');
    }
    final description = await transaction_history.createTransactionMultDest(
        outputs: [
          ...outputs.map((o) => XeqmOutput(
              address: addressOf(o), amount: xeqmAtomicToString(o.cryptoAmount.amount.toInt()))),
          XeqmOutput(address: xeqmServiceFeeAddress, amount: xeqmAtomicToString(tip)),
        ],
        priorityRaw: priorityRaw,
        accountIndex: accountIndex);
    return PendingXeqmTransaction(description, serviceFeeAtomic: tip);
  }

  @override
  int calculateEstimatedFee(TransactionPriority priority, int? amount) {
    if (priority is MoneroTransactionPriority) {
      return _estimatedFees[priority.raw] ?? 0;
    }
    return 0;
  }

  @override
  Future<void> updateEstimatedFeesParams(TransactionPriority? priority) async {
    if (wptr == null) return;
    final waddr = wptr!.address;
    for (final p in MoneroTransactionPriority.all) {
      try {
        _estimatedFees[p.raw] = await Isolate.run(() => xeqm.Wallet_estimateTransactionFee(
            Pointer.fromAddress(waddr),
            priority: p.raw,
            recipients: 1));
      } catch (e) {
        printV("xeqm fee estimate failed: $e");
      }
    }
  }

  @override
  Future<void> save() async {
    // The address/subaddress bookkeeping below runs wallet-lock calls on the UI isolate; while
    // the lock is held (a sync pass or fee estimate waiting on the node) skip it this round,
    // it runs on the next save. store() itself runs in a background isolate.
    if (!xeqm_wallet.isWalletBusy()) {
      await walletAddresses.updateUsedSubaddress();

      if (isEnabledAutoGenerateSubaddress) {
        walletAddresses.updateUnusedSubaddress(
            accountIndex: walletAddresses.account?.id ?? 0,
            defaultLabel: walletAddresses.account?.label ?? '');
      }

      await walletAddresses.updateAddressesInBox();
    }
    await xeqm_wallet.store();
    try {
      await backupXeqmWalletFiles(name);
    } catch (e) {
      printV("xeqm backupWalletFiles failed: $e");
    }
  }

  @override
  Future<void> renameWalletFiles(String newWalletName) async {
    final currentWalletDirPath = await pathForWalletDir(name: name, type: type);
    await closeWalletAtPath("$currentWalletDirPath/$name");
    try {
      // -- rename the wallet folder --
      final currentWalletDir = Directory(currentWalletDirPath);
      final newWalletDirPath = await pathForWalletDir(name: newWalletName, type: type);
      await currentWalletDir.rename(newWalletDirPath);

      // -- use new wallet folder to rename files with old names still --
      final renamedWalletPath = newWalletDirPath + '/$name';
      final newWalletPath = await pathForWallet(name: newWalletName, type: type);
      for (final suffix in ['', '.keys', '.address.txt']) {
        final f = File('$renamedWalletPath$suffix');
        if (f.existsSync()) await f.rename('$newWalletPath$suffix');
      }

      await backupXeqmWalletFiles(newWalletName);
    } catch (e) {
      final currentWalletPath = await pathForWallet(name: name, type: type);
      final newWalletPath = await pathForWallet(name: newWalletName, type: type);

      // Copies current wallet files into new wallet name's dir and files
      for (final suffix in ['', '.keys', '.address.txt']) {
        final f = File('$currentWalletPath$suffix');
        if (f.existsSync()) await f.copy('$newWalletPath$suffix');
      }

      // Delete old name's dir and files
      await Directory(currentWalletDirPath).delete(recursive: true);
    }
  }

  @override
  Future<void> changePassword(String password) async => xeqm_wallet.setPasswordSync(password);

  Future<int> getNodeHeight() async => xeqm_wallet.getNodeHeight();

  Future<bool> isConnected() async => xeqm_wallet.isConnected();

  Future<void> setAsRecovered() async {
    walletInfo.isRecovery = false;
    await walletInfo.save();
  }

  @override
  Future<void> rescan({required int height}) async {
    walletInfo.restoreHeight = height;
    walletInfo.isRecovery = true;
    xeqm_wallet.setRefreshFromBlockHeight(height: height);
    await xeqm_wallet.persistKeysFile(_password);
    xeqm_wallet.rescanBlockchainAsync();
    await startSync();
    _askForUpdateBalance();
    walletAddresses.accountList.update();
    await _askForUpdateTransactionHistory();
    await save();
    await walletInfo.save();
  }

  String getTransactionAddress(int accountIndex, int addressIndex) =>
      xeqm_wallet.getAddress(accountIndex: accountIndex, addressIndex: addressIndex);

  @override
  Future<Map<String, XeqmTransactionInfo>> fetchTransactions() async {
    await transaction_history.refreshTransactions();
    return (await _getAllTransactionsOfAccount(walletAddresses.account?.id))
        .fold<Map<String, XeqmTransactionInfo>>(<String, XeqmTransactionInfo>{},
            (Map<String, XeqmTransactionInfo> acc, XeqmTransactionInfo tx) {
      acc[tx.id] = tx;
      return acc;
    });
  }

  Future<void> updateTransactions() async {
    try {
      if (_isTransactionUpdating) {
        return;
      }

      _isTransactionUpdating = true;
      final transactions = await fetchTransactions();
      transactionHistory.clear();
      transactionHistory.addMany(transactions);
      await transactionHistory.save();
      _isTransactionUpdating = false;
    } catch (e) {
      printV(e);
      _isTransactionUpdating = false;
    }
  }

  String getSubaddressLabel(int accountIndex, int addressIndex) =>
      xeqm_wallet.getSubaddressLabel(accountIndex, addressIndex);

  Future<List<XeqmTransactionInfo>> _getAllTransactionsOfAccount(int? accountIndex) async =>
      (await transaction_history.getAllTransactions())
          .map(
            (row) => XeqmTransactionInfo(
              row.hash,
              row.blockheight,
              row.isSpend ? TransactionDirection.outgoing : TransactionDirection.incoming,
              row.timeStamp,
              row.isPending,
              Money.fromInt(row.amount, CryptoCurrency.xeqm),
              row.accountIndex,
              0,
              Money.fromInt(row.fee, CryptoCurrency.xeqm),
              row.confirmations,
            )
              ..to = _recipientsOf(row)
              ..additionalInfo = <String, dynamic>{
                'key': row.key,
                'accountIndex': row.accountIndex,
                'addressIndex': row.addressIndex,
                'xeqmTxType': row.xeqmType,
              },
          )
          .where((element) => element.accountIndex == (accountIndex ?? 0))
          .toList();

  /// "Sent to" for an outgoing transaction: its destinations, leaving out the XEQMApps tip output
  /// (unless the tip address is the only destination, i.e. a send straight to XEQMApps).
  /// Null when wallet2 has no destinations for it (incoming, still in the pool, or restored).
  static String? _recipientsOf(transaction_history.Transaction row) {
    if (!row.isSpend || row.destinationAddresses.isEmpty) return null;
    final recipients = row.destinationAddresses.where((a) => a != xeqmServiceFeeAddress).toSet();
    final shown = recipients.isEmpty ? row.destinationAddresses.toSet() : recipients;
    return shown.join('\n\n');
  }

  void _setListeners() {
    _listener?.stop();
    _listener = xeqm_wallet.setListeners(_onNewBlock, _onNewTransaction,
        onLostConnection: _onLostConnection);
  }

  /// A restore height above the chain's real height makes wallet2 skip every block: the wallet
  /// looks synced but never sees incoming funds. Wallets created while no daemon was reachable
  /// got such a height from xeqm-core's offline estimate (~1.45M vs ~297k real, Nov 2026).
  /// If detected, restart from the wallet's creation date and rescan.
  /// Runs once per startSync, from the first sync report (the daemon height is only known
  /// then; at startSync it is still 0).
  bool _restoreHeightChecked = false;

  /// Returns true if it started a rescan (the caller must then not touch the wallet: the
  /// rescan holds the wallet lock for its whole run).
  Future<bool> _repairRestoreHeightAboveChain(int nodeHeight) async {
    if (_restoreHeightChecked || nodeHeight <= 0) return false;
    // getRefreshFromBlockHeight takes the wallet lock; try again on a later report.
    if (xeqm_wallet.isRefreshingNow()) return false;
    _restoreHeightChecked = true;
    try {
      final refreshFrom = xeqm.Wallet_getRefreshFromBlockHeight(wptr!);
      if (refreshFrom <= nodeHeight) return false;
      final height = getXeqmHeightByDate(date: walletInfo.date);
      printV('xeqm: restore height $refreshFrom is above chain height $nodeHeight; '
          'rescanning from $height');
      // Same steps as rescan(), minus its startSync() (we are already inside startSync).
      walletInfo.restoreHeight = height;
      walletInfo.isRecovery = true;
      await walletInfo.save();
      xeqm_wallet.setRefreshFromBlockHeight(height: height);
      await xeqm_wallet.persistKeysFile(_password);
      xeqm_wallet.rescanBlockchainAsync();
      syncStatus = AttemptingSyncStatus();
      return true;
    } catch (e) {
      printV('xeqm: restore height check failed: $e');
      return false;
    }
  }

  /// Asserts the current height to be above [MIN_RESTORE_HEIGHT]
  void _assertInitialHeight() {
    if (walletInfo.isRecovery) return;

    final height = xeqm_wallet.getCurrentHeight();

    // the restore height is probably correct, so we do nothing:
    if (height > MIN_RESTORE_HEIGHT) return;

    throw Exception("height isn't > $MIN_RESTORE_HEIGHT!");
  }

  void _setHeightFromDate() {
    if (walletInfo.isRecovery) {
      return;
    }

    final height = getXeqmHeightByDate(date: walletInfo.date);
    xeqm_wallet.setRecoveringFromSeed(isRecovery: true);
    xeqm_wallet.setRefreshFromBlockHeight(height: height);
  }

  /// The whole wallet's balance, all accounts together (atomic units), for the sync panel.
  /// Cake itself only shows the selected account's balance.
  int totalFullBalance = 0;
  int totalUnlockedBalance = 0;

  /// Balances are read in a background isolate (xeqm_wallet.getBalanceSnapshot): they take the
  /// wallet lock, which the engine holds during daemon RPCs, so a silent node used to freeze
  /// the app here. The UI keeps the last values until the snapshot returns.
  void _askForUpdateBalance() => unawaited(_refreshBalances());

  List<int>? _lastBalanceSnapshot;

  Future<void> _refreshBalances() async {
    final snap = await xeqm_wallet.getBalanceSnapshot();
    if (snap == null) return;
    _lastBalanceSnapshot = snap;
    final n = snap[0];
    var full = 0;
    var unlocked = 0;
    for (var i = 0; i < n; i++) {
      full += snap[1 + 2 * i];
      unlocked += snap[2 + 2 * i];
    }
    totalFullBalance = full;
    totalUnlockedBalance = unlocked;
    final idx = walletAddresses.account?.id ?? 0;
    if (idx >= n) return;
    final accountFull = Money.fromInt(snap[1 + 2 * idx], CryptoCurrency.xeqm);
    final accountUnlocked = Money.fromInt(snap[2 + 2 * idx], CryptoCurrency.xeqm);
    if (balance[currency]!.fullBalance != accountFull ||
        balance[currency]!.available != accountUnlocked) {
      balance[currency] =
          XeqmBalance(fullBalance: accountFull, unlockedBalance: accountUnlocked);
    }
  }

  Future<void> _askForUpdateTransactionHistory() async => await updateTransactions();


  /// Wallet height at which history/balance/accounts were last refreshed from the UI isolate.
  int _lastRefreshedHeight = 0;

  void _onNewBlock(int height, int blocksLeft, double ptc) async {
    walletHeight = height;
    nodeHeight = height + blocksLeft;
    if (await _repairRestoreHeightAboveChain(height + blocksLeft)) return;
    // The sync listener re-sends the same height as a heartbeat every few seconds. Those
    // wallet calls take the wallet lock (see isRefreshingNow in api/wallet.dart), so only
    // refresh when the height actually changed; the heartbeat just updates the status.
    final heightChanged = height != _lastRefreshedHeight;
    try {
      if (walletInfo.isRecovery && heightChanged && !xeqm_wallet.isRefreshingNow()) {
        await _askForUpdateTransactionHistory();
        _askForUpdateBalance();
        if (!xeqm_wallet.isWalletBusy()) walletAddresses.accountList.update();
      }

      if (blocksLeft < 100) {
        if (heightChanged) {
          _lastRefreshedHeight = height;
          await _askForUpdateTransactionHistory();
          _askForUpdateBalance();
          // Account rows take the wallet lock on the UI isolate: skip a round when it's busy.
          if (!xeqm_wallet.isWalletBusy()) walletAddresses.accountList.update();
        }
        syncStatus = SyncedSyncStatus();

        if (!_hasSyncAfterStartup) {
          _hasSyncAfterStartup = true;
          await save();
        }

        if (walletInfo.isRecovery) {
          await setAsRecovered();
        }
      } else {
        syncStatus = SyncingSyncStatus(blocksLeft, ptc);
      }
    } catch (e) {
      printV(e.toString());
    }
  }

  /// The node has stopped answering (see SyncListener.onLostConnection). The sync panel shows
  /// OFFLINE, and Cake's connection check reconnects once the node answers again; the next
  /// sync report then sets SYNCING / READY.
  void _onLostConnection() {
    nodeHeight = 0;
    syncStatus = LostConnectionSyncStatus();
  }

  void _onNewTransaction() async {
    try {
      await _askForUpdateTransactionHistory();
      _askForUpdateBalance();
      await Future<void>.delayed(Duration(seconds: 1));
    } catch (e) {
      printV(e.toString());
    }
  }

  void _updateSubAddress(bool enableAutoGenerate, {Account? account}) {
    if (xeqm_wallet.isWalletBusy()) return; // wallet lock busy: next update does it
    if (enableAutoGenerate) {
      walletAddresses.updateUnusedSubaddress(
        accountIndex: account?.id ?? 0,
        defaultLabel: account?.label ?? '',
      );
    } else {
      walletAddresses.updateSubaddressList(accountIndex: account?.id ?? 0);
    }
  }

  @override
  void setExceptionHandler(void Function(FlutterErrorDetails) e) => onError = e;

  /// XEQM signs with the wallet's primary keys only (no per-subaddress signing).
  @override
  Future<String> signMessage(String message, {String? address}) async {
    final primary = xeqm_wallet.getAddress(accountIndex: 0, addressIndex: 0);
    if (address != null && address.isNotEmpty && address != primary) {
      throw XeqmTransactionCreationException(
          'XEQM can only sign messages with the primary address.');
    }
    return xeqm_wallet.signMessage(message);
  }

  @override
  Future<bool> verifyMessage(String message, String signature, {String? address = null}) async {
    if (address == null) return false;
    return xeqm_wallet.verifyMessage(message, address, signature);
  }

  @override
  String formatCryptoAmount(String amount) => xeqmAmountToString(amount: int.parse(amount));
}
