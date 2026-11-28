#!/bin/bash
# Plan step A1: build XEQM's wallet library (libwallet_merged.a) for Linux x86_64.
# Runs INSIDE Cake's builder image (see scripts/xeqm/docker_build_xeqm.sh), so XEQM is
# compiled with the same toolchain as the rest of the Cake Linux build.
#
# Source: scripts/xeqm_core_src (git clone + submodules), which must match xeqm-core/.
# Output: scripts/xeqm_core_src/build/x86_64-linux-gnu/src/wallet/api/libwallet_merged.a
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SRC="$ROOT/scripts/xeqm_core_src"
TARGET="${TARGET:-x86_64-linux-gnu}"
BUILD="$SRC/build/$TARGET"

# Leave 2 CPUs free for the dev environment (nproc already reflects any cgroup CPU limit).
JOBS="${JOBS:-$(n=$(nproc); [ "$n" -gt 2 ] && echo $((n - 2)) || echo 1)}"

echo "==> [A1] $(date -u +%T) checking xeqm-core/ vs build tree"
bash "$ROOT/scripts/xeqm/check_core_sync.sh"

echo "==> [A1] $(date -u +%T) configure ($TARGET, jobs=$JOBS)"
cmake -S "$SRC" -B "$BUILD" \
  -DCMAKE_BUILD_TYPE=Release \
  -DBUILD_STATIC_DEPS=ON \
  -DSTATIC=ON \
  -DARCH=x86-64 \
  -DBUILD_TESTS=OFF \
  -DBUILD_DOCUMENTATION=OFF \
  -DUSE_LTO=OFF \
  -DUSE_JEMALLOC=OFF \
  -DUSE_READLINE=OFF \
  -DUSE_DEVICE_TREZOR=OFF \
  -DBoost_NO_BOOST_CMAKE=ON

echo "==> [A1] $(date -u +%T) build wallet_merged"
cmake --build "$BUILD" --target wallet_merged -j "$JOBS"

LIB="$BUILD/src/wallet/api/libwallet_merged.a"
[ -f "$LIB" ] || { echo "==> [A1] FAILED: $LIB not produced"; exit 1; }
ls -la "$LIB"

echo "==> [A1] $(date -u +%T) smoke test: link and create an offline mainnet wallet"
SMOKE="$BUILD/a1_smoke"
# XEQM's wallet_merged omits hidapi/libusb (used by its Ledger code in src/device) on Linux,
# so link the copies its static-deps build produced. Android/iOS builds don't use HIDAPI.
EXTRA_LIBS=""
for l in libhidapi-libusb.a libusb-1.0.a; do
  [ -f "$BUILD/static-deps/lib/$l" ] && EXTRA_LIBS="$EXTRA_LIBS $BUILD/static-deps/lib/$l"
done
g++ -std=c++20 -O1 -o "$SMOKE" "$ROOT/xeqm_c/test/a1_smoke.cpp" \
  -I"$SRC/src/wallet/api" \
  -Wl,--start-group "$LIB" $EXTRA_LIBS -Wl,--end-group \
  -lpthread -ldl -lrt
TMPW="$(mktemp -d)"
"$SMOKE" "$TMPW"
rm -rf "$TMPW"

echo "==> [A1] $(date -u +%T) DONE"
