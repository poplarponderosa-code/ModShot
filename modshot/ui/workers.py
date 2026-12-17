"""Background jobs so big screenshots never freeze the window."""
from __future__ import annotations

import hashlib
import os
import sys
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageOps
from PySide6.QtCore import QObject, Qt, Signal, Slot

from ..core.fonts import FontResolver, scan_fonts
from ..core.render import make_proxy


class _Messenger(QObject):
    """Hands finished jobs to the UI thread. There is one, and it's never deleted:
    making and deleting Qt objects for every job, across threads, could crash."""
    ready = Signal()

    def __init__(self):
        super().__init__()
        self.finished: deque = deque()              # (callback, value), filled by the worker threads
        self.ready.connect(self._deliver, Qt.QueuedConnection)

    @Slot()
    def _deliver(self):
        while self.finished:
            callback, value = self.finished.popleft()
            try:
                callback(value)
            except Exception:               # one bad callback must not hold up the others
                sys.excepthook(*sys.exc_info())


_messenger: _Messenger | None = None
_pool = ThreadPoolExecutor(max_workers=max(2, min(8, os.cpu_count() or 2)), thread_name_prefix="modshot")


def run_job(fn, *args, done=None, failed=None) -> None:
    """Run fn(*args) on a worker thread; done(result) or failed(message) runs on the UI thread.
    Call it from the UI thread."""
    global _messenger
    if _messenger is None:
        _messenger = _Messenger()
    messenger = _messenger

    def work():
        try:
            callback, value = done, fn(*args)
        except Exception as exc:            # report, never lose a worker
            callback, value = failed, f"{type(exc).__name__}: {exc}"
        if callback is not None:
            messenger.finished.append((callback, value))
            try:
                messenger.ready.emit()
            except RuntimeError:            # ModShot is closing
                pass
    _pool.submit(work)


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
    img.draft("RGB", (size * 2, size * 2))  # fast path for JPEGs
    img = img.convert("RGB")
    img.thumbnail((size, size), Image.BILINEAR)
    try:
        img.save(cached, "JPEG", quality=85)
    except OSError:
        pass
    return path, img


def load_fonts(cache_file: Path):
    return FontResolver(scan_fonts(cache_file))
