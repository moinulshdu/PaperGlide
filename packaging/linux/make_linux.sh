#!/usr/bin/env bash
# Makes the .AppImage and the .deb from dist/PaperGlide
# Usage: packaging/linux/make_linux.sh <version>      (SKIP_APPIMAGE=1 makes only the .deb)
set -euo pipefail
VERSION="${1:?version, e.g. 1.0.0}"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
DIST="$ROOT/dist"
WORK="$(mktemp -d)"
python3 - "$ROOT/paperglide/assets/icon.png" "$WORK/icon.png" <<'PY'
import sys
from PIL import Image
Image.open(sys.argv[1]).resize((512, 512), Image.LANCZOS).save(sys.argv[2])
PY

# ---- .deb
D="$WORK/deb"
mkdir -p "$D/DEBIAN" "$D/opt" "$D/usr/bin" "$D/usr/share/applications" "$D/usr/share/icons/hicolor/512x512/apps" "$D/usr/share/doc/paperglide" "$D/usr/share/mime/packages"
cp -a "$DIST/PaperGlide" "$D/opt/paperglide"
ln -s /opt/paperglide/PaperGlide "$D/usr/bin/paperglide"
cp "$HERE/paperglide.desktop" "$D/usr/share/applications/"
cp "$HERE/paperglide-words.xml" "$D/usr/share/mime/packages/"
cp "$WORK/icon.png" "$D/usr/share/icons/hicolor/512x512/apps/paperglide.png"
cp "$ROOT/LICENSE" "$D/usr/share/doc/paperglide/copyright"
cat > "$D/DEBIAN/control" <<EOF
Package: paperglide
Version: $VERSION
Section: text
Priority: optional
Architecture: amd64
Installed-Size: $(du -sk "$D/opt" | cut -f1)
Maintainer: moinulshdu <moinulshdu@gmail.com>
Homepage: https://github.com/moinulshdu/PaperGlide
Depends: libc6 (>= 2.35), libegl1, libgl1, libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-keysyms1, libxcb-shape0, libfontconfig1, libdbus-1-3
Recommends: speech-dispatcher, espeak-ng
Description: Fast, clean PDF reader
 Reads, marks up and signs PDF files, copies any selection as text or as a
 sharp picture, and keeps many PDFs open without slowing down.
EOF
find "$D" -type d -exec chmod 755 {} +
dpkg-deb --root-owner-group -Zxz --build "$D" "$DIST/PaperGlide-$VERSION-Linux-amd64.deb"

# ---- AppImage
if [ -z "${SKIP_APPIMAGE:-}" ]; then
  A="$WORK/PaperGlide.AppDir"
  mkdir -p "$A/usr/lib"
  cp -a "$DIST/PaperGlide" "$A/usr/lib/paperglide"
  cp "$HERE/paperglide.desktop" "$A/"
  cp "$WORK/icon.png" "$A/paperglide.png"
  ln -s paperglide.png "$A/.DirIcon"
  cat > "$A/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/paperglide/PaperGlide" "$@"
EOF
  chmod +x "$A/AppRun"
  T="$WORK/appimagetool"
  curl -fsSL --retry 5 -o "$T" https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
  chmod +x "$T"
  curl -fsSL --retry 5 -o "$WORK/runtime" https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-x86_64
  ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$T" --no-appstream --runtime-file "$WORK/runtime" "$A" "$DIST/PaperGlide-$VERSION-Linux-x86_64.AppImage"
  chmod +x "$DIST/PaperGlide-$VERSION-Linux-x86_64.AppImage"
fi
rm -rf "$WORK"
ls -la "$DIST"
