"""Checks before export, against each site's upload rules and where the image appears.

Each check is a line for the export sheet: "ok" (meets the rule), "warn" (it can
be exported, but something may look wrong) or "stop" (it can't be exported yet).

- Paradox Mods: thumbnail 512 to 1024 px, square, 2 MB at most; up to 10 more
  images, 2 MB each. The 2 MB limit is checked as the files are made
  (exporting.py), because only then is the size known.
- YouTube: 640 px wide or more, 16:9, 50 MB at most (checked as it's made).
- Where it appears: text or images under the PDX Mods badge or YouTube's video
  length, cut off at an edge, or too small to read at the size people see.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image

from . import naming, styles
from .layout import PDX_BADGE_ZONE, TIMESTAMP_ZONE
from .model import (MAX_PREVIEWS, PREVIEW_ASPECT, ImageLayer, Layout, ModProject, TextLayer, YouTubeProject,
                    fit_crop)
from .render import Hit, RenderContext, render, render_split

OK, WARN, STOP = "ok", "warn", "stop"
CHECK_W = 480                   # how wide layouts are drawn to find where their layers are
PDX_GRID_PX = 218               # a thumbnail in the Paradox Mods grid at 1920 px wide (measured)
YOUTUBE_SEARCH_PX = (360, 202)  # a thumbnail in YouTube's search results on a computer
READABLE_PX = 9                 # text smaller than this (its em size, in screen px) is hard to read
EDGE = 0.004                    # how far past an edge counts as cut off (a fraction of the image)


@dataclass
class Check:
    level: str
    text: str


# Something that gives a screenshot to draw with (a proxy is fine), or None if it can't be opened.
Loader = Callable[[str], "Image.Image | None"]


def layer_name(layer, name: str = "") -> str:
    if isinstance(layer, TextLayer):
        text = " ".join(layer.shown_text(name).split())
        return f"“{text[:24]}…”" if len(text) > 25 else f"“{text}”"
    if isinstance(layer, ImageLayer):
        if layer.shape:
            from .shapes import NAMES
            return f"The {NAMES.get(layer.shape, 'shape').lower()}"
        return "The logo" if layer.brand_logo else "An image"
    return "A layer"


def _box(hit: Hit) -> tuple[float, float, float, float]:
    pts = hit.corners(ink=True)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def boxes(hits: list[Hit], layout: Layout, name: str) -> list[tuple[object, str, tuple]]:
    """(layer, its name, the box around what's visible of it) for each text and image layer."""
    out = []
    for h in hits:
        if h.kind in ("text", "image") and 0 <= h.index < len(layout.layers):
            layer = layout.layers[h.index]
            out.append((layer, layer_name(layer, name), _box(h)))
    return out


def _overlaps(box, zone) -> bool:
    x0, y0, x1, y1 = box
    zx0, zy0, zx1, zy1 = zone
    return min(x1, zx1) - max(x0, zx0) > EDGE and min(y1, zy1) - max(y0, zy0) > EDGE


def _corner_zone(size: tuple[float, float]) -> tuple[float, float, float, float]:
    return 1 - size[0], 1 - size[1], 1.0, 1.0


def _cut_off(box) -> bool:
    x0, y0, x1, y1 = box
    return x0 < -EDGE or y0 < -EDGE or x1 > 1 + EDGE or y1 > 1 + EDGE


def _small_text(layer, shown_h: int) -> int | None:
    """The text's size in screen px when the image is shown `shown_h` px tall, if that's too small."""
    if not isinstance(layer, TextLayer):
        return None
    px = layer.size * shown_h
    return int(round(px)) if px < READABLE_PX else None


def _layout_checks(found, what: str, zone=None, zone_text: str = "", shown: tuple[int, str] | None = None
                   ) -> list[Check]:
    out = []
    for layer, label, box in found:
        if zone is not None and _overlaps(box, zone):
            out.append(Check(WARN, f"{label} is under {zone_text}."))
        if _cut_off(box):
            out.append(Check(WARN, f"{label} goes off the edge of {what}."))
        if shown is not None:
            px = _small_text(layer, shown[0])
            if px is not None:
                out.append(Check(WARN, f"{label} is only about {px} px tall {shown[1]}, so it may be hard to "
                                       f"read."))
    return out


def _shot_problem(path: str, which: str, load: Loader) -> str:
    if not path:
        return f"{which} has no screenshot yet."
    if not Path(path).is_file():
        return f"{which}'s screenshot can't be found: {Path(path).name}"
    if load(path) is None:
        return f"{which}'s screenshot can't be opened: {Path(path).name}"
    return ""


def _enlarged(crop_px: float, out_px: int) -> bool:
    return out_px > crop_px * 1.02


def mod_checks(mod: ModProject, plan: naming.ExportPlan, ctx: RenderContext, brand, load: Loader,
               full_sizes: dict[str, tuple[int, int]], guides: dict | None = None, grid_px: int = PDX_GRID_PX
               ) -> list[Check]:
    """Everything worth knowing before exporting a mod."""
    from .exporting import THUMB_SIZES, preview_size
    out: list[Check] = []
    p = mod.export
    g = guides or {}
    if plan.thumb:
        size = max(THUMB_SIZES[-1], min(THUMB_SIZES[0], int(p.thumb_size)))
        problem = _shot_problem(mod.thumb.shot, "The thumbnail", load)
        if problem:
            out.append(Check(STOP, problem))
        else:
            out.append(Check(OK, f"Thumbnail {size} × {size} {p.thumb_fmt.upper()}: Paradox Mods takes square "
                                 f"images from 512 to 1024 px."))
            full = full_sizes.get(mod.thumb.shot)
            if full:
                c = fit_crop(mod.thumb.crop, *full, 1.0)
                px = int(c.h * full[1])
                if _enlarged(px, size):
                    out.append(Check(WARN, f"The thumbnail is enlarged from {px} px, so it may look soft. Zoom "
                                           f"out on the picture, or pick a smaller size under Advanced."))
            src = load(mod.thumb.shot)
            _, hits = render(src, mod.thumb.crop, mod.thumb_layout, CHECK_W, CHECK_W, ctx, fast=True)
            zone = _corner_zone(PDX_BADGE_ZONE) if mod.is_map and g.get("pdx_badge", True) is not False else None
            out += _layout_checks(boxes(hits, mod.thumb_layout, mod.name), "the thumbnail", zone,
                                  "the PDX Mods badge (bottom-right) in the game's Select Map list",
                                  (grid_px, "in the Paradox Mods list"))
    if plan.previews:
        n = len(plan.previews)
        images = "Preview Image and Screenshots" if mod.is_map else "Screenshots"
        if n > MAX_PREVIEWS:
            out.append(Check(STOP, f"Paradox Mods takes {MAX_PREVIEWS} images at most; this has {n}."))
        else:
            out.append(Check(OK, f"{n} of {MAX_PREVIEWS} images ({images}): Paradox Mods takes up to "
                                 f"{MAX_PREVIEWS}."))
        for i, item in enumerate(mod.previews[:n]):
            which = mod.image_label(i)
            problem = _shot_problem(item.shot, which, load)
            if problem:
                out.append(Check(STOP, problem))
                continue
            full = full_sizes.get(item.shot)
            if full:
                w, _h = preview_size(p, *full, item.crop)
                c = fit_crop(item.crop, *full, PREVIEW_ASPECT)
                px = int(c.w * full[0])
                if _enlarged(px, w):
                    out.append(Check(WARN, f"{which} is enlarged from {px} px wide to {w}, so it may look soft."))
            if item.kind == "branded":
                lay = styles.layout_for(mod, item)
                h = int(round(CHECK_W / PREVIEW_ASPECT))
                _, hits = render(load(item.shot), item.crop, lay, CHECK_W, h, ctx, fast=True)
                out += _layout_checks(boxes(hits, lay, mod.name), which)
    return out


def youtube_checks(yt: YouTubeProject, ctx: RenderContext, load: Loader, size: tuple[int, int],
                   original: tuple[int, int], guides: dict | None = None) -> list[Check]:
    """Everything worth knowing before exporting a YouTube thumbnail. `size` is the
    export size, `original` the size at which no picture is enlarged."""
    out: list[Check] = []
    g = guides or {}
    pictures = yt.pictures()
    problems = []
    for n, pic in enumerate(pictures, 1):
        which = f"Picture {n}" if len(pictures) > 1 else "The thumbnail"
        problem = _shot_problem(pic.shot, which, load)
        if problem:
            problems.append(problem)
    out += [Check(STOP, t) for t in problems]
    w, h = size
    if w < 640:
        out.append(Check(STOP, f"{w} × {h} is too small: YouTube needs 640 px wide or more."))
    else:
        out.append(Check(OK, f"{w} × {h} {yt.export.fmt.upper()}, 16:9: YouTube takes 640 px wide or more, up to "
                             f"50 MB."))
    if w > original[0] * 1.02:
        out.append(Check(WARN, f"Enlarged from {original[0]} × {original[1]}, so it may look soft."))
    if problems:
        return out
    ch = int(round(CHECK_W / PREVIEW_ASPECT))
    _, hits = render_split(yt.split, pictures, [load(p.shot) for p in pictures], yt.layout, CHECK_W, ch, ctx,
                           fast=True)
    zone = _corner_zone(TIMESTAMP_ZONE) if g.get("timestamp_zone", True) is not False else None
    out += _layout_checks(boxes(hits, yt.layout, yt.name), "the thumbnail", zone,
                          "the video's length (bottom-right)", (YOUTUBE_SEARCH_PX[1], "in YouTube's search results"))
    return out


def worst(checks: list[Check]) -> str:
    levels = {c.level for c in checks}
    return STOP if STOP in levels else WARN if WARN in levels else OK
