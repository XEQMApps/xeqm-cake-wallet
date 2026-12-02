import "package:flutter/widgets.dart";
import "package:flutter_test/flutter_test.dart";

import "../core/test_config.dart";
import "../robots/auth_page_robot.dart";

class AuthFlows {
  AuthFlows(this.tester) : _authPageRobot = AuthPageRobot(tester);

  final WidgetTester tester;
  final AuthPageRobot _authPageRobot;

  /// Authenticates on whatever the platform asks for. Phones show the pin keypad. Desktop
  /// builds (Linux) ask for the wallet password instead (WalletUnlockPage), so the same digits are
  /// typed as the password: [desktopPassword] if given, else [pin], else the test pin.
  Future<void> authenticateWithPin({
    List<int>? pin,
    bool required = true,
    List<int>? desktopPassword,
  }) async {
    final prompted = await _waitForPinWidget(
      timeout: required ? const Duration(seconds: 30) : const Duration(seconds: 5),
    );

    if (!prompted) {
      expect(required, false, reason: "The pin was never asked for");

      return;
    }

    if (_onPasswordPage()) {
      await _enterWalletPassword((desktopPassword ?? pin ?? TestConfig.pin).join(""));
      return;
    }

    await _authPageRobot.enterPinCode(pin ?? TestConfig.pin);
  }

  bool _onPasswordPage() => find.byKey(const ValueKey("enter_wallet_password")).evaluate().isNotEmpty;

  Future<void> _enterWalletPassword(String password) async {
    final field = find.descendant(
      of: find.byKey(const ValueKey("enter_wallet_password")),
      matching: find.byType(EditableText),
    );
    final target = field.evaluate().isNotEmpty ? field.first : find.byKey(const ValueKey("enter_wallet_password"));
    // After a failed attempt the page drops focus (FocusScope.unfocus), and enterText alone then
    // never reaches the field. Click into it first, as a user would.
    await tester.tap(target, warnIfMissed: false);
    await tester.pump(const Duration(milliseconds: 300));
    await tester.enterText(target, password);
    await tester.pump(const Duration(milliseconds: 300));
    if (field.evaluate().isNotEmpty) {
      expect((field.evaluate().first.widget as EditableText).controller.text, password,
          reason: "The password never reached the wallet password field");
    }
    await tester.tap(find.byKey(const ValueKey("unlock")));
    await tester.pump(const Duration(seconds: 1));
  }

  /// The auth prompt is still up: the pin keypad, or on desktop the wallet password page.
  bool isPinWidgetShown() => _authPageRobot.onAuthPage() || _onPasswordPage();

  Future<bool> _waitForPinWidget({Duration timeout = const Duration(seconds: 30)}) async {
    final endTime = DateTime.now().add(timeout);

    while (DateTime.now().isBefore(endTime)) {
      await tester.pump(const Duration(milliseconds: 100));

      if (_authPageRobot.onAuthPage() || _onPasswordPage()) {
        return true;
      }
    }

    return false;
  }
}
