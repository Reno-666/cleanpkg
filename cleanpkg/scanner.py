"""Quét toàn bộ ứng dụng đã cài trên Linux (Pacman/AUR, Flatpak, Snap, APT, DNF, AppImage/Local)."""

from __future__ import annotations

import configparser
import os
import shlex
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .models import AppEntry, clean_host_env, parse_size_bytes

# Các gói cốt lõi hệ thống bị khóa gỡ để tránh làm hỏng hệ điều hành
PROTECTED_PACKAGES: frozenset[str] = frozenset(
    {
        "base",
        "base-devel",
        "bash",
        "coreutils",
        "dbus",
        "dbus-broker",
        "dpkg",
        "apt",
        "dnf",
        "rpm",
        "filesystem",
        "glibc",
        "grub",
        "initramfs-tools",
        "linux",
        "linux-lts",
        "linux-zen",
        "linux-hardened",
        "linux-firmware",
        "networkmanager",
        "pacman",
        "polkit",
        "shadow",
        "sudo",
        "systemd",
        "systemd-libs",
        "systemd-sysvcompat",
        "util-linux",
        "wayland",
        "xorg-server",
    }
)


@dataclass
class DesktopMeta:
    path: Path
    name: str
    icon: str
    comment: str
    exec_cmd: str
    no_display: bool
    is_hidden: bool
    flatpak_id: str = ""
    appimage_path: str = ""


