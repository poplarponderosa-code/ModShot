"""A shot's own files (shared formats doc, format version 2): saving edits back into
its layout file, and making a new shot from any screenshot.

Layout files are written only when nothing can be lost: a design made in the game
is replaced only by edits that started from that design. Unknown fields are kept,
and a file from a newer version is never touched. Old YTShot_ shots keep their
format-1 layout files.
"""
from __future__ import annotations

import copy
import os
import time
from pathlib import Path

from PIL import Image, ImageOps

from .. import APP_NAME, VERSION
from . import files, layout as shared
from .model import (PREVIEW, PREVIEW_ASPECT, THUMB, THUMB_ASPECT, TONE_FIELDS, YOUTUBE, Crop, Layout, default_crop,
                    fit_crop)

FORMAT_NAMES = {THUMB: "Thumb", PREVIEW: "Preview", YOUTUBE: "YouTube"}
PICTURE_FIELDS = (*TONE_FIELDS, "spotlight", "spot_x", "spot_y")       # the ModShot-only "picture" object


def shot_stem(fmt: str, name: str, when: float) -> str:
    """Shot_<Format>_<Name>_<YYYY-MM-DD>_<HHMMSS>; a blank name is left out."""
    parts = ["Shot", FORMAT_NAMES[fmt]]
    if name.strip():
        parts.append(files.sanitize_name(name))
    return "_".join([*parts, time.strftime("%Y-%m-%d_%H%M%S", time.localtime(when))])


def _created_by() -> str:
    return f"{APP_NAME} {VERSION}"


def _crop_doc(crop: Crop, width: int, height: int, fmt: str) -> dict:
    c = fit_crop(crop, width, height, THUMB_ASPECT if fmt == THUMB else PREVIEW_ASPECT)
    return {**c.extra, "x": round(c.x, 6), "y": round(c.y, 6), "w": round(c.w, 6), "h": round(c.h, 6)}


def new_overlays(fmt: str, guides: dict | None = None) -> dict:
    """The `overlays` of a layout file ModShot makes: rows that don't apply are left out."""
    g = guides or {}
    out = {"guides": g.get("guides", "thirds"), "margins": bool(g.get("margins", False)),
           "margin_pct": g.get("margin_pct", 5), "logo_text": True}
    if fmt == THUMB:
        out.update(crop_tint=True, crop_tint_opacity=0.6, pdx_badge=g.get("pdx_badge", True) is not False)
    elif fmt == PREVIEW:
        out["loading_screen"] = bool(g.get("loading_screen", False))
    else:
        out["timestamp_zone"] = True
    return out


def _from_format_1(guides: dict, fmt: str) -> dict:
    """A format-1 `guides` object as `overlays` (the mapping in the shared formats doc)."""
    out = new_overlays(fmt)
    out["guides"] = "thirds" if guides.get("thirds") else "centre" if guides.get("centre") else "none"
    out["margins"] = bool(guides.get("safe_margin"))
    out["margin_pct"] = guides.get("safe_margin_pct", 5)
    if fmt == YOUTUBE:
        out["timestamp_zone"] = bool(guides.get("timestamp_zone"))
    return out


def _read(path: Path) -> dict | None:
    """The layout file, None if there isn't one. Raises LayoutError if it can't be used."""
    return shared.load(path, newest=shared.LAYOUT_VERSION) if path.exists() else None


def may_write(shot: str | Path, fmt: str, own: bool, folder: str | Path) -> bool:
    """Can this shot's layout file take this design? Only for a capture of the same
    format in the Screenshots folder, and only if it's the shot's own design (`own`)
    or the shot has no text or images yet."""
    from .library import shot_format
    shot = Path(shot)
    if not folder or not shot.is_file() or shot.parent.resolve() != Path(folder).resolve():
        return False
    if files.is_capture_extra(shot.name) or shot_format(shot.name)[0] != fmt:
        return False
    try:
        doc = _read(shot.with_suffix(".json"))
    except shared.LayoutError:
        return False
    return own or not (doc or {}).get("layers")


def save_edits(shot: str | Path, pic, layout: Layout, fmt: str, name: str, guides: dict | None = None) -> bool:
    """Write a design into the shot's layout file. Check `may_write` first. Returns
    False if nothing needed writing (or a format-1 file can't hold it)."""
    shot = Path(shot)
    path = shot.with_suffix(".json")
    base = _read(path)
    with Image.open(shot) as im:
        width, height = ImageOps.exif_transpose(im).size if im.getexif() else im.size
    doc = copy.deepcopy(base) if base else {}
    old_shot = shot.name.lower().startswith("ytshot_")
    crop = _crop_doc(pic.crop, width, height, fmt)
    if old_shot and (crop["w"] < 0.999 or crop["h"] < 0.999):
        return False                # format 1 has no crop: the edit stays in ModShot's project
    doc.update(map_name=name, preset=layout.preset or str(doc.get("preset") or ""),
               layers=shared.layers_to_doc(layout, for_preset=False), border=layout.border.to_dict(),
               banner_join=layout.banner_join,
               image={**(doc["image"] if isinstance(doc.get("image"), dict) else {}),
                      "file": shot.name, "width": width, "height": height},
               picture={**(doc["picture"] if isinstance(doc.get("picture"), dict) else {}),
                        **{k: getattr(pic, k) for k in PICTURE_FIELDS}})
    if old_shot:
        doc["format_version"] = shared.FORMAT_VERSION
        doc.setdefault("guides", dict(shared.DEFAULT_GUIDES))
    else:
        doc.update(format_version=shared.LAYOUT_VERSION, format=fmt, crop=crop)
        old = doc.pop("guides", None)
        if not isinstance(doc.get("overlays"), dict):
            doc["overlays"] = _from_format_1(old, fmt) if isinstance(old, dict) else new_overlays(fmt, guides)
    if base is not None and doc == base:
        return False
    doc["created_by"] = _created_by()
    shared.save(path, doc, newest=shared.LAYOUT_VERSION)
    return True


def make_shot(source: str | Path, folder: str | Path, fmt: str, name: str = "", guides: dict | None = None) -> Path:
    """A new shot from any screenshot: its 16:9 frame as a PNG, then the layout file
    (no text or images yet). The original isn't changed. Returns the PNG."""
    source, folder = Path(source), Path(folder)
    if not folder.is_dir():
        raise ValueError("The Screenshots folder can't be found.")
    when = files.file_created_time(source.stat())
    with Image.open(source) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
    c = default_crop(im.width, im.height, PREVIEW_ASPECT)
    box = (round(c.x * im.width), round(c.y * im.height),
           round((c.x + c.w) * im.width), round((c.y + c.h) * im.height))
    if box != (0, 0, im.width, im.height):
        im = im.crop(box)
    stem = shot_stem(fmt, name, when)
    png, n = folder / f"{stem}.png", 2
    while png.exists() or png.with_suffix(".json").exists():
        png = folder / f"{stem}_{n}.png"
        n += 1
    tmp = png.with_name(png.name + ".tmp")
    im.save(tmp, "PNG")
    os.replace(tmp, png)
    shared.save(png.with_suffix(".json"), {
        "format_version": shared.LAYOUT_VERSION, "created_by": _created_by(), "map_name": name.strip(),
        "image": {"file": png.name, "width": im.width, "height": im.height}, "preset": "", "format": fmt,
        "crop": _crop_doc(Crop(), im.width, im.height, fmt), "overlays": new_overlays(fmt, guides), "layers": [],
    }, newest=shared.LAYOUT_VERSION)
    return png
