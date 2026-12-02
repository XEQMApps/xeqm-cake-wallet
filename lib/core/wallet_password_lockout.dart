import 'package:shared_preferences/shared_preferences.dart';

/// Brute-force guard for typed wallet passwords (desktop: SettingsStoreBase.walletPasswordDirectInput).
///
/// The phone PIN already locks out after 3 wrong tries (AuthViewModel); the wallet password screen
/// (WalletUnlockPage: login, switching wallets, rename/delete/keys prompts) had no limit at all.
/// Same rule as the PIN: after [maxFailures] wrong passwords in a row, wait [baseLockout] before the
/// next try, growing by [baseLockout] for every further wrong password (1, 2, 3 ... minutes).
/// Kept in SharedPreferences so restarting Cake doesn't reset it. One counter for the whole app:
/// guessing across wallets counts too. The right password resets it.
class WalletPasswordLockout {
  static const maxFailures = 3;
  static const baseLockout = Duration(minutes: 1);

  static const _failuresKey = 'wallet_password_failed_attempts';
  static const _lockedUntilKey = 'wallet_password_locked_until_ms';

  /// Time left before another try is allowed (Duration.zero when not locked).
  static Future<Duration> remaining() async {
    final prefs = await SharedPreferences.getInstance();
    final until = prefs.getInt(_lockedUntilKey) ?? 0;
    final left = until - DateTime.now().millisecondsSinceEpoch;
    return left > 0 ? Duration(milliseconds: left) : Duration.zero;
  }

  /// Records a wrong password; starts or extends the lockout from the third one on.
  static Future<void> recordFailure() async {
    final prefs = await SharedPreferences.getInstance();
    final failures = (prefs.getInt(_failuresKey) ?? 0) + 1;
    await prefs.setInt(_failuresKey, failures);
    if (failures >= maxFailures) {
      final lockout = baseLockout * (failures - maxFailures + 1);
      await prefs.setInt(
          _lockedUntilKey, DateTime.now().add(lockout).millisecondsSinceEpoch);
    }
  }

  static Future<void> recordSuccess() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_failuresKey);
    await prefs.remove(_lockedUntilKey);
  }

  /// "Too many wrong passwords. Try again in 1 min 20 s."
  static String message(Duration left) {
    final secs = left.inSeconds + (left.inMilliseconds % 1000 > 0 ? 1 : 0);
    final m = secs ~/ 60, s = secs % 60;
    final when = m > 0 ? (s > 0 ? '$m min $s s' : '$m min') : '$s s';
    return 'Too many wrong passwords. Try again in $when.';
  }

  /// Whether an unlock error means "wrong password" (and not, say, damaged files or no network).
  static bool isWrongPassword(Object? error, String invalidPasswordText) {
    final text = (error ?? '').toString().toLowerCase();
    return text.contains(invalidPasswordText.toLowerCase()) || text.contains('invalid password');
  }
}
