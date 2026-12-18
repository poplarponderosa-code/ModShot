"""The tour: four short steps over the real editor, with a sample mod made from a
built-in picture. Shown once on first start (Skip ends it) and again from Help.

The sample mod is never saved and can't be exported, and the sample picture has
no layout file, so nothing on disk changes.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..core import projects
from ..core.fonts import pick_default, split_key
from ..core.model import Crop
from ..resources import sample_path
from .widgets import label

TOUR = "tour"                   # in settings.tips_seen once it has been shown
SAMPLE_NAME = "Pine Harbour"    # invented, like the name field's placeholder

STEPS = [
    ("canvas", "Edit on the picture",
     "Drag the title and the logo: they snap to the guides. Double-click text to type, drag a corner to resize, "
     "and drag the round handle to turn it. Drag the picture itself to move it inside the frame; scroll to zoom."),
    ("side", "Pick a style, then change anything",
     "Clean, Banner, Framed and Label are starting points. Fonts, colours, outlines and the picture's light and "
     "colour are all here. There's no Save button: everything is saved as you go."),
    ("strip", "The thumbnail and its images",
     "The thumbnail and up to 10 images are made together. For a map, the first image is the Preview Image. "
     "Drag to reorder; right-click an image to make it Branded, Caption or Plain."),
    ("export", "See it small, then export",
     "Real size shows the thumbnail as big as it is in the Paradox Mods list. Export checks everything against "
     "Paradox Mods' rules and names the files for you. (The sample can't be exported.)"),
]


def sample_mod(ctx):
    """The tour's mod: the sample picture as the thumbnail and three images."""
    fonts = ctx.fonts.fonts
    family, style = split_key(fonts, pick_default(fonts))
    mod = projects.create(SAMPLE_NAME, "map", ctx.settings.brand, family, style)
    path = str(sample_path())
    mod.thumb.shot = path
    mod.thumb.crop = Crop(0.0, 0.0, 0.5625, 1.0)
    for crop in (Crop(), Crop(0.0, 0.42, 0.56, 0.56), Crop(0.52, 0.38, 0.48, 0.48)):
        item = mod.add_preview(path)
        item.crop = crop
    return mod


