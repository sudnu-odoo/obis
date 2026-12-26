#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUTPUT=${1:-"$ROOT/dist/site"}
mkdir -p "$OUTPUT/assets"
cp -R "$ROOT/site/." "$OUTPUT/"
assets=(obis-icon.svg obis-spec-{fields,blocked,tests}.jpg)
for clip in spec versions howto score sheet; do
  assets+=("obis-$clip.mp4" "obis-$clip-poster.jpg")
done
for theme in light dark plum plum-dark sand; do
  assets+=("obis-theme-$theme.jpg")
done
for asset in "${assets[@]}"; do
  cp "$ROOT/docs/assets/$asset" "$OUTPUT/assets/$asset"
done
touch "$OUTPUT/.nojekyll"
printf 'Site prepared at %s\n' "$OUTPUT"
