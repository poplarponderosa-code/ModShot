"""Small reusable widgets: toggle switch, colour button, slider row, step card."""
from __future__ import annotations

from PIL import Image
from PySide6.QtCore import (QEvent, QObject, QPoint, QPropertyAnimation, QRect, QRectF, QSize, Qt,
                            Signal, Property)
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QButtonGroup,
                               QColorDialog, QComboBox, QFrame, QHBoxLayout, QLabel, QLayout,
                               QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QVBoxLayout,
                               QWidget)

_ICON_FONT: QFont | None = None


def icon_font() -> QFont:
    """Windows icon font (created lazily: QFont needs the QApplication to exist)."""
    global _ICON_FONT
    if _ICON_FONT is None:
        _ICON_FONT = QFont()
        _ICON_FONT.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
        _ICON_FONT.setPointSize(12)
    return _ICON_FONT

GLYPH = {
    "refresh": "", "settings": "", "sun": "", "moon": "",
    "down": "", "up": "", "check": "", "add": "", "delete": "",
    "folder": "", "new": "",
}


def pil_to_qimage(img: Image.Image) -> QImage:
    img = img.convert("RGBA")
    data = img.tobytes("raw", "RGBA")
    q = QImage(data, img.width, img.height, img.width * 4, QImage.Format_RGBA8888)
    return q.copy()  # detach from the Python buffer


def pil_to_pixmap(img: Image.Image) -> QPixmap:
    return QPixmap.fromImage(pil_to_qimage(img))


def label(text: str = "", *, muted=False, section=False, field=False, wrap=False) -> QLabel:
    lb = QLabel(text)
    if muted:
        lb.setProperty("muted", True)
    if section:
        lb.setProperty("section", True)
    if field:
        lb.setProperty("fieldlabel", True)
    lb.setWordWrap(wrap)
    return lb


def icon_button(glyph: str, tooltip: str) -> QPushButton:
    b = QPushButton(GLYPH.get(glyph, glyph))
    b.setObjectName("IconButton")
    b.setFont(icon_font())
    b.setToolTip(tooltip)
    b.setAccessibleName(tooltip)
    b.setCursor(Qt.PointingHandCursor)
    b.setFixedSize(40, 40)
    return b


