"""Icons drawn with QPainter — no asset files.

Every glyph uses a uniform 1.7 px stroke with round caps and joins on a 16 px optical
grid. That consistency is most of why a symbol set reads as coherent, and it is
reproducible without shipping a font. (SF Symbols is not licensed for use as a font
outside Apple's own frameworks, so it is not an option here.)

Icons are cached per ``(name, colour, size)``; colour is a parameter, so switching theme
costs nothing.
"""

from __future__ import annotations

import math
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

STROKE = 1.7

_cache: dict[tuple[str, str, int], QIcon] = {}

Painter = Callable[[QPainter, float, QColor], None]


def _pen(color: QColor, width: float = STROKE) -> QPen:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _make_icon(painter_fn: Painter, color: str, size: int) -> QIcon:
    """Render a painter function into a device-pixel-ratio-aware QIcon.

    The pixmap is allocated at ``size * scale`` device pixels and tagged with a matching
    device pixel ratio. That tag is what makes QPainter operate in **logical** coordinates,
    so the painter functions draw against ``size`` and Qt handles the Retina upscaling.

    Do not add a ``painter.scale(scale, scale)`` here: the device pixel ratio already
    applies it, and doing it twice draws every glyph at double size, leaving only its
    top-left quadrant inside the pixmap.
    """
    scale = 2  # Retina; Qt downsamples cleanly for 1x displays.
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter_fn(painter, float(size), QColor(color))
    painter.end()
    return QIcon(pixmap)


def icon(name: str, color: str, size: int = 16) -> QIcon:
    """Return a cached icon by name. Unknown names yield an empty icon rather than raising."""
    key = (name, color, size)
    cached = _cache.get(key)
    if cached is None:
        painter_fn = _PAINTERS.get(name)
        if painter_fn is None:
            return QIcon()
        cached = _make_icon(painter_fn, color, size)
        _cache[key] = cached
    return cached


# ─── Primitives ──────────────────────────────────────────────────────────────


def _chevron_down(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c))
    p.drawPolyline([QPointF(s * 0.28, s * 0.40), QPointF(s * 0.50, s * 0.62), QPointF(s * 0.72, s * 0.40)])


def _chevron_right(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c))
    p.drawPolyline([QPointF(s * 0.40, s * 0.28), QPointF(s * 0.62, s * 0.50), QPointF(s * 0.40, s * 0.72)])


def _arrow_up(p: QPainter, s: float, c: QColor) -> None:
    # A chevron plus a stem reads far better at distance than a solid triangle, which
    # matters because these are the buttons used while looking away at the blind.
    p.setPen(_pen(c, STROKE * 1.25))
    p.drawPolyline([QPointF(s * 0.26, s * 0.50), QPointF(s * 0.50, s * 0.26), QPointF(s * 0.74, s * 0.50)])
    p.drawLine(QPointF(s * 0.50, s * 0.28), QPointF(s * 0.50, s * 0.76))


def _arrow_down(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c, STROKE * 1.25))
    p.drawPolyline([QPointF(s * 0.26, s * 0.50), QPointF(s * 0.50, s * 0.74), QPointF(s * 0.74, s * 0.50)])
    p.drawLine(QPointF(s * 0.50, s * 0.24), QPointF(s * 0.50, s * 0.72))


def _arrow_up_end(p: QPainter, s: float, c: QColor) -> None:
    # The bar is the end stop: "all the way", as opposed to the single step of a plain arrow.
    p.setPen(_pen(c, STROKE * 1.25))
    p.drawLine(QPointF(s * 0.26, s * 0.22), QPointF(s * 0.74, s * 0.22))
    p.drawPolyline([QPointF(s * 0.30, s * 0.56), QPointF(s * 0.50, s * 0.36), QPointF(s * 0.70, s * 0.56)])
    p.drawLine(QPointF(s * 0.50, s * 0.38), QPointF(s * 0.50, s * 0.78))


