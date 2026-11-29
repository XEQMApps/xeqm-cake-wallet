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
  PendingXeqmTransaction(this.pendingTransactionDescription, {this.serviceFeeAtomic = 0});

  final PendingTransactionDescription pendingTransactionDescription;

  /// Service fee output included in this transaction (atomic units), see xeqm_service_fee.dart.
  final int serviceFeeAtomic;

  /// Amount to the recipient(s). The wallet's total includes the service-fee output, so
  /// subtract it here; the fee is shown separately via [serviceFee].
  Money get amount => Money.fromInt(
      pendingTransactionDescription.amount - serviceFeeAtomic, CryptoCurrency.xeqm);

  @override
  Money? get serviceFee =>
      serviceFeeAtomic > 0 ? Money.fromInt(serviceFeeAtomic, CryptoCurrency.xeqm) : null;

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
