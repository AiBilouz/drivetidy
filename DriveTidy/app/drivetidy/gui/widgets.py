"""Polished, interactive Qt 6 widgets for DriveTidy 2.0:
- Animated AccordionSection & AccordionStack with crisp vector icon badges
- DriveTileCard, DropFolderTile & full-window DropOverlay
- AnimatedHealthRingWidget & interactive Squarified StorageTreemapWidget
- Interactive CategoryBarsWidget & TimelineChartWidget
- Side-by-Side + Interactive Split-Wipe Curtain PhotoCompareWidget
- Visual PresetCard & BeforeAfterBanner
- Floating ToastNotification & Spotlight-style Ctrl+K CommandPaletteDialog
"""
from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve, QEvent, QParallelAnimationGroup, QPointF, QPropertyAnimation,
    QRectF, QSize, Qt, QTimer, Property, Signal,
)
from PySide6.QtGui import (
    QBrush, QColor, QCursor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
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
from .icons import IconBadge, draw_icon
from .support import DriveInfo, ThumbnailManager, open_file, reveal
from .theme import get_palette


# --------------------------------------------------------------------------- rotating chevron
class ChevronIcon(QWidget):
    """Crisp vector chevron that smoothly rotates 0° (collapsed) -> 90° (expanded)."""

    def __init__(self, expanded: bool = False, color: str = "#8899B4", parent=None):
        super().__init__(parent)
        self._angle = 90.0 if expanded else 0.0
        self._color = QColor(color)
        self.setFixedSize(18, 18)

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
        pen = QPen(self._color, 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        path = QPainterPath()
        path.moveTo(-2.5, -4.5)
        path.lineTo(3.0, 0.0)
        path.lineTo(-2.5, 4.5)
        p.drawPath(path)
        p.end()


# --------------------------------------------------------------------------- animated accordion section
class AccordionSection(QFrame):
    """Polished animated collapsible accordion section with vector icon badge,
    live telemetry subtitle, status pill, and optional header quick-action."""

    toggled = Signal(str, bool)

    def __init__(
        self,
        section_id: str,
        title: str,
        subtitle: str = "",
        icon_name: str = "health",
        accent_color: str = "#3B82F6",
        expanded: bool = False,
        nested: bool = False,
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
        self.header.setMinimumHeight(48 if nested else 62)
        self.header.installEventFilter(self)

        hl = QHBoxLayout(self.header)
        hl.setContentsMargins(14 if nested else 16, 10 if nested else 12, 14 if nested else 16, 10 if nested else 12)
        hl.setSpacing(12)

        self._accent_bar = QFrame()
        self._accent_bar.setFixedWidth(4 if not nested else 3)
        self._accent_bar.setFixedHeight(30 if not nested else 20)
        self._accent_bar.setStyleSheet(self._accent_bar_style())
        hl.addWidget(self._accent_bar)

        self._chevron = ChevronIcon(expanded=expanded)
        hl.addWidget(self._chevron)

        self.icon_badge = IconBadge(icon_name, accent_color, size=26 if nested else 34)
        self.icon_badge.set_active(expanded)
        hl.addWidget(self.icon_badge)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)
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
        pad = 14 if nested else 18
        self.content_layout.setContentsMargins(pad, pad, pad, pad)
        self.content_layout.setSpacing(12)
        wrap_lay.addWidget(self._body)
        root.addWidget(self._body_wrap)

        self._anim_group = QParallelAnimationGroup(self)
        self._h_anim = QPropertyAnimation(self._body_wrap, b"maximumHeight", self)
        self._h_anim.setDuration(220)
        self._h_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._r_anim = QPropertyAnimation(self._chevron, b"angle", self)
        self._r_anim.setDuration(190)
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
        col = self._accent if self._expanded else ("#26324A" if self._theme == "dark" else "#CBD5E1")
        return f"background:{col}; border-radius:2px;"

    def set_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        p = get_palette(theme_name)
        self._chevron.set_color(p["accent_hover"] if self._expanded else p["muted"])
        self._accent_bar.setStyleSheet(self._accent_bar_style())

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
        self.icon_badge.set_active(self._expanded)
        self._accent_bar.setStyleSheet(self._accent_bar_style())
        self._chevron.set_color(p["accent_hover"] if self._expanded else p["muted"])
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
        self._layout.setContentsMargins(20, 16, 20, 32)
        self._layout.setSpacing(12)
        self._layout.addStretch(1)
        self.setWidget(self._container)

        self._scroll_anim = QPropertyAnimation(self.verticalScrollBar(), b"value", self)
        self._scroll_anim.setDuration(240)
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
            QTimer.singleShot(235, lambda: self.scroll_to_section(sid))

    def scroll_to_section(self, sid: str) -> None:
        sec = self.sections.get(sid)
        if not sec or not sec.isVisible():
            return
        y = max(0, sec.y() - 12)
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


# --------------------------------------------------------------------------- Visual Drive Cards & Drop Overlay
class DriveTileCard(QFrame):
    """Clickable visual drive tile shown on the Welcome Hero for 1-click scanning."""

    clicked = Signal(str)

    def __init__(self, info: DriveInfo, parent=None):
        super().__init__(parent)
        self.path = info.path
        self.setObjectName("driveTile")
        self.setProperty("selected", False)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setMinimumWidth(210)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(10)
        accent = "#06B6D4" if info.is_removable else "#3B82F6"
        top.addWidget(IconBadge("usb" if info.is_removable else "drive", accent, size=34))

        meta = QVBoxLayout()
        meta.setSpacing(1)
        title_txt = info.label.split("(")[0].strip()
        t_lbl = QLabel(title_txt, objectName="h3")
        t_lbl.setMinimumWidth(0)
        meta.addWidget(t_lbl)
        k_lbl = QLabel(info.kind, objectName="cardLabel")
        meta.addWidget(k_lbl)
        top.addLayout(meta, 1)

        pill = QLabel("USB" if info.is_removable else "DISK", objectName="badge")
        pill.setProperty("tone", "info" if info.is_removable else "neutral")
        top.addWidget(pill, 0, Qt.AlignTop)
        lay.addLayout(top)

        self.usage_bar = DiskUsageBar()
        self.usage_bar.set_usage(info.used, info.total, info.free)
        lay.addWidget(self.usage_bar)

        hint = QLabel("Click to analyze →", objectName="cardLabel")
        hint.setStyleSheet(f"color:{accent}; font-weight:600;")
        lay.addWidget(hint)

    def set_theme(self, theme_name: str) -> None:
        self.usage_bar.set_theme(theme_name)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.clicked.emit(self.path)
        super().mouseReleaseEvent(ev)


class DropFolderTile(QFrame):
    """Dashed drop-zone card inviting users to drag-and-drop or browse any folder."""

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

        icon = IconBadge("folder", "#8B5CF6", size=36)
        lay.addWidget(icon, 0, Qt.AlignCenter)
        t = QLabel("Any Folder or Drop Here", objectName="h3")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        s = QLabel("Drag & drop a folder anywhere\nor click to browse", objectName="cardLabel")
        s.setAlignment(Qt.AlignCenter)
        lay.addWidget(s)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(ev)


class DropOverlay(QWidget):
    """Full-window glowing overlay shown while dragging a folder over DriveTidy."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.hide()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(9, 13, 24, 215))

        box = QRectF(self.width() * 0.16, self.height() * 0.22, self.width() * 0.68, self.height() * 0.56)
        p.setBrush(QColor(22, 35, 64, 210))
        p.setPen(QPen(QColor("#38BDF8"), 2.5, Qt.DashLine))
        p.drawRoundedRect(box, 20, 20)

        icon_r = QRectF(box.center().x() - 32, box.center().y() - 62, 64, 64)
        draw_icon(p, "folder", icon_r, QColor("#38BDF8"), stroke=1.8)

        f1 = QFont(self.font())
        f1.setPointSize(16)
        f1.setBold(True)
        p.setFont(f1)
        p.setPen(QColor("#F8FAFC"))
        p.drawText(QRectF(box.left(), box.center().y() + 14, box.width(), 32), Qt.AlignCenter,
                   "Drop folder or drive to analyze")

        f2 = QFont(self.font())
        f2.setPointSize(10)
        p.setFont(f2)
        p.setPen(QColor("#94A3B8"))
        p.drawText(QRectF(box.left(), box.center().y() + 46, box.width(), 24), Qt.AlignCenter,
                   "Read-only smart scan — nothing is modified until you apply a plan")
        p.end()


# --------------------------------------------------------------------------- KPI Stat Card
class StatCard(QFrame):
    clicked = Signal()

    def __init__(self, value: str, label: str, accent: str = "#3B82F6", sub: str = "", clickable: bool = True, parent=None):
        super().__init__(parent)
        self.setObjectName("statCard")
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._clickable = clickable
        if clickable:
            self.setCursor(QCursor(Qt.PointingHandCursor))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 11, 12, 11)
        lay.setSpacing(10)

        strip = QFrame()
        strip.setFixedWidth(4)
        strip.setStyleSheet(f"background:{accent}; border-radius:2px;")
        lay.addWidget(strip)

        col = QVBoxLayout()
        col.setSpacing(2)
        self.val_lbl = QLabel(value, objectName="cardValue")
        self.val_lbl.setMinimumWidth(0)
        self.val_lbl.setStyleSheet(f"color:{accent};")
        col.addWidget(self.val_lbl)
        self.lbl = QLabel(label, objectName="cardLabel")
        self.lbl.setMinimumWidth(0)
        col.addWidget(self.lbl)
        self.sub_lbl = QLabel(sub, objectName="cardLabel")
        self.sub_lbl.setMinimumWidth(0)
        self.sub_lbl.setVisible(bool(sub))
        col.addWidget(self.sub_lbl)
        lay.addLayout(col, 1)

    def set_value(self, value: str, sub: str | None = None) -> None:
        self.val_lbl.setText(value)
        if sub is not None:
            self.sub_lbl.setText(sub)
            self.sub_lbl.setVisible(bool(sub))

    def mouseReleaseEvent(self, ev):
        if self._clickable and ev.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(ev)


# --------------------------------------------------------------------------- Disk Usage Bar
class DiskUsageBar(QWidget):
    """Compact visual storage bar for any drive or volume."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._used = 0
        self._total = 0
        self._free = 0
        self._theme = "dark"
        self.setFixedHeight(28)
        self.setMinimumWidth(140)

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
        bar_col = "#EF4444" if ratio >= 0.92 else ("#F59E0B" if ratio >= 0.80 else "#3B82F6")

        w = self.width()
        p.setPen(QColor(pal["muted"]))
        font = p.font()
        font.setPointSize(8)
        p.setFont(font)
        p.drawText(0, 0, w, 14, Qt.AlignLeft | Qt.AlignVCenter, f"{human_size(self._free)} free")
        p.drawText(0, 0, w, 14, Qt.AlignRight | Qt.AlignVCenter, f"{int(ratio * 100)}% used")

        p.setPen(Qt.NoPen)
        p.setBrush(QColor(pal["track"]))
        p.drawRoundedRect(0, 17, w, 7, 3.5, 3.5)
        p.setBrush(QColor(bar_col))
        p.drawRoundedRect(0, 17, max(6, int(w * ratio)), 7, 3.5, 3.5)
        p.end()


# --------------------------------------------------------------------------- Animated Health Ring
class HealthRingWidget(QWidget):
    """Animated radial Drive Health gauge (0..100) + 4 crisp sub-score bars."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._score = 0
        self._display_score = 0.0
        self._grade = "—"
        self._color = "#3B82F6"
        self._subscores: dict[str, int] = {}
        self._theme = "dark"
        self.setMinimumSize(310, 146)
        self.setMaximumHeight(160)

        self._anim = QPropertyAnimation(self, b"displayScore", self)
        self._anim.setDuration(520)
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

        ring_size = 124
        rx, ry = 8, (self.height() - ring_size) // 2
        rect = QRectF(rx + 8, ry + 8, ring_size - 16, ring_size - 16)

        # Subtle inner halo
        halo = QColor(self._color)
        halo.setAlpha(18)
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawEllipse(rect.adjusted(6, 6, -6, -6))

        # Background ring
        p.setPen(QPen(QColor(pal["track"]), 9, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawArc(rect, 0, 360 * 16)

        # Animated score arc
        p.setPen(QPen(QColor(self._color), 9, Qt.SolidLine, Qt.RoundCap))
        span = int(-360 * 16 * (self._display_score / 100.0))
        p.drawArc(rect, 90 * 16, span)

        # Score number & grade
        f_val = QFont(self.font())
        f_val.setPointSize(19)
        f_val.setBold(True)
        p.setFont(f_val)
        p.setPen(QColor(pal["text"]))
        p.drawText(QRectF(rx + 14, ry + 29, ring_size - 28, 34), Qt.AlignCenter, f"{int(round(self._display_score))}")

        f_sub = QFont(self.font())
        f_sub.setPointSize(7.5)
        f_sub.setBold(True)
        p.setFont(f_sub)
        p.setPen(QColor(self._color))
        p.drawText(QRectF(rx + 14, ry + 64, ring_size - 28, 22), Qt.AlignCenter, self._grade)

        # Sub-scores on the right
        sx = rx + ring_size + 18
        sw = max(100, self.width() - sx - 10)
        items = list(self._subscores.items())
        if items:
            row_h = 29
            top_y = max(8, (self.height() - len(items) * row_h) // 2)
            f_lbl = QFont(self.font())
            f_lbl.setPointSize(9)
            p.setFont(f_lbl)
            for idx, (label, val) in enumerate(items):
                y = top_y + idx * row_h
                col = "#22C55E" if val >= 85 else ("#38BDF8" if val >= 68 else ("#F59E0B" if val >= 45 else "#EF4444"))
                p.setPen(QColor(pal["text_sec"]))
                p.drawText(sx, y, sw - 38, 16, Qt.AlignLeft | Qt.AlignVCenter, label)
                p.setPen(QColor(pal["muted"]))
                p.drawText(sx, y, sw, 16, Qt.AlignRight | Qt.AlignVCenter, f"{val}%")
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(pal["track"]))
                p.drawRoundedRect(sx, y + 18, sw, 5, 2.5, 2.5)
                p.setBrush(QColor(col))
                p.drawRoundedRect(sx, y + 18, max(4, int(sw * val / 100.0)), 5, 2.5, 2.5)
        p.end()


# --------------------------------------------------------------------------- Interactive Squarified Storage Treemap
class StorageTreemapWidget(QWidget):
    """DaisyDisk-inspired interactive visual treemap showing proportional space usage."""

    categoryClicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[tuple[str, int, int, str]] = []  # (name, count, size, color)
        self._rects: list[tuple[QRectF, str, int, int, str]] = []
        self._hover = -1
        self._theme = "dark"
        self.setMouseTracking(True)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setMinimumHeight(210)
        self.setMaximumHeight(245)

    def set_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        self.update()

    def set_data(self, data: dict[str, tuple[int, int]]) -> None:
        rows = [(k, v[0], v[1], CATEGORY_COLORS.get(k, "#64748B")) for k, v in data.items() if v[1] > 0]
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
        area_rect = QRectF(2, 2, self.width() - 4, self.height() - 28)
        self._split_layout(self._items, area_rect)

    def _split_layout(self, items: list[tuple[str, int, int, str]], rect: QRectF) -> None:
        """Clean recursive binary-partition treemap producing balanced aspect ratios."""
        if not items or rect.width() <= 2 or rect.height() <= 2:
            return
        if len(items) == 1:
            name, cnt, sz, col = items[0]
            self._rects.append((rect, name, cnt, sz, col))
            return
        total = sum(x[2] for x in items)
        if total <= 0:
            return
        # Partition into two balanced weight halves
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
            p.drawText(self.rect(), Qt.AlignCenter, "Analyze a drive to visualize storage distribution")
            p.end()
            return

        total_sz = max(1, sum(x[2] for x in self._items))
        f_title = QFont(self.font())
        f_title.setBold(True)
        f_title.setPointSize(9)
        f_meta = QFont(self.font())
        f_meta.setPointSize(8)

        for i, (raw_r, name, cnt, sz, col_hex) in enumerate(self._rects):
            r = raw_r.adjusted(2.5, 2.5, -2.5, -2.5)
            if r.width() < 4 or r.height() < 4:
                continue
            base = QColor(col_hex)
            is_h = i == self._hover
            grad = QLinearGradient(r.topLeft(), r.bottomRight())
            top_c = QColor(base)
            top_c.setAlpha(235 if is_h else (195 if self._theme == "dark" else 215))
            bot_c = QColor(base.darker(135 if self._theme == "dark" else 112))
            bot_c.setAlpha(235 if is_h else (190 if self._theme == "dark" else 215))
            grad.setColorAt(0.0, top_c)
            grad.setColorAt(1.0, bot_c)

            p.setBrush(QBrush(grad))
            p.setPen(QPen(QColor("#FFFFFF") if is_h else QColor(pal["card"]), 2.0 if is_h else 1.0))
            p.drawRoundedRect(r, 8.0, 8.0)

            pct = sz * 100.0 / total_sz
            if r.width() >= 76 and r.height() >= 38:
                p.setPen(QColor("#FFFFFF"))
                p.setFont(f_title)
                p.drawText(r.adjusted(9, 7, -8, -8), Qt.AlignLeft | Qt.AlignTop, name)
                if r.height() >= 54:
                    p.setFont(f_meta)
                    p.setPen(QColor(255, 255, 255, 215))
                    p.drawText(
                        r.adjusted(9, 25, -8, -6), Qt.AlignLeft | Qt.AlignTop,
                        f"{human_size(sz)} · {pct:.0f}%",
                    )
                if r.height() >= 74 and r.width() >= 115:
                    p.setPen(QColor(255, 255, 255, 170))
                    p.drawText(r.adjusted(9, 41, -8, -6), Qt.AlignLeft | Qt.AlignTop, f"{cnt:,} files")
            elif r.width() >= 42 and r.height() >= 24:
                p.setPen(QColor("#FFFFFF"))
                p.setFont(f_meta)
                p.drawText(r.adjusted(4, 2, -4, -2), Qt.AlignCenter, f"{pct:.0f}%")

        # Live caption footer
        cap_y = self.height() - 22
        p.setFont(f_meta)
        if 0 <= self._hover < len(self._rects):
            _r, name, cnt, sz, col_hex = self._rects[self._hover]
            pct = sz * 100.0 / total_sz
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(col_hex))
            p.drawEllipse(6, cap_y + 5, 8, 8)
            p.setPen(QColor(pal["text"]))
            p.drawText(20, cap_y, self.width() - 24, 18, Qt.AlignVCenter,
                       f"{name}  —  {human_size(sz)} ({pct:.1f}%)  ·  {cnt:,} files  ·  Click tile to inspect")
        else:
            p.setPen(QColor(pal["muted"]))
            p.drawText(6, cap_y, self.width() - 12, 18, Qt.AlignVCenter,
                       "Hover any storage block for details · Click a tile to drill down into Smart Explorer")
        p.end()


# --------------------------------------------------------------------------- Interactive Category Bars
class CategoryBarsWidget(QWidget):
    """Clickable horizontal category breakdown bars with hover feedback."""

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
        self.setMinimumHeight(max(60, 30 * len(self.rows) + 8))
        self.update()

    def _row_at(self, y: int) -> int:
        idx = (y - 4) // 30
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
        name_w, meta_w = 148, 210
        bar_w = max(60, w - name_w - meta_w - 24)

        for i, (name, count, size) in enumerate(self.rows):
            y = 4 + i * 30
            if i == self._hover:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(pal["card_hover"]))
                p.drawRoundedRect(0, y, w, 26, 6, 6)
            col = QColor(CATEGORY_COLORS.get(name, "#6B7280"))
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawEllipse(8, y + 8, 9, 9)
            p.setPen(QColor(pal["text"]))
            p.drawText(24, y, name_w - 26, 26, Qt.AlignVCenter, name)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(pal["track"]))
            p.drawRoundedRect(name_w, y + 8, bar_w, 10, 5, 5)
            p.setBrush(col)
            p.drawRoundedRect(name_w, y + 8, max(5, int(bar_w * size / max_sz)), 10, 5, 5)
            pct = size * 100.0 / total_sz
            p.setPen(QColor(pal["muted"]))
            p.drawText(
                name_w + bar_w + 12, y, meta_w, 26, Qt.AlignVCenter | Qt.AlignRight,
                f"{human_size(size)}  ({pct:.0f}%)  ·  {count:,}",
            )
        p.end()


# --------------------------------------------------------------------------- Year Timeline Chart
class TimelineChartWidget(QWidget):
    """Year-by-year file count timeline histogram with gradient bars."""

    yearClicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._data: list[tuple[int, int, int]] = []
        self._hover = -1
        self._theme = "dark"
        self.setMouseTracking(True)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setMinimumHeight(130)
        self.setMaximumHeight(158)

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
        bw = max(10.0, min(36.0, slot_w * 0.6))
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
        font = QFont(self.font())
        font.setPointSize(8)
        p.setFont(font)

        for i, (yr, cnt, _sz) in enumerate(self._data):
            slot = self._bar_rect(i)
            h = max(6.0, slot.height() * (cnt / max_c))
            bar = QRectF(slot.x(), slot.bottom() - h, slot.width(), h)

            grad = QLinearGradient(bar.topLeft(), bar.bottomLeft())
            grad.setColorAt(0.0, QColor("#38BDF8" if i == self._hover else pal["accent_hover"]))
            grad.setColorAt(1.0, QColor(pal["accent"]))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(grad))
            p.drawRoundedRect(bar, 5, 5)

            if i == self._hover or len(self._data) <= 10:
                p.setPen(QColor(pal["text"] if i == self._hover else pal["muted"]))
                p.drawText(QRectF(slot.x() - 10, bar.top() - 16, slot.width() + 20, 15), Qt.AlignCenter, f"{cnt:,}")

            p.setPen(QColor(pal["text"] if i == self._hover else pal["muted"]))
            p.drawText(QRectF(slot.x() - 10, slot.bottom() + 4, slot.width() + 20, 18), Qt.AlignCenter, str(yr))
        p.end()


# --------------------------------------------------------------------------- Interactive Split-Wipe Image Compare
class SplitImageCompare(QWidget):
    """Pro photo-editor style interactive split-curtain wipe comparison widget!
    Drag left/right to wipe seamlessly between ★ Kept (Best) and Candidate."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._left: QPixmap | None = None
        self._right: QPixmap | None = None
        self._left_lbl = "★ Kept (Best)"
        self._right_lbl = "Candidate"
        self._pos = 0.50
        self._dragging = False
        self.setMinimumSize(300, 225)
        self.setMaximumHeight(270)
        self.setCursor(QCursor(Qt.SplitHCursor))

    def set_pixmaps(self, left: QPixmap | None, right: QPixmap | None,
                    left_lbl: str = "★ Kept (Best)", right_lbl: str = "Candidate") -> None:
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
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)

        clip_path = QPainterPath()
        clip_path.addRoundedRect(r, 10, 10)
        p.setClipPath(clip_path)
        p.fillRect(r, QColor("#0B101A"))

        if (not self._left or self._left.isNull()) and (not self._right or self._right.isNull()):
            p.setPen(QColor("#64748B"))
            p.drawText(r, Qt.AlignCenter, "Select a photo group with 2+ images to use Split-Wipe compare")
            p.end()
            return

        # Compute centered letterboxed target rect using the kept image aspect ratio
        ref = self._left if (self._left and not self._left.isNull()) else self._right
        scaled_sz = ref.size().scaled(int(r.width()), int(r.height()), Qt.KeepAspectRatio)
        img_rect = QRectF(
            r.center().x() - scaled_sz.width() / 2.0,
            r.center().y() - scaled_sz.height() / 2.0,
            scaled_sz.width(),
            scaled_sz.height(),
        )

        split_x = r.left() + r.width() * self._pos

        # Draw right (Candidate) full
        if self._right and not self._right.isNull():
            p.drawPixmap(img_rect.toRect(), self._right)

        # Draw left (Kept) clipped to left of split_x
        if self._left and not self._left.isNull():
            p.save()
            p.setClipRect(QRectF(r.left(), r.top(), split_x - r.left(), r.height()), Qt.IntersectClip)
            p.drawPixmap(img_rect.toRect(), self._left)
            p.restore()

        # Glowing divider line + grab handle
        p.setPen(QPen(QColor("#FFFFFF"), 2.0))
        p.drawLine(QPointF(split_x, r.top()), QPointF(split_x, r.bottom()))

        cy = r.center().y()
        handle = QRectF(split_x - 14, cy - 14, 28, 28)
        p.setBrush(QColor("#2563EB"))
        p.setPen(QPen(QColor("#FFFFFF"), 2.0))
        p.drawEllipse(handle)

        # Mini left/right arrows inside handle
        p.setPen(QPen(QColor("#FFFFFF"), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawLine(QPointF(split_x - 4, cy - 3.5), QPointF(split_x - 7, cy))
        p.drawLine(QPointF(split_x - 7, cy), QPointF(split_x - 4, cy + 3.5))
        p.drawLine(QPointF(split_x + 4, cy - 3.5), QPointF(split_x + 7, cy))
        p.drawLine(QPointF(split_x + 7, cy), QPointF(split_x + 4, cy + 3.5))

        # Floating labels
        f = QFont(self.font())
        f.setPointSize(8)
        f.setBold(True)
        p.setFont(f)
        for text, align_left, color in ((self._left_lbl, True, "#4ADE80"), (self._right_lbl, False, "#FBBF24")):
            tw = p.fontMetrics().horizontalAdvance(text) + 18
            bx = r.left() + 10 if align_left else r.right() - tw - 10
            pill = QRectF(bx, r.top() + 10, tw, 22)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(9, 13, 24, 195))
            p.drawRoundedRect(pill, 11, 11)
            p.setPen(QColor(color))
            p.drawText(pill, Qt.AlignCenter, text)

        p.end()


# --------------------------------------------------------------------------- Upgraded Photo Compare Widget
class PhotoCompareWidget(QFrame):
    """Visual comparison pane supporting BOTH Side-by-Side cards AND Split-Wipe Curtain slider."""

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
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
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

        # Page 0: Side-by-side panes
        p0 = QWidget()
        cols = QHBoxLayout(p0)
        cols.setContentsMargins(0, 0, 0, 0)
        cols.setSpacing(10)
        self._left_box, self._left_tag, self._left_img, self._left_meta = self._make_pane("★ Kept copy")
        self._right_box, self._right_tag, self._right_img, self._right_meta = self._make_pane("Candidate copy")
        cols.addWidget(self._left_box, 1)
        cols.addWidget(self._right_box, 1)
        self._view_stack.addWidget(p0)

        # Page 1: Interactive Split-Wipe Curtain + summary strip
        p1 = QWidget()
        p1l = QVBoxLayout(p1)
        p1l.setContentsMargins(0, 0, 0, 0)
        p1l.setSpacing(8)
        self.split_widget = SplitImageCompare()
        p1l.addWidget(self.split_widget, 1)
        self.wipe_meta = QLabel("Drag the center handle left or right to compare sharpness & detail.", objectName="muted")
        self.wipe_meta.setWordWrap(True)
        self.wipe_meta.setTextFormat(Qt.RichText)
        p1l.addWidget(self.wipe_meta)
        self._view_stack.addWidget(p1)

        lay.addWidget(self._view_stack, 1)

        # Action row
        act = QHBoxLayout()
        act.setSpacing(8)
        self.btn_promote = QPushButton("★ Keep selected instead")
        self.btn_promote.clicked.connect(self._promote)
        self.btn_promote.setEnabled(False)
        self.btn_reveal = QPushButton("Show in folder")
        self.btn_reveal.clicked.connect(self._reveal_active)
        self.btn_reveal.setEnabled(False)
        self.btn_open = QPushButton("Open file")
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
        box = QFrame(objectName="recCard")
        box.setMinimumWidth(0)
        v = QVBoxLayout(box)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(6)
        tag = QLabel(title, objectName="h3")
        tag.setMinimumWidth(0)
        v.addWidget(tag)
        img = QLabel("Select a file to preview")
        img.setAlignment(Qt.AlignCenter)
        img.setMinimumSize(130, 155)
        img.setMaximumHeight(225)
        img.setStyleSheet("color:#64748b;")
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
        self._left_tag.setText("★ Kept copy")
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

        self.sim_badge.setText("100% Exact" if is_exact else f"{sim_pct}% Match")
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

        self._keep_pm = self._fill_pane(self._left_tag, self._left_img, self._left_meta, keep, "★ Kept (Best)", None)
        if not same:
            self._cand_pm = self._fill_pane(self._right_tag, self._right_img, self._right_meta, selected, "Candidate copy", keep)
        self._sync_wipe()

    def _sync_wipe(self) -> None:
        if not self._keep_rec or not self._cand_rec:
            return
        k_lbl = f"★ Kept ({self._keep_rec.sharpness:.0f} sharp)" if self._keep_rec.sharpness is not None else "★ Kept"
        c_lbl = f"Candidate ({self._cand_rec.sharpness:.0f} sharp)" if self._cand_rec.sharpness is not None else "Candidate"
        self.split_widget.set_pixmaps(self._keep_pm, self._cand_pm, k_lbl, c_lbl)
        self.wipe_meta.setText(
            f"<b>Left:</b> {self._keep_rec.name} ({human_size(self._keep_rec.size)}, {self._keep_rec.resolution})  ·  "
            f"<b>Right:</b> {self._cand_rec.name} ({human_size(self._cand_rec.size)}, {self._cand_rec.resolution})  —  "
            "drag the center divider to inspect!"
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
            f"{rec.folder or '(drive root)'}",
            f"{size_str}" + (f" · {rec.resolution}" if rec.resolution else ""),
            f"Date: {rec.best_date:%Y-%m-%d %H:%M} ({rec.date_source})",
        ]
        if rec.sharpness is not None:
            sharp_note = " <span style='color:#F59E0B'>(blurry)</span>" if rec.is_blurry else ""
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


# --------------------------------------------------------------------------- Visual Preset Card & Before/After Card
class PresetCard(QFrame):
    """Rich clickable Organize Preset card with vector icon & plain-English summary."""

    clicked = Signal(str)

    def __init__(self, key: str, title: str, desc: str, icon_name: str, accent: str, parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("presetCard")
        self.setProperty("selected", False)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.icon_badge = IconBadge(icon_name, accent, size=28)
        top.addWidget(self.icon_badge)
        t_lbl = QLabel(title, objectName="h3")
        t_lbl.setWordWrap(True)
        t_lbl.setMinimumWidth(0)
        top.addWidget(t_lbl, 1)
        lay.addLayout(top)

        d_lbl = QLabel(desc, objectName="cardLabel")
        d_lbl.setWordWrap(True)
        d_lbl.setMinimumWidth(0)
        lay.addWidget(d_lbl)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.icon_badge.set_active(selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.clicked.emit(self.key)
        super().mouseReleaseEvent(ev)


class BeforeAfterBanner(QFrame):
    """Friendly Before → After visual transformation preview card."""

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

        arrow = QLabel("→")
        arrow.setStyleSheet("font-size:20px; font-weight:700; color:#38BDF8;")
        lay.addWidget(arrow)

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
    """Non-blocking sleek floating toast anchored at bottom-center of MainWindow."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("toastBanner")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 9, 16, 9)
        lay.setSpacing(10)

        self._dot = QFrame()
        self._dot.setFixedSize(9, 9)
        self._dot.setStyleSheet("background:#38BDF8; border-radius:4.5px;")
        lay.addWidget(self._dot)

        self._label = QLabel("", objectName="toastText")
        lay.addWidget(self._label)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text: str, tone: str = "info", duration_ms: int = 3200) -> None:
        colors = {"info": "#38BDF8", "success": "#4ADE80", "warning": "#FBBF24", "danger": "#F87171"}
        self._dot.setStyleSheet(f"background:{colors.get(tone, '#38BDF8')}; border-radius:4.5px;")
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
        self.setGeometry((p.width() - w) // 2, p.height() - h - 22, w, h)


# --------------------------------------------------------------------------- Spotlight-Style Command Palette (Ctrl+K)
class CommandPaletteDialog(QDialog):
    """Instant Ctrl+K Spotlight / Raycast-style command & live FTS5 file launcher."""

    def __init__(self, actions: list[tuple[str, str, object]], parent=None, file_search_fn=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName("commandPalette")
        self.setFixedSize(580, 420)
        self._all_actions = actions  # [(title, subtitle, callback)]
        self._file_search_fn = file_search_fn
        self._filtered: list[tuple[str, str, object]] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 12)
        lay.setSpacing(10)

        self.search = QLineEdit(objectName="paletteInput")
        self.search.setPlaceholderText("Type a command, preset, or search any file (e.g. ext:pdf, >50mb, invoice)…")
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._run_selected)
        lay.addWidget(self.search)

        self.list = QListWidget(objectName="paletteList")
        self.list.setMaximumHeight(325)
        self.list.itemActivated.connect(lambda _: self._run_selected())
        lay.addWidget(self.list)

        self.hint_lbl = QLabel("↑ ↓ Navigate   ·   Enter Execute   ·   Esc Close", objectName="cardLabel")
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

        # Append live FTS5 matches across the ENTIRE analyzed drive in <1 ms!
        if q and self._file_search_fn is not None:
            try:
                file_hits, elapsed_ms = self._file_search_fn(query, 12)
                for title, sub, cb in file_hits:
                    self._filtered.append((title, sub, cb))
                    self.list.addItem(QListWidgetItem(f"{title}   —   {sub}"))
                self.hint_lbl.setText(
                    f"FTS5 live search: {len(file_hits)} file hit(s) in {elapsed_ms:.1f} ms   ·   ↑ ↓ Navigate   ·   Enter Execute"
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
    """High-visibility contextual banner shown when a job is paused by the user,
    auto-paused due to a drive disconnect, reconnecting, or paused on disk full."""

    resumeRequested = Signal()
    cancelRequested = Signal()
    autoResumeToggled = Signal(bool)

    def __init__(self, auto_resume: bool = True, parent=None):
        super().__init__(parent)
        self.setObjectName("jobBanner")
        self.setProperty("state", "paused")
        self._state = "running"

        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 11, 20, 11)
        lay.setSpacing(14)

        self.icon_badge = IconBadge("pause", "#3B82F6", size=36)
        self.icon_badge.set_active(True)
        lay.addWidget(self.icon_badge)

        txt = QVBoxLayout()
        txt.setSpacing(2)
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

        self.btn_resume = QPushButton("▶  Resume", objectName="primary")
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
            self.icon_badge.set_icon("unplug", "#F59E0B")
            self.title_lbl.setText("Drive Disconnected — Job Safely Paused")
            self.detail_lbl.setText(
                (detail + "  ·  " if detail else "")
                + "Completed work is safely saved. Plug the drive back in to pick up from this exact file."
            )
            self.chk_auto.show()
            self.btn_resume.setText("Check && Resume now")
            self.btn_resume.setEnabled(True)
        elif state == "reconnecting":
            self.icon_badge.set_icon("shield", "#22C55E")
            self.title_lbl.setText("Drive Reconnected — Resuming Automatically…")
            self.detail_lbl.setText(detail or "Verifying connection and continuing from the exact interruption point.")
            self.chk_auto.show()
            self.btn_resume.setText("Resuming…")
            self.btn_resume.setEnabled(False)
        elif state == "disk_full":
            self.icon_badge.set_icon("alert", "#EF4444")
            self.title_lbl.setText("Destination Drive Full — Job Safely Paused")
            self.detail_lbl.setText(
                (detail + "  ·  " if detail else "")
                + "Free up space on the target drive and click Resume, or stop safely to keep processed files logged."
            )
            self.chk_auto.hide()
            self.btn_resume.setText("▶  Resume")
            self.btn_resume.setEnabled(True)
        else:  # paused by user
            self.icon_badge.set_icon("pause", "#3B82F6")
            self.title_lbl.setText("Job Paused")
            self.detail_lbl.setText(
                detail or "Progress is safely preserved and logged. Click Resume anytime to continue."
            )
            self.chk_auto.hide()
            self.btn_resume.setText("▶  Resume")
            self.btn_resume.setEnabled(True)

        self.style().unpolish(self)
        self.style().polish(self)
        self.show()


# --------------------------------------------------------------------------- Friendly Diagnostics & Exception Dialog
class DiagnosticsDialog(QDialog):
    """User-friendly Issue & Exception Center grouping errors with plain-English fixes."""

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
        head.addWidget(IconBadge("alert", "#F59E0B", size=34))
        tcol = QVBoxLayout()
        tcol.setSpacing(1)
        tcol.addWidget(QLabel("Diagnostics & Issue Center", objectName="h2"))
        tcol.addWidget(QLabel("Clear explanations for skipped files, locks, and recovered drive disconnects.", objectName="muted"))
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
        frow.addWidget(QLabel("Filter category:", objectName="muted"))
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
        self.table.setHorizontalHeaderLabels(["Time", "Level", "Category", "Action", "File / Path"])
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
        self.detail_box.setPlaceholderText("Select any row above to see the full explanation, suggested fix, and technical details.")
        lay.addWidget(self.detail_box)

        foot = QHBoxLayout()
        b_log = QPushButton("Open log folder")
        b_log.clicked.connect(lambda: reveal(log_dir()))
        b_copy = QPushButton("Copy report")
        b_copy.clicked.connect(self._copy_report)
        b_clr = QPushButton("Clear issues", objectName="ghost")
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
        colors = {"recovered": "#4ADE80", "warning": "#FBBF24", "error": "#F87171"}
        for i, e in enumerate(self._filtered):
            self.table.setItem(i, 0, QTableWidgetItem(e.timestamp))
            sev = QTableWidgetItem(e.severity.capitalize())
            sev.setForeground(QColor(colors.get(e.severity, "#CBD5E1")))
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
