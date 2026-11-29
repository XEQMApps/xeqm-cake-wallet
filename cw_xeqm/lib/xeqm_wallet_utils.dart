// Wallet file backup/restore helpers for XEQM wallets.
//
// These mirror cw_core/lib/monero_wallet_utils.dart, which hard-codes WalletType.monero paths
// (so it would back up / reset a *Monero* wallet with the same name). These use the XEQM
// wallet directory: <app>/wallets/xeqm/<name>/<name>{,.keys,.address.txt}.
import 'dart:io';

import 'package:cw_core/monero_wallet_utils.dart' show backupFileName;
import 'package:cw_core/pathForWallet.dart';
import 'package:cw_core/wallet_type.dart';

const _type = WalletType.xeqm;

Future<List<String>> _walletFiles(String name) async {
  final path = await pathForWallet(name: name, type: _type);
  return [path, '$path.keys', '$path.address.txt'];
}

Future<void> backupXeqmWalletFiles(String name) async {
  for (final p in await _walletFiles(name)) {
    final f = File(p);
    final backup = backupFileName(p);
    if (f.existsSync() && !File(backup).existsSync()) {
      await f.copy(backup);
    }
  }
}

Future<bool> xeqmBackupFilesExist(String name) async {
  for (final p in await _walletFiles(name)) {
    if (!File(backupFileName(p)).existsSync()) return false;
  }
  return true;
}

Future<void> restoreXeqmWalletFiles(String name) async {
  for (final p in await _walletFiles(name)) {
    final backup = File(backupFileName(p));
    if (backup.existsSync()) await backup.copy(p);
  }
}

/// Deletes the wallet cache (sync state, tx history). The keys file is kept, so the wallet
/// can still be opened and will rescan. Notes and tx keys stored in the cache are lost.
Future<void> removeXeqmCache(String name) async {
  final path = await pathForWallet(name: name, type: _type);
  final cache = File(path);
  if (cache.existsSync()) cache.deleteSync();
}

Future<void> resetXeqmCache(String name) async {
  await removeXeqmCache(name);
  final path = await pathForWallet(name: name, type: _type);
  final backup = File(backupFileName(path));
  if (backup.existsSync()) await backup.copy(path);
}

Future<void> restoreOrResetXeqmWalletFiles(String name) async {
  if (await xeqmBackupFilesExist(name)) {
    await removeXeqmCache(name);
    await restoreXeqmWalletFiles(name);
  }
}

/// Estimated XEQM block height for a date. A safety margin of 1 day is subtracted so a
/// restore never starts after the wallet's first transaction.
///
/// Anchored on the real XEQM mainnet (block headers from pn-1.xeqmlabs.com, 2026-11-28):
///   block 1       2026-05-06 18:39 UTC (1778092743)  -- chain start
///   block 100000  2026-07-15 02:02 UTC (1784080921)
///   block 250000  2026-10-27 05:34 UTC (1793079252)
///   block 297500  2026-11-29 05:14 UTC (1795929253)
/// i.e. a steady 1 block / minute after the first ~1000 blocks.
/// NOT xeqm-core's mainnet.h HEIGHT_ESTIMATE anchor (32322 @ 2024-03-11): that one predicts
/// ~1.45M for late 2026 while the real chain is ~297k, and a too-high restore height makes
/// the wallet skip every block (shows synced with 0 balance).
int getXeqmHeightByDate({required DateTime date}) {
  const genesisTimestamp = 1778092743;
  const anchorHeight = 250000;
  const anchorTimestamp = 1793079252;
  const blockSeconds = 60;
  const marginBlocks = 1440;
  final ts = date.millisecondsSinceEpoch ~/ 1000;
  if (ts <= genesisTimestamp) return 0;
  final height = anchorHeight + (ts - anchorTimestamp) ~/ blockSeconds - marginBlocks;
  return height < 0 ? 0 : height;
}
