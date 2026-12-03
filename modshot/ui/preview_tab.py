"""The Preview Images tab: build a pack of 16:9 previews and export them together."""
from __future__ import annotations

import copy
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QListView, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QScrollArea, QSplitter, QVBoxLayout, QWidget)

from ..core import files
from ..core.export import encode, write_file
from ..core.history import History
from ..core.model import TextLine
from ..core.preview import (PREVIEW_HEIGHT, PREVIEW_WIDTH, SIZES, PreviewItem, PreviewPack, plan_files,
                            preview_export)
from ..core.render import clamp_crop, crop_rect, render
from .preview import PreviewCanvas
from .steps import CropPanel, ImagePanel, TextPanel
from .widgets import Collapsible, Segmented, SizePicker, SliderRow, StepCard, UndoBar, label, pil_to_pixmap, pil_to_qimage
from .workers import Job, load_source


# ---------------------------------------------------------------------------
# Step panels
# ---------------------------------------------------------------------------

class PackImagePanel(ImagePanel):
    """The screenshot list with a checkbox on each image: ticked = in the pack."""
    toggled = Signal(str, bool)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.in_pack: set[str] = set()
        self.list.itemChanged.connect(self._check)
        self.hint = label("Tick screenshots to add them to the pack. Click one to edit it.", muted=True,
                          wrap=True)
        self.lay.insertWidget(0, self.hint)

    def populate(self, entries, keep: str = "", select_newest=False):
        super().populate(entries, keep=keep, select_newest=False)
        self.list.blockSignals(True)
        for path, item in self._items.items():
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if path in self.in_pack else Qt.Unchecked)
        self.list.blockSignals(False)

    def set_checked(self, path: str, on: bool):
        (self.in_pack.add if on else self.in_pack.discard)(path)
        item = self._items.get(path)
        if item is not None:
            self.list.blockSignals(True)
            item.setCheckState(Qt.Checked if on else Qt.Unchecked)
            self.list.blockSignals(False)

    def _check(self, item):
        path = item.data(Qt.UserRole)
        on = item.checkState() == Qt.Checked
        (self.in_pack.add if on else self.in_pack.discard)(path)
        self.toggled.emit(path, on)

    def summary(self) -> str:
        n = len(self.in_pack)
        return f"{n} image{'s' if n != 1 else ''} in the pack" if n else "No images yet · tick some to start"


class OverlayPanel(QWidget):
    """Which logos and title text show on the selected image."""
    changed = Signal()
    copyRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pack: PreviewPack | None = None
        self.item: PreviewItem | None = None
        self.names: dict[str, str] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(label("Images and title text come from the PDX Thumbnail tab. Drag them in the preview "
                            "to move them on every image.", muted=True, wrap=True))
        self.box = QVBoxLayout()
        self.box.setSpacing(4)
        lay.addLayout(self.box)
        row = QHBoxLayout()
        all_btn = QPushButton("Apply to all")
        all_btn.setToolTip("Use this picture's image and title choices on every picture")
        all_btn.clicked.connect(self._apply_all)
        clear = QPushButton("Clear all")
        clear.setToolTip("Hide images and title on every picture")
        clear.clicked.connect(self._clear_all)
        row.addWidget(all_btn)
        row.addWidget(clear)
        lay.addLayout(row)
        copy_btn = QPushButton("Copy images and title from the PDX Thumbnail tab")
        copy_btn.setObjectName("LinkButton")
        copy_btn.clicked.connect(self.copyRequested)
        lay.addWidget(copy_btn)
        self.checks: list[QCheckBox] = []

    def load(self, pack: PreviewPack, item: PreviewItem | None, names: dict[str, str]):
        self.pack, self.item, self.names = pack, item, names
        while self.box.count():
            w = self.box.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.checks = []
        if item is None:
            self.box.addWidget(label("Pick an image in the pack first.", muted=True))
            return
        pack.project_for(item)   # pads logo_on to the number of logos
        for i, layer in enumerate(pack.logos):
            name = names.get(layer.logo_id, layer.logo_id.split(":", 1)[-1] or "Logo")
            cb = QCheckBox(f"Image {i + 1} · {name}")
            cb.setChecked(item.logo_on[i])
            cb.toggled.connect(lambda on, i=i: self._logo(i, on))
            self.box.addWidget(cb)
            self.checks.append(cb)
            size = SliderRow("Size (every image)", 3, 50, int(round(layer.size_pct * 100)),
                             lambda v: f"{v}% of width")
            size.valueChanged.connect(lambda v, i=i: self._size(i, v))
            self.box.addWidget(size)
        titles = [l.text.strip().replace("\n", " / ") for l in pack.titles if l.text.strip()]
        cb = QCheckBox("Title text" + (f" · {titles[0][:24]}" if titles else " (none on the PDX Thumbnail tab)"))
        cb.setChecked(item.title_on)
        cb.setEnabled(bool(titles))
        cb.toggled.connect(self._title)
        self.box.addWidget(cb)
        self.checks.append(cb)

    def _logo(self, i, on):
        self.item.logo_on[i] = on
        self.changed.emit()

    def _size(self, i, v):
        self.pack.logos[i].size_pct = v / 100     # shared: same size on every image
        self.changed.emit()

    def _title(self, on):
        self.item.title_on = on
        self.changed.emit()

    def _apply_all(self):
        if self.item:
            self.pack.apply_to_all(self.item)
            self.changed.emit()

    def _clear_all(self):
        if self.pack:
            self.pack.clear_all()
            self.load(self.pack, self.item, self.names)
            self.changed.emit()

    def summary(self) -> str:
        if self.item is None or self.pack is None:
            return "Images and title"
        shown = [f"Image {i + 1}" for i, on in enumerate(self.item.logo_on[:len(self.pack.logos)]) if on]
        if self.item.title_on and any(l.text.strip() for l in self.pack.titles):
            shown.append("title")
        return ", ".join(shown) if shown else "Nothing on this image"


