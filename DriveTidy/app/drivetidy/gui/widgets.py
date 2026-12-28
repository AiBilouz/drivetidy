"""Precision Storage Instrument Qt 6 widgets for DriveTidy 2.0:
- Architectural AccordionSection (monospaced index, hairline rule, unboxed glyph) & AccordionStack
- Hardware DriveTileCard, DropFolderTile & matte DropOverlay
- Unified MetricLedger cell (StatCard) & hairline DiskUsageBar
- Calibrated Instrument Dial HealthRingWidget (270° arc + degree ticks)
- Matte Architectural StorageTreemapWidget, CategoryBarsWidget & TimelineChartWidget
- Side-by-Side + Split-Wipe Curtain PhotoCompareWidget
- Restrained PresetCard, BeforeAfterBanner, Toast, CommandPalette, JobStatusBanner & Diagnostics
"""
from __future__ import annotations

import math

from PySide6.QtCore import (
    QEasingCurve, QEvent, QParallelAnimationGroup, QPointF, QPropertyAnimation,
    QRectF, QSize, Qt, QTimer, Property, Signal,
)
from PySide6.QtGui import (
    QColor, QCursor, QFont, QPainter, QPainterPath, QPen, QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QScrollArea,
    QSizePolicy, QStackedWidget, QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout,
    QWidget,
)

from ..categories import CATEGORY_COLORS
from ..resilience import ErrorEntry, log_dir
from ..scanner import FileRecord, human_size
from .icons import GlyphIcon, IconBadge, draw_icon
from .support import DriveInfo, ThumbnailManager, open_file, reveal
from .theme import get_palette


# --------------------------------------------------------------------------- rotating chevron
class ChevronIcon(QWidget):
    """Crisp hairline vector chevron that smoothly rotates 0° (collapsed) -> 90° (expanded)."""

    def __init__(self, expanded: bool = False, color: str = "#7A828F", parent=None):
        super().__init__(parent)
        self._angle = 90.0 if expanded else 0.0
        self._color = QColor(color)
        self.setFixedSize(16, 16)

    def _get_angle(self) -> float:
        return self._angle

    def _set_angle(self, val: float) -> None:
        self._angle = val
        self.update()

    angle = Property(float, _get_angle, _set_angle)

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(self.width() / 2.0, self.height() / 2.0)
        p.rotate(self._angle)
        pen = QPen(self._color, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        path = QPainterPath()
        path.moveTo(-2.2, -4.0)
        path.lineTo(2.6, 0.0)
        path.lineTo(-2.2, 4.0)
        p.drawPath(path)
        p.end()


# --------------------------------------------------------------------------- architectural accordion section
class AccordionSection(QFrame):
    """Editorial collapsible accordion section with monospaced index, unboxed vector glyph,
    quiet telemetry subtitle, and flat monospaced status tag."""

    toggled = Signal(str, bool)

    def __init__(
        self,
        section_id: str,
        title: str,
        subtitle: str = "",
        icon_name: str = "health",
        accent_color: str = "#E59A2B",
        expanded: bool = False,
        nested: bool = False,
        index_label: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.section_id = section_id
        self.nested = nested
        self._expanded = expanded
        self._accent = accent_color
        self._theme = "dark"
        self.setObjectName("subAccordionSection" if nested else "accordionSection")
        self.setProperty("expanded", expanded)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- Clickable Header
        self.header = QFrame(objectName="subAccordionHeader" if nested else "accordionHeader")
        self.header.setProperty("expanded", expanded)
        self.header.setCursor(QCursor(Qt.PointingHandCursor))
        self.header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.header.setMinimumHeight(42 if nested else 54)
        self.header.installEventFilter(self)

        hl = QHBoxLayout(self.header)
        hl.setContentsMargins(12 if nested else 14, 8 if nested else 10, 12 if nested else 14, 8 if nested else 10)
        hl.setSpacing(10)

        # Subtle 2px hairline indicator visible only when expanded
        self._accent_bar = QFrame()
        self._accent_bar.setFixedWidth(2)
        self._accent_bar.setFixedHeight(18 if nested else 24)
        self._accent_bar.setStyleSheet(self._accent_bar_style())
        hl.addWidget(self._accent_bar)

        self._chevron = ChevronIcon(expanded=expanded)
        hl.addWidget(self._chevron)

        self._idx_lbl: QLabel | None = None
        if index_label and not nested:
            self._idx_lbl = QLabel(index_label, objectName="accIndex")
            self._idx_lbl.setProperty("expanded", expanded)
            self._idx_lbl.setFixedWidth(20)
            hl.addWidget(self._idx_lbl)

        self.glyph = GlyphIcon(icon_name, color="#7A828F", size=15 if nested else 17, stroke=1.65)
        hl.addWidget(self.glyph)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        self.title_label = QLabel(title, objectName="subAccTitle" if nested else "accTitle")
        self.title_label.setMinimumWidth(0)
        self.title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        text_col.addWidget(self.title_label)
        self.subtitle_label = QLabel(subtitle, objectName="accSubtitle")
        self.subtitle_label.setMinimumWidth(0)
        self.subtitle_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.subtitle_label.setVisible(bool(subtitle))
        text_col.addWidget(self.subtitle_label)
        hl.addLayout(text_col, 1)

        self.header_actions = QHBoxLayout()
        self.header_actions.setContentsMargins(0, 0, 0, 0)
        self.header_actions.setSpacing(6)
        hl.addLayout(self.header_actions)

        self.badge = QLabel("", objectName="badge")
        self.badge.setProperty("tone", "neutral")
        self.badge.hide()
        hl.addWidget(self.badge)

        root.addWidget(self.header)

        # ---- Animated Body Wrapper
        self._body_wrap = QWidget()
        self._body_wrap.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        wrap_lay = QVBoxLayout(self._body_wrap)
        wrap_lay.setContentsMargins(0, 0, 0, 0)
        wrap_lay.setSpacing(0)

        self._body = QWidget()
        self.content_layout = QVBoxLayout(self._body)
        pad = 14 if nested else 16
        self.content_layout.setContentsMargins(pad, pad, pad, pad)
        self.content_layout.setSpacing(12)
        wrap_lay.addWidget(self._body)
        root.addWidget(self._body_wrap)

        self._anim_group = QParallelAnimationGroup(self)
        self._h_anim = QPropertyAnimation(self._body_wrap, b"maximumHeight", self)
        self._h_anim.setDuration(200)
        self._h_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._r_anim = QPropertyAnimation(self._chevron, b"angle", self)
        self._r_anim.setDuration(175)
        self._r_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim_group.addAnimation(self._h_anim)
        self._anim_group.addAnimation(self._r_anim)
        self._anim_group.finished.connect(self._on_anim_finished)

        if not expanded:
            self._body_wrap.setMaximumHeight(0)
            self._body_wrap.setVisible(False)
        else:
            self._body_wrap.setMaximumHeight(16777215)
            self._body_wrap.setVisible(True)

    def add_header_action(self, label: str, callback) -> QPushButton:
        btn = QPushButton(label.replace("&", "&&"), objectName="headerQuickBtn")
        btn.setCursor(QCursor(Qt.PointingHandCursor))
        btn.clicked.connect(callback)
        self.header_actions.addWidget(btn)
        return btn

    def _accent_bar_style(self) -> str:
        p = get_palette(self._theme)
        col = p["accent"] if self._expanded else "transparent"
        return f"background:{col}; border-radius:1px;"

    def set_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        p = get_palette(theme_name)
        self._chevron.set_color(p["text"] if self._expanded else p["muted"])
        self.glyph.set_color(p["accent"] if self._expanded else p["muted"])
        self._accent_bar.setStyleSheet(self._accent_bar_style())
        if self._idx_lbl is not None:
            self._idx_lbl.style().unpolish(self._idx_lbl)
            self._idx_lbl.style().polish(self._idx_lbl)

    def set_subtitle(self, text: str) -> None:
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))

    def set_badge(self, text: str, tone: str = "neutral") -> None:
        if not text:
            self.badge.hide()
            return
        self.badge.setText(text)
        self.badge.setProperty("tone", tone)
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)
        self.badge.show()

    def is_expanded(self) -> bool:
        return self._expanded

    def eventFilter(self, obj, ev):
        if obj is self.header and ev.type() == QEvent.MouseButtonRelease:
            if ev.button() == Qt.LeftButton:
                child = self.header.childAt(ev.position().toPoint())
                if isinstance(child, QPushButton):
                    return False
                self.toggle()
                return True
        return super().eventFilter(obj, ev)

    def toggle(self) -> None:
        self.set_expanded(not self._expanded, animate=True)

    def set_expanded(self, expanded: bool, animate: bool = True, emit: bool = True) -> None:
        if self._expanded == expanded and self._anim_group.state() == QParallelAnimationGroup.Stopped:
            return
        self._expanded = expanded
        self._refresh_header_state()

        self._anim_group.stop()
        if not animate:
            self._chevron.angle = 90.0 if expanded else 0.0
            self._body_wrap.setVisible(expanded)
            self._body_wrap.setMaximumHeight(16777215 if expanded else 0)
            self._body_wrap.updateGeometry()
            self.updateGeometry()
            if emit:
                self.toggled.emit(self.section_id, expanded)
            return

        if expanded:
            self._body_wrap.setVisible(True)
            self._body_wrap.setMaximumHeight(16777215)
            self._body.adjustSize()
            target_h = max(48, self._body.sizeHint().height())
            self._body_wrap.setMaximumHeight(0)
            self._h_anim.setStartValue(0)
            self._h_anim.setEndValue(target_h)
            self._r_anim.setStartValue(self._chevron.angle)
            self._r_anim.setEndValue(90.0)
        else:
            cur_h = self._body_wrap.height()
            self._h_anim.setStartValue(cur_h)
            self._h_anim.setEndValue(0)
            self._r_anim.setStartValue(self._chevron.angle)
            self._r_anim.setEndValue(0.0)

        self._anim_group.start()
        if emit:
            self.toggled.emit(self.section_id, expanded)

    def _on_anim_finished(self) -> None:
        if self._expanded:
            self._body_wrap.setMaximumHeight(16777215)
            self._body_wrap.setVisible(True)
        else:
            self._body_wrap.setMaximumHeight(0)
            self._body_wrap.setVisible(False)
        self._body_wrap.updateGeometry()
        self.updateGeometry()

    def _refresh_header_state(self) -> None:
        p = get_palette(self._theme)
        self.setProperty("expanded", self._expanded)
        self.header.setProperty("expanded", self._expanded)
        if self._idx_lbl is not None:
            self._idx_lbl.setProperty("expanded", self._expanded)
            self._idx_lbl.style().unpolish(self._idx_lbl)
            self._idx_lbl.style().polish(self._idx_lbl)
        self.glyph.set_color(p["accent"] if self._expanded else p["muted"])
        self._accent_bar.setStyleSheet(self._accent_bar_style())
        self._chevron.set_color(p["text"] if self._expanded else p["muted"])
        for w in (self, self.header):
            w.style().unpolish(w)
            w.style().polish(w)


