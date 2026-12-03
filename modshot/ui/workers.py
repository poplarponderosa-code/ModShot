"""Background jobs so big screenshots never freeze the window."""
from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image, ImageOps
from PySide6.QtCore import QObject, QRunnable, Signal

from ..core.export import encode
from ..core.fonts import FontResolver, scan_fonts
from ..core.render import make_proxy, render

THUMB_SIZE = 240


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)


class Job(QRunnable):
    """Run fn(*args) on a worker thread; results arrive on the UI thread via signals."""

    def __init__(self, fn, *args):
        super().__init__()
        self.fn = fn
        self.args = args
        self.signals = _Signals()
        self.setAutoDelete(True)

    def run(self):
        try:
            result = self.fn(*self.args)
        except Exception as exc:  # report, never crash the worker pool
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
            return
        self.signals.done.emit(result)


# -- job functions (run off the UI thread) -----------------------------------

def load_source(path: str):
    """Open a screenshot at full size and make a small proxy for previews."""
    img = Image.open(path)
    img = ImageOps.exif_transpose(img)
    img.load()
    full = img.convert("RGB")
    return path, full, make_proxy(full)


def gallery_thumb(path: str, mtime: float, size: int, cache: Path):
    """Small cached preview for the screenshot list."""
    key = hashlib.sha1(f"{path}|{mtime}|{size}".encode()).hexdigest()[:20]
    cached = cache / f"{key}.jpg"
    if cached.exists():
        try:
            return path, Image.open(cached).convert("RGB")
        except OSError:
            pass
    img = Image.open(path)
    img.draft("RGB", (THUMB_SIZE * 2, THUMB_SIZE * 2))  # fast path for JPEGs
    img = img.convert("RGB")
    img.thumbnail((THUMB_SIZE, THUMB_SIZE), Image.BILINEAR)
    try:
        img.save(cached, "JPEG", quality=85)
    except OSError:
        pass
    return path, img


def load_fonts(cache_file: Path):
    return FontResolver(scan_fonts(cache_file))


def estimate(project, source, fonts, logos, token):
    """Render at export size and encode, to show the real file size."""
    out, _ = render(project, source, project.export.width, project.export.height, fonts.copy(), logos)
    enc = encode(out, project.export.fmt, project.export.auto_quality, project.export.quality)
    return token, enc.size, enc.quality, enc.over_limit