def _arrow_down_end(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c, STROKE * 1.25))
    p.drawLine(QPointF(s * 0.26, s * 0.78), QPointF(s * 0.74, s * 0.78))
    p.drawPolyline([QPointF(s * 0.30, s * 0.44), QPointF(s * 0.50, s * 0.64), QPointF(s * 0.70, s * 0.44)])
    p.drawLine(QPointF(s * 0.50, s * 0.22), QPointF(s * 0.50, s * 0.62))


def _stop(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawRoundedRect(QRectF(s * 0.29, s * 0.29, s * 0.42, s * 0.42), 2.0, 2.0)


def _check(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c, STROKE * 1.15))
    p.drawPolyline([QPointF(s * 0.24, s * 0.52), QPointF(s * 0.43, s * 0.70), QPointF(s * 0.77, s * 0.31)])


def _cross(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c))
    p.drawLine(QPointF(s * 0.29, s * 0.29), QPointF(s * 0.71, s * 0.71))
    p.drawLine(QPointF(s * 0.71, s * 0.29), QPointF(s * 0.29, s * 0.71))


def _lock(p: QPainter, s: float, c: QColor) -> None:
    # Stroked, not filled: a solid body reads as a blob at nav-rail size and breaks the
    # uniform line weight the rest of the set uses.
    p.setPen(_pen(c, STROKE * 0.9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    # Shackle
    p.drawArc(QRectF(s * 0.32, s * 0.14, s * 0.36, s * 0.38), 0, 180 * 16)
    p.drawLine(QPointF(s * 0.32, s * 0.33), QPointF(s * 0.32, s * 0.46))
    p.drawLine(QPointF(s * 0.68, s * 0.33), QPointF(s * 0.68, s * 0.46))
    # Body
    p.drawRoundedRect(QRectF(s * 0.22, s * 0.46, s * 0.56, s * 0.36), s * 0.07, s * 0.07)


def _warning(p: QPainter, s: float, c: QColor) -> None:
    path = QPainterPath()
    path.moveTo(s * 0.50, s * 0.16)
    path.lineTo(s * 0.90, s * 0.83)
    path.lineTo(s * 0.10, s * 0.83)
    path.closeSubpath()
    p.setPen(_pen(c))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.drawLine(QPointF(s * 0.50, s * 0.42), QPointF(s * 0.50, s * 0.60))
    p.setPen(_pen(c, STROKE * 1.15))
    p.drawPoint(QPointF(s * 0.50, s * 0.71))


def _dot(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.19, s * 0.19)


def _circle(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c, STROKE * 0.9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.19, s * 0.19)


def _refresh(p: QPainter, s: float, c: QColor) -> None:
    # A stroked chevron for the arrowhead disappears at 16 px — the icon just reads as a
    # "C". A filled triangle sitting exactly on the arc's endpoint is the only version that
    # survives at nav-rail size.
    start_deg = 70.0
    radius = 0.28
    p.setPen(_pen(c, STROKE * 0.9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(s * 0.22, s * 0.22, s * 0.56, s * 0.56), int(start_deg * 16), 262 * 16)

    theta = math.radians(start_deg)
    # Qt's y axis points down, so the screen position of an arc angle flips the sine.
    end = QPointF(s * (0.5 + radius * math.cos(theta)), s * (0.5 - radius * math.sin(theta)))
    # Tangent at the endpoint, pointing back along the sweep so the head caps the opening.
    tangent = (math.sin(theta), math.cos(theta))
    normal = (-tangent[1], tangent[0])
    # Sized for the 16 px case: any smaller and antialiasing smears the head into the arc.
    length, half_width = s * 0.26, s * 0.13

    head = QPainterPath()
    head.moveTo(end.x() + tangent[0] * length, end.y() + tangent[1] * length)
    head.lineTo(end.x() + normal[0] * half_width, end.y() + normal[1] * half_width)
    head.lineTo(end.x() - normal[0] * half_width, end.y() - normal[1] * half_width)
    head.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPath(head)


def _copy(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c, STROKE * 0.9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(s * 0.20, s * 0.20, s * 0.44, s * 0.44), 2.0, 2.0)
    p.drawRoundedRect(QRectF(s * 0.36, s * 0.36, s * 0.44, s * 0.44), 2.0, 2.0)


def _trash(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c, STROKE * 0.9))
    p.drawLine(QPointF(s * 0.20, s * 0.30), QPointF(s * 0.80, s * 0.30))
    p.drawLine(QPointF(s * 0.40, s * 0.30), QPointF(s * 0.42, s * 0.22))
    p.drawLine(QPointF(s * 0.60, s * 0.30), QPointF(s * 0.58, s * 0.22))
    p.drawPolyline(
        [
            QPointF(s * 0.28, s * 0.30),
            QPointF(s * 0.33, s * 0.82),
            QPointF(s * 0.67, s * 0.82),
            QPointF(s * 0.72, s * 0.30),
        ]
    )


def _bluetooth(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c))
    p.drawPolyline(
        [
            QPointF(s * 0.30, s * 0.33),
            QPointF(s * 0.70, s * 0.67),
            QPointF(s * 0.50, s * 0.84),
            QPointF(s * 0.50, s * 0.16),
            QPointF(s * 0.70, s * 0.33),
            QPointF(s * 0.30, s * 0.67),
        ]
    )


def _sliders(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c, STROKE * 0.9))
    for y, knob in ((0.30, 0.66), (0.50, 0.36), (0.70, 0.56)):
        p.drawLine(QPointF(s * 0.16, s * y), QPointF(s * 0.84, s * y))
        p.setBrush(c)
        p.drawEllipse(QPointF(s * knob, s * y), s * 0.075, s * 0.075)
        p.setBrush(Qt.BrushStyle.NoBrush)


