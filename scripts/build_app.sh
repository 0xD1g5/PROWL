#!/bin/bash
# build_app.sh -- build PROWL.app from this checkout.
#
# Usage: scripts/build_app.sh [OUTPUT_DIR]     (default: build/app)
#
# The repo path is derived here (pwd -P) and lives only in the built bundle's
# Info.plist key PROWLRepo, never in a tracked file (D-394). The launcher this
# builds starts `prowl launch`, which runs uvicorn with access_log=False and logs
# to ~/Library/Logs/PROWL (LAUNCH-07, D-379). codesign is the last write: any edit
# to the bundle after signing breaks the seal (measured), so nothing follows it
# except the verification.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd -P)"
OUT="${1:-$REPO/build/app}"
APP="$OUT/PROWL.app"
C="$APP/Contents"

# 1. refusals
if [ ! -x "$REPO/.venv/bin/prowl" ]; then
  echo "ERROR: .venv/bin/prowl not found; run make setup first" >&2
  exit 2
fi
if ! command -v swiftc >/dev/null 2>&1 || ! xcode-select -p >/dev/null 2>&1; then
  echo "ERROR: install the Command Line Tools: xcode-select --install" >&2
  exit 2
fi

rm -rf "$APP"
mkdir -p "$C/MacOS" "$C/Resources"

# 2. compile the launcher
swiftc -O -swift-version 5 -target arm64-apple-macos14.0 -o "$C/MacOS/PROWL" "$REPO/scripts/launcher/main.swift"

# 3. Info.plist
VERSION="$("$REPO/.venv/bin/python" -c 'import importlib.metadata as m; print(m.version("prowl"))')"
plutil -create xml1 "$C/Info.plist"
plutil -insert CFBundleExecutable -string PROWL "$C/Info.plist"
plutil -insert CFBundleIdentifier -string local.prowl.launcher "$C/Info.plist"
plutil -insert CFBundleName -string PROWL "$C/Info.plist"
plutil -insert CFBundleDisplayName -string PROWL "$C/Info.plist"
plutil -insert CFBundlePackageType -string APPL "$C/Info.plist"
plutil -insert CFBundleIconFile -string prowl "$C/Info.plist"
plutil -insert CFBundleShortVersionString -string "$VERSION" "$C/Info.plist"
plutil -insert CFBundleVersion -string "$VERSION" "$C/Info.plist"
plutil -insert LSMinimumSystemVersion -string 14.0 "$C/Info.plist"
plutil -insert NSHighResolutionCapable -bool YES "$C/Info.plist"
plutil -insert NSPrincipalClass -string NSApplication "$C/Info.plist"
plutil -insert PROWLRepo -string "$REPO" "$C/Info.plist"
plutil -lint "$C/Info.plist"

# 4. icon: the dark brand mark, rasterized unedited, must be fully opaque
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
MARK="$REPO/docs/brand/prowl-mark-dark.svg"
sips -s format png -z 1024 1024 "$MARK" --out "$TMP/master.png" >/dev/null
MIN="$("$REPO/.venv/bin/python" "$REPO/scripts/launcher/png_min_alpha.py" "$TMP/master.png")"
if [ "$MIN" != "255" ]; then
  echo "ERROR: icon master is not opaque (minimum alpha $MIN, need 255)" >&2
  exit 2
fi
mkdir "$TMP/prowl.iconset"
S="$TMP/prowl.iconset"
sips -s format png -z 16 16 "$MARK" --out "$S/icon_16x16.png" >/dev/null
sips -s format png -z 32 32 "$MARK" --out "$S/icon_16x16@2x.png" >/dev/null
sips -s format png -z 32 32 "$MARK" --out "$S/icon_32x32.png" >/dev/null
sips -s format png -z 64 64 "$MARK" --out "$S/icon_32x32@2x.png" >/dev/null
sips -s format png -z 128 128 "$MARK" --out "$S/icon_128x128.png" >/dev/null
sips -s format png -z 256 256 "$MARK" --out "$S/icon_128x128@2x.png" >/dev/null
sips -s format png -z 256 256 "$MARK" --out "$S/icon_256x256.png" >/dev/null
sips -s format png -z 512 512 "$MARK" --out "$S/icon_256x256@2x.png" >/dev/null
sips -s format png -z 512 512 "$MARK" --out "$S/icon_512x512.png" >/dev/null
cp "$TMP/master.png" "$S/icon_512x512@2x.png"

# 5. pack the icon
iconutil -c icns "$S" -o "$C/Resources/prowl.icns"

# 6. seal (last write)
codesign --force --sign - "$APP"

# 7. verify
codesign --verify --deep --strict --verbose=2 "$APP"
echo "built $APP; drag it to Applications"
