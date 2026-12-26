"""Cửa sổ chính CleanPkg — App Shell Minimalism & Swiss Dark cho quản lý và gỡ ứng dụng Linux."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QSize, Qt, QThread, QUrl, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QDesktopServices, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import __app_name__, __version__
from .dialogs import CleanupDialog, UninstallDialog
from .icons import TOKENS, app_stylesheet, brand_icon_path, resolve_app_icon, svg_icon
from .leftovers import find_leftovers
from .models import SOURCE_COLORS, SOURCE_LABELS, AppEntry, LeftoverItem, format_size
from .scanner import detect_orphans, scan_all_apps
from .uninstaller import launch_app


class ScanAppsWorker(QThread):
    """Quét danh sách ứng dụng ở luồng nền để UI khởi động tức thì."""

    loaded = pyqtSignal(list)

    def run(self) -> None:
        self.loaded.emit(scan_all_apps())


class LeftoverScanWorker(QThread):
    """Quét rác cấu hình & cache của ứng dụng đang chọn ở luồng nền."""

    found = pyqtSignal(str, list)

    def __init__(self, app: AppEntry) -> None:
        super().__init__()
        self._app = app

    def run(self) -> None:
        self.found.emit(self._app.uid, find_leftovers(self._app))


class OrphanScanWorker(QThread):
    """Quét gói mồ côi hệ thống ở luồng nền."""

    ready = pyqtSignal(dict)

    def run(self) -> None:
        self.ready.emit(detect_orphans())


class NumericTreeItem(QTreeWidgetItem):
    """QTreeWidgetItem hỗ trợ sắp xếp cột dung lượng chính xác theo số byte."""

    def __lt__(self, other: QTreeWidgetItem) -> bool:
        col = self.treeWidget().sortColumn() if self.treeWidget() else 0
        if col == 3:
            a = self.data(3, Qt.ItemDataRole.UserRole) or 0
            b = other.data(3, Qt.ItemDataRole.UserRole) or 0
            return a < b
        return super().__lt__(other)


class MainWindow(QMainWindow):
    """Cửa sổ chính quản lý và gỡ ứng dụng Linux."""

    def __init__(self) -> None:
        super().__init__()
        self.all_apps: list[AppEntry] = []
        self.apps_by_uid: dict[str, AppEntry] = {}
        self.selected_app: AppEntry | None = None
        self.selected_leftovers: list[LeftoverItem] = []
        self.active_source_filter: str = "__ALL__"
        self._scan_worker: ScanAppsWorker | None = None
        self._leftover_worker: LeftoverScanWorker | None = None
        self._orphan_worker: OrphanScanWorker | None = None

        self.setWindowTitle(f"{__app_name__} v{__version__} — Quản lý & Gỡ ứng dụng Linux")
        self.resize(1340, 820)
        self._setup_window_icon()
        self._build_ui()
        self._setup_shortcuts()
        self.refresh_apps()

    def _setup_window_icon(self) -> None:
        p = brand_icon_path()
        if p:
            self.setWindowIcon(QIcon(str(p)))
        else:
            self.setWindowIcon(svg_icon("package", TOKENS["accent_hover"], 24))

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_sidebar())
        root.addWidget(self._build_center(), 1)
        root.addWidget(self._build_detail_panel())

    def _build_sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(235)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(14, 16, 14, 14)
        lay.setSpacing(12)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        ic_lbl = QLabel()
        p = brand_icon_path()
        ic_lbl.setPixmap((QIcon(str(p)) if p else svg_icon("package", "#10B981", 28)).pixmap(28, 28))
        brand_row.addWidget(ic_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(0)
        b_title = QLabel("CleanPkg")
        b_title.setObjectName("BrandTitle")
        b_sub = QLabel("Quản lý ứng dụng Linux")
        b_sub.setObjectName("MutedText")
        title_col.addWidget(b_title)
        title_col.addWidget(b_sub)
        brand_row.addLayout(title_col, 1)
        lay.addLayout(brand_row)

        lbl = QLabel("NGUỒN ỨNG DỤNG")
        lbl.setObjectName("SectionTitle")
        lay.addWidget(lbl)

        self.source_list = QListWidget()
        self.source_list.setObjectName("SourceList")
        self.source_list.itemClicked.connect(self._on_source_clicked)
        lay.addWidget(self.source_list, 1)

        self.btn_cleanup = QPushButton("Dọn gói thừa / rác")
        self.btn_cleanup.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cleanup.setIcon(svg_icon("sparkles", "#FFFFFF", 16))
        self.btn_cleanup.setProperty("variant", "primary")
        self.btn_cleanup.setToolTip("Kiểm tra và xóa thư viện mồ côi (Pacman / Flatpak)")
        self.btn_cleanup.clicked.connect(self._open_cleanup_dialog)
        lay.addWidget(self.btn_cleanup)
        return side

    def _build_center(self) -> QWidget:
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(12)

        # KPI Strip (3 thẻ thống kê gọn)
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self.lbl_kpi_count = self._add_kpi_card(kpi_row, "ỨNG DỤNG ĐANG HIỂN THỊ", "—")
        self.lbl_kpi_size = self._add_kpi_card(kpi_row, "DUNG LƯỢNG ƯỚC TÍNH", "—")
        self.lbl_kpi_sources = self._add_kpi_card(kpi_row, "NGUỒN HỆ THỐNG", "Đang quét...")
        lay.addLayout(kpi_row)

        # Thanh tìm kiếm & sắp xếp
        bar = QHBoxLayout()
        bar.setSpacing(10)

        self.inp_search = QLineEdit()
        self.inp_search.setPlaceholderText("Tìm ứng dụng theo tên, tên gói hoặc mô tả... (Ctrl+F)")
        self.inp_search.setClearButtonEnabled(True)
        self.inp_search.textChanged.connect(self._render_table)
        bar.addWidget(self.inp_search, 1)

        self.cmb_sort = QComboBox()
        self.cmb_sort.addItem("Dung lượng lớn nhất", "size_desc")
        self.cmb_sort.addItem("Tên A → Z", "name_asc")
        self.cmb_sort.addItem("Theo nguồn cài", "source")
        self.cmb_sort.currentIndexChanged.connect(self._render_table)
        bar.addWidget(self.cmb_sort)

        self.chk_show_cli = QCheckBox("Hiện gói CLI / thư viện")
        self.chk_show_cli.setToolTip("Mặc định chỉ hiện ứng dụng có giao diện (Desktop, Flatpak, AppImage)")
        self.chk_show_cli.toggled.connect(self._on_cli_toggle)
        bar.addWidget(self.chk_show_cli)

        self.btn_refresh = QPushButton("Làm mới")
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.setIcon(svg_icon("refresh", "#FFFFFF", 15))
        self.btn_refresh.setToolTip("Quét lại danh sách ứng dụng (F5)")
        self.btn_refresh.clicked.connect(self.refresh_apps)
        bar.addWidget(self.btn_refresh)
        lay.addLayout(bar)

        # Bảng ứng dụng chính
        self.table = QTreeWidget()
        self.table.setObjectName("AppTable")
        self.table.setColumnCount(4)
        self.table.setHeaderLabels(["Ứng dụng", "Nguồn", "Phiên bản", "Dung lượng"])
        self.table.setRootIsDecorated(False)
        self.table.setAlternatingRowColors(True)
        self.table.setUniformRowHeights(True)
        self.table.setIconSize(QSize(28, 28))
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSortingEnabled(False)
        self.table.itemSelectionChanged.connect(self._on_table_selection)

        hdr = self.table.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        lay.addWidget(self.table, 1)
        return wrap

    def _add_kpi_card(self, parent_row: QHBoxLayout, label: str, value: str) -> QLabel:
        card = QFrame()
        card.setObjectName("KpiCard")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(14, 10, 14, 10)
        c_lay.setSpacing(2)
        t = QLabel(label)
        t.setObjectName("SectionTitle")
        v = QLabel(value)
        v.setObjectName("KpiValue")
        c_lay.addWidget(t)
        c_lay.addWidget(v)
        parent_row.addWidget(card, 1)
        return v

    def _build_detail_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("DetailPanel")
        panel.setFixedWidth(325)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        sec = QLabel("CHI TIẾT ỨNG DỤNG")
        sec.setObjectName("SectionTitle")
        lay.addWidget(sec)

        # Đầu thẻ chi tiết
        head = QHBoxLayout()
        head.setSpacing(12)
        self.det_icon = QLabel()
        self.det_icon.setFixedSize(48, 48)
        self.det_icon.setPixmap(svg_icon("package", "#94A3B8", 40).pixmap(44, 44))
        head.addWidget(self.det_icon)

        name_col = QVBoxLayout()
        name_col.setSpacing(3)
        self.det_name = QLabel("Chọn một ứng dụng")
        self.det_name.setStyleSheet("font-size: 16px; font-weight: 700;")
        self.det_name.setWordWrap(True)
        name_col.addWidget(self.det_name)

        self.det_badge = QLabel("—")
        self.det_badge.setObjectName("MutedText")
        name_col.addWidget(self.det_badge)
        head.addLayout(name_col, 1)
        lay.addLayout(head)

        self.det_desc = QLabel("Nhấp vào một hàng trong bảng để xem thông tin, dữ liệu cấu hình và gỡ cài đặt.")
        self.det_desc.setObjectName("MutedText")
        self.det_desc.setWordWrap(True)
        lay.addWidget(self.det_desc)

        # Hộp thông số kỹ thuật
        meta_box = QFrame()
        meta_box.setObjectName("InfoBox")
        m_lay = QVBoxLayout(meta_box)
        m_lay.setContentsMargins(12, 10, 12, 10)
        m_lay.setSpacing(6)
        self.det_pkg = QLabel("Gói: —")
        self.det_pkg.setWordWrap(True)
        self.det_ver = QLabel("Phiên bản: —")
        self.det_size = QLabel("Dung lượng: —")
        self.det_date = QLabel("Ngày cài: —")
        self.det_date.setWordWrap(True)
        for lbl in (self.det_pkg, self.det_ver, self.det_size, self.det_date):
            lbl.setStyleSheet("font-size: 12px; color: #E2E8F0;")
            m_lay.addWidget(lbl)
        lay.addWidget(meta_box)

        # Hộp cảnh báo gói hệ thống hoặc phụ thuộc
        self.det_notice = QFrame()
        self.det_notice.setObjectName("ProtectedBox")
        self.det_notice.setVisible(False)
        n_lay = QHBoxLayout(self.det_notice)
        n_lay.setContentsMargins(10, 8, 10, 8)
        self.det_notice_lbl = QLabel("")
        self.det_notice_lbl.setWordWrap(True)
        self.det_notice_lbl.setStyleSheet("font-size: 12px;")
        n_lay.addWidget(self.det_notice_lbl)
        lay.addWidget(self.det_notice)

        # Rác cấu hình / cache phát hiện
        l_head = QHBoxLayout()
        l_title = QLabel("DỮ LIỆU & CACHE CỤC BỘ")
        l_title.setObjectName("SectionTitle")
        l_head.addWidget(l_title)
        l_head.addStretch()
        self.det_leftover_total = QLabel("")
        self.det_leftover_total.setObjectName("MutedText")
        l_head.addWidget(self.det_leftover_total)
        lay.addLayout(l_head)

        self.det_leftovers = QListWidget()
        self.det_leftovers.setMaximumHeight(135)
        self.det_leftovers.itemDoubleClicked.connect(self._open_leftover_folder)
        lay.addWidget(self.det_leftovers)

        lay.addStretch()

        # Hành động chính
        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.btn_launch = QPushButton("Mở app")
        self.btn_launch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_launch.setIcon(svg_icon("play", "#FFFFFF", 15))
        self.btn_launch.setEnabled(False)
        self.btn_launch.clicked.connect(self._launch_selected)
        act_row.addWidget(self.btn_launch, 1)

        self.btn_open_desktop = QPushButton("Thư mục")
        self.btn_open_desktop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_desktop.setIcon(svg_icon("folder", "#FFFFFF", 15))
        self.btn_open_desktop.setEnabled(False)
        self.btn_open_desktop.setToolTip("Mở thư mục chứa tệp .desktop hoặc AppImage")
        self.btn_open_desktop.clicked.connect(self._open_app_location)
        act_row.addWidget(self.btn_open_desktop, 1)
        lay.addLayout(act_row)

        self.btn_uninstall = QPushButton("Gỡ cài đặt ứng dụng...")
        self.btn_uninstall.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_uninstall.setIcon(svg_icon("trash", "#FFFFFF", 16))
        self.btn_uninstall.setProperty("variant", "danger")
        self.btn_uninstall.setEnabled(False)
        self.btn_uninstall.setToolTip("Gỡ ứng dụng và tùy chọn dọn rác cấu hình (Del)")
        self.btn_uninstall.clicked.connect(self._uninstall_selected)
        lay.addWidget(self.btn_uninstall)

        hint = QLabel("Phím tắt: Ctrl+F tìm · F5 làm mới · Del gỡ ứng dụng")
        hint.setObjectName("MutedText")
        lay.addWidget(hint)
        return panel

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+F"), self, activated=lambda: self.inp_search.setFocus())
        QShortcut(QKeySequence("F5"), self, activated=self.refresh_apps)
        QShortcut(QKeySequence("Delete"), self, activated=self._uninstall_selected)

    def refresh_apps(self) -> None:
        if self._scan_worker and self._scan_worker.isRunning():
            return
        self.btn_refresh.setEnabled(False)
        self.btn_refresh.setText("Đang quét...")
        self.statusBar().showMessage("Đang quét ứng dụng từ Pacman/AUR, Flatpak, Snap, APT, DNF và AppImage...")
        self._scan_worker = ScanAppsWorker()
        self._scan_worker.loaded.connect(self._on_apps_loaded)
        self._scan_worker.start()

    def _on_apps_loaded(self, apps: list[AppEntry]) -> None:
        self.all_apps = apps
        self.apps_by_uid = {a.uid: a for a in apps}
        self.btn_refresh.setEnabled(True)
        self.btn_refresh.setText("Làm mới")
        self._rebuild_source_sidebar()
        self._render_table()
        sources = sorted({a.source_label for a in apps})
        self.lbl_kpi_sources.setText(f"{len(sources)} nguồn")
        self.statusBar().showMessage(f"Đã tải {len(apps)} mục từ: {', '.join(sources) if sources else 'không có'}.", 5000)

    def _visible_pool(self) -> list[AppEntry]:
        if self.chk_show_cli.isChecked():
            return self.all_apps
        return [a for a in self.all_apps if a.is_gui]

    def _rebuild_source_sidebar(self) -> None:
        pool = self._visible_pool()
        counts: dict[str, int] = {}
        for a in pool:
            counts[a.source] = counts.get(a.source, 0) + 1

        self.source_list.clear()
        items = [("__ALL__", "Tất cả ứng dụng", len(pool), "app_grid")]
        for key in ("pacman", "aur", "flatpak", "snap", "apt", "dnf", "appimage", "local"):
            if counts.get(key, 0) > 0:
                icon_k = "layers" if key == "flatpak" else ("box" if key == "appimage" else "package")
                items.append((key, SOURCE_LABELS[key], counts[key], icon_k))

        selected_found = False
        for key, title, cnt, ic_name in items:
            it = QListWidgetItem(f"{title}  ({cnt})")
            it.setData(Qt.ItemDataRole.UserRole, key)
            it.setIcon(svg_icon(ic_name, "#94A3B8", 16))
            self.source_list.addItem(it)
            if key == self.active_source_filter:
                self.source_list.setCurrentItem(it)
                selected_found = True

        if not selected_found and self.source_list.count() > 0:
            self.active_source_filter = "__ALL__"
            self.source_list.setCurrentRow(0)

    def _on_source_clicked(self, item: QListWidgetItem) -> None:
        self.active_source_filter = str(item.data(Qt.ItemDataRole.UserRole) or "__ALL__")
        self._render_table()

    def _on_cli_toggle(self) -> None:
        self._rebuild_source_sidebar()
        self._render_table()

    def _filtered_apps(self) -> list[AppEntry]:
        pool = self._visible_pool()
        q = self.inp_search.text().strip().lower()
        filtered: list[AppEntry] = []
        for a in pool:
            if self.active_source_filter != "__ALL__" and a.source != self.active_source_filter:
                continue
            if q and q not in f"{a.name} {a.pkg_id} {a.description}".lower():
                continue
            filtered.append(a)

        sort_mode = self.cmb_sort.currentData()
        if sort_mode == "size_desc":
            filtered.sort(key=lambda a: (-a.size_bytes, a.name.lower()))
        elif sort_mode == "source":
            filtered.sort(key=lambda a: (a.source, a.name.lower()))
        else:
            filtered.sort(key=lambda a: a.name.lower())
        return filtered

    def _render_table(self) -> None:
        apps = self._filtered_apps()
        total_size = sum(a.size_bytes for a in apps)
        self.lbl_kpi_count.setText(str(len(apps)))
        self.lbl_kpi_size.setText(format_size(total_size))

        prev_uid = self.selected_app.uid if self.selected_app else None
        self.table.setUpdatesEnabled(False)
        self.table.clear()

        row_to_select: QTreeWidgetItem | None = None
        for app in apps:
            label = app.name if app.name.lower() == app.pkg_id.lower() else f"{app.name}  ({app.pkg_id})"
            item = NumericTreeItem([label, app.source_label, app.version or "—", format_size(app.size_bytes)])
            item.setData(0, Qt.ItemDataRole.UserRole, app.uid)
            item.setData(3, Qt.ItemDataRole.UserRole, app.size_bytes)
            item.setIcon(0, resolve_app_icon(app.icon_name, app.source))
            item.setTextAlignment(3, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            _, fg_hex = SOURCE_COLORS.get(app.source, ("#1E293B", "#CBD5E1"))
            item.setForeground(1, QBrush(QColor(fg_hex)))
            item.setForeground(2, QBrush(QColor("#94A3B8")))
            self.table.addTopLevelItem(item)
            if app.uid == prev_uid:
                row_to_select = item

        self.table.setUpdatesEnabled(True)
        if row_to_select:
            self.table.setCurrentItem(row_to_select)
        elif self.table.topLevelItemCount() > 0:
            self.table.setCurrentItem(self.table.topLevelItem(0))
        else:
            self._clear_detail_panel()

    def _on_table_selection(self) -> None:
        items = self.table.selectedItems()
        if not items:
            self._clear_detail_panel()
            return
        uid = items[0].data(0, Qt.ItemDataRole.UserRole)
        app = self.apps_by_uid.get(uid)
        if app:
            self._show_detail(app)

    def _clear_detail_panel(self) -> None:
        self.selected_app = None
        self.selected_leftovers = []
        self.det_name.setText("Không có ứng dụng")
        self.det_badge.setText("—")
        self.det_desc.setText("Thử thay đổi bộ lọc nguồn hoặc từ khóa tìm kiếm.")
        self.det_pkg.setText("Gói: —")
        self.det_ver.setText("Phiên bản: —")
        self.det_size.setText("Dung lượng: —")
        self.det_date.setText("Ngày cài: —")
        self.det_notice.setVisible(False)
        self.det_leftovers.clear()
        self.det_leftover_total.setText("")
        self.btn_launch.setEnabled(False)
        self.btn_open_desktop.setEnabled(False)
        self.btn_uninstall.setEnabled(False)

    def _show_detail(self, app: AppEntry) -> None:
        self.selected_app = app
        self.selected_leftovers = []

        self.det_icon.setPixmap(resolve_app_icon(app.icon_name, app.source).pixmap(44, 44))
        self.det_name.setText(app.name)
        scope = f" ({app.extra['installation']})" if app.extra.get("installation") else ""
        self.det_badge.setText(f"{app.source_label}{scope}")
        self.det_desc.setText(app.description or "Không có mô tả.")
        self.det_pkg.setText(f"Mã gói: {app.pkg_id}")
        self.det_ver.setText(f"Phiên bản: {app.version or '—'}")
        self.det_size.setText(f"Dung lượng: {format_size(app.size_bytes)}")
        self.det_date.setText(f"Ngày cài: {app.install_date or '—'}")

        if app.is_protected:
            self.det_notice.setObjectName("ProtectedBox")
            self.det_notice_lbl.setText("Gói cốt lõi hệ thống: Đã khóa nút gỡ để bảo vệ Linux.")
            self.det_notice.setVisible(True)
        elif app.required_by:
            self.det_notice.setObjectName("WarnBox")
            self.det_notice_lbl.setText(
                f"Đang được phụ thuộc bởi: {', '.join(app.required_by[:4])}"
                + ("..." if len(app.required_by) > 4 else "")
            )
            self.det_notice.setVisible(True)
        else:
            self.det_notice.setVisible(False)
        self.det_notice.style().unpolish(self.det_notice)
        self.det_notice.style().polish(self.det_notice)

        self.btn_launch.setEnabled(bool(app.desktop_file or app.exec_cmd))
        self.btn_open_desktop.setEnabled(bool(app.desktop_file or app.binary_path))
        self.btn_uninstall.setEnabled(not app.is_protected)

        # Quét rác cấu hình/cache bất đồng bộ
        self.det_leftovers.clear()
        self.det_leftovers.addItem("Đang kiểm tra dữ liệu cấu hình/cache...")
        self.det_leftover_total.setText("")
        self._leftover_worker = LeftoverScanWorker(app)
        self._leftover_worker.found.connect(self._on_leftovers_found)
        self._leftover_worker.start()

    def _on_leftovers_found(self, uid: str, leftovers: list[LeftoverItem]) -> None:
        if not self.selected_app or self.selected_app.uid != uid:
            return
        self.selected_leftovers = leftovers
        self.det_leftovers.clear()
        if not leftovers:
            self.det_leftovers.addItem("Không có tệp cấu hình/cache khớp.")
            self.det_leftover_total.setText("0 B")
            return
        total = sum(i.size_bytes for i in leftovers)
        self.det_leftover_total.setText(format_size(total))
        for it in leftovers:
            row = QListWidgetItem(f"[{it.kind}] {it.path.name}  ·  {format_size(it.size_bytes)}")
            row.setToolTip(f"{it.path} (nhấp đúp để mở thư mục)")
            row.setData(Qt.ItemDataRole.UserRole, str(it.path))
            self.det_leftovers.addItem(row)

    def _open_leftover_folder(self, item: QListWidgetItem) -> None:
        p = item.data(Qt.ItemDataRole.UserRole)
        if p:
            target = Path(p)
            folder = target if target.is_dir() else target.parent
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _open_app_location(self) -> None:
        if not self.selected_app:
            return
        ref = self.selected_app.binary_path or self.selected_app.desktop_file
        if ref:
            p = Path(ref)
            folder = p.parent if p.exists() else Path.home()
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _launch_selected(self) -> None:
        if not self.selected_app:
            return
        ok, msg = launch_app(self.selected_app)
        self.statusBar().showMessage(msg, 4000)

    def _uninstall_selected(self) -> None:
        if not self.selected_app or self.selected_app.is_protected:
            return
        dlg = UninstallDialog(self.selected_app, self.selected_leftovers, self)
        if dlg.exec() and dlg.succeeded:
            self.statusBar().showMessage(f"Đã gỡ cài đặt '{self.selected_app.name}'. Đang làm mới danh sách...", 5000)
            self.refresh_apps()

    def _open_cleanup_dialog(self) -> None:
        self.btn_cleanup.setEnabled(False)
        self.btn_cleanup.setText("Đang kiểm tra...")
        self._orphan_worker = OrphanScanWorker()
        self._orphan_worker.ready.connect(self._show_cleanup_dialog)
        self._orphan_worker.start()

    def _show_cleanup_dialog(self, orphans: dict[str, list[str]]) -> None:
        self.btn_cleanup.setEnabled(True)
        self.btn_cleanup.setText("Dọn gói thừa / rác")
        dlg = CleanupDialog(orphans, self)
        dlg.exec()
        if dlg.changed:
            self.refresh_apps()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setOrganizationName("CleanPkg")
    app.setStyleSheet(app_stylesheet())
    win = MainWindow()
    win.show()
    return app.exec()
