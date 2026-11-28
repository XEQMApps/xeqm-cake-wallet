#!/bin/bash
# Plan step A8 (part 2): build the Cake Wallet Linux app with XEQM enabled.
# Runs INSIDE Cake's builder image as root (Flutter lives in /root/flutter); the host launcher
# (scripts/xeqm/docker_build_linux_xeqm.sh) chowns the repo back afterwards.
# Same order as Cake's CI (.github/workflows/pr_test_build_linux.yml).
# Requires: Cake's native libs already in the repo (baseline phase 1) and
# scripts/xeqm_c/release/<triplet>/libxeqm_wallet2_api_c.so (A1 + A2).
set -euo pipefail
export PATH=$PATH:/root/flutter/bin
# The repo must be mounted at the SAME path as on the host: CMake's cache in build/linux and
# Dart's package_config store absolute paths (a different mount point breaks `flutter build`).
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

step() { echo; echo "==> [A8] $(date -u +%T) $*"; }

step "A app_env + app_config (Linux flags include --xeqm)"
(cd scripts/linux && source ./app_env.sh cakewallet && ./app_config.sh)
grep -q "cw_xeqm" pubspec.yaml || { echo "cw_xeqm missing from pubspec.yaml"; exit 1; }
grep -q "WalletType.xeqm" lib/wallet_types.g.dart || { echo "xeqm missing from wallet types"; exit 1; }

step "B flutter pub get"
flutter pub get

step "C model_generator (code generation for all cw_* packages incl. cw_xeqm, then the app)"
./model_generator.sh

step "D localization + secrets (existing secrets are kept)"
dart run tool/generate_localization.dart
dart run tool/generate_new_secrets.dart

step "E compile graphics (res/pictures -> assets/new-ui, incl. the XEQM icon)"
./compile_graphics.sh

step "F flutter build linux --release"
flutter build linux --dart-define=hasDevOptions=true --release

step "G verify bundle"
B=build/linux/x64/release/bundle
ls -la "$B/cake_wallet" "$B/lib/libxeqm_wallet2_api_c.so" "$B/lib/libmonero_wallet2_api_c.so"
ls -la "$B/data/flutter_assets/assets/new-ui/crypto_full_icons/xeqm.svg.vec" \
       "$B/data/flutter_assets/assets/xeqm_node_list.yml"
missing=$(ldd "$B/lib/libxeqm_wallet2_api_c.so" | grep "not found" || true)
[ -z "$missing" ] || { echo "missing libs: $missing"; exit 1; }
step "DONE"
