import 'package:cake_wallet/view_model/dashboard/dashboard_view_model.dart';
import 'package:cake_wallet/xeqm/xeqm.dart';
import 'package:cw_core/sync_status.dart';
import 'package:cw_core/xeqm_amount_format.dart';
import 'package:cw_core/wallet_type.dart';
import 'package:flutter/material.dart';
import 'package:flutter_mobx/flutter_mobx.dart';

/// Sync status panel for XEQM wallets, shown on the home screen above the wallet card.
/// Modelled on the XEQMLabs GUI status footer (XEQMLabs-GUI/src/components/footer.vue):
///   Status: READY | SYNCING... | OFFLINE      Node: <host:port>
///   Wallet: <wallet height> / <chain height> (<pct>%)
///   Total:  <all accounts> XEQM (<spendable> spendable)
///   [progress bar]
/// "Total" is the whole wallet, every account added up (archived ones too): Cake itself only
/// ever shows the selected account's balance.
/// Text is English-only for now (like the GUI footer); move it to the .arb files when
/// the panel is final.
class XeqmSyncStatusPanel extends StatelessWidget {
  const XeqmSyncStatusPanel({required this.dashboardViewModel, super.key});

  final DashboardViewModel dashboardViewModel;

  static const _readyColor = Color(0xFF12A439); // same green as Cake's "Synced"
  static const _syncingColor = Color(0xFFFFB84E); // same orange as Cake's sync ring

  static const _failStatuses = [
    FailedSyncStatus,
    LostConnectionSyncStatus,
    TimedOutSyncStatus,
    UnsupportedSyncStatus,
  ];

  @override
  Widget build(BuildContext context) {
    return Observer(builder: (_) {
      final wallet = dashboardViewModel.wallet;
      if (wallet.type != WalletType.xeqm || xeqm == null) return const SizedBox.shrink();

      final status = dashboardViewModel.status;
      final (walletHeight, nodeHeight) = xeqm!.getSyncHeights(wallet);
      final node = dashboardViewModel.settingsStore.getCurrentNode(WalletType.xeqm).uriRaw;

      final isOffline = _failStatuses.contains(status.runtimeType);
      final isReady = !isOffline && status is SyncedSyncStatus;
      final heightsKnown = nodeHeight > 0;

      // Same rounding as the GUI footer: one decimal, never show 100.0% while behind.
      double pct = heightsKnown ? (100 * walletHeight / nodeHeight) : 0;
      if (pct > 100) pct = 100;
      var pctText = pct.toStringAsFixed(1);
      if (pctText == '100.0' && walletHeight < nodeHeight) pctText = '99.9';

      final String statusText;
      final Color statusColor;
      if (isOffline) {
        statusText = 'OFFLINE';
        statusColor = Theme.of(context).colorScheme.error;
      } else if (isReady) {
        statusText = 'READY';
        statusColor = _readyColor;
      } else {
        statusText = heightsKnown ? 'SYNCING... $pctText%' : 'CONNECTING...';
        statusColor = _syncingColor;
      }

      final muted = Theme.of(context).colorScheme.onSurfaceVariant;
      final strong = Theme.of(context).colorScheme.onSurface;
      const mono = [FontFeature.tabularFigures()];

      final (totalFull, totalUnlocked) = xeqm!.getTotalBalances(wallet);
      String fmt(int atomic) {
        final t = xeqmAmountToString(amount: atomic);
        return t.endsWith('.0') ? t.substring(0, t.length - 2) : t;
      }
      final totalLine = '${fmt(totalFull)} XEQM (${fmt(totalUnlocked)} spendable)';

      final walletLine = heightsKnown
          ? '$walletHeight / $nodeHeight ($pctText%)'
          : (walletHeight > 0 ? '$walletHeight / –' : '– / –');

      return Semantics(
        container: true,
        label: 'XEQM sync status: $statusText. Wallet block $walletLine. Node $node. '
            'Wallet total, all accounts: $totalLine',
        child: ExcludeSemantics(
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Container(
              decoration: BoxDecoration(
                color: Theme.of(context).colorScheme.surfaceContainer,
                borderRadius: BorderRadius.circular(16),
                border: Border.all(color: Theme.of(context).colorScheme.surfaceContainerHigh),
              ),
              padding: const EdgeInsets.fromLTRB(14, 10, 14, 10),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 6,
                children: [
                  Row(
                    children: [
                      Container(
                        width: 8,
                        height: 8,
                        decoration: BoxDecoration(color: statusColor, shape: BoxShape.circle),
                      ),
                      const SizedBox(width: 8),
                      Text('Status: ', style: TextStyle(fontSize: 12, color: muted)),
                      Text(statusText,
                          style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w600,
                              color: statusColor,
                              fontFeatures: mono)),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Text(
                          node,
                          textAlign: TextAlign.right,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(fontSize: 12, color: muted),
                        ),
                      ),
                    ],
                  ),
                  Row(
                    children: [
                      Text('Wallet: ', style: TextStyle(fontSize: 12, color: muted)),
                      Expanded(
                        child: Text(walletLine,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(fontSize: 12, color: strong, fontFeatures: mono)),
                      ),
                    ],
                  ),
                  Row(
                    children: [
                      Text('Total: ', style: TextStyle(fontSize: 12, color: muted)),
                      Expanded(
                        child: Text('$totalLine · all accounts',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(fontSize: 12, color: strong, fontFeatures: mono)),
                      ),
                    ],
                  ),
                  ClipRRect(
                    borderRadius: BorderRadius.circular(2),
                    child: LinearProgressIndicator(
                      value: heightsKnown ? pct / 100 : null,
                      minHeight: 3,
                      color: isOffline ? Theme.of(context).colorScheme.error : statusColor,
                      backgroundColor: Theme.of(context).colorScheme.surfaceContainerHigh,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
    });
  }
}