# --------------------------------------------------------------------------- accordion stack
class AccordionStack(QScrollArea):
    """Smooth scrollable container managing AccordionSections with Multi-Open or Focus mode."""

    activeChanged = Signal(str)

    def __init__(self, focus_mode: bool = False, parent=None):
        super().__init__(parent)
        self.focus_mode = focus_mode
        self.sections: dict[str, AccordionSection] = {}
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self._container = QWidget(objectName="scrollContent")
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(18, 14, 18, 28)
        self._layout.setSpacing(10)
        self._layout.addStretch(1)
        self.setWidget(self._container)

        self._scroll_anim = QPropertyAnimation(self.verticalScrollBar(), b"value", self)
        self._scroll_anim.setDuration(220)
        self._scroll_anim.setEasingCurve(QEasingCurve.OutCubic)

    def add_widget(self, widget: QWidget) -> None:
        self._layout.insertWidget(self._layout.count() - 1, widget)

    def add_section(self, section: AccordionSection) -> AccordionSection:
        self.sections[section.section_id] = section
        self._layout.insertWidget(self._layout.count() - 1, section)
        section.toggled.connect(self._on_section_toggled)
        return section

    def set_focus_mode(self, enabled: bool) -> None:
        self.focus_mode = enabled
        if enabled:
            kept_one = False
            for sec in self.sections.values():
                if sec.is_expanded():
                    if not kept_one:
                        kept_one = True
                    else:
                        sec.set_expanded(False, animate=True, emit=False)

    def _on_section_toggled(self, sid: str, expanded: bool) -> None:
        if expanded:
            if self.focus_mode:
                for other_id, sec in self.sections.items():
                    if other_id != sid and sec.is_expanded():
                        sec.set_expanded(False, animate=True, emit=False)
            self.activeChanged.emit(sid)

    def open_section(self, sid: str, scroll: bool = True, exclusive: bool | None = None) -> None:
        sec = self.sections.get(sid)
        if not sec:
            return
        use_excl = self.focus_mode if exclusive is None else exclusive
        if use_excl:
            for other_id, other in self.sections.items():
                if other_id != sid and other.is_expanded():
                    other.set_expanded(False, animate=True, emit=False)
        if not sec.is_expanded():
            sec.set_expanded(True, animate=True, emit=True)
        else:
            self.activeChanged.emit(sid)
        if scroll:
            QTimer.singleShot(215, lambda: self.scroll_to_section(sid))

    def scroll_to_section(self, sid: str) -> None:
        sec = self.sections.get(sid)
        if not sec or not sec.isVisible():
            return
        y = max(0, sec.y() - 10)
        sb = self.verticalScrollBar()
        target = min(y, sb.maximum())
        self._scroll_anim.stop()
        self._scroll_anim.setStartValue(sb.value())
        self._scroll_anim.setEndValue(target)
        self._scroll_anim.start()

    def expand_all(self, animate: bool = True) -> None:
        for sec in self.sections.values():
            if sec.isVisible():
                sec.set_expanded(True, animate=animate, emit=False)

    def collapse_all(self, animate: bool = True) -> None:
        for sec in self.sections.values():
            if sec.isVisible():
                sec.set_expanded(False, animate=animate, emit=False)

    def set_theme(self, theme_name: str) -> None:
        for sec in self.sections.values():
            sec.set_theme(theme_name)


# --------------------------------------------------------------------------- Hardware Drive Cards & Drop Overlay
class DriveTileCard(QFrame):
    """Restrained hardware drive card shown on the Welcome view for 1-click scanning."""

    clicked = Signal(str)

    def __init__(self, info: DriveInfo, parent=None):
        super().__init__(parent)
        self.path = info.path
        self._is_removable = info.is_removable
        self.setObjectName("driveTile")
        self.setProperty("selected", False)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setMinimumWidth(210)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(9)
        self.glyph = GlyphIcon("usb" if info.is_removable else "drive", "#8C939F", size=19)
        top.addWidget(self.glyph)

        meta = QVBoxLayout()
        meta.setSpacing(1)
        title_txt = info.label.split("(")[0].strip()
        t_lbl = QLabel(title_txt, objectName="h2")
        t_lbl.setMinimumWidth(0)
        meta.addWidget(t_lbl)
        k_lbl = QLabel(info.kind, objectName="cardLabel")
        meta.addWidget(k_lbl)
        top.addLayout(meta, 1)

        pill = QLabel("USB" if info.is_removable else "LOCAL", objectName="badge")
        pill.setProperty("tone", "warning" if info.is_removable else "neutral")
        top.addWidget(pill, 0, Qt.AlignTop)
        lay.addLayout(top)

        self.usage_bar = DiskUsageBar()
        self.usage_bar.set_usage(info.used, info.total, info.free)
        lay.addWidget(self.usage_bar)

        self.hint_lbl = QLabel("Inspect volume →", objectName="monoMeta")
        lay.addWidget(self.hint_lbl)

    def set_theme(self, theme_name: str) -> None:
        p = get_palette(theme_name)
        self.glyph.set_color(p["accent"] if self._is_removable else p["text_sec"])
        self.usage_bar.set_theme(theme_name)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.clicked.emit(self.path)
        super().mouseReleaseEvent(ev)


class DropFolderTile(QFrame):
    """Hairline dashed drop-zone card inviting drag-and-drop or folder browse."""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("dropTile")
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setMinimumWidth(210)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(6)
        lay.setAlignment(Qt.AlignCenter)

        self.glyph = GlyphIcon("folder", "#7A828F", size=22)
        lay.addWidget(self.glyph, 0, Qt.AlignCenter)
        t = QLabel("Open Folder or Drop Here", objectName="h3")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        s = QLabel("Drag any directory onto this window\nor click to browse", objectName="cardLabel")
        s.setAlignment(Qt.AlignCenter)
        lay.addWidget(s)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(ev)


