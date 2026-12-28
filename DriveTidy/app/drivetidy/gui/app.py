"""DriveTidy 2.0 main window — polished accordion workspace, visual drive tiles,
interactive storage treemap, split-wipe photo compare, drag-and-drop & Ctrl+K palette."""
from __future__ import annotations

import os
import sys
import time
from collections import Counter

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QMainWindow,
    QMessageBox, QProgressBar, QPushButton, QRadioButton, QSlider, QSplitter, QStackedWidget,
    QTableView, QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QWidget,
)

from .. import duplicates, engine, index, insights, organizer
from ..categories import CATEGORY_COLORS, CATEGORY_ORDER
from ..resilience import ErrorEntry, classify_error, get_logger, volume_root
from ..scanner import ScanResult, human_size
from ..settings import UserSettings, load_settings, save_settings
from .icons import GlyphIcon, IconBadge
from .models import FileExplorerModel, PlanModel
from .support import (
    ThumbnailManager, Worker, disk_usage_for, drive_signature, list_drives,
    open_file, reveal, start_worker,
)
from .theme import build_stylesheet, get_palette
from .widgets import (
    AccordionSection, AccordionStack, BeforeAfterBanner, CategoryBarsWidget,
    CommandPaletteDialog, DiagnosticsDialog, DiskUsageBar, DriveTileCard, DropFolderTile,
    DropOverlay, HealthRingWidget, JobStatusBanner, PhotoCompareWidget, PresetCard,
    StatCard, StorageTreemapWidget, TimelineChartWidget, ToastNotification,
)

APP_NAME = "DriveTidy"
APP_VERSION = "2.1"

