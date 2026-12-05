#!/bin/bash
# Installs the test runner (test/run_tests_server.py) as a systemd *user* service with socket
# activation, so test/test_suite.html can start and stop it:
#   - systemd keeps 127.0.0.1:8765 open (no server process runs until something connects);
#   - opening http://127.0.0.1:8765 or pressing Start launches the server;
#   - Stop on the page makes the server exit (refused while a test runs); the next Start relaunches it.
# Usage: test/install_test_server.sh [--allow-spend]   |   test/install_test_server.sh --remove
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNITS="$HOME/.config/systemd/user"
NAME=cake-xeqm-tests

if [[ "${1:-}" == "--remove" ]]; then
  systemctl --user disable --now "$NAME.socket" 2>/dev/null || true
  systemctl --user stop "$NAME.service" 2>/dev/null || true
  rm -f "$UNITS/$NAME.socket" "$UNITS/$NAME.service"
  systemctl --user daemon-reload
  echo "removed $NAME.socket / $NAME.service"
  exit 0
fi

SPEND=0; [[ "${1:-}" == "--allow-spend" ]] && SPEND=1
mkdir -p "$UNITS"
cat > "$UNITS/$NAME.socket" <<UNIT
[Unit]
Description=Cake Wallet XEQM test runner (socket)

[Socket]
ListenStream=127.0.0.1:8765

[Install]
WantedBy=sockets.target
UNIT
cat > "$UNITS/$NAME.service" <<UNIT
[Unit]
Description=Cake Wallet XEQM test runner ($REPO/test/run_tests_server.py)

[Service]
ExecStart=/usr/bin/python3 $REPO/test/run_tests_server.py
WorkingDirectory=$REPO
Environment=CAKE_TESTS_ALLOW_SPEND=$SPEND
UNIT
# the runner needs the desktop session's display variables for the test windows
systemctl --user import-environment WAYLAND_DISPLAY XDG_RUNTIME_DIR DISPLAY XAUTHORITY 2>/dev/null || true
systemctl --user daemon-reload
systemctl --user enable --now "$NAME.socket"
echo "installed: open http://127.0.0.1:8765  (spending tests: $([[ $SPEND == 1 ]] && echo allowed || echo blocked))"
