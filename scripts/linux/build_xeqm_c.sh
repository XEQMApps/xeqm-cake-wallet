#!/bin/bash
# Plan step A2: build libxeqm_wallet2_api_c.so (our C wrapper) against XEQM's libwallet_merged.a,
# check its exported symbols, run the C test, and copy it to scripts/xeqm_c/release/<target>/.
# Runs INSIDE Cake's builder image, after build_xeqm.sh (A1).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TARGET="${TARGET:-x86_64-linux-gnu}"
SRC="$ROOT/scripts/xeqm_core_src"
CORE_BUILD="$SRC/build/$TARGET"
BUILD="$ROOT/xeqm_c/build/$TARGET"
OUT="$ROOT/scripts/xeqm_c/release/$TARGET"
JOBS="${JOBS:-$(n=$(nproc); [ "$n" -gt 2 ] && echo $((n - 2)) || echo 1)}"

echo "==> [A2] $(date -u +%T) configure + build wrapper"
cmake -S "$ROOT/xeqm_c" -B "$BUILD" -DCMAKE_BUILD_TYPE=Release \
  -DXEQM_CORE_SRC="$SRC" -DXEQM_CORE_BUILD="$CORE_BUILD"
cmake --build "$BUILD" -j "$JOBS"

SO="$BUILD/libxeqm_wallet2_api_c.so"
echo "==> [A2] $(date -u +%T) exported symbols check"
bad=$(nm -D --defined-only "$SO" | awk '{print $3}' | grep -vE '^XEQM_' || true)
if [ -n "$bad" ]; then
  echo "unexpected exported symbols:"; echo "$bad" | head -20; exit 1
fi
echo "exported XEQM_ functions: $(nm -D --defined-only "$SO" | grep -c ' XEQM_')"
echo "runtime deps:"; ldd "$SO" | sed 's/^/  /'

echo "==> [A2] $(date -u +%T) C test"
TMPW="$(mktemp -d)"
"$BUILD/a2_test" "$TMPW"
rm -rf "$TMPW"

mkdir -p "$OUT"
cp "$SO" "$OUT/"
echo "==> [A2] $(date -u +%T) DONE: $OUT/libxeqm_wallet2_api_c.so ($(du -h "$OUT/libxeqm_wallet2_api_c.so" | cut -f1))"
