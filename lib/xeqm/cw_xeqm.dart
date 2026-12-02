part of 'xeqm.dart';

class CWXeqmAccountList extends XeqmAccountList {
  CWXeqmAccountList(this._wallet);

  final Object _wallet;

  @override
  @computed
  ObservableList<Account> get accounts {
    final xeqmWallet = _wallet as XeqmWallet;
    final accounts = xeqmWallet.walletAddresses.accountList.accounts
        .map((acc) => Account(id: acc.id, label: acc.label, balance: acc.balance))
        .toList();
    return ObservableList<Account>.of(accounts);
  }

  @override
  void update(Object wallet) => (wallet as XeqmWallet).walletAddresses.accountList.update();

  @override
  void refresh(Object wallet) => (wallet as XeqmWallet).walletAddresses.accountList.refresh();

  @override
  List<Account> getAll(Object wallet) => (wallet as XeqmWallet)
      .walletAddresses
      .accountList
      .getAll()
      .map((acc) => Account(id: acc.id, label: acc.label, balance: acc.balance))
      .toList();

  @override
  Future<void> addAccount(Object wallet, {required String label}) async =>
      (wallet as XeqmWallet).walletAddresses.accountList.addAccount(label: label);

  @override
  Future<void> setLabelAccount(Object wallet,
      {required int accountIndex, required String label}) async {
    final xeqmWallet = wallet as XeqmWallet;
    await xeqmWallet.walletAddresses.accountList
        .setLabelAccount(accountIndex: accountIndex, label: label);
    if (accountIndex == xeqmWallet.walletAddresses.account?.id) {
      xeqmWallet.walletAddresses.account = xeqm_account.Account(
          id: accountIndex, label: label, balance: xeqmWallet.walletAddresses.account!.balance);
    }
  }
}

class CWXeqmSubaddressList extends XeqmSubaddressList {
  CWXeqmSubaddressList(this._wallet);

  final Object _wallet;

  @override
  @computed
  ObservableList<XeqmSubaddress> get subaddresses {
    final xeqmWallet = _wallet as XeqmWallet;
    final subAddresses = xeqmWallet.walletAddresses.subaddressList.subaddresses
        .map((sub) => XeqmSubaddress(
            id: sub.id,
            address: sub.address,
            label: sub.label,
            received: sub.balance,
            txCount: sub.txCount))
        .toList();
    return ObservableList<XeqmSubaddress>.of(subAddresses);
  }

  @override
  void update(Object wallet, {required int accountIndex}) =>
      (wallet as XeqmWallet).walletAddresses.subaddressList.update(accountIndex: accountIndex);

  @override
  void refresh(Object wallet, {required int accountIndex}) =>
      (wallet as XeqmWallet).walletAddresses.subaddressList.refresh(accountIndex: accountIndex);

  @override
  List<XeqmSubaddress> getAll(Object wallet) => (wallet as XeqmWallet)
      .walletAddresses
      .subaddressList
      .getAll()
      .map((sub) => XeqmSubaddress(id: sub.id, label: sub.label, address: sub.address))
      .toList();

  @override
  Future<void> addSubaddress(Object wallet,
          {required int accountIndex, required String label}) async =>
      (wallet as XeqmWallet)
          .walletAddresses
          .subaddressList
          .addSubaddress(accountIndex: accountIndex, label: label);

  @override
  Future<void> setLabelSubaddress(Object wallet,
          {required int accountIndex, required int addressIndex, required String label}) async =>
      (wallet as XeqmWallet).walletAddresses.subaddressList.setLabelSubaddress(
          accountIndex: accountIndex, addressIndex: addressIndex, label: label);
}

class CWXeqmWalletDetails extends XeqmWalletDetails {
  CWXeqmWalletDetails(this._wallet);

  final Object _wallet;

  @computed
  @override
  Account get account {
    final acc = (_wallet as XeqmWallet).walletAddresses.account;
    return Account(id: acc!.id, label: acc.label, balance: acc.balance);
  }
}

/// XEQM "Tip XEQMApps" switch; on unless the user turned it off.
bool _xeqmTipEnabled() {
  try {
    return getIt.get<SharedPreferences>().getBool(PreferencesKey.xeqmTipEnabled) ?? true;
  } catch (_) {
    return true;
  }
}

class CWXeqm extends Xeqm {
  @override
  XeqmAccountList getAccountList(Object wallet) => CWXeqmAccountList(wallet);

  @override
  Money getAccountFullBalance(int accountIndex) => Money.fromInt(
        xeqm_wallet_api.getFullBalance(accountIndex: accountIndex),
        CryptoCurrency.xeqm,
      );

  @override
  XeqmSubaddressList getSubaddressList(Object wallet) => CWXeqmSubaddressList(wallet);

  @override
  TransactionHistoryBase getTransactionHistory(Object wallet) =>
      (wallet as XeqmWallet).transactionHistory;

  @override
  XeqmWalletDetails getXeqmWalletDetails(Object wallet) => CWXeqmWalletDetails(wallet);

  @override
  int getHeightByDate({required DateTime date}) => getXeqmHeightByDate(date: date);

  @override
  TransactionPriority getDefaultTransactionPriority() => MoneroTransactionPriority.automatic;

  @override
  TransactionPriority getXeqmTransactionPrioritySlow() => MoneroTransactionPriority.slow;

  @override
  TransactionPriority getXeqmTransactionPriorityAutomatic() => MoneroTransactionPriority.automatic;

  @override
  TransactionPriority deserializeXeqmTransactionPriority({required int raw}) =>
      MoneroTransactionPriority.deserialize(raw: raw);

