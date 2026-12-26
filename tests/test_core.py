"""Kiểm thử tự động cho CleanPkg: parser đa distro, bảo vệ leftovers, lệnh gỡ cài đặt và UI."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from cleanpkg.leftovers import delete_leftover_paths, find_leftovers, is_safe_leftover_path
from cleanpkg.models import AppEntry, format_size, parse_size_bytes
from cleanpkg.scanner import (
    DesktopMeta,
    parse_desktop_file,
    parse_dpkg_output,
    parse_flatpak_output,
    parse_pacman_qi_output,
)
from cleanpkg.uninstaller import build_orphan_cleanup_command, build_uninstall_command, remove_local_app, validate_package_id


class TestModelsAndParsers(unittest.TestCase):
    def test_size_parsing_and_formatting(self) -> None:
        self.assertEqual(parse_size_bytes("6.45 MiB"), int(6.45 * 1024 * 1024))
        self.assertEqual(parse_size_bytes("402.3\xa0MB"), int(402.3 * 1_000_000))
        self.assertEqual(parse_size_bytes("0 B"), 0)
        self.assertEqual(format_size(1536), "1.5 KB")
        self.assertEqual(format_size(0), "—")

    def test_parse_pacman_qi(self) -> None:
        sample = """Name            : firefox
Version         : 135.0-1
Description     : Fast, Private & Safe Web Browser
Required By     : None
Installed Size  : 260.50 MiB
Install Date    : Thu Dec 24 12:40:16 2026

