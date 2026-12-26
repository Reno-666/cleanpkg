#!/usr/bin/env bash
set -euo pipefail

INSTALL_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/cleanpkg"
BIN_FILE="$HOME/.local/bin/cleanpkg"
DESKTOP_FILE="${XDG_DATA_HOME:-$HOME/.local/share}/applications/cleanpkg.desktop"
ICON_FILE="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/cleanpkg.svg"

echo "==> Đang gỡ cài đặt CleanPkg..."
rm -rf "$INSTALL_DIR" "$BIN_FILE" "$DESKTOP_FILE" "$ICON_FILE"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${XDG_DATA_HOME:-$HOME/.local/share}/applications" >/dev/null 2>&1 || true
fi

echo "==> Đã gỡ cài đặt CleanPkg hoàn tất."
