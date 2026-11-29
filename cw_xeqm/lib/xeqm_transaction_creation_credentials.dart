import 'package:cw_core/monero_transaction_priority.dart';
import 'package:cw_core/output_info.dart';

class XeqmTransactionCreationCredentials {
  XeqmTransactionCreationCredentials(
      {required this.outputs, required this.priority, this.includeTip = true});

  final List<OutputInfo> outputs;
  final MoneroTransactionPriority priority;

  /// Add the optional XEQMApps tip output (see xeqm_service_fee.dart).
  final bool includeTip;
}
