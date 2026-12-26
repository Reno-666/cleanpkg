"""Xây dựng lệnh gỡ cài đặt an toàn theo từng nguồn (pkexec / Flatpak / Local / AppImage)."""

from __future__ import annotations

import re
import shlex
import shutil
import subprocess
from pathlib import Path

from .models import AppEntry, clean_host_env

_SAFE_PKG_RE = re.compile(r"^[A-Za-z0-9@._+:-]+$")


def validate_package_id(pkg_id: str) -> bool:
    """Xác thực tên gói chỉ chứa ký tự hợp lệ trước khi gọi trình quản lý gói."""
    return bool(pkg_id and _SAFE_PKG_RE.match(pkg_id) and not pkg_id.startswith("-"))


def build_uninstall_command(app: AppEntry, purge_deps: bool = True, delete_flatpak_data: bool = False) -> list[str]:
    """Trả về mảng lệnh an toàn (không dùng shell=True) để gỡ ứng dụng theo nguồn."""
    if app.is_protected:
        raise ValueError(f"'{app.pkg_id}' là gói cốt lõi hệ thống nên được bảo vệ không cho gỡ.")

    if app.source in ("pacman", "aur"):
        if not validate_package_id(app.pkg_id):
            raise ValueError(f"Tên gói không hợp lệ: {app.pkg_id}")
        flags = "-Rns" if purge_deps else "-R"
        return ["pkexec", "pacman", flags, "--noconfirm", app.pkg_id]

    if app.source == "flatpak":
        if not validate_package_id(app.pkg_id):
            raise ValueError(f"Flatpak App ID không hợp lệ: {app.pkg_id}")
        scope = "--user" if app.extra.get("installation") == "user" else "--system"
        cmd = ["flatpak", "uninstall", "-y", scope]
        if delete_flatpak_data:
            cmd.append("--delete-data")
        cmd.append(app.pkg_id)
        return cmd

    if app.source == "snap":
        if not validate_package_id(app.pkg_id):
            raise ValueError(f"Tên gói Snap không hợp lệ: {app.pkg_id}")
        return ["pkexec", "snap", "remove", app.pkg_id]

    if app.source == "apt":
        if not validate_package_id(app.pkg_id):
            raise ValueError(f"Tên gói APT không hợp lệ: {app.pkg_id}")
        action = "purge" if purge_deps else "remove"
        return ["pkexec", "apt-get", action, "-y", app.pkg_id]

    if app.source == "dnf":
        if not validate_package_id(app.pkg_id):
            raise ValueError(f"Tên gói DNF không hợp lệ: {app.pkg_id}")
        return ["pkexec", "dnf", "remove", "-y", app.pkg_id]

    if app.source in ("appimage", "local"):
        return []  # Gỡ trực tiếp bằng Python trong remove_local_app()

    raise ValueError(f"Nguồn ứng dụng không được hỗ trợ: {app.source}")


def build_orphan_cleanup_command(source: str, packages: list[str]) -> list[str]:
    """Tạo lệnh dọn gói mồ côi an toàn."""
    if source == "pacman":
        valid = [p for p in packages if validate_package_id(p)]
        if not valid:
            return []
        return ["pkexec", "pacman", "-Rns", "--noconfirm", *valid]
    if source == "flatpak":
        return ["flatpak", "uninstall", "--unused", "-y"]
    return []


def remove_local_app(app: AppEntry, home_dir: Path | None = None) -> tuple[list[str], list[str]]:
    """Gỡ ứng dụng AppImage / Local an toàn (chỉ xóa tệp nằm trong $HOME)."""
    home = (home_dir or Path.home()).resolve()
    removed: list[str] = []
    errors: list[str] = []

    targets: list[Path] = []
    if app.desktop_file:
        targets.append(Path(app.desktop_file))
    if app.binary_path:
        targets.append(Path(app.binary_path))
    elif app.source == "appimage" and app.pkg_id:
        targets.append(Path(app.pkg_id))

    for target in targets:
        try:
            resolved = target.resolve()
        except OSError:
            continue
        if not str(resolved).startswith(str(home) + "/"):
            errors.append(f"Bỏ qua đường dẫn ngoài thư mục cá nhân: {target}")
            continue
        if target.exists() or target.is_symlink():
            try:
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                else:
                    target.unlink()
                removed.append(str(target))
            except OSError as exc:
                errors.append(f"Không thể xóa {target}: {exc}")

    # Cập nhật lại cache menu ứng dụng
    if shutil.which("update-desktop-database"):
        try:
            subprocess.run(
                ["update-desktop-database", str(home / ".local/share/applications")],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass

    return removed, errors


def launch_app(app: AppEntry) -> tuple[bool, str]:
    """Khởi chạy ứng dụng đã chọn với môi trường sạch (tương thích AppImage)."""
    env = clean_host_env()
    try:
        if app.desktop_file and shutil.which("gtk-launch"):
            desktop_id = Path(app.desktop_file).name
            subprocess.Popen(["gtk-launch", desktop_id], env=env, start_new_session=True)
            return True, f"Đang mở {app.name}..."
        if app.exec_cmd:
            # Loại bỏ mã tham số XDG (%u, %U, %f, %F, %i, %c, %k)
            tokens = [t for t in shlex.split(app.exec_cmd) if not re.fullmatch(r"%[a-zA-Z]", t)]
            if tokens:
                subprocess.Popen(tokens, env=env, start_new_session=True)
                return True, f"Đang mở {app.name}..."
        return False, "Ứng dụng này không có lệnh khởi chạy đồ họa."
    except (OSError, ValueError) as exc:
        return False, f"Không thể mở {app.name}: {exc}"
