"""Bộ icon SVG Lucide, trình tìm icon ứng dụng thật trên Linux và stylesheet Swiss Dark."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

TOKENS = {
    "bg": "#0F172A",
    "bg_deep": "#090F1D",
    "card": "#192134",
    "muted": "#10192E",
    "primary": "#1E3A5F",
    "secondary": "#334155",
    "accent": "#059669",
    "accent_hover": "#10B981",
    "danger": "#DC2626",
    "danger_hover": "#EF4444",
    "warning": "#D97706",
    "fg": "#FFFFFF",
    "fg_soft": "#E2E8F0",
    "muted_fg": "#94A3B8",
    "border": "#26324A",
    "border_strong": "#3B4B6B",
    "ring": "#38BDF8",
}

_SVG_PATHS: dict[str, str] = {
    "package": '<path d="m7.5 4.27 9 5.15"/><path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>',
    "trash": '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/><line x1="10" x2="10" y1="11" y2="17"/><line x1="14" x2="14" y1="11" y2="17"/>',
    "refresh": '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
    "sparkles": '<path d="m12 3-1.912 5.813a2 2 0 0 1-1.275 1.275L3 12l5.813 1.912a2 2 0 0 1 1.275 1.275L12 21l1.912-5.813a2 2 0 0 1 1.275-1.275L21 12l-5.813-1.912a2 2 0 0 1-1.275-1.275L12 3Z"/>',
    "play": '<polygon points="6 3 20 12 6 21 6 3"/>',
    "folder": '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    "shield": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>',
    "layers": '<path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/><path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/>',
    "terminal": '<polyline points="4 17 10 11 4 5"/><line x1="12" x2="20" y1="19" y2="19"/>',
    "alert": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    "app_grid": '<rect width="7" height="7" x="3" y="3" rx="1.5"/><rect width="7" height="7" x="14" y="3" rx="1.5"/><rect width="7" height="7" x="14" y="14" rx="1.5"/><rect width="7" height="7" x="3" y="14" rx="1.5"/>',
    "box": '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/>',
    "file_check": '<path d="M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5L14.5 2z"/><polyline points="14 2 14 8 20 8"/><path d="m9 15 2 2 4-4"/>',
}

_ICON_SEARCH_DIRS: list[Path] = [
    Path.home() / ".local/share/icons/hicolor/scalable/apps",
    Path.home() / ".local/share/icons/hicolor/128x128/apps",
    Path.home() / ".local/share/icons/hicolor/64x64/apps",
    Path.home() / ".local/share/icons/hicolor/48x48/apps",
    Path.home() / ".local/share/flatpak/exports/share/icons/hicolor/scalable/apps",
    Path.home() / ".local/share/flatpak/exports/share/icons/hicolor/128x128/apps",
    Path("/var/lib/flatpak/exports/share/icons/hicolor/scalable/apps"),
    Path("/var/lib/flatpak/exports/share/icons/hicolor/128x128/apps"),
    Path("/var/lib/flatpak/exports/share/icons/hicolor/64x64/apps"),
    Path("/usr/share/icons/hicolor/scalable/apps"),
    Path("/usr/share/icons/hicolor/128x128/apps"),
    Path("/usr/share/icons/hicolor/64x64/apps"),
    Path("/usr/share/icons/hicolor/48x48/apps"),
    Path("/usr/share/pixmaps"),
]


@lru_cache(maxsize=64)
def svg_icon(name: str, color: str = "#FFFFFF", size: int = 18) -> QIcon:
    """Render SVG Lucide thành QIcon HiDPI."""
    body = _SVG_PATHS.get(name, _SVG_PATHS["package"])
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    px = size * 2
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    renderer.render(painter, QRectF(0, 0, px, px))
    painter.end()
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)


@lru_cache(maxsize=512)
def resolve_app_icon(icon_name: str, source: str = "pacman") -> QIcon:
    """Tìm icon thật của ứng dụng trên Linux (hỗ trợ tốt cả khi chạy từ AppImage)."""
    if icon_name:
        p = Path(icon_name).expanduser()
        if p.is_absolute() and p.is_file():
            ic = QIcon(str(p))
            if not ic.isNull():
                return ic

        themed = QIcon.fromTheme(icon_name)
        if not themed.isNull():
            return themed

        # Tìm trực tiếp trong các thư mục icon hicolor/pixmaps/flatpak của hệ thống
        for folder in _ICON_SEARCH_DIRS:
            if not folder.is_dir():
                continue
            for ext in (".svg", ".png", ".xpm", ""):
                cand = folder / f"{icon_name}{ext}"
                if cand.is_file():
                    ic = QIcon(str(cand))
                    if not ic.isNull():
                        return ic

    fallback_color = "#6EE7B7" if source == "flatpak" else ("#67E8F9" if source == "appimage" else "#93C5FD")
    return svg_icon("package", fallback_color, 24)


def brand_icon_path() -> Path | None:
    """Tìm tệp assets/cleanpkg.svg (tương thích cả chế độ nguồn và đóng gói PyInstaller/AppImage)."""
    import sys

    here = Path(__file__).resolve().parent.parent
    candidates = [
        here / "assets" / "cleanpkg.svg",
        Path(__file__).resolve().parent / "assets" / "cleanpkg.svg",
    ]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.insert(0, Path(meipass) / "assets" / "cleanpkg.svg")
    for c in candidates:
        if c.is_file():
            return c
    return None


def app_stylesheet() -> str:
    """Stylesheet Minimalism & Swiss Style Dark (Vault Dark Blue + Secure Green)."""
    t = TOKENS
    return f"""
    QMainWindow, QDialog {{
        background-color: {t["bg"]};
        color: {t["fg"]};
        font-family: "Inter", "Noto Sans", "Segoe UI", sans-serif;
        font-size: 13px;
    }}
    QWidget {{
        color: {t["fg"]};
    }}
    QFrame#Sidebar {{
        background-color: {t["card"]};
        border-right: 1px solid {t["border"]};
    }}
    QFrame#DetailPanel {{
        background-color: {t["card"]};
        border-left: 1px solid {t["border"]};
    }}
    QFrame#TopToolbar {{
        background-color: {t["card"]};
        border-bottom: 1px solid {t["border"]};
    }}
    QFrame#KpiCard, QFrame#InfoBox {{
        background-color: {t["card"]};
        border: 1px solid {t["border"]};
        border-radius: 10px;
    }}
    QFrame#WarnBox {{
        background-color: #2E1F08;
        border: 1px solid {t["warning"]};
        border-radius: 8px;
    }}
    QFrame#ProtectedBox {{
        background-color: #172554;
        border: 1px solid #3B82F6;
        border-radius: 8px;
    }}
    QLabel#SectionTitle {{
        color: {t["muted_fg"]};
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.8px;
    }}
    QLabel#BrandTitle {{
        color: {t["fg"]};
        font-size: 16px;
        font-weight: 700;
    }}
    QLabel#KpiValue {{
        color: {t["fg"]};
        font-size: 20px;
        font-weight: 700;
    }}
    QLabel#MutedText {{
        color: {t["muted_fg"]};
        font-size: 12px;
    }}
    QPushButton {{
        background-color: {t["muted"]};
        color: {t["fg"]};
        border: 1px solid {t["border_strong"]};
        border-radius: 8px;
        padding: 8px 14px;
        font-weight: 600;
        min-height: 20px;
    }}
    QPushButton:hover {{
        background-color: {t["secondary"]};
        border-color: #64748B;
    }}
    QPushButton:pressed {{
        background-color: {t["primary"]};
    }}
    QPushButton:focus {{
        border: 2px solid {t["ring"]};
    }}
    QPushButton:disabled {{
        color: #64748B;
        background-color: #131B2E;
        border-color: #1E293B;
    }}
    QPushButton[variant="primary"] {{
        background-color: {t["accent"]};
        color: #FFFFFF;
        border: 1px solid {t["accent"]};
    }}
    QPushButton[variant="primary"]:hover {{
        background-color: {t["accent_hover"]};
    }}
    QPushButton[variant="danger"] {{
        background-color: {t["danger"]};
        color: #FFFFFF;
        border: 1px solid {t["danger"]};
    }}
    QPushButton[variant="danger"]:hover {{
        background-color: {t["danger_hover"]};
    }}
    QPushButton[variant="danger"]:disabled {{
        background-color: #2A1620;
        color: #94A3B8;
        border-color: #3F222E;
    }}
    QLineEdit, QComboBox {{
        background-color: {t["bg"]};
        color: {t["fg"]};
        border: 1px solid {t["border_strong"]};
        border-radius: 8px;
        padding: 8px 12px;
        min-height: 20px;
    }}
    QLineEdit:focus, QComboBox:focus {{
        border: 2px solid {t["ring"]};
    }}
    QComboBox QAbstractItemView {{
        background-color: {t["card"]};
        color: {t["fg"]};
        border: 1px solid {t["border_strong"]};
        selection-background-color: {t["primary"]};
    }}
    QListWidget#SourceList {{
        background-color: transparent;
        border: none;
        outline: none;
    }}
    QListWidget#SourceList::item {{
        padding: 9px 10px;
        border-radius: 8px;
        margin-bottom: 3px;
        color: {t["fg_soft"]};
    }}
    QListWidget#SourceList::item:hover {{
        background-color: {t["muted"]};
    }}
    QListWidget#SourceList::item:selected {{
        background-color: {t["primary"]};
        color: #FFFFFF;
        font-weight: 700;
    }}
    QTreeWidget#AppTable {{
        background-color: {t["card"]};
        border: 1px solid {t["border"]};
        border-radius: 10px;
        outline: none;
        alternate-background-color: #151D2F;
    }}
    QTreeWidget#AppTable::item {{
        padding: 7px 6px;
        border-bottom: 1px solid #1E293B;
    }}
    QTreeWidget#AppTable::item:hover {{
        background-color: #22304A;
    }}
    QTreeWidget#AppTable::item:selected {{
        background-color: {t["primary"]};
        color: #FFFFFF;
    }}
    QHeaderView::section {{
        background-color: {t["muted"]};
        color: {t["muted_fg"]};
        padding: 9px 10px;
        border: none;
        border-bottom: 1px solid {t["border"]};
        font-size: 11px;
        font-weight: 700;
        text-transform: uppercase;
    }}
    QPlainTextEdit#LogConsole {{
        background-color: {t["bg_deep"]};
        color: #CBD5E1;
        border: 1px solid {t["border"]};
        border-radius: 8px;
        font-family: "JetBrains Mono", "Fira Code", monospace;
        font-size: 12px;
        padding: 8px;
    }}
    QCheckBox {{
        spacing: 8px;
    }}
    QCheckBox::indicator {{
        width: 17px;
        height: 17px;
        border-radius: 4px;
        border: 1px solid {t["border_strong"]};
        background-color: {t["bg"]};
    }}
    QCheckBox::indicator:checked {{
        background-color: {t["accent"]};
        border-color: {t["accent"]};
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
    }}
    QScrollBar::handle:vertical {{
        background: {t["border_strong"]};
        border-radius: 4px;
        min-height: 24px;
    }}
    QStatusBar {{
        background-color: {t["bg_deep"]};
        color: {t["muted_fg"]};
        border-top: 1px solid {t["border"]};
    }}
    """
