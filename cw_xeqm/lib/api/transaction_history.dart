import 'dart:ffi';
import 'dart:isolate';

import 'package:cw_xeqm/api/account_list.dart';
import 'package:cw_xeqm/api/exceptions/creation_transaction_exception.dart';
import 'package:cw_xeqm/api/structs/pending_transaction.dart';
import 'package:cw_xeqm/api/wallet.dart';
import 'package:cw_xeqm/api/xeqm_bindings.dart' as xeqm;
import 'package:cw_xeqm/api/xeqm_output.dart';
import 'package:mutex/mutex.dart';

String getTxKey(String txId) => xeqm.Wallet_getTxKey(wptr!, txid: txId);

final txHistoryMutex = Mutex();
Pointer<Void>? txhistory;

bool isRefreshingTx = false;
Future<void> refreshTransactions() async {
  if (isRefreshingTx == true) return;
  isRefreshingTx = true;
  txhistory ??= xeqm.Wallet_history(wptr!);
  final ptr = txhistory!.address;
  await txHistoryMutex.acquire();
  try {
    await Isolate.run(() {
      xeqm.TransactionHistory_refresh(Pointer.fromAddress(ptr));
    });
  } finally {
    txHistoryMutex.release();
    isRefreshingTx = false;
  }
}

int countOfTransactions() => xeqm.TransactionHistory_count(txhistory!);

Future<List<Transaction>> getAllTransactions() async {
  final List<Transaction> dummyTxs = [];

  await txHistoryMutex.acquire();
  final List<Transaction> list;
  try {
    txhistory ??= xeqm.Wallet_history(wptr!);
    final size = countOfTransactions();
    list = List.generate(size,
        (index) => Transaction(txInfo: xeqm.TransactionHistory_transaction(txhistory!, index: index)));
  } finally {
    txHistoryMutex.release();
  }

  // Locked funds without a matching pending entry (e.g. change still unlocking): show a
  // placeholder so the balance difference is explained in the history, as Cake does for Monero.
  // Balances come from a background-isolate snapshot (they take the wallet lock; see
  // getBalanceSnapshot); without one the placeholders are skipped this round.
  final snapshot = await getBalanceSnapshot();
  final accts = snapshot == null ? 0 : snapshot[0];
  for (var i = 0; i < accts; i++) {
    final fullBalance = snapshot![1 + 2 * i];
    final availBalance = snapshot[2 + 2 * i];
    if (fullBalance > availBalance &&
        list.where((e) => e.accountIndex == i && e.isConfirmed == false).isEmpty) {
      dummyTxs.add(Transaction.dummy(
        displayLabel: "",
        description: "",
        fee: 0,
        confirmations: 0,
        blockheight: 0,
        accountIndex: i,
        addressIndex: 0,
        addressIndexList: [0],
        paymentId: "",
        amount: fullBalance - availBalance,
        isSpend: false,
        hash: "pending",
        key: "pending",
        txInfo: Pointer.fromAddress(0),
      )..timeStamp = DateTime.now());
    }
  }
  list.addAll(dummyTxs);
  return list;
}

Transaction getTransaction(String txId) =>
    Transaction(txInfo: xeqm.TransactionHistory_transactionById(txhistory!, txid: txId));

PendingTransactionDescription _describe(Pointer<Void> pendingTx) {
  if (pendingTx.address == 0) {
    // The wrapper returns NULL when the C++ call threw; the reason is in lastException().
    final walletError = xeqm.Wallet_errorString(wptr!);
    throw CreationTransactionException(
        message: walletError.isNotEmpty ? walletError : xeqm.lastException());
  }
  if (xeqm.PendingTransaction_status(pendingTx) != 0) {
    final message = xeqm.PendingTransaction_errorString(pendingTx);
    xeqm.Wallet_disposeTransaction(wptr!, pendingTx: pendingTx);
    throw CreationTransactionException(message: message);
  }
  final hash = xeqm.PendingTransaction_txid(pendingTx);
  return PendingTransactionDescription(
    amount: xeqm.PendingTransaction_amount(pendingTx),
    fee: xeqm.PendingTransaction_fee(pendingTx),
    hash: hash,
    hex: '',
    txKey: hash,
    pointerAddress: pendingTx.address,
  );
}

