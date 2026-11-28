// Dart FFI smoke test: drives libxeqm_wallet2_api_c.so through the generated bindings
// (cw_xeqm/lib/api/xeqm_bindings.dart), exactly as cw_xeqm will.
// Run: LD_LIBRARY_PATH=<dir with .so> dart run bin/smoke.dart <empty-dir>
import 'dart:io';

import '../../../../cw_xeqm/lib/api/xeqm_bindings.dart' as xeqm;

int failures = 0;
void check(bool ok, String what) {
  print('  ${ok ? "ok  " : "FAIL"} $what');
  if (!ok) failures++;
}

void main(List<String> args) {
  final dir = args.isNotEmpty ? args[0] : Directory.systemTemp.createTempSync('xeqm').path;
  print('library: ${xeqm.version()}');
  xeqm.WalletManagerFactory_setLogLevel(level: -1);
  final wm = xeqm.WalletManagerFactory_getWalletManager();

  final w = xeqm.WalletManager_createWallet(wm,
      path: '$dir/dart_wallet', password: 'pw', language: 'English', nettype: 0);
  check(xeqm.Wallet_status(w) == 0, 'createWallet');
  final addr = xeqm.Wallet_address(w, accountIndex: 0, addressIndex: 0);
  print('  address: $addr');
  check(addr.startsWith('XEQ') && addr.length == 98, 'address XEQ..., 98 chars');
  final seed = xeqm.Wallet_seed(w);
  check(seed.split(' ').where((s) => s.isNotEmpty).length == 25, '25-word seed');
  check(xeqm.Wallet_addressValid(address: addr, nettype: 0), 'addressValid');
  check(xeqm.Wallet_amountFromString(amount: '2.25') == 2250000000, 'amountFromString 9 decimals');
  xeqm.Wallet_addSubaddress(w, accountIndex: 0, label: 'dart sub');
  check(xeqm.Wallet_getSubaddressLabel(w, accountIndex: 0, addressIndex: 1) == 'dart sub',
      'subaddress label (string in + out)');
  final lis = xeqm.cw_getWalletListener(w);
  check(lis.address != 0, 'listener');
  check(xeqm.WalletManager_closeWallet(wm, wallet: w, store: true), 'closeWallet');

  final r = xeqm.WalletManager_recoveryWallet(wm,
      path: '$dir/dart_restored', password: 'pw', mnemonic: seed, nettype: 0,
      restoreHeight: 0, kdfRounds: 1, seedOffset: '');
  check(xeqm.Wallet_status(r) == 0 &&
          xeqm.Wallet_address(r, accountIndex: 0, addressIndex: 0) == addr,
      'restore from seed gives same address');
  xeqm.WalletManager_closeWallet(wm, wallet: r, store: false);

  print(failures == 0 ? 'DART FFI SMOKE: PASS' : 'DART FFI SMOKE: FAIL ($failures)');
  exit(failures == 0 ? 0 : 1);
}
