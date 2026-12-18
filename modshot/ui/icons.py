"""ModShot's icon set: minimalist line icons drawn in code.

Every icon is drawn on a 24 × 24 grid with the same stroke (1.75 units, round
caps and joins), so they all look like one family at any size. Icons follow
the theme: widgets set with `set_icon` are recoloured when the theme changes,
and `write_arrow_images` makes the PNGs the stylesheet uses for dropdown arrows.
"""
from __future__ import annotations

import math
import weakref
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

STROKE = 1.75
_colour = QColor("#eceef1")
_muted = QColor("#a3aab5")
_bound: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def _p(*pts) -> QPainterPath:
    path = QPainterPath(QPointF(*pts[0]))
    for pt in pts[1:]:
        path.lineTo(QPointF(*pt))
    return path


def _arc(path: QPainterPath, cx, cy, r, start, sweep):
    path.arcTo(QRectF(cx - r, cy - r, 2 * r, 2 * r), start, sweep)


def _draw(name: str, p: QPainter) -> None:
    """Draw one icon on the 24 × 24 grid with the current pen."""
    if name == "chevron-down":
        p.drawPath(_p((6, 9), (12, 15), (18, 9)))
    elif name == "chevron-up":
        p.drawPath(_p((6, 15), (12, 9), (18, 15)))
    elif name == "chevron-left":
        p.drawPath(_p((15, 6), (9, 12), (15, 18)))
    elif name == "chevron-right":
        p.drawPath(_p((9, 6), (15, 12), (9, 18)))
    elif name in ("undo", "redo"):
        path = QPainterPath(QPointF(5, 9))
        path.lineTo(15, 9)
        _arc(path, 15, 13.5, 4.5, 90, -180)
        path.lineTo(9, 18)
        path.moveTo(9, 5)
        path.lineTo(5, 9)
        path.lineTo(9, 13)
        if name == "redo":
            p.save()
            p.translate(24, 0)
            p.scale(-1, 1)
            p.drawPath(path)
            p.restore()
        else:
            p.drawPath(path)
    elif name in ("rotate", "reset"):           # an open circle with an arrow: right to turn, left to reset
        p.save()
        if name == "reset":
            p.translate(24, 0)
            p.scale(-1, 1)
        path = QPainterPath()
        path.arcMoveTo(QRectF(5, 5, 14, 14), 20)
        _arc(path, 12, 12, 7, 20, 310)
        p.drawPath(path)
        p.drawPath(_p((19.2, 4.6), (18.6, 9.6), (13.8, 8.8)))
        p.restore()
    elif name == "grid":
        p.drawRoundedRect(QRectF(4, 4, 16, 16), 2.5, 2.5)
        for v in (9.33, 14.67):
            p.drawLine(QPointF(v, 4), QPointF(v, 20))
            p.drawLine(QPointF(4, v), QPointF(20, v))
    elif name == "settings":
        # A gear: eight short teeth around a ring with a hole.
        for i in range(8):
            a = math.radians(i * 45)
            p.drawLine(QPointF(12 + 6.2 * math.cos(a), 12 + 6.2 * math.sin(a)),
                       QPointF(12 + 8.6 * math.cos(a), 12 + 8.6 * math.sin(a)))
        p.drawEllipse(QPointF(12, 12), 6.2, 6.2)
        p.drawEllipse(QPointF(12, 12), 2.4, 2.4)
    elif name == "sun":
        p.drawEllipse(QPointF(12, 12), 3.6, 3.6)
        for i in range(8):
            a = math.radians(i * 45)
            p.drawLine(QPointF(12 + 6.5 * math.cos(a), 12 + 6.5 * math.sin(a)),
                       QPointF(12 + 8.5 * math.cos(a), 12 + 8.5 * math.sin(a)))
    elif name == "moon":
        path = QPainterPath()
        path.moveTo(16.5, 4.8)
        _arc(path, 12, 12, 8, 64, 232)        # outer edge of the crescent
        path.cubicTo(QPointF(18.5, 16.5), QPointF(11, 16.5), QPointF(10, 11))
        path.cubicTo(QPointF(9.4, 8), QPointF(12.5, 5), QPointF(16.5, 4.8))
        p.drawPath(path)
    elif name == "plus":
        p.drawLine(QPointF(12, 5), QPointF(12, 19))
        p.drawLine(QPointF(5, 12), QPointF(19, 12))
    elif name == "close":
        p.drawLine(QPointF(6.5, 6.5), QPointF(17.5, 17.5))
        p.drawLine(QPointF(17.5, 6.5), QPointF(6.5, 17.5))
    elif name == "no-colour":
        # A colour swatch with a line through it: "no accent colour".
        p.drawRoundedRect(QRectF(4.5, 4.5, 15, 15), 3, 3)
        p.drawLine(QPointF(6, 18), QPointF(18, 6))
    elif name == "more":
        p.save()
        p.setBrush(p.pen().color())
        for x in (6, 12, 18):
            p.drawEllipse(QPointF(x, 12), 0.9, 0.9)
        p.restore()
    elif name == "check":
        p.drawPath(_p((5.5, 12.5), (10, 17), (18.5, 7.5)))
    elif name == "help":
        # A question mark in a circle.
        p.drawEllipse(QPointF(12, 12), 8.5, 8.5)
        path = QPainterPath(QPointF(9.6, 9.8))
        path.cubicTo(QPointF(9.6, 6.6), QPointF(14.6, 6.6), QPointF(14.6, 9.6))
        path.cubicTo(QPointF(14.6, 11.6), QPointF(12, 11.8), QPointF(12, 13.8))
        p.drawPath(path)
        p.save()
        p.setBrush(p.pen().color())
        p.drawEllipse(QPointF(12, 16.6), 0.8, 0.8)
        p.restore()
    elif name == "folder":
        p.drawPath(_p((4, 7), (4, 18), (20, 18), (20, 9), (12, 9), (10, 6.5), (4, 6.5), (4, 7)))


