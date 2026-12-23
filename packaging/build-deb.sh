#!/usr/bin/env bash
# Builds dist/odoo-ai-desktop_<version>_amd64.deb: the app with its own Python,
# its UI and the browser used for screenshots, so nothing is taken from the system
# Python and every Ubuntu version (22.04 to 26.04) runs the same files.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
VERSION=${VERSION:-$(grep -m1 '^version' "$ROOT/pyproject.toml" | cut -d'"' -f2)}
PYTHON_BUILD=${PYTHON_BUILD:-"20241206/cpython-3.12.8+20241206-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"}
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
PKG="$WORK/pkg"
APP="$PKG/opt/odoo-ai-desktop"

echo "Building the UI"
npm --prefix "$ROOT/ui" ci --no-audit --no-fund
npm --prefix "$ROOT/ui" run -s build

echo "Bundling Python"
mkdir -p "$APP"
curl -fsSL "https://github.com/indygreg/python-build-standalone/releases/download/$PYTHON_BUILD" \
  | tar -xz -C "$APP"
"$APP/python/bin/python3" -m pip install --quiet --no-cache-dir --no-compile "$ROOT"
SITE=$("$APP/python/bin/python3" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
cp -r "$ROOT/ui/dist" "$SITE/odoo_ai/ui"
"$APP/python/bin/python3" "$ROOT/packaging/prune_qt.py" "$SITE"
"$APP/python/bin/python3" -m pip uninstall --quiet --yes pip

echo "Bundling the screenshot browser"
PLAYWRIGHT_BROWSERS_PATH="$APP/browsers" "$APP/python/bin/python3" -m playwright install --only-shell chromium

echo "Packaging"
install -Dm755 "$ROOT/packaging/deb/launcher.sh" "$PKG/usr/bin/odoo-ai-desktop"
install -Dm644 "$ROOT/packaging/deb/odoo-ai-desktop.desktop" \
  "$PKG/usr/share/applications/odoo-ai-desktop.desktop"
for size in 16 24 32 48 64 128 256 512; do
  install -Dm644 "$ROOT/packaging/deb/icons/$size.png" \
    "$PKG/usr/share/icons/hicolor/${size}x${size}/apps/odoo-ai-desktop.png"
done
install -Dm644 "$ROOT/packaging/deb/icons/obis.svg" \
  "$PKG/usr/share/icons/hicolor/scalable/apps/odoo-ai-desktop.svg"
mkdir -p "$PKG/DEBIAN"
sed "s/@VERSION@/$VERSION/" "$ROOT/packaging/deb/control.in" > "$PKG/DEBIAN/control"
echo "Installed-Size: $(du -sk "$PKG" | cut -f1)" >> "$PKG/DEBIAN/control"
install -m755 "$ROOT/packaging/deb/postinst" "$PKG/DEBIAN/postinst"

mkdir -p "$ROOT/dist"
OUT="$ROOT/dist/odoo-ai-desktop_${VERSION}_amd64.deb"
fakeroot dpkg-deb --build -Zxz "$PKG" "$OUT"
echo "$OUT"
