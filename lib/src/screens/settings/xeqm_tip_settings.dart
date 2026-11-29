import 'package:cake_wallet/entities/preferences_key.dart';
import 'package:cake_wallet/new-ui/widgets/receive_page/receive_top_bar.dart';
import 'package:cake_wallet/src/screens/settings/widgets/settings_switcher_cell.dart';
import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// XEQM Settings -> "Tip XEQMApps": the optional 0.25% tip added to XEQM sends
/// (cw_xeqm/lib/xeqm_service_fee.dart). On by default. English-only for now.
class XeqmTipSettingsPage extends StatefulWidget {
  const XeqmTipSettingsPage(this.sharedPreferences, {super.key});

  final SharedPreferences sharedPreferences;

  @override
  State<XeqmTipSettingsPage> createState() => _XeqmTipSettingsPageState();
}

class _XeqmTipSettingsPageState extends State<XeqmTipSettingsPage> {
  late bool _enabled =
      widget.sharedPreferences.getBool(PreferencesKey.xeqmTipEnabled) ?? true;

  Future<void> _set(bool value) async {
    setState(() => _enabled = value);
    await widget.sharedPreferences.setBool(PreferencesKey.xeqmTipEnabled, value);
  }

  @override
  Widget build(BuildContext context) {
    final muted = Theme.of(context).colorScheme.onSurfaceVariant;
    return Container(
      color: Theme.of(context).colorScheme.surface,
      child: Column(
        children: [
          ModalTopBar(
            title: 'Tip XEQMApps',
            leadingIcon: Icon(Icons.arrow_back_ios_new),
            leadingSemanticLabel: 'Back',
            onLeadingPressed: Navigator.of(context).pop,
          ),
          Expanded(
            child: SingleChildScrollView(
              child: Container(
                padding: EdgeInsets.only(top: 10),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    SettingsSwitcherCell(
                      title: 'Tip XEQMApps (0.25%)',
                      value: _enabled,
                      onValueChange: (_, bool value) => _set(value),
                    ),
                    Padding(
                      padding: const EdgeInsets.fromLTRB(24, 8, 24, 16),
                      child: Text(
                        'When on, each XEQM send includes a tip to XEQMApps to support '
                        'development of this wallet: 0.25% of the amount, with a minimum of '
                        '0.015 XEQM (so sends under 6 XEQM tip 0.015 XEQM). The minimum matches '
                        'the extra network fee the tip adds, so a tip is never worth less than '
                        'it costs to send. It goes in the same transaction and is shown on the '
                        'review screen before you confirm. You can turn it off at any time.',
                        style: TextStyle(fontSize: 13, color: muted),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
