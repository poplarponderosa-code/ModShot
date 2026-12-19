"""The tour. On a first start ModShot asks what it will be used for (mods, maps,
assets, YouTube, the screenshot library) and shows only those tours. A tab whose
tour wasn't picked asks once, the first time it's opened. Help runs it all again.

The Mods and YouTube tours run over the real editor with a sample made from a plain
placeholder picture and a placeholder logo, never the user's own. The sample is
never saved and can't be exported, so nothing on disk changes.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import (QAbstractScrollArea, QApplication, QDialog, QFrame, QGraphicsDropShadowEffect, QGridLayout,
                               QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget)

from ..core import palettes, projects, youtube
from ..core.fonts import pick_default, split_key
from ..core.model import Crop
from ..resources import tour_picture_path
from .widgets import label

WELCOME = "welcome"             # in settings.tips_seen once the "what for?" question was answered
TOUR = "tour"                   # the first tour (2.0.0-phase4); kept so the tips reset leaves it alone
SAMPLE_NAME = "Your mod name"
SAMPLE_VIDEO = "Your video title"
TOUR_LOGO = "Tour logo"         # the placeholder logo's name while the sample is open

# What ModShot is used for: (key, title, description). Mods, maps and assets share the Mods tour.
USES = [
    ("mods", "Code mods", "A thumbnail and images for a mod's Paradox Mods page"),
    ("maps", "Maps", "Thumbnail, Preview Image and images, seen with the PDX badge and loading screen"),
    ("assets", "Assets", "Thumbnails and images for buildings, props and other assets"),
    ("youtube", "YouTube videos", "Video thumbnails: one picture, a split, strips or a grid"),
    ("library", "Screenshot library", "Sorting, backing up and clearing out your screenshots"),
]
AREA_OF = {"mods": "mods", "maps": "mods", "assets": "mods", "youtube": "youtube", "library": "library"}
AREAS = ("mods", "youtube", "library")          # the tours, in the order they run
AREA_NAMES = {"mods": "Mods", "youtube": "YouTube", "library": "Library"}


def seen_key(area: str) -> str:
    return f"tour.{area}"


def areas_for(uses) -> list[str]:
    """The tours for the chosen uses, in order."""
    wanted = {AREA_OF[u] for u in uses if u in AREA_OF}
    return [a for a in AREAS if a in wanted]


# -- the sample -------------------------------------------------------------------
def placeholder_logo(size: int = 512) -> Image.Image:
    """A plain round "LOGO" badge, like the PDX badge drawn on the canvas."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ring = size // 22
    d.ellipse([0, 0, size - 1, size - 1], fill=(235, 238, 242, 255))
    d.ellipse([ring, ring, size - 1 - ring, size - 1 - ring], fill=(31, 35, 41, 255))
    font = None
    for name in ("segoeuib.ttf", "C:/Windows/Fonts/segoeuib.ttf", "DejaVuSans-Bold.ttf"):
        try:
            font = ImageFont.truetype(name, size // 5)
            break
        except OSError:
            continue
    d.text((size / 2, size / 2), "LOGO", fill=(235, 238, 242, 255), font=font or ImageFont.load_default(size // 5),
           anchor="mm")
    return img


def _sample_brand(ctx):
    """The brand kit with the placeholder logo in place of the user's own."""
    return replace(ctx.settings.brand, logo_file=TOUR_LOGO, logo_outline=False)


def _font(ctx):
    fonts = ctx.fonts.fonts
    return split_key(fonts, pick_default(fonts))


def sample_mod(ctx, is_map: bool = True):
    """The Mods tour's sample: the placeholder picture as the thumbnail and two images."""
    family, style = _font(ctx)
    mod = projects.create(SAMPLE_NAME, "map" if is_map else "asset", _sample_brand(ctx), family, style)
    mod.palette = palettes.builtin()[0]         # so the Palette step has colours to show
    path = str(tour_picture_path())
    mod.thumb.shot = path
    mod.thumb.crop = Crop((1 - 0.5625) / 2, 0.0, 0.5625, 1.0)
    for crop in (Crop(), Crop(0.1, 0.1, 0.8, 0.8)):
        item = mod.add_preview(path)
        item.crop = crop
    return mod


def sample_youtube(ctx):
    """The YouTube tour's sample: one picture, the placeholder."""
    family, style = _font(ctx)
    yt = youtube.create(SAMPLE_VIDEO, _sample_brand(ctx), family, style)
    yt.palette = palettes.builtin()[0]
    yt.slot(0).shot = str(tour_picture_path())
    return yt


# -- the steps ----------------------------------------------------------------------
@dataclass
class Step:
    title: str
    text: str
    targets: Callable[[], list]                 # the widgets the step points at
    prepare: Callable[[], None] | None = None   # runs before the step shows
    spot: str = ""                              # "beside" (the canvas) or "under-right" (the top bar)


UNDO = " Made a mistake? Undo and Redo are at the top, or press Ctrl+Z."
CANVAS = ("Drag the title and the logo: they snap to the guides. Double-click text to type, drag a corner to "
          "resize, and drag the round handle to turn it. Drag the picture itself to move it inside the frame; "
          "scroll to zoom. Your own logo (from Settings) goes where the placeholder is.")


def _palette_step(ed) -> Step:
    return Step("Match colours with a palette",
                "Choose a popular palette or paste a Color Hunt link, and its colours show up in every colour picker. "
                "Nothing is recoloured until you press Apply palette, under Style.",
                lambda: [ed.palette_button])


def mods_steps(ed, is_map: bool) -> list[Step]:
    def thumb():
        ed.select(("thumb", ""))

    def export():
        thumb()
        ed.real_button.setChecked(True)

    steps = [
        Step("Edit on the picture", CANVAS, lambda: [ed.canvas], thumb, "beside"),
        Step("Pick a style, then change anything",
             "Clean, Banner, Framed and Label are starting points. Fonts, colours, outlines and the picture's light "
             "and colour are all here. There's no Save button: everything is saved as you go." + UNDO,
             lambda: [ed.sec_style], lambda: ed.side.ensureWidgetVisible(ed.sec_style)),
        _palette_step(ed),
        Step("The thumbnail and its images",
             "The thumbnail and up to 10 images are made together. "
             + ("For a map, the first image is the Preview Image. " if is_map else "")
             + "Drag to reorder; right-click an image to make it Branded, Caption or Plain.",
             lambda: [ed.strip]),
    ]
    if is_map:
        steps.append(Step(
            "Where a map's pictures appear",
            "In the game's Select Map list a PDX badge covers the thumbnail's corner, and the Preview Image becomes "
            "the blurred loading screen. These switches show what they cover, so nothing important hides there. They're never "
            "in the exported files.",
            lambda: [ed.guides_bar.badge_row, ed.guides_bar.loading_row], thumb))
    steps.append(Step(
        "See it small, then export",
        "Real size shows the thumbnail as big as it is in the Paradox Mods list. Export checks everything against "
        "Paradox Mods' rules and names the files for you. (The sample can't be exported.)",
        lambda: [ed.export_button, ed.real_button, ed.real], export, "under-right"))
    return steps


def youtube_steps(ed) -> list[Step]:
    def export():
        ed.real_button.setChecked(True)

    return [
        Step("Edit on the picture", CANVAS, lambda: [ed.canvas], None, "beside"),
        Step("One picture or several",
             "Split in two, Strips or Grid put several screenshots in one thumbnail. Click an empty part to pick "
             "each one, and choose the lines between them.",
             lambda: [ed.sec_split], lambda: ed.side.ensureWidgetVisible(ed.sec_split)),
        Step("Pick a style, then change anything",
             "Fonts, colours, outlines and the picture's light and colour are all here. Everything is saved as you "
             "go." + UNDO,
             lambda: [ed.sec_style], lambda: ed.side.ensureWidgetVisible(ed.sec_style)),
        _palette_step(ed),
        Step("See it small, then export",
             "Real size shows the thumbnail as big as it is in YouTube's search results, home page and suggested "
             "videos, with the video length on top. Export checks YouTube's rules and saves it to your YouTube "
             "folder. (The sample can't be exported.)",
             lambda: [ed.export_button, ed.real_button, ed.real], export, "under-right"),
    ]


def library_steps(lib) -> list[Step]:
    return [
        Step("Your screenshots, sorted",
             "Every screenshot in your Screenshots folder, sorted by what it was taken for: a PDX thumbnail, PDX "
             "images or YouTube. Exports shows what ModShot made; Used shows shots you've already used.",
             lambda: [lib.kind]),
        Step("Open, send, show",
             "Double-click a shot to put it in a mod or open its YouTube thumbnail. Right-click for more, such as "
             "showing the file in File Explorer.",
             lambda: [lib.browser]),
        Step("Back up and clear out",
             "Back up copies your screenshots to another folder and skips what's already there. Moving to the "
             "Recycle Bin always asks first.",
             lambda: [lib.backup_button, lib.recycle_button]),
    ]


# -- "What will you make?" ------------------------------------------------------------
class Tick(QWidget):
    """A round check mark, drawn (not a text character) so it's smooth at any screen scale."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.on = False
        self.setFixedSize(24, 24)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def set_on(self, on: bool):
        self.on = on
        self.update()

    def paintEvent(self, _):
        colours = QApplication.palette()            # the theme's
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ring = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        if not self.on:
            faint = QColor(colours.color(QPalette.PlaceholderText))
            faint.setAlphaF(0.6)
            p.setPen(QPen(faint, 1.5))
            p.drawEllipse(ring)
            return
        p.setPen(Qt.NoPen)
        p.setBrush(colours.color(QPalette.Highlight))
        p.drawEllipse(ring.adjusted(-0.75, -0.75, 0.75, 0.75))
        p.setPen(QPen(colours.color(QPalette.HighlightedText), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPolyline([QPointF(7.4, 12.5), QPointF(10.7, 15.7), QPointF(16.7, 8.9)])


class UseCard(QPushButton):
    """A big on/off card: a title, a line about it and a tick."""

    def __init__(self, title: str, text: str, parent=None):
        super().__init__(parent)
        self.setObjectName("UseCard")
        self.setCheckable(True)
        self.setAccessibleName(title)
        self.setMinimumSize(290, 92)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 12, 10)
        words = QVBoxLayout()
        words.setSpacing(2)
        head = QLabel(title)
        head.setObjectName("StepTitle")
        words.addWidget(head)
        words.addWidget(label(text, muted=True, wrap=True))
        lay.addLayout(words, 1)
        self.tick = Tick()
        lay.addWidget(self.tick, 0, Qt.AlignTop)
        for w in self.findChildren(QLabel):
            w.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.toggled.connect(self.tick.set_on)


class WelcomeDialog(QDialog):
    """Asks what ModShot will be used for. `uses` holds the answer after exec()."""

    def __init__(self, chosen, parent=None, first: bool = True):
        super().__init__(parent)
        self.setWindowTitle("Welcome to ModShot" if first else "Take the tour")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(10)
        head = QLabel("What will you make with ModShot?")
        head.setObjectName("StepTitle")
        head.setStyleSheet("font-size: 14pt;")
        lay.addWidget(head)
        lay.addWidget(label("Pick everything that fits. The tour shows only those parts; the others offer their own "
                            "tour the first time you open them.", muted=True, wrap=True))
        grid = QGridLayout()
        grid.setSpacing(10)
        self.cards: dict[str, UseCard] = {}
        for n, (key, title, text) in enumerate(USES):
            card = UseCard(title, text)
            card.setChecked(key in chosen)
            card.toggled.connect(self._sync)
            grid.addWidget(card, n // 2, n % 2)
            self.cards[key] = card
        lay.addLayout(grid)
        lay.addSpacing(6)
        row = QHBoxLayout()
        self.skip = QPushButton("Skip the tour")
        self.skip.setObjectName("LinkButton")
        self.skip.clicked.connect(self.reject)
        row.addWidget(self.skip)
        row.addStretch(1)
        row.addWidget(label("Help (?) shows it again.", muted=True))
        self.go = QPushButton("Show me around")
        self.go.setObjectName("Primary")
        self.go.clicked.connect(self.accept)
        row.addWidget(self.go)
        lay.addLayout(row)
        self._sync()

    @property
    def uses(self) -> list[str]:
        return [k for k, c in self.cards.items() if c.isChecked()]

    def _sync(self, *_):
        self.go.setEnabled(bool(self.uses))


# -- the overlay ----------------------------------------------------------------------
class Highlight(QWidget):
    """Dims everything but the step's target and rings it. Clicks go through."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.target = QRect()               # all of the step's targets together (for placing the card)
        self.holes: list[QRect] = []        # each target, lit and ringed on its own

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        whole = QPainterPath()
        whole.addRect(self.rect())
        holes = QPainterPath()
        holes.setFillRule(Qt.WindingFill)
        for r in self.holes:
            holes.addRoundedRect(r.adjusted(-4, -4, 4, 4), 8, 8)
        p.fillPath(whole.subtracted(holes), QColor(0, 0, 0, 140))
        p.setPen(QPen(QColor("#5cc496"), 2.5))
        p.setBrush(Qt.NoBrush)
        p.drawPath(holes.simplified())


class TourCard(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("TourCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(350)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(40)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 170))
        self.setGraphicsEffect(shadow)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 16, 16)
        lay.setSpacing(8)
        self.count = QLabel()
        self.count.setObjectName("TourCount")
        lay.addWidget(self.count)
        self.title = QLabel()
        self.title.setObjectName("StepTitle")
        self.title.setStyleSheet("font-size: 12.5pt;")
        self.title.setWordWrap(True)
        lay.addWidget(self.title)
        self.text = label("", wrap=True)
        lay.addWidget(self.text)
        lay.addSpacing(6)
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

    def fit(self):
        """As tall as its text needs. (Qt alone guesses a wrapped label's height, and cut long steps off.)"""
        lay = self.layout()
        m = lay.contentsMargins()
        for lb in (self.title, self.text):
            lb.ensurePolished()
            lb.setMinimumHeight(0)              # heightForWidth never goes below it: the last step's height
            edges = self.width() - self.contentsRect().width()      # the card's own border
            lb.setFixedHeight(lb.heightForWidth(self.width() - edges - m.left() - m.right()))
        lay.invalidate()
        lay.activate()
        self.resize(self.width(), lay.sizeHint().height())


class Tour(QObject):
    """Runs `steps` inside `host` (the window's central widget). `ends_on` (a signal,
    e.g. the editor closing) ends it too. `skipped` is True when Skip ended it."""
    finished = Signal()

    def __init__(self, host: QWidget, name: str, steps: list[Step], ends_on=None):
        super().__init__(host)
        self.host, self.name, self.steps = host, name, steps
        self.step = 0
        self.skipped = False
        self.shade = Highlight(host)
        self.card = TourCard(host)
        self.card.skip.clicked.connect(self._skip)
        self.card.back.clicked.connect(lambda: self.go(self.step - 1))
        self.card.next.clicked.connect(lambda: self.go(self.step + 1))
        self._ends_on = ends_on
        if ends_on is not None:
            ends_on.connect(self._skip)
        host.installEventFilter(self)
        self._done = False
        self._watched: list[QWidget] = []          # the step's targets: the card follows them

    def start(self):
        self.go(0)

    def go(self, n: int):
        if n >= len(self.steps):
            self.end()
            return
        self.step = max(0, n)
        s = self.steps[self.step]
        if s.prepare:
            s.prepare()
        c = self.card
        c.count.setText(f"{self.name.upper()} TOUR · {self.step + 1} OF {len(self.steps)}")
        c.title.setText(s.title)
        c.text.setText(s.text)
        c.back.setVisible(self.step > 0)
        c.next.setText("Done" if self.step == len(self.steps) - 1 else "Next")
        self._watch(s.targets())
        self.shade.show()
        c.show()
        self.place()
        c.next.setFocus()

    def target_rect(self) -> QRect:
        rect = QRect()
        for r in self.target_rects():
            rect = rect.united(r) if not rect.isNull() else r
        return rect

    def target_rects(self) -> list[QRect]:
        rects = []
        for w in self.steps[self.step].targets():
            if not w.isVisible():
                continue
            r = QRect(w.mapTo(self.host, QPoint(0, 0)), w.rect().size())    # (RealSizeCard has its own size())
            view = _scroll_view(w)                  # in a scrolling panel: only the part that shows
            if view is not None:
                r = r.intersected(QRect(view.mapTo(self.host, QPoint(0, 0)), view.size()))
            rects.append(r)
        return rects

    def place(self):
        if self._done:
            return
        self.shade.setGeometry(self.host.rect())
        self.shade.holes = self.target_rects()
        self.shade.target = self.target_rect()
        self.shade.raise_()
        self.shade.update()
        c, t, area = self.card, self.shade.target, self.host.rect()
        c.fit()
        gap = 18
        spots = [QPoint(t.left() - c.width() - gap, t.top()),            # left of it
                 QPoint(t.left(), t.bottom() + gap),                     # below
                 QPoint(t.left(), t.top() - c.height() - gap),           # above
                 QPoint(t.right() + gap, t.top()),                       # right
                 QPoint(t.left() + gap, t.bottom() - c.height() - gap)]  # inside, bottom-left
        spot = self.steps[self.step].spot
        if spot == "beside":                        # beside the picture, over the side panel
            spots = [QPoint(t.right() + gap, t.top() + gap), QPoint(t.right() - c.width() - gap, t.top() + gap),
                     spots[-1]]
        elif spot == "under-right":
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
        if event.type() in (QEvent.Resize, QEvent.Move, QEvent.Show, QEvent.Hide) and not self._done:
            self.place()
        return False

    def _skip(self, *_):
        self.skipped = True
        self.end()

    def end(self, *_):
        if self._done:
            return
        self._done = True
        self.host.removeEventFilter(self)
        self._watch([])
        if self._ends_on is not None:
            try:
                self._ends_on.disconnect(self._skip)
            except (RuntimeError, TypeError):
                pass
        for w in (self.shade, self.card):
            w.hide()
            w.deleteLater()
        self.finished.emit()


def _scroll_view(w: QWidget) -> QWidget | None:
    p = w.parentWidget()
    while p is not None:
        if isinstance(p, QAbstractScrollArea):
            return p.viewport()
        p = p.parentWidget()
    return None
