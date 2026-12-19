"""The small windows under the toolbar's Palette button and under every colour swatch."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QColorDialog, QFrame, QGridLayout, QHBoxLayout, QLineEdit,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from ..core import palettes
from ..core.model import Palette
from .widgets import label

COLUMNS = 8                 # swatches in a row
PALETTE_COLUMNS = 5

_usual: list[str] = []
_project: Callable[[], object] = lambda: None


def set_usual(colours: list[str]) -> None:
    global _usual
    _usual = list(colours)


def set_project(get: Callable[[], object]) -> None:
    """`get` gives the open mod or YouTube project (or None): its palette and colours are
    offered in every colour picker."""
    global _project
    _project = get


def groups() -> list[tuple[str, list[str]]]:
    return palettes.picker_groups(_project(), _usual)


class _Popup(QFrame):
    """A small window under a button. A click elsewhere or Esc closes it."""

    def __init__(self, anchor: QWidget):
        super().__init__(anchor.window(), Qt.Popup)      # not the anchor: a swatch's own style would carry over
        self.setObjectName("Popup")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.anchor = anchor
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(12, 10, 12, 12)
        self.lay.setSpacing(6)

    def popup(self):
        self.adjustSize()
        a = self.anchor
        pos = a.mapToGlobal(QPoint(0, a.height() + 4))
        screen = (QGuiApplication.screenAt(pos) or a.screen()).availableGeometry()
        if pos.y() + self.height() > screen.bottom():           # no room below: above it
            pos.setY(a.mapToGlobal(QPoint(0, 0)).y() - self.height() - 4)
        pos.setX(max(screen.left(), min(pos.x(), screen.right() - self.width())))
        pos.setY(max(screen.top(), pos.y()))
        self.move(pos)
        self.show()


class Swatch(QAbstractButton):
    def __init__(self, colour: str, current: bool):
        super().__init__()
        self.colour, self.current = colour, current
        self.setFixedSize(28, 28)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(colour)
        self.setAccessibleName(colour)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#8a919c"), 1))
        p.setBrush(QColor(self.colour))
        p.drawRoundedRect(QRectF(3.5, 3.5, 21, 21), 5, 5)
        if self.current or self.hasFocus() or self.underMouse():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(self.palette().highlight().color(), 2))
            p.drawRoundedRect(QRectF(1, 1, 26, 26), 7, 7)


class ColourPopup(_Popup):
    """Black and white, the palette, the usual colours, the ones used here, More colours…"""
    chosen = Signal(str)

    def __init__(self, anchor: QWidget, current: str, title: str):
        super().__init__(anchor)
        self.current, self.title = current.upper(), title
        self.swatches: list[Swatch] = []
        for name, colours in groups():
            self.lay.addWidget(label(name, muted=True))
            grid = QGridLayout()
            grid.setSpacing(2)
            for n, c in enumerate(colours):
                b = Swatch(c, c.upper() == self.current)
                b.clicked.connect(lambda _=False, c=c: self._choose(c))
                grid.addWidget(b, n // COLUMNS, n % COLUMNS)
                self.swatches.append(b)
            grid.setColumnStretch(COLUMNS, 1)
            self.lay.addLayout(grid)
        self.lay.addSpacing(2)
        self.more = QPushButton("More colours…")
        self.more.setToolTip("Any colour, in the full colour window")
        self.more.clicked.connect(self._more)
        self.lay.addWidget(self.more)

    def _choose(self, colour: str):
        self.close()
        self.chosen.emit(colour)

    def _more(self):
        self.hide()
        c = QColorDialog.getColor(QColor(self.current), self.anchor.window(), self.title)
        self.close()
        if c.isValid():
            self.chosen.emit(c.name().upper())


def _stripes(p: QPainter, rect: QRectF, colours: list[str]) -> None:
    """A palette as side-by-side stripes in one rounded box."""
    clip = QPainterPath()
    clip.addRoundedRect(rect, 5, 5)
    p.save()
    p.setClipPath(clip)
    w = rect.width() / len(colours)
    for n, c in enumerate(colours):
        p.fillRect(QRectF(rect.left() + n * w, rect.top(), w + 1, rect.height()), QColor(c))
    p.restore()
    p.setPen(QPen(QColor("#8a919c"), 1))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(rect, 5, 5)


class PaletteTile(QAbstractButton):
    def __init__(self, palette: Palette, current: bool):
        super().__init__()
        self.item, self.current = palette, current
        self.setFixedSize(88, 36)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"{palette.name}: {', '.join(palette.colors)}")
        self.setAccessibleName(palette.name)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        _stripes(p, QRectF(4.5, 4.5, self.width() - 9, self.height() - 9), self.item.colors)
        if self.current or self.hasFocus() or self.underMouse():
            p.setPen(QPen(self.palette().highlight().color(), 2))
            p.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), 7, 7)


class PalettePopup(_Popup):
    """No palette, the 50 built-in ones, or a pasted Color Hunt link."""
    chosen = Signal(object)             # Palette

    def __init__(self, anchor: QWidget, current: Palette):
        super().__init__(anchor)
        self.none = QPushButton("No palette")
        self.none.setEnabled(bool(current.colors))
        self.none.clicked.connect(lambda: self._choose(Palette()))
        self.lay.addWidget(self.none)
        found = list(palettes.builtin())
        if current.colors and all(p.colors != current.colors for p in found):
            self.lay.addWidget(label("Current palette", muted=True))
            self.lay.addWidget(PaletteTile(current, True))
        self.lay.addWidget(label("Popular on Color Hunt in 2026", muted=True))
        inner = QWidget()
        inner.setObjectName("PopupInner")
        grid = QGridLayout(inner)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        self.tiles: list[PaletteTile] = []
        for n, p in enumerate(found):
            t = PaletteTile(p, p.colors == current.colors)
            t.clicked.connect(lambda _=False, p=p: self._choose(p.clone()))
            grid.addWidget(t, n // PALETTE_COLUMNS, n % PALETTE_COLUMNS)
            self.tiles.append(t)
        scroll = QScrollArea()
        scroll.setObjectName("PopupScroll")
        scroll.setWidget(inner)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFixedSize(inner.sizeHint().width() + 18, 282)
        self.lay.addWidget(scroll)
        self.lay.addWidget(label("Paste a Color Hunt link", muted=True))
        row = QHBoxLayout()
        self.link = QLineEdit()
        self.link.setPlaceholderText("colorhunt.co/palette/…")
        self.link.setAccessibleName("Color Hunt link")
        self.link.returnPressed.connect(self._use_link)
        row.addWidget(self.link, 1)
        self.use = QPushButton("Use")
        self.use.clicked.connect(self._use_link)
        row.addWidget(self.use)
        self.lay.addLayout(row)
        self.problem = label("", wrap=True)
        self.problem.setProperty("warn", True)
        self.problem.hide()
        self.lay.addWidget(self.problem)

    def _choose(self, palette: Palette):
        self.close()
        self.chosen.emit(palette)

    def _use_link(self):
        found = palettes.from_link(self.link.text())
        if found is not None:
            self._choose(found)
            return
        self.problem.setText("That isn't a Color Hunt palette link. Open a palette on colorhunt.co and copy its "
                             "address: it ends in 24 letters and numbers.")
        self.problem.show()
        self.adjustSize()


class PaletteButton(QPushButton):
    """The toolbar's palette: its colours, or "No palette". A click opens the picker."""
    paletteChosen = Signal(object)

    def __init__(self, tip: str, parent=None):
        super().__init__(parent)
        self._tip, self.item = tip, Palette()
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self.open)
        self.set_palette(self.item)

    def set_palette(self, palette: Palette):
        self.item = palette
        self.setText("" if palette.colors else "No palette")
        self.setAccessibleName(f"Palette: {palette.name or 'custom'}" if palette.colors else "Palette: none")
        self.setToolTip(self._tip + (f"\nNow {palette.name}: {', '.join(palette.colors)}" if palette.colors else ""))
        self.update()

    def sizeHint(self):
        return QSize(96, 34)

    minimumSizeHint = sizeHint

    def open(self):
        pop = PalettePopup(self, self.item)
        pop.chosen.connect(self.paletteChosen)
        pop.popup()
        return pop

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.item.colors:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            _stripes(p, QRectF(6.5, 6.5, self.width() - 13, self.height() - 13), self.item.colors)
