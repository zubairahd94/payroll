"""Crisp programmatic vector icons drawn with QPainter (no external asset files needed)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap


def render_icon(name: str, color: str = "#CBD5E1", size: int = 18) -> QIcon:
    """Render a crisp 2x DPR vector icon by logical name."""
    scale = 2
    px = size * scale
    pixmap = QPixmap(px, px)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color))
    pen.setWidthF(1.8 * scale)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    s = float(px)
    u = s / 24.0

    def r(x: float, y: float, w: float, h: float) -> QRectF:
        return QRectF(x * u, y * u, w * u, h * u)

    def line(x1: float, y1: float, x2: float, y2: float) -> None:
        painter.drawLine(QPointF(x1 * u, y1 * u), QPointF(x2 * u, y2 * u))

    if name == "dashboard":
        painter.drawRoundedRect(r(3, 3, 8, 8), 1.5 * u, 1.5 * u)
        painter.drawRoundedRect(r(13, 3, 8, 5), 1.5 * u, 1.5 * u)
        painter.drawRoundedRect(r(13, 10, 8, 11), 1.5 * u, 1.5 * u)
        painter.drawRoundedRect(r(3, 13, 8, 8), 1.5 * u, 1.5 * u)
    elif name == "users":
        painter.drawEllipse(r(6, 4, 7, 7))
        painter.drawArc(r(2.5, 13, 14, 10), 0 * 16, 180 * 16)
        painter.drawArc(r(14, 5, 5, 6), -60 * 16, 150 * 16)
        painter.drawArc(r(15, 13, 6.5, 8), 0 * 16, 115 * 16)
    elif name == "shield":
        pts = [
            QPointF(12 * u, 2.5 * u),
            QPointF(20 * u, 6 * u),
            QPointF(19 * u, 13 * u),
            QPointF(12 * u, 21.5 * u),
            QPointF(5 * u, 13 * u),
            QPointF(4 * u, 6 * u),
        ]
        painter.drawPolygon(pts)
        line(9, 12, 11.2, 14.2)
        line(11.2, 14.2, 15.5, 9.8)
    elif name == "audit":
        painter.drawRoundedRect(r(5, 3, 14, 18), 2 * u, 2 * u)
        line(8.5, 8, 15.5, 8)
        line(8.5, 12, 15.5, 12)
        line(8.5, 16, 13, 16)
    elif name == "database":
        painter.drawEllipse(r(4, 3.5, 16, 5))
        painter.drawArc(r(4, 9.5, 16, 5), 180 * 16, 180 * 16)
        painter.drawArc(r(4, 15.5, 16, 5), 180 * 16, 180 * 16)
        line(4, 6, 4, 18)
        line(20, 6, 20, 18)
    elif name == "key":
        painter.drawEllipse(r(4, 7, 9, 9))
        line(13, 11.5, 20.5, 11.5)
        line(17.5, 11.5, 17.5, 15)
        line(20.5, 11.5, 20.5, 14)
    elif name == "building":
        painter.drawRoundedRect(r(4, 3, 16, 18), 1.5 * u, 1.5 * u)
        line(8, 7.5, 10, 7.5)
        line(14, 7.5, 16, 7.5)
        line(8, 11.5, 10, 11.5)
        line(14, 11.5, 16, 11.5)
        painter.drawRect(r(10, 15.5, 4, 5.5))
    elif name == "idcard":
        painter.drawRoundedRect(r(3, 5, 18, 14), 2 * u, 2 * u)
        painter.drawEllipse(r(6, 9, 4, 4))
        line(12.5, 9.5, 18, 9.5)
        line(12.5, 13, 18, 13)
        line(6, 16, 10.5, 16)
    elif name == "wallet":
        painter.drawRoundedRect(r(3, 5, 18, 14), 2 * u, 2 * u)
        line(3, 9.5, 21, 9.5)
        painter.drawRoundedRect(r(14, 12.5, 5, 3.5), 1 * u, 1 * u)
    elif name == "clock":
        painter.drawEllipse(r(3, 3, 18, 18))
        line(12, 7, 12, 12)
        line(12, 12, 16, 14)
    elif name == "calculator":
        painter.drawRoundedRect(r(4, 3, 16, 18), 2 * u, 2 * u)
        painter.drawRect(r(7, 6, 10, 4))
        line(8, 13, 9.5, 13)
        line(12, 13, 13.5, 13)
        line(15.5, 13, 16.5, 13)
        line(8, 16.5, 9.5, 16.5)
        line(12, 16.5, 13.5, 16.5)
        line(15.5, 16.5, 16.5, 16.5)
    elif name == "file_text":
        painter.drawRoundedRect(r(5, 3, 14, 18), 2 * u, 2 * u)
        line(8.5, 8.5, 15.5, 8.5)
        line(8.5, 12, 15.5, 12)
        line(8.5, 15.5, 12.5, 15.5)
    elif name == "lock":
        painter.drawRoundedRect(r(5, 10, 14, 11), 2 * u, 2 * u)
        painter.drawArc(r(8, 4, 8, 10), 0 * 16, 180 * 16)
    elif name == "logout":
        line(10, 4, 5, 4)
        line(5, 4, 5, 20)
        line(5, 20, 10, 20)
        line(10, 12, 20, 12)
        line(16.5, 8.5, 20, 12)
        line(16.5, 15.5, 20, 12)
    elif name == "refresh":
        painter.drawArc(r(4, 4, 16, 16), 30 * 16, 290 * 16)
        line(18.5, 5, 19.5, 9)
        line(19.5, 9, 15.5, 9)
    else:
        painter.drawRoundedRect(r(5, 5, 14, 14), 3 * u, 3 * u)

    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return QIcon(pixmap)
