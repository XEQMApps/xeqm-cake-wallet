import 'dart:ffi';
import 'dart:io';
import 'dart:isolate';

import 'package:cw_core/utils/print_verbose.dart';
import 'package:cw_xeqm/api/account_list.dart';
import 'package:cw_xeqm/api/exceptions/wallet_creation_exception.dart';
import 'package:cw_xeqm/api/exceptions/wallet_opening_exception.dart';
import 'package:cw_xeqm/api/exceptions/wallet_invalid_password_exception.dart';
import 'package:cw_xeqm/api/exceptions/wallet_restore_from_keys_exception.dart';
import 'package:cw_xeqm/api/exceptions/wallet_restore_from_seed_exception.dart';
import 'package:cw_xeqm/api/transaction_history.dart';
import 'package:cw_xeqm/api/wallet.dart';
import 'package:cw_xeqm/api/xeqm_bindings.dart' as xeqm;

/// XEQM network type passed to the native library (0 = mainnet).
const xeqmMainnet = 0;

Pointer<Void>? _wmPtr;
final Pointer<Void> wmPtr = Pointer.fromAddress((() {
  try {
    xeqm.WalletManagerFactory_setLogLevel(level: -1);
    _wmPtr ??= xeqm.WalletManagerFactory_getWalletManager();
    printV("xeqm wallet manager: $_wmPtr (${xeqm.version()})");
  } catch (e) {
    printV(e);
    rethrow;
  }
  return _wmPtr!.address;
})());

Map<String, Pointer<Void>> openedWalletsByPath = {};

void _checkStatus(Pointer<Void> w, Exception Function(String) toException) {
  if (w.address == 0) {
    throw toException(xeqm.WalletManager_errorString(wmPtr));
  }
  if (xeqm.Wallet_status(w) != 0) {
    throw toException(xeqm.Wallet_errorString(w));
  }
}

void createWalletSync(
    {required String path,
    required String password,
    required String language,
    String passphrase = ''}) {
  // XEQM's wallet API cannot create a new wallet with a seed passphrase (seed offset).
  if (passphrase.isNotEmpty) {
    throw WalletCreationException(
        message: 'XEQM does not support a seed passphrase when creating a wallet.');
  }
  txhistory = null;
  final newWptr = xeqm.WalletManager_createWallet(wmPtr,
      path: path, password: password, language: language, nettype: xeqmMainnet);
  _checkStatus(newWptr, (m) => WalletCreationException(message: m));

  wptr = newWptr;
  xeqm.Wallet_store(wptr!, path: path);
  openedWalletsByPath[path] = wptr!;
}

bool isWalletExistSync({required String path}) =>
    xeqm.WalletManager_walletExists(wmPtr, path: path);

void restoreWalletFromSeedSync(
    {required String path,
    required String password,
    required String seed,
    String passphrase = '',
    int restoreHeight = 0}) {
  final words = seed.trim().split(RegExp(r'\s+'));
  if (words.length != 25) {
    throw WalletRestoreFromSeedException(
        message: 'XEQM seeds have 25 words (got ${words.length}).');
  }
  txhistory = null;
  final newWptr = xeqm.WalletManager_recoveryWallet(wmPtr,
      path: path,
      password: password,
      mnemonic: words.join(' '),
      nettype: xeqmMainnet,
      restoreHeight: restoreHeight,
      kdfRounds: 1,
      seedOffset: passphrase);
  _checkStatus(newWptr, (m) => WalletRestoreFromSeedException(message: m));

  wptr = newWptr;
  xeqm.Wallet_setCacheAttribute(wptr!, key: "cakewallet.passphrase", value: passphrase);
  xeqm.Wallet_setCacheAttribute(wptr!, key: "cakewallet.seed", value: words.join(' '));
  openedWalletsByPath[path] = wptr!;
  xeqm.Wallet_store(wptr!, path: '');
}