def _info(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c, STROKE * 0.9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.33, s * 0.33)
    p.drawLine(QPointF(s * 0.50, s * 0.47), QPointF(s * 0.50, s * 0.68))
    p.setPen(_pen(c, STROKE * 1.2))
    p.drawPoint(QPointF(s * 0.50, s * 0.34))


def _file(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c, STROKE * 0.9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(s * 0.26, s * 0.16)
    path.lineTo(s * 0.58, s * 0.16)
    path.lineTo(s * 0.76, s * 0.34)
    path.lineTo(s * 0.76, s * 0.84)
    path.lineTo(s * 0.26, s * 0.84)
    path.closeSubpath()
    p.drawPath(path)
    p.drawPolyline([QPointF(s * 0.58, s * 0.16), QPointF(s * 0.58, s * 0.34), QPointF(s * 0.76, s * 0.34)])


def _network(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c, STROKE * 0.9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.33, s * 0.33)
    p.drawEllipse(QRectF(s * 0.33, s * 0.17, s * 0.34, s * 0.66))
    p.drawLine(QPointF(s * 0.17, s * 0.50), QPointF(s * 0.83, s * 0.50))


def _terminal(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c, STROKE * 0.9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(s * 0.14, s * 0.20, s * 0.72, s * 0.60), 2.5, 2.5)
    p.drawPolyline([QPointF(s * 0.28, s * 0.38), QPointF(s * 0.42, s * 0.50), QPointF(s * 0.28, s * 0.62)])
    p.drawLine(QPointF(s * 0.50, s * 0.62), QPointF(s * 0.70, s * 0.62))


def _target(p: QPainter, s: float, c: QColor) -> None:
    p.setPen(_pen(c, STROKE * 0.9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.33, s * 0.33)
    p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.14, s * 0.14)


_PAINTERS: dict[str, Painter] = {
    "chevron-down": _chevron_down,
    "chevron-right": _chevron_right,
    "arrow-up": _arrow_up,
    "arrow-down": _arrow_down,
    "arrow-up-end": _arrow_up_end,
    "arrow-down-end": _arrow_down_end,
    "stop": _stop,
    "check": _check,
    "cross": _cross,
    "lock": _lock,
    "warning": _warning,
    "dot": _dot,
    "circle": _circle,
    "refresh": _refresh,
    "copy": _copy,
    "trash": _trash,
    "bluetooth": _bluetooth,
    "sliders": _sliders,
    "info": _info,
    "file": _file,
    "network": _network,
    "terminal": _terminal,
    "target": _target,
}


def clear_cache() -> None:
    """Drop cached icons. Called on theme change so recoloured icons are regenerated."""
    _cache.clear()
