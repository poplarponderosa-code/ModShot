"""YouTube mode: one thumbnail in its own session. It's the mod editor (editor.py) with
picture slots instead of a filmstrip, and no map or asset setup."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QWidget

from ..core import layout as shared
from ..core import projects, reference, split, styles, youtube
from ..core.model import PREVIEW_ASPECT, YOUTUBE, Layout
from ..core.render import render_split
from .editor import ModEditor
from .panels import Section
from .real_size import YOUTUBE_PLACES
from .widgets import ColorButton, Segmented, SliderRow, SwitchRow, label, pil_to_qimage

NAME_PLACEHOLDER = "e.g. Building a harbour"
LINE_UP = "Line up in game…"


class TitleStyleCombo(QComboBox):
    """"Use title style from…": borrow a mod's name and title font."""
    modChosen = Signal(object)          # ModProject

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName("Use title style from a mod")
        self.setToolTip("Borrow the name and title font of one of your mods")
        self.activated.connect(self._chosen)

    def fill(self):
        self.clear()
        self.addItem("Use title style from…", None)
        for r in projects.list_recent():
            if r.status == "ok":
                self.addItem(r.name, str(r.path))
        self.setEnabled(self.count() > 1)

    def _chosen(self, _i):
        path = self.currentData()
        self.setCurrentIndex(0)
        if path:
            try:
                self.modChosen.emit(projects.load(path))
            except projects.ProjectError:
                self.fill()             # it's gone or can't be read any more


class SplitSection(Section):
    """How many pictures, and the lines between them."""

    def __init__(self, editor, parent=None):
        super().__init__("Pictures", parent)
        self.ed = editor
        self.kind = Segmented([("single", "Single"), ("two", "Split in two"), ("strips", "Strips"),
                               ("grid", "Grid")], "single")
        self.kind.set_tooltips({"single": "One picture", "two": "Two pictures side by side",
                                "strips": "3, 4 or 5 tall slices", "grid": "Four pictures, 2 × 2"})
        self.kind.changed.connect(lambda v: self._set("kind", v))
        self.add(self.kind)
        self.count = Segmented([(str(n), f"{n} strips") for n in split.STRIP_COUNTS], "3")
        self.count.changed.connect(lambda v: self._set("count", int(v)))
        self.add(self.count)
        self.slanted = SwitchRow("Slanted line", False)
        self.slanted.switch.toggled.connect(lambda on: self._set("slanted", on))
        self.add(self.slanted)
        self.colour = ColorButton("#FFFFFF", "Line colour")
        self.colour.colorChanged.connect(lambda c: self._set("line_color", c))
        self.line = SwitchRow("Dividing lines", True, [self.colour])
        self.line.switch.toggled.connect(lambda on: self._set("line_width", 0.01 if on else 0.0))
        self.add(self.line)
        self.width = SliderRow("Thickness", 1, 40, 10, lambda v: f"{v / 10:.1f}%")
        self.width.valueChanged.connect(lambda v: self._set("line_width", v / 1000))
        self.add(self.width)
        self.hint = label("Click an empty part of the image to pick its screenshot. Drag a picture to move it; "
                          "scroll to zoom.", muted=True, wrap=True)
        self.add(self.hint)
        self.waiting = label("", wrap=True)
        self.waiting.hide()
        self.add(self.waiting)

    def load(self):
        s = self.ed.mod.split
        self._loading = True
        self.kind.set_value(s.kind)
        self.count.set_value(str(split.strip_count(s)))
        self.slanted.switch.setChecked(s.slanted)
        self.colour.set_color(s.line_color)
        self.line.switch.setChecked(s.line_width > 0)
        self.width.set_value(int(round(s.line_width * 1000)))
        several = s.kind != "single"
        self.count.setVisible(s.kind == "strips")
        self.slanted.setVisible(s.kind == "two")
        for w in (self.line, self.hint):
            w.setVisible(several)
        self.width.setVisible(several and s.line_width > 0)
        self._loading = False

    def _set(self, key, value):
        if self._loading or self.ed.mod is None:
            return
        setattr(self.ed.mod.split, key, value)
        if key in ("line_color", "line_width"):
            self.width.setVisible(self.ed.mod.split.line_width > 0)
            if key == "line_width":
                self._loading = True
                self.width.set_value(int(round(value * 1000)))
                self._loading = False
            self.ed.picture_edited()
        else:
            self.ed.split_edited()


