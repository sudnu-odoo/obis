#!/usr/bin/env bash
# Makes the website's pictures and clips from the full-size ones in docs/assets: WebP
# pictures no wider than the page shows them, and lighter clips that start playing at once.
# Run it after changing a picture or a clip there; the results are kept in site/media.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
FROM="$ROOT/docs/assets"
TO="$ROOT/site/media"
WIDTH=1440
mkdir -p "$TO"

picture() {
  ffmpeg -loglevel error -y -i "$FROM/$1.jpg" -vf "scale='min($WIDTH,iw)':-2" \
    -c:v libwebp -quality 80 "$TO/$1.webp"
}

clip() {
  ffmpeg -loglevel error -y -i "$FROM/$1.mp4" -an -vf "scale='min(1280,iw)':-2" \
    -c:v libx264 -preset slow -crf 30 -pix_fmt yuv420p -movflags +faststart "$TO/$1.mp4"
}

for name in obis-spec-{fields,blocked,tests} obis-theme-{light,dark,plum,plum-dark,sand}; do
  picture "$name"
done
for name in spec versions howto score sheet; do
  picture "obis-$name-poster"
  clip "obis-$name"
done
printf 'Website media made in %s\n' "$TO"
