import 'package:intl/intl.dart';
import 'package:cw_core/crypto_amount_format.dart';

// XEQM has 9 decimal places (1 XEQM = 1,000,000,000 atomic units).
const xeqmAmountLength = 9;
const xeqmAmountDivider = 1000000000;
final xeqmAmountFormat = NumberFormat()
  ..maximumFractionDigits = xeqmAmountLength
  ..minimumFractionDigits = 1;

String xeqmAmountToString({required int amount}) => xeqmAmountFormat
    .format(cryptoAmountToDouble(amount: amount, divider: xeqmAmountDivider))
    .replaceAll(',', '');

double xeqmAmountToDouble({required int amount}) =>
    cryptoAmountToDouble(amount: amount, divider: xeqmAmountDivider);

int xeqmParseAmount({required String amount}) =>
    (double.parse(amount) * xeqmAmountDivider).round();