  @override
  List<TransactionPriority> getTransactionPriorities() => MoneroTransactionPriority.all;

  @override
  List<String> getXeqmWordList(String language) {
    switch (language.toLowerCase()) {
      case 'english':
        return EnglishMnemonics.words;
      case 'chinese (simplified)':
        return ChineseSimplifiedMnemonics.words;
      case 'dutch':
        return DutchMnemonics.words;
      case 'german':
        return GermanMnemonics.words;
      case 'japanese':
        return JapaneseMnemonics.words;
      case 'portuguese':
        return PortugueseMnemonics.words;
      case 'russian':
        return RussianMnemonics.words;
      case 'spanish':
        return SpanishMnemonics.words;
      case 'french':
        return FrenchMnemonics.words;
      case 'italian':
        return ItalianMnemonics.words;
      default:
        return EnglishMnemonics.words;
    }
  }

  @override
  bool isAddressValid(String address) =>
      xeqm_bindings.Wallet_addressValid(address: address, nettype: 0);

  @override
  Future<int> getCurrentHeight() async => xeqm_wallet_api.getCurrentHeight();

  @override
  (int, int) getTotalBalances(Object wallet) {
    final w = wallet as XeqmWallet;
    return (w.totalFullBalance, w.totalUnlockedBalance);
  }

  @override
  (int, int) getSyncHeights(Object wallet) {
    final w = wallet as XeqmWallet;
    return (w.walletHeight, w.nodeHeight);
  }

  @override
  WalletCredentials createXeqmRestoreWalletFromKeysCredentials(
          {required String name,
          required String spendKey,
          required String viewKey,
          required String address,
          required String password,
          required String language,
          required int height}) =>
      XeqmRestoreWalletFromKeysCredentials(
          name: name,
          spendKey: spendKey,
          viewKey: viewKey,
          address: address,
          password: password,
          language: language,
          height: height);

  @override
  WalletCredentials createXeqmRestoreWalletFromSeedCredentials(
          {required String name,
          required String password,
          required String passphrase,
          required int height,
          required String mnemonic}) =>
      XeqmRestoreWalletFromSeedCredentials(
          name: name,
          password: password,
          passphrase: passphrase,
          height: height,
          mnemonic: mnemonic);

  @override
  WalletCredentials createXeqmNewWalletCredentials(
          {required String name, required String language, String? password}) =>
      XeqmNewWalletCredentials(name: name, password: password, language: language);

  @override
  Map<String, String> getKeys(Object wallet) {
    final keys = (wallet as XeqmWallet).keys;
    return <String, String>{
      'privateSpendKey': keys.privateSpendKey,
      'privateViewKey': keys.privateViewKey,
      'publicSpendKey': keys.publicSpendKey,
      'publicViewKey': keys.publicViewKey,
      'passphrase': keys.passphrase
    };
  }

  @override
  int? getRestoreHeight(Object wallet) => (wallet as XeqmWallet).restoreHeight;

  @override
  Object createXeqmTransactionCreationCredentials(
          {required List<Output> outputs, required TransactionPriority priority}) =>
      XeqmTransactionCreationCredentials(
          outputs: outputs
              .map((out) => OutputInfo(
                    fiatAmount: out.fiatAmount,
                    cryptoAmount: out.cryptoAmountMoney,
                    address: out.address,
                    note: out.note,
                    sendAll: out.sendAll,
                    extractedAddress: out.extractedAddress,
                    isParsedAddress: out.isParsedAddress,
                  ))
              .toList(),
          priority: priority as MoneroTransactionPriority,
          includeTip: _xeqmTipEnabled());

  @override
  Object createXeqmTransactionCreationCredentialsRaw(
          {required List<OutputInfo> outputs, required TransactionPriority priority}) =>
      XeqmTransactionCreationCredentials(
          outputs: outputs,
          priority: priority as MoneroTransactionPriority,
          includeTip: _xeqmTipEnabled());

  @override
  String formatterXeqmAmountToString({required int amount}) => xeqmAmountToString(amount: amount);

  @override
  double formatterXeqmAmountToDouble({required int amount}) => xeqmAmountToDouble(amount: amount);

  @override
  int formatterXeqmParseAmount({required String amount}) => xeqmParseAmount(amount: amount);

  @override
  Account getCurrentAccount(Object wallet) {
    final acc = (wallet as XeqmWallet).walletAddresses.account;
    return Account(id: acc!.id, label: acc.label, balance: acc.balance);
  }

  @override
  void setCurrentAccount(Object wallet, int id, String label, String? balance) {
    (wallet as XeqmWallet).walletAddresses.account =
        xeqm_account.Account(id: id, label: label, balance: balance);
  }

  @override
  int getTransactionInfoAccountId(TransactionInfo tx) => (tx as XeqmTransactionInfo).accountIndex;

  @override
  WalletService createXeqmWalletService() => XeqmWalletService();

  @override
  String getTransactionAddress(Object wallet, int accountIndex, int addressIndex) =>
      (wallet as XeqmWallet).getTransactionAddress(accountIndex, addressIndex);

  @override
  String getSubaddressLabel(Object wallet, int accountIndex, int addressIndex) =>
      (wallet as XeqmWallet).getSubaddressLabel(accountIndex, addressIndex);

  @override
  Map<String, String> pendingTransactionInfo(Object transaction) {
    final ptx = transaction as PendingXeqmTransaction;
    return {'id': ptx.id, 'hex': ptx.hex, 'key': ptx.txKey};
  }
}