class PreviewExportPanel(QWidget):
    changed = Signal()
    exportRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pack: PreviewPack | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        top = QHBoxLayout()
        title = QLabel("Export")
        title.setObjectName("StepTitle")
        top.addWidget(title)
        top.addStretch(1)
        self.fmt = Segmented([("jpg", "JPG"), ("png", "PNG")], "png")
        self.fmt.changed.connect(self._fmt)
        top.addWidget(self.fmt)
        lay.addLayout(top)
        self.size = SizePicker()
        self.size.set_options([(f"{w} × {h}" + ("  (default)" if (w, h) == (PREVIEW_WIDTH, PREVIEW_HEIGHT) else ""),
                                w, h) for w, h in SIZES], (PREVIEW_WIDTH, PREVIEW_HEIGHT))
        self.size.changed.connect(self._size)
        lay.addWidget(self.size)
        more = Collapsible("More options · quality")
        self.quality = SliderRow("JPG quality", 40, 100, 92, str)
        self.quality.valueChanged.connect(self._quality)
        more.add(self.quality)
        self.png_note = label("PNG is lossless, so there's no quality setting.", muted=True, wrap=True)
        more.add(self.png_note)
        reset = QPushButton("Reset to defaults")
        reset.clicked.connect(self._reset)
        more.add(reset)
        more.add(label("Defaults: 1920 × 1080 PNG.", muted=True, wrap=True))
        lay.addWidget(more)
        self.replace = QCheckBox("Replace the existing set (start again at _1)")
        self.replace.toggled.connect(lambda _: self.changed.emit())
        lay.addWidget(self.replace)
        self.files = label("", muted=True, wrap=True)
        lay.addWidget(self.files)
        self.button = QPushButton("Export previews")
        self.button.setObjectName("Primary")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self.exportRequested)
        lay.addWidget(self.button)
        self.dest = label("", muted=True, wrap=True)
        lay.addWidget(self.dest)

    def load(self, pack: PreviewPack):
        self.pack = pack
        ex = pack.export
        self.fmt.set_value(ex.fmt)
        self.size.set_value(ex.width, ex.height)
        self.quality.set_value(ex.quality)
        self.quality.setVisible(ex.fmt == "jpg")
        self.png_note.setVisible(ex.fmt != "jpg")

    def set_plan(self, targets: list[Path], replaced: list[Path], folder: str):
        n = len(targets)
        self.button.setText(f"Export {n} preview{'s' if n != 1 else ''}" if n else "Export previews")
        self.button.setEnabled(n > 0)
        if not targets:
            self.files.setText("Tick screenshots to add them to the pack.")
        else:
            first, last = targets[0].stem, targets[-1].stem.rsplit("_", 1)[-1]
            text = f"Saves {first}" + (f" → _{last}" if n > 1 else "") + targets[0].suffix
            if replaced:
                text += f" · replaces {len(replaced)} existing file{'s' if len(replaced) != 1 else ''}"
            elif not self.replace.isChecked() and targets[0].stem.rsplit("_", 1)[-1] != "1":
                text += " · numbering continues, nothing is replaced"
            self.files.setText(text)
        self.dest.setText(f"Saves to {files.display_path(folder)}" if folder else "")

    def _fmt(self, f):
        self.pack.export.fmt = f
        self.quality.setVisible(f == "jpg")
        self.png_note.setVisible(f != "jpg")
        self.changed.emit()

    def _size(self, w, h):
        self.pack.export.width, self.pack.export.height = w, h
        self.changed.emit()

    def _reset(self):
        d = preview_export()
        ex = self.pack.export
        ex.fmt, ex.width, ex.height, ex.quality = d.fmt, d.width, d.height, d.quality
        self.load(self.pack)
        self.changed.emit()

    def _quality(self, v):
        self.pack.export.quality = v
        self.changed.emit()


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------

