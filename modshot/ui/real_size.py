"""Real-size preview: the thumbnail at the size people see it, in a small card over
the canvas.

- Paradox Mods list: 218 × 218 at 1920 px wide (measured on the site; Paradox
  publishes no size), adjustable because it changes with the window.
- YouTube (third-party measurements; YouTube publishes none): search results on a
  computer about 360 × 202, the home page about 320 × 180, suggested videos about
  168 × 94.

Sizes are in Windows' own pixels (as a browser uses them), so the card shows what a
browser on this screen would.
"""
from __future__ import annotations

from PIL import Image
from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout

from .widgets import NumberBox, pil_to_qimage

PDX = "pdx"
PDX_RANGE = (120, 340)
YOUTUBE_PLACES = [("search", "YouTube search", (360, 202)), ("home", "YouTube home page", (320, 180)),
                  ("suggested", "Suggested videos", (168, 94))]
PDX_BG, YOUTUBE_BG = "#1b1e23", "#0f0f0f"


def pdx_place(px: int) -> tuple[str, str, tuple[int, int]]:
    return PDX, "Paradox Mods list", (px, px)


class RealSizeCard(QFrame):
    """Shows one image at a real size. The editor renders it; `changed` asks for a new one."""
    changed = Signal()
    closed = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("RealSize")
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 8, 12)
        lay.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(6)
        title = QLabel("Real size")
        title.setStyleSheet("font-weight: 600; color: #eceef1;")
        top.addWidget(title)
        self.place_box = QComboBox()
        self.place_box.setAccessibleName("Where it's shown")
        self.place_box.activated.connect(lambda _i: self.changed.emit())
        top.addWidget(self.place_box, 1)
        self.px = NumberBox(*PDX_RANGE, " px", "Size in the list")
        self.px.setFixedWidth(64)
        self.px.setToolTip("How big Paradox Mods shows thumbnails in its list. 218 px is the size on a 1920 px "
                           "wide window; it changes with the window.")
        self.px.committed.connect(lambda _v: self.changed.emit())
        top.addWidget(self.px)
        close = QToolButton()                   # the card is dark in both themes, so a light cross
        close.setText("✕")
        close.setToolTip("Close the real-size preview")
        close.setAccessibleName("Close the real-size preview")
        close.setStyleSheet("QToolButton { color: #eceef1; background: transparent; border: none; font-size: 11pt;"
                            " padding: 2px 6px; } QToolButton:hover { background: #2c3138; border-radius: 6px; }")
        close.clicked.connect(self.close_card)
        top.addWidget(close)
        lay.addLayout(top)
        self.picture = QLabel()
        self.picture.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        lay.addWidget(self.picture)
        self.caption = QLabel()
        self.caption.setStyleSheet("color: #f1f1f1; font-weight: 600;")
        self.caption.setWordWrap(True)
        lay.addWidget(self.caption)
        self.sub = QLabel()
        self.sub.setStyleSheet("color: #a8adb5;")
        lay.addWidget(self.sub)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: #c9ced6;")
        self.note.setFixedWidth(260)
        lay.addWidget(self.note)
        self._places: list[tuple[str, str, tuple[int, int]]] = []
        self._youtube = False
        parent.installEventFilter(self)
        self.hide()

    # -- state ------------------------------------------------------------------
    def set_places(self, places, current: str, pdx_px: int):
        """`places`: (key, name, (w, h)); none means there's no small size to check."""
        self._places = list(places)
        self.place_box.blockSignals(True)
        self.place_box.clear()
        for key, text, (w, h) in self._places:
            self.place_box.addItem(text if key == PDX else f"{text} · {w} × {h}", key)
        i = self.place_box.findData(current)
        self.place_box.setCurrentIndex(max(0, i))
        self.place_box.blockSignals(False)
        self.place_box.setVisible(bool(self._places))
        self.px.set_quiet(pdx_px)
        self.px.setVisible(self.key() == PDX)

    def key(self) -> str:
        return self.place_box.currentData() or ""

    def size(self) -> tuple[int, int] | None:
        if self.key() == PDX:
            return self.px.value(), self.px.value()
        return next((s for k, _t, s in self._places if k == self.key()), None)

    def show_note(self, text: str):
        for w in (self.picture, self.caption, self.sub):
            w.hide()
        self.note.setText(text)
        self.note.show()
        self.px.setVisible(False)
        self._restyle(PDX_BG)
        self._place()

    def show_image(self, img: Image.Image, dpr: float, name: str, sub: str = ""):
        """`img` is already at the real size times `dpr`."""
        pm = QPixmap.fromImage(pil_to_qimage(img))
        youtube = self.key() != PDX
        if youtube:
            self._duration(pm, dpr)
        pm.setDevicePixelRatio(dpr)
        self.picture.setPixmap(pm)
        self.picture.setFixedSize(int(round(img.width / dpr)), int(round(img.height / dpr)))
        w = self.picture.width()
        self.caption.setText(name)
        self.caption.setFixedWidth(max(w, 160))
        self.sub.setText(sub)
        self.sub.setVisible(bool(sub))
        self.picture.show()
        self.caption.show()
        self.note.hide()
        self.px.setVisible(self.key() == PDX)
        self._restyle(YOUTUBE_BG if youtube else PDX_BG)
        self._place()

    @staticmethod
    def _duration(pm: QPixmap, dpr: float):
        """YouTube's video length, as it sits on the thumbnail."""
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont()
        f.setPixelSize(int(12 * dpr))
        f.setBold(True)
        p.setFont(f)
        text = "12:34"
        tw, th = p.fontMetrics().horizontalAdvance(text) + 8 * dpr, 18 * dpr
        box = QRectF(pm.width() - tw - 6 * dpr, pm.height() - th - 6 * dpr, tw, th)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 205))
        p.drawRoundedRect(box, 4 * dpr, 4 * dpr)
        p.setPen(QColor("#ffffff"))
        p.drawText(box, Qt.AlignCenter, text)
        p.end()

    def _restyle(self, bg: str):
        self.setStyleSheet(f"QFrame#RealSize {{ background: {bg}; border: 1px solid #3a3f47; border-radius: 10px; }}")

    def close_card(self):
        self.hide()
        self.closed.emit()

    def open(self):
        self.show()
        self.raise_()
        self._place()

    def _place(self):
        self.adjustSize()
        p = self.parentWidget()
        self.move(max(0, p.width() - self.width() - 14), 14)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize and self.isVisible():
            self._place()
        return False