class DropOverlay(QWidget):
    """Matte charcoal drop overlay with crisp Signal Amber hairline frame."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.hide()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(11, 12, 14, 224))

        box = QRectF(self.width() * 0.18, self.height() * 0.24, self.width() * 0.64, self.height() * 0.52)
        p.setBrush(QColor(21, 24, 29, 235))
        p.setPen(QPen(QColor("#E59A2B"), 1.5, Qt.DashLine))
        p.drawRoundedRect(box, 8, 8)

        icon_r = QRectF(box.center().x() - 24, box.center().y() - 56, 48, 48)
        draw_icon(p, "folder", icon_r, QColor("#E59A2B"), stroke=1.6)

        f1 = QFont("Bahnschrift", 15)
        f1.setBold(True)
        p.setFont(f1)
        p.setPen(QColor("#F0F1F3"))
        p.drawText(QRectF(box.left(), box.center().y() + 8, box.width(), 30), Qt.AlignCenter,
                   "Drop folder or drive to inspect")

        f2 = QFont("Segoe UI", 10)
        p.setFont(f2)
        p.setPen(QColor("#7A828F"))
        p.drawText(QRectF(box.left(), box.center().y() + 40, box.width(), 22), Qt.AlignCenter,
                   "Read-only scan — nothing is modified until you apply a plan")
        p.end()


# --------------------------------------------------------------------------- Metric Ledger Cell (StatCard)
class StatCard(QFrame):
    """Clean editorial telemetry cell inside the unified MetricLedger strip."""

    clicked = Signal()

    def __init__(
        self,
        value: str,
        label: str,
        accent: str = "",
        sub: str = "",
        clickable: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("statCard")
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._clickable = clickable
        self._accent = accent
        if clickable:
            self.setCursor(QCursor(Qt.PointingHandCursor))

        col = QVBoxLayout(self)
        col.setContentsMargins(14, 11, 14, 11)
        col.setSpacing(3)

        self.lbl = QLabel(label.upper(), objectName="microLabel")
        self.lbl.setMinimumWidth(0)
        col.addWidget(self.lbl)

        self.val_lbl = QLabel(value, objectName="cardValue")
        self.val_lbl.setMinimumWidth(0)
        if accent:
            self.val_lbl.setStyleSheet(f"color:{accent};")
        col.addWidget(self.val_lbl)

        self.sub_lbl = QLabel(sub, objectName="cardLabel")
        self.sub_lbl.setMinimumWidth(0)
        self.sub_lbl.setVisible(bool(sub))
        col.addWidget(self.sub_lbl)

    def set_value(self, value: str, sub: str | None = None, highlight_color: str | None = None) -> None:
        self.val_lbl.setText(value)
        if highlight_color is not None:
            self.val_lbl.setStyleSheet(f"color:{highlight_color};" if highlight_color else "")
        if sub is not None:
            self.sub_lbl.setText(sub)
            self.sub_lbl.setVisible(bool(sub))

    def mouseReleaseEvent(self, ev):
        if self._clickable and ev.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(ev)


# --------------------------------------------------------------------------- Hairline Disk Usage Bar
class DiskUsageBar(QWidget):
    """Compact hairline storage capacity readout with tabular monospace labels."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._used = 0
        self._total = 0
        self._free = 0
        self._theme = "dark"
        self.setFixedHeight(26)
        self.setMinimumWidth(148)

    def set_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        self.update()

    def set_usage(self, used: int, total: int, free: int) -> None:
        self._used, self._total, self._free = used, total, free
        self.setVisible(total > 0)
        self.setToolTip(
            f"Used: {human_size(used)}  ·  Free: {human_size(free)}  ·  Total: {human_size(total)}"
            if total > 0 else ""
        )
        self.update()

    def paintEvent(self, _):
        if self._total <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = get_palette(self._theme)
        ratio = max(0.0, min(1.0, self._used / self._total))
        bar_col = pal["danger_fg"] if ratio >= 0.92 else (pal["accent"] if ratio >= 0.80 else pal["text_sec"])

        w = self.width()
        p.setPen(QColor(pal["muted"]))
        font = QFont("Consolas", 8)
        p.setFont(font)
        p.drawText(0, 0, w, 13, Qt.AlignLeft | Qt.AlignVCenter, f"{human_size(self._free)} free")
        p.drawText(0, 0, w, 13, Qt.AlignRight | Qt.AlignVCenter, f"{int(ratio * 100)}%")

        p.setPen(Qt.NoPen)
        p.setBrush(QColor(pal["track"]))
        p.drawRoundedRect(0, 17, w, 4, 2.0, 2.0)
        p.setBrush(QColor(bar_col))
        p.drawRoundedRect(0, 17, max(4, int(w * ratio)), 4, 2.0, 2.0)
        p.end()