class PreviewPage(QWidget):
    nameChanged = Signal(str)
    viewChanged = Signal(str, str, bool)

    def __init__(self, host, pool: QThreadPool, cache: Path, settings):
        """host provides: fonts (FontResolver), logos (dict), logo_names() and
        thumbnail_project() — the main window."""
        super().__init__()
        self.host = host
        self.pool = pool
        self.settings = settings
        self.pack = PreviewPack()
        self.current: PreviewItem | None = None
        self.proxies: dict[str, Image.Image] = {}
        self.loading: set[str] = set()
        self.render_size = (800, 450)
        self.overlays_taken = False

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(10)
        self.timer.timeout.connect(self._render)
        self.history = History()
        self._restoring = False
        self.commit_timer = QTimer(self)
        self.commit_timer.setSingleShot(True)
        self.commit_timer.setInterval(400)
        self.commit_timer.timeout.connect(self._commit)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(6)
        outer.addWidget(self.splitter)

        # Left: steps
        scroll = QScrollArea()
        scroll.setObjectName("SideScroll")
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(360)
        inner = QWidget()
        inner.setObjectName("SideInner")
        il = QVBoxLayout(inner)
        il.setContentsMargins(16, 16, 16, 16)
        il.setSpacing(8)
        # The map or asset name lives in the bar above both PDX tabs (shared).
        il.addWidget(label("STEPS", section=True))

        self.images = PackImagePanel(pool, cache, settings.image_view, settings.image_sort,
                                     settings.hide_exports)
        self.images.toggled.connect(self._toggled)
        self.images.imageChosen.connect(self._clicked)
        self.images.viewChanged.connect(self.viewChanged)
        self.crop = CropPanel()
        self.crop.changed.connect(self._changed)
        self.overlays = OverlayPanel()
        self.overlays.changed.connect(self._changed)
        self.overlays.copyRequested.connect(self._copy_overlays)
        self.captions = TextPanel()
        self.captions.new_line_factory = self._new_caption
        self.captions.changed.connect(self._changed)
        self.cards: list[StepCard] = []
        for i, (panel, title) in enumerate([(self.images, "Images"), (self.crop, "Crop"),
                                            (self.overlays, "Images and title"),
                                            (self.captions, "Captions · optional")]):
            card = StepCard(i + 1, title)
            card.add(panel)
            card.headerClicked.connect(lambda i=i: self._toggle_card(i))
            il.addWidget(card)
            self.cards.append(card)
        il.addStretch(1)
        export_card = QFrame()
        export_card.setObjectName("ExportCard")
        ecl = QVBoxLayout(export_card)
        ecl.setContentsMargins(14, 12, 14, 14)
        self.export_panel = PreviewExportPanel()
        self.export_panel.changed.connect(self._changed)
        self.export_panel.exportRequested.connect(self.export)
        ecl.addWidget(self.export_panel)
        il.addWidget(export_card)
        scroll.setWidget(inner)
        self.splitter.addWidget(scroll)

        # Right: preview + filmstrip
        stage = QWidget()
        stage.setObjectName("Stage")
        stage.setAttribute(Qt.WA_StyledBackground, True)
        sl = QVBoxLayout(stage)
        sl.setContentsMargins(16, 10, 16, 10)
        top = QHBoxLayout()
        self.top_label = label("Preview", muted=True)
        top.addWidget(self.top_label)
        top.addStretch(1)
        self.undo_bar = UndoBar()
        self.undo_bar.undo.connect(self.undo)
        self.undo_bar.redo.connect(self.redo)
        top.addWidget(self.undo_bar)
        sl.addLayout(top)
        self.canvas = PreviewCanvas()
        self.canvas.set_aspect(16 / 9)
        self.canvas.set_message("Tick screenshots in step 1 to build a pack")
        self.canvas.layerMoved.connect(self._moved)
        self.canvas.panned.connect(self._panned)
        self.canvas.zoomed.connect(self._zoomed)
        self.canvas.dragFinished.connect(self._drag_done)
        self.canvas.deleteRequested.connect(self._delete)
        self.canvas.renderSizeChanged.connect(self._render_size)
        sl.addWidget(self.canvas, 1)
        srow = QHBoxLayout()
        srow.addWidget(label("Pack order · drag to reorder (sets the file numbers)", muted=True))
        srow.addStretch(1)
        self.remove_btn = QPushButton("Remove from pack")
        self.remove_btn.clicked.connect(self._remove_current)
        srow.addWidget(self.remove_btn)
        sl.addLayout(srow)
        self.strip = QListWidget()
        self.strip.setViewMode(QListView.IconMode)
        self.strip.setFlow(QListView.LeftToRight)
        self.strip.setWrapping(False)
        self.strip.setIconSize(QSize(128, 72))
        self.strip.setFixedHeight(122)
        self.strip.setMovement(QListView.Snap)
        self.strip.setDragDropMode(QAbstractItemView.InternalMove)
        self.strip.setDefaultDropAction(Qt.MoveAction)
        self.strip.setAccessibleName("Images in the pack, in export order")
        self.strip.model().rowsMoved.connect(lambda *_: QTimer.singleShot(0, self._strip_reordered))
        self.strip.currentItemChanged.connect(self._strip_picked)
        sl.addWidget(self.strip)
        self.status = label("", muted=True)
        sl.addWidget(self.status)
        self.splitter.addWidget(stage)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([430, 900])

        self.export_panel.load(self.pack)
        self._toggle_card(0)
        self._update()
        self.commit_timer.stop()
        self.history.reset(self._state())
        self.undo_bar.set_state(False, False)

    # ------------------------------------------------------------------ host
    def set_name(self, name: str):
        self.pack.set_name(name)
        self._update()

    def _name_edited(self, text: str):
        self.pack.set_name(text)
        self.nameChanged.emit(text)
        self._update()

    def set_fonts(self, names: list[str], default: str):
        self.captions.set_fonts(names, default)

    def refresh_logos(self):
        self._load_panels()

    def populate(self, entries, select_newest=False):
        self.images.populate(entries, keep=self.images.current_path)

    # ------------------------------------------------------------- building
    def _copy_overlays(self):
        self.pack.take_overlays(self.host.thumbnail_project())
        self.overlays_taken = True
        self.status.setText("Copied images and title text from the PDX Thumbnail tab")
        self._load_panels()
        self._update()

    def _new_caption(self) -> TextLine:
        """A caption starts with the Thumbnail tab's text style, smaller, bottom-left."""
        thumb = self.host.thumbnail_project()
        base = thumb.lines[0] if thumb.lines else TextLine()
        line = TextLine(text="Caption", font_key=base.font_key or self.captions.default_font,
                        size_pct=0.06, color=base.color, align="left", cx=0.04, cy=0.9)
        line.effects = copy.deepcopy(base.effects)
        return line

    def add_from_manager(self, path: str):
        """Screenshot Manager's "Go to PDX Preview": tick the screenshot and edit it."""
        key = self.images.select_path(path)
        if key is None:
            return
        if key in self.images.in_pack:
            self._clicked(key)
        else:
            self.images.set_checked(key, True)
            self._toggled(key, True)

    def _toggled(self, path: str, on: bool):
        if on:
            if not self.overlays_taken:
                self.pack.take_overlays(self.host.thumbnail_project())
                self.overlays_taken = True
            item = self.pack.add(path)
            item.captions.export = self.pack.export
            self._select(item)
        else:
            self.pack.remove(path)
            if self.current and self.current.path == path:
                self.current = self.pack.items[0] if self.pack.items else None
                self._load_panels()
        self._rebuild_strip()
        self._update()

    def _clicked(self, path: str):
        """Clicking a screenshot adds it to the pack (if needed) and opens it."""
        if path not in self.images.in_pack:
            self.images.set_checked(path, True)
            self._toggled(path, True)
        else:
            idx = self.pack.index_of(path)
            if idx >= 0:
                self._select(self.pack.items[idx])

    def _select(self, item: PreviewItem):
        self.current = item
        if item.path not in self.proxies and item.path not in self.loading:
            self.loading.add(item.path)
            self.status.setText("Loading screenshot…")
            job = Job(load_source, item.path)
            job.signals.done.connect(self._loaded)
            job.signals.failed.connect(lambda msg: self.status.setText(f"Couldn't open that image ({msg})"))
            self.pool.start(job)
        self._load_panels()
        self._select_in_strip(item.path)
        self._update()

    def _loaded(self, result):
        path, _full, proxy = result
        self.loading.discard(path)
        self.proxies[path] = proxy     # the full image is re-read at export, to save memory
        if self.current and self.current.path == path:
            self.status.setText(f"{Path(path).name} · {_full.width} × {_full.height}")
            self._update()

    def _remove_current(self):
        if self.current:
            path = self.current.path
            self.images.set_checked(path, False)
            self._toggled(path, False)

    # ------------------------------------------------------------ filmstrip
    def _rebuild_strip(self):
        self.strip.blockSignals(True)
        self.strip.clear()
        for n, item in enumerate(self.pack.items, 1):
            it = QListWidgetItem(str(n))
            it.setData(Qt.UserRole, item.path)
            it.setToolTip(Path(item.path).name)
            pix = self.images._thumbs.get(item.path)
            if pix is not None:
                it.setIcon(QIcon(pix))
            elif item.path in self.proxies:
                small = self.proxies[item.path].copy()
                small.thumbnail((256, 144))
                it.setIcon(QIcon(pil_to_pixmap(small)))
            self.strip.addItem(it)
        self.strip.blockSignals(False)
        if self.current:
            self._select_in_strip(self.current.path)
        self.remove_btn.setEnabled(bool(self.pack.items))

    def _select_in_strip(self, path: str):
        self.strip.blockSignals(True)
        for row in range(self.strip.count()):
            if self.strip.item(row).data(Qt.UserRole) == path:
                self.strip.setCurrentRow(row)
        self.strip.blockSignals(False)

    def _strip_reordered(self):
        paths = [self.strip.item(r).data(Qt.UserRole) for r in range(self.strip.count())]
        self.pack.reorder(paths)
        self._rebuild_strip()
        self._update()

    def _strip_picked(self, it, _prev=None):
        if it is None:
            return
        idx = self.pack.index_of(it.data(Qt.UserRole))
        if idx >= 0:
            self._select(self.pack.items[idx])

    # --------------------------------------------------------------- panels
    def _toggle_card(self, index: int):
        opening = not self.cards[index].is_open()
        for i, c in enumerate(self.cards):
            c.set_open(opening and i == index)

    def _load_panels(self):
        item = self.current
        names = self.host.logo_names()
        self.overlays.load(self.pack, item, names)
        if item is not None:
            item.captions.export = self.pack.export
            project, _, _ = self.pack.project_for(item)
            self.crop.set_project(project)
            self.captions.current = min(self.captions.current, max(0, len(item.captions.lines) - 1))
            self.captions.set_project(item.captions)
        for card, panel in zip(self.cards[1:], (self.crop, self.overlays, self.captions)):
            card.setEnabled(item is not None)

    def _changed(self):
        self._update()

    def _update(self):
        if not self._restoring:
            self.commit_timer.start()
        folder = self.settings.export_dir()
        targets, replaced = plan_files(folder, self.pack.name, len(self.pack.items), self.pack.export.fmt,
                                       self.export_panel.replace.isChecked()) if folder else ([], [])
        self.export_panel.set_plan(targets, replaced, folder)
        ex = self.pack.export
        n = self.pack.index_of(self.current.path) + 1 if self.current else 0
        self.top_label.setText(f"Image {n} of {len(self.pack.items)} · {ex.width} × {ex.height}"
                               if n else f"Preview · {ex.width} × {ex.height}")
        self.cards[0].set_summary(self.images.summary())
        if self.current:
            self.cards[1].set_summary(f"Image {n} · 16:9 · {int(round(self.current.crop.zoom * 100))}% zoom")
            self.cards[3].set_summary(self.captions.summary() if self.current.captions.lines else "No caption")
        else:
            self.cards[1].set_summary("Pick an image first")
            self.cards[3].set_summary("No caption")
        self.cards[2].set_summary(self.overlays.summary())
        self.timer.start()

    # ----------------------------------------------------------- undo/redo
    def _state(self):
        return (self.pack, self.current.path if self.current else "")

    def _commit(self):
        self.history.record(self._state())
        self.undo_bar.set_state(self.history.can_undo(), self.history.can_redo())

    def _restore(self, state):
        if state is None:
            return
        self.commit_timer.stop()
        self._restoring = True
        try:
            self.pack, path = state
            idx = self.pack.index_of(path)
            self.current = self.pack.items[idx] if idx >= 0 else (self.pack.items[0] if self.pack.items else None)
            self.images.in_pack = {i.path for i in self.pack.items}
            self.images.populate(self.images.entries, keep=self.images.current_path)
            self.nameChanged.emit(self.pack.name)      # the shared name field follows undo
            self.export_panel.load(self.pack)
            self._rebuild_strip()
            self._load_panels()
            self._update()
        finally:
            self._restoring = False
        self.undo_bar.set_state(self.history.can_undo(), self.history.can_redo())

    def undo(self):
        if self.commit_timer.isActive():
            self.commit_timer.stop()
            self._commit()
        self._restore(self.history.undo())

    def redo(self):
        self._restore(self.history.redo())

    def _delete(self, kind, index):
        """Delete key: shared images and title are hidden on this picture only;
        captions are removed."""
        if not self.current or not getattr(self, "_map", None):
            return
        self._commit()
        logo_map, n_titles = self._map
        item = self.current
        if kind == "logo" and index < len(logo_map):
            item.logo_on[logo_map[index]] = False
            self.status.setText("Hidden on this picture (still on the others). Ctrl+Z to undo.")
        elif kind == "text" and index < n_titles:
            item.title_on = False
            self.status.setText("Title hidden on this picture. Ctrl+Z to undo.")
        elif kind == "text":
            k = index - n_titles
            if k < len(item.captions.lines):
                del item.captions.lines[k]
                self.captions.current = max(0, k - 1)
                self.status.setText("Caption removed. Ctrl+Z to undo.")
        self._load_panels()
        self._update()
        self.commit_timer.stop()
        self._commit()

    # -------------------------------------------------------------- preview
    def _render_size(self, w, h):
        self.render_size = (w, h)
        self.timer.start()

    def _render(self):
        item = self.current
        proxy = self.proxies.get(item.path) if item else None
        if item is None or proxy is None:
            self.canvas.set_image(None)
            self.canvas.set_message("Tick screenshots in step 1 to build a pack" if item is None
                                    else "Loading…")
            self._map = None
            return
        project, logo_map, n_titles = self.pack.project_for(item)
        clamp_crop(project.crop, *proxy.size, project.aspect)
        w = self.render_size[0]
        h = max(1, int(round(w * project.export.height / project.export.width)))
        img, hits = render(project, proxy, w, h, self.host.fonts, self.host.logos, fast=True)
        self._map = (logo_map, n_titles)
        self.canvas.set_image(pil_to_qimage(img), hits)

    def _moved(self, kind, index, cx, cy):
        if not self.current or not getattr(self, "_map", None):
            return
        logo_map, n_titles = self._map
        if kind == "logo" and index < len(logo_map):
            layer = self.pack.logos[logo_map[index]]      # shared: moves on every image
            layer.anchor, layer.cx, layer.cy = "custom", cx, cy
        elif kind == "text":
            if index < n_titles:
                line = self.pack.titles[index]            # shared title
            else:
                k = index - n_titles
                if k >= len(self.current.captions.lines):
                    return
                line = self.current.captions.lines[k]     # this image's caption
                self.captions.current = k
            line.cx, line.cy = cx, cy
        self._render()

    def _panned(self, dx, dy):
        proxy = self.proxies.get(self.current.path) if self.current else None
        if proxy is None:
            return
        sw, sh = proxy.size
        l, t, r, b = crop_rect(sw, sh, 16 / 9, self.current.crop)
        self.current.crop.cx -= dx * (r - l) / sw
        self.current.crop.cy -= dy * (b - t) / sh
        self._render()

    def _zoomed(self, factor):
        if self.current:
            self.current.crop.zoom = min(8.0, max(1.0, self.current.crop.zoom * factor))
            self._load_panels()
            self._update()

    def _drag_done(self):
        self._load_panels()
        self._update()

    # --------------------------------------------------------------- export
    def export(self):
        if not self.pack.items:
            return
        if not self.pack.name.strip():
            self.host.name_edit.setFocus()
            QMessageBox.information(self, "ModShot", "Type the map or asset name first. "
                                                     "It's used for the file names.")
            return
        folder = self.settings.export_dir()
        if not folder or not Path(folder).is_dir():
            QMessageBox.warning(self, "ModShot", "The export folder doesn't exist. Check it in Settings.")
            return
        replace = self.export_panel.replace.isChecked()
        targets, replaced = plan_files(folder, self.pack.name, len(self.pack.items), self.pack.export.fmt,
                                       replace)
        if replaced:
            names = "\n".join(p.name for p in replaced[:12]) + ("\n…" if len(replaced) > 12 else "")
            box = QMessageBox(QMessageBox.Warning, "Replace files?",
                              f"These {len(replaced)} files will be replaced:\n\n{names}", parent=self)
            ok = box.addButton("Replace", QMessageBox.DestructiveRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            if box.clickedButton() != ok:
                return
        self.export_panel.button.setEnabled(False)
        self.status.setText(f"Exporting {len(targets)} previews…")
        pack = copy.deepcopy(self.pack)
        job = Job(export_pack, pack, targets, replaced, self.host.fonts.copy(), dict(self.host.logos))
        job.signals.done.connect(self._exported)
        job.signals.failed.connect(self._export_failed)
        self.pool.start(job)

    def _exported(self, result):
        written = result
        self.export_panel.button.setEnabled(True)
        total = sum(size for _, size in written)
        first, last = written[0][0].name, written[-1][0].name
        self.status.setText(f"Saved {len(written)} previews ({files.human_size(total)}): {first}"
                            + (f" … {last}" if len(written) > 1 else ""))
        self.export_panel.replace.setChecked(False)
        self._update()

    def _export_failed(self, msg):
        self.export_panel.button.setEnabled(True)
        self.status.setText("Export failed")
        QMessageBox.critical(self, "ModShot", f"Couldn't save the previews.\n\n{msg}")


def export_pack(pack: PreviewPack, targets: list[Path], replaced: list[Path], fonts, logos):  # noqa: ARG001
    """Render and save every image in the pack (runs on a worker thread)."""
    ex = pack.export
    written = []
    for item, target in zip(pack.items, targets):   # files of the other format are never deleted
        img = Image.open(item.path)
        img.load()
        project, _, _ = pack.project_for(item)
        out, _ = render(project, img.convert("RGB"), ex.width, ex.height, fonts, logos)
        enc = encode(out, ex.fmt, auto_quality=False, quality=ex.quality)
        write_file(target, enc.data)
        written.append((target, enc.size))
    return written
