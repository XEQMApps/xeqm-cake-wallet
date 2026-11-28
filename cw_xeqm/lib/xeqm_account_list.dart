import 'package:cw_core/utils/print_verbose.dart';
import 'package:cw_core/xeqm_amount_format.dart';
import 'package:mobx/mobx.dart';
import 'package:cw_core/account.dart';
import 'package:cw_xeqm/api/account_list.dart' as account_list;
import 'package:cw_xeqm/api/xeqm_bindings.dart' as xeqm;

part 'xeqm_account_list.g.dart';

class XeqmAccountList = XeqmAccountListBase with _$XeqmAccountList;

abstract class XeqmAccountListBase with Store {
  XeqmAccountListBase()
      : accounts = ObservableList<Account>(),
        _isRefreshing = false,
        _isUpdating = false {
    refresh();
  }

  @observable
  ObservableList<Account> accounts;
  bool _isRefreshing;
  bool _isUpdating;

  void update() async {
    if (_isUpdating) {
      return;
    }

    try {
      _isUpdating = true;
      refresh();
      final accounts = getAll();

      if (accounts.isNotEmpty) {
        this.accounts.clear();
        this.accounts.addAll(accounts);
      }

      _isUpdating = false;
    } catch (e) {
      _isUpdating = false;
      rethrow;
    }
  }

  List<Account> getAll() => account_list.getAllAccount().map((accountRow) {
        final balance = xeqm.SubaddressAccountRow_getUnlockedBalance(accountRow);

        return Account(
          id: xeqm.SubaddressAccountRow_getRowId(accountRow),
          label: xeqm.SubaddressAccountRow_getLabel(accountRow),
          balance: xeqmAmountToString(amount: xeqm.Wallet_amountFromString(amount: balance)),
        );
      }).toList();

  Future<void> addAccount({required String label}) async {
    await account_list.addAccount(label: label);
    update();
  }

  Future<void> setLabelAccount({required int accountIndex, required String label}) async {
    await account_list.setLabelForAccount(accountIndex: accountIndex, label: label);
    update();
  }

  void refresh() {
    if (_isRefreshing) {
      return;
    }

    try {
      _isRefreshing = true;
      account_list.refreshAccounts();
      _isRefreshing = false;
    } catch (e) {
      _isRefreshing = false;
      printV(e);
      rethrow;
    }
  }
}
