"""YouTube tab helpers: mod captures, export sizes and naming.

A capture is complete once its layout file exists (the mod writes it last).
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from . import files, locations
from .manage import LAYOUT, ROUGH, YT_SHOT, classify, group_key

YOUTUBE_LIMIT = 50 * 1024 * 1024        # YouTube's limit for thumbnails uploaded from a computer
NAMED_SIZES = [("1080p", 1920, 1080), ("1440p", 2560, 1440), ("2160p", 3840, 2160)]


@dataclass
class Capture:
    key: str
    image: Path
    layout: Path              # where the layout file is or would be saved
    preview: Path | None
    created: float
    has_layout: bool = True   # mod 0.3.0 can skip the layout file: then there are no layers yet

    @property
    def name(self) -> str:
        return self.image.name

    @property
    def thumb(self) -> Path:
        """What to show in the list: the rough preview (overlay drawn) if there is one."""
        return self.preview or self.image


def list_captures(folder: str | Path) -> list[Capture]:
    """Captures (clean shot, with or without a layout file), newest first. The mod writes
    each PNG as .tmp then renames it, so any YTShot_ PNG seen here is complete."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    parts: dict[str, dict] = {}
    with os.scandir(folder) as it:
        for e in it:
            if not e.is_file() or e.name.endswith((".tmp", ".part")):
                continue
            key = group_key(e.name)
            if key is None:
                continue
            kind = classify(e.name)
            slot = {YT_SHOT: "image", LAYOUT: "layout", ROUGH: "preview"}.get(kind)
            if slot is None:
                continue
            d = parts.setdefault(key, {})
            d[slot] = Path(e.path)
            if slot in ("layout", "image"):
                try:
                    t = files.file_created_time(e.stat())
                except OSError:
                    t = 0.0
                d["created"] = max(d.get("created", 0.0), t)
    out = [Capture(k, d["image"], d.get("layout") or d["image"].with_suffix(".json"), d.get("preview"),
                   d.get("created", 0.0), "layout" in d)
           for k, d in parts.items() if "image" in d]
    return sorted(out, key=lambda c: -c.created)


def size_options(src_w: int, src_h: int) -> list[tuple[str, int, int]]:
    """Export sizes: Original first (the default, no resizing), then 1080p / 1440p / 2160p.

    A size matching the original says "(original)"; a bigger one says
    "upscaled from W×H".
    """
    opts = [(f"Original ({src_w} × {src_h})", src_w, src_h)]
    for name, w, h in NAMED_SIZES:
        text = f"{name} ({w} × {h})"
        if (w, h) == (src_w, src_h):
            text += " (original)"
        elif w > src_w or h > src_h:
            text += f" · upscaled from {src_w} × {src_h}"
        opts.append((text, w, h))
    return opts


def export_path(folder: str | Path, map_name: str, fmt: str) -> tuple[Path, bool]:
    """(YouTube_<Name>.<ext>, already_exists). Callers ask before replacing."""
    base = files.default_basename("YouTube", map_name or "Untitled")
    ext = "jpg" if fmt == "jpg" else "png"
    target = Path(folder) / f"{base}.{ext}"
    return target, target.exists()


def next_free(folder: str | Path, map_name: str, fmt: str) -> Path:
    base = files.default_basename("YouTube", map_name or "Untitled")
    return files.unique_path(folder, base, "jpg" if fmt == "jpg" else "png")


# ---------------------------------------------------------------------------
# Making a capture from any screenshot ("Send to YouTube" in Screenshot Manager)
# ---------------------------------------------------------------------------

_CAPTURE_RE = re.compile(r"^YTShot_(?P<map>.+)_(?P<n>\d+)(?:_preview|_final)?\.(?:png|jpe?g|json)$", re.I)
_PREFIX_RE = re.compile(r"^(?:YTShot|Thumbnail|Preview|YouTube)_(?P<map>.+?)(?:_\d+)?$", re.I)
NUMBERS_VERSION = 1


def capture_numbers_path() -> Path:
    """ModsData\\Video Thumbnail Overlay\\capture_numbers.json (kept by the mod)."""
    return locations.locations_path().parent / "capture_numbers.json"


def guess_map_name(path: str | Path) -> str:
    """A starting map name from a file name, e.g. Thumbnail_Riverbend_2 -> Riverbend.
    CS2's own screenshot names are dates, so those give ""."""
    m = _PREFIX_RE.match(Path(path).stem)
    return m.group("map") if m else ""


