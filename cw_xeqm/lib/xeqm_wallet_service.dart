import 'package:cw_xeqm/api/exceptions/wallet_invalid_password_exception.dart';
import 'dart:io';

import "package:cw_core/exceptions/cake_exception.dart";
import 'package:cw_core/pathForWallet.dart';
import 'package:cw_core/utils/print_verbose.dart';
import 'package:cw_core/wallet_base.dart';
import 'package:cw_core/wallet_credentials.dart';
import 'package:cw_core/wallet_info.dart';
import 'package:cw_core/wallet_service.dart';
import 'package:cw_core/wallet_type.dart';
import 'package:cw_xeqm/api/wallet_manager.dart' as xeqm_wallet_manager;
import 'package:cw_xeqm/xeqm_wallet.dart';
import 'package:cw_xeqm/xeqm_wallet_utils.dart';

class XeqmNewWalletCredentials extends WalletCredentials {
  XeqmNewWalletCredentials({required String name, required this.language, String? password})
      : super(name: name, password: password);

  final String language;
}

class XeqmRestoreWalletFromSeedCredentials extends WalletCredentials {
  XeqmRestoreWalletFromSeedCredentials(
      {required String name,
      required this.mnemonic,
      this.passphrase = '',
      int height = 0,
      String? password})
      : super(name: name, password: password, height: height);

  final String mnemonic;
  final String passphrase;
}

class XeqmRestoreWalletFromKeysCredentials extends WalletCredentials {
  XeqmRestoreWalletFromKeysCredentials(
      {required String name,
      required String password,
      required this.language,
      required this.address,
      required this.viewKey,
      required this.spendKey,
      int height = 0})
      : super(name: name, password: password, height: height);

  final String language;
  final String address;
  final String viewKey;
  final String spendKey;
}

enum _OpenWalletTry { initial, cacheRestored, cacheRemoved }

class XeqmWalletService extends WalletService<
    XeqmNewWalletCredentials,
    XeqmRestoreWalletFromSeedCredentials,
    XeqmRestoreWalletFromKeysCredentials,
    XeqmNewWalletCredentials> {
  XeqmWalletService();

  @override
  WalletType getType() => WalletType.xeqm;

  Future<XeqmWallet> _initWallet(WalletInfo walletInfo, String password) async {
    final wallet = XeqmWallet(
        walletInfo: walletInfo,
        derivationInfo: await walletInfo.getDerivationInfo(),
        password: password);
    await wallet.init();
    return wallet;
  }

  @override
  Future<XeqmWallet> create(XeqmNewWalletCredentials credentials, {bool? isTestnet}) async {
    try {
      final path = await pathForWallet(name: credentials.name, type: getType());
      await xeqm_wallet_manager.createWallet(
          path: path, password: credentials.password!, language: credentials.language);
      return _initWallet(credentials.walletInfo!, credentials.password!);
    } catch (e) {
      printV('XeqmWalletService.create error: $e');
      rethrow;
    }
  }

  @override
  Future<bool> isWalletExit(String name) async {
    final path = await pathForWallet(name: name, type: getType());
    return xeqm_wallet_manager.isWalletExist(path: path);
  }

  @override
  Future<XeqmWallet> openWallet(String name, String password) =>
      _openWallet(name, password, _OpenWalletTry.initial);

  Future<XeqmWallet> _openWallet(String name, String password, _OpenWalletTry attempt) async {
    try {
      final path = await pathForWallet(name: name, type: getType());
      await xeqm_wallet_manager.openWallet(path: path, password: password);
      final walletInfo = await WalletInfo.get(name, getType());
      if (walletInfo == null) {
        throw WalletNotFoundException(name: name, type: getType());
      }
      return _initWallet(walletInfo, password);
    } catch (e) {
      printV('XeqmWalletService.openWallet ($attempt) error: $e');
      // A wrong password says nothing about the files: never restore or drop the cache for it.
      if (e is WalletInvalidPasswordException) rethrow;
      // Same recovery ladder as Cake's Monero wallet: restore the backup copy, then drop the
      // cache (the keys file is kept, the wallet rescans), then give up.
      switch (attempt) {
        case _OpenWalletTry.initial:
          await restoreOrResetXeqmWalletFiles(name);
          return _openWallet(name, password, _OpenWalletTry.cacheRestored);
        case _OpenWalletTry.cacheRestored:
          await removeXeqmCache(name);
          return _openWallet(name, password, _OpenWalletTry.cacheRemoved);
        case _OpenWalletTry.cacheRemoved:
          rethrow;
      }
    }
  }

  @override
  Future<void> remove(String wallet) async {
    final dirPath = await pathForWalletDir(name: wallet, type: getType());
    // Close first: a pending close would store the cache while the files are deleted.
    await xeqm_wallet_manager.closeWalletAtPath("$dirPath/$wallet");

    final dir = Directory(dirPath);
    if (dir.existsSync()) {
      await dir.delete(recursive: true);
    }

    final walletInfo = await WalletInfo.get(wallet, getType());
    if (walletInfo == null) {
      throw WalletNotFoundException(name: wallet);
    }
    await WalletInfo.delete(walletInfo);
  }

  @override
  Future<void> rename(String currentName, String password, String newName) async {
    final currentWalletInfo = await WalletInfo.get(currentName, getType());
    if (currentWalletInfo == null) {
      throw WalletNotFoundException(name: currentName);
    }
    final currentWallet = XeqmWallet(
        walletInfo: currentWalletInfo,
        derivationInfo: await currentWalletInfo.getDerivationInfo(),
        password: password);

    await currentWallet.renameWalletFiles(newName);

    final newWalletInfo = currentWalletInfo;
    newWalletInfo.id = WalletBase.idFor(newName, getType());
    newWalletInfo.name = newName;
    await newWalletInfo.save();
  }

  @override
  Future<XeqmWallet> restoreFromKeys(XeqmRestoreWalletFromKeysCredentials credentials,
      {bool? isTestnet}) async {
    try {
      final path = await pathForWallet(name: credentials.name, type: getType());
      await xeqm_wallet_manager.restoreFromKeys(
          path: path,
          password: credentials.password!,
          language: credentials.language,
          restoreHeight: credentials.height ?? 0,
          address: credentials.address,
          viewKey: credentials.viewKey,
          spendKey: credentials.spendKey);
      return _initWallet(credentials.walletInfo!, credentials.password!);
    } catch (e) {
      printV('XeqmWalletService.restoreFromKeys error: $e');
      rethrow;
    }
  }

  @override
  Future<XeqmWallet> restoreFromHardwareWallet(XeqmNewWalletCredentials credentials) {
    throw UnimplementedError("Restoring an XEQM wallet from a hardware wallet is not supported.");
  }

  @override
  Future<XeqmWallet> restoreFromSeed(XeqmRestoreWalletFromSeedCredentials credentials,
      {bool? isTestnet}) async {
    try {
      final path = await pathForWallet(name: credentials.name, type: getType());
      await xeqm_wallet_manager.restoreFromSeed(
          path: path,
          password: credentials.password!,
          passphrase: credentials.passphrase,
          seed: credentials.mnemonic,
          restoreHeight: credentials.height ?? 0);
      return _initWallet(credentials.walletInfo!, credentials.password!);
    } catch (e) {
      printV('XeqmWalletService.restoreFromSeed error: $e');
      rethrow;
    }
  }
}
