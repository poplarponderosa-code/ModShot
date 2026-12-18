"""Style presets (Clean, Banner, Framed, Label), Custom (a blank base), captions,
and turning the 1:1 thumbnail layout into the 16:9 branded layout.
"""
from __future__ import annotations

import copy

from .model import (PREVIEW_ASPECT, THUMB_ASPECT, Banner, BrandKit, ImageLayer, Layout, ModProject,
                    Outline, Shadow, TextLayer)

BUILTIN = ("Clean", "Banner", "Framed", "Label")
SCRATCH = "Custom"                  # a blank base with no effects
LABEL_FONT = ("Segoe UI", "Bold")     # bold sans-serif that every Windows PC has


def luminance(hex_color: str) -> float:
    h = (hex_color or "#000000").lstrip("#")
    try:
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return 0.0

    def lin(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def text_on(box_color: str) -> str:
    """Dark text on light boxes, white on dark ones."""
    return "#1B1D21" if luminance(box_color) > 0.4 else "#FFFFFF"


def box_colour(brand: BrandKit, mod: ModProject) -> str:
    """Banner box / frame colour: the mod's accent, else the first usual colour."""
    if mod.accent:
        return mod.accent
    return brand.colors[0] if brand.colors else "#1B1D21"


def label_box_colour(brand: BrandKit, mod: ModProject) -> str:
    """Label boxes are light with dark text unless an accent is set: the first light
    usual colour, else white."""
    if mod.accent:
        return mod.accent
    return next((c for c in brand.colors if luminance(c) > 0.4), "#FFFFFF")


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------

def _title(mod: ModProject, **kw) -> TextLayer:
    t = TextLayer(id="title", role="title", follow_name=True, text=mod.name,
                  font_family=mod.title_family or "Arial Black", font_style=mod.title_style or "Regular")
    for k, v in kw.items():
        setattr(t, k, v)
    return t


LOGO_X = 0.14          # top left by default (Label, whose title is top left, puts it top right)


def _logo(brand: BrandKit, outline: bool = True, **kw) -> ImageLayer | None:
    if not brand.logo_file:
        return None
    layer = ImageLayer(id="logo", file=brand.logo_file, brand_logo=True, x=LOGO_X, y=0.14, width=0.2,
                       outline=Outline(enabled=outline and brand.logo_outline, color=brand.logo_outline_color,
                                       width=brand.logo_outline_width))
    for k, v in kw.items():
        setattr(layer, k, v)
    return layer


def _layout(name: str, *layers) -> Layout:
    return Layout(layers=[l for l in layers if l is not None], preset=name)


def build(preset: str, brand: BrandKit, mod: ModProject) -> Layout:
    """A built-in preset for the 1:1 thumbnail. Unknown names give Clean."""
    if preset == SCRATCH:
        return scratch(brand, mod)
    soft = Shadow(enabled=True, color="#000000", opacity=0.55, offset_x=0.004, offset_y=0.006, blur=0.012)
    outline = Outline(enabled=True, color="#000000", width=0.006)
    if preset == "Banner":
        box = box_colour(brand, mod)
        title = _title(mod, size=0.13, y=0.80, color=text_on(box),
                       banner=Banner(enabled=True, color=box, opacity=0.6, width=1.0))
        return _layout("Banner", title, _logo(brand))
    if preset == "Label":
        box = label_box_colour(brand, mod)
        title = _title(mod, size=0.085, align="left", x=0.07, y=0.11, color=text_on(box), all_caps=True,
                       letter_spacing=0.12, font_family=LABEL_FONT[0], font_style=LABEL_FONT[1],
                       banner=Banner(enabled=True, color=box, opacity=1.0, width=0.0, per_line=True,
                                     pad_x=0.35, pad_y=0.25))
        title.role = "label"        # keeps its own font when the title font changes
        return _layout("Label", title, _logo(brand, x=1 - LOGO_X))
    layout = _layout("Clean", _title(mod, size=0.14, y=0.80, outline=outline, shadow=soft), _logo(brand))
    if preset == "Framed":
        layout.preset = "Framed"
        layout.border.enabled = True
        layout.border.color = box_colour(brand, mod)
        layout.border.width = 0.014
    return layout


def scratch(brand: BrandKit, mod: ModProject) -> Layout:
    """A blank base: the title and logo with no effects."""
    return _layout(SCRATCH, _title(mod, size=0.14, y=0.80), _logo(brand, outline=False))


# ---------------------------------------------------------------------------
# Changing aspect (thumbnail 1:1 -> branded 16:9, presets between formats)
# ---------------------------------------------------------------------------

def remap_x(x: float, a_from: float, a_to: float) -> float:
    """Keep a position's distance from its nearest side (left, centre or right) in
    crop-height units, so a corner logo stays in its corner."""
    k = a_from / a_to
    if x < 1 / 3:
        return x * k
    if x > 2 / 3:
        return 1 - (1 - x) * k
    return 0.5 + (x - 0.5) * k


def convert(layout: Layout, a_from: float, a_to: float) -> Layout:
    """The same layout for another aspect ratio. Heights (text size, outlines,
    image size) stay the same fraction of the height."""
    out = layout.clone()
    if abs(a_from - a_to) < 1e-6:
        return out
    k = a_from / a_to
    for _, layer in out.drawable():
        layer.x = remap_x(layer.x, a_from, a_to)
        if isinstance(layer, ImageLayer):
            layer.width *= k
        elif 0 < layer.banner.width < 0.999:
            layer.banner.width *= k
    return out


def to_branded(thumb_layout: Layout) -> Layout:
    return convert(thumb_layout, THUMB_ASPECT, PREVIEW_ASPECT)


def refresh_branded(mod: ModProject) -> None:
    """While the branded layout is linked, it follows the thumbnail."""
    if mod.branded_linked:
        mod.branded = to_branded(mod.thumb_layout)


def reset_branded(mod: ModProject) -> None:
    """"Reset from thumbnail": relink and rebuild."""
    mod.branded_linked = True
    refresh_branded(mod)


# ---------------------------------------------------------------------------
# Captions
# ---------------------------------------------------------------------------

def caption_layer(brand: BrandKit, mode: str, text: str) -> TextLayer:
    """The caption for one preview, in the body style. "strip": text on a band
    along the bottom; "over": text over the image with a soft shadow."""
    cs = brand.caption
    align = cs.align if cs.align in ("left", "center", "right") else "left"
    x = {"left": 0.04, "center": 0.5, "right": 0.96}[align]
    layer = TextLayer(id="caption", role="body", text=text, font_family=brand.body_family,
                      font_style=brand.body_style, size=cs.size, color=cs.color, align=align, x=x)
    if mode == "over":
        layer.y = 0.92
        layer.shadow = Shadow(enabled=True, color="#000000", opacity=0.7, offset_x=0.003, offset_y=0.004,
                              blur=0.01)
        layer.outline = Outline(enabled=True, color="#000000", width=0.002)
    else:
        strip = cs.size * 2.2
        layer.y = 1 - strip / 2
        layer.banner = Banner(enabled=True, color=cs.strip_color, opacity=cs.strip_opacity, width=1.0,
                              height=strip)
    return layer


def captions_for(brand: BrandKit, mod: ModProject, item) -> list[TextLayer]:
    if item.kind != "caption" or not item.caption.strip():
        return []
    return [caption_layer(brand, mod.caption_mode, item.caption)]


def layout_for(mod: ModProject, item) -> Layout:
    """What a preview shows: the branded layout, or nothing (captions come separately)."""
    return mod.branded if item.kind == "branded" else Layout()


def new_mod_layout(brand: BrandKit, mod: ModProject, preset: str = "Clean") -> None:
    mod.thumb_layout = build(preset, brand, mod)
    reset_branded(mod)


def apply_logo_change(layout: Layout, brand: BrandKit) -> None:
    """Brand-logo layers write the current logo's file name (for shared files)."""
    for _, layer in layout.drawable():
        if isinstance(layer, ImageLayer) and layer.brand_logo:
            layer.file = brand.logo_file


def copy_layout(layout: Layout) -> Layout:
    return copy.deepcopy(layout)


def recolour(layout: Layout, old: str, new: str) -> None:
    """After the accent (box) colour changes: banner boxes and the frame that used
    the old colour take the new one; text that contrasted with it is updated too."""
    if not old or not new or old.upper() == new.upper():
        return
    for _, layer in layout.drawable():
        if isinstance(layer, TextLayer) and layer.banner.color.upper() == old.upper():
            layer.banner.color = new
            if layer.color.upper() == text_on(old).upper():
                layer.color = text_on(new)
    if layout.border.color.upper() == old.upper():
        layout.border.color = new


def change_accent(brand: BrandKit, mod: ModProject, accent: str) -> None:
    """Set (or clear) the mod's accent colour and recolour what used the old one."""
    old_box, old_label = box_colour(brand, mod), label_box_colour(brand, mod)
    mod.accent = accent
    for layout in mod.layouts():
        recolour(layout, old_box, box_colour(brand, mod))
        recolour(layout, old_label, label_box_colour(brand, mod))
