#!/bin/bash
# Verify that the build tree scripts/xeqm_core_src (git clone + submodules) matches the
# repo's xeqm-core/ folder, which is the source of truth for the XEQM version we integrate.
# xeqm-core/ is vendored without submodules, so submodule folders are skipped, as are a few
# files that only exist in a git checkout. Exit 1 on any difference.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
REF="$ROOT/xeqm-core"
SRC="$ROOT/scripts/xeqm_core_src"

[ -d "$REF" ] || { echo "missing $REF"; exit 1; }
[ -d "$SRC/.git" ] || { echo "missing build tree $SRC (git clone of XEQMLabs/xeqm-core with submodules)"; exit 1; }

excludes=(-x .git -x build -x 'messages' -x 'equilibria.log')
# every submodule path listed in xeqm-core/.gitmodules
while read -r p; do excludes+=(-x "$(basename "$p")"); done \
  < <(grep -E '^\s*path\s*=' "$REF/.gitmodules" | sed -E 's/^\s*path\s*=\s*//')

if diff -rq "${excludes[@]}" "$REF" "$SRC"; then
  echo "OK: build tree matches xeqm-core/ ($(git -C "$SRC" rev-parse --short HEAD))"
else
  echo "MISMATCH: scripts/xeqm_core_src does not match xeqm-core/."
  echo "Check out the upstream commit that matches xeqm-core/ and run: git submodule update --init --recursive"
  exit 1
fi