# --------------------------------------------------------------------------- Precision Calibrated Instrument Dial
class HealthRingWidget(QWidget):
    """Braun-inspired calibrated 270° instrument dial with fine degree ticks + 4 hairline sub-metrics."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._score = 0
        self._display_score = 0.0
        self._grade = "—"
        self._color = "#5B84A8"
        self._subscores: dict[str, int] = {}
        self._theme = "dark"
        self.setMinimumSize(310, 148)
        self.setMaximumHeight(162)

        self._anim = QPropertyAnimation(self, b"displayScore", self)
        self._anim.setDuration(480)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_display_score(self) -> float:
        return self._display_score

    def _set_display_score(self, val: float) -> None:
        self._display_score = val
        self.update()

    displayScore = Property(float, _get_display_score, _set_display_score)

    def set_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        self.update()

    def set_health(self, score: int, grade: str, color: str, subscores: dict[str, int], animate: bool = True) -> None:
        self._score = score
        self._grade = grade
        self._color = color
        self._subscores = subscores
        self._anim.stop()
        if animate:
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(float(score))
            self._anim.start()
        else:
            self._display_score = float(score)
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = get_palette(self._theme)

        dial_sz = 128
        rx, ry = 6, (self.height() - dial_sz) // 2
        cx = rx + dial_sz / 2.0
        cy = ry + dial_sz / 2.0
        arc_rect = QRectF(rx + 8, ry + 8, dial_sz - 16, dial_sz - 16)

        # Calibrated 270° instrument ticks (from 225° clockwise to -45°)
        outer_r = (dial_sz - 16) / 2.0 - 9.0
        tick_pen = QPen(QColor(pal["border"]), 1.0)
        major_pen = QPen(QColor(pal["muted"]), 1.2)
        for i in range(25):
            deg = 225.0 - (270.0 * i / 24.0)
            rad = math.radians(deg)
            is_major = (i % 6 == 0)
            r_in = outer_r - (5.5 if is_major else 3.0)
            p.setPen(major_pen if is_major else tick_pen)
            p.drawLine(
                QPointF(cx + math.cos(rad) * r_in, cy - math.sin(rad) * r_in),
                QPointF(cx + math.cos(rad) * outer_r, cy - math.sin(rad) * outer_r),
            )

        # Background track arc (270°)
        p.setPen(QPen(QColor(pal["track"]), 6.0, Qt.SolidLine, Qt.FlatCap))
        p.setBrush(Qt.NoBrush)
        p.drawArc(arc_rect, 225 * 16, -270 * 16)

        # Value arc
        p.setPen(QPen(QColor(self._color), 6.0, Qt.SolidLine, Qt.FlatCap))
        span = int(-270 * 16 * (self._display_score / 100.0))
        p.drawArc(arc_rect, 225 * 16, span)

        # Tabular score + tracked uppercase grade
        f_val = QFont("Bahnschrift", 22)
        f_val.setBold(True)
        p.setFont(f_val)
        p.setPen(QColor(pal["text"]))
        p.drawText(QRectF(rx + 14, ry + 34, dial_sz - 28, 34), Qt.AlignCenter, f"{int(round(self._display_score))}")

        f_sub = QFont("Consolas", 8)
        f_sub.setBold(True)
        p.setFont(f_sub)
        p.setPen(QColor(self._color))
        p.drawText(QRectF(rx + 14, ry + 72, dial_sz - 28, 18), Qt.AlignCenter, self._grade.upper())

        # Right-side 4 hairline breakdown rows
        sx = rx + dial_sz + 18
        sw = max(100, self.width() - sx - 8)
        items = list(self._subscores.items())
        if items:
            row_h = 30
            top_y = max(8, (self.height() - len(items) * row_h) // 2)
            f_lbl = QFont("Segoe UI", 9)
            f_pct = QFont("Consolas", 8.5)
            for idx, (label, val) in enumerate(items):
                y = top_y + idx * row_h
                bar_col = (
                    pal["success_fg"] if val >= 85
                    else (pal["text_sec"] if val >= 68
                          else (pal["accent"] if val >= 45 else pal["danger_fg"]))
                )
                p.setFont(f_lbl)
                p.setPen(QColor(pal["text_sec"]))
                p.drawText(sx, y, sw - 42, 16, Qt.AlignLeft | Qt.AlignVCenter, label)
                p.setFont(f_pct)
                p.setPen(QColor(pal["muted"]))
                p.drawText(sx, y, sw, 16, Qt.AlignRight | Qt.AlignVCenter, f"{val}%")
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(pal["track"]))
                p.drawRoundedRect(sx, y + 19, sw, 3, 1.5, 1.5)
                p.setBrush(QColor(bar_col))
                p.drawRoundedRect(sx, y + 19, max(3, int(sw * val / 100.0)), 3, 1.5, 1.5)
        p.end()


# --------------------------------------------------------------------------- Matte Architectural Storage Treemap
class StorageTreemapWidget(QWidget):
    """Tactile matte architectural treemap using desaturated mineral tones and hairline gutters."""

    categoryClicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[tuple[str, int, int, str]] = []
        self._rects: list[tuple[QRectF, str, int, int, str]] = []
        self._hover = -1
        self._theme = "dark"
        self.setMouseTracking(True)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setMinimumHeight(210)
        self.setMaximumHeight(240)

    def set_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        self.update()

    def set_data(self, data: dict[str, tuple[int, int]]) -> None:
        rows = [(k, v[0], v[1], CATEGORY_COLORS.get(k, "#636872")) for k, v in data.items() if v[1] > 0]
        rows.sort(key=lambda r: r[2], reverse=True)
        self._items = rows
        self._hover = -1
        self._recompute()
        self.update()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._recompute()

    def _recompute(self) -> None:
        self._rects = []
        if not self._items or self.width() < 20 or self.height() < 40:
            return
        area_rect = QRectF(0, 0, self.width(), self.height() - 26)
        self._split_layout(self._items, area_rect)

    def _split_layout(self, items: list[tuple[str, int, int, str]], rect: QRectF) -> None:
        if not items or rect.width() <= 2 or rect.height() <= 2:
            return
        if len(items) == 1:
            name, cnt, sz, col = items[0]
            self._rects.append((rect, name, cnt, sz, col))
            return
        total = sum(x[2] for x in items)
        if total <= 0:
            return
        half = total / 2.0
        acc = 0
        split_idx = 1
        for i, item in enumerate(items):
            acc += item[2]
            if acc >= half:
                split_idx = max(1, i + 1)
                if split_idx == len(items):
                    split_idx = len(items) - 1
                break
        left_items = items[:split_idx]
        right_items = items[split_idx:]
        ratio = sum(x[2] for x in left_items) / total

        if rect.width() >= rect.height():
            w1 = rect.width() * ratio
            r1 = QRectF(rect.x(), rect.y(), w1, rect.height())
            r2 = QRectF(rect.x() + w1, rect.y(), rect.width() - w1, rect.height())
        else:
            h1 = rect.height() * ratio
            r1 = QRectF(rect.x(), rect.y(), rect.width(), h1)
            r2 = QRectF(rect.x(), rect.y() + h1, rect.width(), rect.height() - h1)
        self._split_layout(left_items, r1)
        self._split_layout(right_items, r2)

    def mouseMoveEvent(self, ev):
        pt = ev.position()
        hit = -1
        for i, (r, *_rest) in enumerate(self._rects):
            if r.contains(pt):
                hit = i
                break
        if hit != self._hover:
            self._hover = hit
            self.update()
        super().mouseMoveEvent(ev)

    def leaveEvent(self, ev):
        if self._hover != -1:
            self._hover = -1
            self.update()
        super().leaveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton and 0 <= self._hover < len(self._rects):
            self.categoryClicked.emit(self._rects[self._hover][1])
        super().mouseReleaseEvent(ev)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = get_palette(self._theme)
        if not self._rects:
            p.setPen(QColor(pal["muted"]))
            p.drawText(self.rect(), Qt.AlignCenter, "Analyze a drive to map storage allocation")
            p.end()
            return

        total_sz = max(1, sum(x[2] for x in self._items))
        f_title = QFont("Bahnschrift", 9.5)
        f_title.setBold(True)
        f_meta = QFont("Consolas", 8)

        for i, (raw_r, name, cnt, sz, col_hex) in enumerate(self._rects):
            r = raw_r.adjusted(1.5, 1.5, -1.5, -1.5)
            if r.width() < 4 or r.height() < 4:
                continue
            is_h = i == self._hover
            fill = QColor(col_hex)
            if self._theme == "dark":
                fill = fill.lighter(112) if is_h else fill.darker(118)
            else:
                fill = fill.darker(108) if is_h else fill

            p.setBrush(fill)
            border_c = QColor(pal["accent"]) if is_h else QColor(pal["card"])
            p.setPen(QPen(border_c, 1.5 if is_h else 1.0))
            p.drawRoundedRect(r, 3.0, 3.0)

            pct = sz * 100.0 / total_sz
            if r.width() >= 76 and r.height() >= 38:
                p.setPen(QColor("#F7F7F5"))
                p.setFont(f_title)
                p.drawText(r.adjusted(9, 7, -8, -8), Qt.AlignLeft | Qt.AlignTop, name)
                if r.height() >= 54:
                    p.setFont(f_meta)
                    p.setPen(QColor(247, 247, 245, 220))
                    p.drawText(
                        r.adjusted(9, 25, -8, -6), Qt.AlignLeft | Qt.AlignTop,
                        f"{human_size(sz)} · {pct:.0f}%",
                    )
                if r.height() >= 74 and r.width() >= 115:
                    p.setPen(QColor(247, 247, 245, 175))
                    p.drawText(r.adjusted(9, 41, -8, -6), Qt.AlignLeft | Qt.AlignTop, f"{cnt:,} files")
            elif r.width() >= 40 and r.height() >= 24:
                p.setPen(QColor("#F7F7F5"))
                p.setFont(f_meta)
                p.drawText(r.adjusted(3, 2, -3, -2), Qt.AlignCenter, f"{pct:.0f}%")

        # Crisp monospaced footer telemetry readout
        cap_y = self.height() - 20
        p.setFont(f_meta)
        if 0 <= self._hover < len(self._rects):
            _r, name, cnt, sz, col_hex = self._rects[self._hover]
            pct = sz * 100.0 / total_sz
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(col_hex))
            p.drawRoundedRect(2, cap_y + 4, 8, 8, 1.5, 1.5)
            p.setPen(QColor(pal["text"]))
            p.drawText(16, cap_y, self.width() - 20, 16, Qt.AlignVCenter,
                       f"{name.upper()}  —  {human_size(sz)} ({pct:.1f}%)  ·  {cnt:,} files  ·  Click to inspect")
        else:
            p.setPen(QColor(pal["muted"]))
            p.drawText(2, cap_y, self.width() - 4, 16, Qt.AlignVCenter,
                       "Hover a block for telemetry · Click any category to open in File Explorer")
        p.end()


# --------------------------------------------------------------------------- Interactive Category Bars
class CategoryBarsWidget(QWidget):
    """Clickable horizontal category breakdown bars with tabular monospaced metrics."""

    categoryClicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[tuple[str, int, int]] = []
        self._hover = -1
        self._theme = "dark"
        self.setMouseTracking(True)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setMinimumHeight(60)

    def set_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        self.update()

    def set_data(self, data: dict[str, tuple[int, int]]) -> None:
        self.rows = [(k, v[0], v[1]) for k, v in data.items()]
        self._hover = -1
        self.setMinimumHeight(max(60, 28 * len(self.rows) + 8))
        self.update()

    def _row_at(self, y: int) -> int:
        idx = (y - 4) // 28
        return idx if 0 <= idx < len(self.rows) else -1

    def mouseMoveEvent(self, ev):
        r = self._row_at(int(ev.position().y()))
        if r != self._hover:
            self._hover = r
            self.update()
        super().mouseMoveEvent(ev)

    def leaveEvent(self, ev):
        if self._hover != -1:
            self._hover = -1
            self.update()
        super().leaveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            r = self._row_at(int(ev.position().y()))
            if r >= 0:
                self.categoryClicked.emit(self.rows[r][0])
        super().mouseReleaseEvent(ev)

    def paintEvent(self, _):
        if not self.rows:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = get_palette(self._theme)
        max_sz = max(1, max(r[2] for r in self.rows))
        total_sz = max(1, sum(r[2] for r in self.rows))
        w = self.width()
        name_w, meta_w = 148, 215
        bar_w = max(60, w - name_w - meta_w - 24)
        f_name = QFont("Segoe UI", 9)
        f_num = QFont("Consolas", 8.5)

        for i, (name, count, size) in enumerate(self.rows):
            y = 4 + i * 28
            if i == self._hover:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(pal["card_hover"]))
                p.drawRoundedRect(0, y, w, 24, 3, 3)
            col = QColor(CATEGORY_COLORS.get(name, "#636872"))
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(8, y + 8, 8, 8, 1.5, 1.5)
            p.setFont(f_name)
            p.setPen(QColor(pal["text"]))
            p.drawText(24, y, name_w - 26, 24, Qt.AlignVCenter, name)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(pal["track"]))
            p.drawRoundedRect(name_w, y + 9, bar_w, 6, 2, 2)
            p.setBrush(col)
            p.drawRoundedRect(name_w, y + 9, max(4, int(bar_w * size / max_sz)), 6, 2, 2)
            pct = size * 100.0 / total_sz
            p.setFont(f_num)
            p.setPen(QColor(pal["muted"]))
            p.drawText(
                name_w + bar_w + 12, y, meta_w, 24, Qt.AlignVCenter | Qt.AlignRight,
                f"{human_size(size)}  ({pct:>2.0f}%)  ·  {count:,}",
            )
        p.end()


# --------------------------------------------------------------------------- Year Timeline Chart
class TimelineChartWidget(QWidget):
    """Architectural year-by-year file distribution histogram with hairline baseline."""

    yearClicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._data: list[tuple[int, int, int]] = []
        self._hover = -1
        self._theme = "dark"
        self.setMouseTracking(True)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setMinimumHeight(128)
        self.setMaximumHeight(150)

    def set_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        self.update()

    def set_data(self, timeline: list[tuple[int, int, int]]) -> None:
        self._data = timeline[-14:] if len(timeline) > 14 else list(timeline)
        self._hover = -1
        self.update()

    def _bar_rect(self, idx: int) -> QRectF:
        n = max(1, len(self._data))
        pad_x = 12
        avail_w = max(40, self.width() - pad_x * 2)
        slot_w = avail_w / n
        bw = max(10.0, min(32.0, slot_w * 0.56))
        x = pad_x + idx * slot_w + (slot_w - bw) / 2.0
        return QRectF(x, 22, bw, max(20, self.height() - 46))

    def mouseMoveEvent(self, ev):
        hit = -1
        px = ev.position().x()
        for i in range(len(self._data)):
            r = self._bar_rect(i)
            if r.left() - 6 <= px <= r.right() + 6:
                hit = i
                break
        if hit != self._hover:
            self._hover = hit
            if hit >= 0:
                y, cnt, sz = self._data[hit]
                self.setToolTip(f"{y}: {cnt:,} files · {human_size(sz)}  (click to filter)")
            else:
                self.setToolTip("")
            self.update()
        super().mouseMoveEvent(ev)

    def leaveEvent(self, ev):
        self._hover = -1
        self.update()
        super().leaveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton and self._hover >= 0:
            self.yearClicked.emit(self._data[self._hover][0])
        super().mouseReleaseEvent(ev)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = get_palette(self._theme)
        if not self._data:
            p.setPen(QColor(pal["muted"]))
            p.drawText(self.rect(), Qt.AlignCenter, "No dated files found.")
            p.end()
            return

        max_c = max(1, max(d[1] for d in self._data))
        base_y = self.height() - 24
        p.setPen(QPen(QColor(pal["border_subtle"]), 1.0))
        p.drawLine(8, base_y, self.width() - 8, base_y)

        font = QFont("Consolas", 8)
        p.setFont(font)

        for i, (yr, cnt, _sz) in enumerate(self._data):
            slot = self._bar_rect(i)
            h = max(4.0, slot.height() * (cnt / max_c))
            bar = QRectF(slot.x(), slot.bottom() - h, slot.width(), h)

            is_peak = (cnt == max_c)
            if i == self._hover:
                col = QColor(pal["accent_hover"])
            elif is_peak:
                col = QColor(pal["accent"])
            else:
                col = QColor(pal["bar_muted"])

            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(bar, 2, 2)

            if i == self._hover or len(self._data) <= 10:
                p.setPen(QColor(pal["text"] if (i == self._hover or is_peak) else pal["muted"]))
                p.drawText(QRectF(slot.x() - 10, bar.top() - 16, slot.width() + 20, 14), Qt.AlignCenter, f"{cnt:,}")

            p.setPen(QColor(pal["text"] if i == self._hover else pal["muted"]))
            p.drawText(QRectF(slot.x() - 10, slot.bottom() + 4, slot.width() + 20, 16), Qt.AlignCenter, str(yr))
        p.end()


# --------------------------------------------------------------------------- Interactive Split-Wipe Image Compare
class SplitImageCompare(QWidget):
    """Studio-grade split-curtain wipe comparison widget between Kept and Candidate photos."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._left: QPixmap | None = None
        self._right: QPixmap | None = None
        self._left_lbl = "KEPT"
        self._right_lbl = "CANDIDATE"
        self._pos = 0.50
        self._dragging = False
        self.setMinimumSize(300, 225)
        self.setMaximumHeight(270)
        self.setCursor(QCursor(Qt.SplitHCursor))

    def set_pixmaps(self, left: QPixmap | None, right: QPixmap | None,
                    left_lbl: str = "KEPT", right_lbl: str = "CANDIDATE") -> None:
        self._left = left
        self._right = right
        self._left_lbl = left_lbl
        self._right_lbl = right_lbl
        self.update()

    def _update_pos(self, x: float) -> None:
        if self.width() > 20:
            self._pos = max(0.06, min(0.94, x / self.width()))
            self.update()

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._dragging = True
            self._update_pos(ev.position().x())
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if self._dragging:
            self._update_pos(ev.position().x())
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        self._dragging = False
        super().mouseReleaseEvent(ev)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

        clip_path = QPainterPath()
        clip_path.addRoundedRect(r, 4, 4)
        p.setClipPath(clip_path)
        p.fillRect(r, QColor("#0D0F12"))

        if (not self._left or self._left.isNull()) and (not self._right or self._right.isNull()):
            p.setPen(QColor("#7A828F"))
            p.drawText(r, Qt.AlignCenter, "Select a photo group with 2+ images to use Split-Wipe compare")
            p.end()
            return

        ref = self._left if (self._left and not self._left.isNull()) else self._right
        scaled_sz = ref.size().scaled(int(r.width()), int(r.height()), Qt.KeepAspectRatio)
        img_rect = QRectF(
            r.center().x() - scaled_sz.width() / 2.0,
            r.center().y() - scaled_sz.height() / 2.0,
            scaled_sz.width(),
            scaled_sz.height(),
        )
        split_x = r.left() + r.width() * self._pos

        if self._right and not self._right.isNull():
            p.drawPixmap(img_rect.toRect(), self._right)

        if self._left and not self._left.isNull():
            p.save()
            p.setClipRect(QRectF(r.left(), r.top(), split_x - r.left(), r.height()), Qt.IntersectClip)
            p.drawPixmap(img_rect.toRect(), self._left)
            p.restore()

        # Crisp 1.5px divider + tactile matte graphite & amber dial handle
        p.setPen(QPen(QColor("#F0F1F3"), 1.5))
        p.drawLine(QPointF(split_x, r.top()), QPointF(split_x, r.bottom()))

        cy = r.center().y()
        handle = QRectF(split_x - 13, cy - 13, 26, 26)
        p.setBrush(QColor("#15181D"))
        p.setPen(QPen(QColor("#E59A2B"), 1.8))
        p.drawEllipse(handle)

        p.setPen(QPen(QColor("#F0F1F3"), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawLine(QPointF(split_x - 3.5, cy - 3.2), QPointF(split_x - 6.5, cy))
        p.drawLine(QPointF(split_x - 6.5, cy), QPointF(split_x - 3.5, cy + 3.2))
        p.drawLine(QPointF(split_x + 3.5, cy - 3.2), QPointF(split_x + 6.5, cy))
        p.drawLine(QPointF(split_x + 6.5, cy), QPointF(split_x + 3.5, cy + 3.2))

        # Crisp technical corner readouts
        f = QFont("Consolas", 8)
        f.setBold(True)
        p.setFont(f)
        for text, align_left, color in ((self._left_lbl, True, "#53BF8D"), (self._right_lbl, False, "#E59A2B")):
            tw = p.fontMetrics().horizontalAdvance(text) + 16
            bx = r.left() + 8 if align_left else r.right() - tw - 8
            pill = QRectF(bx, r.top() + 8, tw, 20)
            p.setPen(QPen(QColor(38, 42, 50, 220), 1.0))
            p.setBrush(QColor(11, 12, 14, 215))
            p.drawRoundedRect(pill, 3, 3)
            p.setPen(QColor(color))
            p.drawText(pill, Qt.AlignCenter, text)

        p.end()


# --------------------------------------------------------------------------- Photo Compare Widget
class PhotoCompareWidget(QFrame):
    """Visual comparison pane supporting both Side-by-Side cards and Split-Wipe Curtain slider."""

    promoteKeepRequested = Signal(str)

    def __init__(self, thumbs: ThumbnailManager, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._thumbs = thumbs
        self._thumbs.loaded.connect(self._on_thumb_loaded)
        self._keep_rec: FileRecord | None = None
        self._cand_rec: FileRecord | None = None
        self._keep_pm: QPixmap | None = None
        self._cand_pm: QPixmap | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(6)
        self.hdr_title = QLabel("Visual Compare", objectName="h2")
        head.addWidget(self.hdr_title)
        head.addStretch(1)

        self.btn_side = QPushButton("Side-by-Side")
        self.btn_side.setProperty("chip", True)
        self.btn_side.setCheckable(True)
        self.btn_side.setChecked(True)
        self.btn_side.clicked.connect(lambda: self._set_mode(0))

        self.btn_wipe = QPushButton("Split Wipe")
        self.btn_wipe.setProperty("chip", True)
        self.btn_wipe.setCheckable(True)
        self.btn_wipe.clicked.connect(lambda: self._set_mode(1))

        head.addWidget(self.btn_side)
        head.addWidget(self.btn_wipe)

        self.sim_badge = QLabel("", objectName="badge")
        self.sim_badge.setProperty("tone", "info")
        self.sim_badge.hide()
        head.addWidget(self.sim_badge)
        lay.addLayout(head)

        self._view_stack = QStackedWidget()

        p0 = QWidget()
        cols = QHBoxLayout(p0)
        cols.setContentsMargins(0, 0, 0, 0)
        cols.setSpacing(8)
        self._left_box, self._left_tag, self._left_img, self._left_meta = self._make_pane("KEPT COPY")
        self._right_box, self._right_tag, self._right_img, self._right_meta = self._make_pane("CANDIDATE")
        cols.addWidget(self._left_box, 1)
        cols.addWidget(self._right_box, 1)
        self._view_stack.addWidget(p0)

        p1 = QWidget()
        p1l = QVBoxLayout(p1)
        p1l.setContentsMargins(0, 0, 0, 0)
        p1l.setSpacing(8)
        self.split_widget = SplitImageCompare()
        p1l.addWidget(self.split_widget, 1)
        self.wipe_meta = QLabel("Drag the center divider left or right to inspect sharpness and detail.", objectName="muted")
        self.wipe_meta.setWordWrap(True)
        self.wipe_meta.setTextFormat(Qt.RichText)
        p1l.addWidget(self.wipe_meta)
        self._view_stack.addWidget(p1)

        lay.addWidget(self._view_stack, 1)

        act = QHBoxLayout()
        act.setSpacing(6)
        self.btn_promote = QPushButton("Keep selected instead")
        self.btn_promote.clicked.connect(self._promote)
        self.btn_promote.setEnabled(False)
        self.btn_reveal = QPushButton("Show in folder")
        self.btn_reveal.clicked.connect(self._reveal_active)
        self.btn_reveal.setEnabled(False)
        self.btn_open = QPushButton("Open")
        self.btn_open.clicked.connect(self._open_active)
        self.btn_open.setEnabled(False)
        act.addWidget(self.btn_promote)
        act.addStretch(1)
        act.addWidget(self.btn_open)
        act.addWidget(self.btn_reveal)
        lay.addLayout(act)

        self.clear()

    def _set_mode(self, idx: int) -> None:
        self.btn_side.setChecked(idx == 0)
        self.btn_wipe.setChecked(idx == 1)
        self._view_stack.setCurrentIndex(idx)
        if idx == 1:
            self._sync_wipe()

    def _make_pane(self, title: str):
        box = QFrame(objectName="comparePane")
        box.setMinimumWidth(0)
        v = QVBoxLayout(box)
        v.setContentsMargins(10, 9, 10, 9)
        v.setSpacing(6)
        tag = QLabel(title, objectName="microLabel")
        tag.setMinimumWidth(0)
        v.addWidget(tag)
        img = QLabel("Select a file to preview")
        img.setAlignment(Qt.AlignCenter)
        img.setMinimumSize(130, 155)
        img.setMaximumHeight(225)
        img.setStyleSheet("color:#7A828F;")
        v.addWidget(img, 1)
        meta = QLabel("", objectName="muted")
        meta.setMinimumWidth(0)
        meta.setWordWrap(True)
        meta.setTextFormat(Qt.RichText)
        v.addWidget(meta)
        return box, tag, img, meta

    def clear(self) -> None:
        self._keep_rec = None
        self._cand_rec = None
        self._keep_pm = None
        self._cand_pm = None
        self.sim_badge.hide()
        self._left_tag.setText("KEPT COPY")
        self._left_img.setPixmap(QPixmap())
        self._left_img.setText("Select a duplicate group or file")
        self._left_meta.setText("")
        self._right_box.hide()
        self.split_widget.set_pixmaps(None, None)
        self.btn_promote.setEnabled(False)
        self.btn_reveal.setEnabled(False)
        self.btn_open.setEnabled(False)

    def show_comparison(self, keep: FileRecord, selected: FileRecord, sim_pct: int, is_exact: bool) -> None:
        self._keep_rec = keep
        self._cand_rec = selected
        self._keep_pm = None
        self._cand_pm = None

        self.sim_badge.setText("100% EXACT" if is_exact else f"{sim_pct}% MATCH")
        self.sim_badge.setProperty("tone", "warning" if is_exact else "info")
        self.sim_badge.style().unpolish(self.sim_badge)
        self.sim_badge.style().polish(self.sim_badge)
        self.sim_badge.show()

        self.btn_reveal.setEnabled(True)
        self.btn_open.setEnabled(True)

        same = keep.path == selected.path
        self._right_box.setVisible(not same)
        self.btn_promote.setEnabled(not same)
        can_wipe = (not same) and keep.category == "Photos" and selected.category == "Photos"
        self.btn_wipe.setEnabled(can_wipe)
        if not can_wipe and self._view_stack.currentIndex() == 1:
            self._set_mode(0)

        self._keep_pm = self._fill_pane(self._left_tag, self._left_img, self._left_meta, keep, "KEPT (BEST)", None)
        if not same:
            self._cand_pm = self._fill_pane(self._right_tag, self._right_img, self._right_meta, selected, "CANDIDATE", keep)
        self._sync_wipe()

    def _sync_wipe(self) -> None:
        if not self._keep_rec or not self._cand_rec:
            return
        k_lbl = f"KEPT · {self._keep_rec.sharpness:.0f} SHARP" if self._keep_rec.sharpness is not None else "KEPT"
        c_lbl = f"CANDIDATE · {self._cand_rec.sharpness:.0f} SHARP" if self._cand_rec.sharpness is not None else "CANDIDATE"
        self.split_widget.set_pixmaps(self._keep_pm, self._cand_pm, k_lbl, c_lbl)
        self.wipe_meta.setText(
            f"<b>Left:</b> {self._keep_rec.name} ({human_size(self._keep_rec.size)}, {self._keep_rec.resolution})  ·  "
            f"<b>Right:</b> {self._cand_rec.name} ({human_size(self._cand_rec.size)}, {self._cand_rec.resolution})"
        )

    def _fill_pane(self, tag: QLabel, img_lbl: QLabel, meta_lbl: QLabel, rec: FileRecord, label: str, compare_to: FileRecord | None):
        tag.setText(label)
        pm = None
        if rec.category == "Photos":
            pm = self._thumbs.request(rec.path, QSize(340, 260))
            if pm is not None and not pm.isNull():
                img_lbl.setPixmap(pm.scaled(215, 200, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                img_lbl.setText("")
            else:
                img_lbl.setPixmap(QPixmap())
                img_lbl.setText("Loading preview…")
        else:
            img_lbl.setPixmap(QPixmap())
            img_lbl.setText(f"{rec.category}\n.{rec.ext.upper() or 'FILE'}")

        size_str = human_size(rec.size)
        if compare_to is not None:
            diff = rec.size - compare_to.size
            if diff != 0:
                sign = "+" if diff > 0 else "−"
                size_str += f" ({sign}{human_size(abs(diff))})"

        lines = [
            f"<b>{rec.name}</b>",
            f"{rec.folder or '(root)'}",
            f"{size_str}" + (f" · {rec.resolution}" if rec.resolution else ""),
            f"Date: {rec.best_date:%Y-%m-%d %H:%M} ({rec.date_source})",
        ]
        if rec.sharpness is not None:
            sharp_note = " <span style='color:#E59A2B'>(blurry)</span>" if rec.is_blurry else ""
            if compare_to is not None and compare_to.sharpness is not None:
                ds = rec.sharpness - compare_to.sharpness
                delta = f" ({'+' if ds >= 0 else ''}{ds:.0f})"
            else:
                delta = ""
            lines.append(f"Sharpness: <b>{rec.sharpness:.0f}/100</b>{delta}{sharp_note}")
        if rec.camera:
            lines.append(f"Camera: {rec.camera}")
        if rec.gps_coords:
            lines.append(f"GPS: {rec.gps_text}")
        elif rec.has_gps:
            lines.append("GPS: embedded")
        meta_lbl.setText("<br>".join(lines))
        return pm

    def _on_thumb_loaded(self, path: str, pm: QPixmap) -> None:
        if self._keep_rec and self._keep_rec.path == path:
            self._keep_pm = pm
            if not pm.isNull():
                self._left_img.setPixmap(pm.scaled(215, 200, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                self._left_img.setText("")
            else:
                self._left_img.setText("(no preview)")
            self._sync_wipe()
        if self._cand_rec and self._cand_rec.path == path and self._keep_rec and self._cand_rec.path != self._keep_rec.path:
            self._cand_pm = pm
            if not pm.isNull():
                self._right_img.setPixmap(pm.scaled(215, 200, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                self._right_img.setText("")
            else:
                self._right_img.setText("(no preview)")
            self._sync_wipe()

    def _promote(self) -> None:
        if self._cand_rec:
            self.promoteKeepRequested.emit(self._cand_rec.path)

    def _reveal_active(self) -> None:
        rec = self._cand_rec or self._keep_rec
        if rec:
            reveal(rec.path)

    def _open_active(self) -> None:
        rec = self._cand_rec or self._keep_rec
        if rec:
            open_file(rec.path)


# --------------------------------------------------------------------------- Architectural Preset Card & Diff Summary
class PresetCard(QFrame):
    """Restrained clickable Organize Preset tile with unboxed glyph & amber active indicator."""

    clicked = Signal(str)

    def __init__(self, key: str, title: str, desc: str, icon_name: str, accent: str = "", parent=None):
        super().__init__(parent)
        self.key = key
        self._selected = False
        self._theme = "dark"
        self.setObjectName("presetCard")
        self.setProperty("selected", False)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(7)
        self.glyph = GlyphIcon(icon_name, "#7A828F", size=16)
        top.addWidget(self.glyph)
        t_lbl = QLabel(title, objectName="h3")
        t_lbl.setWordWrap(True)
        t_lbl.setMinimumWidth(0)
        top.addWidget(t_lbl, 1)
        self._dot = QFrame()
        self._dot.setFixedSize(6, 6)
        self._dot.setStyleSheet("background:transparent; border-radius:3px;")
        top.addWidget(self._dot, 0, Qt.AlignTop)
        lay.addLayout(top)

        d_lbl = QLabel(desc, objectName="cardLabel")
        d_lbl.setWordWrap(True)
        d_lbl.setMinimumWidth(0)
        lay.addWidget(d_lbl)

    def set_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        self._sync_colors()

    def _sync_colors(self) -> None:
        p = get_palette(self._theme)
        self.glyph.set_color(p["accent"] if self._selected else p["muted"])
        self._dot.setStyleSheet(
            f"background:{p['accent']}; border-radius:3px;" if self._selected else "background:transparent;"
        )

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.setProperty("selected", selected)
        self._sync_colors()
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.clicked.emit(self.key)
        super().mouseReleaseEvent(ev)


class BeforeAfterBanner(QFrame):
    """Architectural two-column Before → After plan summary strip."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("smartBanner")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(14)

        self.before_lbl = QLabel("", objectName="muted")
        self.before_lbl.setWordWrap(True)
        self.before_lbl.setTextFormat(Qt.RichText)
        lay.addWidget(self.before_lbl, 1)

        sep = QFrame(objectName="ledgerSep")
        sep.setFixedWidth(1)
        lay.addWidget(sep)

        self.after_lbl = QLabel("", objectName="muted")
        self.after_lbl.setWordWrap(True)
        self.after_lbl.setTextFormat(Qt.RichText)
        lay.addWidget(self.after_lbl, 1)
        self.hide()

    def set_summary(self, before_html: str, after_html: str) -> None:
        self.before_lbl.setText(before_html)
        self.after_lbl.setText(after_html)
        self.show()


# --------------------------------------------------------------------------- Floating Toast Notification
class ToastNotification(QFrame):
    """Non-blocking matte floating toast anchored at bottom-center."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("toastBanner")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(13, 8, 15, 8)
        lay.setSpacing(9)

        self._dot = QFrame()
        self._dot.setFixedSize(7, 7)
        self._dot.setStyleSheet("background:#E59A2B; border-radius:3.5px;")
        lay.addWidget(self._dot)

        self._label = QLabel("", objectName="toastText")
        lay.addWidget(self._label)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text: str, tone: str = "info", duration_ms: int = 3200) -> None:
        colors = {"info": "#8EA5BC", "success": "#4DB886", "warning": "#E59A2B", "danger": "#DC5A5A"}
        self._dot.setStyleSheet(f"background:{colors.get(tone, '#8EA5BC')}; border-radius:3.5px;")
        self._label.setText(text)
        self.adjustSize()
        self.reposition()
        self.raise_()
        self.show()
        self._timer.start(duration_ms)

    def reposition(self) -> None:
        p = self.parentWidget()
        if not p:
            return
        w = min(p.width() - 40, max(240, self.sizeHint().width() + 12))
        h = self.sizeHint().height()
        self.setGeometry((p.width() - w) // 2, p.height() - h - 20, w, h)


# --------------------------------------------------------------------------- Command Palette (Ctrl+K)
class CommandPaletteDialog(QDialog):
    """Instant Ctrl+K command & live SQLite FTS5 file launcher."""

    def __init__(self, actions: list[tuple[str, str, object]], parent=None, file_search_fn=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName("commandPalette")
        self.setFixedSize(580, 410)
        self._all_actions = actions
        self._file_search_fn = file_search_fn
        self._filtered: list[tuple[str, str, object]] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 10)
        lay.setSpacing(8)

        self.search = QLineEdit(objectName="paletteInput")
        self.search.setPlaceholderText("Jump to action, preset, or search any file (ext:pdf, >50mb, invoice)…")
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._run_selected)
        lay.addWidget(self.search)

        self.list = QListWidget(objectName="paletteList")
        self.list.setMaximumHeight(320)
        self.list.itemActivated.connect(lambda _: self._run_selected())
        lay.addWidget(self.list)

        self.hint_lbl = QLabel("↑ ↓ Navigate   ·   Enter Execute   ·   Esc Close", objectName="monoMeta")
        self.hint_lbl.setAlignment(Qt.AlignRight)
        lay.addWidget(self.hint_lbl)

        self._filter("")
        self.search.setFocus()

    def _filter(self, query: str) -> None:
        q = query.strip().lower()
        self.list.clear()
        self._filtered = []
        for title, sub, cb in self._all_actions:
            if not q or q in title.lower() or q in sub.lower():
                self._filtered.append((title, sub, cb))
                txt = f"{title}   —   {sub}" if sub else title
                self.list.addItem(QListWidgetItem(txt))
                if len(self._filtered) >= 14:
                    break

        if q and self._file_search_fn is not None:
            try:
                file_hits, elapsed_ms = self._file_search_fn(query, 12)
                for title, sub, cb in file_hits:
                    self._filtered.append((title, sub, cb))
                    self.list.addItem(QListWidgetItem(f"{title}   —   {sub}"))
                self.hint_lbl.setText(
                    f"FTS5: {len(file_hits)} match(es) in {elapsed_ms:.1f} ms   ·   ↑ ↓ Navigate   ·   Enter Execute"
                )
            except Exception:
                pass
        else:
            self.hint_lbl.setText("↑ ↓ Navigate   ·   Enter Execute   ·   Esc Close")

        if self.list.count() > 0:
            self.list.setCurrentRow(0)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Down:
            if self.list.count() > 0:
                self.list.setCurrentRow(min(self.list.count() - 1, self.list.currentRow() + 1))
            return
        if ev.key() == Qt.Key_Up:
            if self.list.count() > 0:
                self.list.setCurrentRow(max(0, self.list.currentRow() - 1))
            return
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._run_selected()
            return
        super().keyPressEvent(ev)

    def _run_selected(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self._filtered):
            cb = self._filtered[row][2]
            self.accept()
            if callable(cb):
                cb()


# --------------------------------------------------------------------------- Job Status / Disconnect Recovery Banner
class JobStatusBanner(QFrame):
    """High-visibility contextual strip shown when paused, disconnected, reconnecting, or disk full."""

    resumeRequested = Signal()
    cancelRequested = Signal()
    autoResumeToggled = Signal(bool)

    def __init__(self, auto_resume: bool = True, parent=None):
        super().__init__(parent)
        self.setObjectName("jobBanner")
        self.setProperty("state", "paused")
        self._state = "running"

        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 10, 18, 10)
        lay.setSpacing(12)

        self.icon_badge = IconBadge("pause", "#E59A2B", size=30)
        self.icon_badge.set_active(True)
        lay.addWidget(self.icon_badge)

        txt = QVBoxLayout()
        txt.setSpacing(1)
        self.title_lbl = QLabel("Job Paused", objectName="h2")
        self.detail_lbl = QLabel("", objectName="muted")
        self.detail_lbl.setWordWrap(True)
        txt.addWidget(self.title_lbl)
        txt.addWidget(self.detail_lbl)
        lay.addLayout(txt, 1)

        self.chk_auto = QCheckBox("Auto-resume on reconnect")
        self.chk_auto.setChecked(auto_resume)
        self.chk_auto.toggled.connect(self.autoResumeToggled.emit)
        lay.addWidget(self.chk_auto)

        self.btn_resume = QPushButton("Resume", objectName="primary")
        self.btn_resume.clicked.connect(self.resumeRequested.emit)
        lay.addWidget(self.btn_resume)

        self.btn_cancel = QPushButton("Stop safely", objectName="danger")
        self.btn_cancel.clicked.connect(self.cancelRequested.emit)
        lay.addWidget(self.btn_cancel)

        self.hide()

    def set_state(self, state: str, detail: str = "") -> None:
        self._state = state
        if state in ("running", "cancelled", "idle"):
            self.hide()
            return
        self.setProperty("state", state)
        if state == "disconnected":
            self.icon_badge.set_icon("unplug", "#E59A2B")
            self.title_lbl.setText("Drive Disconnected — Job Paused Safely")
            self.detail_lbl.setText(
                (detail + "  ·  " if detail else "")
                + "Completed work is saved. Reconnect the drive to continue from this exact file."
            )
            self.chk_auto.show()
            self.btn_resume.setText("Check && Resume")
            self.btn_resume.setEnabled(True)
        elif state == "reconnecting":
            self.icon_badge.set_icon("shield", "#4DB886")
            self.title_lbl.setText("Drive Reconnected — Resuming Automatically…")
            self.detail_lbl.setText(detail or "Verifying connection and continuing from the exact interruption point.")
            self.chk_auto.show()
            self.btn_resume.setText("Resuming…")
            self.btn_resume.setEnabled(False)
        elif state == "disk_full":
            self.icon_badge.set_icon("alert", "#DC5A5A")
            self.title_lbl.setText("Destination Drive Full — Job Paused Safely")
            self.detail_lbl.setText(
                (detail + "  ·  " if detail else "")
                + "Free up space on the target drive and resume, or stop safely with processed files logged."
            )
            self.chk_auto.hide()
            self.btn_resume.setText("Resume")
            self.btn_resume.setEnabled(True)
        else:
            self.icon_badge.set_icon("pause", "#E59A2B")
            self.title_lbl.setText("Job Paused")
            self.detail_lbl.setText(
                detail or "Progress is safely preserved and logged. Click Resume anytime to continue."
            )
            self.chk_auto.hide()
            self.btn_resume.setText("Resume")
            self.btn_resume.setEnabled(True)

        self.style().unpolish(self)
        self.style().polish(self)
        self.show()


# --------------------------------------------------------------------------- Diagnostics & Issue Center Dialog
class DiagnosticsDialog(QDialog):
    """Issue & Exception Center grouping I/O errors with plain-English fixes."""

    cleared = Signal()

    def __init__(self, entries: list[ErrorEntry], parent=None):
        super().__init__(parent)
        self.setObjectName("diagDialog")
        self.setWindowTitle("DriveTidy — Diagnostics & Issue Center")
        self.resize(880, 560)
        self._entries = list(entries)
        self._filtered: list[ErrorEntry] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(IconBadge("alert", "#E59A2B", size=30))
        tcol = QVBoxLayout()
        tcol.setSpacing(1)
        tcol.addWidget(QLabel("Diagnostics & Issue Center", objectName="h2"))
        tcol.addWidget(QLabel("Skipped files, lock retries, and recovered drive disconnects.", objectName="muted"))
        head.addLayout(tcol, 1)

        rec_n = sum(1 for e in self._entries if e.severity == "recovered")
        warn_n = sum(1 for e in self._entries if e.severity == "warning")
        err_n = sum(1 for e in self._entries if e.severity == "error")
        for label, tone in ((f"{rec_n} recovered", "success"), (f"{warn_n} warnings", "warning"), (f"{err_n} errors", "danger")):
            b = QLabel(label, objectName="badge")
            b.setProperty("tone", tone)
            head.addWidget(b)
        lay.addLayout(head)

        frow = QHBoxLayout()
        frow.addWidget(QLabel("Filter:", objectName="muted"))
        self.cat_box = QComboBox()
        self.cat_box.addItem(f"All ({len(self._entries)})", "")
        cats: dict[str, int] = {}
        for e in self._entries:
            cats[e.category] = cats.get(e.category, 0) + 1
        for cname, cnt in sorted(cats.items(), key=lambda kv: kv[1], reverse=True):
            self.cat_box.addItem(f"{cname} ({cnt})", cname)
        self.cat_box.currentIndexChanged.connect(self._refresh)
        frow.addWidget(self.cat_box)
        frow.addStretch(1)
        lay.addLayout(frow)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["TIME", "LEVEL", "CATEGORY", "ACTION", "PATH"])
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setColumnWidth(0, 74)
        self.table.setColumnWidth(1, 86)
        self.table.setColumnWidth(2, 185)
        self.table.setColumnWidth(3, 130)
        self.table.currentCellChanged.connect(lambda r, *_: self._show_detail(r))
        lay.addWidget(self.table, 1)

        self.detail_box = QTextEdit()
        self.detail_box.setReadOnly(True)
        self.detail_box.setMaximumHeight(125)
        self.detail_box.setPlaceholderText("Select any row above to inspect the explanation, suggested fix, and raw detail.")
        lay.addWidget(self.detail_box)

        foot = QHBoxLayout()
        b_log = QPushButton("Open log folder")
        b_log.clicked.connect(lambda: reveal(log_dir()))
        b_copy = QPushButton("Copy report")
        b_copy.clicked.connect(self._copy_report)
        b_clr = QPushButton("Clear", objectName="ghost")
        b_clr.clicked.connect(self._clear)
        b_close = QPushButton("Close", objectName="primary")
        b_close.clicked.connect(self.accept)
        foot.addWidget(b_log)
        foot.addWidget(b_copy)
        foot.addWidget(b_clr)
        foot.addStretch(1)
        foot.addWidget(b_close)
        lay.addLayout(foot)

        self._refresh()

    def _refresh(self) -> None:
        cf = self.cat_box.currentData() or ""
        self._filtered = [e for e in self._entries if not cf or e.category == cf]
        self.table.setRowCount(len(self._filtered))
        colors = {"recovered": "#4DB886", "warning": "#E59A2B", "error": "#DC5A5A"}
        for i, e in enumerate(self._filtered):
            self.table.setItem(i, 0, QTableWidgetItem(e.timestamp))
            sev = QTableWidgetItem(e.severity.capitalize())
            sev.setForeground(QColor(colors.get(e.severity, "#B6BCC6")))
            self.table.setItem(i, 1, sev)
            self.table.setItem(i, 2, QTableWidgetItem(e.category))
            self.table.setItem(i, 3, QTableWidgetItem(e.action))
            self.table.setItem(i, 4, QTableWidgetItem(e.path or e.message))
        if self._filtered:
            self.table.selectRow(0)
            self._show_detail(0)
        else:
            self.detail_box.clear()

    def _show_detail(self, row: int) -> None:
        if not (0 <= row < len(self._filtered)):
            self.detail_box.clear()
            return
        e = self._filtered[row]
        lines = [
            f"What happened: {e.message}",
            f"Suggested fix: {e.suggestion}",
        ]
        if e.path:
            lines.append(f"Path: {e.path}")
        if e.raw:
            lines.append(f"Technical detail: {e.raw}")
        self.detail_box.setPlainText("\n".join(lines))

    def _copy_report(self) -> None:
        text = "\n\n".join(
            f"[{e.timestamp}] [{e.severity.upper()}] {e.category} ({e.action})\n"
            f"Path: {e.path}\nMessage: {e.message}\nFix: {e.suggestion}\nRaw: {e.raw}"
            for e in self._entries
        )
        cb = QApplication.clipboard()
        if cb:
            cb.setText(text)

    def _clear(self) -> None:
        self._entries.clear()
        self._refresh()
        self.cleared.emit()
