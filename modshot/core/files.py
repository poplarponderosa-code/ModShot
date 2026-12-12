"""Screenshot listing and file naming rules."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg"}
EXPORT_PREFIXES = ("thumbnail_", "preview_", "screenshot_", "youtube_")
_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass
class ImageEntry:
    path: Path
    name: str
    created: float   # seconds since epoch, from the file's own info
    size: int        # bytes

    @property
    def is_export(self) -> bool:
        return is_export_name(self.name)


def is_export_name(name: str) -> bool:
    """Exports and drafts hidden by "Hide exports": Thumbnail_, Preview_, Screenshot_, YouTube_ and the
    mod's rough previews and finished images (YTShot_…_preview, YTShot_…_final)."""
    low = name.lower()
    if low.startswith("ytshot_") and os.path.splitext(low)[0].endswith(("_preview", "_final")):
        return True
    return low.startswith(EXPORT_PREFIXES)


# A format-2 capture file (shared formats doc): Shot_<Format>_<Name>_<YYYY-MM-DD>_<HHMMSS>,
# maybe _2, _3 when the name was taken, then an optional _preview (rough preview, overlays
# drawn) or _crop (clean cropped copy). The name part is optional and may hold underscores.
_SHOT_RE = re.compile(r"^(?P<base>Shot_(?:Thumb|Preview|YouTube)_(?:.+_)?\d{4}-\d{2}-\d{2}_\d{6}(?:_\d+)?)"
                      r"(?P<tail>_preview|_crop)?\.(?:png|jpe?g|json)$", re.I)
_YTSHOT_TAILS = ("_preview", "_final")


def capture_group(name: str) -> tuple[str, str] | None:
    """(group key, tail) for capture files, else None. Files of one capture share the
    key: the name without its extension and a trailing _preview or _crop (_preview or
    _final for format-1 YTShot_ files). `tail` is "" for the clean shot itself."""
    m = _SHOT_RE.match(name)
    if m:
        return m.group("base").lower(), (m.group("tail") or "").lower()
    low = name.lower()
    if low.startswith("ytshot_"):
        stem = os.path.splitext(low)[0]
        for tail in _YTSHOT_TAILS:
            if stem.endswith(tail):
                return stem[: -len(tail)], tail
        return stem, ""
    return None


def is_capture_extra(name: str) -> bool:
    """A rough preview or cropped copy of a capture: it belongs with its clean shot
    and is never offered as a shot itself (it may have overlays drawn on it)."""
    g = capture_group(name)
    return bool(g and g[1])


def file_created_time(st: os.stat_result) -> float:
    """Creation time from the file system (never parsed from the filename).

    Windows: st_birthtime (Python 3.12+) or st_ctime, which is creation time there.
    Elsewhere fall back to the modification time.
    """
    birth = getattr(st, "st_birthtime", None)
    if birth:
        return float(birth)
    if os.name == "nt":
        return float(st.st_ctime)
    return float(st.st_mtime)


def list_images(folder: str | Path) -> list[ImageEntry]:
    """Images for the pickers. Since mod 0.3.0 a capture's PNG is complete as soon as it
    appears (it's written as .tmp then renamed), with or without a layout file."""
    folder = Path(folder)
    entries: list[ImageEntry] = []
    if not folder.is_dir():
        return entries
    with os.scandir(folder) as it:
        for e in it:
            if not e.is_file():
                continue
            ext = os.path.splitext(e.name)[1].lower()
            if ext not in IMAGE_EXTS:
                continue
            try:
                st = e.stat()
            except OSError:
                continue
            entries.append(ImageEntry(Path(e.path), e.name, file_created_time(st), st.st_size))
    return entries


SORTS = {
    "date_desc": ("Date (newest first)", lambda e: -e.created),
    "date_asc": ("Date (oldest first)", lambda e: e.created),
    "name_asc": ("Name (A–Z)", lambda e: e.name.lower()),
    "name_desc": ("Name (Z–A)", None),
}


def sort_entries(entries: list[ImageEntry], sort_key: str) -> list[ImageEntry]:
    if sort_key == "name_desc":
        return sorted(entries, key=lambda e: e.name.lower(), reverse=True)
    key = SORTS.get(sort_key, SORTS["date_desc"])[1]
    return sorted(entries, key=key)


def sanitize_name(name: str) -> str:
    """Make a map/asset name safe for a Windows filename (spaces are kept)."""
    name = _ILLEGAL.sub("", name).strip().rstrip(".")
    return name or "Untitled"


def default_basename(kind: str, name: str) -> str:
    """kind: 'Thumbnail' or 'Preview'."""
    return f"{kind}_{sanitize_name(name)}"


def unique_path(folder: str | Path, base: str, ext: str) -> Path:
    """folder/base.ext, or base_2.ext, base_3.ext… if that already exists."""
    folder = Path(folder)
    ext = ext.lstrip(".")
    candidate = folder / f"{base}.{ext}"
    n = 2
    while candidate.exists():
        candidate = folder / f"{base}_{n}.{ext}"
        n += 1
    return candidate


def human_size(num: int) -> str:
    if num < 1024:
        return f"{num} B"
    if num < 1024 * 1024:
        return f"{num / 1024:.0f} KB"
    return f"{num / (1024 * 1024):.2f} MB"


def display_path(path: str | Path) -> str:
    """Show a path without the Windows user name: C:\\Users\\Name\\X -> ~\\X."""
    if not path:
        return ""
    p = str(path)
    home = str(Path.home())
    if os.name == "nt":
        if p.lower().startswith(home.lower()):
            return "~" + p[len(home):]
    elif p.startswith(home):
        return "~" + p[len(home):]
    return p


def expand_path(text: str) -> str:
    """Undo display_path: ~ and %VARIABLES% become a full path."""
    return os.path.expandvars(os.path.expanduser(text.strip())) if text else ""


def ago(when: float, now: float | None = None) -> str:
    """'just now', '5 min ago', '2 h ago', 'yesterday' or a date like 'Dec 3'."""
    import time
    now = now or time.time()
    s = max(0.0, now - when)
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{int(s // 60)} min ago"
    if s < 24 * 3600:
        return f"{int(s // 3600)} h ago"
    if s < 48 * 3600:
        return "yesterday"
    t = time.localtime(when)
    label = time.strftime("%b ", t) + str(t.tm_mday)
    return label if t.tm_year == time.localtime(now).tm_year else f"{label}, {t.tm_year}"