class YouTubeEditor(ModEditor):
    lineUpRequested = Signal(int)       # the empty picture to line up in the game (lineup.py)
    BACK, BACK_TIP = "YouTube", "Back to your YouTube thumbnails (everything is saved)"
    PLACEHOLDER = NAME_PLACEHOLDER
    EXPORT_TIP = "Save the thumbnail to your YouTube folder"
    REAL_TIP = "See the thumbnail at the size it appears on YouTube: search, home page or suggested videos"
    NAME_OF = "thumbnail"
    FORMAT = YOUTUBE
    FIRST = ("slot", "0")

    # ------------------------------------------------------------------ building
    def _build_strip(self) -> QWidget | None:
        c = self.canvas
        c.pictureGrabbed.connect(self._grab_slot)
        c.pictureClicked.connect(self._click_slot)
        return None

    def _build_name_extra(self) -> QWidget:
        self.title_style = TitleStyleCombo()
        self.title_style.modChosen.connect(self._use_title_style)
        return self.title_style

    def _load_name_extra(self):
        self.title_style.fill()

    def _extra_sections(self) -> list:
        self.sec_split = SplitSection(self)
        return [self.sec_split]

    def _use_title_style(self, mod):
        if self.mod is not None:
            self.mod.set_name(mod.name)
            self.mod.set_title_font(mod.title_family, mod.title_style)
            self._load_top_bar()
            self.structure_edited()

    # ------------------------------------------------------------------ opening
    def open(self, yt, sample: bool = False):
        self.layers_shown = True
        super().open(yt, sample)
        self._guides_changed()
        self.show_waiting(self.ctx.settings.lineup)

    def shot_designs(self) -> list[tuple]:
        """Only a thumbnail made of one picture matches what a shot's layout file can hold."""
        return [(self.mod.slot(0), YOUTUBE, self.mod.layout)] if self.mod.split.kind == "single" else []

    # ------------------------------------------------------------------ slots
    def slot_index(self) -> int:
        return min(int(self.current[1]), self.mod.slot_count - 1)

    def slot_bounds(self) -> tuple[float, float, float, float]:
        return split.bounds(split.areas(self.mod.split)[self.slot_index()])

    def select(self, sel):
        if self.mod is None:
            return
        self.current = ("slot", str(min(int(sel[1]), self.mod.slot_count - 1)))
        self.canvas.set_aspect(PREVIEW_ASPECT)
        self.canvas.set_output_size(*self.output_size())
        self.load_panels()
        self.render_timer.start()

    def _slot_under(self, x, y) -> int:
        return split.slot_at(self.mod.split, x, y)

    def _grab_slot(self, x, y):
        if self.mod is not None and self._slot_under(x, y) != self.slot_index():
            self.select(("slot", str(self._slot_under(x, y))))
            self.render_now()

    def _click_slot(self, x, y):
        pic = self.current_picture()
        if pic is not None and reference.is_empty(pic):
            if self.canvas.on_note_button(x, y):
                self.lineUpRequested.emit(self.slot_index())
            else:
                self.change_shot()

    def fill_slot(self, index: int, path: str):
        """A shot lined up in the game goes into its place, as one undo step."""
        reference.fill(self.mod, index, path)
        self._ensure_sources()
        self.select(("slot", str(index)))
        self.structure_edited()

    def show_waiting(self, waiting: dict):
        """Which picture is waiting for a shot from the game, if it's one of this thumbnail's."""
        here = bool(waiting) and self.mod is not None and waiting.get("project") == self.mod.id
        if here:
            self.sec_split.waiting.setText(f"Waiting for a shot from the game for picture {waiting['slot'] + 1}.")
        self.sec_split.waiting.setVisible(here)

    def split_edited(self):
        """Another split: the pictures keep their order; ones that no longer show are kept for later."""
        self.select(self.current)
        self.structure_edited()

    def current_item(self):
        return None

    def current_picture(self):
        return self.mod.slot(self.slot_index()) if self.mod is not None else None

    def current_format(self) -> str:
        return YOUTUBE

    def current_aspect(self) -> float:
        return PREVIEW_ASPECT

    def picture_aspect(self) -> float:
        return split.aspect(split.areas(self.mod.split)[self.slot_index()])

    def current_layout(self) -> Layout | None:
        return self.mod.layout if self.mod is not None else None

    def _sizes(self) -> list:
        return [self.full_sizes.get(p.shot) for p in self.mod.pictures()]

    def output_size(self) -> tuple[int, int]:
        return youtube.export_size(self.mod, self._sizes()) if self.mod is not None else (1920, 1080)

    def where_text(self) -> str:
        w, h = self.output_size()
        text = f"{w} × {h}"
        n = self.mod.slot_count
        return text + (f" · Picture {self.slot_index() + 1} of {n}" if n > 1 else "")

    def pick_title(self) -> str:
        n = self.mod.slot_count
        return f"Pick picture {self.slot_index() + 1} of {n}" if n > 1 else "Pick the thumbnail's screenshot"

    # ------------------------------------------------------------------ edits
    def _design_changed(self):
        pass

    def _refresh_strip(self):
        pass

    def _queue_tiles(self):
        pass

    def _panned(self, dx, dy):
        x0, y0, x1, y1 = self.slot_bounds()
        super()._panned(dx / (x1 - x0), dy / (y1 - y0))

    def _zoomed(self, factor, ax, ay):
        self._grab_slot(ax, ay)
        x0, y0, x1, y1 = self.slot_bounds()
        super()._zoomed(factor, (ax - x0) / (x1 - x0), (ay - y0) / (y1 - y0))

    def _spot_moved(self, x, y):
        x0, y0, x1, y1 = self.slot_bounds()
        super()._spot_moved(min(max((x - x0) / (x1 - x0), 0.0), 1.0), min(max((y - y0) / (y1 - y0), 0.0), 1.0))

    def spot_point(self):
        at = super().spot_point()
        if at is None:
            return None
        x0, y0, x1, y1 = self.slot_bounds()
        return x0 + at[0] * (x1 - x0), y0 + at[1] * (y1 - y0)

    def _apply_layout(self, lay: Layout, src_aspect: float):
        lay.set_name(self.mod.name)
        self.mod.layout = styles.convert(lay, src_aspect, PREVIEW_ASPECT)
        styles.apply_logo_change(self.mod.layout, self.ctx.settings.brand)
        self.show_layers(True)
        self.canvas.select(None)
        self.structure_edited()

    # ------------------------------------------------------------------ guides and hidden layers
    def where_rows(self) -> tuple[bool, bool]:
        return False, False         # the timestamp zone is YouTube's

    def _guides_changed(self):
        super()._guides_changed()
        on = self.ctx.settings.guides.get("timestamp_zone", True) is not False
        self.canvas.set_timestamp_zone(shared.TIMESTAMP_ZONE if on else None)

    def show_layers(self, on: bool):
        """Only what the canvas shows: the text and images are always exported."""
        if on != self.layers_shown:
            self.layers_shown = on
            self.canvas.select(None)
            self.guides_bar.load()
            self.render_now()

    def add_text(self):
        self.show_layers(True)
        super().add_text()

    def add_image(self):
        self.show_layers(True)
        super().add_image()

    def add_shape(self, shape: str):
        self.show_layers(True)
        super().add_shape(shape)

    # ------------------------------------------------------------------ rendering
    def render_now(self):
        if self.mod is None:
            return
        yt = self.mod
        pictures = yt.pictures()
        if len(pictures) == 1:
            src = self.source_or_message(pictures[0])
            if src is None:
                return
            sources, area, notes = [src[0]], None, []
        else:
            areas = split.areas(yt.split)
            area, sources, notes = areas[self.slot_index()], [], []
            for pic, a in zip(pictures, areas):
                src = self.sources.get(pic.shot) if pic.shot else None
                sources.append(src[0] if src else None)
                if src is None:
                    x0, _, x1, _ = split.bounds(a)
                    notes.append((*split.centre(a), x1 - x0, self._slot_note(pic)))
        w, h = self._render_size
        layout = yt.layout if self.layers_shown else Layout()
        img, hits = render_split(yt.split, pictures, sources, layout, w, h, self.render_ctx(),
                                 fast=self._dragging)
        button = LINE_UP if any(p.shot and s is not None for p, s in zip(pictures, sources)) else ""
        self.canvas.set_slots(area, notes, yt.split.line_width, button)
        self.canvas.set_image(pil_to_qimage(img), hits)
        self.canvas.set_spot(self.spot_point())
        if self.sec_layers.isVisible():
            self.sec_layers.update_position()
        self.real_later()

    # ------------------------------------------------------------------ real size
    def picture_image(self, w, h):
        pictures = self.mod.pictures()
        sources = [self.sources.get(p.shot) if p.shot else None for p in pictures]
        if not any(sources):
            return None
        img, _ = render_split(self.mod.split, pictures, [s[0] if s else None for s in sources], self.mod.layout,
                              w, h, self.render_ctx())
        return img

    def real_size_places(self):
        return list(YOUTUBE_PLACES)

    def real_size_sub(self):
        return "Channel name · 1.2K views"

    def _slot_note(self, pic) -> str:
        if not pic.shot:
            return "Pick a screenshot"
        if not Path(pic.shot).is_file():
            return f"{Path(pic.shot).name} can't be found. Click to pick another."
        if pic.shot not in self._loading_paths and pic.shot not in self._failed_paths:
            self._load_source(pic.shot)
        return "Opening…" if pic.shot in self._loading_paths else f"Couldn't open {Path(pic.shot).name}"
