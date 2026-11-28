import 'package:cw_xeqm/api/account_list.dart';
import 'package:cw_xeqm/api/transaction_history.dart';
import 'package:cw_xeqm/api/wallet.dart';
import 'package:cw_xeqm/api/xeqm_bindings.dart' as xeqm;

bool isUpdating = false;

class SubaddressInfoMetadata {
  SubaddressInfoMetadata({required this.accountIndex});
  int accountIndex;
}

SubaddressInfoMetadata? subaddress = null;

void refreshSubaddresses({required int accountIndex}) {
  try {
    isUpdating = true;
    subaddress = SubaddressInfoMetadata(accountIndex: accountIndex);
    isUpdating = false;
  } catch (e) {
    isUpdating = false;
    rethrow;
  }
}

class Subaddress {
  Subaddress({
    required this.addressIndex,
    required this.accountIndex,
    required this.txCount,
    required this.received,
  });
  late String address = getAddress(accountIndex: accountIndex, addressIndex: addressIndex);
  final int addressIndex;
  final int accountIndex;
  String get label => xeqm.Wallet_getSubaddressLabel(wptr!,
      accountIndex: accountIndex, addressIndex: addressIndex);
  final int txCount;
  final int received;
}

class TinyTransactionDetails {
  TinyTransactionDetails({required this.address, required this.amount});
  final List<String> address;
  final int amount;
}

int lastWptr = 0;
int lastTxCount = -1;
List<TinyTransactionDetails> ttDetails = [];

List<Subaddress> getAllSubaddresses() {
  txhistory = xeqm.Wallet_history(wptr!);
  final txCount = xeqm.TransactionHistory_count(txhistory!);
  if (lastTxCount != txCount || lastWptr != wptr!.address) {
    final List<TinyTransactionDetails> newttDetails = [];
    lastTxCount = txCount;
    lastWptr = wptr!.address;
    for (var i = 0; i < txCount; i++) {
      final tx = xeqm.TransactionHistory_transaction(txhistory!, index: i);
      if (xeqm.TransactionInfo_direction(tx) != 0) continue; // only incoming counts as received
      final subaddrs = xeqm.TransactionInfo_subaddrIndex(tx).split(xeqm.xeqmSeparator);
      final account = xeqm.TransactionInfo_subaddrAccount(tx);
      newttDetails.add(TinyTransactionDetails(
        address: [
          for (final s in subaddrs)
            getAddress(accountIndex: account, addressIndex: int.tryParse(s) ?? 0)
        ],
        amount: xeqm.TransactionInfo_amount(tx),
      ));
    }
    ttDetails
      ..clear()
      ..addAll(newttDetails);
  }
  final size = xeqm.Wallet_numSubaddresses(wptr!, accountIndex: subaddress!.accountIndex);
  final list = List.generate(size, (index) {
    final address = getAddress(accountIndex: subaddress!.accountIndex, addressIndex: index);
    final matching = ttDetails.where((element) => element.address.contains(address)).toList();
    final received = matching.fold<int>(0, (sum, e) => sum + e.amount);
    return Subaddress(
      accountIndex: subaddress!.accountIndex,
      addressIndex: index,
      received: received,
      txCount: matching.length,
    );
  }).reversed.toList();
  if (list.isEmpty) {
    list.add(Subaddress(
        addressIndex: 0, accountIndex: subaddress!.accountIndex, txCount: 0, received: 0));
  }
  return list;
}

void addSubaddressSync({required int accountIndex, required String label}) {
  xeqm.Wallet_addSubaddress(wptr!, accountIndex: accountIndex, label: label);
  refreshSubaddresses(accountIndex: accountIndex);
}

int numSubaddresses(int subaccountIndex) =>
    xeqm.Wallet_numSubaddresses(wptr!, accountIndex: subaccountIndex);

void setLabelForSubaddressSync(
    {required int accountIndex, required int addressIndex, required String label}) {
  xeqm.Wallet_setSubaddressLabel(wptr!,
      accountIndex: accountIndex, addressIndex: addressIndex, label: label);
}

Future<void> addSubaddress({required int accountIndex, required String label}) async {
  addSubaddressSync(accountIndex: accountIndex, label: label);
  await store();
}

Future<void> setLabelForSubaddress(
    {required int accountIndex, required int addressIndex, required String label}) async {
  setLabelForSubaddressSync(accountIndex: accountIndex, addressIndex: addressIndex, label: label);
  await store();
}