def repolish(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()


class ToggleSwitch(QAbstractButton):
    """An on/off switch."""

    def __init__(self, checked=False, accessible_name="", parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(42, 24)
        self.setAccessibleName(accessible_name)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(120)
        self.toggled.connect(self._animate)
        self.on_color = QColor("#5cc496")
        self.off_color = QColor("#4a515c")

    def set_colors(self, on: str, off: str):
        self.on_color, self.off_color = QColor(on), QColor(off)
        self.update()

    def _animate(self, checked):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def get_knob(self):
        return self._pos

    def set_knob(self, v):
        self._pos = v
        self.update()

    knob = Property(float, get_knob, set_knob)

    def setChecked(self, checked):  # keep knob in sync without animation
        super().setChecked(checked)
        self._pos = 1.0 if checked else 0.0
        self.update()

    def sizeHint(self):
        return QSize(42, 24)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        track = self.on_color if self.isChecked() else self.off_color
        if not self.isEnabled():
            track = QColor(track)
            track.setAlphaF(0.4)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 12, 12)
        p.setBrush(QColor("#ffffff"))
        x = 3 + self._pos * (self.width() - 24)
        p.drawEllipse(QRectF(x, 3, 18, 18))


class ColorButton(QPushButton):
    """A swatch that opens a colour picker."""
    colorChanged = Signal(str)

    def __init__(self, color="#FFFFFF", accessible_name="Colour", parent=None):
        super().__init__(parent)
        self.setFixedSize(30, 30)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(accessible_name)
        self.setToolTip(accessible_name)
        self._color = color
        self._apply()
        self.clicked.connect(self._pick)

    def color(self) -> str:
        return self._color

    def set_color(self, color: str):
        self._color = color
        self._apply()

    def _apply(self):
        self.setStyleSheet(f"QPushButton {{ background: {self._color}; border: 1px solid #8a919c;"
                           f" border-radius: 6px; padding: 0; }}")

    def _pick(self):
        c = QColorDialog.getColor(QColor(self._color), self.window(), self.accessibleName())
        if c.isValid():
            self._color = c.name().upper()
            self._apply()
            self.colorChanged.emit(self._color)


class SliderRow(QWidget):
    """Label on the left, value on the right, slider underneath."""
    valueChanged = Signal(int)

    def __init__(self, text, lo, hi, value, fmt=lambda v: str(v), parent=None):
        super().__init__(parent)
        self._fmt = fmt
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        top = QHBoxLayout()
        self.title = QLabel(text)
        self.value_label = label(fmt(value), muted=True)
        top.addWidget(self.title)
        top.addStretch(1)
        top.addWidget(self.value_label)
        lay.addLayout(top)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(lo, hi)
        self.slider.setValue(value)
        self.slider.setAccessibleName(text)
        self.slider.valueChanged.connect(self._changed)
        lay.addWidget(self.slider)

    def _changed(self, v):
        self.value_label.setText(self._fmt(v))
        self.valueChanged.emit(v)

    def value(self) -> int:
        return self.slider.value()

    def set_value(self, v: int):
        self.slider.blockSignals(True)
        self.slider.setValue(int(v))
        self.slider.blockSignals(False)
        self.value_label.setText(self._fmt(self.slider.value()))

    def set_format(self, fmt):
        self._fmt = fmt
        self.value_label.setText(fmt(self.slider.value()))


class Segmented(QWidget):
    """A row of mutually exclusive buttons."""
    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], value: str, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons = {}
        for key, text in options:
            b = QPushButton(text)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(key == value)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)

    def set_value(self, key):
        b = self.buttons.get(key)
        if b:
            b.setChecked(True)

    def value(self) -> str:
        for key, b in self.buttons.items():
            if b.isChecked():
                return key
        return next(iter(self.buttons), "")