/// Restores from address + private view key, and optionally the private spend key.
/// Without a spend key the wallet is view-only.
void restoreWalletFromKeysSync(
    {required String path,
    required String password,
    required String language,
    required String address,
    required String viewKey,
    required String spendKey,
    int restoreHeight = 0}) {
  txhistory = null;
  final newWptr = xeqm.WalletManager_createWalletFromKeys(wmPtr,
      path: path,
      password: password,
      language: language,
      nettype: xeqmMainnet,
      restoreHeight: restoreHeight,
      address: address,
      viewKey: viewKey,
      spendKey: spendKey,
      kdfRounds: 1);
  _checkStatus(newWptr, (m) => WalletRestoreFromKeysException(message: m));

  wptr = newWptr;
  openedWalletsByPath[path] = wptr!;
  xeqm.Wallet_store(wptr!, path: '');
}

String _lastOpenedWallet = "";

/// True when [password] opens the wallet's keys file. Cheap (Oxen's default of 1 KDF round) and
/// independent of whether the wallet is already open.
bool verifyWalletPassword({required String path, required String password}) {
  final keys = '$path.keys';
  if (!File(keys).existsSync()) return true;   // nothing to check against: let open() decide
  return xeqm.WalletManager_verifyWalletPassword(wmPtr,
      keysFileName: keys, password: password, noSpendKey: false, kdfRounds: 1);
}

void loadWallet({required String path, required String password}) {
  // Check the password first, every time. Wallets opened earlier in the session are kept in
  // openedWalletsByPath and were handed back without any check, so on desktop (wallet passwords
  // typed by the user) switching to one accepted any password, even an empty one.
  if (!verifyWalletPassword(path: path, password: password)) {
    throw WalletInvalidPasswordException();
  }
  if (openedWalletsByPath[path] != null) {
    txhistory = null;
    wptr = openedWalletsByPath[path]!;
    return;
  }
  if (wptr == null || path != _lastOpenedWallet) {
    if (wptr != null) {
      final addr = wptr!.address;
      Isolate.run(() {
        xeqm.Wallet_store(Pointer.fromAddress(addr), path: '');
      });
    }
    txhistory = null;
    final newWptr =
        xeqm.WalletManager_openWallet(wmPtr, path: path, password: password, nettype: xeqmMainnet);
    _lastOpenedWallet = path;
    _checkStatus(newWptr, (m) => WalletOpeningException(message: m));
    wptr = newWptr;
    openedWalletsByPath[path] = wptr!;
  }
}

/// Closes a wallet that is open at [path] (needed before renaming/deleting its files).
Future<void> closeWalletAtPath(String path) async {
  final w = openedWalletsByPath.remove(path);
  if (w == null) return;
  final wmaddr = wmPtr.address;
  final waddr = w.address;
  await Isolate.run(() {
    xeqm.WalletManager_closeWallet(Pointer.fromAddress(wmaddr),
        wallet: Pointer.fromAddress(waddr), store: true);
  });
  if (wptr?.address == waddr) wptr = null;
}

Future<void> createWallet(
        {required String path,
        required String password,
        required String language,
        String passphrase = ''}) async =>
    createWalletSync(path: path, password: password, language: language, passphrase: passphrase);

Future<void> restoreFromSeed(
        {required String path,
        required String password,
        required String seed,
        String passphrase = '',
        int restoreHeight = 0}) async =>
    restoreWalletFromSeedSync(
        path: path,
        password: password,
        seed: seed,
        passphrase: passphrase,
        restoreHeight: restoreHeight);

Future<void> restoreFromKeys(
        {required String path,
        required String password,
        required String language,
        required String address,
        required String viewKey,
        required String spendKey,
        int restoreHeight = 0}) async =>
    restoreWalletFromKeysSync(
        path: path,
        password: password,
        language: language,
        address: address,
        viewKey: viewKey,
        spendKey: spendKey,
        restoreHeight: restoreHeight);

Future<void> openWallet({required String path, required String password}) async =>
    loadWallet(path: path, password: password);

Future<bool> isWalletExist({required String path}) async => isWalletExistSync(path: path);

/// Deletes the wallet's cache and keys files (used when a restore needs to be redone).
void deleteWalletFiles(String path) {
  for (final p in [path, '$path.keys', '$path.address.txt']) {
    final f = File(p);
    if (f.existsSync()) f.deleteSync();
  }
}
