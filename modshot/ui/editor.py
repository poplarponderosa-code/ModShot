"""Mod mode: the thumbnail and previews of one mod, edited together. YouTube mode
(youtube_editor.py) is the same editor with slots instead of a filmstrip.

Everything is autosaved (no Save button). Undo and redo cover the whole mod.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from ..core import exporting, library
from ..core import layout as shared
from ..core import projects, shapes, shotfile, styles
from ..core.history import History
from ..core.model import (MAX_PREVIEWS, PREVIEW, PREVIEW_ASPECT, THUMB, THUMB_ASPECT, TONE_FIELDS, Crop,
                          ImageLayer, Layout, ModProject, TextLayer, fit_crop, pan_crop, zoom_crop)
from ..core.render import make_proxy, render, spot_in_crop
from . import icons
from .canvas import Canvas, box_of
from .canvas_text import CanvasTextBox
from .context import AppContext
from .filmstrip import Filmstrip, preview_menu, with_badge
from .real_size import PDX, PDX_RANGE, RealSizeCard, pdx_place
from .panels import (GuidesBar, ImageSection, LayersSection, PictureSection, PreviewSection, StyleSection,
                     TextSection, new_image_layer, new_shape_layer, new_text_layer)
from .shot_picker import pick_shot, pick_shots
from .tips import MOVE_LAYER, Tip
from .widgets import KIND_TIPS, ColorButton, FontCombo, Segmented, UndoBar, icon_tool, label, pil_to_qimage

ACCENT_TIP = "Accent colour: used for banner and label boxes and the frame border on this mod."
NO_ACCENT_TIP = ("Remove the accent colour. Banner and label boxes and the frame go back to your brand kit's "
                 "usual colours.")
from .workers import load_source, run_job

TILE = 150          # filmstrip tile width in px
TEXT_SIZES = (0.02, 0.4)            # how small and big a layer can be made, as with the Size sliders
IMAGE_WIDTHS = (0.03, 0.8)


class ModEditor(QWidget):
    closed = Signal()
    exportRequested = Signal()
    message = Signal(str)
    BACK, BACK_TIP = "Mods", "Back to your mods (everything is saved)"
    PLACEHOLDER = "e.g. Pine Harbour or Garden Benches"
    EXPORT_TIP = "Save the thumbnail, Preview Image and Screenshots to the Screenshots folder"
    NAME_OF = "mod"                 # whose name a title shows
    FORMAT = ""                     # "youtube" in YouTube mode
    FIRST = ("thumb", "")           # what's selected when it opens
    REAL_TIP = "See the thumbnail at the size it appears in the Paradox Mods list"
    layers_shown = True
    sample = False                  # the tour's sample: never saved or exported
    _tour_logo = None

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.mod: ModProject | None = None
        self.current: tuple[str, str] = self.FIRST
        self.sources: dict[str, tuple[Image.Image, Image.Image] | None] = {}   # path -> (proxy, small)
        self.full_sizes: dict[str, tuple[int, int]] = {}                       # path -> the screenshot's size
        self._loading_paths: set[str] = set()
        self._failed_paths: set[str] = set()
        self.history = History()
        self._dragging = False
        self._render_size = (640, 640)
        self._tile_queue: list[tuple[str, str]] = []
        self._designs: dict[str, dict] = {}     # shot -> its design when opened or last written
        self._written: set[str] = set()     # shots whose layout file this session wrote

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_top_bar())

        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(0)
        stage = QVBoxLayout()
        stage.setContentsMargins(0, 0, 0, 0)
        stage.setSpacing(0)
        stage.addWidget(self._build_canvas_bar())
        self.canvas = Canvas()
        self.canvas.set_guides(ctx.settings.guides)
        self.move_tip = Tip(ctx, MOVE_LAYER, "Drag to move. Hold Alt while dragging to move freely without "
                                             "snapping.", self.canvas)
        self.canvas.layerGrabbed.connect(self.move_tip.show_once)
        self.text_box = CanvasTextBox(self.canvas)
        self.text_box.typed.connect(self._text_typed)
        self.text_box.closed.connect(self._text_closed)
        self._typing = None                 # (layer, index) being edited on the canvas
        self._scaling = None                # (size, x, y) of the layer when its corner was grabbed
        self.real = RealSizeCard(self.canvas)
        self.real.changed.connect(self._real_changed)
        self.real.closed.connect(lambda: self.real_button.setChecked(False))
        stage.addWidget(self.canvas, 1)
        middle.addLayout(stage, 1)
        middle.addWidget(self._build_side())
        outer.addLayout(middle, 1)

        self.strip = self._build_strip()
        if self.strip is not None:
            outer.addWidget(self.strip)

        c = self.canvas
        c.layerMoved.connect(self._layer_moved)
        c.layerScaled.connect(self._layer_scaled)
        c.layerTurned.connect(self._layer_turned)
        c.editRequested.connect(self._edit_text)
        c.panned.connect(self._panned)
        c.zoomed.connect(self._zoomed)
        c.dragFinished.connect(self._drag_finished)
        c.renderSizeChanged.connect(self._size_changed)
        c.selectionChanged.connect(lambda *_: self.load_panels())
        c.deleteRequested.connect(self._delete_layer)
        c.emptyClicked.connect(self.change_shot)
        c.spotMoved.connect(self._spot_moved)

        self.render_timer = QTimer(self, singleShot=True, interval=10, timeout=self.render_now)
        self.save_timer = QTimer(self, singleShot=True, interval=700, timeout=self.save_now)
        self.history_timer = QTimer(self, singleShot=True, interval=400, timeout=self._record)
        self.tile_timer = QTimer(self, singleShot=True, interval=350, timeout=self._queue_tiles)
        self.tile_worker = QTimer(self, interval=0, timeout=self._next_tile)
        self.real_timer = QTimer(self, singleShot=True, interval=200, timeout=self._render_real)
        QShortcut(QKeySequence.Undo, self, activated=self.undo)
        QShortcut(QKeySequence.Redo, self, activated=self.redo)
        QShortcut(QKeySequence("Ctrl+Shift+Z"), self, activated=self.redo)
        ctx.brandChanged.connect(self._brand_changed)
        ctx.imagesChanged.connect(self._schedule_visuals)
        ctx.guidesChanged.connect(self._guides_changed)

    # ------------------------------------------------------------------ building
    def _build_strip(self) -> QWidget | None:
        s = Filmstrip()
        s.selectThumb.connect(lambda: self.select(("thumb", "")))
        s.pickThumb.connect(self._pick_thumb)
        s.selectPreview.connect(lambda pid: self.select(("preview", pid)))
        s.addPreview.connect(self.add_preview)
        s.reordered.connect(self._reordered)
        s.previewMenu.connect(self._preview_menu)
        s.brandAllToggled.connect(self._brand_all)
        s.removePreview.connect(self._remove_preview)
        return s

    def _build_top_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("HeaderBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 6, 12, 6)
        lay.setSpacing(10)
        back = QPushButton(self.BACK)
        icons.set_icon(back, "chevron-left", 16)
        back.setToolTip(self.BACK_TIP)
        back.clicked.connect(self.close_mod)
        lay.addWidget(back)
        self.name = QLineEdit()
        self.name.setObjectName("NameField")
        self.name.setPlaceholderText(self.PLACEHOLDER)
        self.name.setAccessibleName("Name")
        self.name.setMinimumWidth(200)
        self.name.editingFinished.connect(self._renamed)
        lay.addWidget(self.name, 1)
        lay.addWidget(self._build_name_extra())
        lay.addWidget(QLabel("Title font"))
        self.title_font = FontCombo(self.ctx.fonts, "Title font")
        self.title_font.fontChosen.connect(self._title_font)
        lay.addWidget(self.title_font)
        accent_label = QLabel("Accent")
        accent_label.setToolTip(ACCENT_TIP)
        lay.addWidget(accent_label)
        self.accent = ColorButton("#FFFFFF", "Accent colour")
        self.accent.colorChanged.connect(self._accent)
        lay.addWidget(self.accent)
        self.no_accent = icon_tool("no-colour", NO_ACCENT_TIP)
        self.no_accent.setAccessibleName("Remove the accent colour")
        self.no_accent.clicked.connect(lambda: self._accent(""))
        lay.addWidget(self.no_accent)
        self.undo_bar = UndoBar()
        self.undo_bar.undo.connect(self.undo)
        self.undo_bar.redo.connect(self.redo)
        lay.addWidget(self.undo_bar)
        self.status = label("", muted=True)
        self.status.setMinimumWidth(80)
        lay.addWidget(self.status)
        export = self.export_button = QPushButton("Export…")
        export.setObjectName("Primary")
        export.setToolTip(self.EXPORT_TIP)
        export.clicked.connect(self.exportRequested)
        lay.addWidget(export)
        return bar

    def _build_name_extra(self) -> QWidget:
        """What's next to the name: the Map / Asset switch."""
        self.kind = Segmented([("map", "Map"), ("asset", "Asset")], "map")
        self.kind.set_tooltips(KIND_TIPS)
        self.kind.changed.connect(self._kind)
        return self.kind

    def _load_name_extra(self):
        self.kind.set_value(self.mod.kind)

    def _extra_sections(self) -> list:
        """Side panel sections only this mode has, shown at the top."""
        return []

    def _build_canvas_bar(self) -> QWidget:
        bar = QWidget()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 6, 12, 0)
        self.where = label("", muted=True)
        lay.addWidget(self.where, 1)
        self.real_button = QPushButton("Real size")
        self.real_button.setCheckable(True)
        self.real_button.setToolTip(self.REAL_TIP)
        self.real_button.toggled.connect(self._toggle_real)
        lay.addWidget(self.real_button)
        lay.addSpacing(10)
        self.guides_bar = GuidesBar(self)
        lay.addWidget(self.guides_bar)
        return bar

    def _build_side(self) -> QWidget:
        scroll = self.side = QScrollArea()
        scroll.setObjectName("SideScroll")
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(380)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("SideInner")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)
        self.sec_picture = PictureSection(self)
        self.sec_preview = PreviewSection(self)
        self.sec_style = StyleSection(self)
        self.sec_layers = LayersSection(self)
        self.sec_text = TextSection(self)
        self.sec_image = ImageSection(self)
        self.sections = [*self._extra_sections(), self.sec_picture, self.sec_preview, self.sec_style,
                         self.sec_layers, self.sec_text, self.sec_image]
        for s in self.sections:
            lay.addWidget(s)
        lay.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    def render_ctx(self):
        """What drawing needs. The tour's sample shows a placeholder logo, never the user's."""
        rc = self.ctx.render_ctx(self.mod.name if self.mod else "")
        if self.sample:
            from .tour import TOUR_LOGO, placeholder_logo
            if self._tour_logo is None:
                self._tour_logo = placeholder_logo()
            rc = replace(rc, brand_logo=TOUR_LOGO, images={**rc.images, TOUR_LOGO: self._tour_logo})
        return rc

    # ------------------------------------------------------------------ opening
    def open(self, mod: ModProject, sample: bool = False):
        self.mod = mod
        self.sample = sample
        self._written.clear()
        self._designs = self._design_states()
        self._failed_paths.clear()
        self.current = self.FIRST
        self.canvas.select(None)
        self.history.reset(mod.to_dict())
        self._load_top_bar()
        self._ensure_sources()
        self.refresh_all()
        self.side.verticalScrollBar().setValue(0)
        self.status.setText("Sample: not saved" if sample else "Saved")

    def _load_top_bar(self):
        m = self.mod
        self.name.setText(m.name)
        self._load_name_extra()
        self.title_font.set_font(m.title_family, m.title_style)
        self.accent.set_color(m.accent or "#FFFFFF")
        self.no_accent.setEnabled(bool(m.accent))
        self.accent.setToolTip(ACCENT_TIP + (f" Now {m.accent}." if m.accent else " None set: your brand kit's "
                                                                                  "usual colours are used."))

    def close_mod(self):
        self.flush()
        self.mod = None
        self.sample = False
        self.sources.clear()
        self.closed.emit()

    def flush(self):
        """Save now if anything is waiting."""
        self.text_box.finish()
        if self.history_timer.isActive():
            self.history_timer.stop()
            self._record()
        self.write_shots()
        if self.save_timer.isActive() or self.status.text() == "Saving…":
            self.save_timer.stop()
            self.save_now()

    def shot_designs(self) -> list[tuple]:
        """(picture, format, layout) for every picture whose shot could keep its design."""
        m = self.mod
        return [(m.thumb, THUMB, m.thumb_layout)] + [(p, PREVIEW, m.branded) for p in m.previews
                                                     if p.kind == "branded"]

    def _design_states(self) -> dict[str, dict]:
        out = {}
        for pic, _fmt, layout in self.shot_designs():
            if pic.shot and pic.shot not in out:
                look = {k: v for k, v in pic.to_dict().items() if k in ("crop", *shotfile.PICTURE_FIELDS)}
                out[pic.shot] = {"name": self.mod.name, "picture": look, "layout": layout.to_dict()}
        return out

    def write_shots(self):
        """Save edits back into the shots' own layout files (shotfile.py says when that's safe)."""
        if self.mod is None or self.sample:
            return
        before, self._designs = self._designs, self._design_states()
        folder = self.ctx.screenshots_dir
        done = set()
        for pic, fmt, layout in self.shot_designs():
            if pic.shot in done or self._designs.get(pic.shot) == before.get(pic.shot):
                continue                    # not edited since it was opened or last written
            done.add(pic.shot)
            own = pic.own_layout or pic.shot in self._written
            if not shotfile.may_write(pic.shot, fmt, own, folder):
                continue
            try:
                wrote = shotfile.save_edits(pic.shot, pic, layout, fmt, self.mod.name, self.ctx.settings.guides)
            except (OSError, shared.LayoutError) as exc:
                self.message.emit(f"Your edits are saved in ModShot, but not in the shot's layout file: {exc}")
                continue
            if wrote:
                self._written.add(pic.shot)
                pic.own_layout = True
                self.status.setText("Saving…")

    # ------------------------------------------------------------------ selection and lookups
    def select(self, sel: tuple[str, str]):
        if self.mod is None:
            return
        if sel[0] == "preview" and not any(p.id == sel[1] for p in self.mod.previews):
            sel = ("thumb", "")
        if sel != self.current:
            self.text_box.finish()
            self.current = sel
            self.canvas.select(None)
        self.strip.set_selected(sel)
        self.canvas.set_aspect(self.current_aspect())
        self.canvas.set_output_size(*self.output_size())
        self.load_panels()
        self.render_timer.start()

    def current_item(self):
        if self.mod is None or self.current[0] != "preview":
            return None
        return next((p for p in self.mod.previews if p.id == self.current[1]), None)

    def current_picture(self):
        if self.mod is None:
            return None
        return self.mod.thumb if self.current[0] == "thumb" else self.current_item()

    def current_format(self) -> str:
        return THUMB if self.current[0] == "thumb" else PREVIEW

    def current_aspect(self) -> float:
        return THUMB_ASPECT if self.current[0] == "thumb" else PREVIEW_ASPECT

    def picture_aspect(self) -> float:
        """Of the picture being edited (a split's slots aren't 16:9)."""
        return self.current_aspect()

    def current_layout(self) -> Layout | None:
        if self.mod is None:
            return None
        if self.current[0] == "thumb":
            return self.mod.thumb_layout
        item = self.current_item()
        return self.mod.branded if item is not None and item.kind == "branded" else None

    def selected_index(self) -> int | None:
        sel = self.canvas.selected()
        lay = self.current_layout()
        if sel and sel[0] in ("text", "image") and lay is not None and 0 <= sel[1] < len(lay.layers):
            return sel[1]
        return None

    def select_layer(self, index: int):
        lay = self.current_layout()
        if lay is None or not (0 <= index < len(lay.layers)):
            return
        kind = "text" if isinstance(lay.layers[index], TextLayer) else "image"
        self.canvas.select((kind, index))

    # ------------------------------------------------------------------ panels
    def load_panels(self):
        if self.mod is None:
            return
        lay = self.current_layout()
        item = self.current_item()
        sel = self.selected_index()
        layer = lay.layers[sel] if lay is not None and sel is not None else None
        self.sec_preview.setVisible(item is not None)
        self.sec_style.setVisible(lay is not None)
        self.sec_layers.setVisible(lay is not None)
        self.sec_text.setVisible(isinstance(layer, TextLayer))
        self.sec_image.setVisible(isinstance(layer, ImageLayer))
        for sec in self.sections:
            if sec.isVisibleTo(sec.parentWidget()):
                sec.load()
        self.where.setText(self.where_text())
        self.guides_bar.load()
        self._sync_where()

    def where_rows(self) -> tuple[bool, bool]:
        """Which "where it appears" switches apply: the PDX badge (a map's thumbnail)
        and the loading screen (a map's Preview Image)."""
        if self.mod is None or not self.mod.is_map:
            return False, False
        if self.current[0] == "thumb":
            return True, False
        return False, bool(self.mod.previews) and self.mod.previews[0].id == self.current[1]

    def _sync_where(self):
        badge, loading = self.where_rows()
        g = self.ctx.settings.guides
        self.canvas.set_where(badge and g.get("pdx_badge", True) is not False,
                              loading and bool(g.get("loading_screen")))

    def where_text(self) -> str:
        w, h = self.output_size()
        if self.current[0] == "thumb":
            return f"Thumbnail · 1:1 · {w} × {h}"
        item = self.current_item()
        n = next((i for i, p in enumerate(self.mod.previews) if p.id == self.current[1]), 0)
        return f"{self.mod.image_label(n)} · 16:9 · {w} × {h} · {item.kind.capitalize() if item else ''}"

    def refresh_all(self):
        self._refresh_strip()
        self.select(self.current)
        self._update_undo()

    def _refresh_strip(self):
        if self.mod is None:
            return
        m = self.mod
        self.strip.set_items([(p.id, p.kind, m.image_label(i)) for i, p in enumerate(m.previews)], self.current,
                             m.is_map)
        self.strip.set_thumb_empty(not m.thumb.shot)
        self.strip.set_brand_all(bool(self.mod.previews) and all(p.kind == "branded" for p in self.mod.previews))
        self._queue_tiles()

    # ------------------------------------------------------------------ edits
    def layout_edited(self):
        """A layer or style of the current layout changed."""
        if self.mod is None:
            return
        self._design_changed()
        self._changed()

    def _design_changed(self):
        """Keep the thumbnail's and the Branded images' designs in step."""
        if self.current[0] == "thumb":
            styles.refresh_branded(self.mod)
        elif self.current_layout() is self.mod.branded and self.mod.branded_linked:
            self.mod.branded_linked = False
            self.sec_preview.load()

    def picture_edited(self):
        self._changed()

    def structure_edited(self):
        """Something that changes which panels or tiles show."""
        self._refresh_strip()
        self.load_panels()
        self._changed()

    def _changed(self):
        self.render_timer.start()
        self.save_timer.start()
        self.history_timer.start()
        self.tile_timer.start()
        self.status.setText("Saving…")

    def save_now(self):
        if self.mod is None:
            return
        if self.sample:
            self.status.setText("Sample: not saved")
            return
        self.mod.touch()
        try:
            projects.save(self.mod)
        except (OSError, projects.ProjectError) as exc:
            self.status.setText("Not saved")
            self.status.setToolTip(str(exc))
            return
        self.status.setText("Saved")
        self.status.setToolTip("Everything is saved automatically")

    # ------------------------------------------------------------------ undo
    def _record(self):
        if self.mod is not None and self.history.record(self.mod.to_dict()):
            self._update_undo()

    def _update_undo(self):
        self.undo_bar.set_state(self.history.can_undo(), self.history.can_redo())

    def _restore(self, state):
        if state is None:
            return
        self.mod = type(self.mod).from_dict(state)
        self.canvas.select(None)
        self._load_top_bar()
        self._ensure_sources()
        self.refresh_all()
        self.save_timer.start()
        self.status.setText("Saving…")

    def undo(self):
        self.text_box.finish()
        if self.history_timer.isActive():
            self.history_timer.stop()
            self._record()
        self._restore(self.history.undo())

    def redo(self):
        self.text_box.finish()
        self._restore(self.history.redo())

    # ------------------------------------------------------------------ top bar
    def _renamed(self):
        if self.mod is None:
            return
        name = self.name.text().strip()
        if not name:
            self.name.setText(self.mod.name)
            return
        if name != self.mod.name:
            self.mod.set_name(name)
            self.structure_edited()

    def _kind(self, k):
        """Map or Asset: changes the image labels now and the export names on the next export."""
        if self.mod is not None and k != self.mod.kind:
            self.mod.kind = k
            self.structure_edited()

    def _title_font(self, family, style):
        if self.mod is not None:
            self.mod.set_title_font(family, style)
            self.structure_edited()

    def _accent(self, colour):
        if self.mod is None:
            return
        styles.change_accent(self.ctx.settings.brand, self.mod, colour)
        self._load_top_bar()
        self.structure_edited()

    # ------------------------------------------------------------------ guides
    def guides_edited(self):
        """The Guides box changed the app-wide guide setting."""
        self.ctx.save()
        self.ctx.guidesChanged.emit()

    def _guides_changed(self):
        self.canvas.set_guides(self.ctx.settings.guides)
        self.guides_bar.load()
        self._sync_where()

    # ------------------------------------------------------------------ positions
    def output_size(self) -> tuple[int, int]:
        """The current image's export size, for distances and typed positions in pixels."""
        if self.mod is None:
            return 1024, 1024
        p = self.mod.export
        if self.current[0] == "thumb":
            size = max(exporting.THUMB_SIZES[-1], min(exporting.THUMB_SIZES[0], int(p.thumb_size)))
            return size, size
        item = self.current_item()
        full = self.full_sizes.get(item.shot) if item is not None else None
        if p.preview_w > 0 and p.preview_h > 0 or full is None:
            return (p.preview_w, p.preview_h) if p.preview_w > 0 else (1920, 1080)
        return exporting.preview_size(p, full[0], full[1], item.crop)

    def layer_position(self) -> tuple[int, int] | None:
        """The selected layer's top-left corner in export pixels (its box, rotation included)."""
        i = self.selected_index()
        hit = self.canvas.hit_for(self.canvas.selected()) if i is not None else None
        if hit is None:
            return None
        x0, y0, _, _ = box_of(hit)
        w, h = self.output_size()
        return int(round(x0 * w)), int(round(y0 * h))

    def set_layer_position(self, x: int | None = None, y: int | None = None):
        lay = self.current_layout()
        i = self.selected_index()
        hit = self.canvas.hit_for(self.canvas.selected()) if i is not None else None
        if lay is None or hit is None:
            return
        x0, y0, _, _ = box_of(hit)
        w, h = self.output_size()
        layer = lay.layers[i]
        if x is not None:
            layer.x += x / w - x0
        if y is not None:
            layer.y += y / h - y0
        self.layout_edited()
        self.render_now()
        self.sec_layers.update_position()

    # ------------------------------------------------------------------ canvas
    def _size_changed(self, w, h):
        self._render_size = (w, h)
        self.render_timer.start()

    def _layer_at(self, kind, index):
        lay = self.current_layout()
        if lay is None or kind not in ("text", "image") or not (0 <= index < len(lay.layers)):
            return None
        return lay.layers[index]

    def _layer_moved(self, kind, index, x, y):
        layer = self._layer_at(kind, index)
        if layer is not None:
            layer.x, layer.y = x, y
            self._layer_dragged()

    def _layer_turned(self, kind, index, angle, x, y):
        layer = self._layer_at(kind, index)
        if layer is not None:
            layer.rotation, layer.x, layer.y = angle, x, y
            self._layer_dragged()

    def _layer_scaled(self, kind, index, times, fx, fy):
        """A corner was dragged: `times` the size it had when grabbed, with (fx, fy) staying put."""
        layer = self._layer_at(kind, index)
        if layer is None:
            return
        key, (lo, hi) = ("size", TEXT_SIZES) if kind == "text" else ("width", IMAGE_WIDTHS)
        if self._scaling is None:
            self._scaling = getattr(layer, key), layer.x, layer.y
        size, x, y = self._scaling
        times = min(max(size * times, min(lo, size)), max(hi, size)) / size
        setattr(layer, key, size * times)
        layer.x, layer.y = fx + (x - fx) * times, fy + (y - fy) * times
        self._layer_dragged()

    def _layer_dragged(self):
        self._dragging = True
        self._design_changed()
        self.render_now()

    def _src_size(self, pic) -> tuple[int, int] | None:
        src = self.sources.get(pic.shot) if pic and pic.shot else None
        return src[0].size if src else None

    def _panned(self, dx, dy):
        pic = self.current_picture()
        size = self._src_size(pic)
        if size:
            pic.crop = pan_crop(pic.crop, dx, dy, *size, self.picture_aspect())
            self._dragging = True
            self.render_now()

    def _zoomed(self, factor, ax, ay):
        pic = self.current_picture()
        size = self._src_size(pic)
        if size:
            pic.crop = zoom_crop(pic.crop, factor, *size, self.picture_aspect(), (ax, ay))
            self.render_now()

    def _spot_moved(self, x, y):
        pic = self.current_picture()
        size = self._src_size(pic)
        if size:
            c = fit_crop(pic.crop, *size, self.picture_aspect())
            pic.spot_x, pic.spot_y = c.x + x * c.w, c.y + y * c.h
            self._dragging = True
            self.render_now()

    def spot_point(self) -> tuple[float, float] | None:
        """Where the spotlight's handle is, in fractions of the crop."""
        pic = self.current_picture()
        size = self._src_size(pic)
        if not size or not pic.spotlight:
            return None
        return spot_in_crop(pic.spot(), fit_crop(pic.crop, *size, self.picture_aspect()))

    # -- typing on the canvas
    def _edit_text(self, kind, index):
        """Text was double-clicked. Typing into text that shows the name turns that off
        and keeps what was typed: the name itself only changes in the name field."""
        if kind == "caption":
            box = self.sec_preview.caption
            self.side.ensureWidgetVisible(box)
            box.setFocus()
            box.selectAll()
            return
        layer = self._layer_at(kind, index)
        if layer is None:
            return
        self._typing = layer, index
        hint = "Enter for a new line. Click outside or press Esc to finish."
        if layer.follow_name:
            hint = (f"This shows the {self.NAME_OF}'s name. Typing here turns that off for this text; the name "
                    f"stays as it is. " + hint)
        self.text_box.open(self.mod.name if layer.follow_name else layer.text,
                           self._typing_rect(), False, hint)

    def _typing_rect(self) -> QRectF:
        """Where the text being edited is on the canvas."""
        hit = self.canvas.hit_for(("text", self._typing[1]))
        x0, y0, x1, y1 = box_of(hit) if hit is not None else (0.5, 0.5, 0.5, 0.5)
        return QRectF(self.canvas._at(x0, y0), self.canvas._at(x1, y1))

    def _text_typed(self, text):
        if self._typing is None:
            return
        layer, index = self._typing
        if layer.follow_name:
            if text == self.mod.name:
                return
            layer.follow_name = False           # the name stays; this text no longer shows it
        layer.text = text
        self.layout_edited()
        self.render_now()
        if text.strip():
            self.canvas.select(("text", index))     # emptying it hid the layer
            self.sec_text.load()
            if self._typing_rect().intersects(QRectF(self.text_box.geometry())):
                self.text_box.place(self._typing_rect())

    def _text_closed(self, text):
        if self._typing is None:
            return
        self._typing = None
        self.load_panels()

    def _drag_finished(self):
        self._dragging = False
        self._scaling = None
        self.load_panels()
        self._changed()

    def _delete_layer(self, kind, index):
        lay = self.current_layout()
        if lay is None or kind not in ("text", "image") or not (0 <= index < len(lay.layers)):
            return
        del lay.layers[index]
        self.layout_edited()
        self.structure_edited()

    # ------------------------------------------------------------------ rendering
    def render_now(self):
        if self.mod is None:
            return
        pic = self.current_picture()
        if pic is None:
            return
        src = self.source_or_message(pic)
        if src is None:
            return
        w, h = self._render_size
        captions = styles.captions_for(self.ctx.settings.brand, self.mod, pic) if self.current[0] == "preview" else []
        layout = self.current_layout() or Layout()
        img, hits = render(src[0], pic.crop, layout, w, h, self.render_ctx(), pic.boost, captions,
                           fast=self._dragging, tone=pic.tone(), spot=pic.spot())
        self.canvas.set_image(pil_to_qimage(img), hits)
        self.canvas.set_spot(self.spot_point())
        if self.sec_layers.isVisible():
            self.sec_layers.update_position()
        self.real_later()

    def picture_image(self, w: int, h: int) -> Image.Image | None:
        """The current image as it's exported (from the canvas's copy of the screenshot), or None."""
        pic = self.current_picture()
        src = self.sources.get(pic.shot) if pic is not None and pic.shot else None
        if src is None:
            return None
        captions = styles.captions_for(self.ctx.settings.brand, self.mod, pic) if self.current[0] == "preview" else []
        img, _ = render(src[0], pic.crop, self.current_layout() or Layout(), w, h, self.render_ctx(),
                        pic.boost, captions, tone=pic.tone(), spot=pic.spot())
        return img

    def check_source(self, path: str) -> Image.Image | None:
        """The small copy of a screenshot the canvas already has, for the checks before export."""
        src = self.sources.get(path)
        return src[1] if src else None

    # ------------------------------------------------------------------ real size
    def real_size_places(self) -> list:
        """Where the current image is shown small: (key, name, (w, h)). Previews show large."""
        if self.current[0] != "thumb":
            return []
        px = int(self.ctx.settings.real_size.get("pdx", 218) or 218)
        return [pdx_place(min(max(px, PDX_RANGE[0]), PDX_RANGE[1]))]

    def real_size_note(self) -> str:
        return ("Paradox Mods shows the Preview Image and Screenshots large (684 px wide or more, also in the game), "
                "so there's no small size to check. Pick the thumbnail to see it at real size.")

    def real_size_sub(self) -> str:
        return "Map" if self.mod.is_map else "Asset"

    def _toggle_real(self, on: bool):
        if on:
            self.real.open()
            self._load_real()
            self._render_real()
        else:
            self.real.hide()

    def _load_real(self):
        r = self.ctx.settings.real_size
        self.real.set_places(self.real_size_places(), r.get("youtube", "search"), int(r.get("pdx", 218) or 218))

    def _real_changed(self):
        r = self.ctx.settings.real_size
        if self.real.key() == PDX:
            r["pdx"] = self.real.px.value()
        elif self.real.key():
            r["youtube"] = self.real.key()
        self.ctx.save()
        self._render_real()

    def real_later(self):
        if self.real.isVisible():
            self.real_timer.start()

    def _render_real(self):
        if self.mod is None or not self.real.isVisible():
            return
        self._load_real()
        size = self.real.size()
        if size is None:
            self.real.show_note(self.real_size_note())
            return
        dpr = self.real.devicePixelRatioF() or 1.0
        w, h = max(1, round(size[0] * dpr)), max(1, round(size[1] * dpr))
        ow = min(self.output_size()[0], w * 3)          # drawn bigger, then made smaller, as a browser does
        img = self.picture_image(ow, max(1, round(ow * h / w)))
        if img is None:
            self.real.show_note("Pick a screenshot first.")
            return
        self.real.show_image(img.resize((w, h), Image.LANCZOS), dpr, self.mod.name, self.real_size_sub())

    def source_or_message(self, pic):
        """The picture's proxies, or None after saying on the canvas why there are none yet."""
        if not pic.shot:
            self.canvas.set_message("", "Pick a screenshot…")
            return None
        src = self.sources.get(pic.shot)
        if src is None:
            if pic.shot in self._loading_paths:
                self.canvas.set_message("Opening the screenshot…")
            elif not Path(pic.shot).is_file():
                self.canvas.set_message(f"{Path(pic.shot).name} can't be found.", "Pick another screenshot…")
            elif pic.shot in self._failed_paths:
                self.canvas.set_message(f"Couldn't open {Path(pic.shot).name}.", "Pick another screenshot…")
            else:
                self._load_source(pic.shot)
                self.canvas.set_message("Opening the screenshot…")
        return src

    def _schedule_visuals(self):
        self.render_timer.start()
        self.tile_timer.start()

    def _brand_changed(self):
        if self.mod is not None:
            for lay in self.mod.layouts():
                styles.apply_logo_change(lay, self.ctx.settings.brand)
        self._schedule_visuals()

    # ------------------------------------------------------------------ sources
    def _ensure_sources(self):
        if self.mod is None:
            return
        wanted = {p.shot for p in self.mod.pictures()}
        wanted.discard("")
        for path in wanted:
            if path not in self.sources and path not in self._loading_paths and Path(path).is_file():
                self._load_source(path)

    def _load_source(self, path: str):
        self._loading_paths.add(path)
        run_job(_load_proxies, path, done=self._source_loaded,
                failed=lambda msg, p=path: self._source_failed(p, msg))

    def _source_loaded(self, res):
        path, proxy, small, full_size = res
        self._loading_paths.discard(path)
        self.sources[path] = (proxy, small)
        self.full_sizes[path] = full_size
        if self.mod is not None:
            self.where.setText(self.where_text())
        self.canvas.set_output_size(*self.output_size())
        self._schedule_visuals()

    def _source_failed(self, path, msg):
        self._loading_paths.discard(path)
        self._failed_paths.add(path)
        self.render_timer.start()

    # ------------------------------------------------------------------ filmstrip tiles
    def _queue_tiles(self):
        if self.mod is None:
            return
        self._tile_queue = [("thumb", "")] + [("preview", p.id) for p in self.mod.previews]
        self.tile_worker.start()

    def _next_tile(self):
        if not self._tile_queue or self.mod is None:
            self.tile_worker.stop()
            return
        kind, pid = self._tile_queue.pop(0)
        if kind == "thumb":
            pic, aspect, lay, caps = self.mod.thumb, THUMB_ASPECT, self.mod.thumb_layout, []
        else:
            pic = next((p for p in self.mod.previews if p.id == pid), None)
            if pic is None:
                return
            aspect = PREVIEW_ASPECT
            lay = styles.layout_for(self.mod, pic)
            caps = styles.captions_for(self.ctx.settings.brand, self.mod, pic)
        src = self.sources.get(pic.shot) if pic.shot else None
        w = TILE if kind == "preview" else 96
        h = int(round(w / aspect))
        if src is None:
            img = Image.new("RGB", (w, h), (90, 94, 100))
        else:
            img, _ = render(src[1], pic.crop, lay, w * 2, h * 2, self.render_ctx(), pic.boost,
                            caps, fast=True, tone=pic.tone(), spot=pic.spot())
            img = img.resize((w, h), Image.BILINEAR)
        if kind == "thumb":
            if pic.shot:
                self.strip.set_thumb_image(img)
        else:
            n = next(i for i, p in enumerate(self.mod.previews) if p.id == pid)
            self.strip.set_preview_image(pid, with_badge(img, pic.kind, self.mod.image_label(n)))

    # ------------------------------------------------------------------ actions from panels
    def change_shot(self):
        pic = self.current_picture()
        if pic is None:
            return
        path = pick_shot(self.ctx, self, self.pick_title())
        if path:
            pic.shot = path
            pic.crop = Crop()
            pic.spot_x = pic.spot_y = -1.0
            pic.own_layout = False
            self._ensure_sources()
            self.structure_edited()

    def pick_title(self) -> str:
        return "Pick the thumbnail's screenshot" if self.current[0] == "thumb" else "Pick this image's screenshot"

    def use_shot(self, shot, role: str, use_layout: bool):
        """A shot opened from Library goes into this mod, as one undo step."""
        if self.mod is None:
            return
        added = library.add_to_mod(self.mod, shot, role, use_layout)
        if added is None:
            return
        for path, state in self._design_states().items():      # as it came, so nothing to write back yet
            if path == shot.path:
                self._designs[path] = state
        if use_layout and role == PREVIEW:
            self._written -= {p.shot for p in self.mod.previews[:-1]}     # they no longer own the shared design
        self.canvas.select(None)
        self.current = ("preview", added) if added else ("thumb", "")
        self._ensure_sources()
        self.structure_edited()
        self.select(self.current)

    def _pick_thumb(self):
        """The "+" on the thumbnail's tile."""
        self.select(("thumb", ""))
        self.change_shot()

    def reset_crop(self):
        pic = self.current_picture()
        if pic is not None:
            pic.crop = Crop()
            self.picture_edited()

    def reset_tone(self):
        pic = self.current_picture()
        if pic is not None:
            for k in TONE_FIELDS:
                setattr(pic, k, 0.0)
            pic.spotlight, pic.spot_x, pic.spot_y = 0.0, -1.0, -1.0
            self.load_panels()
            self.picture_edited()

    def _remove_preview(self, pid):
        """Delete on a filmstrip tile: out of the mod (no file is touched); Ctrl+Z undoes."""
        if self.mod is None or not any(p.id == pid for p in self.mod.previews):
            return
        index = next(i for i, p in enumerate(self.mod.previews) if p.id == pid)
        self.mod.remove_preview(pid)
        if self.current == ("preview", pid):
            rest = self.mod.previews
            self.current = ("preview", rest[min(index, len(rest) - 1)].id) if rest else ("thumb", "")
            self.canvas.select(None)
        self.structure_edited()
        self.select(self.current)
        self.strip.list.setFocus()

    def boost_all_previews(self):
        pic = self.current_picture()
        if pic is not None and self.mod is not None:
            for p in self.mod.previews:
                p.copy_tone(pic)
            self.picture_edited()

    def reset_branded(self):
        if self.mod is not None:
            styles.reset_branded(self.mod)
            self.canvas.select(None)
            self.structure_edited()

    def add_preview(self):
        if self.mod is None or not self.mod.can_add_preview():
            return
        room = MAX_PREVIEWS - len(self.mod.previews)
        paths = pick_shots(self.ctx, self, "Add images", limit=room)
        added = [self.mod.add_preview(p) for p in paths[:room]]
        added = [a for a in added if a is not None]
        if not added:
            return
        self._ensure_sources()
        self.current = ("preview", added[0].id)
        self.canvas.select(None)
        self.structure_edited()
        self.select(self.current)

    def _reordered(self, ids):
        by_id = {p.id: p for p in self.mod.previews}
        self.mod.previews = [by_id[i] for i in ids if i in by_id]
        self.structure_edited()

    def _brand_all(self, on):
        if self.mod is None:
            return
        if on:
            self.mod.brand_all()
        else:
            for n, p in enumerate(self.mod.previews):
                p.kind = "branded" if n == 0 else "plain"
        self.structure_edited()

    def _preview_menu(self, pid, pos):
        item = next((p for p in self.mod.previews if p.id == pid), None)
        if item is None:
            return
        first = bool(self.mod.previews) and self.mod.previews[0].id == pid
        menu, acts = preview_menu(self, item.kind, self.mod.is_map, first)
        chosen = menu.exec(pos)
        if chosen is None:
            return
        if chosen in (acts["branded"], acts["caption"], acts["plain"]):
            item.kind = next(k for k in ("branded", "caption", "plain") if acts[k] is chosen)
        elif chosen is acts["shot"]:
            self.select(("preview", pid))
            self.change_shot()
            return
        elif chosen is acts["first"]:
            self.mod.previews.remove(item)
            self.mod.previews.insert(0, item)
        elif chosen is acts["remove"]:
            self.mod.remove_preview(pid)
            if self.current == ("preview", pid):
                self.current = ("thumb", "")
        self.structure_edited()
        self.select(self.current)

    def apply_builtin(self, name: str):
        if self.mod is None:
            return
        built = styles.build(name, self.ctx.settings.brand, self.mod)
        self._apply_layout(built, THUMB_ASPECT)

    def apply_preset_file(self, path: Path):
        try:
            doc = shared.load(path)
        except shared.LayoutError as exc:
            QMessageBox.information(self, "ModShot", str(exc))
            return
        lay = shared.layout_from_doc(doc, self.ctx.settings.brand.logo_file)
        src_aspect = THUMB_ASPECT if doc.get("format") == THUMB else PREVIEW_ASPECT
        missing = shared.missing_fonts(lay, self.ctx.fonts)
        self._apply_layout(lay, src_aspect)
        if missing:
            QMessageBox.information(self, "ModShot", "\n".join(missing))

    def _apply_layout(self, lay: Layout, src_aspect: float):
        lay.set_name(self.mod.name)
        if self.current[0] == "thumb":
            self.mod.thumb_layout = styles.convert(lay, src_aspect, THUMB_ASPECT)
            styles.refresh_branded(self.mod)
        else:
            self.mod.branded = styles.convert(lay, src_aspect, PREVIEW_ASPECT)
            self.mod.branded_linked = False
        styles.apply_logo_change(self.mod.thumb_layout, self.ctx.settings.brand)
        styles.apply_logo_change(self.mod.branded, self.ctx.settings.brand)
        self.canvas.select(None)
        self.structure_edited()

    def add_text(self):
        lay = self.current_layout()
        if lay is None:
            return
        lay.layers.append(new_text_layer(self))
        self.layout_edited()
        self.canvas.select(("text", len(lay.layers) - 1))
        self.structure_edited()

    def add_image(self):
        lay = self.current_layout()
        if lay is None:
            return
        lay.layers.append(new_image_layer(self))
        self.layout_edited()
        self.canvas.select(("image", len(lay.layers) - 1))
        self.structure_edited()

    def add_shape(self, shape: str):
        lay = self.current_layout()
        if lay is None:
            return
        lay.layers.append(new_shape_layer(self, shape))
        self.layout_edited()
        self.canvas.select(("image", len(lay.layers) - 1))
        self.structure_edited()

    def share_shape(self, shape: str) -> str:
        """The shape's file name; its picture goes into the shared Images folder for Photo Mode Overlay."""
        try:
            return shapes.share(shape, self.ctx.data_dir) if self.ctx.data_dir else shapes.file_name(shape)
        except OSError:
            return shapes.file_name(shape)          # ModShot draws it without the file

    def remove_selected(self):
        i = self.selected_index()
        if i is not None:
            self._delete_layer("text", i)
            self.canvas.select(None)

    def reorder_selected(self, front: bool):
        lay = self.current_layout()
        i = self.selected_index()
        if lay is None or i is None:
            return
        j = lay.bring_to_front(i) if front else lay.send_to_back(i)
        self.layout_edited()
        self.select_layer(j)
        self.structure_edited()


def _load_proxies(path: str):
    """Off the UI thread: the screenshot as a 2048 px proxy for the canvas and a
    small one for filmstrip tiles. The full size is only opened for export."""
    _p, full, proxy = load_source(path)
    size = full.size
    del full
    return path, proxy, make_proxy(proxy, 480), size
