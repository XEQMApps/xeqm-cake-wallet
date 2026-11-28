import 'dart:core';
import 'package:mobx/mobx.dart';
import 'package:cw_core/transaction_history.dart';
import 'package:cw_xeqm/xeqm_transaction_info.dart';

part 'xeqm_transaction_history.g.dart';

class XeqmTransactionHistory = XeqmTransactionHistoryBase with _$XeqmTransactionHistory;

abstract class XeqmTransactionHistoryBase extends TransactionHistoryBase<XeqmTransactionInfo>
    with Store {
  XeqmTransactionHistoryBase() {
    transactions = ObservableMap<String, XeqmTransactionInfo>();
  }

  @override
  Future<void> save() async {}

  @override
  void addOne(XeqmTransactionInfo transaction) => transactions[transaction.id] = transaction;

  @override
  void addMany(Map<String, XeqmTransactionInfo> transactions) =>
      this.transactions.addAll(transactions);
}
