#!/bin/bash
# Host launcher for plan step A8: full Linux build of Cake Wallet with XEQM.
#   1. A1  XEQM wallet library      (scripts/linux/build_xeqm.sh,   as your user)
#   2. A2  libxeqm_wallet2_api_c.so (scripts/linux/build_xeqm_c.sh, as your user)
#   3. App Flutter Linux app        (scripts/xeqm/build_linux_app.sh, as root in the container)
# Logs to scripts/xeqm/logs/a8_*.log, Telegram progress every 30 min + COMPLETE/FAILED.
# Run detached:  setsid nohup scripts/xeqm/docker_build_linux_xeqm.sh >/dev/null 2>&1 &
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
IMAGE="${CW_BUILDER_IMAGE:-ghcr.io/cake-tech/cake_wallet:debian13-flutter3.41.9-ndkr28-go1.24.1-ruststablenightly}"
SEND=/home/clinebox/Cloud/telegram/send.sh
LOGDIR="$ROOT/scripts/xeqm/logs"; mkdir -p "$LOGDIR"
LOG="$LOGDIR/a8_linux_xeqm_$(date +%Y%m%d_%H%M).log"
ln -sfn "$(basename "$LOG")" "$LOGDIR/a8_latest.log"
clean() { tr -d '_*`['; }

# Rule: builds must leave 2 CPUs free. Docker runs in system.slice, so it must be limited.
allowed=$(cat /sys/fs/cgroup/system.slice/cpuset.cpus.effective)
if [ "$allowed" = "$(cat /sys/devices/system/cpu/online)" ]; then
  echo "CPU limit not active (system.slice uses all CPUs: $allowed). Run:"
  echo "  sudo systemctl set-property --runtime system.slice AllowedCPUs=0-\$(( \$(nproc) - 3 ))"
  "$SEND" "cake-xeqm A8: not started, CPU limit is not active. Input needed, see terminal." >/dev/null 2>&1
  exit 1
fi

echo "log: $LOG"
{
  echo "[$(date +%T)] A8 start, image $IMAGE, docker CPUs $allowed"
  set -e
  echo "==> [A8] step 1/3: A1 XEQM wallet library"
  docker run --rm --name cake-xeqm-a8-a1 -u "$(id -u):$(id -g)" -e HOME=/tmp \
    -e CCACHE_DIR=/w/scripts/xeqm_core_src/build/.ccache \
    -v "$ROOT:/w" -w /w "$IMAGE" bash scripts/linux/build_xeqm.sh
  echo "==> [A8] step 2/3: A2 libxeqm_wallet2_api_c.so"
  docker run --rm --name cake-xeqm-a8-a2 -u "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$ROOT:/w" -w /w "$IMAGE" bash scripts/linux/build_xeqm_c.sh
  echo "==> [A8] step 3/3: Flutter Linux app with --xeqm"
  set +e
  # mounted at the host path (not /w): build/linux's CMake cache stores absolute paths
  docker run --rm --name cake-xeqm-a8-app \
    -e XEQM_DEV_BUILD="${XEQM_DEV_BUILD:-0}" \
    -v "$ROOT:$ROOT" -v cake-pub-cache:/root/.pub-cache -v cake-cargo-registry:/root/.cargo/registry \
    -w "$ROOT" "$IMAGE" bash "$ROOT/scripts/xeqm/build_linux_app.sh"
  rc=$?
  # files written as root inside the container -> back to the user
  docker run --rm -v "$ROOT:/w" alpine sh -c "chown -R $(id -u):$(id -g) /w/build /w/lib /w/assets /w/pubspec.yaml /w/pubspec.lock /w/.dart_tool /w/cw_* /w/linux /w/tool 2>/dev/null; true"
  echo "A8 EXIT CODE: $rc"
} > "$LOG" 2>&1 &
BUILD_PID=$!

"$ROOT/scripts/xeqm/dev/telegram_reporter.sh" "$BUILD_PID" "$LOG" "cake-xeqm A8 (Linux app with XEQM)" 1800 &
wait "$BUILD_PID"

code=$(grep -oE '^A8 EXIT CODE: [0-9]+' "$LOG" | awk '{print $4}')
if [ "$code" = "0" ]; then
  "$SEND" "cake-xeqm A8 COMPLETE at $(date +%H:%M): Linux app with XEQM built. Bundle: build/linux/x64/release/bundle/cake_wallet" >/dev/null 2>&1
else
  last=$(grep -E '^==> ' "$LOG" | tail -1 | cut -c1-90 | clean)
  "$SEND" "cake-xeqm A8 FAILED (exit ${code:-unknown}) at $(date +%H:%M). Last step: $last" >/dev/null 2>&1
fi
