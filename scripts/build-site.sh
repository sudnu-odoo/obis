#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUTPUT=${1:-"$ROOT/dist/site"}
mkdir -p "$OUTPUT/assets"
cp -R "$ROOT/site/." "$OUTPUT/"
# The page's pictures and clips are in site/media (scripts/make-site-media.sh); these
# two are for the tab icon and the picture shown when the link is shared.
assets=(obis-icon.svg obis-score-poster.jpg)
for asset in "${assets[@]}"; do
  cp "$ROOT/docs/assets/$asset" "$OUTPUT/assets/$asset"
done
touch "$OUTPUT/.nojekyll"
printf 'Site prepared at %s\n' "$OUTPUT"
