#!/bin/bash
# Host launcher: rebuild ONLY the Flutter Linux app (step 3 of docker_build_linux_xeqm.sh).
# Use when only Dart code / assets changed and the native XEQM libs are already built.
# Logs to scripts/xeqm/logs/app_*.log, Telegram progress every 30 min + COMPLETE/FAILED.
# Run detached:  setsid nohup scripts/xeqm/docker_build_linux_app_only.sh >/dev/null 2>&1 &
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
IMAGE="${CW_BUILDER_IMAGE:-ghcr.io/cake-tech/cake_wallet:debian13-flutter3.41.9-ndkr28-go1.24.1-ruststablenightly}"
SEND=/home/clinebox/Cloud/telegram/send.sh
LOGDIR="$ROOT/scripts/xeqm/logs"; mkdir -p "$LOGDIR"
LOG="$LOGDIR/app_linux_xeqm_$(date +%Y%m%d_%H%M).log"
ln -sfn "$(basename "$LOG")" "$LOGDIR/app_latest.log"
clean() { tr -d '_*`['; }

# Rule: builds must leave 2 CPUs free. Docker runs in system.slice, so it must be limited.
allowed=$(cat /sys/fs/cgroup/system.slice/cpuset.cpus.effective)
if [ "$allowed" = "$(cat /sys/devices/system/cpu/online)" ]; then
  echo "CPU limit not active (system.slice uses all CPUs: $allowed). Run:"
  echo "  sudo systemctl set-property --runtime system.slice AllowedCPUs=0-\$(( \$(nproc) - 3 ))"
  "$SEND" "cake-xeqm app rebuild: not started, CPU limit is not active. Input needed, see terminal." >/dev/null 2>&1
  exit 1
fi

echo "log: $LOG"
{
  echo "[$(date +%T)] app-only rebuild start, image $IMAGE, docker CPUs $allowed"
  echo "==> [APP] Flutter Linux app with --xeqm"
  # mounted at the host path (not /w): build/linux's CMake cache stores absolute paths
  docker run --rm --name cake-xeqm-app \
    -e XEQM_DEV_BUILD="${XEQM_DEV_BUILD:-0}" \
    -v "$ROOT:$ROOT" -v cake-pub-cache:/root/.pub-cache -v cake-cargo-registry:/root/.cargo/registry \
    -w "$ROOT" "$IMAGE" bash "$ROOT/scripts/xeqm/build_linux_app.sh"
  rc=$?
  # files written as root inside the container -> back to the user
  docker run --rm -v "$ROOT:/w" alpine sh -c "chown -R $(id -u):$(id -g) /w/build /w/lib /w/assets /w/pubspec.yaml /w/pubspec.lock /w/.dart_tool /w/cw_* /w/linux /w/tool 2>/dev/null; true"
  echo "APP EXIT CODE: $rc"
} > "$LOG" 2>&1 &
BUILD_PID=$!

"$ROOT/scripts/xeqm/dev/telegram_reporter.sh" "$BUILD_PID" "$LOG" "cake-xeqm app rebuild" 1800 &
REPORTER_PID=$!
wait "$BUILD_PID"
kill "$REPORTER_PID" 2>/dev/null

code=$(grep -oE '^APP EXIT CODE: [0-9]+' "$LOG" | awk '{print $4}')
if [ "$code" = "0" ]; then
  "$SEND" "cake-xeqm app rebuild COMPLETE at $(date +%H:%M). Run: make cake-wallet" >/dev/null 2>&1
else
  last=$(grep -E '^==> ' "$LOG" | tail -1 | cut -c1-90 | clean)
  "$SEND" "cake-xeqm app rebuild FAILED (exit ${code:-unknown}) at $(date +%H:%M). Last step: $last" >/dev/null 2>&1
fi
