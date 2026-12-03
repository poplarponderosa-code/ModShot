"""Data model for a thumbnail project.

All positions and sizes are stored relative to the output image, so a layout
looks the same at any export resolution:
  * positions (cx, cy) are the layer's centre as a fraction of width / height
  * text size is a fraction of the output height
  * logo size, margins, outline and border thickness are fractions of the width
"""
from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field, fields
from typing import Any

# Paradox Mods thumbnail defaults
THUMB_WIDTH = 1024
THUMB_HEIGHT = 1024
THUMB_FORMAT = "jpg"
MAX_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MB

ANCHORS = ["tl", "tc", "tr", "ml", "mc", "mr", "bl", "bc", "br"]
ANCHOR_NAMES = {
    "tl": "Top left", "tc": "Top center", "tr": "Top right",
    "ml": "Middle left", "mc": "Center", "mr": "Middle right",
    "bl": "Bottom left", "bc": "Bottom center", "br": "Bottom right",
    "custom": "Custom",
}


def _from_dict(cls, data: dict[str, Any] | None):
    """Build a dataclass from a dict, ignoring unknown keys (forward compatible)."""
    obj = cls()
    if not data:
        return obj
    names = {f.name for f in fields(cls)}
    for key, value in data.items():
        if key in names:
            setattr(obj, key, value)
    return obj


@dataclass
class Crop:
    zoom: float = 1.0   # 1.0 = image just covers the frame
    cx: float = 0.5     # crop centre within the source, 0..1
    cy: float = 0.5


@dataclass
class LogoLayer:
    logo_id: str = ""            # id of a logo in the logo library
    size_pct: float = 0.18       # logo width as a fraction of output width
    anchor: str = "tl"           # one of ANCHORS, or "custom"
    margin_pct: float = 0.04     # gap from the edges, fraction of output width
    cx: float = 0.5              # used when anchor == "custom"
    cy: float = 0.5
    outline_on: bool = True
    outline_color: str = "#FFFFFF"
    outline_pct: float = 0.005   # ~5 px at 1024
    visible: bool = True
    rotation: float = 0.0        # degrees, clockwise, around the logo's centre
    z: float = 100.0             # drawing order: higher is in front
    extra: dict = field(default_factory=dict)   # layout-file fields kept as-is (id, unknown keys)

    @staticmethod
    def from_dict(d):
        return _from_dict(LogoLayer, d)


@dataclass
class TextEffects:
    outline_on: bool = False
    outline_color: str = "#1B1D21"
    outline_pct: float = 0.003           # fraction of output height
    shadow_on: bool = False
    shadow_color: str = "#000000"
    shadow_opacity: float = 0.6
    shadow_offset_pct: float = 0.006     # older files: same offset right and down
    shadow_dx_pct: float | None = None   # offset right, fraction of output height
    shadow_dy_pct: float | None = None   # offset down
    shadow_blur_pct: float = 0.008
    banner_on: bool = False
    banner_color: str = "#000000"
    banner_opacity: float = 0.45
    banner_pad_pct: float = 0.025        # space around the text when the size is automatic
    banner_h_pct: float = 0.0            # banner height, fraction of output height (0 = fit text)
    banner_w_pct: float = 1.0            # banner width, fraction of output width (1 = full, 0 = fit text)

    def shadow_offset(self) -> tuple[float, float]:
        dx = self.shadow_offset_pct if self.shadow_dx_pct is None else self.shadow_dx_pct
        dy = self.shadow_offset_pct if self.shadow_dy_pct is None else self.shadow_dy_pct
        return dx, dy

    @staticmethod
    def from_dict(d):
        return _from_dict(TextEffects, d)


@dataclass
class TextLine:
    text: str = ""
    follow_name: bool = False    # line 1 copies the map/asset name until edited
    font_key: str = ""
    size_pct: float = 0.14       # glyph size as a fraction of output height
    color: str = "#FFFFFF"
    cx: float = 0.5              # anchor: the alignment edge horizontally, block middle vertically
    cy: float = 0.5
    effects: TextEffects = field(default_factory=TextEffects)
    visible: bool = True
    align: str = "center"        # "left", "center" or "right"
    line_spacing: float = 1.0    # line height multiplier (text can have several lines)
    rotation: float = 0.0        # degrees, clockwise, around the anchor
    z: float = 10.0              # drawing order: higher is in front
    extra: dict = field(default_factory=dict)   # layout-file fields kept as-is (id, unknown keys)

    @staticmethod
    def from_dict(d):
        d = dict(d or {})
        eff = TextEffects.from_dict(d.pop("effects", None))
        line = _from_dict(TextLine, d)
        line.effects = eff
        return line


@dataclass
class Border:
    on: bool = False
    color: str = "#FFFFFF"
    thickness_pct: float = 0.008
    inset_pct: float = 0.0
    radius_pct: float = 0.0     # rounded corners: radius of the image opening, fraction of width

    @staticmethod
    def from_dict(d):
        return _from_dict(Border, d)