class SwitchRow(QWidget):
    """Label · optional extra widgets · switch."""

    def __init__(self, text, checked, extras=(), parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(8)
        self.title = QLabel(text)
        lay.addWidget(self.title, 1)
        for w in extras:
            lay.addWidget(w)
        self.switch = ToggleSwitch(checked, text)
        lay.addWidget(self.switch)


class StepCard(QFrame):
    """A collapsible step: badge, title, one-line summary, chevron; body underneath."""
    headerClicked = Signal()

    def __init__(self, number: int, title: str, parent=None):
        super().__init__(parent)
        self.setObjectName("StepCard")
        self.setProperty("open", False)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.header = QPushButton()
        self.header.setObjectName("StepHeaderBtn")
        self.header.setFlat(True)
        self.header.setCursor(Qt.PointingHandCursor)
        self.header.setStyleSheet("QPushButton#StepHeaderBtn { background: transparent; border: none;"
                                  " text-align: left; padding: 0; }")
        self.header.setMinimumHeight(58)
        self.header.setAccessibleName(f"Step {number}: {title}")
        hl = QHBoxLayout(self.header)
        hl.setContentsMargins(14, 8, 14, 8)
        hl.setSpacing(12)
        self.badge = QLabel(str(number))
        self.badge.setObjectName("Badge")
        self.badge.setAlignment(Qt.AlignCenter)
        hl.addWidget(self.badge)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        self.title = QLabel(title)
        self.title.setObjectName("StepTitle")
        self.summary = QLabel("")
        self.summary.setObjectName("StepSummary")
        self.summary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        texts.addWidget(self.title)
        texts.addWidget(self.summary)
        hl.addLayout(texts, 1)
        self.chevron = QLabel(GLYPH["down"])
        self.chevron.setFont(icon_font())
        hl.addWidget(self.chevron)
        for w in (self.badge, self.title, self.summary, self.chevron):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.header.clicked.connect(self.headerClicked)
        outer.addWidget(self.header)

        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(14, 0, 14, 14)
        self.body_layout.setSpacing(10)
        self.body.setVisible(False)
        outer.addWidget(self.body)

    def set_open(self, is_open: bool):
        self.body.setVisible(is_open)
        self.chevron.setText(GLYPH["up"] if is_open else GLYPH["down"])
        self.setProperty("open", is_open)
        repolish(self)

    def is_open(self) -> bool:
        return self.body.isVisible()

    def set_summary(self, text: str):
        self.summary.setText(text)
        self.summary.setToolTip(text)

    def add(self, w):
        if isinstance(w, QWidget):
            self.body_layout.addWidget(w)
        else:
            self.body_layout.addLayout(w)
        return w


class Collapsible(QWidget):
    """'More options' expander inside a step."""

    def __init__(self, text="More options", parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.button = QPushButton(f"{text}  ▾")
        self.button.setObjectName("LinkButton")
        self.button.setCheckable(True)
        self.button.setCursor(Qt.PointingHandCursor)
        self._text = text
        self.content = QWidget()
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(6)
        self.content.setVisible(False)
        self.button.toggled.connect(self._toggle)
        lay.addWidget(self.button)
        lay.addWidget(self.content)

    def _toggle(self, on):
        self.content.setVisible(on)
        self.button.setText(f"{self._text}  {'▴' if on else '▾'}")

    def add(self, w):
        if isinstance(w, QWidget):
            self.content_layout.addWidget(w)
        else:
            self.content_layout.addLayout(w)
        return w


def hline() -> QFrame:
    f = QFrame()
    f.setFrameShape(QFrame.HLine)
    f.setStyleSheet("color: rgba(128,128,128,0.35);")
    return f


class FlowLayout(QLayout):
    """Lays widgets out left to right and wraps to a new row when out of room."""

    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._layout(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._layout(rect, apply=True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def clear(self):
        while self._items:
            item = self._items.pop()
            w = item.widget()
            if w:
                w.deleteLater()
        self.invalidate()

    def _layout(self, rect, apply):
        x, y, row_h = rect.x(), rect.y(), 0
        for item in self._items:
            hint = item.sizeHint()
            if x + hint.width() > rect.right() + 1 and row_h > 0:
                x = rect.x()
                y += row_h + self._spacing
                row_h = 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._spacing
            row_h = max(row_h, hint.height())
        return y + row_h - rect.y()


class WheelGuard(QObject):
    """Stops the mouse wheel from changing sliders, number boxes and dropdowns
    you're only scrolling past. They react to the wheel only after a click
    gives them focus; otherwise the wheel scrolls the panel as expected."""

    GUARDED = (QSlider, QAbstractSpinBox, QComboBox)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel and isinstance(obj, self.GUARDED) and not obj.hasFocus():
            w = obj.parentWidget()
            while w is not None and not isinstance(w, QScrollArea):
                w = w.parentWidget()
            if w is not None:
                QApplication.sendEvent(w.verticalScrollBar(), event)
            return True
        return False


class RotationRow(QWidget):
    """Rotation slider: snaps to 5° steps; hold Shift for any angle."""
    valueChanged = Signal(float)

    def __init__(self, text="Rotation", parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.row = SliderRow(text, -180, 180, 0, lambda v: f"{v}°")
        self.row.slider.setToolTip("Snaps to 5° steps. Hold Shift for any angle.")
        self.row.valueChanged.connect(self._changed)
        lay.addWidget(self.row, 1)
        reset = QPushButton("0°")
        reset.setToolTip("Straighten")
        reset.setAccessibleName("Reset rotation")
        reset.setFixedWidth(44)
        reset.clicked.connect(lambda: self._changed(0, force=True))
        lay.addWidget(reset, 0, Qt.AlignBottom)

    def _changed(self, v, force=False):
        from ..core.model import snap_angle
        free = bool(QApplication.keyboardModifiers() & Qt.ShiftModifier) and not force
        a = snap_angle(float(v), free=free)
        if int(round(a)) != self.row.value() or force:
            self.row.set_value(int(round(a)))
        self.valueChanged.emit(a)

    def set_value(self, deg: float):
        self.row.set_value(int(round(deg)))


class LayerOrderRow(QWidget):
    """'Layer order: Bring to front · Send to back'."""
    front = Signal()
    back = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(QLabel("Layer order"))
        lay.addStretch(1)
        f = QPushButton("Bring to front")
        f.clicked.connect(self.front)
        b = QPushButton("Send to back")
        b.clicked.connect(self.back)
        lay.addWidget(f)
        lay.addWidget(b)


class UndoBar(QWidget):
    """↶ ↷ buttons for a preview's toolbar."""
    undo = Signal()
    redo = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.undo_btn = QPushButton("↶ Undo")
        self.undo_btn.setToolTip("Undo (Ctrl+Z)")
        self.undo_btn.clicked.connect(self.undo)
        self.redo_btn = QPushButton("↷ Redo")
        self.redo_btn.setToolTip("Redo (Ctrl+Y)")
        self.redo_btn.clicked.connect(self.redo)
        lay.addWidget(self.undo_btn)
        lay.addWidget(self.redo_btn)

    def set_state(self, can_undo: bool, can_redo: bool):
        self.undo_btn.setEnabled(can_undo)
        self.redo_btn.setEnabled(can_redo)


class SizePicker(QWidget):
    """Export size: a dropdown of the tab's sizes plus "Custom…", which shows
    width × height boxes. Used by every Export section so they work the same."""
    changed = Signal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.addWidget(QLabel("Size"))
        self.box = QComboBox()
        self.box.setAccessibleName("Export size")
        self.box.currentIndexChanged.connect(self._picked)
        top.addWidget(self.box, 1)
        lay.addLayout(top)
        self.custom = QWidget()
        cl = QHBoxLayout(self.custom)
        cl.setContentsMargins(0, 0, 0, 0)
        self.w = QSpinBox()
        self.h = QSpinBox()
        for sb, name in ((self.w, "Width"), (self.h, "Height")):
            sb.setRange(64, 8192)
            sb.setButtonSymbols(QAbstractSpinBox.NoButtons)   # type the number; no tiny arrows
            sb.setAccessibleName(name)
            sb.valueChanged.connect(self._typed)
        cl.addWidget(self.w)
        cl.addWidget(QLabel("×"))
        cl.addWidget(self.h)
        cl.addStretch(1)
        self.custom.setVisible(False)
        lay.addWidget(self.custom)
        self._quiet = False

    def set_options(self, options, current: tuple[int, int] | None = None):
        """options: [(text, w, h)]. "Custom…" is added at the end."""
        self._quiet = True
        self.box.clear()
        for text, w, h in options:
            self.box.addItem(text, (w, h))
        self.box.addItem("Custom…", None)
        self._quiet = False
        if current:
            self.set_value(*current)
        else:
            self.box.setCurrentIndex(0)

    def set_value(self, w: int, h: int):
        self._quiet = True
        idx = self.box.findData((w, h))
        if idx < 0:
            idx = self.box.count() - 1
        self.box.setCurrentIndex(idx)
        for sb, v in ((self.w, w), (self.h, h)):
            sb.blockSignals(True)
            sb.setValue(v)
            sb.blockSignals(False)
        self.custom.setVisible(self.box.currentData() is None)
        self._quiet = False

    def value(self) -> tuple[int, int]:
        data = self.box.currentData()
        return tuple(data) if data else (self.w.value(), self.h.value())

    def _picked(self, _):
        data = self.box.currentData()
        self.custom.setVisible(data is None)
        if data:
            for sb, v in ((self.w, data[0]), (self.h, data[1])):
                sb.blockSignals(True)
                sb.setValue(v)
                sb.blockSignals(False)
        if not self._quiet:
            self.changed.emit(*self.value())

    def _typed(self, _):
        if not self._quiet and self.box.currentData() is None:
            self.changed.emit(*self.value())


# ---------------------------------------------------------------------------
# 2.0: fonts and usual colours
# ---------------------------------------------------------------------------

def set_usual_colours(colours: list[str]) -> None:
    """Show the brand kit's usual colours as custom colours in every colour picker."""
    for i in range(16):
        c = colours[i] if i < len(colours) else "#FFFFFF"
        QColorDialog.setCustomColor(i, QColor(c))


class FontCombo(QComboBox):
    """Installed fonts by display name, each shown in its own font. Type to search."""
    fontChosen = Signal(str, str)      # family, style

    def __init__(self, fonts, accessible_name="Font", parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QCompleter
        self.fonts = fonts                   # FontResolver
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.setMaxVisibleItems(16)
        self.setAccessibleName(accessible_name)
        self.setMinimumWidth(200)
        for key, entry in fonts.fonts.items():
            self.addItem(key)
            f = QFont()
            if len(entry) >= 5:
                f.setFamily(entry[3])
                f.setStyleName(entry[4])
            f.setPointSize(11)
            self.setItemData(self.count() - 1, f, Qt.FontRole)
        comp = QCompleter([self.itemText(i) for i in range(self.count())], self)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchContains)
        self.setCompleter(comp)
        self.activated.connect(self._emit)
        self.lineEdit().editingFinished.connect(self._typed)

    def _emit(self, *_):
        key = self.currentText()
        if key in self.fonts.fonts:
            from ..core.fonts import split_key
            self.fontChosen.emit(*split_key(self.fonts.fonts, key))

    def _typed(self):
        i = self.findText(self.currentText(), Qt.MatchFixedString)
        if i >= 0:
            self.setCurrentIndex(i)
            self._emit()

    def set_font(self, family: str, style: str) -> None:
        key = self.fonts.lookup(family, style)[0]
        self.blockSignals(True)
        i = self.findText(key)
        if i >= 0:
            self.setCurrentIndex(i)
        else:
            self.setEditText(f"{family} {style}".strip())
        self.blockSignals(False)


class ColourRow(QWidget):
    """The usual colours: swatches to change, + to add (up to 8), right-click to remove."""
    changed = Signal(list)

    def __init__(self, colours: list[str], parent=None):
        super().__init__(parent)
        self._colours = list(colours)
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(6)
        self._build()

    def colours(self) -> list[str]:
        return list(self._colours)

    def _build(self):
        while self._lay.count():
            w = self._lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        for i, c in enumerate(self._colours):
            b = ColorButton(c, f"Usual colour {i + 1}. Right-click to remove.")
            b.colorChanged.connect(lambda col, k=i: self._set(k, col))
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda _p, k=i: self._remove(k))
            self._lay.addWidget(b)
        if len(self._colours) < 8:
            add = QPushButton("+")
            add.setFixedSize(30, 30)
            add.setToolTip("Add a usual colour")
            add.setAccessibleName("Add a usual colour")
            add.clicked.connect(self._add)
            self._lay.addWidget(add)
        self._lay.addStretch(1)

    def _set(self, i, col):
        self._colours[i] = col
        self.changed.emit(self.colours())

    def _remove(self, i):
        if len(self._colours) > 1:
            del self._colours[i]
            self._build()
            self.changed.emit(self.colours())

    def _add(self):
        c = QColorDialog.getColor(QColor("#FFFFFF"), self.window(), "Add a usual colour")
        if c.isValid():
            self._colours.append(c.name().upper())
            self._build()
            self.changed.emit(self.colours())
