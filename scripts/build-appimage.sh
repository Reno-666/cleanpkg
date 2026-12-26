#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="$ROOT_DIR/build"
DIST_DIR="$ROOT_DIR/dist"
APPDIR="$BUILD_DIR/CleanPkg.AppDir"
VENV_DIR="$BUILD_DIR/pyinstaller-venv"
APPIMAGETOOL="$BUILD_DIR/appimagetool-x86_64.AppImage"
OUT_APPIMAGE="$DIST_DIR/CleanPkg-x86_64.AppImage"

echo "==> Bắt đầu đóng gói CleanPkg AppImage (x86_64)..."
mkdir -p "$BUILD_DIR" "$DIST_DIR"

if [ ! -d "$VENV_DIR" ]; then
  echo "==> Tạo virtualenv đóng gói tại $VENV_DIR"
  python3 -m venv "$VENV_DIR"
fi

"$VENV_DIR/bin/pip" install --upgrade pip >/dev/null
"$VENV_DIR/bin/pip" install -r "$ROOT_DIR/requirements.txt" pyinstaller >/dev/null

echo "==> Đóng gói nhị phân bằng PyInstaller..."
rm -rf "$BUILD_DIR/pyi-work" "$BUILD_DIR/pyi-dist" "$APPDIR"

"$VENV_DIR/bin/pyinstaller" \
  --noconfirm \
  --clean \
  --onedir \
  --windowed \
  --name cleanpkg \
  --distpath "$BUILD_DIR/pyi-dist" \
  --workpath "$BUILD_DIR/pyi-work" \
  --specpath "$BUILD_DIR" \
  --add-data "$ROOT_DIR/assets/cleanpkg.svg:assets" \
  --exclude-module PyQt6.QtBluetooth \
  --exclude-module PyQt6.QtDesigner \
  --exclude-module PyQt6.QtHelp \
  --exclude-module PyQt6.QtMultimedia \
  --exclude-module PyQt6.QtMultimediaWidgets \
  --exclude-module PyQt6.QtNetwork \
  --exclude-module PyQt6.QtNfc \
  --exclude-module PyQt6.QtOpenGLWidgets \
  --exclude-module PyQt6.QtPdf \
  --exclude-module PyQt6.QtPdfWidgets \
  --exclude-module PyQt6.QtPositioning \
  --exclude-module PyQt6.QtPrintSupport \
  --exclude-module PyQt6.QtQml \
  --exclude-module PyQt6.QtQuick \
  --exclude-module PyQt6.QtQuick3D \
  --exclude-module PyQt6.QtQuickWidgets \
  --exclude-module PyQt6.QtRemoteObjects \
  --exclude-module PyQt6.QtSensors \
  --exclude-module PyQt6.QtSerialPort \
  --exclude-module PyQt6.QtSpatialAudio \
  --exclude-module PyQt6.QtSql \
  --exclude-module PyQt6.QtTest \
  --exclude-module PyQt6.QtTextToSpeech \
  --exclude-module PyQt6.QtWebChannel \
  --exclude-module PyQt6.QtWebEngineCore \
  --exclude-module PyQt6.QtWebEngineWidgets \
  --exclude-module PyQt6.QtWebSockets \
  --exclude-module PyQt6.QtXml \
  --exclude-module tkinter \
  "$ROOT_DIR/cleanpkg_main.py"

echo "==> Lắp ráp CleanPkg.AppDir (AppRun, .desktop, icon SVG)..."
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/icons/hicolor/scalable/apps"
cp -r "$BUILD_DIR/pyi-dist/cleanpkg" "$APPDIR/usr/bin/cleanpkg"
cp "$ROOT_DIR/assets/cleanpkg.svg" "$APPDIR/cleanpkg.svg"
cp "$ROOT_DIR/assets/cleanpkg.svg" "$APPDIR/usr/share/icons/hicolor/scalable/apps/cleanpkg.svg"
ln -sf cleanpkg.svg "$APPDIR/.DirIcon"

cat > "$APPDIR/cleanpkg.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=CleanPkg
GenericName=App Uninstaller
Comment=Quản lý và gỡ cài đặt ứng dụng sạch trên Linux
Exec=cleanpkg
Icon=cleanpkg
Categories=System;Utility;
Terminal=false
StartupNotify=true
EOF

cat > "$APPDIR/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "$0")")"
export LD_LIBRARY_PATH_ORIG="${LD_LIBRARY_PATH:-}"
exec "$HERE/usr/bin/cleanpkg/cleanpkg" "$@"
EOF
chmod +x "$APPDIR/AppRun"

if command -v appimagetool >/dev/null 2>&1; then
  TOOL_CMD=("appimagetool")
else
  if [ ! -x "$APPIMAGETOOL" ]; then
    echo "==> Tải appimagetool chính thức..."
    curl -fsSL "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage" -o "$APPIMAGETOOL"
    chmod +x "$APPIMAGETOOL"
  fi
  TOOL_CMD=("$APPIMAGETOOL" "--appimage-extract-and-run")
fi

echo "==> Đóng gói thành $OUT_APPIMAGE..."
rm -f "$OUT_APPIMAGE"
ARCH=x86_64 "${TOOL_CMD[@]}" "$APPDIR" "$OUT_APPIMAGE"
chmod +x "$OUT_APPIMAGE"

(cd "$DIST_DIR" && sha256sum "$(basename "$OUT_APPIMAGE")" > SHA256SUMS.txt)
ls -lh "$OUT_APPIMAGE" "$DIST_DIR/SHA256SUMS.txt"
echo "==> Đóng gói AppImage thành công: $OUT_APPIMAGE"