_PRESET_META = {
    "balanced": ("organize", "#E59A2B", "Year/Month media, topic-grouped docs, Artist/Album music."),
    "photographer": ("camera", "#E59A2B", "Photos by Year/Month/Camera + YYYY-MM-DD filename prefix."),
    "documents": ("doc", "#E59A2B", "Groups Finance, Legal, Medical & Scans + cleans copy names."),
    "minimalist": ("layers", "#E59A2B", "Shallow Year-only folders with minimal directory depth."),
    "clean_only": ("broom", "#E59A2B", "Isolates duplicates & junk only — leaves other files in place."),
}


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION} — Smart Drive Analyzer & Organizer")
        self.resize(1360, 900)
        self.setMinimumSize(1020, 680)
        self.setAcceptDrops(True)

        self.settings: UserSettings = load_settings()
        self.res: ScanResult | None = None
        self.root = ""
        self.worker: Worker | None = None
        self._thread = None
        self.plan: list[organizer.PlanItem] = []
        self._last_prog = 0.0
        self._t0 = 0.0
        self._active_chip = "all"
        self._active_preset = "balanced"
        self._all_accordions: list[AccordionSection] = []
        self._stepper_btns: dict[str, QPushButton] = {}
        self._drive_tiles: list[DriveTileCard] = []
        self._preset_cards: dict[str, PresetCard] = {}
        self._issues: list[ErrorEntry] = []
        self._last_drive_sig = drive_signature()
        self._thumbs = ThumbnailManager(self)
        self._search_debounce = QTimer(self)
        self._search_debounce.setSingleShot(True)
        self._search_debounce.setInterval(85)
        self._search_debounce.timeout.connect(self.refresh_explorer)

        central = QWidget(objectName="central")
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Create AccordionStack first so topbar buttons bind cleanly
        self.stack = AccordionStack(focus_mode=self.settings.accordion_focus_mode)
        self.stack.activeChanged.connect(self._highlight_stepper)

        outer.addWidget(self._build_topbar())
        outer.addWidget(self._build_stepper_bar())

        # Contextual Pause / Drive-Disconnect / Disk-Full Recovery Banner
        self.job_banner = JobStatusBanner(auto_resume=self.settings.auto_resume_on_reconnect)
        self.job_banner.resumeRequested.connect(self.resume_work)
        self.job_banner.cancelRequested.connect(self.cancel_work)
        self.job_banner.autoResumeToggled.connect(self._toggle_auto_resume)
        outer.addWidget(self.job_banner)

        outer.addWidget(self.stack, 1)

        # Welcome Hero with Visual Clickable Drive Tiles
        self.welcome_card = self._build_welcome_hero()
        self.stack.add_widget(self.welcome_card)

        # 6 Primary Architectural Accordion Sections (01..06)
        self.sec_overview = self._add_top_accordion(
            "overview", "Overview & Health",
            "Analyze any drive to inspect health metrics, storage map, and actionable findings",
            "health", "#E59A2B", expanded=False, index_label="01",
        )
        self._populate_overview(self.sec_overview.content_layout)

        self.sec_explorer = self._add_top_accordion(
            "explorer", "File Explorer",
            "Sub-millisecond FTS5 search, operator filters (ext:, >50mb, year:, is:blurry), and largest folders",
            "explorer", "#E59A2B", expanded=False, index_label="02",
        )
        self._populate_explorer(self.sec_explorer.content_layout)

        self.sec_duplicates = self._add_top_accordion(
            "duplicates", "Duplicates & Similar Photos",
            "Exact BLAKE2b copies and perceptual photo matcher with Side-by-Side and Split-Wipe compare",
            "duplicates", "#E59A2B", expanded=False, index_label="03",
        )
        self.sec_duplicates.add_header_action("Auto-select", self._quick_smart_select_dups)
        self._populate_duplicates(self.sec_duplicates.content_layout)

        self.sec_bundles = self._add_top_accordion(
            "bundles", "Protected Bundles",
            "Detected Git repos, code/creative projects, websites, and portable apps kept intact",
            "shield", "#E59A2B", expanded=False, index_label="04",
        )
        self._populate_bundles(self.sec_bundles.content_layout)

        self.sec_organize = self._add_top_accordion(
            "organize", "Organizer & Rules",
            "Layout presets, topic classification, custom routing rules, and dry-run folder tree preview",
            "organize", "#E59A2B", expanded=False, index_label="05",
        )
        self.sec_organize.add_header_action("Preview plan", self._quick_preview_from_header)
        self._populate_organize(self.sec_organize.content_layout)

        self.sec_history = self._add_top_accordion(
            "history", "Quarantine & Undo",
            "Inspect _Duplicates & _Junk (Windows Recycle Bin cleanup) and one-click undo logs",
            "history", "#E59A2B", expanded=False, index_label="06",
        )
        self._populate_history(self.sec_history.content_layout)
        self.sec_history.toggled.connect(lambda _sid, exp: exp and self.refresh_history_and_quarantine())

        # Full-window drag-drop overlay & floating toast
        self.drop_overlay = DropOverlay(self)
        self.toast = ToastNotification(self)

        self._setup_shortcuts()
        self._load_persisted_rules_and_exclusions()
        self._apply_preset("balanced", silent=True)
        self._set_analyzed(False)
        self.refresh_drives()
        self.apply_theme(self.settings.theme, notify=False)

        # Lightweight USB hot-plug & disconnect watcher (checks logical drive bitmask)
        self._drive_timer = QTimer(self)
        self._drive_timer.setInterval(2000)
        self._drive_timer.timeout.connect(self._poll_drives)
        self._drive_timer.start()

    # ---------------------------------------------------------------- Window Events, Hot-Plug & Drag-Drop
    def _poll_drives(self) -> None:
        try:
            sig = drive_signature()
            if sig != self._last_drive_sig:
                self._last_drive_sig = sig
                if self.worker is not None and self._is_worker_running():
                    missing = self.worker.control._missing_watched()
                    if missing:
                        vol = volume_root(missing) or missing
                        self.worker.control.pause(
                            reason="disconnected",
                            detail=f"Drive {vol} was unplugged.",
                        )
                    elif self.worker.control.pause_reason == "disconnected" and self.worker.control.auto_resume:
                        self.toast.show_message("Drive reconnected — verifying before resuming…", "info")
                else:
                    old_paths = {t.path for t in self._drive_tiles}
                    self.refresh_drives()
                    new_paths = {t.path for t in self._drive_tiles}
                    added = new_paths - old_paths
                    removed = old_paths - new_paths
                    if added:
                        self.toast.show_message(f"Drive connected: {', '.join(sorted(added))}", "success")
                    elif removed:
                        self.toast.show_message(f"Drive disconnected: {', '.join(sorted(removed))}", "warning")
        except Exception:
            pass

    def _is_worker_running(self) -> bool:
        try:
            return self._thread is not None and self._thread.isRunning()
        except RuntimeError:
            return False

    def closeEvent(self, ev):
        if self._is_worker_running() and self.worker is not None:
            reply = QMessageBox.question(
                self,
                APP_NAME,
                "A job is currently running or paused.\n\n"
                "Stop safely and close DriveTidy?\n"
                "Any files already moved are safely recorded in _DriveTidy_logs for Undo.",
            )
            if reply != QMessageBox.Yes:
                ev.ignore()
                return
            self.worker.control.cancel()
            try:
                if self._thread is not None:
                    self._thread.quit()
                    self._thread.wait(3000)
            except RuntimeError:
                pass
        ev.accept()
    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.drop_overlay.setGeometry(self.rect())
        self.toast.reposition()

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls():
            for u in ev.mimeData().urls():
                if u.isLocalFile() and os.path.isdir(u.toLocalFile()):
                    ev.acceptProposedAction()
                    self.drop_overlay.setGeometry(self.rect())
                    self.drop_overlay.raise_()
                    self.drop_overlay.show()
                    return
        ev.ignore()

    def dragLeaveEvent(self, ev):
        self.drop_overlay.hide()
        super().dragLeaveEvent(ev)

    def dropEvent(self, ev):
        self.drop_overlay.hide()
        if ev.mimeData().hasUrls():
            for u in ev.mimeData().urls():
                path = u.toLocalFile()
                if path and os.path.isdir(path):
                    ev.acceptProposedAction()
                    self.drive_box.setEditText(path)
                    self._update_drive_usage_bar()
                    self.toast.show_message(f"Dropped folder: {os.path.basename(path) or path}", "info")
                    self.start_scan()
                    return
        ev.ignore()

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_command_palette)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._shortcut_find)
        QShortcut(QKeySequence("Ctrl+P"), self, activated=self.toggle_pause_work)
        QShortcut(QKeySequence("Ctrl+T"), self, activated=self.toggle_theme)
        QShortcut(QKeySequence("F5"), self, activated=lambda: (self.refresh_drives(), self.toast.show_message("Drive list refreshed", "info")))

    def _shortcut_find(self) -> None:
        self._jump_to("explorer")
        self.exp_search.setFocus()
        self.exp_search.selectAll()

    # ---------------------------------------------------------------- Accordion Helpers & Theme
    def _add_top_accordion(
        self, sid: str, title: str, subtitle: str, icon_name: str, accent: str,
        expanded: bool = False, index_label: str = "",
    ) -> AccordionSection:
        sec = AccordionSection(
            sid, title, subtitle=subtitle, icon_name=icon_name,
            accent_color=accent, expanded=expanded, index_label=index_label,
        )
        self.stack.add_section(sec)
        self._all_accordions.append(sec)
        return sec

    def _make_sub_accordion(
        self, sid: str, title: str, subtitle: str = "", icon_name: str = "sliders", accent: str = "#E59A2B", expanded: bool = False
    ) -> AccordionSection:
        sec = AccordionSection(sid, title, subtitle=subtitle, icon_name=icon_name, accent_color=accent, expanded=expanded, nested=True)
        self._all_accordions.append(sec)
        return sec

    def apply_theme(self, theme_name: str, notify: bool = True) -> None:
        self.settings.theme = theme_name
        pal = get_palette(theme_name)
        app = QApplication.instance()
        if app:
            app.setStyleSheet(build_stylesheet(theme_name))
        self.btn_theme.setText("Light" if theme_name == "dark" else "Dark")
        self.brand_badge.set_accent(pal["accent"])
        self.disk_bar.set_theme(theme_name)
        self.health_ring.set_theme(theme_name)
        self.treemap.set_theme(theme_name)
        self.bars.set_theme(theme_name)
        self.timeline_chart.set_theme(theme_name)
        for tile in self._drive_tiles:
            tile.set_theme(theme_name)
        for card in self._preset_cards.values():
            card.set_theme(theme_name)
        for sec in self._all_accordions:
            sec.set_theme(theme_name)
        save_settings(self.settings)
        if notify:
            self.toast.show_message(f"Switched to {'Obsidian Graphite' if theme_name == 'dark' else 'Alabaster Parchment'} theme", "info", 2000)

    def toggle_theme(self) -> None:
        self.apply_theme("light" if self.settings.theme == "dark" else "dark", notify=True)

    # ---------------------------------------------------------------- Spotlight Command Palette (Ctrl+K)
    def open_command_palette(self) -> None:
        actions: list[tuple[str, str, object]] = [
            ("Analyze selected drive / folder", self.current_root() or "Choose a target first", self.start_scan),
            ("Browse for folder…", "Pick any local or external folder to scan", self.browse_root),
            ("Jump to: Overview & Drive Health", "Health score, Treemap & smart recommendations", lambda: self._jump_to("overview")),
            ("Jump to: Smart File Explorer", "Search & filter all scanned files or largest folders", lambda: self._jump_to("explorer")),
            ("Jump to: Duplicates & Similar Photos", "Side-by-side & Split-Wipe visual comparison", lambda: self._jump_to("duplicates")),
            ("Jump to: Protected Projects & App Bundles", "Configure project & portable app protection", lambda: self._jump_to("bundles")),
            ("Jump to: Smart Organizer & Live Preview", "Presets, custom rules & folder tree preview", lambda: self._jump_to("organize")),
            ("Jump to: Quarantine & Undo History", "Recycle Bin cleanup & one-click Undo", lambda: self._jump_to("history")),
            ("Toggle Dark / Light Theme", "Shortcut: Ctrl+T", self.toggle_theme),
            ("Toggle Accordion Focus Mode", "Keep only one accordion section open at a time", lambda: self.btn_focus_mode.toggle()),
            ("Expand all accordions", "Unfold every workspace section", lambda: self.stack.expand_all(True)),
            ("Collapse all accordions", "Fold every workspace section", lambda: self.stack.collapse_all(True)),
            ("Refresh connected drives", "Shortcut: F5", self.refresh_drives),
            ("Open Diagnostics & Issue Center", f"{len(self._issues)} recorded issue(s) / recoveries", self.open_diagnostics),
            ("Clear Persistent Index Cache", "Force a fresh full metadata & hash scan next time", self._clear_index_cache),
        ]
        if self._is_worker_running() and self.worker is not None:
            if self.worker.control.is_paused:
                actions.insert(0, ("Resume paused job", "Shortcut: Ctrl+P", self.resume_work))
            else:
                actions.insert(0, ("Pause active job", "Shortcut: Ctrl+P", self.pause_work))
        for key, info in organizer.PRESETS.items():
            actions.append((
                f"Preset: {info['label']}",
                info["description"],
                lambda k=key: (self._apply_preset(k), self._jump_to("organize"), self.res and self.build_plan()),
            ))
        file_search_fn = None
        if self.res:
            actions.insert(1, ("Preview Smart Organize Plan", "Run dry-run preview right now", lambda: (self._jump_to("organize"), self.build_plan())))
            actions.append(("Export HTML Executive Report…", "Standalone visual report", self.export_html))
            actions.append(("Export Full CSV Report…", "Spreadsheet-ready file inventory", self.export_csv))
            actions.append(("Filter Explorer: Blurry photos", "Inspect low-sharpness shots", lambda: self._open_explorer_with(chip="blurry")))
            actions.append(("Filter Explorer: Large files (> 50 MB)", "Find biggest space hogs", lambda: self._open_explorer_with(chip="large")))
            actions.append(("Filter Explorer: Smart Documents", "Finance, Legal, Medical, Work, Scans", lambda: self._open_explorer_with(chip="smart_docs")))

            if self.res.search_index is not None:
                idx_engine = self.res.search_index
                def _live_search(q: str, limit: int = 12):
                    out = idx_engine.query(raw_query=q, sort_key="relevance", limit=limit)
                    hits = [
                        (f"File: {f.name}", f"{f.folder or '(root)'} · {human_size(f.size)} · Reveal in Explorer", lambda p=f.path: reveal(p))
                        for f in out.files
                    ]
                    return hits, out.elapsed_ms
                file_search_fn = _live_search

        dlg = CommandPaletteDialog(actions, self, file_search_fn=file_search_fn)
        geo = self.geometry()
        dlg.move(geo.center().x() - dlg.width() // 2, geo.top() + 92)
        dlg.exec()

    def _clear_index_cache(self) -> None:
        cache = index.MetadataCache()
        cnt, sz = cache.stats()
        cache.clear()
        self.toast.show_message(f"Cleared index cache ({cnt:,} cached entries, {human_size(sz)} freed).", "info")

    # ---------------------------------------------------------------- Top Command Header
    def _build_topbar(self) -> QWidget:
        bar = QFrame(objectName="topBar")
        lay = QVBoxLayout(bar)
        lay.setContentsMargins(18, 11, 18, 10)
        lay.setSpacing(8)

        # Row 1: Brand + Drive selector + Disk bar + Primary Analyze + Ctrl+K + Theme
        r1 = QHBoxLayout()
        r1.setSpacing(8)

        self.brand_badge = IconBadge("brand", "#E59A2B", size=28)
        r1.addWidget(self.brand_badge)
        brand = QLabel(APP_NAME, objectName="brandTitle")
        ver = QLabel(f"v{APP_VERSION}", objectName="brandVersion")
        r1.addWidget(brand)
        r1.addWidget(ver)
        r1.addSpacing(8)

        self.drive_box = QComboBox()
        self.drive_box.setEditable(True)
        self.drive_box.setMinimumWidth(300)
        self.drive_box.lineEdit().setPlaceholderText("Select a drive, drop any folder, or browse…")
        self.drive_box.currentTextChanged.connect(self._update_drive_usage_bar)
        r1.addWidget(self.drive_box, 1)

        self.disk_bar = DiskUsageBar()
        self.disk_bar.setFixedWidth(155)
        r1.addWidget(self.disk_bar)

        b_ref = QPushButton("↻")
        b_ref.setFixedWidth(34)
        b_ref.setStyleSheet("padding: 4px; font-size: 14px;")
        b_ref.setToolTip("Refresh connected drives (F5)")
        b_ref.clicked.connect(lambda: (self.refresh_drives(), self.toast.show_message("Drive list refreshed", "info", 1800)))
        r1.addWidget(b_ref)

        b_browse = QPushButton("Browse…")
        b_browse.clicked.connect(self.browse_root)
        r1.addWidget(b_browse)

        self.btn_scan = QPushButton("Analyze", objectName="primary")
        self.btn_scan.clicked.connect(self.start_scan)
        r1.addWidget(self.btn_scan)

        self.btn_pause = QPushButton("Pause", objectName="pauseBtn")
        self.btn_pause.setToolTip("Pause or resume the active job safely (Ctrl+P)")
        self.btn_pause.clicked.connect(self.toggle_pause_work)
        self.btn_pause.hide()
        r1.addWidget(self.btn_pause)

        self.btn_cancel = QPushButton("Cancel", objectName="danger")
        self.btn_cancel.clicked.connect(self.cancel_work)
        self.btn_cancel.hide()
        r1.addWidget(self.btn_cancel)

        self.btn_palette = QPushButton("Ctrl+K  Search", objectName="cmdTrigger")
        self.btn_palette.setToolTip("Open Command Palette (Ctrl+K) to jump anywhere or search files")
        self.btn_palette.clicked.connect(self.open_command_palette)
        r1.addWidget(self.btn_palette)

        self.btn_theme = QPushButton("Light")
        self.btn_theme.setToolTip("Toggle Dark / Light theme (Ctrl+T)")
        self.btn_theme.clicked.connect(self.toggle_theme)
        r1.addWidget(self.btn_theme)
        lay.addLayout(r1)

        # Row 2: Live telemetry status + Progress + Scan switches + Accordion controls
        r2 = QHBoxLayout()
        r2.setSpacing(10)

        self.prog_label = QLabel(
            "Ready — select a volume below or drop any folder onto this window. Read-only until applied.",
            objectName="monoMeta",
        )
        r2.addWidget(self.prog_label, 1)

        self.prog = QProgressBar()
        self.prog.setFixedWidth(195)
        self.prog.hide()
        r2.addWidget(self.prog)

        self.btn_issues = QPushButton("0 Issues", objectName="issueBtn")
        self.btn_issues.setToolTip("Inspect skipped files, recovered drive disconnects & fixes")
        self.btn_issues.clicked.connect(self.open_diagnostics)
        self.btn_issues.hide()
        r2.addWidget(self.btn_issues)

        self.chk_similar = QCheckBox("Similar")
        self.chk_similar.setChecked(self.settings.find_similar)
        self.chk_similar.setToolTip("Detect resized, re-compressed, or blurry burst photos")
        self.chk_similar.toggled.connect(self._save_scan_toggles)
        r2.addWidget(self.chk_similar)

        self.chk_bundles = QCheckBox("Protect projects")
        self.chk_bundles.setChecked(self.settings.detect_bundles)
        self.chk_bundles.setToolTip("Automatically protect Git repos, code projects, websites & portable apps")
        self.chk_bundles.toggled.connect(self._save_scan_toggles)
        r2.addWidget(self.chk_bundles)

        self.chk_cache = QCheckBox("Index cache")
        self.chk_cache.setChecked(self.settings.use_index_cache)
        self.chk_cache.setToolTip("Use persistent SQLite WAL index cache to skip unchanged metadata & hashes")
        self.chk_cache.toggled.connect(self._save_scan_toggles)
        r2.addWidget(self.chk_cache)

        sep = QFrame(objectName="ledgerSep")
        sep.setFixedWidth(1)
        sep.setFixedHeight(16)
        r2.addWidget(sep)

        self.btn_focus_mode = QPushButton("Focus")
        self.btn_focus_mode.setProperty("chip", True)
        self.btn_focus_mode.setCheckable(True)
        self.btn_focus_mode.setChecked(self.settings.accordion_focus_mode)
        self.btn_focus_mode.setToolTip("Single-open accordion mode")
        self.btn_focus_mode.toggled.connect(self._toggle_focus_mode)
        r2.addWidget(self.btn_focus_mode)

        b_exp = QPushButton("Expand all", objectName="ghost")
        b_exp.clicked.connect(lambda: self.stack.expand_all(True))
        b_col = QPushButton("Collapse", objectName="ghost")
        b_col.clicked.connect(lambda: self.stack.collapse_all(True))
        r2.addWidget(b_exp)
        r2.addWidget(b_col)

        lay.addLayout(r2)
        return bar

    def _build_stepper_bar(self) -> QWidget:
        bar = QFrame(objectName="stepperBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(16, 0, 16, 0)
        lay.setSpacing(4)

        steps = [
            ("overview", "01 Overview"),
            ("explorer", "02 Explorer"),
            ("duplicates", "03 Duplicates"),
            ("bundles", "04 Bundles"),
            ("organize", "05 Organizer"),
            ("history", "06 Quarantine"),
        ]
        for sid, label in steps:
            btn = QPushButton(label)
            btn.setProperty("stepper", True)
            btn.setProperty("active", False)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, s=sid: self._jump_to(s))
            self._stepper_btns[sid] = btn
            lay.addWidget(btn)
        lay.addStretch(1)
        return bar

    def _highlight_stepper(self, active_sid: str) -> None:
        for sid, btn in self._stepper_btns.items():
            btn.setProperty("active", sid == active_sid)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _jump_to(self, sid: str) -> None:
        self._highlight_stepper(sid)
        self.stack.open_section(sid, scroll=True)
        if sid == "history":
            self.refresh_history_and_quarantine()

    def _toggle_focus_mode(self, enabled: bool) -> None:
        self.settings.accordion_focus_mode = enabled
        self.stack.set_focus_mode(enabled)
        save_settings(self.settings)
        self.toast.show_message("Focus mode enabled (single open accordion)" if enabled else "Multi-open accordion mode", "info", 2000)

    def _save_scan_toggles(self) -> None:
        self.settings.find_similar = self.chk_similar.isChecked()
        self.settings.detect_bundles = self.chk_bundles.isChecked()
        self.settings.use_index_cache = self.chk_cache.isChecked()
        save_settings(self.settings)

    # ---------------------------------------------------------------- Welcome View with Hardware Drive Cards
    def _build_welcome_hero(self) -> QFrame:
        card = QFrame(objectName="heroCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(16)

        hdr = QVBoxLayout()
        hdr.setSpacing(4)
        kicker = QLabel("DRIVE INSPECTOR  ·  READ-ONLY ANALYSIS", objectName="microLabel")
        hdr.addWidget(kicker)
        h = QLabel("Select a volume or drop a folder to inspect.", objectName="heroTitle")
        hdr.addWidget(h)
        sub = QLabel(
            "Scans read-only first, keeps Git repos and portable apps intact, and writes an undo log for every applied move.",
            objectName="muted",
        )
        sub.setWordWrap(True)
        hdr.addWidget(sub)
        lay.addLayout(hdr)

        # Hardware Drive Tiles Row (populated dynamically in refresh_drives)
        self.drive_tiles_row = QHBoxLayout()
        self.drive_tiles_row.setSpacing(10)
        lay.addLayout(self.drive_tiles_row)

        rule = QFrame(objectName="rowSep")
        rule.setFixedHeight(1)
        lay.addWidget(rule)

        spec = QLabel(
            "ZERO DELETION: duplicates isolate to _Duplicates, clutter to _Junk   ·   "
            "SQLITE FTS5: instant sub-millisecond search   ·   "
            "USB SAFE: auto-pause & resume on disconnect",
            objectName="monoMeta",
        )
        spec.setWordWrap(True)
        lay.addWidget(spec)
        return card

    def _rebuild_drive_tiles(self, drives) -> None:
        while self.drive_tiles_row.count():
            it = self.drive_tiles_row.takeAt(0)
            wdg = it.widget()
            if wdg is not None:
                wdg.hide()
                wdg.setParent(None)
                wdg.deleteLater()
        self._drive_tiles = []

        for d in drives[:3]:
            tile = DriveTileCard(d)
            tile.set_theme(self.settings.theme)
            tile.clicked.connect(self._scan_from_tile)
            self._drive_tiles.append(tile)
            self.drive_tiles_row.addWidget(tile, 1)

        drop_tile = DropFolderTile()
        drop_tile.clicked.connect(self._browse_and_scan)
        self.drive_tiles_row.addWidget(drop_tile, 1)

    def _scan_from_tile(self, path: str) -> None:
        self.drive_box.setEditText(path)
        self._update_drive_usage_bar()
        self.start_scan()

    def _browse_and_scan(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Choose drive or folder to analyze")
        if d:
            self.drive_box.setEditText(d)
            self._update_drive_usage_bar()
            self.start_scan()

    # ---------------------------------------------------------------- Drives
    def refresh_drives(self) -> None:
        cur = self.drive_box.currentText().strip()
        drives = list_drives()
        self.drive_box.blockSignals(True)
        self.drive_box.clear()
        seen = set()
        for d in drives:
            self.drive_box.addItem(d.label, d.path)
            seen.add(os.path.normcase(d.path))
        for recent in self.settings.recent_roots:
            if os.path.isdir(recent) and os.path.normcase(recent) not in seen:
                self.drive_box.addItem(f"Recent: {recent}", recent)
                seen.add(os.path.normcase(recent))
        if cur:
            self.drive_box.setEditText(cur)
        self.drive_box.blockSignals(False)
        self._rebuild_drive_tiles(drives)
        self._update_drive_usage_bar()

    def browse_root(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Choose drive or folder to analyze")
        if d:
            self.drive_box.setEditText(d)
            self._update_drive_usage_bar()

    def current_root(self) -> str:
        i = self.drive_box.currentIndex()
        txt = self.drive_box.currentText().strip()
        if i >= 0 and txt == self.drive_box.itemText(i):
            return self.drive_box.itemData(i)
        return txt

    def _update_drive_usage_bar(self) -> None:
        root = self.current_root()
        usage = disk_usage_for(root)
        if usage:
            self.disk_bar.set_usage(*usage)
        else:
            self.disk_bar.set_usage(0, 0, 0)

    # ---------------------------------------------------------------- Accordion 1: Overview & Health
    def _populate_overview(self, lay: QVBoxLayout) -> None:
        # Quiet Action Strip (replaces loud gradient banner)
        self.smart_banner = QFrame(objectName="smartBanner")
        sb_l = QHBoxLayout(self.smart_banner)
        sb_l.setContentsMargins(14, 10, 12, 10)
        sb_l.setSpacing(12)
        sb_txt = QVBoxLayout()
        sb_txt.setSpacing(1)
        self.sb_title = QLabel("Ready to organize this volume safely", objectName="h3")
        self.sb_desc = QLabel("", objectName="muted")
        self.sb_desc.setWordWrap(True)
        sb_txt.addWidget(self.sb_title)
        sb_txt.addWidget(self.sb_desc)
        sb_l.addLayout(sb_txt, 1)
        btn_quick_tidy = QPushButton("Preview organize plan →", objectName="primary")
        btn_quick_tidy.clicked.connect(self._quick_smart_tidy)
        sb_l.addWidget(btn_quick_tidy)
        lay.addWidget(self.smart_banner)

        # Unified Architectural Metric Ledger (5 hairline-divided telemetry cells)
        ledger = QFrame(objectName="metricLedger")
        kpis = QHBoxLayout(ledger)
        kpis.setContentsMargins(0, 0, 0, 0)
        kpis.setSpacing(0)
        self.card_files = StatCard("–", "Total files")
        self.card_size = StatCard("–", "Footprint")
        self.card_dup = StatCard("–", "Duplicate waste")
        self.card_sim = StatCard("–", "Similar sets")
        self.card_junk = StatCard("–", "Clutter")
        self.card_files.clicked.connect(lambda: self._open_explorer_with(chip="all"))
        self.card_size.clicked.connect(lambda: self._open_explorer_with(chip="large"))
        self.card_dup.clicked.connect(lambda: self._open_duplicates_with("exact"))
        self.card_sim.clicked.connect(lambda: self._open_duplicates_with("similar"))
        self.card_junk.clicked.connect(lambda: self._open_explorer_with(chip="junk"))
        cards = (self.card_files, self.card_size, self.card_dup, self.card_sim, self.card_junk)
        for i, c in enumerate(cards):
            if i > 0:
                vsep = QFrame(objectName="ledgerSep")
                vsep.setFixedWidth(1)
                kpis.addWidget(vsep)
            kpis.addWidget(c, 1)
        lay.addWidget(ledger)

        # Middle split: Calibrated Health Dial + Timeline (left) | Actionable Findings List (right)
        mid = QHBoxLayout()
        mid.setSpacing(12)

        left_col = QVBoxLayout()
        left_col.setSpacing(12)

        health_card = QFrame(objectName="card")
        hl = QVBoxLayout(health_card)
        hl.setContentsMargins(14, 12, 14, 12)
        hl.addWidget(QLabel("DRIVE HEALTH", objectName="microLabel"))
        self.health_ring = HealthRingWidget()
        hl.addWidget(self.health_ring)
        left_col.addWidget(health_card)

        time_card = QFrame(objectName="card")
        tl = QVBoxLayout(time_card)
        tl.setContentsMargins(14, 12, 14, 12)
        th = QHBoxLayout()
        th.addWidget(QLabel("FILES BY YEAR", objectName="microLabel"))
        th.addStretch(1)
        th.addWidget(QLabel("Click any bar to filter", objectName="monoMeta"))
        tl.addLayout(th)
        self.timeline_chart = TimelineChartWidget()
        self.timeline_chart.yearClicked.connect(lambda y: self._open_explorer_with(year=y))
        tl.addWidget(self.timeline_chart)
        left_col.addWidget(time_card)
        mid.addLayout(left_col, 5)

        rec_card = QFrame(objectName="card")
        rl = QVBoxLayout(rec_card)
        rl.setContentsMargins(14, 12, 14, 10)
        rl.setSpacing(6)
        rh = QHBoxLayout()
        rh.addWidget(QLabel("ACTIONABLE FINDINGS", objectName="microLabel"))
        rh.addStretch(1)
        self.rec_meta = QLabel("", objectName="monoMeta")
        rh.addWidget(self.rec_meta)
        rl.addLayout(rh)
        self.rec_list_lay = QVBoxLayout()
        self.rec_list_lay.setSpacing(0)
        rl.addLayout(self.rec_list_lay)
        rl.addStretch(1)
        mid.addWidget(rec_card, 6)
        lay.addLayout(mid)

        # Architectural Storage Map Card
        cat_card = QFrame(objectName="card")
        cl = QVBoxLayout(cat_card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(10)
        ch = QHBoxLayout()
        ch.setSpacing(8)
        ch.addWidget(QLabel("STORAGE MAP", objectName="microLabel"))
        ch.addSpacing(4)
        self.btn_viz_map = QPushButton("Treemap")
        self.btn_viz_map.setProperty("chip", True)
        self.btn_viz_map.setCheckable(True)
        self.btn_viz_map.setChecked(True)
        self.btn_viz_map.clicked.connect(lambda: self._set_storage_viz(0))
        self.btn_viz_bars = QPushButton("Bars")
        self.btn_viz_bars.setProperty("chip", True)
        self.btn_viz_bars.setCheckable(True)
        self.btn_viz_bars.clicked.connect(lambda: self._set_storage_viz(1))
        ch.addWidget(self.btn_viz_map)
        ch.addWidget(self.btn_viz_bars)
        ch.addStretch(1)
        btn_html = QPushButton("Export HTML…")
        btn_html.clicked.connect(self.export_html)
        btn_csv = QPushButton("Export CSV…")
        btn_csv.clicked.connect(self.export_csv)
        ch.addWidget(btn_html)
        ch.addWidget(btn_csv)
        cl.addLayout(ch)

        self.storage_viz_stack = QStackedWidget()
        self.treemap = StorageTreemapWidget()
        self.treemap.categoryClicked.connect(lambda c: self._open_explorer_with(category=c))
        self.bars = CategoryBarsWidget()
        self.bars.categoryClicked.connect(lambda c: self._open_explorer_with(category=c))
        self.storage_viz_stack.addWidget(self.treemap)
        self.storage_viz_stack.addWidget(self.bars)
        cl.addWidget(self.storage_viz_stack)
        lay.addWidget(cat_card)

        self.ov_footer = QLabel("", objectName="monoMeta")
        self.ov_footer.setWordWrap(True)
        self.ov_footer.setTextFormat(Qt.RichText)
        lay.addWidget(self.ov_footer)

    def _set_storage_viz(self, idx: int) -> None:
        self.btn_viz_map.setChecked(idx == 0)
        self.btn_viz_bars.setChecked(idx == 1)
        self.storage_viz_stack.setCurrentIndex(idx)

    def _quick_smart_tidy(self) -> None:
        if not self.res:
            return
        self._apply_preset("balanced")
        self._jump_to("organize")
        self.build_plan()
        self.toast.show_message("Smart Tidy dry-run preview is ready — inspect before applying!", "success")

    # ---------------------------------------------------------------- Accordion 2: Smart Explorer
    def _populate_explorer(self, lay: QVBoxLayout) -> None:
        f1 = QHBoxLayout()
        f1.setSpacing(8)
        self.exp_search = QLineEdit()
        self.exp_search.setPlaceholderText("Instant FTS5 search:  invoice  ext:pdf  >50mb  year:2024  in:dcim  is:blurry  -backup  (Ctrl+F)")
        self.exp_search.setToolTip(
            "Power search operators (powered by SQLite FTS5 trigram index):\n"
            "• ext:pdf,jpg  or  .pdf   (filter by extension)\n"
            "• >50mb  or  <500kb       (size range)\n"
            "• year:2024  or  2022..2024\n"
            "• in:folder  ·  camera:iphone  ·  topic:finance\n"
            "• is:blurry  ·  is:dup  ·  is:gps  ·  is:bundle\n"
            "• -backup                 (exclude matching term)"
        )
        self.exp_search.setClearButtonEnabled(True)
        self.exp_search.textChanged.connect(lambda _t: self._search_debounce.start())
        f1.addWidget(self.exp_search, 2)

        self.exp_cat = QComboBox()
        self.exp_cat.addItem("All categories", "")
        for c in CATEGORY_ORDER + ["Junk"]:
            self.exp_cat.addItem(c, c)
        self.exp_cat.currentIndexChanged.connect(self.refresh_explorer)
        f1.addWidget(self.exp_cat)

        self.exp_year = QComboBox()
        self.exp_year.addItem("All years", 0)
        self.exp_year.currentIndexChanged.connect(self.refresh_explorer)
        f1.addWidget(self.exp_year)

        self.exp_sort = QComboBox()
        self.exp_sort.addItem("Sort: Largest first", "size_desc")
        self.exp_sort.addItem("Sort: Best match (FTS5)", "relevance")
        self.exp_sort.addItem("Sort: Newest first", "date_desc")
        self.exp_sort.addItem("Sort: Oldest first", "date_asc")
        self.exp_sort.addItem("Sort: Name A → Z", "name_asc")
        self.exp_sort.addItem("Sort: Blurriest first", "sharp_asc")
        self.exp_sort.currentIndexChanged.connect(self.refresh_explorer)
        f1.addWidget(self.exp_sort)

        self.exp_view_mode = QComboBox()
        self.exp_view_mode.addItem("View: Files", "files")
        self.exp_view_mode.addItem("View: Largest folders", "folders")
        self.exp_view_mode.currentIndexChanged.connect(self._switch_explorer_view)
        f1.addWidget(self.exp_view_mode)
        lay.addLayout(f1)

        # Smart Filter Chips (2 neat rows)
        chips_grid = QGridLayout()
        chips_grid.setContentsMargins(0, 0, 0, 0)
        chips_grid.setHorizontalSpacing(6)
        chips_grid.setVerticalSpacing(6)
        self._chip_group = QButtonGroup(self)
        self._chip_group.setExclusive(True)
        self._chip_buttons: dict[str, QPushButton] = {}
        chip_defs = [
            ("all", "All"),
            ("large", "Large > 50 MB"),
            ("stale", "Stale > 2 yrs"),
            ("dups", "Duplicates"),
            ("junk", "Junk"),
            ("blurry", "Blurry photos"),
            ("gps", "Has GPS"),
            ("screens", "Screenshots"),
            ("smart_docs", "Tagged docs"),
            ("excluded", "Excluded"),
        ]
        for idx, (key, label) in enumerate(chip_defs):
            b = QPushButton(label)
            b.setProperty("chip", True)
            b.setCheckable(True)
            b.setChecked(key == "all")
            b.clicked.connect(lambda _=False, k=key: self._set_explorer_chip(k))
            self._chip_group.addButton(b)
            self._chip_buttons[key] = b
            chips_grid.addWidget(b, 0 if idx < 5 else 1, idx % 5)
        chips_wrap = QHBoxLayout()
        chips_wrap.addLayout(chips_grid)
        chips_wrap.addStretch(1)
        lay.addLayout(chips_wrap)

        self.exp_stack = QStackedWidget()
        self.exp_model = FileExplorerModel(self)
        self.exp_table = QTableView()
        self.exp_table.setModel(self.exp_model)
        self.exp_table.setAlternatingRowColors(True)
        self.exp_table.verticalHeader().hide()
        self.exp_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.exp_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.exp_table.setMinimumHeight(330)
        self.exp_table.setMaximumHeight(460)
        eh = self.exp_table.horizontalHeader()
        eh.setSectionResizeMode(1, QHeaderView.Stretch)
        self.exp_table.setColumnWidth(0, 230)
        self.exp_table.setColumnWidth(2, 185)
        self.exp_table.setColumnWidth(3, 88)
        self.exp_table.setColumnWidth(4, 96)
        self.exp_table.setColumnWidth(5, 210)
        self.exp_table.setColumnWidth(6, 118)
        self.exp_table.doubleClicked.connect(self._explorer_double_click)
        self.exp_stack.addWidget(self.exp_table)

        self.folder_table = QTableWidget(0, 5)
        self.folder_table.setHorizontalHeaderLabels(["FOLDER", "DOMINANT CATEGORY", "TOTAL FILES", "DIRECT", "SIZE"])
        self.folder_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.folder_table.verticalHeader().hide()
        self.folder_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.folder_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.folder_table.setAlternatingRowColors(True)
        self.folder_table.setMinimumHeight(330)
        self.folder_table.setMaximumHeight(460)
        self.folder_table.doubleClicked.connect(
            lambda idx: self.folder_table.item(idx.row(), 0) and reveal(self.folder_table.item(idx.row(), 0).data(Qt.UserRole))
        )
        self.exp_stack.addWidget(self.folder_table)
        lay.addWidget(self.exp_stack)

        act = QHBoxLayout()
        self.exp_status = QLabel("No files analyzed yet.", objectName="muted")
        act.addWidget(self.exp_status, 1)
        self.exp_speed_badge = QLabel("", objectName="badge")
        self.exp_speed_badge.setProperty("tone", "neutral")
        self.exp_speed_badge.hide()
        act.addWidget(self.exp_speed_badge)
        b_open = QPushButton("Open")
        b_open.clicked.connect(self._explorer_open_selected)
        b_rev = QPushButton("Show in folder")
        b_rev.clicked.connect(self._explorer_reveal_selected)
        b_excl = QPushButton("Toggle Exclude from Organize")
        b_excl.clicked.connect(self._explorer_toggle_exclude)
        b_clr = QPushButton("Reset filters", objectName="ghost")
        b_clr.clicked.connect(self._reset_explorer_filters)
        for b in (b_open, b_rev, b_excl, b_clr):
            act.addWidget(b)
        lay.addLayout(act)

    # ---------------------------------------------------------------- Accordion 3: Duplicates
    def _populate_duplicates(self, lay: QVBoxLayout) -> None:
        r1 = QHBoxLayout()
        r1.setSpacing(8)
        self.dup_filter = QComboBox()
        self.dup_filter.addItems(["All groups", "Exact copies only", "Similar photos only"])
        self.dup_filter.currentIndexChanged.connect(self.fill_duplicates)
        r1.addWidget(self.dup_filter)

        self.dup_search = QLineEdit()
        self.dup_search.setPlaceholderText("Filter duplicates by filename or folder…")
        self.dup_search.setClearButtonEnabled(True)
        self.dup_search.textChanged.connect(self.fill_duplicates)
        r1.addWidget(self.dup_search, 1)

        r1.addWidget(QLabel("Keep strategy:", objectName="muted"))
        self.keep_strategy_box = QComboBox()
        self.keep_strategy_box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.keep_strategy_box.setMinimumContentsLength(18)
        for key, label in duplicates.KEEP_STRATEGIES:
            self.keep_strategy_box.addItem(label, key)
        idx = self.keep_strategy_box.findData(self.settings.keep_strategy)
        if idx >= 0:
            self.keep_strategy_box.setCurrentIndex(idx)
        r1.addWidget(self.keep_strategy_box)

        b_apply_strat = QPushButton("Apply strategy")
        b_apply_strat.clicked.connect(self.apply_keep_strategy_ui)
        r1.addWidget(b_apply_strat)
        lay.addLayout(r1)

        r2 = QHBoxLayout()
        r2.setSpacing(10)
        r2.addWidget(QLabel("Similar photo tolerance:", objectName="muted"))
        self.sim_slider = QSlider(Qt.Horizontal)
        self.sim_slider.setRange(2, 12)
        self.sim_slider.setValue(self.settings.similarity_threshold)
        self.sim_slider.setFixedWidth(150)
        self.sim_slider.valueChanged.connect(self._on_sim_slider_changed)
        r2.addWidget(self.sim_slider)
        self.sim_val_lbl = QLabel(f"Balanced ({self.settings.similarity_threshold})", objectName="muted")
        r2.addWidget(self.sim_val_lbl)
        self.btn_rematch = QPushButton("Re-match similar")
        self.btn_rematch.setToolTip("Instant re-clustering using cached perceptual hashes (no rescan needed)")
        self.btn_rematch.clicked.connect(self.rematch_similar)
        r2.addWidget(self.btn_rematch)
        r2.addStretch(1)
        b_sel = QPushButton("Auto-select")
        b_sel.clicked.connect(lambda: self.bulk_select(True))
        b_unsel = QPushButton("Clear marks")
        b_unsel.clicked.connect(lambda: self.bulk_select(False))
        r2.addWidget(b_sel)
        r2.addWidget(b_unsel)
        lay.addLayout(r2)

        self.dup_summary = QLabel("Run an analysis to discover exact copies and similar photos.", objectName="muted")
        self.dup_summary.setTextFormat(Qt.RichText)
        lay.addWidget(self.dup_summary)

        split = QSplitter()
        split.setMinimumHeight(390)
        split.setMaximumHeight(510)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["FILE", "FOLDER", "SIZE", "QUALITY / MATCH", "DATE", "CAMERA"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tree.setColumnWidth(0, 255)
        self.tree.setColumnWidth(2, 112)
        self.tree.setColumnWidth(3, 148)
        self.tree.setColumnWidth(4, 92)
        self.tree.itemChanged.connect(self._dup_item_changed)
        self.tree.currentItemChanged.connect(self._dup_preview)
        self.tree.itemDoubleClicked.connect(lambda it, _c: it.data(0, Qt.UserRole) and reveal(it.data(0, Qt.UserRole)))
        split.addWidget(self.tree)

        self.photo_compare = PhotoCompareWidget(self._thumbs)
        self.photo_compare.setMinimumWidth(370)
        self.photo_compare.promoteKeepRequested.connect(self._promote_duplicate_keeper)
        split.addWidget(self.photo_compare)
        split.setSizes([660, 520])
        lay.addWidget(split)

        note = QLabel(
            "Checked copies move safely to _Duplicates when you apply a plan (never deleted). "
            "Switch Visual Compare to Split Wipe to drag a divider directly across two similar photos.",
            objectName="muted",
        )
        note.setWordWrap(True)
        lay.addWidget(note)

    def _quick_smart_select_dups(self) -> None:
        if not self.res:
            self.toast.show_message("Analyze a drive first to select duplicates.", "info")
            return
        self.bulk_select(True)
        self.toast.show_message("Smart-selected best copies across visible duplicate groups.", "success")

    # ---------------------------------------------------------------- Accordion 4: Protected Bundles
    def _populate_bundles(self, lay: QVBoxLayout) -> None:
        info = QLabel(
            "DriveTidy detects Git repositories, code projects, static websites, creative projects, and portable apps. "
            "By default they stay protected in place so their internal paths and dependencies are never broken.",
            objectName="muted",
        )
        info.setWordWrap(True)
        lay.addWidget(info)

        top = QHBoxLayout()
        self.bundle_summary = QLabel("No project or app bundles detected yet.", objectName="muted")
        top.addWidget(self.bundle_summary, 1)
        b_p = QPushButton("Protect all in place")
        b_p.clicked.connect(lambda: self._set_all_bundle_actions("protect"))
        b_m = QPushButton("Move all intact")
        b_m.clicked.connect(lambda: self._set_all_bundle_actions("move_intact"))
        top.addWidget(b_p)
        top.addWidget(b_m)
        lay.addLayout(top)

        self.bundle_table = QTableWidget(0, 6)
        self.bundle_table.setHorizontalHeaderLabels(["BUNDLE", "TYPE", "LOCATION", "FILES", "SIZE", "ACTION"])
        self.bundle_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.bundle_table.verticalHeader().hide()
        self.bundle_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.bundle_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.bundle_table.setAlternatingRowColors(True)
        self.bundle_table.setMinimumHeight(180)
        self.bundle_table.setMaximumHeight(300)
        self.bundle_table.setColumnWidth(0, 180)
        self.bundle_table.setColumnWidth(1, 195)
        self.bundle_table.setColumnWidth(3, 72)
        self.bundle_table.setColumnWidth(4, 90)
        self.bundle_table.setColumnWidth(5, 220)
        self.bundle_table.doubleClicked.connect(
            lambda idx: self.bundle_table.item(idx.row(), 0) and reveal(self.bundle_table.item(idx.row(), 0).data(Qt.UserRole))
        )
        lay.addWidget(self.bundle_table)

        sub_excl = self._make_sub_accordion(
            "custom_exclusions",
            "Custom Folder Name Exclusions",
            "Folder names listed here are skipped during every scan (saved automatically)",
            icon_name="shield",
            accent="#8B5CF6",
            expanded=False,
        )
        ex_lay = sub_excl.content_layout
        erow = QHBoxLayout()
        self.excl_input = QLineEdit()
        self.excl_input.setPlaceholderText("e.g. Backups_DO_NOT_TOUCH, PrivateVault, build…")
        b_add_ex = QPushButton("+ Add exclusion")
        b_add_ex.clicked.connect(self._add_exclusion)
        b_rem_ex = QPushButton("Remove selected")
        b_rem_ex.clicked.connect(self._remove_exclusion)
        erow.addWidget(self.excl_input, 1)
        erow.addWidget(b_add_ex)
        erow.addWidget(b_rem_ex)
        ex_lay.addLayout(erow)

        self.excl_list = QListWidget()
        self.excl_list.setMaximumHeight(110)
        ex_lay.addWidget(self.excl_list)
        lay.addWidget(sub_excl)

    # ---------------------------------------------------------------- Accordion 5: Organize & Rules (Nested Accordions!)
    def _populate_organize(self, lay: QVBoxLayout) -> None:
        # Sub-Accordion 5A: Presets & Destination
        self.sub_org_preset = self._make_sub_accordion(
            "org_preset",
            "Presets & Destination",
            "Select a layout preset, destination folder, and Move or Copy mode",
            icon_name="organize",
            accent="#E59A2B",
            expanded=True,
        )
        p_lay = self.sub_org_preset.content_layout

        # 5 Preset Cards
        prow = QHBoxLayout()
        prow.setSpacing(8)
        for key, info in organizer.PRESETS.items():
            icon, accent, short_desc = _PRESET_META.get(key, ("organize", "#E59A2B", info["description"]))
            card = PresetCard(key, info["label"], short_desc, icon, accent)
            card.clicked.connect(self._apply_preset)
            self._preset_cards[key] = card
            prow.addWidget(card, 1)
        p_lay.addLayout(prow)

        dg = QGridLayout()
        dg.setSpacing(8)
        dg.addWidget(QLabel("Destination folder"), 0, 0)
        self.dest_edit = QLineEdit()
        self.dest_edit.setPlaceholderText("e.g. E:\\Organized")
        self.dest_edit.textChanged.connect(self._on_dest_changed)
        dg.addWidget(self.dest_edit, 0, 1)
        b_dest = QPushButton("Browse…")
        b_dest.clicked.connect(self._browse_dest)
        dg.addWidget(b_dest, 0, 2)
        b_inplace = QPushButton("Use drive root")
        b_inplace.setToolTip("Organize directly into the root of the scanned drive (in-place)")
        b_inplace.clicked.connect(lambda: self.root and self.dest_edit.setText(self.root))
        dg.addWidget(b_inplace, 0, 3)

        mode_row = QHBoxLayout()
        self.rb_move = QRadioButton("Move files (instant on same drive, zero extra space)")
        self.rb_copy = QRadioButton("Copy files (keeps originals untouched, checks free space)")
        self.rb_move.setChecked(True)
        mgrp = QButtonGroup(self)
        mgrp.addButton(self.rb_move)
        mgrp.addButton(self.rb_copy)
        mode_row.addWidget(self.rb_move)
        mode_row.addSpacing(20)
        mode_row.addWidget(self.rb_copy)
        mode_row.addStretch(1)
        dg.addLayout(mode_row, 1, 0, 1, 4)

        self.dest_space_lbl = QLabel("", objectName="muted")
        dg.addWidget(self.dest_space_lbl, 2, 0, 1, 4)
        p_lay.addLayout(dg)
        lay.addWidget(self.sub_org_preset)

        # Sub-Accordion 5B: Sorting, Naming & Cleanup
        self.sub_org_opts = self._make_sub_accordion(
            "org_opts",
            "Sorting, Filename Formatting & Cleanup",
            "Configure date hierarchy, document topic folders, filename cleanup, and quarantine handling",
            icon_name="sliders",
            accent="#E59A2B",
            expanded=False,
        )
        o_lay = self.sub_org_opts.content_layout
        og = QGridLayout()
        og.setSpacing(8)

        og.addWidget(QLabel("Photo & video folders"), 0, 0)
        self.date_scheme = QComboBox()
        self.date_scheme.addItem("Year › Month  (Photos/2024/05 May)", "year_month")
        self.date_scheme.addItem("Year only  (Photos/2024)", "year")
        self.date_scheme.addItem("Year › Month › Day", "year_month_day")
        og.addWidget(self.date_scheme, 0, 1)

        og.addWidget(QLabel("Smart file naming"), 0, 2)
        self.rename_mode = QComboBox()
        self.rename_mode.addItem("Keep original filenames", "keep")
        self.rename_mode.addItem("Prepend capture date (YYYY-MM-DD_name)", "date_prefix")
        self.rename_mode.addItem("Clean messy copy suffixes ((1), - Copy)", "clean_name")
        og.addWidget(self.rename_mode, 0, 3)

        og.addWidget(QLabel("Duplicates"), 1, 0)
        self.dup_mode = QComboBox()
        self.dup_mode.addItem("Move selected copies to _Duplicates", "quarantine")
        self.dup_mode.addItem("Leave them where they are", "leave")
        og.addWidget(self.dup_mode, 1, 1)

        og.addWidget(QLabel("Junk files"), 1, 2)
        self.junk_mode = QComboBox()
        self.junk_mode.addItem("Move to _Junk (Thumbs.db, ._ files, temp…)", "quarantine")
        self.junk_mode.addItem("Leave them", "leave")
        og.addWidget(self.junk_mode, 1, 3)

        self.chk_doc_topic = QCheckBox("Smart document topics (Finance, Identity, Medical, Work, Scans)")
        self.chk_doc_topic.setChecked(True)
        self.chk_docfolder = QCheckBox("Keep original parent folder for documents & design files")
        self.chk_docfolder.setChecked(True)
        self.chk_artist = QCheckBox("Sort music by Artist › Album (from audio tags)")
        self.chk_artist.setChecked(True)
        self.chk_camera = QCheckBox("Sub-group camera photos by Camera model")
        self.chk_camera.setChecked(False)
        self.chk_only_clean = QCheckBox("Clean only (quarantine duplicates & junk without moving regular files)")
        self.chk_only_clean.setChecked(False)
        self.chk_empty = QCheckBox("Remove folders left empty after moving")
        self.chk_empty.setChecked(True)

        og.addWidget(self.chk_doc_topic, 2, 0, 1, 2)
        og.addWidget(self.chk_docfolder, 2, 2, 1, 2)
        og.addWidget(self.chk_artist, 3, 0, 1, 2)
        og.addWidget(self.chk_camera, 3, 2, 1, 2)
        og.addWidget(self.chk_only_clean, 4, 0, 1, 2)
        og.addWidget(self.chk_empty, 4, 2, 1, 2)
        o_lay.addLayout(og)
        lay.addWidget(self.sub_org_opts)

        # Sub-Accordion 5C: Categories & Custom Routing Rules
        self.sub_org_rules = self._make_sub_accordion(
            "org_rules",
            "Categories & Routing Rules",
            "Choose included categories and define custom routing rules (evaluated first)",
            icon_name="layers",
            accent="#E59A2B",
            expanded=False,
        )
        r_lay = self.sub_org_rules.content_layout

        cat_hdr = QHBoxLayout()
        cat_hdr.addWidget(QLabel("Included categories", objectName="h3"))
        cat_hdr.addStretch(1)
        b_cat_all = QPushButton("Select all", objectName="ghost")
        b_cat_all.clicked.connect(lambda: self._toggle_all_categories(True))
        b_cat_none = QPushButton("Select none", objectName="ghost")
        b_cat_none.clicked.connect(lambda: self._toggle_all_categories(False))
        cat_hdr.addWidget(b_cat_all)
        cat_hdr.addWidget(b_cat_none)
        r_lay.addLayout(cat_hdr)

        cg = QGridLayout()
        cg.setSpacing(6)
        self.cat_checks: dict[str, QCheckBox] = {}
        for i, c in enumerate(CATEGORY_ORDER):
            cb = QCheckBox(c.replace("&", "&&"))
            cb.setChecked(True)
            cb.setStyleSheet(f"QCheckBox::indicator:checked{{background:{CATEGORY_COLORS.get(c)};border-color:{CATEGORY_COLORS.get(c)};}}")
            self.cat_checks[c] = cb
            cg.addWidget(cb, i // 5, i % 5)
        r_lay.addLayout(cg)

        r_lay.addSpacing(6)
        r_lay.addWidget(QLabel("Custom Routing Rules (evaluated before built-in categories)", objectName="h3"))
        add_r = QHBoxLayout()
        add_r.setSpacing(6)
        self.rule_name = QLineEdit()
        self.rule_name.setPlaceholderText("Rule name (e.g. Dental Scans)")
        self.rule_type = QComboBox()
        self.rule_type.addItem("Extension(s)", "ext")
        self.rule_type.addItem("Path/name contains", "contains")
        self.rule_type.addItem("Filename regex", "regex")
        self.rule_pat = QLineEdit()
        self.rule_pat.setPlaceholderText("Pattern (e.g. stl, dcm  or  invoice)")
        self.rule_dest = QLineEdit()
        self.rule_dest.setPlaceholderText("Target folder (e.g. Dental/3D)")
        b_add_rule = QPushButton("+ Add rule")
        b_add_rule.clicked.connect(self._add_custom_rule)
        b_del_rule = QPushButton("Remove")
        b_del_rule.clicked.connect(self._remove_custom_rule)
        add_r.addWidget(self.rule_name, 2)
        add_r.addWidget(self.rule_type)
        add_r.addWidget(self.rule_pat, 2)
        add_r.addWidget(self.rule_dest, 2)
        add_r.addWidget(b_add_rule)
        add_r.addWidget(b_del_rule)
        r_lay.addLayout(add_r)

        self.rules_table = QTableWidget(0, 5)
        self.rules_table.setHorizontalHeaderLabels(["Active", "Rule Name", "Match Type", "Pattern", "Target Folder"])
        self.rules_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.rules_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.rules_table.verticalHeader().hide()
        self.rules_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.rules_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.rules_table.setMaximumHeight(140)
        self.rules_table.setColumnWidth(0, 62)
        self.rules_table.setColumnWidth(1, 150)
        self.rules_table.setColumnWidth(2, 125)
        r_lay.addWidget(self.rules_table)
        lay.addWidget(self.sub_org_rules)

        # Sub-Accordion 5D: Dry-Run Plan Preview & Apply
        self.sub_org_preview = self._make_sub_accordion(
            "org_preview",
            "Dry-Run Preview & Apply",
            "Inspect the Before → After diff and planned folder tree before touching your drive",
            icon_name="tree",
            accent="#E59A2B",
            expanded=True,
        )
        pv_lay = self.sub_org_preview.content_layout

        brow = QHBoxLayout()
        brow.setSpacing(8)
        self.btn_preview = QPushButton("1 · Preview changes")
        self.btn_preview.clicked.connect(self.build_plan)
        self.btn_apply = QPushButton("2 · Apply plan", objectName="primary")
        self.btn_apply.setEnabled(False)
        self.btn_apply.clicked.connect(self.apply_plan)
        self.plan_summary = QLabel("Click “1 · Preview changes” to compute a safe dry-run plan.", objectName="muted")
        self.plan_summary.setTextFormat(Qt.RichText)
        self.plan_summary.setWordWrap(True)
        brow.addWidget(self.btn_preview)
        brow.addWidget(self.btn_apply)
        brow.addSpacing(8)
        brow.addWidget(self.plan_summary, 1)
        pv_lay.addLayout(brow)

        self.before_after = BeforeAfterBanner()
        pv_lay.addWidget(self.before_after)

        pf = QHBoxLayout()
        self.plan_search = QLineEdit()
        self.plan_search.setPlaceholderText("Filter planned changes…")
        self.plan_search.setClearButtonEnabled(True)
        self.plan_search.textChanged.connect(self._filter_plan)
        pf.addWidget(self.plan_search, 1)

        self.plan_kind = QComboBox()
        self.plan_kind.addItem("All actions", "all")
        self.plan_kind.addItem("Organize", "organize")
        self.plan_kind.addItem("Duplicates", "duplicate")
        self.plan_kind.addItem("Junk", "junk")
        self.plan_kind.addItem("Intact bundles", "bundle")
        self.plan_kind.currentIndexChanged.connect(self._filter_plan)
        pf.addWidget(self.plan_kind)

        self.plan_view_mode = QComboBox()
        self.plan_view_mode.addItem("View: Changes Table", "table")
        self.plan_view_mode.addItem("View: Destination Folder Tree", "tree")
        self.plan_view_mode.currentIndexChanged.connect(lambda i: self.plan_stack.setCurrentIndex(i))
        pf.addWidget(self.plan_view_mode)
        pv_lay.addLayout(pf)

        self.plan_stack = QStackedWidget()
        self.plan_model = PlanModel(self)
        self.plan_view = QTableView()
        self.plan_view.setModel(self.plan_model)
        self.plan_view.setAlternatingRowColors(True)
        self.plan_view.verticalHeader().hide()
        self.plan_view.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.plan_view.setMinimumHeight(285)
        self.plan_view.setMaximumHeight(410)
        ph = self.plan_view.horizontalHeader()
        ph.setSectionResizeMode(2, QHeaderView.Stretch)
        ph.setSectionResizeMode(3, QHeaderView.Stretch)
        self.plan_view.setColumnWidth(0, 108)
        self.plan_view.setColumnWidth(1, 210)
        self.plan_view.setColumnWidth(4, 210)
        self.plan_view.setColumnWidth(5, 86)
        self.plan_stack.addWidget(self.plan_view)

        self.plan_tree = QTreeWidget()
        self.plan_tree.setHeaderLabels(["PLANNED DESTINATION", "ITEMS", "SIZE", "ACTIONS"])
        self.plan_tree.setAlternatingRowColors(True)
        self.plan_tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.plan_tree.setColumnWidth(1, 90)
        self.plan_tree.setColumnWidth(2, 105)
        self.plan_tree.setColumnWidth(3, 180)
        self.plan_tree.setMinimumHeight(285)
        self.plan_tree.setMaximumHeight(410)
        self.plan_stack.addWidget(self.plan_tree)

        pv_lay.addWidget(self.plan_stack)
        lay.addWidget(self.sub_org_preview)

        for wdg in (
            self.rb_move, self.rb_copy, self.chk_doc_topic, self.chk_docfolder,
            self.chk_artist, self.chk_camera, self.chk_only_clean, self.chk_empty,
            *self.cat_checks.values(),
        ):
            wdg.toggled.connect(self._invalidate_plan)
        for wdg in (self.date_scheme, self.rename_mode, self.dup_mode, self.junk_mode):
            wdg.currentIndexChanged.connect(self._invalidate_plan)

    def _quick_preview_from_header(self) -> None:
        if not self.res:
            self.toast.show_message("Analyze a drive first to build a preview plan.", "info")
            return
        self._jump_to("organize")
        self.build_plan()

    # ---------------------------------------------------------------- Accordion 6: Quarantine & History
    def _populate_history(self, lay: QVBoxLayout) -> None:
        self.sub_quarantine = self._make_sub_accordion(
            "quarantine_mgr",
            "Quarantine Inspector (_Duplicates & _Junk)",
            "Review isolated files and safely send them to the Windows Recycle Bin when ready",
            icon_name="trash",
            accent="#F59E0B",
            expanded=True,
        )
        ql = self.sub_quarantine.content_layout
        qtop = QHBoxLayout()
        self.quar_summary = QLabel("No quarantine folders inspected yet.", objectName="muted")
        qtop.addWidget(self.quar_summary, 1)
        b_qref = QPushButton("Refresh")
        b_qref.clicked.connect(self.refresh_quarantine)
        b_qrev = QPushButton("Show in folder")
        b_qrev.clicked.connect(self._quarantine_reveal)
        self.btn_q_sel = QPushButton("Recycle selected")
        self.btn_q_sel.clicked.connect(self._quarantine_recycle_selected)
        self.btn_q_all = QPushButton("Recycle all quarantine", objectName="danger")
        self.btn_q_all.clicked.connect(self._quarantine_recycle_all)
        for b in (b_qref, b_qrev, self.btn_q_sel, self.btn_q_all):
            qtop.addWidget(b)
        ql.addLayout(qtop)

        self.quar_table = QTableWidget(0, 4)
        self.quar_table.setHorizontalHeaderLabels(["Bucket", "File", "Quarantined Path", "Size"])
        self.quar_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.quar_table.verticalHeader().hide()
        self.quar_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.quar_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.quar_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.quar_table.setAlternatingRowColors(True)
        self.quar_table.setMinimumHeight(175)
        self.quar_table.setMaximumHeight(260)
        self.quar_table.setColumnWidth(0, 115)
        self.quar_table.setColumnWidth(1, 230)
        self.quar_table.setColumnWidth(3, 95)
        self.quar_table.doubleClicked.connect(lambda _idx: self._quarantine_reveal())
        ql.addWidget(self.quar_table)
        lay.addWidget(self.sub_quarantine)

        self.sub_undo = self._make_sub_accordion(
            "undo_history",
            "Operation History & One-Click Undo",
            "Every applied plan is stored in _DriveTidy_logs on the drive so it can be undone anytime",
            icon_name="history",
            accent="#06B6D4",
            expanded=True,
        )
        ul = self.sub_undo.content_layout
        self.hist = QTableWidget(0, 6)
        self.hist.setHorizontalHeaderLabels(["Date", "Mode", "Files", "Breakdown", "Errors", "Status"])
        self.hist.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.hist.verticalHeader().hide()
        self.hist.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.hist.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.hist.setAlternatingRowColors(True)
        self.hist.setMinimumHeight(175)
        self.hist.setMaximumHeight(260)
        self.hist.setColumnWidth(0, 155)
        self.hist.setColumnWidth(1, 72)
        self.hist.setColumnWidth(2, 80)
        self.hist.setColumnWidth(4, 65)
        self.hist.setColumnWidth(5, 160)
        ul.addWidget(self.hist)

        urow = QHBoxLayout()
        b_href = QPushButton("Refresh logs")
        b_href.clicked.connect(self.fill_history)
        b_hopen = QPushButton("Open destination folder")
        b_hopen.clicked.connect(lambda: os.path.isdir(self.dest_edit.text().strip()) and reveal(self.dest_edit.text().strip()))
        self.btn_undo = QPushButton("Undo selected operation", objectName="danger")
        self.btn_undo.clicked.connect(self.undo_selected)
        urow.addWidget(b_href)
        urow.addWidget(b_hopen)
        urow.addStretch(1)
        urow.addWidget(self.btn_undo)
        ul.addLayout(urow)
        lay.addWidget(self.sub_undo)

    # ---------------------------------------------------------------- State & Work Control
    def _set_analyzed(self, ok: bool) -> None:
        self.welcome_card.setVisible(not ok)
        self.btn_preview.setEnabled(ok)
        self.btn_rematch.setEnabled(ok)
        if not ok:
            self.sec_overview.set_badge("Waiting", "neutral")
            self.sec_explorer.set_badge("", "neutral")
            self.sec_duplicates.set_badge("", "neutral")
            self.sec_bundles.set_badge("", "neutral")
            self.sec_organize.set_badge("", "neutral")

    def _busy(self, busy: bool, text: str = "") -> None:
        self.btn_scan.setVisible(not busy)
        self.btn_pause.setVisible(busy)
        self.btn_cancel.setVisible(busy)
        self.prog.setVisible(busy)
        if busy:
            self.btn_pause.setText("Pause")
        else:
            self.job_banner.hide()
            self.worker = None
            self._thread = None
        self.btn_preview.setEnabled(not busy and self.res is not None)
        self.btn_apply.setEnabled(not busy and bool(self.plan))
        self.btn_undo.setEnabled(not busy)
        self.btn_rematch.setEnabled(not busy and self.res is not None)
        if text:
            self.prog_label.setText(text)

    def _run(self, fn, on_done, *args, watched_paths: list[tuple[str, bool]] | None = None, **kwargs) -> None:
        self.worker = Worker(
            fn, *args,
            watched_paths=watched_paths,
            auto_resume=self.settings.auto_resume_on_reconnect,
            **kwargs,
        )
        self.worker.progress.connect(self._on_progress)
        self.worker.state_changed.connect(self._on_job_state)
        self.worker.issue_recorded.connect(self._on_issue_recorded)
        self.worker.done.connect(on_done)
        self.worker.failed.connect(self._on_failed)
        self._thread = start_worker(self, self.worker)

    def _on_job_state(self, state: str, reason: str, detail: str) -> None:
        if state in ("paused", "disconnected", "reconnecting", "disk_full"):
            self.btn_pause.setText("Resume")
            self.job_banner.set_state(state, detail)
            if state == "disconnected":
                self.prog_label.setText(f"Paused (drive disconnected) — {detail}")
                self.toast.show_message("Drive disconnected — job safely paused!", "warning", 5000)
            elif state == "disk_full":
                self.prog_label.setText("Paused — destination drive is full.")
                self.toast.show_message("Destination drive is full — job paused safely.", "danger", 5000)
            elif state == "reconnecting":
                self.prog_label.setText("Drive reconnected — resuming shortly…")
            else:
                self.prog_label.setText("Job paused safely. Click Resume (Ctrl+P) to continue.")
        elif state == "running":
            self.btn_pause.setText("Pause")
            self.job_banner.hide()
            if reason == "resumed":
                self.toast.show_message(detail or "Job resumed.", "success", 3000)
        elif state == "cancelled":
            self.job_banner.hide()

    def _on_issue_recorded(self, entry: ErrorEntry) -> None:
        self._issues.append(entry)
        self._update_issue_badge()

    def _update_issue_badge(self) -> None:
        n = len(self._issues)
        if n == 0:
            self.btn_issues.hide()
            return
        self.btn_issues.setText(f"⚠ {n:,} Issue{'s' if n != 1 else ''}")
        self.btn_issues.show()

    def open_diagnostics(self) -> None:
        dlg = DiagnosticsDialog(self._issues, self)
        dlg.cleared.connect(lambda: (self._issues.clear(), self._update_issue_badge()))
        dlg.exec()

    def _toggle_auto_resume(self, enabled: bool) -> None:
        self.settings.auto_resume_on_reconnect = enabled
        save_settings(self.settings)
        if self.worker is not None:
            self.worker.control.auto_resume = enabled

    def toggle_pause_work(self) -> None:
        if self.worker is None or not self._is_worker_running():
            return
        if self.worker.control.is_paused:
            self.resume_work()
        else:
            self.pause_work()

    def pause_work(self) -> None:
        if self.worker is not None and self._is_worker_running():
            self.worker.control.pause(reason="user", detail="Paused by user — already completed files are safely preserved.")
            self.toast.show_message("Job paused safely.", "info", 2000)

    def resume_work(self) -> None:
        if self.worker is None or not self._is_worker_running():
            return
        ok, msg = self.worker.control.resume()
        if not ok:
            self.toast.show_message(msg, "warning", 3500)

    def _on_progress(self, phase: str, done: int, total: int, msg: str) -> None:
        now = time.monotonic()
        if now - self._last_prog < 0.05 and done != total:
            return
        self._last_prog = now
        elapsed = int(max(0.0, now - self._t0)) if self._t0 else 0
        if total:
            pct = int(round(done * 100 / max(1, total)))
            self.prog.setRange(0, total)
            self.prog.setValue(done)
            self.prog_label.setText(f"{phase} — {done:,} / {total:,} ({pct}%) · {elapsed}s   {msg}")
        else:
            self.prog.setRange(0, 0)
            self.prog_label.setText(f"{phase} — {done:,} files · {elapsed}s   {msg}")

    def _on_failed(self, friendly: str, details: str = "") -> None:
        self._busy(False)
        if friendly == "__cancelled__":
            self.prog_label.setText("Operation cancelled safely.")
            self.toast.show_message("Operation cancelled safely.", "warning")
            return
        self.prog_label.setText("Operation stopped due to an error — click Issues for details.")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Critical)
        box.setWindowTitle(APP_NAME)
        box.setText("DriveTidy couldn't finish this operation.")
        box.setInformativeText(friendly)
        if details:
            box.setDetailedText(details)
        box.exec()

    def cancel_work(self) -> None:
        if self.worker:
            self.worker.control.cancel()
            self.prog_label.setText("Stopping safely…")

    # ---------------------------------------------------------------- Scan
    def start_scan(self) -> None:
        if self._is_worker_running():
            self.toast.show_message("A job is already running — pause or stop it first.", "warning")
            return
        root = self.current_root()
        if not root or not os.path.isdir(root):
            self.toast.show_message("Choose an existing drive or folder first.", "warning")
            return
        new_root = os.path.abspath(root)
        if not self.dest_edit.text().strip() or os.path.normcase(new_root) != os.path.normcase(self.root):
            self.dest_edit.setText(os.path.join(new_root, "Organized"))
        self.root = new_root
        self.settings.add_recent_root(self.root)
        save_settings(self.settings)

        self.plan = []
        self.plan_model.set_items([], "", "")
        self.plan_tree.clear()
        self.before_after.hide()
        self._busy(True, f"Scanning {self.root}…")
        self._t0 = time.monotonic()
        self._run(
            engine.analyze,
            self._scan_done,
            self.root,
            self.dest_edit.text().strip(),
            watched_paths=[(self.root, True)],
            similar=self.chk_similar.isChecked(),
            threshold=self.sim_slider.value(),
            detect_bundles=self.chk_bundles.isChecked(),
            use_cache=self.chk_cache.isChecked(),
            exclude_names=set(self.settings.exclude_names),
        )

    def _scan_done(self, res: ScanResult) -> None:
        if self.res is not None and getattr(self.res, "search_index", None) is not None:
            self.res.search_index.close()
        self.res = res
        self._busy(False)
        secs = res.scan_seconds if res.scan_seconds > 0 else max(0.01, time.monotonic() - self._t0)
        rate = int(round(len(res.files) / max(0.01, secs)))
        cache_note = ""
        if res.cache_hits > 0:
            pct = int(round(res.cache_hits * 100 / max(1, res.cache_hits + res.cache_misses)))
            cache_note = f" · {pct}% index cache hit"
        self.prog_label.setText(
            f"Indexed {len(res.files):,} files ({human_size(res.total_size)}) in {secs:.2f}s ({rate:,} files/s{cache_note}) · "
            f"FTS5 built in {res.index_ms:.0f} ms · Health {res.health.score}/100"
        )
        self._set_analyzed(True)
        self.fill_overview()
        self.populate_explorer_years()
        self.refresh_explorer()
        self.fill_folders_table()
        self.fill_duplicates()
        self.fill_bundles()
        self.refresh_history_and_quarantine()
        self._invalidate_plan()
        self._update_stepper_badges()
        self.stack.open_section("overview", scroll=True)
        self.toast.show_message(f"Analyzed {len(res.files):,} files — Health Score {res.health.score}/100", "success")

    def _update_stepper_badges(self) -> None:
        if not self.res:
            return
        r = self.res
        dups = len(r.exact_groups) + len(r.similar_groups)
        self._stepper_btns["overview"].setText(f"01 Overview · {r.health.score}")
        self._stepper_btns["explorer"].setText(f"02 Explorer · {len(r.files):,}")
        self._stepper_btns["duplicates"].setText(f"03 Duplicates · {dups:,}" if dups else "03 Duplicates")
        self._stepper_btns["bundles"].setText(f"04 Bundles · {len(r.bundles)}" if r.bundles else "04 Bundles")

    # ---------------------------------------------------------------- Overview Populate
    def fill_overview(self, animate_ring: bool = True) -> None:
        r = self.res
        if not r or not r.health:
            return
        h: insights.HealthReport = r.health
        pal = get_palette(self.settings.theme)
        exact_waste = sum(g.potential for g in r.exact_groups)
        junk_cnt = sum(1 for f in r.files if f.junk_reason)
        dup_cnt = sum(len(g.files) - 1 for g in r.exact_groups)

        # Direct, honest Action Strip text
        highlights = []
        if dup_cnt:
            highlights.append(f"{dup_cnt:,} exact duplicate{'s' if dup_cnt != 1 else ''} ({human_size(exact_waste)})")
        if junk_cnt:
            highlights.append(f"{junk_cnt:,} junk file{'s' if junk_cnt != 1 else ''}")
        if r.bundles:
            highlights.append(f"{len(r.bundles)} project bundle{'s' if len(r.bundles) != 1 else ''} protected")
        if highlights:
            self.sb_title.setText(f"Ready to isolate {', '.join(highlights[:2])}")
            self.sb_desc.setText(
                f"{'  ·  '.join(highlights)}. Preview the dry-run folder tree before modifying any file."
            )
        else:
            self.sb_title.setText("Volume looks clean")
            self.sb_desc.setText("No duplicate waste or clutter flagged. You can still preview a categorized layout.")

        self.card_files.set_value(f"{len(r.files):,}", f"{len(r.bundles)} protected" if r.bundles else "", "")
        self.card_size.set_value(human_size(r.total_size), f"{h.large_count} > 50 MB" if h.large_count else "scanned volume", "")
        self.card_dup.set_value(
            human_size(exact_waste),
            f"{len(r.exact_groups):,} exact group{'s' if len(r.exact_groups) != 1 else ''}",
            pal["accent"] if exact_waste > 0 else "",
        )
        self.card_sim.set_value(f"{len(r.similar_groups):,}", f"{h.blurry_count} blurry" if h.blurry_count else "perceptual sets", "")
        self.card_junk.set_value(f"{junk_cnt:,}", f"+ {len(r.empty_dirs):,} empty dirs" if r.empty_dirs else "junk files", "")

        self.health_ring.set_health(h.score, h.grade, h.color, h.subscores, animate=animate_ring)
        self.timeline_chart.set_data(h.timeline)
        cat_data = r.by_category()
        self.treemap.set_data(cat_data)
        self.bars.set_data(cat_data)

        self.sec_overview.set_subtitle(
            f"{len(r.files):,} files · {human_size(r.total_size)} · Health {h.score}/100 ({h.grade}) · {r.scan_seconds:.1f}s"
        )
        tone = "success" if h.score >= 85 else ("info" if h.score >= 68 else ("warning" if h.score >= 48 else "danger"))
        self.sec_overview.set_badge(f"{h.grade.upper()} · {h.score}/100", tone)

        while self.rec_list_lay.count():
            item = self.rec_list_lay.takeAt(0)
            wdg = item.widget()
            if wdg is not None:
                wdg.hide()
                wdg.setParent(None)
                wdg.deleteLater()

        self.rec_meta.setText(f"{len(h.recommendations)} items")
        sev_colors = {"high": "#C9524F", "medium": pal["accent"], "info": pal["muted"], "success": "#439E72"}
        shown_recs = h.recommendations[:5]
        for idx_r, rec in enumerate(shown_recs):
            if idx_r > 0:
                sep = QFrame(objectName="rowSep")
                sep.setFixedHeight(1)
                self.rec_list_lay.addWidget(sep)

            row_card = QFrame(objectName="recCard")
            row_card.setMinimumHeight(64)
            hl = QHBoxLayout(row_card)
            hl.setContentsMargins(2, 10, 2, 10)
            hl.setSpacing(10)

            dot = QFrame()
            dot.setFixedSize(7, 7)
            dot.setStyleSheet(f"background:{sev_colors.get(rec.severity, pal['muted'])}; border-radius:3.5px;")
            hl.addWidget(dot, 0, Qt.AlignTop)

            txt = QVBoxLayout()
            txt.setSpacing(2)
            t_lbl = QLabel(rec.title, objectName="h3")
            t_lbl.setWordWrap(True)
            t_lbl.setMinimumWidth(0)
            d_lbl = QLabel(rec.detail, objectName="cardLabel")
            d_lbl.setWordWrap(True)
            d_lbl.setMinimumWidth(0)
            txt.addWidget(t_lbl)
            txt.addWidget(d_lbl)
            hl.addLayout(txt, 1)

            act_btn = QPushButton(rec.action_label.replace("&", "&&"))
            act_btn.clicked.connect(lambda _=False, r_obj=rec: self._execute_recommendation(r_obj))
            hl.addWidget(act_btn, 0, Qt.AlignVCenter)
            self.rec_list_lay.addWidget(row_card)

        parts = []
        if h.cameras:
            parts.append("<b>Cameras:</b> " + ", ".join(f"{c} ({n:,})" for c, n in h.cameras[:4]))
        if h.gps_count:
            parts.append(f"<b>GPS Photos:</b> {h.gps_count:,}")
        if h.doc_topics:
            parts.append("<b>Document Topics:</b> " + ", ".join(f"{k} ({v})" for k, v in list(h.doc_topics.items())[:5]))
        if h.stale_count:
            parts.append(f"<b>Stale (&gt;2 yrs):</b> {h.stale_count:,} ({human_size(h.stale_size)})")
        if r.errors:
            parts.append(f"<span style='color:#C9524F'><b>Read errors:</b> {len(r.errors):,}</span>")
        self.ov_footer.setText("   ·   ".join(parts))

    def _execute_recommendation(self, rec: insights.Recommendation) -> None:
        sec = rec.target_section
        payload = rec.filter_payload or {}
        if sec == "duplicates":
            self._open_duplicates_with(payload.get("kind", "all"))
        elif sec == "explorer":
            self._open_explorer_with(chip=payload.get("chip", "all"))
        elif sec == "bundles":
            self._jump_to("bundles")
        elif sec == "organize":
            if payload.get("preset"):
                self._apply_preset(payload["preset"])
            self._jump_to("organize")
            self.build_plan()

    def export_csv(self) -> None:
        if not self.res:
            return
        p, _ = QFileDialog.getSaveFileName(self, "Export CSV Report", os.path.expanduser("~/drivetidy_report.csv"), "CSV (*.csv)")
        if p:
            try:
                organizer.export_csv(self.res, p, self.res.exact_groups + self.res.similar_groups)
                self.prog_label.setText(f"CSV report exported: {p}")
                self.toast.show_message(f"Saved CSV report to {os.path.basename(p)}", "success")
            except Exception as e:
                entry = classify_error(e, p, "Exporting CSV report")
                self._on_issue_recorded(entry)
                self.toast.show_message(f"Export failed: {entry.category}", "danger", 4000)

    def export_html(self) -> None:
        if not self.res:
            return
        p, _ = QFileDialog.getSaveFileName(self, "Export HTML Executive Report", os.path.expanduser("~/drivetidy_report.html"), "HTML Report (*.html)")
        if p:
            try:
                insights.export_html_report(self.res, p)
                self.prog_label.setText(f"HTML report exported: {p}")
                self.toast.show_message(f"Opened HTML report ({os.path.basename(p)})", "success")
                open_file(p)
            except Exception as e:
                entry = classify_error(e, p, "Exporting HTML report")
                self._on_issue_recorded(entry)
                self.toast.show_message(f"Export failed: {entry.category}", "danger", 4000)

    # ---------------------------------------------------------------- Smart Explorer
    def populate_explorer_years(self) -> None:
        self.exp_year.blockSignals(True)
        self.exp_year.clear()
        self.exp_year.addItem("All years", 0)
        if self.res and self.res.health:
            for yr, cnt, _sz in reversed(self.res.health.timeline):
                self.exp_year.addItem(f"{yr} ({cnt:,})", yr)
        self.exp_year.blockSignals(False)

    def _open_explorer_with(self, category: str = "", chip: str = "all", year: int = 0) -> None:
        self.exp_view_mode.setCurrentIndex(0)
        self.exp_cat.blockSignals(True)
        idx = self.exp_cat.findData(category)
        self.exp_cat.setCurrentIndex(idx if idx >= 0 else 0)
        self.exp_cat.blockSignals(False)

        self.exp_year.blockSignals(True)
        yidx = self.exp_year.findData(year)
        self.exp_year.setCurrentIndex(yidx if yidx >= 0 else 0)
        self.exp_year.blockSignals(False)

        self._set_explorer_chip(chip, refresh=False)
        self.refresh_explorer()
        self._jump_to("explorer")

    def _set_explorer_chip(self, key: str, refresh: bool = True) -> None:
        self._active_chip = key
        if key in self._chip_buttons:
            self._chip_buttons[key].setChecked(True)
        if refresh:
            self.refresh_explorer()

    def _reset_explorer_filters(self) -> None:
        self.exp_search.clear()
        self.exp_cat.setCurrentIndex(0)
        self.exp_year.setCurrentIndex(0)
        self.exp_sort.setCurrentIndex(0)
        self._set_explorer_chip("all", refresh=True)

    def _switch_explorer_view(self, idx: int) -> None:
        self.exp_stack.setCurrentIndex(idx)

    def _all_dup_paths(self) -> set[str]:
        if not self.res:
            return set()
        out = set()
        for g in self.res.exact_groups + self.res.similar_groups:
            for f in g.files:
                out.add(f.path)
        return out

    def refresh_explorer(self) -> None:
        if not self.res:
            return
        raw_q = self.exp_search.text().strip()
        cat_f = self.exp_cat.currentData() or ""
        yr_f = self.exp_year.currentData() or 0
        chip = self._active_chip
        sort_key = self.exp_sort.currentData() or "size_desc"
        dup_paths = self._all_dup_paths()

        # Fast path: SQLite FTS5 trigram + composite B-Tree indexed query (<1-3 ms!)
        if self.res.search_index is not None:
            out = self.res.search_index.query(
                raw_query=raw_q,
                category=cat_f,
                year=yr_f,
                chip=chip,
                sort_key=sort_key,
            )
            filtered = out.files
            tot_sz = out.total_size
            mode_lbl = "FTS5 trigram" if out.used_fts else "B-Tree index"
            self.exp_speed_badge.setText(f"{out.elapsed_ms:.1f} ms · {mode_lbl}")
            self.exp_speed_badge.show()
        else:
            t0 = time.perf_counter()
            q = raw_q.lower()
            now_ts = time.time()
            filtered = []
            for f in self.res.files:
                if cat_f:
                    if cat_f == "Junk":
                        if not f.junk_reason:
                            continue
                    elif f.junk_reason or f.category != cat_f:
                        continue
                if yr_f and f.best_year != yr_f:
                    continue
                if chip == "large" and f.size < insights.LARGE_THRESHOLD:
                    continue
                elif chip == "stale" and (now_ts - f.mtime) < insights.STALE_SECONDS:
                    continue
                elif chip == "dups" and f.path not in dup_paths:
                    continue
                elif chip == "junk" and not f.junk_reason:
                    continue
                elif chip == "blurry" and not f.is_blurry:
                    continue
                elif chip == "gps" and not f.has_gps:
                    continue
                elif chip == "screens" and f.subcategory not in ("Screenshots", "Screen recordings"):
                    continue
                elif chip == "smart_docs" and not f.doc_topic:
                    continue
                elif chip == "excluded" and not f.excluded:
                    continue
                if q:
                    hay = f"{f.rel} {f.category} {f.subcategory} {f.doc_topic or ''} {f.camera or ''} {f.artist} {f.album}".lower()
                    if q not in hay:
                        continue
                filtered.append(f)
            if sort_key == "size_desc":
                filtered.sort(key=lambda x: x.size, reverse=True)
            elif sort_key == "date_desc":
                filtered.sort(key=lambda x: x.best_ts, reverse=True)
            elif sort_key == "date_asc":
                filtered.sort(key=lambda x: x.best_ts)
            elif sort_key == "name_asc":
                filtered.sort(key=lambda x: x.name.lower())
            elif sort_key == "sharp_asc":
                filtered.sort(key=lambda x: (x.sharpness is None, x.sharpness if x.sharpness is not None else 999.0))
            tot_sz = sum(f.size for f in filtered)
            self.exp_speed_badge.setText(f"{(time.perf_counter() - t0) * 1000.0:.1f} ms")
            self.exp_speed_badge.show()

        self.exp_model.set_files(filtered, dup_paths)
        self.exp_status.setText(f"Showing {len(filtered):,} of {len(self.res.files):,} files ({human_size(tot_sz)})")

        h = self.res.health
        if h:
            self.sec_explorer.set_subtitle(
                f"{h.large_count:,} large (>50 MB) · {h.stale_count:,} stale (>2 yrs) · "
                f"{h.blurry_count:,} blurry · {sum(h.doc_topics.values()):,} smart-tagged docs"
            )
        self.sec_explorer.set_badge(f"{len(self.res.files):,} files", "info")

    def fill_folders_table(self) -> None:
        if not self.res:
            return
        stats = self.res.folder_stats(limit=120)
        self.folder_table.setRowCount(len(stats))
        for i, fs in enumerate(stats):
            it0 = QTableWidgetItem(fs.rel)
            it0.setData(Qt.UserRole, fs.path)
            self.folder_table.setItem(i, 0, it0)
            self.folder_table.setItem(i, 1, QTableWidgetItem(fs.top_category))
            c1 = QTableWidgetItem(f"{fs.file_count:,}")
            c1.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.folder_table.setItem(i, 2, c1)
            c2 = QTableWidgetItem(f"{fs.direct_files:,}")
            c2.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.folder_table.setItem(i, 3, c2)
            sz = QTableWidgetItem(human_size(fs.total_size))
            sz.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.folder_table.setItem(i, 4, sz)

    def _explorer_selected_files(self) -> list:
        sel = self.exp_table.selectionModel()
        if not sel:
            return []
        rows = sorted({idx.row() for idx in sel.selectedRows()})
        return [f for r in rows if (f := self.exp_model.file_at(r)) is not None]

    def _explorer_double_click(self, idx) -> None:
        f = self.exp_model.file_at(idx.row())
        if f:
            reveal(f.path)

    def _explorer_open_selected(self) -> None:
        fs = self._explorer_selected_files()
        if fs:
            open_file(fs[0].path)

    def _explorer_reveal_selected(self) -> None:
        fs = self._explorer_selected_files()
        if fs:
            reveal(fs[0].path)

    def _explorer_toggle_exclude(self) -> None:
        fs = self._explorer_selected_files()
        if not fs:
            return
        new_state = not all(f.excluded for f in fs)
        for f in fs:
            f.excluded = new_state
        if self.res and self.res.search_index is not None:
            self.res.search_index.update_excluded([f.path for f in fs], new_state)
        self.refresh_explorer()
        self._invalidate_plan()
        self.toast.show_message(f"{'Excluded' if new_state else 'Re-included'} {len(fs)} file(s)", "info")

    # ---------------------------------------------------------------- Duplicates & Compare
    def _open_duplicates_with(self, kind: str = "all") -> None:
        idx = {"all": 0, "exact": 1, "similar": 2}.get(kind, 0)
        self.dup_filter.setCurrentIndex(idx)
        self._jump_to("duplicates")

    def _on_sim_slider_changed(self, val: int) -> None:
        label = "Very strict" if val <= 3 else ("Strict" if val <= 5 else ("Balanced" if val <= 7 else ("Loose" if val <= 9 else "Very loose")))
        self.sim_val_lbl.setText(f"{label} ({val})")
        self.settings.similarity_threshold = val
        save_settings(self.settings)

    def rematch_similar(self) -> None:
        if not self.res:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.res.similar_groups = duplicates.find_similar(
                self.res.files, self.res.exact_groups, threshold=self.sim_slider.value()
            )
            self.res.health = insights.build_health_report(self.res)
            if self.res.search_index is not None:
                self.res.search_index.sync_duplicates(self._all_dup_paths())
        finally:
            QApplication.restoreOverrideCursor()
        self.fill_overview(animate_ring=False)
        self.fill_duplicates()
        self._update_stepper_badges()
        self._invalidate_plan()
        msg = f"Re-matched similar photos (tolerance {self.sim_slider.value()}): {len(self.res.similar_groups):,} groups"
        self.prog_label.setText(msg)
        self.toast.show_message(msg, "info")

    def apply_keep_strategy_ui(self) -> None:
        if not self.res:
            return
        strat = self.keep_strategy_box.currentData()
        self.settings.keep_strategy = strat
        save_settings(self.settings)
        duplicates.apply_keep_strategy(self.res.exact_groups, strategy=strat, select_others=True)
        duplicates.apply_keep_strategy(self.res.similar_groups, strategy=strat, select_others=False)
        self.fill_duplicates()
        self._invalidate_plan()
        self.toast.show_message(f"Applied keep strategy: {self.keep_strategy_box.currentText()}", "success")

    def _groups(self):
        if not self.res:
            return []
        f = self.dup_filter.currentIndex()
        gs = (self.res.exact_groups if f in (0, 1) else []) + (self.res.similar_groups if f in (0, 2) else [])
        q = self.dup_search.text().strip().lower()
        if not q:
            return gs
        return [g for g in gs if any(q in rec.rel.lower() for rec in g.files)]

    def fill_duplicates(self) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        self.photo_compare.clear()
        bold = QFont()
        bold.setBold(True)
        for g in self._groups()[:5000]:
            if g.kind == "exact":
                label = f"Exact copies · {len(g.files)} files"
                qcol = "100% identical"
            else:
                label = f"Similar photos · {len(g.files)} files"
                qcol = f"~{g.similarity_pct}% visual match"
            top = QTreeWidgetItem([label, "", human_size(g.potential) + " extra", qcol, "", ""])
            top.setFont(0, bold)
            top.setForeground(0, QColor("#D99126" if g.kind == "exact" else "#5B84A8"))
            top.setData(0, Qt.UserRole + 1, g)
            top.setFlags(top.flags() & ~Qt.ItemIsUserCheckable)
            for f in g.files:
                qual_parts = []
                if f.resolution:
                    qual_parts.append(f.resolution)
                if f.sharpness is not None:
                    qual_parts.append(f"Sharp {f.sharpness:.0f}")
                if g.kind == "similar" and f is not g.keep:
                    qual_parts.append(f"{g.file_similarity_pct(f.path)}%")
                c = QTreeWidgetItem([
                    f.name + ("  [KEPT]" if f is g.keep else ""),
                    f.folder or "(root)",
                    human_size(f.size),
                    " · ".join(qual_parts),
                    f.best_date.strftime("%Y-%m-%d"),
                    f.camera or "",
                ])
                c.setData(0, Qt.UserRole, f.path)
                c.setData(0, Qt.UserRole + 1, g)
                c.setFlags(c.flags() | Qt.ItemIsUserCheckable)
                c.setCheckState(0, Qt.Checked if f.path in g.remove else Qt.Unchecked)
                if f is g.keep:
                    c.setForeground(0, QColor("#439E72"))
                top.addChild(c)
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)
        self.tree.blockSignals(False)
        self._update_dup_summary()

    def _update_dup_summary(self) -> None:
        if not self.res:
            return
        gs = self.res.exact_groups + self.res.similar_groups
        n = sum(len(g.remove) for g in gs)
        size = sum(g.wasted for g in gs)
        shown = len(self._groups())
        extra = "  (showing first 5,000)" if shown > 5000 else ""
        self.dup_summary.setText(
            f"{len(self.res.exact_groups):,} exact groups · {len(self.res.similar_groups):,} similar groups · "
            f"selected to isolate: <b>{n:,}</b> files (<b>{human_size(size)}</b>){extra}"
        )
        self.sec_duplicates.set_subtitle(
            f"{len(self.res.exact_groups):,} exact · {len(self.res.similar_groups):,} similar · {n:,} copies marked ({human_size(size)})"
        )
        if n > 0:
            self.sec_duplicates.set_badge(f"{human_size(size)} to free", "warning")
        elif gs:
            self.sec_duplicates.set_badge(f"{len(gs)} groups", "info")
        else:
            self.sec_duplicates.set_badge("0 duplicates", "success")

    def _dup_item_changed(self, item: QTreeWidgetItem, _col: int) -> None:
        g = item.data(0, Qt.UserRole + 1)
        path = item.data(0, Qt.UserRole)
        if not g or not path:
            return
        if item.checkState(0) == Qt.Checked:
            if len(g.remove) + 1 >= len(g.files):
                self.tree.blockSignals(True)
                item.setCheckState(0, Qt.Unchecked)
                self.tree.blockSignals(False)
                self.toast.show_message("Safety rule: at least one copy in each group must be kept.", "warning")
                return
            g.remove.add(path)
        else:
            g.remove.discard(path)
        self._update_dup_summary()
        self._invalidate_plan()

    def bulk_select(self, on: bool) -> None:
        for g in self._groups():
            g.remove = {f.path for f in g.files if f is not g.keep} if on else set()
        self.fill_duplicates()
        self._invalidate_plan()

    def _dup_preview(self, cur, _prev) -> None:
        if not cur:
            self.photo_compare.clear()
            return
        g = cur.data(0, Qt.UserRole + 1)
        path = cur.data(0, Qt.UserRole)
        if not g:
            self.photo_compare.clear()
            return
        if not path:
            other = next((f for f in g.files if f is not g.keep), g.keep)
            self.photo_compare.show_comparison(g.keep, other, g.file_similarity_pct(other.path), g.kind == "exact")
            return
        rec = next((f for f in g.files if f.path == path), None)
        if rec:
            self.photo_compare.show_comparison(g.keep, rec, g.file_similarity_pct(rec.path), g.kind == "exact")

    def _promote_duplicate_keeper(self, new_keep_path: str) -> None:
        cur = self.tree.currentItem()
        if not cur:
            return
        g = cur.data(0, Qt.UserRole + 1)
        if not g:
            return
        rec = next((f for f in g.files if f.path == new_keep_path), None)
        if not rec:
            return
        old_keep = g.keep
        g.keep = rec
        g.remove.discard(rec.path)
        if g.kind == "exact" and old_keep is not rec:
            g.remove.add(old_keep.path)
        g.files = [rec] + [f for f in g.files if f is not rec]
        self.fill_duplicates()
        self._invalidate_plan()
        self.toast.show_message(f"Updated ★ Kept copy to {rec.name}", "success")

    # ---------------------------------------------------------------- Bundles & Exclusions
    def fill_bundles(self) -> None:
        if not self.res:
            return
        bs = self.res.bundles
        self.bundle_table.setRowCount(len(bs))
        for i, b in enumerate(bs):
            it0 = QTableWidgetItem(b.name)
            it0.setData(Qt.UserRole, b.path)
            self.bundle_table.setItem(i, 0, it0)
            self.bundle_table.setItem(i, 1, QTableWidgetItem(b.kind))
            self.bundle_table.setItem(i, 2, QTableWidgetItem(b.rel))
            fc = QTableWidgetItem(f"{b.file_count:,}")
            fc.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.bundle_table.setItem(i, 3, fc)
            sz = QTableWidgetItem(human_size(b.total_size))
            sz.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.bundle_table.setItem(i, 4, sz)

            combo = QComboBox()
            combo.addItem("Protect (leave in place)", "protect")
            combo.addItem(f"Move intact → {b.target_group}/", "move_intact")
            combo.addItem("Disband (organize individual files)", "disband")
            idx = combo.findData(b.action)
            if idx >= 0:
                combo.setCurrentIndex(idx)
            combo.currentIndexChanged.connect(lambda _ix, bundle=b, cb=combo: self._on_bundle_action_changed(bundle, cb.currentData()))
            self.bundle_table.setCellWidget(i, 5, combo)

        tot = sum(b.total_size for b in bs)
        if bs:
            self.bundle_summary.setText(f"{len(bs)} atomic bundle(s) detected ({human_size(tot)} across {sum(b.file_count for b in bs):,} files).")
            self.sec_bundles.set_subtitle(f"{len(bs)} detected bundles ({human_size(tot)}) safely isolated from file splitting")
            self.sec_bundles.set_badge(f"{len(bs)} protected", "info")
        else:
            self.bundle_summary.setText("No code projects, websites, or portable app bundles detected on this target.")
            self.sec_bundles.set_subtitle("No project or portable app bundles detected")
            self.sec_bundles.set_badge("None found", "neutral")

    def _on_bundle_action_changed(self, bundle, action: str) -> None:
        bundle.action = action
        self._invalidate_plan()

    def _set_all_bundle_actions(self, action: str) -> None:
        if not self.res:
            return
        for b in self.res.bundles:
            b.action = action
        self.fill_bundles()
        self._invalidate_plan()
        self.toast.show_message(f"Updated all bundles to: {'Protect in place' if action == 'protect' else 'Move intact'}", "info")

    def _load_persisted_rules_and_exclusions(self) -> None:
        self.excl_list.clear()
        for name in self.settings.exclude_names:
            self.excl_list.addItem(name)
        self._refresh_rules_table()

    def _add_exclusion(self) -> None:
        val = self.excl_input.text().strip()
        if not val:
            return
        if val.lower() not in {x.lower() for x in self.settings.exclude_names}:
            self.settings.exclude_names.append(val)
            save_settings(self.settings)
            self.excl_list.addItem(val)
            self.toast.show_message(f"Added folder exclusion: {val}", "info")
        self.excl_input.clear()

    def _remove_exclusion(self) -> None:
        row = self.excl_list.currentRow()
        if row < 0:
            return
        item = self.excl_list.takeItem(row)
        if item:
            self.settings.exclude_names = [x for x in self.settings.exclude_names if x != item.text()]
            save_settings(self.settings)

    # ---------------------------------------------------------------- Organize, Presets & Custom Rules
    def _apply_preset(self, key: str, silent: bool = False) -> None:
        p = organizer.PRESETS.get(key)
        if not p:
            return
        self._active_preset = key
        for k, card in self._preset_cards.items():
            card.set_selected(k == key)

        idx = self.date_scheme.findData(p["date_scheme"])
        if idx >= 0:
            self.date_scheme.setCurrentIndex(idx)
        ridx = self.rename_mode.findData(p["rename_mode"])
        if ridx >= 0:
            self.rename_mode.setCurrentIndex(ridx)
        didx = self.dup_mode.findData(p["duplicates"])
        if didx >= 0:
            self.dup_mode.setCurrentIndex(didx)
        jidx = self.junk_mode.findData(p["junk"])
        if jidx >= 0:
            self.junk_mode.setCurrentIndex(jidx)

        self.chk_doc_topic.setChecked(p["doc_by_topic"])
        self.chk_docfolder.setChecked(p["keep_doc_folder"])
        self.chk_artist.setChecked(p["music_by_artist"])
        self.chk_camera.setChecked(p["photo_by_camera"])
        self.chk_only_clean.setChecked(p["only_clean"])
        self.chk_empty.setChecked(p["remove_empty_dirs"])

        if not silent:
            self._invalidate_plan()
            self._update_organize_header()
            self.toast.show_message(f"Preset applied: {p['label']}", "info", 2000)

    def _toggle_all_categories(self, on: bool) -> None:
        for cb in self.cat_checks.values():
            cb.setChecked(on)
        self._invalidate_plan()
        self._update_organize_header()

    def _refresh_rules_table(self) -> None:
        rules = self.settings.custom_rules
        self.rules_table.setRowCount(len(rules))
        for i, r in enumerate(rules):
            chk = QCheckBox()
            chk.setChecked(bool(r.get("enabled", True)))
            chk.toggled.connect(lambda state, idx=i: self._toggle_rule(idx, state))
            wrap = QWidget()
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setAlignment(Qt.AlignCenter)
            wl.addWidget(chk)
            self.rules_table.setCellWidget(i, 0, wrap)
            self.rules_table.setItem(i, 1, QTableWidgetItem(r.get("name", "")))
            self.rules_table.setItem(i, 2, QTableWidgetItem(r.get("match_type", "ext")))
            self.rules_table.setItem(i, 3, QTableWidgetItem(r.get("pattern", "")))
            self.rules_table.setItem(i, 4, QTableWidgetItem(r.get("target_folder", "")))
        self._update_organize_header()

    def _toggle_rule(self, idx: int, enabled: bool) -> None:
        if 0 <= idx < len(self.settings.custom_rules):
            self.settings.custom_rules[idx]["enabled"] = enabled
            save_settings(self.settings)
            self._invalidate_plan()
            self._update_organize_header()

    def _add_custom_rule(self) -> None:
        name = self.rule_name.text().strip() or "Custom rule"
        mtype = self.rule_type.currentData()
        pat = self.rule_pat.text().strip()
        target = self.rule_dest.text().strip()
        if not pat or not target:
            self.toast.show_message("Enter both a match pattern and a target folder.", "warning")
            return
        self.settings.custom_rules.append({
            "enabled": True,
            "name": name,
            "match_type": mtype,
            "pattern": pat,
            "target_folder": target,
        })
        save_settings(self.settings)
        self.rule_name.clear()
        self.rule_pat.clear()
        self.rule_dest.clear()
        self._refresh_rules_table()
        self._invalidate_plan()
        self.toast.show_message(f"Added custom rule “{name}”", "success")

    def _remove_custom_rule(self) -> None:
        row = self.rules_table.currentRow()
        if row < 0 or row >= len(self.settings.custom_rules):
            return
        self.settings.custom_rules.pop(row)
        save_settings(self.settings)
        self._refresh_rules_table()
        self._invalidate_plan()

    def _browse_dest(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Destination folder", self.dest_edit.text() or self.root)
        if d:
            self.dest_edit.setText(d)

    def _on_dest_changed(self) -> None:
        dest = self.dest_edit.text().strip()
        free = organizer.destination_free_space(dest, self.root) if dest else None
        if free is not None:
            same = bool(self.root and os.path.normcase(os.path.abspath(dest)) == os.path.normcase(os.path.abspath(self.root)))
            note = "  (in-place on same drive)" if same else ""
            self.dest_space_lbl.setText(f"Available space on destination volume: {human_size(free)}{note}")
        else:
            self.dest_space_lbl.setText("")
        self._invalidate_plan()

    def _update_organize_header(self) -> None:
        active_cats = sum(1 for cb in self.cat_checks.values() if cb.isChecked())
        active_rules = sum(1 for r in self.settings.custom_rules if r.get("enabled", True))
        self.sub_org_rules.set_badge(f"{active_cats}/{len(self.cat_checks)} cats · {active_rules} rules", "neutral")
        preset_lbl = organizer.PRESETS.get(self._active_preset, {}).get("label", "Custom")
        if self.plan:
            self.sec_organize.set_subtitle(
                f"Preset: {preset_lbl} · {len(self.plan):,} changes staged → {self.dest_edit.text().strip()}"
            )
            self.sec_organize.set_badge(f"{len(self.plan):,} staged", "success")
        else:
            self.sec_organize.set_subtitle(f"Preset: {preset_lbl} · Preview changes to inspect Before → After safely")
            self.sec_organize.set_badge("Ready to preview", "neutral")

    def _invalidate_plan(self, *_) -> None:
        if self.plan:
            self.plan = []
            self.plan_model.set_items([], "", "")
            self.plan_tree.clear()
            self.before_after.hide()
            self.plan_summary.setText("Options changed — click “1 · Preview changes” to refresh.")
        self.btn_apply.setEnabled(False)
        self._update_organize_header()

    def _options(self) -> organizer.Options:
        rules = [
            organizer.CustomRule(
                name=r.get("name", "Rule"),
                match_type=r.get("match_type", "ext"),
                pattern=r.get("pattern", ""),
                target_folder=r.get("target_folder", ""),
                enabled=bool(r.get("enabled", True)),
            )
            for r in self.settings.custom_rules
        ]
        bundle_actions = {}
        if self.res:
            for b in self.res.bundles:
                bundle_actions[os.path.normcase(os.path.abspath(b.path))] = b.action
        return organizer.Options(
            dest_root=os.path.abspath(self.dest_edit.text().strip()),
            mode="copy" if self.rb_copy.isChecked() else "move",
            date_scheme=self.date_scheme.currentData(),
            duplicates=self.dup_mode.currentData(),
            junk=self.junk_mode.currentData(),
            keep_doc_folder=self.chk_docfolder.isChecked(),
            doc_by_topic=self.chk_doc_topic.isChecked(),
            music_by_artist=self.chk_artist.isChecked(),
            photo_by_camera=self.chk_camera.isChecked(),
            rename_mode=self.rename_mode.currentData(),
            only_clean=self.chk_only_clean.isChecked(),
            remove_empty_dirs=self.chk_empty.isChecked(),
            categories={c for c, cb in self.cat_checks.items() if cb.isChecked()},
            custom_rules=rules,
            bundle_actions=bundle_actions,
        )

    def build_plan(self) -> None:
        if not self.res:
            return
        if not self.dest_edit.text().strip():
            self.toast.show_message("Choose a destination folder first.", "warning")
            return
        opt = self._options()
        remove = set()
        for g in self.res.exact_groups + self.res.similar_groups:
            remove |= g.remove

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.plan = organizer.build_plan(self.res, opt, remove)
            tree_data = organizer.build_tree_preview(self.plan, opt.dest_root)
        except Exception as e:
            entry = classify_error(e, opt.dest_root, "Building organize preview")
            self._on_issue_recorded(entry)
            self.toast.show_message(f"Could not build preview: {entry.category}", "danger", 4000)
            return
        finally:
            QApplication.restoreOverrideCursor()

        self.plan_model.set_items(self.plan, self.root, opt.dest_root)
        self._filter_plan()
        self._fill_plan_tree(tree_data)

        c = Counter(i.kind for i in self.plan)
        org_size = sum(i.size for i in self.plan if i.kind in ("organize", "bundle"))
        dup_size = sum(i.size for i in self.plan if i.kind == "duplicate")
        txt = (
            f"<b>{c['organize']:,}</b> organized ({human_size(org_size)}) · "
            f"<b>{c['duplicate']:,}</b> duplicates · <b>{c['junk']:,}</b> junk"
            + (f" · <b>{c['bundle']:,}</b> intact bundles" if c["bundle"] else "")
            + f"  →  <b>{opt.dest_root}</b>"
        )
        can_apply = bool(self.plan)
        if opt.mode == "copy" and self.plan:
            free = organizer.destination_free_space(opt.dest_root, self.root)
            if free is not None and org_size > free:
                txt += f"<br><span style='color:#F87171'>Not enough free space to copy ({human_size(free)} free, needs {human_size(org_size)}).</span>"
                can_apply = False

        if not self.plan:
            self.plan_summary.setText("Everything is already tidy — no changes needed.")
            self.before_after.hide()
        else:
            self.plan_summary.setText(txt)
            # Populate Visual Before → After transformation summary
            src_folders = len({os.path.dirname(it.src) for it in self.plan})
            top_dests = sorted(tree_data["children"].items(), key=lambda kv: kv[1]["files"], reverse=True)
            dest_preview = ", ".join(f"<b>{k}</b> ({v['files']})" for k, v in top_dests[:5])
            protected_n = sum(1 for b in self.res.bundles if b.action == "protect")
            before_html = (
                f"<span style='color:#D99126; font-family:Consolas; font-size:11px'><b>BEFORE</b></span><br>"
                f"<b>{len(self.plan):,}</b> items across <b>{src_folders:,}</b> folder(s) · "
                f"{c['duplicate']:,} duplicates ({human_size(dup_size)}) · {c['junk']:,} junk"
            )
            after_html = (
                f"<span style='color:#439E72; font-family:Consolas; font-size:11px'><b>AFTER ({opt.mode.upper()})</b></span><br>"
                f"Layout: {dest_preview}"
                + (f" · <b>{protected_n}</b> project bundle(s) untouched" if protected_n else "")
            )
            self.before_after.set_summary(before_html, after_html)

        self.btn_apply.setEnabled(can_apply)
        self.sub_org_preview.set_expanded(True, animate=True)
        self._update_organize_header()

    def _filter_plan(self) -> None:
        self.plan_model.apply_filter(self.plan_search.text(), self.plan_kind.currentData() or "all")

    def _fill_plan_tree(self, tree_data: dict) -> None:
        self.plan_tree.clear()
        if not tree_data or tree_data["files"] == 0:
            return

        def add_node(node: dict, parent_item=None, depth: int = 0):
            kinds_txt = ", ".join(sorted(node["kinds"]))
            item = QTreeWidgetItem([
                node["name"],
                f"{node['files']:,}",
                human_size(node["size"]),
                kinds_txt,
            ])
            item.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            item.setTextAlignment(2, Qt.AlignRight | Qt.AlignVCenter)
            if node["name"] in (organizer.DUP_DIR, organizer.JUNK_DIR):
                item.setForeground(0, QColor("#D99126" if node["name"] == organizer.DUP_DIR else "#7A828F"))
            if parent_item is None:
                self.plan_tree.addTopLevelItem(item)
            else:
                parent_item.addChild(item)
            for child_name in sorted(node["children"], key=lambda k: node["children"][k]["size"], reverse=True):
                add_node(node["children"][child_name], item, depth + 1)
            if depth <= 1:
                item.setExpanded(True)

        add_node(tree_data)

    def apply_plan(self) -> None:
        if not self.plan:
            return
        opt = self._options()
        verb = "Copy" if opt.mode == "copy" else "Move"
        if QMessageBox.question(
            self,
            APP_NAME,
            f"{verb} {len(self.plan):,} items into:\n{opt.dest_root}?\n\n"
            "• Nothing is permanently deleted (duplicates/junk go to _Duplicates / _Junk).\n"
            "• Protected project & app bundles remain safe.\n"
            "• Full one-click Undo is recorded in _DriveTidy_logs.",
        ) != QMessageBox.Yes:
            return
        self._busy(True, "Applying organize plan…")
        self._t0 = time.monotonic()
        self._run(
            organizer.apply_plan,
            self._apply_done,
            self.plan,
            opt,
            self.root,
            watched_paths=[(self.root, True), (opt.dest_root, False)],
        )

    def _apply_done(self, r: dict) -> None:
        self._busy(False)
        self.plan = []
        self.plan_model.set_items([], "", "")
        self.plan_tree.clear()
        self.before_after.hide()
        self.btn_apply.setEnabled(False)
        msg = f"Done: {r['done']:,} items processed."
        if r.get("recoveries"):
            msg += f" (Recovered from {r['recoveries']} drive disconnect(s)!)"
        if r["cancelled"]:
            msg = f"Stopped safely after {r['done']:,} items (all logged for Undo)."
        if r["errors"]:
            msg += f" · {len(r['errors']):,} skipped — click the Issues button for fixes."
            self.toast.show_message(msg, "warning", 5500)
        else:
            self.toast.show_message(msg + " Full Undo available in History.", "success", 4200)
        self.prog_label.setText(msg.splitlines()[0] + "  Re-analyze anytime to see the updated drive.")
        self.res = None
        self._set_analyzed(False)
        self.tree.clear()
        self.refresh_history_and_quarantine()
        self._jump_to("history")

    # ---------------------------------------------------------------- Quarantine & History
    def refresh_history_and_quarantine(self) -> None:
        self.refresh_quarantine()
        self.fill_history()

    def _effective_dest(self) -> str:
        d = self.dest_edit.text().strip()
        if d:
            return d
        root = self.current_root()
        return os.path.join(root, "Organized") if root else ""

    def refresh_quarantine(self) -> None:
        dest = self._effective_dest()
        q = organizer.inspect_quarantine(dest)
        rows = q["duplicates"] + q["junk"]
        self.quar_table.setRowCount(len(rows))
        for i, item in enumerate(rows):
            b_it = QTableWidgetItem(item["bucket"])
            b_it.setData(Qt.UserRole, item["path"])
            b_it.setForeground(QColor("#D99126" if item["bucket"] == organizer.DUP_DIR else "#7A828F"))
            self.quar_table.setItem(i, 0, b_it)
            self.quar_table.setItem(i, 1, QTableWidgetItem(item["name"]))
            self.quar_table.setItem(i, 2, QTableWidgetItem(item["rel"]))
            sz = QTableWidgetItem(human_size(item["size"]))
            sz.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.quar_table.setItem(i, 3, sz)

        tot_sz = q["dup_size"] + q["junk_size"]
        if rows:
            self.quar_summary.setText(
                f"{len(q['duplicates']):,} duplicates ({human_size(q['dup_size'])}) · "
                f"{len(q['junk']):,} junk ({human_size(q['junk_size'])}) · Total reclaimable: {human_size(tot_sz)}"
            )
            self.sub_quarantine.set_badge(f"{len(rows):,} · {human_size(tot_sz)}", "warning")
        else:
            self.quar_summary.setText("Quarantine folders (_Duplicates & _Junk) are empty.")
            self.sub_quarantine.set_badge("Empty", "success")
        self.btn_q_sel.setEnabled(bool(rows))
        self.btn_q_all.setEnabled(bool(rows))

    def _quarantine_reveal(self) -> None:
        row = self.quar_table.currentRow()
        if row >= 0 and self.quar_table.item(row, 0):
            reveal(self.quar_table.item(row, 0).data(Qt.UserRole))

    def _quarantine_recycle_selected(self) -> None:
        rows = sorted({idx.row() for idx in self.quar_table.selectionModel().selectedRows()})
        paths = [self.quar_table.item(r, 0).data(Qt.UserRole) for r in rows if self.quar_table.item(r, 0)]
        if not paths:
            self.toast.show_message("Select one or more quarantined files first.", "info")
            return
        if QMessageBox.question(
            self, APP_NAME, f"Send {len(paths):,} selected file(s) to the Windows Recycle Bin?"
        ) != QMessageBox.Yes:
            return
        moved, errs = organizer.send_to_recycle_bin(paths)
        msg = f"Sent {moved:,} file(s) to the Recycle Bin."
        if errs:
            QMessageBox.warning(self, APP_NAME, msg + "\n" + "\n".join(errs))
        else:
            self.toast.show_message(msg, "success")
        self.prog_label.setText(msg)
        self.refresh_quarantine()

    def _quarantine_recycle_all(self) -> None:
        dest = self._effective_dest()
        targets = [
            p for p in (os.path.join(dest, organizer.DUP_DIR), os.path.join(dest, organizer.JUNK_DIR))
            if os.path.isdir(p)
        ]
        if not targets:
            return
        if QMessageBox.question(
            self,
            APP_NAME,
            "Send _Duplicates and _Junk folders to the Windows Recycle Bin?\n\n"
            "You can still recover them from the Recycle Bin if needed.",
        ) != QMessageBox.Yes:
            return
        moved, errs = organizer.send_to_recycle_bin(targets)
        msg = f"Quarantine moved to Recycle Bin ({moved} folder(s))."
        if errs:
            QMessageBox.warning(self, APP_NAME, msg + "\n" + "\n".join(errs))
        else:
            self.toast.show_message(msg, "success")
        self.prog_label.setText(msg)
        self.refresh_quarantine()

    def fill_history(self) -> None:
        dest = self._effective_dest()
        logs = organizer.list_logs(dest) if dest else []
        self.hist.setRowCount(len(logs))
        for i, l in enumerate(logs):
            it = QTableWidgetItem((l["created"] or "").replace("T", "  "))
            it.setData(Qt.UserRole, l["path"])
            self.hist.setItem(i, 0, it)
            self.hist.setItem(i, 1, QTableWidgetItem(l["mode"] or "move"))
            c_it = QTableWidgetItem(f"{l['count']:,}")
            c_it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.hist.setItem(i, 2, c_it)
            bk = ", ".join(f"{k}: {v:,}" for k, v in (l.get("by_kind") or {}).items())
            self.hist.setItem(i, 3, QTableWidgetItem(bk))
            e_it = QTableWidgetItem(str(l["errors"]))
            e_it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.hist.setItem(i, 4, e_it)
            status = f"Undone {l['undone']}" if l["undone"] else ("Cancelled (partial)" if l.get("cancelled") else "Applied")
            st_it = QTableWidgetItem(status)
            st_it.setForeground(QColor("#7A828F" if l["undone"] else "#439E72"))
            self.hist.setItem(i, 5, st_it)

        active_ops = sum(1 for l in logs if not l["undone"])
        self.sub_undo.set_badge(f"{len(logs)} logged", "info" if logs else "neutral")
        self.sec_history.set_subtitle(
            f"{len(logs)} operation(s) logged ({active_ops} active) · Quarantine inspector ready"
        )
        self.sec_history.set_badge(f"{active_ops} undoable" if active_ops else "Clean", "info" if active_ops else "neutral")

    def undo_selected(self) -> None:
        row = self.hist.currentRow()
        if row < 0:
            self.toast.show_message("Select an operation in the history table first.", "info")
            return
        path = self.hist.item(row, 0).data(Qt.UserRole)
        if QMessageBox.question(self, APP_NAME, "Restore every file from this operation back to its original location?") != QMessageBox.Yes:
            return
        self._busy(True, "Undoing operation…")
        self._t0 = time.monotonic()
        self._run(organizer.undo, self._undo_done, path, watched_paths=[(path, False)])

    def _undo_done(self, r) -> None:
        self._busy(False)
        msg = f"Restored {r['restored']:,} items."
        if r["errors"]:
            QMessageBox.warning(self, APP_NAME, msg + f"\n{len(r['errors'])} problems:\n" + "\n".join(r["errors"][:8]))
        else:
            self.toast.show_message(msg, "success", 3500)
        self.prog_label.setText(msg)
        self.refresh_history_and_quarantine()
        self.res = None
        self._set_analyzed(False)


def main():
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DriveTidy.App")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    ico = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "icon.ico")
    if os.path.exists(ico):
        app.setWindowIcon(QIcon(ico))
    w = MainWindow()
    w.show()
    sys.exit(app.exec())
