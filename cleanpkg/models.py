"""Mô hình dữ liệu cho ứng dụng, rác cấu hình và thống kê hệ thống."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

SOURCE_LABELS: dict[str, str] = {
    "pacman": "Pacman",
    "aur": "AUR",
    "flatpak": "Flatpak",
    "snap": "Snap",
    "apt": "APT",
    "dnf": "DNF",
    "appimage": "AppImage",
    "local": "Cục bộ",
}

SOURCE_COLORS: dict[str, tuple[str, str]] = {
    # (background, foreground) — độ tương phản >= 4.5:1
    "pacman": ("#172554", "#93C5FD"),
    "aur": ("#3B1D5E", "#D8B4FE"),
    "flatpak": ("#064E3B", "#6EE7B7"),
    "snap": ("#451A03", "#FCD34D"),
    "apt": ("#4C1D95", "#DDD6FE"),
    "dnf": ("#1E3A5F", "#BAE6FD"),
    "appimage": ("#164E63", "#67E8F9"),
    "local": ("#1E293B", "#CBD5E1"),
}

_SIZE_RE = re.compile(r"^\s*([0-9]+(?:[.,][0-9]+)?)\s*([KMGT]?i?B|B)?\s*$", re.IGNORECASE)

_UNIT_MULT: dict[str, int] = {
    "": 1,
    "B": 1,
    "KB": 1000,
    "MB": 1000**2,
    "GB": 1000**3,
    "TB": 1000**4,
    "KIB": 1024,
    "MIB": 1024**2,
    "GIB": 1024**3,
    "TIB": 1024**4,
}


def parse_size_bytes(raw: str) -> int:
    """Chuyển chuỗi dung lượng (ví dụ '6.45 MiB', '402.3\\xa0MB', '1200') sang byte."""
    if not raw:
        return 0
    cleaned = raw.replace("\xa0", " ").strip()
    m = _SIZE_RE.match(cleaned)
    if not m:
        return 0
    num = float(m.group(1).replace(",", "."))
    unit = (m.group(2) or "B").upper()
    return int(num * _UNIT_MULT.get(unit, 1))


def format_size(size_bytes: int) -> str:
    """Định dạng byte sang chuỗi dễ đọc."""
    if size_bytes <= 0:
        return "—"
    value = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return f"{size_bytes} B"


def clean_host_env() -> dict[str, str]:
    """Khôi phục biến môi trường sạch của hệ thống khi chạy bên trong AppImage / PyInstaller."""
    env = os.environ.copy()
    # Tránh thư viện Qt/Python đóng gói trong AppImage xung đột với pacman/flatpak/pkexec và ứng dụng được mở
    if "LD_LIBRARY_PATH_ORIG" in env:
        env["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH_ORIG"]
    elif env.get("APPIMAGE") or getattr(__import__("sys"), "frozen", False):
        env.pop("LD_LIBRARY_PATH", None)
    for var in ("PYTHONHOME", "PYTHONPATH", "QT_PLUGIN_PATH", "QML2_IMPORT_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH"):
        if env.get("APPIMAGE") or getattr(__import__("sys"), "frozen", False):
            env.pop(var, None)
    return env


@dataclass
class LeftoverItem:
    path: Path
    kind: str  # "config" | "cache" | "data" | "flatpak-data"
    size_bytes: int = 0
    selected_default: bool = False


@dataclass
class AppEntry:
    uid: str  # Khóa duy nhất: "<source>:<pkg_id>"
    name: str  # Tên hiển thị (từ .desktop hoặc tên gói)
    pkg_id: str  # Tên gói hệ thống / Flatpak ID / đường dẫn AppImage
    source: str  # pacman | aur | flatpak | snap | apt | dnf | appimage | local
    version: str = ""
    size_bytes: int = 0
    description: str = ""
    install_date: str = ""
    icon_name: str = ""
    desktop_file: str = ""
    exec_cmd: str = ""
    binary_path: str = ""
    is_gui: bool = False
    is_protected: bool = False
    required_by: list[str] = field(default_factory=list)
    extra: dict[str, str] = field(default_factory=dict)  # ví dụ installation=user/system cho flatpak

    @property
    def source_label(self) -> str:
        return SOURCE_LABELS.get(self.source, self.source.upper())