def _read_numbers(path: Path) -> tuple[dict, bool]:
    """(maps, writable). A missing or broken file is empty and writable; a newer one
    is read for its numbers but never written."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}, True
    if not isinstance(data, dict):
        return {}, True
    try:
        newer = int(data.get("format_version", 1)) > NUMBERS_VERSION
    except (TypeError, ValueError):
        newer = True
    maps = dict(data.get("maps")) if isinstance(data.get("maps"), dict) else {}
    old = data.get("numbers")              # mod before 0.3.0: {"numbers": {"lowercase name": n}}
    if isinstance(old, dict):
        for k, v in old.items():
            if not any(str(m).lower() == str(k).lower() for m in maps):
                maps[k] = v
    return maps, not newer


def _recorded(maps: dict, name: str) -> int:
    best = 0
    for k, v in maps.items():
        if str(k).lower() == name.lower():
            try:
                best = max(best, int(v))
            except (TypeError, ValueError):
                pass
    return best


def next_capture_number(folder: str | Path, map_name: str, numbers: Path | None = None) -> int:
    """Highest number used for this map (in the folder or the mod's record) + 1."""
    best = 0
    folder = Path(folder)
    if folder.is_dir():
        for p in folder.iterdir():
            m = _CAPTURE_RE.match(p.name)
            if m and m.group("map").lower() == map_name.lower():
                best = max(best, int(m.group("n")))
    maps, _ = _read_numbers(numbers or capture_numbers_path())
    return max(best, _recorded(maps, map_name)) + 1


def record_capture_number(map_name: str, n: int, numbers: Path | None = None) -> None:
    """Remember n for this map so it's never reused. Re-reads first, keeps the
    other maps and fields, writes .tmp then renames. Leaves a newer file alone."""
    path = numbers or capture_numbers_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    maps, writable = _read_numbers(path)
    if not writable or not path.parent.is_dir():
        return
    if _recorded(maps, map_name) >= n:
        return
    maps = {k: v for k, v in maps.items() if str(k).lower() != map_name.lower()}
    maps[map_name] = n
    data.update({"format_version": NUMBERS_VERSION, "maps": maps})
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def placeholder_layout(map_name: str, width: int, height: int, image_file: str) -> dict:
    """A starting layout: one title that follows the map name, to edit in the YouTube tab."""
    from .. import APP_NAME, VERSION
    from .layout import DEFAULT_GUIDES, FORMAT_VERSION
    return {
        "format_version": FORMAT_VERSION,
        "created_by": f"{APP_NAME} {VERSION}",
        "map_name": map_name,
        "image": {"file": image_file, "width": width, "height": height},
        "preset": "",
        "guides": dict(DEFAULT_GUIDES),
        "layers": [{
            "type": "text", "id": "title", "text": map_name, "follow_name": True,
            "font_family": "Arial Black", "font_style": "Regular", "size": 0.14, "color": "#FFFFFF",
            "align": "left", "line_spacing": 1.0, "x": 0.06, "y": 0.2, "rotation": 0,
            "outline": {"enabled": True, "color": "#000000", "width": 0.005},
        }],
    }


def make_capture(source: str | Path, folder: str | Path, map_name: str,
                 numbers: Path | None = None) -> Path:
    """Copy any screenshot into a new capture for the YouTube tab:
    YTShot_<Map>_<n>.png plus a placeholder layout .json (written last, so the
    capture only counts as complete once both exist). Returns the .png path."""
    from PIL import Image, ImageOps
    from . import layout

    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError("The screenshots folder isn't set or doesn't exist.")
    name = files.sanitize_name(map_name or "")
    n = next_capture_number(folder, name, numbers)
    png = folder / f"YTShot_{name}_{n}.png"
    js = png.with_suffix(".json")
    with Image.open(source) as im:
        im = ImageOps.exif_transpose(im)
        im.load()
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGB")
        w, h = im.size
        tmp = png.with_name(png.name + ".tmp")
        im.save(tmp, "PNG")
    os.replace(tmp, png)
    try:
        layout.save(js, placeholder_layout(name, w, h, png.name))
    except Exception:
        try:
            png.unlink()
        except OSError:
            pass
        raise
    record_capture_number(name, n, numbers)
    return png


def blank_layout(image: Path) -> dict:
    """A layout with no layers, for a shot saved without a layout file."""
    from .. import APP_NAME, VERSION
    from .layout import DEFAULT_GUIDES, FORMAT_VERSION
    from PIL import Image
    try:
        with Image.open(image) as im:
            w, h = im.size
    except OSError:
        w, h = 1920, 1080
    return {"format_version": FORMAT_VERSION, "created_by": f"{APP_NAME} {VERSION}",
            "map_name": guess_map_name(image), "image": {"file": image.name, "width": w, "height": h},
            "preset": "", "guides": dict(DEFAULT_GUIDES), "layers": []}
