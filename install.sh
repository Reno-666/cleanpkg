#!/usr/bin/env bash
set -euo pipefail

REPO_SLUG="${CLEANPKG_REPO:-Reno-666/cleanpkg}"
REPO_URL="https://github.com/${REPO_SLUG}.git"
RELEASE_APPIMAGE_URL="https://github.com/${REPO_SLUG}/releases/latest/download/CleanPkg-x86_64.AppImage"
ICON_RAW_URL="https://raw.githubusercontent.com/${REPO_SLUG}/main/assets/cleanpkg.svg"

INSTALL_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/cleanpkg"
BIN_DIR="$HOME/.local/bin"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"

MODE="auto"
LOCAL_APPIMAGE=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --appimage)
      MODE="appimage"
      if [ -n "${2:-}" ] && [ "${2:0:1}" != "-" ]; then
        LOCAL_APPIMAGE="$2"
        shift
      fi
      ;;
    --source)
      MODE="source"
      ;;
    -h|--help)
      echo "Cách dùng: bash install.sh [--appimage [đường_dẫn.AppImage] | --source]"
      exit 0
      ;;
  esac
  shift
done

SCRIPT_DIR=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi

mkdir -p "$INSTALL_DIR" "$BIN_DIR" "$APP_DIR" "$ICON_DIR"

install_desktop_and_icon() {
  local exec_path="$1"
  if [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/assets/cleanpkg.svg" ]; then
    cp "$SCRIPT_DIR/assets/cleanpkg.svg" "$ICON_DIR/cleanpkg.svg"
  elif [ -f "$INSTALL_DIR/assets/cleanpkg.svg" ]; then
    cp "$INSTALL_DIR/assets/cleanpkg.svg" "$ICON_DIR/cleanpkg.svg"
  else
    curl -fsSL "$ICON_RAW_URL" -o "$ICON_DIR/cleanpkg.svg" || true
  fi

  cat > "$APP_DIR/cleanpkg.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=CleanPkg
GenericName=App Uninstaller
Comment=Quản lý và gỡ cài đặt ứng dụng sạch trên Linux
Exec=$exec_path
Icon=cleanpkg
Terminal=false
Categories=System;Utility;
StartupNotify=true
EOF

  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APP_DIR" >/dev/null 2>&1 || true
  fi
}

install_from_appimage() {
  local target="$INSTALL_DIR/CleanPkg-x86_64.AppImage"
  if [ -n "$LOCAL_APPIMAGE" ] && [ -f "$LOCAL_APPIMAGE" ]; then
    echo "==> Cài đặt CleanPkg từ AppImage cục bộ: $LOCAL_APPIMAGE"
    cp "$LOCAL_APPIMAGE" "$target"
  elif [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/dist/CleanPkg-x86_64.AppImage" ]; then
    echo "==> Cài đặt CleanPkg từ AppImage cục bộ: $SCRIPT_DIR/dist/CleanPkg-x86_64.AppImage"
    cp "$SCRIPT_DIR/dist/CleanPkg-x86_64.AppImage" "$target"
  else
    echo "==> Tải CleanPkg-x86_64.AppImage mới nhất từ GitHub Releases..."
    curl -fL "$RELEASE_APPIMAGE_URL" -o "$target"
  fi
  chmod +x "$target"
  ln -sf "$target" "$BIN_DIR/cleanpkg"
  install_desktop_and_icon "$BIN_DIR/cleanpkg"
  echo "==> Đã cài đặt CleanPkg (AppImage) thành công!"
}

install_from_source() {
  if ! command -v python3 >/dev/null 2>&1; then
    echo "Lỗi: Cần python3 để cài từ mã nguồn (hoặc dùng --appimage)." >&2
    exit 1
  fi
  if [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/cleanpkg_main.py" ]; then
    echo "==> Sao chép mã nguồn từ $SCRIPT_DIR -> $INSTALL_DIR"
    rm -rf "$INSTALL_DIR/cleanpkg" "$INSTALL_DIR/assets"
    cp -r "$SCRIPT_DIR/cleanpkg" "$SCRIPT_DIR/assets" "$SCRIPT_DIR/cleanpkg_main.py" "$SCRIPT_DIR/requirements.txt" "$INSTALL_DIR/"
  else
    echo "==> Tải mã nguồn từ $REPO_URL"
    TMP_DIR="$(mktemp -d)"
    trap 'rm -rf "$TMP_DIR"' EXIT
    git clone --depth 1 "$REPO_URL" "$TMP_DIR/repo"
    rm -rf "$INSTALL_DIR/cleanpkg" "$INSTALL_DIR/assets"
    cp -r "$TMP_DIR/repo/cleanpkg" "$TMP_DIR/repo/assets" "$TMP_DIR/repo/cleanpkg_main.py" "$TMP_DIR/repo/requirements.txt" "$INSTALL_DIR/"
  fi

  PYTHON_BIN="$(command -v python3)"
  if ! "$PYTHON_BIN" -c "import PyQt6.QtWidgets, PyQt6.QtSvg" >/dev/null 2>&1; then
    echo "==> Tạo môi trường ảo nhẹ và cài PyQt6..."
    "$PYTHON_BIN" -m venv "$INSTALL_DIR/.venv"
    "$INSTALL_DIR/.venv/bin/pip" install --upgrade pip >/dev/null
    "$INSTALL_DIR/.venv/bin/pip" install -r "$INSTALL_DIR/requirements.txt"
    PYTHON_BIN="$INSTALL_DIR/.venv/bin/python"
  fi

  cat > "$BIN_DIR/cleanpkg" <<EOF
#!/usr/bin/env bash
exec "$PYTHON_BIN" "$INSTALL_DIR/cleanpkg_main.py" "\$@"
EOF
  chmod +x "$BIN_DIR/cleanpkg" "$INSTALL_DIR/cleanpkg_main.py"
  install_desktop_and_icon "$BIN_DIR/cleanpkg"
  echo "==> Đã cài đặt CleanPkg (Python/PyQt6) thành công!"
}

echo "==> Cài đặt CleanPkg..."
if [ "$MODE" = "appimage" ]; then
  install_from_appimage
elif [ "$MODE" = "source" ]; then
  install_from_source
else
  # Tự động ưu tiên AppImage cục bộ hoặc Release; nếu chưa có thì fallback mượt sang mã nguồn
  if [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/dist/CleanPkg-x86_64.AppImage" ]; then
    install_from_appimage
  elif [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/cleanpkg_main.py" ]; then
    install_from_source
  else
    if ! install_from_appimage; then
      echo "==> Chưa tải được AppImage, tự chuyển sang cài từ mã nguồn..."
      install_from_source
    fi
  fi
fi

echo "    Chạy từ terminal: cleanpkg"
echo "    Hoặc tìm 'CleanPkg' trong menu ứng dụng Linux."
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) echo "    Lưu ý: Thêm '$BIN_DIR' vào PATH để gọi trực tiếp lệnh cleanpkg." ;;
esac
