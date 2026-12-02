#!/usr/bin/env bash
# Compiles assets/images/**/*.svg -> *.svg.vec next to them (same compiler as compile_graphics.sh).
#
# CakeImageWidget always tries "<image>.svg.vec" first and falls back to the .svg. Cake only compiles
# res/pictures -> assets/new-ui, so for the ~78 images in assets/images every load first fails.
# In the app that is a silent fallback; in Flutter integration tests the failed load escapes as an
# uncaught error and fails the test (seen on Linux on the welcome screen). Compiling them avoids both.
# Output is gitignored (assets/images/**/*.svg.vec). Run from the repo root, where Flutter/Dart is
# available (inside the builder image): bash scripts/xeqm/compile_images.sh
set -euo pipefail
src="assets/images"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
n=0
while read -r dir; do
    files=$(find "$dir" -maxdepth 1 -type f -name '*.svg' | wc -l)
    [ "$files" -gt 0 ] || continue
    indir="$(mktemp -d "$tmp/XXXXXX")"
    find "$dir" -maxdepth 1 -type f -name '*.svg' -exec cp {} "$indir" ';'
    dart run vector_graphics_compiler --input-dir "$indir" --out-dir "$dir" >/dev/null
    n=$((n + files))
done < <(find "$src" -type d)
echo "compile_images: compiled $n svg files under $src"
