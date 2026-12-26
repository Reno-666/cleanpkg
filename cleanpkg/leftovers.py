"""Tìm và dọn dẹp tệp cấu hình / cache còn sót của ứng dụng một cách an toàn tuyệt đối."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from .models import AppEntry, LeftoverItem

# Danh sách tên thư mục hệ thống / nhạy cảm tuyệt đối không bao giờ gợi ý xóa
SENSITIVE_NAMES: frozenset[str] = frozenset(
    {
        "applications",
        "autostart",
        "cleanpkg",
        "dconf",
        "dbus-1",
        "environment.d",
        "fontconfig",
        "fonts",
        "gh",
        "git",
        "gnupg",
        "gtk-2.0",
        "gtk-3.0",
        "gtk-4.0",
        "gvfs-metadata",
        "hypr",
        "icons",
        "kde.org",
        "kdedefaults",
        "keyrings",
        "menus",
        "mime",
        "mimeapps.list",
        "pipewire",
        "plasma",
        "pulse",
        "qt5ct",
        "qt6ct",
        "session",
        "ssh",
        "systemd",
        "themes",
        "trash",
        "user-dirs.dirs",
        "waybar",
        "wayland",
        "xorg",
    }
)


def _dir_size(path: Path, max_files: int = 4000) -> int:
    """Tính nhanh dung lượng tệp hoặc thư mục (giới hạn số tệp để không treo UI)."""
    if path.is_symlink():
        return 0
    if path.is_file():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    total = 0
    count = 0
    try:
        for item in path.rglob("*"):
            count += 1
            if count > max_files:
                break
            if item.is_file() and not item.is_symlink():
                try:
                    total += item.stat().st_size
                except OSError:
                    continue
    except OSError:
        pass
    return total


def _candidate_tokens(app: AppEntry) -> set[str]:
    """Tạo tập tên định danh an toàn (>= 4 ký tự) của ứng dụng để so khớp thư mục config/cache."""
    raw_names = [app.pkg_id, app.name]
    if app.desktop_file:
        raw_names.append(Path(app.desktop_file).stem)
    tokens: set[str] = set()
    for raw in raw_names:
        low = raw.strip().lower()
        if not low:
            continue
        # Loại bỏ hậu tố đóng gói phổ biến trên AUR/Linux (-bin, -git, -appimage)
        stripped = re.sub(r"-(bin|git|appimage|beta|nightly)$", "", low)
        for cand in (low, stripped, stripped.replace(" ", "-"), stripped.replace(" ", ""), stripped.replace("_", "-")):
            cand = cand.strip("._- ")
            if len(cand) >= 4 and cand not in SENSITIVE_NAMES and "/" not in cand:
                tokens.add(cand)
        if "." in low:
            tail = low.rsplit(".", 1)[-1]
            if len(tail) >= 4 and tail not in SENSITIVE_NAMES:
                tokens.add(tail)
    return tokens


def find_leftovers(app: AppEntry, home_dir: Path | None = None) -> list[LeftoverItem]:
    """Quét các thư mục dữ liệu/cấu hình/cache thuộc người dùng khớp với ứng dụng."""
    home = (home_dir or Path.home()).resolve()
    items: list[LeftoverItem] = []
    seen: set[Path] = set()

    # Với Flatpak: dữ liệu sandbox nằm chính xác tại ~/.var/app/<app_id>
    if app.source == "flatpak" and app.pkg_id:
        fp_dir = home / ".var" / "app" / app.pkg_id
        if fp_dir.exists() and is_safe_leftover_path(fp_dir, home):
            seen.add(fp_dir.resolve())
            items.append(LeftoverItem(path=fp_dir, kind="flatpak-data", size_bytes=_dir_size(fp_dir), selected_default=False))

    tokens = _candidate_tokens(app)
    roots = [
        (home / ".cache", "cache", True),
        (home / ".config", "config", False),
        (home / ".local" / "share", "data", False),
    ]

    for root, kind, default_sel in roots:
        if not root.is_dir():
            continue
        try:
            for child in root.iterdir():
                name_low = child.name.lower()
                if name_low in SENSITIVE_NAMES or child.is_symlink():
                    continue
                if name_low in tokens or name_low.replace(" ", "-") in tokens:
                    resolved = child.resolve()
                    if resolved in seen or not is_safe_leftover_path(child, home):
                        continue
                    seen.add(resolved)
                    items.append(
                        LeftoverItem(
                            path=child,
                            kind=kind,
                            size_bytes=_dir_size(child),
                            selected_default=default_sel,
                        )
                    )
        except OSError:
            continue

    return sorted(items, key=lambda i: i.size_bytes, reverse=True)


def is_safe_leftover_path(path: Path, home_dir: Path | None = None) -> bool:
    """Ràng buộc bảo vệ cứng: chỉ cho phép xóa mục con trực tiếp trong .config/.cache/.local/share/.var/app."""
    home = (home_dir or Path.home()).resolve()
    try:
        resolved = path.resolve()
    except OSError:
        return False

    if resolved == home or path.is_symlink():
        return False

    allowed_parents = {
        (home / ".config").resolve(),
        (home / ".cache").resolve(),
        (home / ".local" / "share").resolve(),
        (home / ".var" / "app").resolve(),
    }
    if resolved in allowed_parents:
        return False
    if resolved.parent not in allowed_parents:
        return False
    if resolved.name.lower() in SENSITIVE_NAMES:
        return False
    return True


def delete_leftover_paths(paths: list[Path], home_dir: Path | None = None) -> tuple[list[Path], list[str]]:
    """Xóa an toàn danh sách đường dẫn leftover đã được người dùng xác nhận."""
    deleted: list[Path] = []
    errors: list[str] = []
    for path in paths:
        if not is_safe_leftover_path(path, home_dir):
            errors.append(f"Bỏ qua đường dẫn không hợp lệ: {path}")
            continue
        if not path.exists():
            continue
        try:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
            deleted.append(path)
        except OSError as exc:
            errors.append(f"Không thể xóa {path}: {exc}")
    return deleted, errors
