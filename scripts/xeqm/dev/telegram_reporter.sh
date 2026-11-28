#!/bin/bash
# Sends a short Telegram progress report every INTERVAL seconds while process PID is alive.
# Usage: telegram_reporter.sh <pid> <logfile> <label> [interval_seconds]
SEND=/home/clinebox/Cloud/telegram/send.sh
PID="$1"; LOG="$2"; LABEL="$3"; INTERVAL="${4:-1800}"
START=$(date +%s)

clean() { tr -d '_*`[' ; }   # send.sh uses Markdown; strip characters that break it

while sleep "$INTERVAL"; do
  kill -0 "$PID" 2>/dev/null || exit 0
  elapsed=$(( ($(date +%s) - START) / 60 ))
  phase=$(grep -E '^==> ' "$LOG" 2>/dev/null | tail -1 | cut -c1-80)
  pct=$(tr '\r' '\n' < "$LOG" 2>/dev/null | grep -oE '^\[ *[0-9]+%\]' | tail -1 | tr -d '[] ')
  age=$(( ($(date +%s) - $(stat -c %Y "$LOG" 2>/dev/null || date +%s)) / 60 ))
  cpu=$(top -bn1 | awk -F',' '/Cpu\(s\)/{gsub(/[^0-9.]/,"",$4); printf "%.0f%%", 100-$4}')
  disk=$(df -h / | awk 'NR==2{print $4}')
  msg="$LABEL: running ${elapsed} min. ${phase}${pct:+ ($pct)}. CPU $cpu, disk free $disk, log updated ${age} min ago."
  "$SEND" "$(echo "$msg" | clean)" >/dev/null 2>&1
done
