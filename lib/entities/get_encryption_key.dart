import 'dart:io';

import 'package:cake_wallet/core/secure_storage.dart';
import 'package:cw_core/cake_hive.dart';
import 'package:cw_core/root_dir.dart';

const _storageKey = 'transactionDescriptionsBoxKey';

/// Encryption key of the encrypted Hive boxes (transaction notes, exchange orders and trades).
///
/// Linux builds use a FakeSecureStorage that forgets everything, so a fresh key used to be
/// generated at every start and the previous session's boxes were wiped as "corrupted"
/// (audit C-M4). On Linux the key is therefore kept in a private file (0600) in Cake's data
/// folder instead. Other platforms keep using secure storage.
Future<List<int>> getEncryptionKey(
    {required String forKey, required SecureStorage secureStorage}) async {
  if (Platform.isLinux) {
    return _linuxFileKey();
  }

  final stringifiedKey = await secureStorage.read(key: _storageKey);
  List<int> key;

  if (stringifiedKey == null) {
    key = CakeHive.generateSecureKey();
    await secureStorage.write(key: _storageKey, value: key.join(','));
  } else {
    key = _parse(stringifiedKey);
  }

  return key;
}

List<int> _parse(String stringified) => stringified.split(',').map((i) => int.parse(i)).toList();

Future<List<int>> _linuxFileKey() async {
  final dir = await getAppDir();
  final file = File('${dir.path}/.hive_box_key');

  if (file.existsSync()) {
    final key = _parse(file.readAsStringSync().trim());
    if (key.length == 32) {
      return key;
    }
  }

  final key = CakeHive.generateSecureKey();
  final tmp = File('${file.path}.tmp');
  // Create the file private before the key is written to it.
  tmp.writeAsStringSync('');
  await Process.run('chmod', ['600', tmp.path]);
  tmp.writeAsStringSync(key.join(','), flush: true);
  tmp.renameSync(file.path);
  return key;
}