@dataclass
class ExportSettings:
    fmt: str = THUMB_FORMAT          # "jpg" or "png"
    width: int = THUMB_WIDTH
    height: int = THUMB_HEIGHT
    auto_quality: bool = True        # JPG: highest quality that fits under 2 MB
    quality: int = 92                # used when auto_quality is off
    filename: str = ""               # empty = use the naming convention
    filename_edited: bool = False


@dataclass
class ThumbnailProject:
    name: str = ""                   # map or asset name
    source: str = ""                 # path of the screenshot
    crop: Crop = field(default_factory=Crop)
    logos: list[LogoLayer] = field(default_factory=list)
    lines: list[TextLine] = field(default_factory=list)
    border: Border = field(default_factory=Border)
    export: ExportSettings = field(default_factory=ExportSettings)
    banner_join: bool = True         # banners that touch or nearly touch become one shape
    logos_seeded: bool = False       # the Thumbnail tab added its first image already

    def clone(self) -> "ThumbnailProject":
        return copy.deepcopy(self)

    @property
    def aspect(self) -> float:
        return self.export.width / max(1, self.export.height)


# ---------------------------------------------------------------------------
# Remembered style (what carries over from one thumbnail to the next)
# ---------------------------------------------------------------------------

def remembered_style(project: ThumbnailProject, include_text_style: bool) -> dict:
    """What is saved between sessions: logos, text effects, border (+ text style if asked)."""
    style: dict[str, Any] = {
        "logos": [asdict(l) for l in project.logos],
        "border": asdict(project.border),
        "banner_join": project.banner_join,
    }
    if project.lines:
        first = project.lines[0]
        style["text_effects"] = asdict(first.effects)
        style["text_pos"] = [first.cx, first.cy]
        if include_text_style:
            style["text_style"] = {"font_key": first.font_key, "size_pct": first.size_pct,
                                   "color": first.color}
    return style


def new_project(style: dict | None, default_font: str, include_text_style: bool) -> ThumbnailProject:
    """A fresh thumbnail: remembered style applied, export reset to the CS2 defaults."""
    style = style or {}
    p = ThumbnailProject()
    p.logos = [LogoLayer.from_dict(d) for d in style.get("logos", [])]
    p.border = Border.from_dict(style.get("border"))
    p.banner_join = bool(style.get("banner_join", True))
    line = TextLine(follow_name=True, font_key=default_font)
    line.effects = TextEffects.from_dict(style.get("text_effects"))
    pos = style.get("text_pos")
    if pos and len(pos) == 2:
        line.cx, line.cy = float(pos[0]), float(pos[1])
    ts = style.get("text_style") if include_text_style else None
    if ts:
        line.font_key = ts.get("font_key") or default_font
        line.size_pct = ts.get("size_pct", line.size_pct)
        line.color = ts.get("color", line.color)
    p.lines = [line]
    p.export = ExportSettings()
    return p


# ---------------------------------------------------------------------------
# Style profiles (a saved brand look: logos, text lines, effects, border)
# ---------------------------------------------------------------------------

def profile_style(project: ThumbnailProject) -> dict:
    """Everything that makes up a brand look, without the map-specific parts.

    Lines that follow the map/asset name are stored without their text; other
    lines (e.g. "Netherlands Region Packs") keep their text.
    """
    lines = []
    for line in project.lines:
        d = asdict(line)
        if line.follow_name:
            d["text"] = ""
        lines.append(d)
    return {
        "logos": [asdict(l) for l in project.logos],
        "border": asdict(project.border),
        "banner_join": project.banner_join,
        "lines": lines,
    }


def apply_profile(project: ThumbnailProject, style: dict, default_font: str = "") -> None:
    """Apply a profile's look to a project (in place). The screenshot, crop,
    name and export settings stay as they are."""
    project.logos = [LogoLayer.from_dict(d) for d in style.get("logos", [])]
    project.border = Border.from_dict(style.get("border"))
    project.banner_join = bool(style.get("banner_join", True))
    if "lines" in style:
        lines = [TextLine.from_dict(d) for d in style["lines"]]
        for line in lines:
            if line.follow_name:
                line.text = project.name
            if not line.font_key:
                line.font_key = default_font
        project.lines = lines


def layer_order(project: ThumbnailProject) -> list[tuple[str, int, object]]:
    """All text lines and logos, back to front: [("text"|"logo", index, layer)]."""
    items = [("text", i, l) for i, l in enumerate(project.lines)]
    items += [("logo", i, l) for i, l in enumerate(project.logos)]
    return sorted(items, key=lambda it: (it[2].z, 0 if it[0] == "text" else 1, it[1]))


def bring_to_front(project: ThumbnailProject, layer) -> None:
    layer.z = max([l.z for l in project.lines] + [l.z for l in project.logos] + [0]) + 1


def send_to_back(project: ThumbnailProject, layer) -> None:
    layer.z = min([l.z for l in project.lines] + [l.z for l in project.logos] + [0]) - 1


def snap_angle(angle: float, free: bool = False, step: float = 5.0) -> float:
    """Rotation snapping: 5° steps unless `free` (Shift held). Result in -180..180."""
    a = ((angle + 180.0) % 360.0) - 180.0
    if not free:
        a = round(a / step) * step
        if a == -180.0:
            a = 180.0
    return a
