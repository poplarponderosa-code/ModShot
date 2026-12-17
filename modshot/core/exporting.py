"""Exporting a mod: the format decides size, file type and aspect.

1. `build_exports` renders and encodes every image in memory.
2. The caller checks sizes (PNG over 2 MB: offer JPG).
3. `write_exports` sends this mod's old exports to the Recycle Bin, then writes
   each new file safely (.tmp, then rename). Nothing is ever deleted any other
   way, and only files matching this mod's export names are recycled.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image

from . import naming, recycle, styles
from .export import Encoded, encode, write_file
from .model import MAX_UPLOAD_BYTES, PREVIEW_ASPECT, BrandKit, ExportPrefs, ModProject, fit_crop
from .render import RenderContext, render

THUMB_SIZES = (1024, 768, 512)             # PDX Mods: 512 × 512 to 1024 × 1024
PREVIEW_SIZES = ((1920, 1080), (2560, 1440), (3840, 2160), (1280, 720), (0, 0))   # (0, 0) = original


def size_label(w: int, h: int) -> str:
    return "Original size" if not w else f"{w} × {h}"


def preview_size(prefs: ExportPrefs, src_w: int, src_h: int, crop) -> tuple[int, int]:
    """The preview's export size; "original" is the crop at the screenshot's own resolution."""
    if prefs.preview_w > 0 and prefs.preview_h > 0:
        return prefs.preview_w, prefs.preview_h
    c = fit_crop(crop, src_w, src_h, PREVIEW_ASPECT)
    w = max(16, int(round(c.w * src_w)))
    return w, max(9, int(round(w / PREVIEW_ASPECT)))


@dataclass
class ExportItem:
    path: Path
    kind: str           # "thumb" or "preview" (the Preview Image or a Screenshot)
    data: Encoded
    limit: int = MAX_UPLOAD_BYTES

    @property
    def over_limit(self) -> bool:
        return self.data.size > self.limit


def plan_for(mod: ModProject, folder: str | Path, thumb: bool, previews: bool) -> naming.ExportPlan:
    p = mod.export
    return naming.plan_export(folder, mod.name, thumb_fmt=p.thumb_fmt if thumb else None,
                              preview_count=len(mod.previews), preview_fmt=p.preview_fmt if previews else None,
                              is_map=mod.kind != "asset")


def build_exports(mod: ModProject, brand: BrandKit, ctx: RenderContext, plan: naming.ExportPlan,
                  load: Callable[[str], Image.Image], progress: Callable[[int, int], None] | None = None
                  ) -> list[ExportItem]:
    """Render and encode everything in the plan (nothing is written)."""
    p = mod.export
    out: list[ExportItem] = []
    total = len(plan.targets)
    if plan.thumb:
        src = load(mod.thumb.shot)
        size = max(THUMB_SIZES[-1], min(THUMB_SIZES[0], int(p.thumb_size)))
        img, _ = render(src, mod.thumb.crop, mod.thumb_layout, size, size, ctx, mod.thumb.boost,
                        tone=mod.thumb.tone(), spot=mod.thumb.spot())
        out.append(ExportItem(plan.thumb, "thumb", encode(img, p.thumb_fmt, p.jpg_auto, p.jpg_quality)))
        if progress:
            progress(len(out), total)
    for item, target in zip(mod.previews, plan.previews):
        src = load(item.shot)
        w, h = preview_size(p, src.width, src.height, item.crop)
        img, _ = render(src, item.crop, styles.layout_for(mod, item), w, h, ctx, item.boost,
                        styles.captions_for(brand, mod, item), tone=item.tone(), spot=item.spot())
        out.append(ExportItem(target, "preview", encode(img, p.preview_fmt, p.jpg_auto, p.jpg_quality)))
        if progress:
            progress(len(out), total)
    return out


class ExportError(Exception):
    pass


def write_exports(items: list[ExportItem], plan: naming.ExportPlan, name: str,
                  recycle_fn: Callable[[list], None] | None = None,
                  is_ours: Callable[[Path, str], bool] = naming.is_this_mods_export) -> tuple[list[Path], list[Path]]:
    """Recycle the old files on the plan's list, then write the new ones.

    Returns (written, recycled). If the old files can't be recycled, nothing is
    written, so nothing is ever overwritten outside the Recycle Bin.
    """
    folders = {t.parent.resolve() for t in plan.targets}
    old = [p for p in plan.recycle if p.exists()]
    for p in old:                                   # the safety rule, checked again
        if not is_ours(p, name) or p.parent.resolve() not in folders:
            raise ExportError(f"{p.name} isn't one of these exports, so it wasn't touched.")
    if old:
        try:
            (recycle_fn or recycle.send_to_recycle_bin)(old)
        except recycle.RecycleError as exc:
            raise ExportError(f"{exc} Nothing was exported, so no file was replaced.") from exc
        still = [p for p in old if p.exists()]
        if still:
            raise ExportError(f"{len(still)} old file(s) couldn't go to the Recycle Bin. Nothing was exported.")
    written = []
    for it in items:
        write_file(it.path, it.data.data)
        written.append(it.path)
    return written, old
