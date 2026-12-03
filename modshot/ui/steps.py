"""The step panels of the Thumbnail tab: Image, Crop, Logo, Text, Border, Export.

Each panel edits the shared ThumbnailProject in place and emits `changed`.
`load()` refreshes the controls from the project without emitting.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (QComboBox, QCompleter, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPlainTextEdit,
                               QListView, QListWidget, QListWidgetItem, QPushButton, QSpinBox,
                               QVBoxLayout, QWidget)

from ..core import files
from ..core.model import (ANCHORS, ANCHOR_NAMES, THUMB_FORMAT, THUMB_HEIGHT, THUMB_WIDTH, LogoLayer,
                          bring_to_front, send_to_back,
                          TextLine, ThumbnailProject)
from .widgets import (Collapsible, ColorButton, SizePicker, FlowLayout, LayerOrderRow, RotationRow, Segmented,
                      SliderRow, SwitchRow, hline,
                      label, pil_to_pixmap)
from .workers import Job, gallery_thumb


def _px(v):
    return f"{v} px"


class Panel(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project: ThumbnailProject | None = None
        self._loading = False
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(10)

    def emit(self):
        if not self._loading:
            self.changed.emit()

    def set_project(self, project: ThumbnailProject):
        self.project = project
        self._loading = True
        try:
            self.load()
        finally:
            self._loading = False

    def load(self):
        pass

    def summary(self) -> str:
        return ""


# ---------------------------------------------------------------------------
# 1. Image
# ---------------------------------------------------------------------------

class ImagePanel(Panel):
    imageChosen = Signal(str)
    viewChanged = Signal(str, str, bool)   # view, sort, hide_exports
    iconSizeChanged = Signal(int)

    def __init__(self, pool: QThreadPool, cache: Path, view="gallery", sort="date_desc",
                 hide_exports=True, parent=None, icon_size: int = 112):
        super().__init__(parent)
        self.icon_w = max(64, min(240, int(icon_size)))
        self.pool = pool
        self.cache = cache
        self.entries: list[files.ImageEntry] = []
        self.current_path = ""
        self._items: dict[str, QListWidgetItem] = {}
        self._thumbs: dict[str, object] = {}

        row = QHBoxLayout()
        self.view = Segmented([("list", "List"), ("gallery", "Gallery")], view)
        self.view.changed.connect(self._set_view)
        row.addWidget(self.view)
        self.sort = QComboBox()
        self.sort.setAccessibleName("Sort screenshots")
        for key, (text, _) in files.SORTS.items():
            self.sort.addItem(text, key)
        self.sort.setCurrentIndex(max(0, self.sort.findData(sort)))
        self.sort.currentIndexChanged.connect(self._resort)
        row.addWidget(self.sort, 1)
        self.lay.addLayout(row)

        self.size_row = SliderRow("Thumbnail size", 64, 240, self.icon_w, lambda v: f"{v} px")
        self.size_row.valueChanged.connect(self._icon_size)
        self.lay.addWidget(self.size_row)
        self.hide = SwitchRow("Hide exports (Thumbnail_, Preview_, YouTube_ and drafts)", hide_exports)
        self.hide.switch.toggled.connect(self._resort)
        self.lay.addWidget(self.hide)

        self.list = QListWidget()
        self.list.setMinimumHeight(260)
        self.list.setAccessibleName("Screenshots")
        self.list.currentItemChanged.connect(self._picked)
        self.lay.addWidget(self.list)
        self.count = label("", muted=True)
        self.lay.addWidget(self.count)
        self._apply_view(view)

    # view / sort
    def _set_view(self, view):
        self._apply_view(view)
        self._emit_view()

    def _apply_view(self, view):
        self._view = view
        self.size_row.setVisible(view == "gallery")
        # Uniform sizes measure only the first item, often before its thumbnail has
        # loaded, which squashed every gallery tile to one line. The grid sets the size.
        self.list.setUniformItemSizes(view != "gallery")
        if view == "gallery":
            w = self.icon_w
            self.list.setViewMode(QListView.IconMode)
            self.list.setIconSize(QSize(w, int(w * 9 / 16)))
            self.list.setGridSize(QSize(w + 10, int(w * 9 / 16) + 33))
            self.list.setResizeMode(QListView.Adjust)
            self.list.setMovement(QListView.Static)
            self.list.setWordWrap(True)
        else:
            self.list.setViewMode(QListView.ListMode)
            self.list.setIconSize(QSize(64, 36))
            self.list.setGridSize(QSize())
            self.list.setWordWrap(False)
        for item in self._items.values():
            item.setText(self._item_text(item.data(Qt.UserRole + 1)))
        self.list.doItemsLayout()

    def _icon_size(self, v):
        bar = self.list.verticalScrollBar()
        frac = bar.value() / max(1, bar.maximum())
        self.icon_w = v
        self._apply_view(self._view)
        QTimer.singleShot(0, lambda: bar.setValue(int(frac * bar.maximum())))   # stay roughly in place
        self.iconSizeChanged.emit(v)

    def _emit_view(self):
        self.viewChanged.emit(self._view, self.sort.currentData(), self.hide.switch.isChecked())

    def _resort(self, *_):
        self.populate(self.entries, keep=self.current_path)
        self._emit_view()

    def _item_text(self, e: files.ImageEntry) -> str:
        when = dt.datetime.fromtimestamp(e.created)
        today = dt.date.today()
        if when.date() == today:
            day = f"Today {when:%H:%M}"
        elif when.date() == today - dt.timedelta(days=1):
            day = f"Yesterday {when:%H:%M}"
        else:
            day = f"{when:%b %d, %H:%M}"
        if self._view == "gallery":
            return day
        return f"{e.name}\n{day} · {files.human_size(e.size)}"

    def populate(self, entries: list[files.ImageEntry], keep: str = "", select_newest=False):
        self.entries = entries
        scroll = self.list.verticalScrollBar().value()     # stay where you were on refresh
        shown = [e for e in entries if not (self.hide.switch.isChecked() and e.is_export)]
        shown = files.sort_entries(shown, self.sort.currentData())
        self.list.blockSignals(True)
        self.list.clear()
        self._items.clear()
        for e in shown:
            item = QListWidgetItem(self._item_text(e))
            item.setData(Qt.UserRole, str(e.path))
            item.setData(Qt.UserRole + 1, e)
            item.setToolTip(f"{e.name}\n{files.human_size(e.size)}")
            pix = self._thumbs.get(str(e.path))
            if pix is not None:
                item.setIcon(QIcon(pix))
            else:
                self._request_thumb(e)
            self.list.addItem(item)
            self._items[str(e.path)] = item
        self.list.blockSignals(False)
        hidden = len(entries) - len(shown)
        self.count.setText(f"{len(shown)} screenshots" + (f" · {hidden} exports hidden" if hidden else ""))

        target = keep if keep in self._items else ""
        if select_newest and shown:
            newest = max(shown, key=lambda e: e.created)
            target = str(newest.path)
        if target:
            self.list.setCurrentItem(self._items[target])
        if select_newest and target:
            self.list.scrollToItem(self._items[target])
        else:
            QTimer.singleShot(0, lambda: self.list.verticalScrollBar().setValue(scroll))

    def _request_thumb(self, e: files.ImageEntry):
        job = Job(gallery_thumb, str(e.path), e.created, e.size, self.cache)
        job.signals.done.connect(self._thumb_ready)
        self.pool.start(job)

    def _thumb_ready(self, result):
        path, img = result
        pix = pil_to_pixmap(img)
        self._thumbs[path] = pix
        item = self._items.get(path)
        if item:
            item.setIcon(QIcon(pix))

    def key_for(self, path: str) -> str | None:
        """This list's key for a file path (paths may be written differently)."""
        if path in self._items:
            return path
        want = Path(path)
        return next((k for k in self._items if Path(k) == want), None)

    def select_path(self, path: str) -> str | None:
        """Show and select a file (used by Screenshot Manager's "Go to")."""
        key = self.key_for(path)
        if key is None and self.hide.switch.isChecked():
            self.hide.switch.setChecked(False)          # it may be a hidden export
            key = self.key_for(path)
        if key is None:
            return None
        item = self._items[key]
        self.list.setCurrentItem(item)
        self.list.scrollToItem(item)
        return key

    def _picked(self, item, _prev=None):
        if item is None:
            return
        path = item.data(Qt.UserRole)
        if path != self.current_path:
            self.current_path = path
            self.imageChosen.emit(path)

    def summary(self) -> str:
        item = self.list.currentItem()
        if not item:
            return "No screenshot selected"
        e = item.data(Qt.UserRole + 1)
        newest = self.list.count() and self.list.item(0) is item and self.sort.currentData() == "date_desc"
        when = self._item_text(e).split("\n")[-1].split(" · ")[0]
        return f"{e.name} · {when}" + (" (newest)" if newest else "")


