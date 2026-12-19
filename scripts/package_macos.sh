#!/usr/bin/env bash
# Sign the built .app ad hoc and wrap it in a drag-to-Applications DMG plus a ZIP.
# Usage: scripts/package_macos.sh macos-arm64|macos-x64
set -euo pipefail

TARGET="${1:?target}"
case "$TARGET" in
  macos-arm64) ARCH_LABEL="Apple-Silicon" ;;
  macos-x64) ARCH_LABEL="Intel" ;;
  *) echo "unknown target $TARGET"; exit 1 ;;
esac

VERSION=$(python -c "import crispclip; print(crispclip.VERSION)")
APP="dist/CrispClip By FastAli.app"
NAME="CrispClip-macOS-${ARCH_LABEL}"  # fixed name: the website and updater link to it

codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"

rm -rf release dmg_root
mkdir -p release dmg_root
cp -R "$APP" dmg_root/
ln -s /Applications dmg_root/Applications
hdiutil create -volname "CrispClip By FastAli" -srcfolder dmg_root -ov -format UDZO "release/${NAME}.dmg"
ditto -c -k --keepParent "$APP" "release/${NAME}.zip"
rm -rf dmg_root
ls -lh release