NAMES = ("chevron-down", "chevron-up", "chevron-left", "chevron-right", "undo", "redo", "grid", "settings",
         "sun", "moon", "plus", "close", "no-colour", "more", "check", "folder",
         "rotate", "reset", "help")


def pixmap(name: str, size: int = 18, colour: QColor | str | None = None, dpr: float = 2.0) -> QPixmap:
    px = QPixmap(int(size * dpr), int(size * dpr))
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size * dpr / 24, size * dpr / 24)
    pen = QPen(QColor(colour) if colour is not None else _colour, STROKE)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    _draw(name, p)
    p.end()
    px.setDevicePixelRatio(dpr)
    return px


def icon(name: str, size: int = 18, muted: bool = False) -> QIcon:
    ic = QIcon()
    ic.addPixmap(pixmap(name, size, _muted if muted else _colour), QIcon.Normal)
    faded = QColor(_muted)
    faded.setAlphaF(0.45)
    ic.addPixmap(pixmap(name, size, faded), QIcon.Disabled)
    return ic


def set_icon(widget, name: str, size: int = 18, muted: bool = False) -> None:
    """Give a button (or label) an icon that follows the theme."""
    _bound[widget] = (name, size, muted)
    _apply(widget, name, size, muted)


def _apply(widget, name, size, muted):
    try:
        if hasattr(widget, "setIcon"):
            widget.setIcon(icon(name, size, muted))
            widget.setIconSize(QSize(size, size))
        else:
            widget.setPixmap(pixmap(name, size, _muted if muted else _colour))
    except RuntimeError:          # the widget was deleted
        pass


def retheme(text: str, muted: str) -> None:
    """New theme colours: redraw every bound icon."""
    global _colour, _muted
    _colour, _muted = QColor(text), QColor(muted)
    for widget, (name, size, m) in list(_bound.items()):
        _apply(widget, name, size, m)


def write_arrow_images(folder: Path, colour: str, tag: str) -> dict[str, str]:
    """PNGs for the stylesheet (dropdown arrows): {name: path with forward slashes}."""
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for name in ("chevron-down", "chevron-up"):
        path = folder / f"{name}-{tag}.png"
        pixmap(name, 16, colour, dpr=2.0).save(str(path), "PNG")
        out[name] = path.as_posix()
    return out