# ---------------------------------------------------------------------------
# 2. Crop
# ---------------------------------------------------------------------------

class CropPanel(Panel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.lay.addWidget(label("Drag the image in the preview to move it. Scroll to zoom.", muted=True,
                                 wrap=True))
        self.zoom = SliderRow("Zoom", 100, 800, 100, lambda v: f"{v}%")
        self.zoom.valueChanged.connect(self._zoom)
        self.lay.addWidget(self.zoom)
        row = QHBoxLayout()
        fill = QPushButton("Fill frame")
        fill.setToolTip("Zoom back out so the whole frame is covered")
        fill.clicked.connect(self._fill)
        center = QPushButton("Re-center")
        center.clicked.connect(self._center)
        row.addWidget(fill)
        row.addWidget(center)
        self.lay.addLayout(row)

    def load(self):
        self.zoom.set_value(int(round(self.project.crop.zoom * 100)))

    def _zoom(self, v):
        self.project.crop.zoom = v / 100
        self.emit()

    def _fill(self):
        self.project.crop.zoom = 1.0
        self.zoom.set_value(100)
        self.emit()

    def _center(self):
        self.project.crop.cx = self.project.crop.cy = 0.5
        self.emit()

    def summary(self) -> str:
        w, h = self.project.export.width, self.project.export.height
        shape = "Square 1:1" if w == h else f"{w}:{h}"
        return f"{shape} · {int(round(self.project.crop.zoom * 100))}% zoom"


# ---------------------------------------------------------------------------
# 3. Logo
# ---------------------------------------------------------------------------

class LogoPanel(Panel):
    openSettings = Signal()

    def __init__(self, parent=None, auto_add: bool = True):
        super().__init__(parent)
        self.auto_add = auto_add          # Thumbnail tab: start with one logo; YouTube tab: none
        self.library: list = []        # LogoEntry list
        self.current = 0

        self.empty = QWidget()
        el = QVBoxLayout(self.empty)
        el.setContentsMargins(0, 0, 0, 0)
        el.addWidget(label("No images yet. Add your logo or other images in Settings, or put them in the shared Images folder.",
                           muted=True, wrap=True))
        open_btn = QPushButton("Open Settings")
        open_btn.clicked.connect(self.openSettings)
        el.addWidget(open_btn)
        self.lay.addWidget(self.empty)

        self.editor = QWidget()
        ed = QVBoxLayout(self.editor)
        ed.setContentsMargins(0, 0, 0, 0)
        ed.setSpacing(10)
        chips = QWidget()
        self.chips_row = FlowLayout(chips)
        ed.addWidget(chips)
        self.controls = QWidget()          # everything below the chips (hidden with no logos)
        outer_ed = ed
        ed = QVBoxLayout(self.controls)
        ed.setContentsMargins(0, 0, 0, 0)
        ed.setSpacing(10)

        pick = QHBoxLayout()
        self.logo_combo = QComboBox()
        self.logo_combo.setAccessibleName("Image")
        self.logo_combo.currentIndexChanged.connect(self._pick_logo)
        pick.addWidget(self.logo_combo, 1)
        self.visible = SwitchRow("Show", True)
        self.visible.switch.toggled.connect(self._visible)
        pick.addWidget(self.visible)
        ed.addLayout(pick)

        mid = QHBoxLayout()
        mid.setSpacing(14)
        gridbox = QVBoxLayout()
        gridbox.addWidget(QLabel("Position"))
        grid = QGridLayout()
        grid.setSpacing(4)
        self.anchor_buttons = {}
        for i, a in enumerate(ANCHORS):
            b = QPushButton()
            b.setCheckable(True)
            b.setFixedSize(26, 26)
            b.setToolTip(ANCHOR_NAMES[a])
            b.setAccessibleName(f"Image position {ANCHOR_NAMES[a]}")
            b.clicked.connect(lambda _=False, a=a: self._anchor(a))
            grid.addWidget(b, i // 3, i % 3)
            self.anchor_buttons[a] = b
        gridbox.addLayout(grid)
        self.custom_label = label("Custom (dragged)", muted=True)
        gridbox.addWidget(self.custom_label)
        gridbox.addStretch(1)
        mid.addLayout(gridbox)
        sliders = QVBoxLayout()
        self.size = SliderRow("Size", 3, 60, 18, lambda v: f"{v}%")
        self.size.valueChanged.connect(self._size)
        self.margin = SliderRow("Edge margin", 0, 150, 40, _px)
        self.margin.valueChanged.connect(self._margin)
        sliders.addWidget(self.size)
        sliders.addWidget(self.margin)
        mid.addLayout(sliders, 1)
        ed.addLayout(mid)

        self.rotation = RotationRow()
        self.rotation.valueChanged.connect(self._rotate)
        ed.addWidget(self.rotation)
        self.order = LayerOrderRow()
        self.order.front.connect(lambda: self._order(True))
        self.order.back.connect(lambda: self._order(False))
        ed.addWidget(self.order)

        more = Collapsible("Outline")
        self.outline_color = ColorButton("#FFFFFF", "Image outline colour")
        self.outline_color.colorChanged.connect(self._outline_color)
        self.outline = SwitchRow("Outline", True, [self.outline_color])
        self.outline.switch.toggled.connect(self._outline_on)
        more.add(self.outline)
        self.outline_px = SliderRow("Thickness", 1, 40, 5, _px)
        self.outline_px.valueChanged.connect(self._outline_px)
        more.add(self.outline_px)
        more.button.setChecked(True)
        ed.addWidget(more)
        outer_ed.addWidget(self.controls)
        self.lay.addWidget(self.editor)

    # library / layers
    def set_library(self, entries):
        self.library = entries
        self.logo_combo.blockSignals(True)
        self.logo_combo.clear()
        for e in entries:
            self.logo_combo.addItem(e.name, e.id)
        self.logo_combo.blockSignals(False)
        if self.project:
            self.set_project(self.project)

    def _layer(self) -> LogoLayer | None:
        if not self.project or not self.project.logos:
            return None
        self.current = min(self.current, len(self.project.logos) - 1)
        return self.project.logos[self.current]

    def _rebuild_chips(self):
        self.chips_row.clear()
        for i, _ in enumerate(self.project.logos):
            b = QPushButton(f"Image {i + 1}")
            b.setObjectName("Chip")
            b.setCheckable(True)
            b.setChecked(i == self.current)
            b.clicked.connect(lambda _=False, i=i: self._select(i))
            self.chips_row.addWidget(b)
        add = QPushButton("+ Add image")
        add.setObjectName("Chip")
        add.setToolTip("Add another image, such as a partner or region-pack logo")
        add.clicked.connect(self._add)
        self.chips_row.addWidget(add)
        if self.project.logos:
            rm = QPushButton("Remove image")
            rm.setObjectName("Chip")
            rm.clicked.connect(self._remove)
            self.chips_row.addWidget(rm)

    def load(self):
        has_lib = bool(self.library)
        self.empty.setVisible(not has_lib)
        self.editor.setVisible(has_lib)
        if not has_lib:
            return
        if not self.project.logos and self.auto_add and not self.project.logos_seeded:
            self.project.logos.append(LogoLayer(logo_id=self.library[0].id))
        self.project.logos_seeded = True     # deleting every image later doesn't bring one back
        self._rebuild_chips()
        layer = self._layer()
        self.controls.setVisible(layer is not None)
        if layer is None:
            return
        W = self.project.export.width
        idx = self.logo_combo.findData(layer.logo_id)
        if idx < 0:
            idx = 0
            layer.logo_id = self.logo_combo.itemData(0)
        self.logo_combo.blockSignals(True)
        self.logo_combo.setCurrentIndex(idx)
        self.logo_combo.blockSignals(False)
        self.visible.switch.setChecked(layer.visible)
        for a, b in self.anchor_buttons.items():
            b.setChecked(a == layer.anchor)
        self.custom_label.setVisible(layer.anchor == "custom")
        self.size.set_value(int(round(layer.size_pct * 100)))
        self.margin.set_value(int(round(layer.margin_pct * W)))
        self.margin.setEnabled(layer.anchor != "custom")
        self.rotation.set_value(layer.rotation)
        self.outline.switch.setChecked(layer.outline_on)
        self.outline_color.set_color(layer.outline_color)
        self.outline_px.set_value(max(1, int(round(layer.outline_pct * W))))

    def refresh(self):
        self.set_project(self.project)

    def _select(self, i):
        self.current = i
        self.refresh()

    def _add(self):
        base = self._layer()
        new = LogoLayer(logo_id=self.library[min(1, len(self.library) - 1) if base else 0].id,
                        z=max([l.z for l in self.project.lines] + [l.z for l in self.project.logos] + [0]) + 1)
        if base:
            new.size_pct = base.size_pct
            new.anchor = {"tl": "tr", "tr": "tl", "bl": "br", "br": "bl"}.get(base.anchor, "bl")
        self.project.logos.append(new)
        self.current = len(self.project.logos) - 1
        self.refresh()
        self.emit()

    def _remove(self):
        if self.project.logos:
            del self.project.logos[self.current]
            self.current = max(0, self.current - 1)
            self.refresh()
            self.emit()

    # edits
    def _pick_logo(self, _):
        if self._layer():
            self._layer().logo_id = self.logo_combo.currentData()
            self.emit()

    def _visible(self, on):
        if self._layer():
            self._layer().visible = on
            self.emit()

    def _anchor(self, a):
        layer = self._layer()
        layer.anchor = a
        for k, b in self.anchor_buttons.items():
            b.setChecked(k == a)
        self.custom_label.setVisible(False)
        self.margin.setEnabled(True)
        self.emit()

    def _size(self, v):
        self._layer().size_pct = v / 100
        self.emit()

    def _margin(self, v):
        self._layer().margin_pct = v / self.project.export.width
        self.emit()

    def _rotate(self, deg):
        if self._layer() is not None and not self._loading:
            self._layer().rotation = deg
            self.emit()

    def _order(self, front):
        if self._layer() is not None:
            (bring_to_front if front else send_to_back)(self.project, self._layer())
            self.emit()

    def _outline_on(self, on):
        self._layer().outline_on = on
        self.emit()

    def _outline_color(self, c):
        self._layer().outline_color = c
        self.emit()

    def _outline_px(self, v):
        self._layer().outline_pct = v / self.project.export.width
        self.emit()

    def summary(self) -> str:
        if not self.library:
            return "No images yet · add some in Settings"
        shown = [l for l in self.project.logos if l.visible]
        if not shown:
            return "No images"
        names = {e.id: e.name for e in self.library}
        first = shown[0]
        pos = ANCHOR_NAMES.get(first.anchor, "Custom").lower()
        text = f"{names.get(first.logo_id, 'Logo')} · {pos} · {int(round(first.size_pct * 100))}%"
        if first.outline_on:
            text += " · outline"
        if len(shown) > 1:
            text += f" · +{len(shown) - 1} more"
        return text


# ---------------------------------------------------------------------------
# 4. Text
# ---------------------------------------------------------------------------

class TextPanel(Panel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.fonts: list[str] = []
        self.default_font = ""
        self.current = 0
        self.new_line_factory = None     # optional: makes the first line (used for captions)

        chips = QWidget()
        self.chips_row = FlowLayout(chips)
        self.lay.addWidget(chips)
        self.empty = label("No text on the image. Use “+ Add line” to add some.", muted=True, wrap=True)
        self.lay.addWidget(self.empty)

        self.editor = QWidget()
        ed = QVBoxLayout(self.editor)
        ed.setContentsMargins(0, 0, 0, 0)
        ed.setSpacing(10)
        self.lay.addWidget(self.editor)

        trow = QHBoxLayout()
        trow.addWidget(QLabel("Text"))
        trow.addStretch(1)
        self.match = QPushButton("Match name")
        self.match.setToolTip("Copy the map or asset name again and keep following it")
        self.match.clicked.connect(self._match)
        trow.addWidget(self.match)
        ed.addLayout(trow)
        self.text = QPlainTextEdit()
        self.text.setAccessibleName("Text (press Enter for a new line)")
        self.text.setPlaceholderText("Text. Press Enter for a second line.")
        self.text.setTabChangesFocus(True)
        self.text.setFixedHeight(64)
        self.text.textChanged.connect(lambda: self._text(self.text.toPlainText()))
        ed.addWidget(self.text)

        arow = QHBoxLayout()
        arow.addWidget(QLabel("Align"))
        self.align = Segmented([("left", "Left"), ("center", "Center"), ("right", "Right")], "center")
        self.align.changed.connect(self._align)
        arow.addWidget(self.align, 1)
        ed.addLayout(arow)
        self.spacing = SliderRow("Line spacing", 70, 200, 100, lambda v: f"{v / 100:.2f}×")
        self.spacing.valueChanged.connect(self._spacing)
        ed.addWidget(self.spacing)

        ed.addWidget(QLabel("Font"))
        self.font_search = QLineEdit()
        self.font_search.setPlaceholderText("Search fonts…")
        self.font_search.setAccessibleName("Search fonts")
        self.font_search.setClearButtonEnabled(True)
        self.font_search.returnPressed.connect(lambda: self._font_by_name(self.font_search.text()))
        ed.addWidget(self.font_search)
        self.font = QComboBox()
        self.font.setMaxVisibleItems(15)   # a short, scrollable list (not full screen)
        self.font.setAccessibleName("Font")
        self.font.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.font.setMinimumContentsLength(12)
        self.font.activated.connect(self._font)
        ed.addWidget(self.font)
        self.font_hint = label("Loading your fonts…", muted=True)
        ed.addWidget(self.font_hint)

        row = QHBoxLayout()
        self.size = SliderRow("Size", 8, 400, 96, _px)
        self.size.valueChanged.connect(self._size)
        row.addWidget(self.size, 1)
        colbox = QVBoxLayout()
        colbox.addWidget(QLabel("Colour"))
        self.color = ColorButton("#FFFFFF", "Text colour")
        self.color.colorChanged.connect(self._color)
        colbox.addWidget(self.color)
        row.addLayout(colbox)
        ed.addLayout(row)

        prow = QHBoxLayout()
        prow.addWidget(QLabel("Quick position"))
        prow.addStretch(1)
        grid = QGridLayout()
        grid.setSpacing(3)
        for i, a in enumerate(ANCHORS):
            b = QPushButton()
            b.setFixedSize(22, 22)
            b.setToolTip(ANCHOR_NAMES[a])
            b.setAccessibleName(f"Move text to {ANCHOR_NAMES[a].lower()}")
            b.clicked.connect(lambda _=False, a=a: self._place(a))
            grid.addWidget(b, i // 3, i % 3)
        prow.addLayout(grid)
        ed.addLayout(prow)

        ed.addWidget(QLabel("Snap to center"))
        snap = QHBoxLayout()
        bh = QPushButton("↔ Horizontal")
        bh.clicked.connect(lambda: self._snap(True, False))
        bv = QPushButton("↕ Vertical")
        bv.clicked.connect(lambda: self._snap(False, True))
        snap.addWidget(bh)
        snap.addWidget(bv)
        ed.addLayout(snap)
        self.rotation = RotationRow()
        self.rotation.valueChanged.connect(self._rotate)
        ed.addWidget(self.rotation)
        self.order = LayerOrderRow()
        self.order.front.connect(lambda: self._order(True))
        self.order.back.connect(lambda: self._order(False))
        ed.addWidget(self.order)

        more = Collapsible("More options · effects")
        self.out_color = ColorButton("#1B1D21", "Text outline colour")
        self.out_color.colorChanged.connect(lambda c: self._eff("outline_color", c))
        self.outline = SwitchRow("Outline", False, [self.out_color])
        self.outline.switch.toggled.connect(lambda v: self._eff("outline_on", v))
        more.add(self.outline)
        self.out_px = SliderRow("Outline thickness", 1, 30, 3, _px)
        self.out_px.valueChanged.connect(lambda v: self._eff("outline_pct", v / self._H()))
        more.add(self.out_px)
        more.add(hline())
        self.sh_color = ColorButton("#000000", "Shadow colour")
        self.sh_color.colorChanged.connect(lambda c: self._eff("shadow_color", c))
        self.shadow = SwitchRow("Drop shadow", False, [self.sh_color])
        self.shadow.switch.toggled.connect(lambda v: self._eff("shadow_on", v))
        more.add(self.shadow)
        self.sh_opacity = SliderRow("Shadow opacity", 5, 100, 60, lambda v: f"{v}%")
        self.sh_opacity.valueChanged.connect(lambda v: self._eff("shadow_opacity", v / 100))
        more.add(self.sh_opacity)
        self.sh_dist = SliderRow("Shadow distance", 0, 40, 6, _px)
        self.sh_dist.valueChanged.connect(lambda v: self._eff("shadow_offset_pct", v / self._H()))
        more.add(self.sh_dist)
        self.sh_blur = SliderRow("Shadow softness", 0, 40, 8, _px)
        self.sh_blur.valueChanged.connect(lambda v: self._eff("shadow_blur_pct", v / self._H()))
        more.add(self.sh_blur)
        more.add(hline())
        self.bn_color = ColorButton("#000000", "Banner colour")
        self.bn_color.colorChanged.connect(lambda c: self._eff("banner_color", c))
        self.banner = SwitchRow("Banner behind text", False, [self.bn_color])
        self.banner.switch.toggled.connect(lambda v: self._eff("banner_on", v))
        more.add(self.banner)
        self.bn_opacity = SliderRow("Banner opacity", 5, 100, 45, lambda v: f"{v}%")
        self.bn_opacity.valueChanged.connect(lambda v: self._eff("banner_opacity", v / 100))
        more.add(self.bn_opacity)
        self.bn_height = SliderRow("Banner height", 0, 1024, 0, self._fmt_height)
        self.bn_height.valueChanged.connect(lambda v: self._eff("banner_h_pct", v / self._H()))
        more.add(self.bn_height)
        self.bn_width = SliderRow("Banner width", 0, 1024, 1024, self._fmt_width)
        self.bn_width.valueChanged.connect(lambda v: self._eff("banner_w_pct", v / self._W()))
        more.add(self.bn_width)
        self.bn_join = SwitchRow("Join touching banners", True)
        self.bn_join.switch.toggled.connect(self._join)
        self.bn_join.setToolTip("Banners that overlap or nearly touch become one shape: no darker overlap, "
                                "no gap between them")
        more.add(self.bn_join)
        more.add(label("Joined banners overlap without getting darker and close small gaps.",
                       muted=True, wrap=True))
        more.add(label("Effects are remembered for your next thumbnail.", muted=True, wrap=True))
        ed.addWidget(more)

    def _H(self):
        return self.project.export.height

    def _W(self):
        return self.project.export.width

    def _fmt_height(self, v):
        return "Fit text" if v == 0 else f"{v} px"

    def _fmt_width(self, v):
        if v == 0:
            return "Fit text"
        if self.project and v >= self._W():
            return "Full width"
        return f"{v} px"

    def set_fonts(self, names: list[str], default: str):
        self.fonts = sorted(names, key=str.lower)
        self.default_font = default
        self.font.blockSignals(True)
        self.font.clear()
        for n in self.fonts:
            self.font.addItem(n)
            f = QFont()
            f.setFamily(n.split(" Bold")[0].split(" Italic")[0])
            f.setPointSize(11)
            self.font.setItemData(self.font.count() - 1, f, Qt.FontRole)
        self.font.blockSignals(False)
        comp = QCompleter(self.fonts, self.font_search)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchContains)
        comp.setCompletionMode(QCompleter.PopupCompletion)
        comp.setMaxVisibleItems(14)
        comp.activated.connect(self._font_by_name)
        self.font_search.setCompleter(comp)
        self.font_hint.setText(f"{len(self.fonts)} installed fonts · click the list or search above")
        if self.project:
            self.set_project(self.project)

    def _line(self) -> TextLine | None:
        if not self.project.lines:
            return None
        self.current = max(0, min(self.current, len(self.project.lines) - 1))
        return self.project.lines[self.current]

    def _rebuild_chips(self):
        self.chips_row.clear()
        for i, line in enumerate(self.project.lines):
            t = line.text.strip().replace("\n", " / ") or "(empty)"
            if len(t) > 12:
                t = t[:11] + "…"
            b = QPushButton(f"Line {i + 1} · {t}")
            b.setObjectName("Chip")
            b.setCheckable(True)
            b.setChecked(i == self.current)
            b.setToolTip(line.text)
            b.clicked.connect(lambda _=False, i=i: self._select(i))
            self.chips_row.addWidget(b)
        add = QPushButton("+ Add line")
        add.setObjectName("Chip")
        add.clicked.connect(self._add)
        self.chips_row.addWidget(add)
        if self.project.lines:
            rm = QPushButton("Remove line")
            rm.setObjectName("Chip")
            rm.setToolTip("Remove the selected line")
            rm.clicked.connect(self._remove)
            self.chips_row.addWidget(rm)

    def load(self):
        self._rebuild_chips()
        line = self._line()
        self.empty.setVisible(line is None)
        self.editor.setVisible(line is not None)
        if line is None:
            return
        H, W = self._H(), self._W()
        if self.text.toPlainText() != line.text:
            self.text.setPlainText(line.text)
        self.align.set_value(line.align)
        self.spacing.set_value(int(round(line.line_spacing * 100)))
        self.spacing.setEnabled("\n" in line.text)
        self.rotation.set_value(line.rotation)
        self.match.setVisible(not line.follow_name)
        self.font.blockSignals(True)
        idx = self.font.findText(line.font_key, Qt.MatchExactly)
        if idx >= 0:
            self.font.setCurrentIndex(idx)
        self.font.blockSignals(False)
        self.size.set_value(int(round(line.size_pct * H)))
        self.color.set_color(line.color)
        e = line.effects
        self.outline.switch.setChecked(e.outline_on)
        self.out_color.set_color(e.outline_color)
        self.out_px.set_value(max(1, int(round(e.outline_pct * H))))
        self.shadow.switch.setChecked(e.shadow_on)
        self.sh_color.set_color(e.shadow_color)
        self.sh_opacity.set_value(int(round(e.shadow_opacity * 100)))
        self.sh_dist.set_value(int(round(max(e.shadow_offset()) * H)))
        self.sh_blur.set_value(int(round(e.shadow_blur_pct * H)))
        self.banner.switch.setChecked(e.banner_on)
        self.bn_color.set_color(e.banner_color)
        self.bn_opacity.set_value(int(round(e.banner_opacity * 100)))
        self.bn_height.slider.setRange(0, H)
        self.bn_height.set_value(int(round(e.banner_h_pct * H)))
        self.bn_width.slider.setRange(0, W)
        self.bn_width.set_value(int(round(e.banner_w_pct * W)))
        self.bn_join.switch.setChecked(self.project.banner_join)
        for w in (self.bn_opacity, self.bn_height, self.bn_width):
            w.setEnabled(e.banner_on)

    def refresh(self):
        self.set_project(self.project)

    def _select(self, i):
        self.current = i
        self.refresh()

    def _place(self, anchor: str):
        """Jump to one of 9 spots with a margin; left/right spots also align the text."""
        line = self._line()
        if line is None:
            return
        margin_x = 0.05 * min(1.0, self._H() / max(1, self._W())) + 0.01
        v, h = anchor[0], anchor[1]
        line.align = {"l": "left", "c": "center", "r": "right"}[h]
        line.cx = {"l": margin_x, "c": 0.5, "r": 1 - margin_x}[h]
        half = line.size_pct * max(1, line.text.count("\n") + 1) * 0.6
        line.cy = {"t": 0.06 + half, "m": 0.5, "b": 0.94 - half}[v]
        self.refresh()
        self.emit()

    def _add(self):
        """New lines start with the map or asset name (and follow it until edited)."""
        if not self.project.lines and self.new_line_factory is not None:
            self.project.lines.append(self.new_line_factory())
            self.current = 0
            self.refresh()
            self.emit()
            return
        first = self.project.lines[0] if self.project.lines else None
        new = TextLine(text=self.project.name, follow_name=True,
                       font_key=first.font_key if first else self.default_font)
        if first is not None:
            new.effects = type(first.effects)(**vars(first.effects))
            new.color = first.color
            new.cx = first.cx
            new.cy = min(0.95, first.cy + first.size_pct * 0.9)
            new.size_pct = 0.05
        self.project.lines.append(new)
        self.current = len(self.project.lines) - 1
        self.refresh()
        self.emit()

    def _remove(self):
        if self.project.lines:
            del self.project.lines[self.current]
            self.current = max(0, self.current - 1)
            self.refresh()
            self.emit()

    def _text(self, t):
        line = self._line()
        if line is None or self._loading or t == line.text:
            return
        line.text = t
        self.spacing.setEnabled("\n" in t)
        if line.follow_name:
            line.follow_name = False   # edited on the image: stop following the name field
            self.match.setVisible(True)
        self._rebuild_chips()
        self.emit()

    def _match(self):
        line = self._line()
        line.follow_name = True
        line.text = self.project.name
        self.refresh()
        self.emit()

    def _font(self, idx):
        self._font_by_name(self.font.itemText(idx))

    def _font_by_name(self, name):
        line = self._line()
        if line is None or name not in self.fonts:
            return
        line.font_key = name
        self.font.blockSignals(True)
        self.font.setCurrentIndex(self.font.findText(name, Qt.MatchExactly))
        self.font.blockSignals(False)
        self.emit()

    def _size(self, v):
        self._line().size_pct = v / self._H()
        self.emit()

    def _color(self, c):
        self._line().color = c
        self.emit()

    def _align(self, a):
        line = self._line()
        if line is None:
            return
        line.align = a
        self.emit()

    def _spacing(self, v):
        self._line().line_spacing = v / 100
        self.emit()

    def _rotate(self, deg):
        line = self._line()
        if line is not None and not self._loading:
            line.rotation = deg
            self.emit()

    def _order(self, front):
        line = self._line()
        if line is None:
            return
        (bring_to_front if front else send_to_back)(self.project, line)
        self.emit()

    def _snap(self, h, v):
        line = self._line()
        if h:
            line.cx = 0.5
        if v:
            line.cy = 0.5
        self.emit()

    def _eff(self, key, value):
        if self._loading or self._line() is None:
            return
        setattr(self._line().effects, key, value)
        if key == "shadow_offset_pct":        # one distance: same right and down
            self._line().effects.shadow_dx_pct = self._line().effects.shadow_dy_pct = None
        if key == "banner_on":
            for w in (self.bn_opacity, self.bn_height, self.bn_width):
                w.setEnabled(value)
        self.emit()

    def _join(self, on):
        if self._loading:
            return
        self.project.banner_join = on
        self.emit()

    def summary(self) -> str:
        lines = [l for l in self.project.lines if l.text.strip()]
        if not lines:
            return "No text"
        first = lines[0]
        px = int(round(first.size_pct * self._H()))
        shown = first.text.strip().replace("\n", " / ")
        bits = [f"“{shown}” · {first.font_key or 'Default font'} {px} px"]
        e = first.effects
        fx = [n for n, on in (("outline", e.outline_on), ("shadow", e.shadow_on), ("banner", e.banner_on))
              if on]
        if fx:
            bits.append(", ".join(fx))
        if len(lines) > 1:
            bits.append(f"+{len(lines) - 1} line" + ("s" if len(lines) > 2 else ""))
        return " · ".join(bits)


# ---------------------------------------------------------------------------
# 5. Border
# ---------------------------------------------------------------------------

class BorderPanel(Panel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.color = ColorButton("#FFFFFF", "Border colour")
        self.color.colorChanged.connect(self._color)
        self.toggle_row = SwitchRow("Show border", False, [self.color])
        self.toggle_row.switch.toggled.connect(self._on)
        self.lay.addWidget(self.toggle_row)
        self.thick = SliderRow("Thickness", 1, 80, 8, _px)
        self.thick.valueChanged.connect(self._thick)
        self.lay.addWidget(self.thick)
        self.inset = SliderRow("Inset from edge", 0, 120, 0, _px)
        self.inset.valueChanged.connect(self._inset)
        self.lay.addWidget(self.inset)
        self.radius = SliderRow("Round corners", 0, 250, 0, lambda v: "Square" if v == 0 else f"{v} px")
        self.radius.valueChanged.connect(self._radius)
        self.lay.addWidget(self.radius)

    def load(self):
        b = self.project.border
        W = self.project.export.width
        self.toggle_row.switch.setChecked(b.on)
        self.color.set_color(b.color)
        self.thick.set_value(max(1, int(round(b.thickness_pct * W))))
        self.inset.set_value(int(round(b.inset_pct * W)))
        self.radius.set_value(int(round(b.radius_pct * W)))

    def _on(self, v):
        self.project.border.on = v
        self.emit()

    def _color(self, c):
        self.project.border.color = c
        self.emit()

    def _thick(self, v):
        self.project.border.thickness_pct = v / self.project.export.width
        self.emit()

    def _inset(self, v):
        self.project.border.inset_pct = v / self.project.export.width
        self.emit()

    def _radius(self, v):
        self.project.border.radius_pct = v / self.project.export.width
        self.emit()

    def summary(self) -> str:
        b = self.project.border
        if not b.on:
            return "Off"
        name = "White" if b.color.upper() == "#FFFFFF" else b.color
        text = f"{name} · {int(round(b.thickness_pct * self.project.export.width))} px"
        if b.radius_pct > 0:
            text += " · rounded"
        return text


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

class ExportPanel(Panel):
    exportRequested = Signal()
    filenameEdited = Signal()

    # Paradox Mods thumbnails: 1024 x 1024 is the default and the maximum PDX shows.
    SIZE_OPTIONS = [("1024 × 1024 (Paradox Mods default)", 1024, 1024), ("512 × 512", 512, 512)]

    def __init__(self, parent=None):
        super().__init__(parent)
        # Same layout on every tab: format, size, more options, file name, Export.
        top = QHBoxLayout()
        title = QLabel("Export")
        title.setObjectName("StepTitle")
        top.addWidget(title)
        top.addStretch(1)
        self.fmt = Segmented([("jpg", "JPG"), ("png", "PNG")], "jpg")
        self.fmt.changed.connect(self._fmt)
        top.addWidget(self.fmt)
        self.lay.addLayout(top)

        self.size = SizePicker()
        self.size.set_options(self.SIZE_OPTIONS)
        self.size.changed.connect(self._res)
        self.lay.addWidget(self.size)

        more = Collapsible("More options · quality")
        self.auto = SwitchRow("Auto quality (fit under 2 MB)", True)
        self.auto.switch.toggled.connect(self._auto)
        more.add(self.auto)
        self.quality = SliderRow("JPG quality", 40, 100, 92, str)
        self.quality.valueChanged.connect(self._quality)
        more.add(self.quality)
        reset = QPushButton("Reset to defaults")
        reset.clicked.connect(self._reset)
        more.add(reset)
        more.add(label("Defaults: 1024 × 1024 JPG, under 2 MB (Paradox Mods).", muted=True, wrap=True))
        self.lay.addWidget(more)

        frow = QHBoxLayout()
        self.filename = QLineEdit()
        self.filename.setAccessibleName("File name")
        self.filename.textEdited.connect(self._filename)
        frow.addWidget(self.filename, 1)
        self.ext = label(".jpg", muted=True)
        frow.addWidget(self.ext)
        self.lay.addLayout(frow)

        info = QHBoxLayout()
        self.info = label("", muted=True)
        self.size_label = QLabel("")
        info.addWidget(self.info)
        info.addStretch(1)
        info.addWidget(self.size_label)
        self.lay.addLayout(info)

        self.button = QPushButton("Export thumbnail")
        self.button.setObjectName("Primary")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self.exportRequested)
        self.lay.addWidget(self.button)
        self.dest = label("", muted=True, wrap=True)
        self.lay.addWidget(self.dest)

    def load(self):
        ex = self.project.export
        self.fmt.set_value(ex.fmt)
        self.ext.setText("." + ex.fmt)
        if self.filename.text() != ex.filename:
            self.filename.setText(ex.filename)
        self.size.set_value(ex.width, ex.height)
        self.auto.switch.setChecked(ex.auto_quality)
        self.quality.set_value(ex.quality)
        self.quality.setEnabled(ex.fmt == "jpg" and not ex.auto_quality)
        self.auto.setEnabled(ex.fmt == "jpg")
        self._update_info()

    def _update_info(self):
        ex = self.project.export
        q = "auto quality" if ex.fmt == "jpg" and ex.auto_quality else (
            f"quality {ex.quality}" if ex.fmt == "jpg" else "lossless")
        odd = (ex.width, ex.height) != (THUMB_WIDTH, THUMB_HEIGHT) or ex.fmt != THUMB_FORMAT
        self.info.setText(f"{ex.width} × {ex.height} · {q}" + (" · not the Paradox Mods default" if odd else ""))

    def set_size(self, text: str, warn: bool):
        self.size_label.setText(text)
        self.size_label.setProperty("warn", warn)
        self.size_label.setProperty("ok", not warn)
        self.size_label.style().unpolish(self.size_label)
        self.size_label.style().polish(self.size_label)

    def set_destination(self, folder: str, profile_name: str = ""):
        if not folder:
            self.dest.setText("Choose a destination folder in Settings")
            return
        where = files.display_path(folder)   # never show the Windows user name
        self.dest.setText(f"Saves to {where}" + (f" (profile “{profile_name}”)" if profile_name else ""))

    def _fmt(self, f):
        self.project.export.fmt = f
        self.load_quiet()
        self.emit()

    def load_quiet(self):
        self._loading = True
        try:
            self.load()
        finally:
            self._loading = False

    def _filename(self, t):
        self.project.export.filename = t
        self.project.export.filename_edited = True
        self.filenameEdited.emit()

    def _res(self, w, h):
        self.project.export.width, self.project.export.height = w, h
        self._update_info()
        self.emit()

    def _auto(self, v):
        self.project.export.auto_quality = v
        self.quality.setEnabled(not v and self.project.export.fmt == "jpg")
        self._update_info()
        self.emit()

    def _quality(self, v):
        self.project.export.quality = v
        self._update_info()
        self.emit()

    def _reset(self):
        ex = self.project.export
        ex.fmt, ex.width, ex.height, ex.auto_quality = THUMB_FORMAT, THUMB_WIDTH, THUMB_HEIGHT, True
        self.load_quiet()
        self.emit()