Name            : yay-bin
Version         : 12.4.2-1
Description     : Yet another yogurt
Required By     : None
Installed Size  : 10.00 MiB
Install Date    : Thu Dec 24 12:40:16 2026
"""
        dm = DesktopMeta(Path("/usr/share/applications/firefox.desktop"), "Firefox", "firefox", "Web Browser", "firefox %u", False, False)
        entries = parse_pacman_qi_output(sample, {"yay-bin"}, {"firefox": dm})
        self.assertEqual(len(entries), 2)
        ff = entries[0]
        self.assertEqual(ff.source, "pacman")
        self.assertTrue(ff.is_gui)
        self.assertEqual(ff.name, "Firefox")
        self.assertGreater(ff.size_bytes, 250 * 1024 * 1024)
        self.assertEqual(entries[1].source, "aur")
        self.assertFalse(entries[1].is_gui)

    def test_parse_flatpak_and_dpkg(self) -> None:
        fp_out = "org.vinegarhq.Sober\tSober\t1.8.0\t17.8\xa0MB\tflathub\tuser\n"
        fps = parse_flatpak_output(fp_out, {})
        self.assertEqual(len(fps), 1)
        self.assertEqual(fps[0].pkg_id, "org.vinegarhq.Sober")
        self.assertEqual(fps[0].extra["installation"], "user")

        dpkg_out = "vlc\t3.0.20\t2048\tmultimedia player\nlibfoo\t1.0\t100\tlib\n"
        dpkgs = parse_dpkg_output(dpkg_out, {"vlc"}, {})
        self.assertEqual(len(dpkgs), 1)
        self.assertEqual(dpkgs[0].size_bytes, 2048 * 1024)

    def test_parse_desktop_file_appimage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "demo.desktop"
            ai = Path(tmp) / "Demo-1.0.AppImage"
            ai.write_bytes(b"ELF")
            p.write_text(f"[Desktop Entry]\nType=Application\nName=Demo App\nIcon=demo\nExec={ai} %U\n", encoding="utf-8")
            meta = parse_desktop_file(p)
            self.assertIsNotNone(meta)
            assert meta is not None
            self.assertEqual(meta.name, "Demo App")
            self.assertEqual(meta.appimage_path, str(ai))


class TestSafetyAndUninstaller(unittest.TestCase):
    def test_leftover_safety_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            cfg = home / ".config" / "myapp"
            cache = home / ".cache" / "myapp"
            sensitive = home / ".config" / "systemd"
            nested = cfg / "sub"
            cfg.mkdir(parents=True)
            cache.mkdir(parents=True)
            sensitive.mkdir(parents=True)
            nested.mkdir(parents=True)
            (cfg / "a.json").write_text("{}", encoding="utf-8")

            self.assertTrue(is_safe_leftover_path(cfg, home))
            self.assertFalse(is_safe_leftover_path(home, home))
            self.assertFalse(is_safe_leftover_path(home / ".config", home))
            self.assertFalse(is_safe_leftover_path(sensitive, home))
            self.assertFalse(is_safe_leftover_path(nested, home))
            self.assertFalse(is_safe_leftover_path(Path("/etc/passwd"), home))

            app = AppEntry(uid="pacman:myapp", name="MyApp", pkg_id="myapp", source="pacman")
            found = find_leftovers(app, home)
            found_paths = {x.path.resolve() for x in found}
            self.assertIn(cfg.resolve(), found_paths)
            self.assertIn(cache.resolve(), found_paths)

            deleted, errs = delete_leftover_paths([cfg, sensitive, home], home)
            self.assertEqual(deleted, [cfg])
            self.assertEqual(len(errs), 2)
            self.assertFalse(cfg.exists())
            self.assertTrue(sensitive.exists())

    def test_uninstall_commands_and_validation(self) -> None:
        self.assertTrue(validate_package_id("firefox"))
        self.assertTrue(validate_package_id("org.videolan.VLC"))
        self.assertFalse(validate_package_id("-rf"))
        self.assertFalse(validate_package_id("foo; rm -rf /"))

        protected = AppEntry(uid="pacman:glibc", name="glibc", pkg_id="glibc", source="pacman", is_protected=True)
        with self.assertRaises(ValueError):
            build_uninstall_command(protected)

        pac = AppEntry(uid="pacman:vlc", name="VLC", pkg_id="vlc", source="pacman")
        self.assertEqual(build_uninstall_command(pac, purge_deps=True), ["pkexec", "pacman", "-Rns", "--noconfirm", "vlc"])

        fp = AppEntry(uid="flatpak:org.test.App", name="App", pkg_id="org.test.App", source="flatpak", extra={"installation": "user"})
        self.assertEqual(
            build_uninstall_command(fp, delete_flatpak_data=True),
            ["flatpak", "uninstall", "-y", "--user", "--delete-data", "org.test.App"],
        )

        self.assertEqual(build_orphan_cleanup_command("pacman", ["pkg1", "pkg2"]), ["pkexec", "pacman", "-Rns", "--noconfirm", "pkg1", "pkg2"])

    def test_remove_local_app_restricts_to_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            desktop = home / ".local/share/applications/demo.desktop"
            desktop.parent.mkdir(parents=True)
            desktop.write_text("[Desktop Entry]", encoding="utf-8")
            ai = home / "Applications/Demo.AppImage"
            ai.parent.mkdir(parents=True)
            ai.write_bytes(b"app")

            app = AppEntry(
                uid="appimage:demo",
                name="Demo",
                pkg_id=str(ai),
                source="appimage",
                desktop_file=str(desktop),
                binary_path=str(ai),
            )
            removed, errs = remove_local_app(app, home)
            self.assertEqual(len(errs), 0)
            self.assertEqual(len(removed), 2)
            self.assertFalse(desktop.exists())
            self.assertFalse(ai.exists())


class TestUiSmoke(unittest.TestCase):
    def test_mainwindow_and_dialogs_offscreen(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from cleanpkg.app import MainWindow
        from cleanpkg.dialogs import CleanupDialog, UninstallDialog
        from cleanpkg.icons import app_stylesheet, svg_icon

        qt_app = QApplication.instance() or QApplication([])
        qt_app.setStyleSheet(app_stylesheet())
        self.assertFalse(svg_icon("trash").isNull())

        win = MainWindow()
        # Chờ worker quét hoàn tất (hoặc nạp mẫu thử)
        if win._scan_worker:
            win._scan_worker.wait(5000)
        sample = AppEntry(uid="pacman:demo-app", name="Demo App", pkg_id="demo-app", source="pacman", version="1.0", size_bytes=1024 * 1024, is_gui=True)
        win._on_apps_loaded([sample])
        self.assertEqual(win.table.topLevelItemCount(), 1)

        u_dlg = UninstallDialog(sample, [], win)
        self.assertIn("pacman -Rns", u_dlg.lbl_cmd_preview.text())
        c_dlg = CleanupDialog({"pacman": ["orphan1"]}, win)
        self.assertEqual(c_dlg.list_widget.count(), 1)
        u_dlg.close()
        c_dlg.close()
        win.close()


if __name__ == "__main__":
    unittest.main()
