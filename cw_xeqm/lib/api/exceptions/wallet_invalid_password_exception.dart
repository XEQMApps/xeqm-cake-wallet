/// A wallet could not be opened because the password is wrong. Kept apart from
/// WalletOpeningException so callers never treat it as damaged files (see
/// XeqmWalletService._openWallet: a wrong password must not restore or delete the cache).
class WalletInvalidPasswordException implements Exception {
  @override
  String toString() => 'Invalid password';
}
