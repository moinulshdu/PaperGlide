#!/usr/bin/env bash
# Makes "PaperGlide-<version>-macOS-<chip>.dmg" from dist/PaperGlide.app
# Usage: packaging/macos/make_dmg.sh <version> <chip name>
set -euo pipefail
VERSION="${1:?version, e.g. 1.0.0}"
CHIP="${2:?chip, e.g. AppleSilicon}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APP="$ROOT/dist/PaperGlide.app"
OUT="$ROOT/dist/PaperGlide-$VERSION-macOS-$CHIP.dmg"
STAGE="$(mktemp -d)"
codesign --verify --deep --strict "$APP" || codesign --force --deep --sign - "$APP"     # signature made on this computer, not a paid one
ditto "$APP" "$STAGE/PaperGlide.app"
ln -s /Applications "$STAGE/Applications"
rm -f "$OUT"
for try in 1 2 3 4 5; do            # hdiutil is sometimes "busy" on build machines
  if hdiutil create -volname "PaperGlide $VERSION" -srcfolder "$STAGE" -fs HFS+ -format UDZO -ov "$OUT"; then break; fi
  [ "$try" = 5 ] && exit 1
  sleep 8
done
hdiutil verify "$OUT"
rm -rf "$STAGE"
echo "$OUT"
