"""Hộp thoại xác nhận gỡ cài đặt (có log trực tiếp & dọn rác cấu hình) và dọn gói mồ côi."""

from __future__ import annotations

import shlex
from pathlib import Path

from PyQt6.QtCore import QProcess, QProcessEnvironment, Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .icons import resolve_app_icon, svg_icon
from .leftovers import delete_leftover_paths
from .models import AppEntry, LeftoverItem, clean_host_env, format_size
from .uninstaller import build_orphan_cleanup_command, build_uninstall_command, remove_local_app


def _make_clean_qprocess_env() -> QProcessEnvironment:
    env = QProcessEnvironment()
    for k, v in clean_host_env().items():
        env.insert(k, v)
    return env


class UninstallDialog(QDialog):
    """Xác nhận gỡ cài đặt minh bạch: hiển thị lệnh thật, dọn leftovers tùy chọn, log thời gian thực."""

    def __init__(self, app: AppEntry, leftovers: list[LeftoverItem], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.app = app
        self.leftovers = leftovers
        self.succeeded = False
        self._proc: QProcess | None = None

        self.setWindowTitle(f"Gỡ cài đặt — {app.name}")
        self.setMinimumSize(580, 480)
        self._build_ui()
        self._update_command_preview()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(12)

        # Header thông tin ứng dụng
        head_box = QFrame()
        head_box.setObjectName("InfoBox")
        head_lay = QHBoxLayout(head_box)
        head_lay.setContentsMargins(14, 12, 14, 12)
        head_lay.setSpacing(12)

        ic = QLabel()
        ic.setPixmap(resolve_app_icon(self.app.icon_name, self.app.source).pixmap(42, 42))
        head_lay.addWidget(ic)

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        title = QLabel(self.app.name)
        title.setStyleSheet("font-size: 16px; font-weight: 700;")
        info_col.addWidget(title)

        sub = QLabel(f"{self.app.source_label} · {self.app.pkg_id} · {format_size(self.app.size_bytes)}")
        sub.setObjectName("MutedText")
        sub.setWordWrap(True)
        info_col.addWidget(sub)
        head_lay.addLayout(info_col, 1)
        lay.addWidget(head_box)

        # Cảnh báo nếu có gói khác đang phụ thuộc
        if self.app.required_by:
            warn = QFrame()
            warn.setObjectName("WarnBox")
            wlay = QHBoxLayout(warn)
            wlay.setContentsMargins(12, 10, 12, 10)
            w_ic = QLabel()
            w_ic.setPixmap(svg_icon("alert", "#F59E0B", 18).pixmap(18, 18))
            wlay.addWidget(w_ic)
            w_txt = QLabel(
                f"Cảnh báo phụ thuộc: Gói này đang được dùng bởi {', '.join(self.app.required_by[:6])}"
                + ("..." if len(self.app.required_by) > 6 else ".")
            )
            w_txt.setWordWrap(True)
            wlay.addWidget(w_txt, 1)
            lay.addWidget(warn)

        # Tuỳ chọn gỡ gói
        self.chk_purge = QCheckBox("Gỡ kèm thư viện phụ thuộc không còn ai dùng (pacman -Rns / apt purge)")
        self.chk_purge.setChecked(True)
        self.chk_purge.setVisible(self.app.source in ("pacman", "aur", "apt"))
        self.chk_purge.toggled.connect(self._update_command_preview)
        lay.addWidget(self.chk_purge)

        self.chk_fp_data = QCheckBox("Xóa luôn dữ liệu sandbox Flatpak (--delete-data)")
        self.chk_fp_data.setChecked(False)
        self.chk_fp_data.setVisible(self.app.source == "flatpak")
        self.chk_fp_data.toggled.connect(self._update_command_preview)
        lay.addWidget(self.chk_fp_data)

        # Danh sách rác cấu hình / cache phát hiện được
        lbl_left = QLabel(f"DỮ LIỆU & CACHE CÒN SÓT TRONG THƯ MỤC CÁ NHÂN ({len(self.leftovers)})")
        lbl_left.setObjectName("SectionTitle")
        lay.addWidget(lbl_left)

        self.left_list = QListWidget()
        self.left_list.setMaximumHeight(130)
        if not self.leftovers:
            placeholder = QListWidgetItem("Không phát hiện thư mục cấu hình/cache nào trùng khớp.")
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            self.left_list.addItem(placeholder)
        else:
            for item in self.leftovers:
                li = QListWidgetItem(f"[{item.kind.upper()}]  {item.path}   ({format_size(item.size_bytes)})")
                li.setFlags(li.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                li.setCheckState(Qt.CheckState.Checked if item.selected_default else Qt.CheckState.Unchecked)
                li.setData(Qt.ItemDataRole.UserRole, item.path)
                self.left_list.addItem(li)
        lay.addWidget(self.left_list)

        # Lệnh sẽ thực thi (minh bạch)
        lbl_cmd = QLabel("LỆNH SẼ THỰC THI")
        lbl_cmd.setObjectName("SectionTitle")
        lay.addWidget(lbl_cmd)

        self.lbl_cmd_preview = QLabel("")
        self.lbl_cmd_preview.setStyleSheet(
            "background-color: #090F1D; border: 1px solid #26324A; border-radius: 6px; "
            "padding: 8px 10px; font-family: monospace; color: #93C5FD;"
        )
        self.lbl_cmd_preview.setWordWrap(True)
        lay.addWidget(self.lbl_cmd_preview)

        # Console log trực tiếp
        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("LogConsole")
        self.log_view.setReadOnly(True)
        self.log_view.setPlaceholderText("Nhật ký tiến trình gỡ cài đặt sẽ hiển thị trực tiếp tại đây...")
        self.log_view.setMinimumHeight(110)
        lay.addWidget(self.log_view, 1)

        # Nút hành động
        btn_row = QHBoxLayout()
        btn_row.addStretch()

        self.btn_close = QPushButton("Hủy")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_close)

        self.btn_confirm = QPushButton("Xác nhận gỡ cài đặt")
        self.btn_confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_confirm.setIcon(svg_icon("trash", "#FFFFFF", 16))
        self.btn_confirm.setProperty("variant", "danger")
        self.btn_confirm.clicked.connect(self._start_uninstall)
        btn_row.addWidget(self.btn_confirm)
        lay.addLayout(btn_row)

    def _update_command_preview(self) -> None:
        try:
            cmd = build_uninstall_command(
                self.app,
                purge_deps=self.chk_purge.isChecked(),
                delete_flatpak_data=self.chk_fp_data.isChecked(),
            )
            if cmd:
                self.lbl_cmd_preview.setText(" ".join(shlex.quote(c) for c in cmd))
            else:
                self.lbl_cmd_preview.setText(f"Xóa trực tiếp tệp cục bộ của {self.app.name} trong $HOME")
        except ValueError as exc:
            self.lbl_cmd_preview.setText(str(exc))
            self.btn_confirm.setEnabled(False)

    def _selected_leftover_paths(self) -> list[Path]:
        paths: list[Path] = []
        for idx in range(self.left_list.count()):
            item = self.left_list.item(idx)
            if item and item.checkState() == Qt.CheckState.Checked:
                p = item.data(Qt.ItemDataRole.UserRole)
                if isinstance(p, Path):
                    paths.append(p)
        return paths

    def _append_log(self, text: str) -> None:
        self.log_view.appendPlainText(text.rstrip("\n"))

    def _start_uninstall(self) -> None:
        self.btn_confirm.setEnabled(False)
        self.btn_close.setEnabled(False)
        self.chk_purge.setEnabled(False)
        self.chk_fp_data.setEnabled(False)
        self.left_list.setEnabled(False)

        if self.app.source in ("appimage", "local"):
            self._append_log(f"==> Đang gỡ ứng dụng cục bộ: {self.app.name}")
            removed, errs = remove_local_app(self.app)
            for r in removed:
                self._append_log(f"  Đã xóa: {r}")
            for e in errs:
                self._append_log(f"  Lỗi: {e}")
            self._finish_with_leftovers(ok=len(errs) == 0)
            return

        try:
            cmd = build_uninstall_command(
                self.app,
                purge_deps=self.chk_purge.isChecked(),
                delete_flatpak_data=self.chk_fp_data.isChecked(),
            )
        except ValueError as exc:
            self._append_log(f"Lỗi: {exc}")
            self.btn_close.setEnabled(True)
            return

        self._append_log(f"$ {' '.join(cmd)}")
        self._proc = QProcess(self)
        self._proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._proc.setProcessEnvironment(_make_clean_qprocess_env())
        self._proc.readyReadStandardOutput.connect(self._on_proc_output)
        self._proc.finished.connect(self._on_proc_finished)
        self._proc.start(cmd[0], cmd[1:])

    def _on_proc_output(self) -> None:
        if not self._proc:
            return
        raw = bytes(self._proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        if raw.strip():
            self._append_log(raw)

    def _on_proc_finished(self, exit_code: int, _status: QProcess.ExitStatus) -> None:
        if exit_code == 0:
            self._append_log("==> Gỡ cài đặt gói thành công.")
            self._finish_with_leftovers(ok=True)
        else:
            self._append_log(f"==> Tiến trình dừng với mã lỗi {exit_code} (có thể bạn đã hủy xác thực mật khẩu hoặc có xung đột phụ thuộc).")
            self.btn_close.setText("Đóng")
            self.btn_close.setEnabled(True)
            self.btn_confirm.setEnabled(True)

    def _finish_with_leftovers(self, ok: bool) -> None:
        if ok:
            targets = self._selected_leftover_paths()
            if targets:
                self._append_log("==> Đang dọn dữ liệu/cache đã chọn...")
                deleted, errs = delete_leftover_paths(targets)
                for p in deleted:
                    self._append_log(f"  Đã dọn: {p}")
                for e in errs:
                    self._append_log(f"  Cảnh báo: {e}")
            self.succeeded = True
            self.btn_close.setText("Hoàn tất")
            self.btn_close.setProperty("variant", "primary")
            self.btn_close.style().unpolish(self.btn_close)
            self.btn_close.style().polish(self.btn_close)
            self.btn_close.clicked.disconnect()
            self.btn_close.clicked.connect(self.accept)
        self.btn_close.setEnabled(True)


class CleanupDialog(QDialog):
    """Hộp thoại kiểm tra và dọn gói mồ côi (pacman orphans & flatpak unused runtimes)."""

    def __init__(self, orphans: dict[str, list[str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.orphans = orphans
        self.changed = False
        self._proc: QProcess | None = None

        self.setWindowTitle("Dọn dẹp gói thừa & runtime không còn dùng")
        self.setMinimumSize(540, 420)
        self._build_ui()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(12)

        intro = QLabel(
            "Các gói mồ côi là thư viện được cài theo phần mềm cũ nhưng không còn ứng dụng nào phụ thuộc."
        )
        intro.setObjectName("MutedText")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        self.list_widget = QListWidget()
        self.list_widget.setMaximumHeight(150)
        if not self.orphans:
            item = QListWidgetItem("Hệ thống đang sạch sẽ — không phát hiện gói mồ côi nào.")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list_widget.addItem(item)
        else:
            for src, pkgs in self.orphans.items():
                for pkg in pkgs:
                    self.list_widget.addItem(f"[{src.upper()}]  {pkg}")
        lay.addWidget(self.list_widget)

        btn_bar = QHBoxLayout()
        self.btn_clean_pacman = QPushButton(f"Dọn {len(self.orphans.get('pacman', []))} gói Pacman thừa")
        self.btn_clean_pacman.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clean_pacman.setProperty("variant", "primary")
        self.btn_clean_pacman.setVisible("pacman" in self.orphans)
        self.btn_clean_pacman.clicked.connect(lambda: self._run_cleanup("pacman"))
        btn_bar.addWidget(self.btn_clean_pacman)

        self.btn_clean_fp = QPushButton("Dọn Flatpak runtime thừa")
        self.btn_clean_fp.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clean_fp.setProperty("variant", "primary")
        self.btn_clean_fp.setVisible("flatpak" in self.orphans)
        self.btn_clean_fp.clicked.connect(lambda: self._run_cleanup("flatpak"))
        btn_bar.addWidget(self.btn_clean_fp)
        btn_bar.addStretch()
        lay.addLayout(btn_bar)

        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("LogConsole")
        self.log_view.setReadOnly(True)
        self.log_view.setPlaceholderText("Nhật ký dọn dẹp sẽ hiển thị tại đây...")
        lay.addWidget(self.log_view, 1)

        bottom = QHBoxLayout()
        bottom.addStretch()
        self.btn_close = QPushButton("Đóng")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.accept)
        bottom.addWidget(self.btn_close)
        lay.addLayout(bottom)

    def _run_cleanup(self, source: str) -> None:
        cmd = build_orphan_cleanup_command(source, self.orphans.get(source, []))
        if not cmd:
            return
        self.btn_clean_pacman.setEnabled(False)
        self.btn_clean_fp.setEnabled(False)
        self.btn_close.setEnabled(False)
        self.log_view.appendPlainText(f"$ {' '.join(cmd)}")

        self._proc = QProcess(self)
        self._proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._proc.setProcessEnvironment(_make_clean_qprocess_env())
        self._proc.readyReadStandardOutput.connect(
            lambda: self.log_view.appendPlainText(
                bytes(self._proc.readAllStandardOutput()).decode("utf-8", errors="replace").rstrip("\n")
            )
            if self._proc
            else None
        )
        self._proc.finished.connect(lambda code, _st, s=source: self._on_done(code, s))
        self._proc.start(cmd[0], cmd[1:])

    def _on_done(self, code: int, source: str) -> None:
        if code == 0:
            self.changed = True
            self.orphans.pop(source, None)
            self.log_view.appendPlainText(f"==> Dọn dẹp {source} hoàn tất!")
            if source == "pacman":
                self.btn_clean_pacman.setVisible(False)
            elif source == "flatpak":
                self.btn_clean_fp.setVisible(False)
        else:
            self.log_view.appendPlainText(f"==> Dừng với mã lỗi {code}.")
            self.btn_clean_pacman.setEnabled(True)
            self.btn_clean_fp.setEnabled(True)
        self.btn_close.setEnabled(True)