/// Creates (but does not send) a transaction. [amount] in XEQM as a decimal string,
/// or null to send the whole unlocked balance of [accountIndex].
/// [priorityRaw]: 0 default, 1 unimportant, 2 normal, 3 elevated, 4 priority.
Future<PendingTransactionDescription> createTransaction(
    {required String address,
    required int priorityRaw,
    String? amount,
    int accountIndex = 0}) async {
  final amt = amount == null ? 0 : xeqm.Wallet_amountFromString(amount: amount);
  final waddr = wptr!.address;
  final ptxAddr = await Isolate.run(() {
    return xeqm.Wallet_createTransaction(Pointer.fromAddress(waddr),
            dstAddress: address,
            amount: amt,
            sweepAll: amount == null,
            priority: priorityRaw,
            subaddrAccount: accountIndex,
            subaddrIndices: '')
        .address;
  });
  return _describe(Pointer.fromAddress(ptxAddr));
}

Future<PendingTransactionDescription> createTransactionMultDest(
    {required List<XeqmOutput> outputs, required int priorityRaw, int accountIndex = 0}) async {
  final waddr = wptr!.address;
  final addresses = outputs.map((e) => e.address).join(xeqm.xeqmSeparator);
  final amounts = outputs
      .map((e) => xeqm.Wallet_amountFromString(amount: e.amount).toString())
      .join(xeqm.xeqmSeparator);
  final ptxAddr = await Isolate.run(() {
    return xeqm.Wallet_createTransactionMultDest(Pointer.fromAddress(waddr),
            dstAddresses: addresses,
            amounts: amounts,
            sweepAll: false,
            priority: priorityRaw,
            subaddrAccount: accountIndex,
            subaddrIndices: '')
        .address;
  });
  return _describe(Pointer.fromAddress(ptxAddr));
}

/// Frees a built transaction that will not be sent (nothing reaches the network before commit).
void disposeTransaction(int pointerAddress) {
  if (wptr == null || pointerAddress == 0) return;
  xeqm.Wallet_disposeTransaction(wptr!, pendingTx: Pointer.fromAddress(pointerAddress));
}

Future<void> commitTransactionFromPointerAddress({required int address}) =>
    commitTransaction(transactionPointer: Pointer.fromAddress(address));

Future<void> commitTransaction({required Pointer<Void> transactionPointer}) async {
  final ptxAddr = transactionPointer.address;
  await Isolate.run(() {
    xeqm.PendingTransaction_commit(Pointer.fromAddress(ptxAddr),
        filename: '', overwrite: false, blink: false);
  });

  String? error;
  if (xeqm.PendingTransaction_status(transactionPointer) != 0) {
    error = xeqm.PendingTransaction_errorString(transactionPointer);
  } else if (xeqm.Wallet_status(wptr!) != 0) {
    error = xeqm.Wallet_errorString(wptr!);
  }
  if (error != null) {
    throw CreationTransactionException(message: error);
  }
}

class Transaction {
  final String displayLabel;
  late final String subaddressLabel = xeqm.Wallet_getSubaddressLabel(wptr!,
      accountIndex: accountIndex, addressIndex: addressIndex);
  late final String address = getAddress(
    accountIndex: accountIndex,
    addressIndex: addressIndex,
  );
  late final List<String> addressList = List.generate(
      addressIndexList.length,
      (index) => getAddress(
            accountIndex: accountIndex,
            addressIndex: addressIndexList[index],
          ));
  final String description;
  final int fee;
  final int confirmations;
  late final bool isPending = confirmations < xeqmSpendableAge;
  final int blockheight;
  final int addressIndex;
  final int accountIndex;
  final List<int> addressIndexList;
  final String paymentId;
  final int amount;
  final bool isSpend;
  late final DateTime timeStamp;
  late final bool isConfirmed = !isPending;
  final String hash;
  final String key;
  /// Where an outgoing transaction sent to (wallet2 keeps these for sends made by this wallet
  /// once they are mined; empty for incoming, for sends still in the pool, and for sends made
  /// before the wallet was restored from seed). Two lists, not records: cw_xeqm is SDK < 3.0.
  final List<String> destinationAddresses;
  final List<int> destinationAmounts;