def _run_cmd(args: list[str], timeout: float = 15.0) -> str:
    env = clean_host_env()
    env["LC_ALL"] = "C"
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=env, check=False)
        return proc.stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def parse_desktop_file(path: Path) -> DesktopMeta | None:
    """Đọc metadata chuẩn XDG từ tệp .desktop (bỏ qua lỗi định dạng)."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read(path, encoding="utf-8")
    except (OSError, configparser.Error, UnicodeDecodeError):
        return None
    if not parser.has_section("Desktop Entry"):
        return None
    sec = parser["Desktop Entry"]
    if sec.get("Type", "").strip() != "Application":
        return None

    name = sec.get("Name", "").strip()
    if not name:
        return None
    icon = sec.get("Icon", "").strip()
    comment = sec.get("Comment", "").strip() or sec.get("GenericName", "").strip()
    exec_cmd = sec.get("Exec", "").strip()
    no_display = sec.get("NoDisplay", "false").strip().lower() == "true"
    is_hidden = sec.get("Hidden", "false").strip().lower() == "true"
    flatpak_id = sec.get("X-Flatpak", "").strip()

    appimage_path = ""
    if exec_cmd:
        try:
            tokens = shlex.split(exec_cmd)
        except ValueError:
            tokens = exec_cmd.split()
        for tok in tokens:
            if tok.lower().endswith(".appimage") and Path(tok).expanduser().exists():
                appimage_path = str(Path(tok).expanduser())
                break
            if tok.startswith("/") and ".appimage" in tok.lower():
                appimage_path = tok
                break

    return DesktopMeta(
        path=path,
        name=name,
        icon=icon,
        comment=comment,
        exec_cmd=exec_cmd,
        no_display=no_display,
        is_hidden=is_hidden,
        flatpak_id=flatpak_id,
        appimage_path=appimage_path,
    )


def collect_desktop_entries() -> list[DesktopMeta]:
    """Thu thập mọi tệp .desktop trên hệ thống và thư mục người dùng."""
    dirs = [
        Path("/usr/share/applications"),
        Path("/usr/local/share/applications"),
        Path("/var/lib/flatpak/exports/share/applications"),
        Path.home() / ".local/share/flatpak/exports/share/applications",
        Path.home() / ".local/share/applications",
    ]
    results: list[DesktopMeta] = []
    seen: set[Path] = set()
    for d in dirs:
        if not d.is_dir():
            continue
        try:
            for item in sorted(d.glob("*.desktop")):
                resolved = item.resolve()
                if resolved in seen:
                    continue
                seen.add(resolved)
                meta = parse_desktop_file(item)
                if meta and not meta.is_hidden:
                    results.append(meta)
        except OSError:
            continue
    return results


def parse_pacman_qi_output(text: str, foreign_pkgs: set[str], desktop_by_pkg: dict[str, DesktopMeta]) -> list[AppEntry]:
    """Phân tích đầu ra `LC_ALL=C pacman -Qei` thành danh sách AppEntry."""
    entries: list[AppEntry] = []
    blocks = [b.strip() for b in text.split("\n\n") if b.strip()]
    for block in blocks:
        fields: dict[str, str] = {}
        last_key = ""
        for line in block.splitlines():
            if " : " in line and not line.startswith(" "):
                k, v = line.split(" : ", 1)
                last_key = k.strip()
                fields[last_key] = v.strip()
            elif last_key:
                fields[last_key] += " " + line.strip()

        pkg_name = fields.get("Name", "")
        if not pkg_name:
            continue

        source = "aur" if pkg_name in foreign_pkgs else "pacman"
        req_raw = fields.get("Required By", "None")
        required_by = [] if req_raw in ("None", "") else req_raw.split()

        meta = desktop_by_pkg.get(pkg_name)
        is_gui = bool(meta and not meta.no_display)
        display_name = meta.name if (meta and not meta.no_display) else pkg_name
        desc = (meta.comment if meta and meta.comment else "") or fields.get("Description", "")

        entries.append(
            AppEntry(
                uid=f"{source}:{pkg_name}",
                name=display_name,
                pkg_id=pkg_name,
                source=source,
                version=fields.get("Version", ""),
                size_bytes=parse_size_bytes(fields.get("Installed Size", "")),
                description=desc,
                install_date=fields.get("Install Date", ""),
                icon_name=meta.icon if meta else "",
                desktop_file=str(meta.path) if meta else "",
                exec_cmd=meta.exec_cmd if meta else "",
                is_gui=is_gui,
                is_protected=pkg_name.lower() in PROTECTED_PACKAGES,
                required_by=required_by,
                extra={"url": fields.get("URL", "")},
            )
        )
    return entries


def _scan_pacman(desktops: list[DesktopMeta]) -> tuple[list[AppEntry], set[Path]]:
    if not shutil.which("pacman"):
        return [], set()

    # Map nhanh file .desktop hệ thống -> tên gói pacman trong 1 lệnh duy nhất
    sys_desktops = [d for d in desktops if str(d.path).startswith("/usr/share/applications/")]
    desktop_by_pkg: dict[str, DesktopMeta] = {}
    owned_paths: set[Path] = set()
    if sys_desktops:
        out = _run_cmd(["pacman", "-Qo", *[str(d.path) for d in sys_desktops]], timeout=15.0)
        by_path = {str(d.path): d for d in sys_desktops}
        for line in out.splitlines():
            if " is owned by " not in line:
                continue
            path_part, owner_part = line.split(" is owned by ", 1)
            pkg = owner_part.strip().split()[0]
            meta = by_path.get(path_part.strip())
            if meta:
                owned_paths.add(meta.path)
                # Ưu tiên desktop file hiển thị (NoDisplay=false) cho mỗi gói
                prev = desktop_by_pkg.get(pkg)
                if prev is None or (prev.no_display and not meta.no_display):
                    desktop_by_pkg[pkg] = meta

    foreign_out = _run_cmd(["pacman", "-Qmq"])
    foreign_pkgs = {line.strip() for line in foreign_out.splitlines() if line.strip()}
    qi_out = _run_cmd(["pacman", "-Qei"], timeout=20.0)
    return parse_pacman_qi_output(qi_out, foreign_pkgs, desktop_by_pkg), owned_paths


def parse_flatpak_output(text: str, desktop_by_fp: dict[str, DesktopMeta]) -> list[AppEntry]:
    """Phân tích đầu ra `flatpak list --app --columns=application,name,version,size,origin,installation`."""
    entries: list[AppEntry] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        cols = line.split("\t")
        if len(cols) < 4:
            continue
        app_id = cols[0].strip()
        name = cols[1].strip() or app_id
        version = cols[2].strip()
        size_bytes = parse_size_bytes(cols[3].strip())
        origin = cols[4].strip() if len(cols) > 4 else ""
        installation = cols[5].strip() if len(cols) > 5 else "system"

        meta = desktop_by_fp.get(app_id)
        entries.append(
            AppEntry(
                uid=f"flatpak:{app_id}:{installation}",
                name=meta.name if meta else name,
                pkg_id=app_id,
                source="flatpak",
                version=version,
                size_bytes=size_bytes,
                description=(meta.comment if meta and meta.comment else f"Flatpak ({origin or 'flathub'})"),
                icon_name=(meta.icon if meta and meta.icon else app_id),
                desktop_file=str(meta.path) if meta else "",
                exec_cmd=(meta.exec_cmd if meta else f"flatpak run {app_id}"),
                is_gui=not (meta and meta.no_display),
                extra={"origin": origin, "installation": installation},
            )
        )
    return entries


def _scan_flatpak(desktops: list[DesktopMeta]) -> list[AppEntry]:
    if not shutil.which("flatpak"):
        return []
    desktop_by_fp: dict[str, DesktopMeta] = {}
    for d in desktops:
        if d.flatpak_id:
            desktop_by_fp[d.flatpak_id] = d
        elif "flatpak/exports" in str(d.path):
            desktop_by_fp[d.path.stem] = d
    out = _run_cmd(["flatpak", "list", "--app", "--columns=application,name,version,size,origin,installation"])
    return parse_flatpak_output(out, desktop_by_fp)


def _scan_snap(desktops: list[DesktopMeta]) -> list[AppEntry]:
    if not shutil.which("snap"):
        return []
    out = _run_cmd(["snap", "list"])
    entries: list[AppEntry] = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 4:
            continue
        name, version = parts[0], parts[1]
        if name in ("bare", "snapd") or name.startswith(("core", "gnome-", "gtk-common")):
            continue
        meta = next((d for d in desktops if name.lower() in d.path.stem.lower()), None)
        entries.append(
            AppEntry(
                uid=f"snap:{name}",
                name=meta.name if meta else name,
                pkg_id=name,
                source="snap",
                version=version,
                description=meta.comment if meta else "Ứng dụng Snap",
                icon_name=meta.icon if meta else name,
                desktop_file=str(meta.path) if meta else "",
                exec_cmd=meta.exec_cmd if meta else f"snap run {name}",
                is_gui=True,
            )
        )
    return entries


def parse_dpkg_output(text: str, manual_pkgs: set[str], desktop_by_stem: dict[str, DesktopMeta]) -> list[AppEntry]:
    """Phân tích đầu ra dpkg-query cho Ubuntu/Debian."""
    entries: list[AppEntry] = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        pkg, version, size_kb, desc = parts[0].strip(), parts[1].strip(), parts[2].strip(), parts[3].strip()
        if manual_pkgs and pkg not in manual_pkgs:
            continue
        meta = desktop_by_stem.get(pkg.lower())
        size_bytes = int(size_kb) * 1024 if size_kb.isdigit() else 0
        entries.append(
            AppEntry(
                uid=f"apt:{pkg}",
                name=meta.name if (meta and not meta.no_display) else pkg,
                pkg_id=pkg,
                source="apt",
                version=version,
                size_bytes=size_bytes,
                description=(meta.comment if meta and meta.comment else desc),
                icon_name=meta.icon if meta else "",
                desktop_file=str(meta.path) if meta else "",
                exec_cmd=meta.exec_cmd if meta else "",
                is_gui=bool(meta and not meta.no_display),
                is_protected=pkg.lower() in PROTECTED_PACKAGES,
            )
        )
    return entries


def _scan_apt(desktops: list[DesktopMeta]) -> list[AppEntry]:
    if not shutil.which("dpkg-query") or shutil.which("pacman"):
        return []
    manual = set(_run_cmd(["apt-mark", "showmanual"]).splitlines()) if shutil.which("apt-mark") else set()
    by_stem = {d.path.stem.lower(): d for d in desktops if str(d.path).startswith("/usr/share/applications/")}
    out = _run_cmd(["dpkg-query", "-W", "-f=${Package}\t${Version}\t${Installed-Size}\t${binary:Summary}\n"])
    return parse_dpkg_output(out, manual, by_stem)


def _scan_dnf(desktops: list[DesktopMeta]) -> list[AppEntry]:
    if not shutil.which("rpm") or not shutil.which("dnf") or shutil.which("pacman"):
        return []
    by_stem = {d.path.stem.lower(): d for d in desktops if str(d.path).startswith("/usr/share/applications/")}
    out = _run_cmd(["rpm", "-qa", "--qf", "%{NAME}\t%{VERSION}-%{RELEASE}\t%{SIZE}\t%{SUMMARY}\n"])
    entries: list[AppEntry] = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        pkg, version, size_raw, desc = parts[0].strip(), parts[1].strip(), parts[2].strip(), parts[3].strip()
        meta = by_stem.get(pkg.lower())
        entries.append(
            AppEntry(
                uid=f"dnf:{pkg}",
                name=meta.name if (meta and not meta.no_display) else pkg,
                pkg_id=pkg,
                source="dnf",
                version=version,
                size_bytes=int(size_raw) if size_raw.isdigit() else 0,
                description=(meta.comment if meta and meta.comment else desc),
                icon_name=meta.icon if meta else "",
                desktop_file=str(meta.path) if meta else "",
                exec_cmd=meta.exec_cmd if meta else "",
                is_gui=bool(meta and not meta.no_display),
                is_protected=pkg.lower() in PROTECTED_PACKAGES,
            )
        )
    return entries


def _scan_local_and_appimages(desktops: list[DesktopMeta], owned_sys_desktops: set[Path]) -> list[AppEntry]:
    """Quét ứng dụng AppImage và ứng dụng cục bộ người dùng cài trong ~/.local/share/applications."""
    entries: list[AppEntry] = []
    seen_appimages: set[Path] = set()
    local_app_dir = str(Path.home() / ".local/share/applications")

    for d in desktops:
        if d.no_display or d.flatpak_id or d.path in owned_sys_desktops:
            continue
        if not str(d.path).startswith(local_app_dir):
            continue

        if d.appimage_path:
            ai_path = Path(d.appimage_path)
            size_b = ai_path.stat().st_size if ai_path.is_file() else 0
            seen_appimages.add(ai_path.resolve())
            entries.append(
                AppEntry(
                    uid=f"appimage:{d.path.stem}",
                    name=d.name,
                    pkg_id=str(ai_path),
                    source="appimage",
                    size_bytes=size_b,
                    description=d.comment or f"AppImage ({ai_path.name})",
                    icon_name=d.icon,
                    desktop_file=str(d.path),
                    exec_cmd=d.exec_cmd,
                    binary_path=str(ai_path),
                    is_gui=True,
                )
            )
        else:
            # Ứng dụng người dùng cài vào ~/.local/bin hoặc ~/.local/share
            bin_path = ""
            size_b = 0
            try:
                first_tok = shlex.split(d.exec_cmd)[0] if d.exec_cmd else ""
                p = Path(first_tok).expanduser()
                if p.is_file() and str(p.resolve()).startswith(str(Path.home())):
                    bin_path = str(p)
                    size_b = p.stat().st_size
            except (ValueError, OSError):
                pass
            entries.append(
                AppEntry(
                    uid=f"local:{d.path.stem}",
                    name=d.name,
                    pkg_id=d.path.stem,
                    source="local",
                    size_bytes=size_b,
                    description=d.comment or "Ứng dụng cài cục bộ (~/.local)",
                    icon_name=d.icon,
                    desktop_file=str(d.path),
                    exec_cmd=d.exec_cmd,
                    binary_path=bin_path,
                    is_gui=True,
                )
            )

    # Quét thêm file *.AppImage đứng riêng trong ~/Applications hoặc ~/Downloads/AppImages
    for folder in (Path.home() / "Applications", Path.home() / ".local/bin"):
        if not folder.is_dir():
            continue
        try:
            for item in folder.iterdir():
                if not item.is_file() or not item.name.lower().endswith(".appimage"):
                    continue
                resolved = item.resolve()
                if resolved in seen_appimages:
                    continue
                seen_appimages.add(resolved)
                clean_name = item.stem.split("-")[0] or item.stem
                entries.append(
                    AppEntry(
                        uid=f"appimage:{resolved}",
                        name=clean_name,
                        pkg_id=str(item),
                        source="appimage",
                        size_bytes=item.stat().st_size,
                        description=f"AppImage độc lập ({item.name})",
                        icon_name="application-x-executable",
                        exec_cmd=str(item),
                        binary_path=str(item),
                        is_gui=True,
                    )
                )
        except OSError:
            continue
    return entries


def scan_all_apps() -> list[AppEntry]:
    """Quét song song mọi nguồn ứng dụng hiện có trên hệ thống Linux."""
    desktops = collect_desktop_entries()
    with ThreadPoolExecutor(max_workers=5) as pool:
        f_pac = pool.submit(_scan_pacman, desktops)
        f_fp = pool.submit(_scan_flatpak, desktops)
        f_snap = pool.submit(_scan_snap, desktops)
        f_apt = pool.submit(_scan_apt, desktops)
        f_dnf = pool.submit(_scan_dnf, desktops)

        pac_apps, owned_sys = f_pac.result()
        all_apps = [
            *pac_apps,
            *f_fp.result(),
            *f_snap.result(),
            *f_apt.result(),
            *f_dnf.result(),
            *_scan_local_and_appimages(desktops, owned_sys),
        ]
    return sorted(all_apps, key=lambda a: (not a.is_gui, a.name.lower()))


def detect_orphans() -> dict[str, list[str]]:
    """Phát hiện gói mồ côi / runtime thừa an toàn (chỉ đọc)."""
    found: dict[str, list[str]] = {}
    if shutil.which("pacman"):
        out = _run_cmd(["pacman", "-Qdtq"])
        pkgs = [x.strip() for x in out.splitlines() if x.strip()]
        if pkgs:
            found["pacman"] = pkgs
    if shutil.which("flatpak"):
        out = _run_cmd(["flatpak", "uninstall", "--unused", "--assumeno"])
        lines = [ln.strip() for ln in out.splitlines() if "." in ln and not ln.startswith(("Proceed", "Nothing"))]
        if lines and "Nothing unused" not in out:
            found["flatpak"] = lines[:30]
    return found
