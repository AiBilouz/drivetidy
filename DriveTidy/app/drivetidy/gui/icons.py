"""Crisp pure-Qt QPainter vector icons (zero blurry emojis, sharp at any DPI)."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget


def draw_icon(p: QPainter, name: str, rect: QRectF, color: QColor, stroke: float = 1.8) -> None:
    """Draw a minimal, crisp Lucide-inspired vector icon centered inside `rect`."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    s = min(rect.width(), rect.height())
    cx, cy = rect.center().x(), rect.center().y()
    p.translate(cx, cy)
    scale = s / 24.0
    p.scale(scale, scale)
    p.translate(-12.0, -12.0)

    pen = QPen(color, stroke, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)

    if name == "health":
        # Heartbeat pulse inside soft rounded shield/circle
        p.drawEllipse(QRectF(2.5, 2.5, 19, 19))
        path = QPainterPath()
        path.moveTo(5.5, 12.5)
        path.lineTo(8.8, 12.5)
        path.lineTo(10.6, 8.2)
        path.lineTo(13.4, 16.0)
        path.lineTo(15.2, 12.5)
        path.lineTo(18.5, 12.5)
        p.drawPath(path)

    elif name == "explorer":
        # Magnifying glass with sparkle accent
        p.drawEllipse(QRectF(3.5, 3.5, 13.0, 13.0))
        p.drawLine(QPointF(14.8, 14.8), QPointF(20.2, 20.2))
        p.drawLine(QPointF(7.5, 10.0), QPointF(12.5, 10.0))
        p.drawLine(QPointF(10.0, 7.5), QPointF(10.0, 12.5))

    elif name == "duplicates":
        # Overlapping cards
        p.drawRoundedRect(QRectF(8.5, 8.5, 12.0, 12.0), 2.5, 2.5)
        path = QPainterPath()
        path.moveTo(5.5, 15.5)
        path.lineTo(5.0, 15.5)
        path.quadTo(3.5, 15.5, 3.5, 14.0)
        path.lineTo(3.5, 5.5)
        path.quadTo(3.5, 3.5, 5.5, 3.5)
        path.lineTo(14.0, 3.5)
        path.quadTo(15.5, 3.5, 15.5, 5.0)
        path.lineTo(15.5, 5.5)
        p.drawPath(path)

    elif name == "shield":
        # Protective shield with checkmark
        path = QPainterPath()
        path.moveTo(12.0, 2.8)
        path.lineTo(19.5, 5.8)
        path.lineTo(19.5, 11.4)
        path.cubicTo(19.5, 16.2, 16.2, 19.6, 12.0, 21.2)
        path.cubicTo(7.8, 19.6, 4.5, 16.2, 4.5, 11.4)
        path.lineTo(4.5, 5.8)
        path.closeSubpath()
        p.drawPath(path)
        chk = QPainterPath()
        chk.moveTo(8.8, 12.1)
        chk.lineTo(11.1, 14.4)
        chk.lineTo(15.6, 9.6)
        p.drawPath(chk)

    elif name == "wand":
        # Magic organize wand + sparkles
        p.drawLine(QPointF(4.0, 20.0), QPointF(14.5, 9.5))
        p.drawLine(QPointF(12.2, 7.2), QPointF(16.8, 11.8))
        # Star sparkle top-right
        p.drawLine(QPointF(18.0, 3.0), QPointF(18.0, 7.0))
        p.drawLine(QPointF(16.0, 5.0), QPointF(20.0, 5.0))
        # Tiny dot sparkle
        p.drawLine(QPointF(7.5, 5.0), QPointF(7.5, 8.0))
        p.drawLine(QPointF(6.0, 6.5), QPointF(9.0, 6.5))

    elif name == "history":
        # Circular undo arrow + clock hands
        p.drawArc(QRectF(4.0, 4.0, 16.0, 16.0), 45 * 16, 285 * 16)
        p.drawLine(QPointF(4.2, 4.5), QPointF(4.2, 9.2))
        p.drawLine(QPointF(4.2, 9.2), QPointF(8.8, 9.2))
        p.drawLine(QPointF(12.0, 8.0), QPointF(12.0, 12.2))
        p.drawLine(QPointF(12.0, 12.2), QPointF(15.2, 14.0))

    elif name == "usb":
        # Clean USB stick silhouette
        p.drawRoundedRect(QRectF(7.0, 8.0, 10.0, 12.5), 2.5, 2.5)
        p.drawRoundedRect(QRectF(9.0, 3.5, 6.0, 4.5), 1.0, 1.0)
        p.drawLine(QPointF(10.8, 5.5), QPointF(10.8, 6.2))
        p.drawLine(QPointF(13.2, 5.5), QPointF(13.2, 6.2))
        p.drawLine(QPointF(10.0, 13.5), QPointF(14.0, 13.5))

    elif name == "drive":
        # Sleek hard drive / SSD chassis
        p.drawRoundedRect(QRectF(3.0, 6.5, 18.0, 11.0), 2.8, 2.8)
        p.drawLine(QPointF(3.5, 13.5), QPointF(20.5, 13.5))
        p.setBrush(color)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QRectF(15.8, 14.9, 2.0, 2.0))
        p.drawEllipse(QRectF(12.6, 14.9, 2.0, 2.0))

    elif name == "folder":
        path = QPainterPath()
        path.moveTo(3.2, 6.5)
        path.quadTo(3.2, 4.8, 5.0, 4.8)
        path.lineTo(9.4, 4.8)
        path.lineTo(11.3, 7.2)
        path.lineTo(19.0, 7.2)
        path.quadTo(20.8, 7.2, 20.8, 9.0)
        path.lineTo(20.8, 17.5)
        path.quadTo(20.8, 19.2, 19.0, 19.2)
        path.lineTo(5.0, 19.2)
        path.quadTo(3.2, 19.2, 3.2, 17.5)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "camera":
        p.drawRoundedRect(QRectF(3.0, 7.0, 18.0, 12.0), 2.5, 2.5)
        path = QPainterPath()
        path.moveTo(8.0, 7.0)
        path.lineTo(9.4, 4.6)
        path.lineTo(14.6, 4.6)
        path.lineTo(16.0, 7.0)
        p.drawPath(path)
        p.drawEllipse(QRectF(8.8, 9.8, 6.4, 6.4))

    elif name == "doc":
        path = QPainterPath()
        path.moveTo(6.0, 3.5)
        path.lineTo(14.0, 3.5)
        path.lineTo(18.5, 8.0)
        path.lineTo(18.5, 20.5)
        path.lineTo(6.0, 20.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(14.0, 3.5), QPointF(14.0, 8.0))
        p.drawLine(QPointF(14.0, 8.0), QPointF(18.5, 8.0))
        p.drawLine(QPointF(9.0, 12.5), QPointF(15.5, 12.5))
        p.drawLine(QPointF(9.0, 16.0), QPointF(13.8, 16.0))

    elif name == "layers":
        # Minimalist stacked layers
        p1 = QPainterPath()
        p1.moveTo(12.0, 4.0)
        p1.lineTo(20.0, 8.2)
        p1.lineTo(12.0, 12.4)
        p1.lineTo(4.0, 8.2)
        p1.closeSubpath()
        p.drawPath(p1)
        p.drawLine(QPointF(4.0, 12.5), QPointF(12.0, 16.7))
        p.drawLine(QPointF(12.0, 16.7), QPointF(20.0, 12.5))
        p.drawLine(QPointF(4.0, 16.2), QPointF(12.0, 20.4))
        p.drawLine(QPointF(12.0, 20.4), QPointF(20.0, 16.2))

    elif name == "broom":
        # Clean / sparkle sweep
        p.drawLine(QPointF(12.0, 3.0), QPointF(12.0, 9.0))
        p.drawLine(QPointF(9.0, 6.0), QPointF(15.0, 6.0))
        p.drawLine(QPointF(18.0, 11.0), QPointF(18.0, 15.0))
        p.drawLine(QPointF(16.0, 13.0), QPointF(20.0, 13.0))
        p.drawLine(QPointF(7.0, 13.0), QPointF(7.0, 19.0))
        p.drawLine(QPointF(4.0, 16.0), QPointF(10.0, 16.0))

    elif name == "sliders":
        for y, knob in ((6.5, 9.0), (12.0, 15.5), (17.5, 10.5)):
            p.drawLine(QPointF(4.0, y), QPointF(knob - 2.0, y))
            p.drawLine(QPointF(knob + 2.0, y), QPointF(20.0, y))
            p.drawEllipse(QRectF(knob - 2.0, y - 2.0, 4.0, 4.0))

    elif name == "tree":
        p.drawRoundedRect(QRectF(4.0, 4.0, 6.0, 4.5), 1.2, 1.2)
        p.drawRoundedRect(QRectF(13.0, 10.0, 7.0, 4.2), 1.2, 1.2)
        p.drawRoundedRect(QRectF(13.0, 16.2, 7.0, 4.2), 1.2, 1.2)
        p.drawLine(QPointF(7.0, 8.5), QPointF(7.0, 18.3))
        p.drawLine(QPointF(7.0, 12.1), QPointF(13.0, 12.1))
        p.drawLine(QPointF(7.0, 18.3), QPointF(13.0, 18.3))

    elif name == "trash":
        p.drawLine(QPointF(4.5, 6.5), QPointF(19.5, 6.5))
        p.drawLine(QPointF(9.5, 4.0), QPointF(14.5, 4.0))
        p.drawRoundedRect(QRectF(6.5, 6.5, 11.0, 13.5), 2.0, 2.0)
        p.drawLine(QPointF(10.0, 10.5), QPointF(10.0, 16.5))
        p.drawLine(QPointF(14.0, 10.5), QPointF(14.0, 16.5))

    elif name == "command":
        # Command / search sparkle icon
        p.drawEllipse(QRectF(4.0, 4.0, 12.5, 12.5))
        p.drawLine(QPointF(14.8, 14.8), QPointF(20.0, 20.0))

    elif name == "sun":
        p.drawEllipse(QRectF(8.0, 8.0, 8.0, 8.0))
        for deg in range(0, 360, 45):
            rad = math.radians(deg)
            p.drawLine(
                QPointF(12.0 + math.cos(rad) * 6.5, 12.0 + math.sin(rad) * 6.5),
                QPointF(12.0 + math.cos(rad) * 9.0, 12.0 + math.sin(rad) * 9.0),
            )

    elif name == "moon":
        path = QPainterPath()
        path.moveTo(15.5, 4.5)
        path.cubicTo(10.0, 5.0, 6.0, 9.5, 6.5, 14.8)
        path.cubicTo(7.0, 19.2, 11.5, 21.2, 16.5, 19.2)
        path.cubicTo(19.0, 18.2, 20.2, 16.5, 20.5, 15.0)
        path.cubicTo(15.0, 16.5, 11.2, 12.8, 12.2, 7.8)
        path.cubicTo(12.7, 6.2, 13.9, 5.1, 15.5, 4.5)
        p.drawPath(path)

    elif name == "brand":
        # Custom DriveTidy logo mark: rounded drive + glowing organizer bars
        p.drawRoundedRect(QRectF(3.0, 3.0, 18.0, 18.0), 5.0, 5.0)
        p.drawLine(QPointF(7.0, 8.5), QPointF(17.0, 8.5))
        p.drawLine(QPointF(7.0, 12.5), QPointF(14.5, 12.5))
        p.drawLine(QPointF(7.0, 16.5), QPointF(11.5, 16.5))

    elif name == "pause":
        p.drawRoundedRect(QRectF(6.0, 4.5, 4.0, 15.0), 1.4, 1.4)
        p.drawRoundedRect(QRectF(14.0, 4.5, 4.0, 15.0), 1.4, 1.4)

    elif name == "play":
        path = QPainterPath()
        path.moveTo(7.0, 4.8)
        path.lineTo(19.2, 12.0)
        path.lineTo(7.0, 19.2)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "unplug":
        # Disconnected plug / cable icon
        p.drawLine(QPointF(4.0, 20.0), QPointF(9.0, 15.0))
        p.drawLine(QPointF(15.0, 9.0), QPointF(20.0, 4.0))
        p.drawLine(QPointF(7.5, 12.0), QPointF(12.0, 16.5))
        p.drawLine(QPointF(12.0, 7.5), QPointF(16.5, 12.0))
        p.drawLine(QPointF(9.5, 10.0), QPointF(11.5, 8.0))
        p.drawLine(QPointF(14.0, 14.5), QPointF(16.0, 12.5))

    elif name == "alert":
        # Rounded warning triangle
        path = QPainterPath()
        path.moveTo(12.0, 3.5)
        path.lineTo(20.5, 19.2)
        path.lineTo(3.5, 19.2)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(12.0, 9.2), QPointF(12.0, 13.8))
        p.setBrush(color)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QRectF(11.0, 15.8, 2.0, 2.0))

    p.restore()


class IconBadge(QWidget):
    """Soft tinted rounded square housing a crisp vector icon."""

    def __init__(self, icon_name: str, accent: str = "#3B82F6", size: int = 32, parent=None):
        super().__init__(parent)
        self._icon = icon_name
        self._accent = QColor(accent)
        self._active = False
        self.setFixedSize(size, size)

    def set_icon(self, icon_name: str, accent: str | None = None) -> None:
        self._icon = icon_name
        if accent is not None:
            self._accent = QColor(accent)
        self.update()

    def set_accent(self, accent: str) -> None:
        self._accent = QColor(accent)
        self.update()

    def set_active(self, active: bool) -> None:
        if self._active != active:
            self._active = active
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        bg = QColor(self._accent)
        bg.setAlpha(48 if self._active else 26)
        border = QColor(self._accent)
        border.setAlpha(125 if self._active else 55)
        p.setBrush(bg)
        p.setPen(QPen(border, 1.0))
        p.drawRoundedRect(r, 9.0, 9.0)

        pad = self.width() * 0.21
        icon_rect = QRectF(pad, pad, self.width() - pad * 2, self.height() - pad * 2)
        draw_icon(p, self._icon, icon_rect, self._accent, stroke=1.9)
        p.end()
