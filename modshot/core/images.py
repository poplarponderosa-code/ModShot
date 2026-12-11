"""Images for logos and graphics (the shared Images folder).

Rules shared with Photo Mode Overlay: PNG, JPG or WebP, 20 MB or less, and
checked to really be an image. Screenshots don't follow these rules.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from PIL import Image

from . import files
from .locations import logos_dir

MAX_BYTES = 20 * 1024 * 1024
EXTS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}


class ImageRuleError(Exception):
    """A short message saying why an image can't be used."""


def check_image(path: str | Path) -> None:
    """Raise ImageRuleError unless the file follows the image rules."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in EXTS:
        raise ImageRuleError(f"{path.name}: only PNG, JPG or WebP images can be used.")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise ImageRuleError(f"{path.name} couldn't be read.") from exc
    if size > MAX_BYTES:
        raise ImageRuleError(f"{path.name} is {files.human_size(size)}. Images can be 20 MB at most.")
    try:
        with Image.open(path) as img:
            fmt = img.format
            img.verify()
    except Exception as exc:
        raise ImageRuleError(f"{path.name} isn't a working image file.") from exc
    if fmt not in ("PNG", "JPEG", "WEBP"):
        raise ImageRuleError(f"{path.name} isn't really a PNG, JPG or WebP image.")


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def add_to_images(src: str | Path, data_dir: str | Path) -> str:
    """Copy an image into the shared Images folder (after checking it) and return
    its file name. The same file already there is reused; a different file with
    the same name gets _2, _3…"""
    src = Path(src)
    check_image(src)
    folder = logos_dir(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    stem, ext = files.sanitize_name(src.stem), src.suffix.lower()
    target = folder / f"{stem}{ext}"
    n = 2
    while target.exists():
        if target.resolve() == src.resolve() or _digest(target) == _digest(src):
            return target.name
        target = folder / f"{stem}_{n}{ext}"
        n += 1
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_bytes(src.read_bytes())
    os.replace(tmp, target)
    return target.name


def save_png_to_images(img: Image.Image, stem: str, data_dir: str | Path) -> str:
    """Save a generated image (e.g. a circle-cropped logo) into the Images folder."""
    folder = logos_dir(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    stem = files.sanitize_name(stem)
    target = folder / f"{stem}.png"
    n = 2
    while target.exists():
        target = folder / f"{stem}_{n}.png"
        n += 1
    tmp = target.with_name(target.name + ".tmp")
    img.save(tmp, "PNG")
    os.replace(tmp, target)
    return target.name


def load_image(path: str | Path) -> Image.Image | None:
    """An image from the Images folder, or None if it breaks the rules."""
    try:
        check_image(path)
        with Image.open(path) as img:
            return img.convert("RGBA")
    except (ImageRuleError, OSError):
        return None
