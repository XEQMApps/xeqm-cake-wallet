#!/bin/bash
# Host launcher for plan step A1: runs scripts/linux/build_xeqm.sh inside Cake's builder image
# as the current user (no root-owned files), logs to scripts/xeqm/logs/, sends Telegram
# progress every 30 min and a final COMPLETE/FAILED message.
# Usage: scripts/xeqm/docker_build_xeqm.sh        (run detached: setsid nohup ... &)
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
IMAGE="${CW_BUILDER_IMAGE:-ghcr.io/cake-tech/cake_wallet:debian13-flutter3.41.9-ndkr28-go1.24.1-ruststablenightly}"
SEND=/home/clinebox/Cloud/telegram/send.sh
LOGDIR="$ROOT/scripts/xeqm/logs"; mkdir -p "$LOGDIR"
LOG="$LOGDIR/a1_build_xeqm_$(date +%Y%m%d_%H%M).log"
ln -sfn "$(basename "$LOG")" "$LOGDIR/a1_latest.log"

# Rule: builds must leave 2 CPUs free. Docker runs in system.slice, so it must be limited.
allowed=$(cat /sys/fs/cgroup/system.slice/cpuset.cpus.effective)
if [ "$allowed" = "$(cat /sys/devices/system/cpu/online)" ]; then
  echo "CPU limit not active (system.slice uses all CPUs: $allowed). Run:"
  echo "  sudo systemctl set-property --runtime system.slice AllowedCPUs=0-\$(( \$(nproc) - 3 ))"
  "$SEND" "cake-xeqm A1: not started, CPU limit is not active. Input needed, see terminal." >/dev/null 2>&1
  exit 1
fi

echo "log: $LOG"
{
  echo "[$(date +%T)] A1 build start, image $IMAGE, docker CPUs $allowed"
  docker run --rm --name cake-xeqm-a1 \
    -u "$(id -u):$(id -g)" -e HOME=/tmp -e CCACHE_DIR=/w/scripts/xeqm_core_src/build/.ccache \
    -v "$ROOT:/w" -w /w "$IMAGE" bash scripts/linux/build_xeqm.sh
  echo "A1 EXIT CODE: $?"
} > "$LOG" 2>&1 &
BUILD_PID=$!

"$ROOT/scripts/xeqm/dev/telegram_reporter.sh" "$BUILD_PID" "$LOG" "cake-xeqm A1 (XEQM wallet library)" 1800 &
wait "$BUILD_PID"

code=$(grep -oE '^A1 EXIT CODE: [0-9]+' "$LOG" | awk '{print $4}')
if [ "$code" = "0" ]; then
  "$SEND" "cake-xeqm A1 COMPLETE: XEQM libwallet_merged.a built and smoke test passed. $(grep -E '^address length|^seed words' "$LOG" | tr '\n' ' ' | tr -d '_*`[')" >/dev/null 2>&1
else
  "$SEND" "cake-xeqm A1 FAILED (exit ${code:-unknown}) at $(date +%H:%M). Last step: $(grep -E '^==> ' "$LOG" | tail -1 | cut -c1-80 | tr -d '_*`[')" >/dev/null 2>&1
fi
