import 'package:cw_core/amount/money.dart';
import 'package:cw_xeqm/api/structs/pending_transaction.dart';
import 'package:cw_xeqm/api/transaction_history.dart' as xeqm_transaction_history;
import 'package:cw_core/crypto_currency.dart';

import 'package:cw_core/pending_transaction.dart';

class DoubleSpendException implements Exception {
  DoubleSpendException();

  @override
  String toString() =>
      'This transaction cannot be committed. This can be due to many reasons including the wallet not being synced, there is not enough XEQM in your available balance, or previous transactions are not yet fully processed.';
}

class PendingXeqmTransaction with PendingTransaction {
  PendingXeqmTransaction(this.pendingTransactionDescription);

  final PendingTransactionDescription pendingTransactionDescription;

  Money get amount => Money.fromInt(pendingTransactionDescription.amount, CryptoCurrency.xeqm);

  Money get fee => Money.fromInt(pendingTransactionDescription.fee, CryptoCurrency.xeqm);

  @override
  String get id => pendingTransactionDescription.hash;

  @override
  String get hex => pendingTransactionDescription.hex;

  String get txKey => pendingTransactionDescription.txKey;

  @override
  String get amountFormatted => amount.toString();

  @override
  Future<void> commit() async {
    try {
      await xeqm_transaction_history.commitTransactionFromPointerAddress(
          address: pendingTransactionDescription.pointerAddress);
    } catch (e) {
      final message = e.toString();

      if (message.contains('Reason: double spend')) {
        throw DoubleSpendException();
      }

      rethrow;
    }
  }

  @override
  Future<Map<String, String>> commitUR() {
    throw UnimplementedError();
  }
}
