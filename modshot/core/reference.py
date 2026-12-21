"""The reference image for lining up the next shot of a split thumbnail in the game.

ModShot writes it, Photo Mode Overlay shows it over the game view: the thumbnail so far,
with the picture being shot see-through (Reference image in docs/SHARED-FORMATS.md; Photo
Mode Overlay 2.1.0 or later). There is only ever one, `Reference\\reference.png` in the
shared data folder.
"""
from __future__ import annotations

import io
import time
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw

from . import files, split as splits
from .export import write_file
from .library import shot_format
from .model import PREVIEW_ASPECT, YOUTUBE, Crop, YouTubeProject
from .render import RenderContext, draw_split_lines, render_split

FOLDER, NAME = "Reference", "reference.png"
LIMIT = 20 * 1024 * 1024            # the shared limit for images
DEFAULT_SIZE = (2560, 1440)
MIN_WIDTH, MAX_WIDTH = 640, 3840


def reference_path(data_dir: str | Path) -> Path:
    return Path(data_dir) / FOLDER / NAME


# ---------------------------------------------------------------------------
# Which picture
# ---------------------------------------------------------------------------

def is_empty(pic) -> bool:
    return not pic.shot or not Path(pic.shot).is_file()


def empty_slots(yt: YouTubeProject) -> list[int]:
    return [i for i, p in enumerate(yt.pictures()) if is_empty(p)]


def can_line_up(yt: YouTubeProject, index: int) -> bool:
    """An empty part of a split that has at least one picture to line up with."""
    empty = empty_slots(yt)
    return index in empty and len(empty) < yt.slot_count


# ---------------------------------------------------------------------------
# Making it
# ---------------------------------------------------------------------------

def frame_size(shots_dir: str | Path) -> tuple[int, int]:
    """The game's resolution cropped to 16:9, read from the newest Shot_ picture."""
    shots = [e for e in files.list_images(shots_dir)
             if e.name.lower().startswith("shot_") and shot_format(e.name)[0] and not files.is_capture_extra(e.name)]
    for e in files.sort_entries(shots, "date_desc")[:5]:
        try:
            with Image.open(e.path) as im:
                w, h = im.size
        except (OSError, ValueError, SyntaxError):
            continue
        w = min(w, round(h * PREVIEW_ASPECT), MAX_WIDTH)
        if w >= MIN_WIDTH:
            return w, round(w / PREVIEW_ASPECT)
    return DEFAULT_SIZE


def build(yt: YouTubeProject, index: int, sources: list, w: int, h: int, ctx: RenderContext) -> Image.Image:
    """The thumbnail with picture `index` fully see-through. Other empty ones stay grey,
    and the dividing lines stay whole."""
    img, _ = render_split(yt.split, yt.pictures(), sources, yt.layout, w, h, ctx)
    k = 3 if yt.split.kind == "two" and yt.split.slanted else 1
    area = splits.areas(yt.split)[index]
    alpha = Image.new("L", (w * k, h * k), 255)
    pen = ImageDraw.Draw(alpha)
    if k == 1:
        x0, y0, x1, y1 = splits.bounds(area)
        pen.rectangle([round(x0 * w), round(y0 * h), round(x1 * w) - 1, round(y1 * h) - 1], fill=0)
    else:
        pen.polygon([(x * w * k, y * h * k) for x, y in area], fill=0)
        alpha = alpha.resize((w, h), Image.LANCZOS)
    draw_split_lines(alpha, yt.split, 255)
    out = img.convert("RGBA")
    out.putalpha(alpha)
    return out


def encode(img: Image.Image) -> bytes:
    """PNG, made smaller if it would go over the shared limit."""
    while True:
        buf = io.BytesIO()
        img.save(buf, "PNG", compress_level=6)
        if buf.tell() <= LIMIT or img.width <= MIN_WIDTH:
            return buf.getvalue()
        w = max(MIN_WIDTH, int(img.width * 0.8))
        img = img.resize((w, round(w / PREVIEW_ASPECT)), Image.LANCZOS)


def write(yt: YouTubeProject, index: int, data_dir: str | Path, shots_dir: str | Path, ctx: RenderContext,
          load: Callable[[str], Image.Image]) -> Path:
    """Make the reference image for one picture and replace the last one."""
    sources = [None if i == index or is_empty(p) else load(p.shot) for i, p in enumerate(yt.pictures())]
    data = encode(build(yt, index, sources, *frame_size(shots_dir), ctx))
    path = reference_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    for tries in range(10):
        try:
            write_file(path, data)
            break
        except PermissionError:         # Photo Mode Overlay is reading it right now
            if tries == 9:
                raise
            time.sleep(0.1)
    return path


# ---------------------------------------------------------------------------
# The shot that comes back
# ---------------------------------------------------------------------------

def new_shots(shots_dir: str | Path, since: float, skip=()) -> list[files.ImageEntry]:
    """YouTube shots taken after `since`, newest first. The picture is enough: a shot
    may have no layout file."""
    skip = {n.lower() for n in skip}
    found = [e for e in files.list_images(shots_dir)
             if e.created > since and e.name.lower().startswith("shot_") and e.name.lower() not in skip
             and shot_format(e.name)[0] == YOUTUBE and not files.is_capture_extra(e.name)]
    return files.sort_entries(found, "date_desc")


def slot_crop(yt: YouTubeProject, index: int) -> Crop:
    """The part of a full 16:9 shot that shows through this picture's place, so the shot
    lands exactly where it was lined up."""
    x0, y0, x1, y1 = splits.bounds(splits.areas(yt.split)[index])
    return Crop(x=x0, y=y0, w=x1 - x0, h=y1 - y0)


def fill(yt: YouTubeProject, index: int, path: str | Path) -> None:
    pic = yt.slot(index)
    pic.shot, pic.crop, pic.own_layout = str(path), slot_crop(yt, index), False
    pic.spot_x = pic.spot_y = -1.0