class Highlight(QWidget):
    """Dims everything but the step's target and rings it. Clicks go through."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.target = QRect()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        whole = QPainterPath()
        whole.addRect(self.rect())
        hole = QPainterPath()
        hole.addRoundedRect(self.target.adjusted(-4, -4, 4, 4), 8, 8)
        p.fillPath(whole.subtracted(hole), QColor(0, 0, 0, 110))
        p.setPen(QPen(QColor("#5cc496"), 2.5))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(self.target.adjusted(-4, -4, 4, 4), 8, 8)


class TourCard(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("ExportCard")
        self.setFixedWidth(340)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 14, 14)
        lay.setSpacing(8)
        self.count = label("", section=True)
        lay.addWidget(self.count)
        self.title = QLabel()
        self.title.setObjectName("StepTitle")
        self.title.setStyleSheet("font-size: 12pt;")
        lay.addWidget(self.title)
        self.text = label("", wrap=True)
        lay.addWidget(self.text)
        row = QHBoxLayout()
        self.skip = QPushButton("Skip tour")
        self.skip.setObjectName("LinkButton")
        row.addWidget(self.skip)
        row.addStretch(1)
        self.back = QPushButton("Back")
        row.addWidget(self.back)
        self.next = QPushButton("Next")
        self.next.setObjectName("Primary")
        row.addWidget(self.next)
        lay.addLayout(row)


class Tour(QObject):
    """Runs the steps over `editor`, inside `host` (the window's central widget)."""
    finished = Signal()

    def __init__(self, host: QWidget, editor):
        super().__init__(host)
        self.host, self.ed = host, editor
        self.step = 0
        self.shade = Highlight(host)
        self.card = TourCard(host)
        self.card.skip.clicked.connect(self.end)
        self.card.back.clicked.connect(lambda: self.go(self.step - 1))
        self.card.next.clicked.connect(lambda: self.go(self.step + 1))
        editor.closed.connect(self.end)
        host.installEventFilter(self)
        self._done = False
        self._watched: list[QWidget] = []          # the step's target: the card follows it

    def start(self):
        self.go(0)

    def target(self, key: str) -> QWidget:
        ed = self.ed
        return {"canvas": ed.canvas, "side": ed.sec_style, "strip": ed.strip, "export": ed.export_button}[key]

    def go(self, n: int):
        if n >= len(STEPS):
            self.end()
            return
        self.step = max(0, n)
        key, title, text = STEPS[self.step]
        if key == "side":
            self.ed.side.ensureWidgetVisible(self.ed.sec_style)
        if key == "export":
            self.ed.select(("thumb", ""))
            self.ed.real_button.setChecked(True)
        c = self.card
        c.count.setText(f"TOUR · {self.step + 1} OF {len(STEPS)}")
        c.title.setText(title)
        c.text.setText(text)
        c.back.setVisible(self.step > 0)
        c.next.setText("Done" if self.step == len(STEPS) - 1 else "Next")
        self._watch([self.target(key), self.ed.real_button] if key == "export" else [self.target(key)])
        self.shade.show()
        c.show()
        self.place()
        c.next.setFocus()

    def target_rect(self) -> QRect:
        key = STEPS[self.step][0]
        w = self.target(key)
        rect = QRect(w.mapTo(self.host, QPoint(0, 0)), w.size())
        if key == "export":                     # the Real size button too
            b = self.ed.real_button
            rect = rect.united(QRect(b.mapTo(self.host, QPoint(0, 0)), b.size()))
        elif key == "side":
            view = self.ed.side.viewport()
            rect = rect.intersected(QRect(view.mapTo(self.host, QPoint(0, 0)), view.size()))
        return rect

    def place(self):
        if self._done:
            return
        self.shade.setGeometry(self.host.rect())
        self.shade.target = self.target_rect()
        self.shade.raise_()
        self.shade.update()
        c, t, area = self.card, self.shade.target, self.host.rect()
        c.adjustSize()
        gap = 16
        spots = [QPoint(t.left() - c.width() - gap, t.top()),            # left of it
                 QPoint(t.left(), t.bottom() + gap),                     # below
                 QPoint(t.left(), t.top() - c.height() - gap),           # above
                 QPoint(t.right() + gap, t.top()),                       # right
                 QPoint(t.left() + gap, t.bottom() - c.height() - gap)]  # inside, bottom-left
        if STEPS[self.step][0] == "canvas":         # beside the picture, over the side panel
            spots = [QPoint(t.right() + gap, t.top() + gap), QPoint(t.right() - c.width() - gap, t.top() + gap),
                     spots[-1]]
        if STEPS[self.step][0] == "export":
            spots.insert(0, QPoint(t.right() - c.width(), t.bottom() + gap))
        pos = next((s for s in spots if area.contains(QRect(s, c.size()))), spots[-1])
        pos.setX(min(max(pos.x(), 8), max(8, area.width() - c.width() - 8)))
        pos.setY(min(max(pos.y(), 8), max(8, area.height() - c.height() - 8)))
        c.move(pos)
        c.raise_()

    def _watch(self, widgets):
        for w in self._watched:
            w.removeEventFilter(self)
        self._watched = list(widgets)
        for w in self._watched:
            w.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Resize, QEvent.Move, QEvent.Show) and not self._done:
            self.place()
        return False

    def end(self):
        if self._done:
            return
        self._done = True
        self.host.removeEventFilter(self)
        self._watch([])
        try:
            self.ed.closed.disconnect(self.end)
        except (RuntimeError, TypeError):
            pass
        for w in (self.shade, self.card):
            w.hide()
            w.deleteLater()
        self.finished.emit()