  /// XEQM transaction type, matching the XEQMLabs GUI's labels: 'miner', 'snode' (service node
  /// reward), 'stake', 'unlock_request', or '' for a normal send/receive.
  final String xeqmType;

  /// Stake-unlock requests carry no funds: an outgoing tx with amount 0 and fee 0
  /// (real sends always have a fee). Same rule as the GUI's tx_list.vue displayType().
  static String _type(Pointer<Void> txInfo) {
    if (xeqm.TransactionInfo_isMinerReward(txInfo)) return 'miner';
    if (xeqm.TransactionInfo_isServiceNodeReward(txInfo)) return 'snode';
    if (xeqm.TransactionInfo_isStake(txInfo)) return 'stake';
    if (xeqm.TransactionInfo_direction(txInfo) == 1 &&
        xeqm.TransactionInfo_amount(txInfo) == 0 &&
        xeqm.TransactionInfo_fee(txInfo) == 0) return 'unlock_request';
    return '';
  }

  Map<String, dynamic> toJson() {
    return {
      "displayLabel": displayLabel,
      "subaddressLabel": subaddressLabel,
      "address": address,
      "description": description,
      "fee": fee,
      "confirmations": confirmations,
      "isPending": isPending,
      "blockheight": blockheight,
      "accountIndex": accountIndex,
      "addressIndex": addressIndex,
      "paymentId": paymentId,
      "amount": amount,
      "isSpend": isSpend,
      "timeStamp": timeStamp.toIso8601String(),
      "isConfirmed": isConfirmed,
      "hash": hash,
      "xeqmType": xeqmType,
    };
  }

  final Pointer<Void> txInfo;

  static List<int> _indices(Pointer<Void> txInfo) {
    final raw = xeqm.TransactionInfo_subaddrIndex(txInfo);
    if (raw.isEmpty) return [0];
    return raw.split(xeqm.xeqmSeparator).map((e) => int.tryParse(e.trim()) ?? 0).toList();
  }

  static List<String> _destAddresses(Pointer<Void> txInfo) => List.generate(
      xeqm.TransactionInfo_transfers_count(txInfo),
      (i) => xeqm.TransactionInfo_transfers_address(txInfo, index: i));

  static List<int> _destAmounts(Pointer<Void> txInfo) => List.generate(
      xeqm.TransactionInfo_transfers_count(txInfo),
      (i) => xeqm.TransactionInfo_transfers_amount(txInfo, index: i));

  Transaction({required this.txInfo})
      : displayLabel = xeqm.TransactionInfo_label(txInfo),
        destinationAddresses = _destAddresses(txInfo),
        destinationAmounts = _destAmounts(txInfo),
        xeqmType = _type(txInfo),
        hash =xeqm.TransactionInfo_hash(txInfo),
        timeStamp = DateTime.fromMillisecondsSinceEpoch(
          xeqm.TransactionInfo_timestamp(txInfo) * 1000,
        ),
        isSpend = xeqm.TransactionInfo_direction(txInfo) == 1, // 0 in, 1 out
        amount = xeqm.TransactionInfo_amount(txInfo),
        paymentId = xeqm.TransactionInfo_paymentId(txInfo),
        accountIndex = xeqm.TransactionInfo_subaddrAccount(txInfo),
        addressIndex = _indices(txInfo).first,
        addressIndexList = _indices(txInfo),
        blockheight = xeqm.TransactionInfo_blockHeight(txInfo),
        confirmations = xeqm.TransactionInfo_confirmations(txInfo),
        fee = xeqm.TransactionInfo_fee(txInfo),
        description = xeqm.Wallet_getUserNote(wptr!, txid: xeqm.TransactionInfo_hash(txInfo)),
        key = xeqm.Wallet_getTxKey(wptr!, txid: xeqm.TransactionInfo_hash(txInfo));

  Transaction.dummy(
      {required this.displayLabel,
      required this.description,
      required this.fee,
      required this.confirmations,
      required this.blockheight,
      required this.accountIndex,
      required this.addressIndex,
      required this.addressIndexList,
      required this.paymentId,
      required this.amount,
      required this.isSpend,
      required this.hash,
      required this.key,
      required this.txInfo})
      : destinationAddresses = const [],
        destinationAmounts = const [],
        xeqmType = '';
}
