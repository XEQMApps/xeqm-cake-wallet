#!/bin/bash
# Static check of the whole app with XEQM enabled (no build): configure (Linux flags incl. --xeqm),
# pub get, codegen for cw_xeqm, then `flutter analyze`. Runs INSIDE the builder image as root;
# the caller chowns the repo back. Output: list of analyzer errors/warnings.
set -uo pipefail
export PATH=$PATH:/root/flutter/bin
cd /w/scripts/linux
source ./app_env.sh cakewallet >/dev/null
./app_config.sh > /tmp/app_config.log 2>&1 || { echo "app_config failed"; tail -30 /tmp/app_config.log; exit 1; }
cd /w
grep -q "cw_xeqm" pubspec.yaml && echo "pubspec: cw_xeqm present" || echo "pubspec: cw_xeqm MISSING"
grep -q "WalletType.xeqm" lib/wallet_types.g.dart && echo "wallet_types: xeqm present"
flutter pub get > /tmp/pubget.log 2>&1 || { echo "pub get failed"; tail -30 /tmp/pubget.log; exit 1; }
(cd cw_xeqm && flutter pub get >/dev/null 2>&1 && dart run build_runner build --delete-conflicting-outputs >/dev/null 2>&1; echo "cw_xeqm codegen: $?")
flutter analyze --no-pub --no-fatal-infos --no-fatal-warnings lib cw_xeqm/lib cw_core/lib > /w/scripts/xeqm/logs/analyze_full.log 2>&1
echo "analyze summary: $(tail -1 /w/scripts/xeqm/logs/analyze_full.log)"
grep -E "^\s+error " /w/scripts/xeqm/logs/analyze_full.log | grep -vE "\.g\.dart|lib/(decred/cw_decred|zano/cw_zano)\.dart"
echo "--- warnings:"
grep -E "^\s+warning " /w/scripts/xeqm/logs/analyze_full.log | grep -v "\.g\.dart" | grep -i "xeqm" | head -40
