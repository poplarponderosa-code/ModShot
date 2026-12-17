"""The built-in shapes: curved arrow, straight arrow, circle, underline, map pin.

A shape is an image layer with a `shape` name and a `fill` colour (ModShot-only
fields). Its picture is also copied into the shared Images folder the first time
it's used, so Photo Mode Overlay shows it, in its own colour.
"""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from . import export
from .locations import logos_dir

NAMES = {"curved-arrow": "Curved arrow", "arrow": "Straight arrow", "circle": "Circle",
         "underline": "Underline", "pin": "Map pin"}
OWN_COLOUR = "#FFD23F"          # of the copy in the Images folder, and of a new shape
WIDTHS = {"curved-arrow": 0.22, "arrow": 0.22, "circle": 0.22, "underline": 0.4, "pin": 0.09}   # when added
_SIZE = 1024                    # longest side of the picture
_SS = 3                         # drawn this much bigger, then shrunk


def file_name(shape: str) -> str:
    return f"Shape {NAMES[shape]}.png"


FILES = {file_name(s).lower() for s in NAMES}


def _bezier(p0, p1, p2, n=160):
    for i in range(n + 1):
        t = i / n
        a, b, c = (1 - t) ** 2, 2 * t * (1 - t), t * t
        yield a * p0[0] + b * p1[0] + c * p2[0], a * p0[1] + b * p1[1] + c * p2[1]


def _stroke(d: ImageDraw.ImageDraw, points, width) -> None:
    """A thick, round-ended line; `width(t)` is its thickness along the way (t 0..1)."""
    points = list(points)
    for i, (x, y) in enumerate(points):
        r = width(i / (len(points) - 1)) / 2
        d.ellipse([x - r, y - r, x + r, y + r], fill=255)


def _head(d: ImageDraw.ImageDraw, tip, angle: float, length: float, half: float) -> None:
    """An arrow head whose point is at `tip`, facing `angle` (radians)."""
    ca, sa = math.cos(angle), math.sin(angle)
    pts = [(0, 0), (-length, -half), (-length * 0.78, 0), (-length, half)]
    d.polygon([(tip[0] + x * ca - y * sa, tip[1] + x * sa + y * ca) for x, y in pts], fill=255)


@lru_cache(maxsize=None)
def mask(shape: str) -> Image.Image:
    """The shape as an alpha mask, cut tight."""
    s = _SIZE * _SS
    img = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(img)
    u = s / 100                 # drawn on a 100 × 100 grid
    if shape == "curved-arrow":
        p0, p1, p2 = (8 * u, 74 * u), (34 * u, 12 * u), (78 * u, 50 * u)
        _stroke(d, _bezier(p0, p1, p2), lambda t: (5 + 6 * t) * u)
        angle = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
        _head(d, (p2[0] + 14 * u * math.cos(angle), p2[1] + 14 * u * math.sin(angle)), angle, 32 * u, 17 * u)
    elif shape == "arrow":
        _stroke(d, [((6 + 60 * i / 200) * u, 50 * u) for i in range(201)], lambda t: 11 * u)
        _head(d, (97 * u, 50 * u), 0.0, 36 * u, 20 * u)
    elif shape == "circle":
        d.ellipse([3 * u, 3 * u, 97 * u, 97 * u], fill=255)
        d.ellipse([11 * u, 11 * u, 89 * u, 89 * u], fill=0)
    elif shape == "underline":
        _stroke(d, _bezier((4 * u, 52 * u), (50 * u, 44 * u), (96 * u, 50 * u), 600),
                lambda t: (2 + 5 * math.sin(math.pi * min(1.0, 0.12 + t * 0.8))) * u)
    elif shape == "pin":
        cx, cy, r = 50 * u, 36 * u, 30 * u
        tip = 97 * u
        a = math.acos(r / (tip - cy))                       # where the sides touch the round top
        side = (r * math.sin(a), cy + r * math.cos(a))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
        d.polygon([(cx - side[0], side[1]), (cx + side[0], side[1]), (cx, tip)], fill=255)
        d.ellipse([cx - 11 * u, cy - 11 * u, cx + 11 * u, cy + 11 * u], fill=0)
    else:
        raise ValueError(shape)
    img = img.crop(img.getbbox())
    k = _SIZE / max(img.size)
    return img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.LANCZOS)


@lru_cache(maxsize=64)
def picture(shape: str, fill: str = OWN_COLOUR, flip_x: bool = False, flip_y: bool = False) -> Image.Image:
    """The shape in a colour, maybe mirrored."""
    alpha = mask(shape)
    if flip_x:
        alpha = ImageOps.mirror(alpha)
    if flip_y:
        alpha = ImageOps.flip(alpha)
    try:
        img = Image.new("RGBA", alpha.size, fill)
    except ValueError:                      # a colour this version can't read
        img = Image.new("RGBA", alpha.size, OWN_COLOUR)
    img.putalpha(alpha)
    return img


def share(shape: str, data_dir: str | Path) -> str:
    """Copy the shape's picture into the shared Images folder unless it's there
    already. Returns its file name."""
    name = file_name(shape)
    folder = logos_dir(data_dir)
    if not (folder / name).exists():
        import io
        folder.mkdir(parents=True, exist_ok=True)
        buf = io.BytesIO()
        picture(shape).save(buf, "PNG")
        export.write_file(folder / name, buf.getvalue())
    return name
