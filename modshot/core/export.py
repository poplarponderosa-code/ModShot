"""Encoding and saving exports."""
from __future__ import annotations

import io
import os
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageFile

from .model import MAX_UPLOAD_BYTES


@dataclass
class Encoded:
    data: bytes
    fmt: str            # "jpg" or "png"
    quality: int | None  # JPG quality used
    over_limit: bool     # bigger than the 2 MB Paradox Mods limit

    @property
    def size(self) -> int:
        return len(self.data)


def _jpeg(img: Image.Image, quality: int) -> bytes:
    # Optimized/progressive JPEGs are written in one block; make sure it is big
    # enough for very detailed images, or Pillow fails with "Suspension not allowed".
    ImageFile.MAXBLOCK = max(ImageFile.MAXBLOCK, img.width * img.height * 4 + 65536)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True, progressive=True,
                            subsampling=0 if quality >= 90 else 2)
    return buf.getvalue()


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "PNG", optimize=False, compress_level=6)
    return buf.getvalue()


def encode(img: Image.Image, fmt: str, auto_quality: bool = True, quality: int = 92,
           limit: int = MAX_UPLOAD_BYTES) -> Encoded:
    """Encode the image.

    JPG with auto quality: the highest quality from 95 down that fits under the
    limit (binary search). Otherwise the given quality, flagged if over the limit.
    """
    fmt = fmt.lower()
    if fmt == "png":
        data = _png(img)
        return Encoded(data, "png", None, len(data) > limit)

    if not auto_quality:
        q = max(1, min(100, int(quality)))
        data = _jpeg(img, q)
        return Encoded(data, "jpg", q, len(data) > limit)

    best = None
    lo, hi = 40, 95
    top = _jpeg(img, hi)
    if len(top) <= limit:
        return Encoded(top, "jpg", hi, False)
    while lo <= hi:
        mid = (lo + hi) // 2
        data = _jpeg(img, mid)
        if len(data) <= limit:
            best = (data, mid)
            lo = mid + 1
        else:
            hi = mid - 1
    if best is None:  # extremely detailed image: even q40 is too big
        data = _jpeg(img, 40)
        return Encoded(data, "jpg", 40, len(data) > limit)
    return Encoded(best[0], "jpg", best[1], False)


def write_file(path: Path, data: bytes) -> None:
    """Write safely: <name>.tmp first, then rename, so a crash never leaves half a file."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)
    stamp_now(path)


def stamp_now(path: Path) -> None:
    """Give a replaced file today's dates. Windows otherwise keeps the old file's
    "created" date for a file written under the same name soon after, so sorting by
    date hides new exports."""
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.restype = wintypes.HANDLE
    h = k32.CreateFileW(str(path), 0x100, 0x7, None, 3, 0x80, None)    # FILE_WRITE_ATTRIBUTES, OPEN_EXISTING
    if h in (None, wintypes.HANDLE(-1).value):
        return
    try:
        now = wintypes.FILETIME()
        k32.GetSystemTimeAsFileTime(ctypes.byref(now))
        k32.SetFileTime(wintypes.HANDLE(h), ctypes.byref(now), ctypes.byref(now), ctypes.byref(now))
    finally:
        k32.CloseHandle(wintypes.HANDLE(h))
