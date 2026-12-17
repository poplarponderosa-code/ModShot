"""YouTube thumbnails: making one, its export size and name, and exporting it."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from PIL import Image

from . import files, split as splits, styles
from .export import encode
from .exporting import ExportItem
from .model import PREVIEW_ASPECT, THUMB_ASPECT, YOUTUBE, BrandKit, Crop, YouTubeProject, fit_crop, new_id
from .naming import ExportPlan, ext_for
from .render import RenderContext, render_split

YOUTUBE_LIMIT = 50 * 1024 * 1024        # YouTube's limit for thumbnails uploaded from a computer
NAMED_SIZES = [("1080p", 1920, 1080), ("1440p", 2560, 1440), ("2160p", 3840, 2160)]


# ---------------------------------------------------------------------------
# Making one
# ---------------------------------------------------------------------------

def create(name: str, brand: BrandKit, family: str, style: str = "Regular", preset: str = "Clean") -> YouTubeProject:
    """A new thumbnail, starting from the brand kit."""
    yt = YouTubeProject(id=new_id(), name=name.strip(), title_family=family, title_style=style or "Regular")
    yt.layout = styles.convert(styles.build(preset, brand, yt), THUMB_ASPECT, PREVIEW_ASPECT)
    yt.slot(0)
    yt.touch()
    return yt


def use_shot(yt: YouTubeProject, shot, index: int = 0) -> None:
    """Put a shot (library.OpenedShot) in a slot. In a single-picture thumbnail, the
    shot's own crop, text and images come with it."""
    from .library import ASPECTS
    pic = yt.slot(index)
    pic.shot, pic.crop, pic.own_layout = shot.path, Crop(), False
    if yt.split.kind != "single":
        return
    source = ASPECTS.get(shot.format, PREVIEW_ASPECT)
    if source == PREVIEW_ASPECT:
        pic.crop = shot.crop.clone()
    if shot.look is not None:
        pic.copy_look(shot.look)
    if shot.layout is not None:
        yt.layout = styles.convert(shot.layout, source, PREVIEW_ASPECT)
        yt.layout.set_name(yt.name)
        pic.own_layout = shot.format == YOUTUBE


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

def original_size(yt: YouTubeProject, sizes: list[tuple[int, int] | None]) -> tuple[int, int]:
    """The size at which no picture loses detail: the crop at the capture's own
    resolution. In a split, the slot with the most detail decides."""
    best = 0.0
    for area, pic, size in zip(splits.areas(yt.split), yt.pictures(), sizes):
        if size is None:
            continue
        x0, _, x1, _ = splits.bounds(area)
        best = max(best, fit_crop(pic.crop, *size, splits.aspect(area)).w * size[0] / (x1 - x0))
    w = max(640, int(round(best))) if best else 1920        # YouTube's minimum width is 640
    return w, int(round(w / PREVIEW_ASPECT))


def export_size(yt: YouTubeProject, sizes: list[tuple[int, int] | None]) -> tuple[int, int]:
    e = yt.export
    return (e.width, e.height) if e.width > 0 and e.height > 0 else original_size(yt, sizes)


def size_options(src_w: int, src_h: int) -> list[tuple[str, int, int]]:
    """Original first (the default, no resizing), then 1080p / 1440p / 2160p. A bigger
    one says "upscaled from W×H"."""
    opts = [(f"Original ({src_w} × {src_h})", 0, 0)]
    for name, w, h in NAMED_SIZES:
        text = f"{name} ({w} × {h})"
        if w > src_w or h > src_h:
            text += f" · upscaled from {src_w} × {src_h}"
        opts.append((text, w, h))
    return opts


def export_name(name: str, fmt: str) -> str:
    return f"YouTube_{files.sanitize_name(name)}.{ext_for(fmt)}"


def is_this_export(path: str | Path, name: str) -> bool:
    """Only files with exactly this thumbnail's export name are ever recycled."""
    return bool(re.match(rf"^YouTube_{re.escape(files.sanitize_name(name))}\.(?:png|jpe?g)$", Path(path).name, re.I))


def plan_export(folder: str | Path, name: str, fmt: str) -> ExportPlan:
    folder = Path(folder)
    old = [p for p in folder.iterdir() if p.is_file() and is_this_export(p, name)] if folder.is_dir() else []
    return ExportPlan(thumb=folder / export_name(name, fmt), recycle=sorted(old, key=lambda p: p.name.lower()))


def build_export(yt: YouTubeProject, ctx: RenderContext, plan: ExportPlan,
                 load: Callable[[str], Image.Image]) -> list[ExportItem]:
    """Render and encode (nothing is written)."""
    pictures = yt.pictures()
    sources = [load(p.shot) for p in pictures]
    w, h = export_size(yt, [s.size for s in sources])
    img, _ = render_split(yt.split, pictures, sources, yt.layout, w, h, ctx)
    data = encode(img, yt.export.fmt, limit=YOUTUBE_LIMIT)
    return [ExportItem(plan.thumb, YOUTUBE, data, YOUTUBE_LIMIT)]
