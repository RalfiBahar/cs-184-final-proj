#!/usr/bin/env bash
# Standard team pathtracer executable, including Linux/macOS builds.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
exe="${1:?Usage: render.sh /path/to/pathtracer [output-directory] [samples] [size]}"
out="${2:-$here/../../renders/backlit-cloud}"
spp="${3:-256}"
size="${4:-256}"
mkdir -p "$out"
for mode in g0 g05 g08 vacuum; do
 "$exe" -s "$spp" -l 1 -t 1 -m 6 -a 0 0 -r "$size" "$size" \
  -c "$here/backlit.cam" -v "$here/backlit_$mode.vol" \
  -f "$out/$mode.png" "$here/backlit.dae"
done
