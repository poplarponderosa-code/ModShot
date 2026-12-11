"""Background jobs so big screenshots never freeze the window."""
from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image, ImageOps
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from ..core.fonts import FontResolver, scan_fonts
from ..core.render import make_proxy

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


_ALIVE: set = set()


class _Relay(QObject):
    """Receives a job's result on the UI thread and calls the callbacks. Signals
    connected straight to lambdas can be lost, so callbacks always go through a
    bound slot on an object kept alive until the job reports back."""

    def __init__(self, done, failed):
        super().__init__()
        self._done_cb, self._failed_cb = done, failed

    def on_done(self, result):
        _ALIVE.discard(self)
        if self._done_cb:
            self._done_cb(result)

    def on_failed(self, msg):
        _ALIVE.discard(self)
        if self._failed_cb:
            self._failed_cb(msg)


def run_job(fn, *args, done=None, failed=None) -> None:
    """Run fn(*args) on a worker thread; done(result) or failed(message) runs on the UI thread."""
    job = Job(fn, *args)
    relay = _Relay(done, failed)
    _ALIVE.add(relay)
    job.signals.done.connect(relay.on_done)
    job.signals.failed.connect(relay.on_failed)
    QThreadPool.globalInstance().start(job)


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
