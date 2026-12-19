"""Data model for ModShot 2.0.

Layers follow the shared layout format (version 2 rules), so they can be written
to shared files without conversion:
  * a layer's `x`, `y` are fractions of the crop's width and height
  * lengths (text size, outlines, shadows, banner padding base) are fractions of
    the crop's height
  * an image layer's `width` is a fraction of the crop's width
  * rotation is degrees, clockwise
The crop is `{x, y, w, h}`, fractions of the source picture.

Every record keeps fields it doesn't know in `extra` and writes them back, so
files saved by a newer ModShot (or by Photo Mode Overlay) lose nothing.
"""
from __future__ import annotations

import copy
import re
import time
import uuid
from dataclasses import dataclass, field, fields
from typing import Any

THUMB = "thumb"
PREVIEW = "preview"
YOUTUBE = "youtube"
THUMB_ASPECT = 1.0
PREVIEW_ASPECT = 16 / 9
MAX_UPLOAD_BYTES = 2 * 1024 * 1024      # Paradox Mods: 2 MB per image
MAX_PREVIEWS = 10

KINDS = ("branded", "caption", "plain")
CAPTION_MODES = ("strip", "over")
ALIGNS = ("left", "center", "right")
INTERNAL_FIELDS = ("role", "brand_logo")    # project files only, never written to shared files


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def _coerce(default: Any, value: Any) -> Any:
    """Take `value` if it has a sensible type for a field whose default is `default`."""
    if isinstance(default, bool):
        return value if isinstance(value, bool) else default
    if isinstance(default, (int, float)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return default
        return float(value) if isinstance(default, float) else int(value)
    if isinstance(default, str):
        return value if isinstance(value, str) else default
    return copy.deepcopy(value)


class Record:
    """Mixin for dataclasses read from and written to JSON.

    `children()` names fields holding another Record; list fields are handled
    by the class itself in `_read_list`. Unknown keys go to `extra`.
    """

    @classmethod
    def children(cls) -> dict[str, type]:
        return {}

    @classmethod
    def from_dict(cls, data: Any):
        obj = cls()
        if not isinstance(data, dict):
            return obj
        names = {f.name for f in fields(cls)} - {"extra"}
        kids = cls.children()
        for key, value in data.items():
            if key not in names:
                obj.extra[key] = copy.deepcopy(value)
            elif key in kids:
                setattr(obj, key, kids[key].from_dict(value))
            elif isinstance(getattr(obj, key), list):
                setattr(obj, key, obj._read_list(key, value) if isinstance(value, list) else [])
            else:
                setattr(obj, key, _coerce(getattr(obj, key), value))
        return obj

    def _read_list(self, key: str, value: list) -> list:
        return copy.deepcopy(value)

    def to_dict(self) -> dict:
        out = copy.deepcopy(self.extra)
        for f in fields(self):
            if f.name == "extra":
                continue
            v = getattr(self, f.name)
            if isinstance(v, Record):
                v = v.to_dict()
            elif isinstance(v, list):
                v = [x.to_dict() if isinstance(x, Record) else copy.deepcopy(x) for x in v]
            else:
                v = copy.deepcopy(v)
            out[f.name] = v
        return out

    def clone(self):
        return copy.deepcopy(self)


# ---------------------------------------------------------------------------
# Layer parts
# ---------------------------------------------------------------------------

@dataclass
class Outline(Record):
    enabled: bool = False
    color: str = "#000000"
    width: float = 0.006            # fraction of the crop height
    extra: dict = field(default_factory=dict)


@dataclass
class Shadow(Record):
    enabled: bool = False
    color: str = "#000000"
    opacity: float = 0.6
    offset_x: float = 0.004
    offset_y: float = 0.006
    blur: float = 0.008
    extra: dict = field(default_factory=dict)


@dataclass
class Banner(Record):
    """ModShot-only (PMO keeps it). `height` 0 = fit the text; `width` 1 = full
    width, 0 = fit the text. `pad_x`/`pad_y` are fractions of the text size."""
    enabled: bool = False
    color: str = "#000000"
    opacity: float = 0.45
    height: float = 0.0
    width: float = 1.0
    per_line: bool = False
    pad_x: float = 0.3
    pad_y: float = 0.2
    extra: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Layers
# ---------------------------------------------------------------------------

@dataclass
class TextLayer(Record):
    type: str = "text"
    id: str = ""
    text: str = ""
    follow_name: bool = False
    font_family: str = "Arial Black"
    font_style: str = "Regular"
    size: float = 0.12
    color: str = "#FFFFFF"
    align: str = "center"
    line_spacing: float = 1.0
    x: float = 0.5
    y: float = 0.5
    rotation: float = 0.0
    outline: Outline = field(default_factory=Outline)
    shadow: Shadow = field(default_factory=Shadow)
    banner: Banner = field(default_factory=lambda: Banner())
    visible: bool = True
    letter_spacing: float = 0.0     # ModShot-only: extra space between letters, fraction of the text size
    all_caps: bool = False          # ModShot-only: show in capitals without changing `text`
    line_colors: list = field(default_factory=list)   # ModShot-only: a colour per line, "" = `color`
    role: str = ""                  # internal: "title", "body" or ""
    extra: dict = field(default_factory=dict)

    @classmethod
    def children(cls):
        return {"outline": Outline, "shadow": Shadow, "banner": Banner}

    def _read_list(self, key, value):
        return [c if isinstance(c, str) else "" for c in value]

    def line_color(self, line: int) -> str:
        return (self.line_colors[line] if line < len(self.line_colors) else "") or self.color

    def shown_text(self, name: str = "") -> str:
        text = name if self.follow_name else self.text
        return text.upper() if self.all_caps else text


@dataclass
class ImageLayer(Record):
    type: str = "image"
    id: str = ""
    file: str = ""                  # file name in the shared Images folder
    x: float = 0.5
    y: float = 0.5
    width: float = 0.15             # fraction of the crop width
    rotation: float = 0.0
    outline: Outline = field(default_factory=Outline)
    visible: bool = True
    brand_logo: bool = False        # internal: always shows the brand kit's current logo
    shape: str = ""                 # ModShot-only: a built-in shape (shapes.py), drawn in `fill`
    fill: str = "#FFD23F"
    flip_x: bool = False
    flip_y: bool = False
    extra: dict = field(default_factory=dict)

    @classmethod
    def children(cls):
        return {"outline": Outline}


def layer_from_dict(d: Any):
    """A TextLayer or ImageLayer; any other layer type is kept as a plain dict."""
    if not isinstance(d, dict):
        return None
    if d.get("type") == "text":
        return TextLayer.from_dict(d)
    if d.get("type") == "image":
        return ImageLayer.from_dict(d)
    return copy.deepcopy(d)


@dataclass
class Border(Record):
    """ModShot-only frame. Lengths are fractions of the crop height."""
    enabled: bool = False
    color: str = "#FFFFFF"
    width: float = 0.012
    inset: float = 0.0
    radius: float = 0.0
    extra: dict = field(default_factory=dict)


@dataclass
class Layout(Record):
    """Everything drawn over one picture. `layers` is back to front."""
    layers: list = field(default_factory=list)
    border: Border = field(default_factory=Border)
    banner_join: bool = True
    preset: str = ""
    extra: dict = field(default_factory=dict)

    @classmethod
    def children(cls):
        return {"border": Border}

    def _read_list(self, key, value):
        if key == "layers":
            return [x for x in (layer_from_dict(d) for d in value) if x is not None]
        return super()._read_list(key, value)

    def drawable(self) -> list[tuple[int, Any]]:
        """(index, layer) for text and image layers, back to front."""
        return [(i, l) for i, l in enumerate(self.layers) if isinstance(l, (TextLayer, ImageLayer))]

    def set_name(self, name: str) -> None:
        for _, layer in self.drawable():
            if isinstance(layer, TextLayer) and layer.follow_name:
                layer.text = name

    def bring_to_front(self, index: int) -> int:
        self.layers.append(self.layers.pop(index))
        return len(self.layers) - 1

    def send_to_back(self, index: int) -> int:
        self.layers.insert(0, self.layers.pop(index))
        return 0


# ---------------------------------------------------------------------------
# Crop
# ---------------------------------------------------------------------------

@dataclass
class Crop(Record):
    """Fractions of the source picture. w <= 0 means "the default for the format"."""
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    extra: dict = field(default_factory=dict)

    @property
    def is_default(self) -> bool:
        return self.w <= 0 or self.h <= 0


MIN_CROP = 1 / 8    # zoom in at most 8x


def default_crop(src_w: int, src_h: int, aspect: float) -> Crop:
    """The largest centred crop of `aspect` (output width / height)."""
    if src_w / src_h > aspect:          # source is wider: full height
        w = (src_h * aspect) / src_w
        return Crop(x=(1 - w) / 2, y=0.0, w=w, h=1.0)
    h = (src_w / aspect) / src_h
    return Crop(x=0.0, y=(1 - h) / 2, w=1.0, h=h)


def fit_crop(crop: Crop, src_w: int, src_h: int, aspect: float) -> Crop:
    """A valid crop: right aspect, within the picture, at most 8x zoom. The
    centre and height are kept where possible."""
    full = default_crop(src_w, src_h, aspect)
    if crop.is_default:
        return full
    scale = max(MIN_CROP, min(1.0, crop.h / full.h))
    w, h = full.w * scale, full.h * scale
    cx, cy = crop.x + crop.w / 2, crop.y + crop.h / 2
    x = min(max(cx - w / 2, 0.0), 1.0 - w)
    y = min(max(cy - h / 2, 0.0), 1.0 - h)
    return Crop(x=x, y=y, w=w, h=h, extra=copy.deepcopy(crop.extra))


def zoom_crop(crop: Crop, factor: float, src_w: int, src_h: int, aspect: float,
              about: tuple[float, float] = (0.5, 0.5)) -> Crop:
    """Zoom in (factor > 1) or out around a point given as a fraction of the crop."""
    c = fit_crop(crop, src_w, src_h, aspect)
    px, py = c.x + c.w * about[0], c.y + c.h * about[1]
    w, h = c.w / factor, c.h / factor
    out = Crop(x=px - w * about[0], y=py - h * about[1], w=w, h=h, extra=c.extra)
    return fit_crop(out, src_w, src_h, aspect)


def pan_crop(crop: Crop, dx: float, dy: float, src_w: int, src_h: int, aspect: float) -> Crop:
    """Move the picture by (dx, dy), fractions of the crop size: dragging the picture
    right moves the crop left."""
    c = fit_crop(crop, src_w, src_h, aspect)
    out = Crop(x=c.x - dx * c.w, y=c.y - dy * c.h, w=c.w, h=c.h, extra=c.extra)
    return fit_crop(out, src_w, src_h, aspect)


def crop_box(crop: Crop, src_w: int, src_h: int) -> tuple[float, float, float, float]:
    return crop.x * src_w, crop.y * src_h, (crop.x + crop.w) * src_w, (crop.y + crop.h) * src_h


# ---------------------------------------------------------------------------
# Brand kit (global defaults)
# ---------------------------------------------------------------------------

@dataclass
class CaptionStyle(Record):
    mode: str = "strip"             # "strip" along the bottom or "over" the image
    size: float = 0.045
    color: str = "#FFFFFF"
    strip_color: str = "#000000"
    strip_opacity: float = 0.6
    align: str = "left"
    extra: dict = field(default_factory=dict)


DEFAULT_COLOURS = ["#1B1D21", "#FFFFFF", "#FFD23F", "#2E86DE"]


@dataclass
class BrandKit(Record):
    logo_file: str = ""             # file name in the shared Images folder
    logo_outline: bool = True
    logo_outline_color: str = "#FFFFFF"
    logo_outline_width: float = 0.006
    body_family: str = "Segoe UI"
    body_style: str = "Semibold"
    caption: CaptionStyle = field(default_factory=CaptionStyle)
    colors: list = field(default_factory=lambda: list(DEFAULT_COLOURS))
    extra: dict = field(default_factory=dict)

    @classmethod
    def children(cls):
        return {"caption": CaptionStyle}

    def _read_list(self, key, value):
        if key == "colors":
            return [c for c in value if isinstance(c, str) and c.startswith("#")][:8]
        return super()._read_list(key, value)


# ---------------------------------------------------------------------------
# A mod project
# ---------------------------------------------------------------------------

TONE_FIELDS = ("boost", "brightness", "contrast", "saturation")


class Tone:
    """Picture boost (0..1, saturation and contrast together) plus the Advanced
    sliders: brightness, contrast and saturation, each -1..1 with 0 = unchanged."""

    def tone(self) -> tuple[float, float, float]:
        return self.brightness, self.contrast, self.saturation

    def spot(self) -> tuple[float, float, float]:
        return self.spotlight, self.spot_x, self.spot_y

    def copy_look(self, other) -> None:
        """The tone and the spotlight."""
        self.copy_tone(other)
        self.spotlight, self.spot_x, self.spot_y = other.spot()

    def copy_tone(self, other) -> None:
        for k in TONE_FIELDS:
            setattr(self, k, getattr(other, k))


@dataclass
class Picture(Record, Tone):
    shot: str = ""                  # absolute path of the screenshot
    crop: Crop = field(default_factory=Crop)
    boost: float = 0.0              # picture boost, 0..1 (saturation and contrast)
    brightness: float = 0.0         # Advanced, -1..1
    contrast: float = 0.0
    saturation: float = 0.0
    spotlight: float = 0.0          # 0..1: how much the edges darken around a point
    spot_x: float = -1.0            # the point, fractions of the screenshot; below 0 = the crop's centre
    spot_y: float = -1.0
    own_layout: bool = False        # edits also go into the shot's own layout file
    extra: dict = field(default_factory=dict)

    @classmethod
    def children(cls):
        return {"crop": Crop}


@dataclass
class PreviewItem(Record, Tone):
    id: str = ""
    shot: str = ""
    crop: Crop = field(default_factory=Crop)
    boost: float = 0.0
    brightness: float = 0.0
    contrast: float = 0.0
    saturation: float = 0.0
    kind: str = "plain"             # "branded", "caption" or "plain"
    caption: str = ""
    spotlight: float = 0.0          # 0..1: how much the edges darken around a point
    spot_x: float = -1.0            # the point, fractions of the screenshot; below 0 = the crop's centre
    spot_y: float = -1.0
    own_layout: bool = False        # edits also go into the shot's own layout file
    extra: dict = field(default_factory=dict)

    @classmethod
    def children(cls):
        return {"crop": Crop}


@dataclass
class ExportPrefs(Record):
    thumb_fmt: str = "png"
    thumb_size: int = 1024
    preview_fmt: str = "jpg"
    preview_w: int = 1920           # 0 = the screenshot's own size
    preview_h: int = 1080
    jpg_auto: bool = True           # highest quality under 2 MB
    jpg_quality: int = 92
    extra: dict = field(default_factory=dict)


PROJECT_VERSION = 1


def _set_title_font(project, family: str, style: str) -> None:
    project.title_family, project.title_style = family, style or "Regular"
    for layout in project.layouts():
        for _, layer in layout.drawable():
            if isinstance(layer, TextLayer) and layer.role == "title":
                layer.font_family, layer.font_style = project.title_family, project.title_style


@dataclass
class Palette(Record):
    """A project's palette; no colours = "No palette"."""
    name: str = ""
    colors: list = field(default_factory=list)
    source: str = ""                # where it came from (a link)
    extra: dict = field(default_factory=dict)

    def _read_list(self, key, value):
        return [c.upper() for c in value if isinstance(c, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", c)][:8]


@dataclass
class ModProject(Record):
    format_version: int = PROJECT_VERSION
    id: str = ""
    name: str = ""
    kind: str = "map"               # "map" or "asset": only changes defaults
    title_family: str = ""
    title_style: str = "Regular"
    palette: Palette = field(default_factory=Palette)    # offered in every colour picker; empty = none
    recent_colors: list = field(default_factory=list)    # picked in this project, newest first
    thumb: Picture = field(default_factory=Picture)
    thumb_layout: Layout = field(default_factory=Layout)
    branded: Layout = field(default_factory=Layout)      # the 16:9 branded preview layout
    branded_linked: bool = True     # follows the thumbnail until edited
    previews: list = field(default_factory=list)
    caption_mode: str = "strip"
    export: ExportPrefs = field(default_factory=ExportPrefs)
    created: float = 0.0
    modified: float = 0.0
    extra: dict = field(default_factory=dict)

    @classmethod
    def children(cls):
        return {"palette": Palette, "thumb": Picture, "thumb_layout": Layout, "branded": Layout, "export": ExportPrefs}

    def _read_list(self, key, value):
        if key == "previews":
            return [PreviewItem.from_dict(d) for d in value if isinstance(d, dict)][:MAX_PREVIEWS]
        return super()._read_list(key, value)

    # -- name and title font ------------------------------------------------
    def set_name(self, name: str) -> None:
        self.name = name
        self.thumb_layout.set_name(name)
        self.branded.set_name(name)

    def set_title_font(self, family: str, style: str) -> None:
        _set_title_font(self, family, style)

    def layouts(self) -> list[Layout]:
        return [self.thumb_layout, self.branded]

    def pictures(self) -> list:
        """Every picture in use."""
        return [self.thumb, *self.previews]

    # -- previews -------------------------------------------------------------
    def can_add_preview(self) -> bool:
        return len(self.previews) < MAX_PREVIEWS

    @property
    def is_map(self) -> bool:
        return self.kind != "asset"

    def image_label(self, index: int) -> str:
        """What a filmstrip image is called: a map's first image is its Preview Image
        (shown in the new-game menu); every other image is a Screenshot, numbered
        among the Screenshots only."""
        if self.is_map:
            return "Preview Image" if index == 0 else f"Screenshot {index:02d}"
        return f"Screenshot {index + 1:02d}"

    def add_preview(self, shot: str) -> PreviewItem | None:
        """New images: the first is Branded (Thumb → 16:9 branding), the rest Plain."""
        if not self.can_add_preview():
            return None
        item = PreviewItem(id=new_id(), shot=shot, kind="plain" if self.previews else "branded")
        self.previews.append(item)
        return item

    def remove_preview(self, item_id: str) -> None:
        self.previews = [p for p in self.previews if p.id != item_id]

    def move_preview(self, src: int, dst: int) -> None:
        if 0 <= src < len(self.previews):
            item = self.previews.pop(src)
            self.previews.insert(max(0, min(dst, len(self.previews))), item)

    def brand_all(self) -> None:
        for p in self.previews:
            p.kind = "branded"

    def touch(self) -> None:
        now = time.time()
        self.created = self.created or now
        self.modified = now


# ---------------------------------------------------------------------------
# A YouTube thumbnail
# ---------------------------------------------------------------------------

@dataclass
class Split(Record):
    """Several screenshots in one thumbnail (geometry: split.py)."""
    kind: str = "single"            # "single", "two", "strips" or "grid"
    count: int = 3                  # how many strips
    slanted: bool = False           # "two": a slanted line
    line_color: str = "#FFFFFF"
    line_width: float = 0.01        # fraction of the height; 0 = no line
    extra: dict = field(default_factory=dict)


SLOTS = {"single": 1, "two": 2, "grid": 4}


@dataclass
class YouTubePrefs(Record):
    fmt: str = "png"
    width: int = 0                  # 0 = the capture's own size
    height: int = 0
    extra: dict = field(default_factory=dict)


@dataclass
class YouTubeProject(Record):
    format_version: int = PROJECT_VERSION
    id: str = ""
    name: str = ""
    title_family: str = ""
    title_style: str = "Regular"
    palette: Palette = field(default_factory=Palette)
    recent_colors: list = field(default_factory=list)
    split: Split = field(default_factory=Split)
    slots: list = field(default_factory=list)       # pictures; ones beyond the split's count are kept
    layout: Layout = field(default_factory=Layout)
    export: YouTubePrefs = field(default_factory=YouTubePrefs)
    created: float = 0.0
    modified: float = 0.0
    extra: dict = field(default_factory=dict)

    @classmethod
    def children(cls):
        return {"palette": Palette, "split": Split, "layout": Layout, "export": YouTubePrefs}

    def _read_list(self, key, value):
        if key == "slots":
            return [Picture.from_dict(d) for d in value]
        return super()._read_list(key, value)

    @property
    def slot_count(self) -> int:
        return SLOTS.get(self.split.kind, 1) if self.split.kind != "strips" else min(5, max(3, self.split.count))

    def slot(self, index: int) -> Picture:
        while len(self.slots) <= index:
            self.slots.append(Picture())
        return self.slots[index]

    def pictures(self) -> list:
        """The pictures in the slots that show."""
        return [self.slot(i) for i in range(self.slot_count)]

    def layouts(self) -> list[Layout]:
        return [self.layout]

    def set_name(self, name: str) -> None:
        self.name = name
        self.layout.set_name(name)

    def set_title_font(self, family: str, style: str) -> None:
        _set_title_font(self, family, style)

    touch = ModProject.touch


def snap_angle(angle: float, free: bool = False, step: float = 5.0) -> float:
    """Rotation snapping: 5° steps unless `free` (Shift held). Result in -180..180."""
    a = ((angle + 180.0) % 360.0) - 180.0
    if not free:
        a = round(a / step) * step
        if a == -180.0:
            a = 180.0
    return a
