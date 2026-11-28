import 'dart:ffi';

import 'package:cw_xeqm/api/wallet.dart';
import 'package:cw_xeqm/api/xeqm_bindings.dart' as xeqm;

/// The currently open XEQM wallet (native `Wallet::Wallet*`).
Pointer<Void>? wptr = null;

int _wlptrForW = 0;
Pointer<Void>? _wlptr = null;

/// The Cake wallet listener installed on the current wallet (one per wallet, see xeqm_c).
Pointer<Void> getWlptr() {
  if (wptr!.address == _wlptrForW) return _wlptr!;
  _wlptrForW = wptr!.address;
  _wlptr = xeqm.cw_getWalletListener(wptr!);
  return _wlptr!;
}

Pointer<Void>? subaddressAccount;

bool isUpdating = false;

void refreshAccounts() {
  if (wptr == null) return;

  try {
    isUpdating = true;
    subaddressAccount = xeqm.Wallet_subaddressAccount(wptr!);
    xeqm.SubaddressAccount_refresh(subaddressAccount!);
    isUpdating = false;
  } catch (e) {
    isUpdating = false;
    rethrow;
  }
}

List<Pointer<Void>> getAllAccount() {
  if (wptr == null) return [];
  refreshAccounts();
  final size = xeqm.SubaddressAccount_getAll_size(subaddressAccount!);
  if (size == 0) {
    xeqm.Wallet_addSubaddressAccount(wptr!, label: '');
    return getAllAccount();
  }
  return List.generate(size, (index) {
    return xeqm.SubaddressAccount_getAll_byIndex(subaddressAccount!, index: index);
  });
}

String accountRowLabel(Pointer<Void> row) => xeqm.SubaddressAccountRow_getLabel(row);

int accountRowId(Pointer<Void> row) => xeqm.SubaddressAccountRow_getRowId(row);

void addAccountSync({required String label}) {
  xeqm.Wallet_addSubaddressAccount(wptr!, label: label);
}

void setLabelForAccountSync({required int accountIndex, required String label}) {
  refreshAccounts();
  xeqm.SubaddressAccount_setLabel(subaddressAccount!, accountIndex: accountIndex, label: label);
}

Future<void> addAccount({required String label}) async {
  addAccountSync(label: label);
  await store();
}

Future<void> setLabelForAccount({required int accountIndex, required String label}) async {
  setLabelForAccountSync(accountIndex: accountIndex, label: label);
  await store();
}
