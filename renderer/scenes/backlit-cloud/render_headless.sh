#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
exe="$here/../../out/verify-integration/render_backlit"
out="${1:-$here/../../renders/backlit-cloud-headless}"
spp="${2:-256}"
size="${3:-256}"
mkdir -p "$out"
for mode in g0 g05 g08 vacuum; do
 "$exe" "$here/backlit.dae" "$here/backlit.cam" "$here/backlit_$mode.vol" "$out/$mode.png" "$size" "$size" "$spp" 6
done
