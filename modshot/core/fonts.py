"""Find installed fonts and map display names to font files.

Rendering uses Pillow, which needs a font *file*, so we scan the Windows font
folders (system-wide and per-user) and read each file's family/style name.
Results are cached in the app data folder so later startups are instant.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from PIL import ImageFont

FONT_EXTS = {".ttf", ".otf", ".ttc"}
REGULAR_STYLES = {"regular", "book", "normal", "roman", ""}
PREFERRED_DEFAULTS = [
    "Bahnschrift SemiBold", "Bahnschrift", "Impact", "Arial Black", "Segoe UI Black",
    "Segoe UI Bold", "Arial Bold", "Arial", "DejaVu Sans Bold", "DejaVu Sans",
]


def font_dirs() -> list[Path]:
    dirs: list[Path] = []
    if os.name == "nt":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        dirs.append(Path(windir) / "Fonts")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    elif sys.platform == "darwin":
        dirs += [Path("/System/Library/Fonts"), Path("/Library/Fonts"), Path.home() / "Library/Fonts"]
    else:
        dirs += [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".fonts",
                 Path.home() / ".local/share/fonts"]
    return [d for d in dirs if d.is_dir()]


def _iter_font_files(dirs: list[Path]):
    for d in dirs:
        for root, _subdirs, files in os.walk(d):
            for f in files:
                if os.path.splitext(f)[1].lower() in FONT_EXTS:
                    yield os.path.join(root, f)


CACHE_VERSION = 2
LAYOUT_FALLBACK = "Arial Black"    # used when a layout's font isn't installed


def _display_name(family: str, style: str) -> str:
    if style.strip().lower() in REGULAR_STYLES:
        return family
    return f"{family} {style}".strip()


def _norm(text: str) -> str:
    """Compare font names loosely: 'SemiBold' == 'Semibold' == 'Semi Bold'."""
    return "".join(text.lower().split()).replace("-", "")


def _signature(dirs: list[Path]) -> str:
    parts = [f"v{CACHE_VERSION}"]
    for d in dirs:
        try:
            st = d.stat()
            count = sum(1 for _ in d.iterdir())
            parts.append(f"{d}|{st.st_mtime_ns}|{count}")
        except OSError:
            pass
    return ";".join(parts)


def scan_fonts(cache_file: Path | None = None) -> dict[str, list]:
    """Return {display name: [path, index, variation, family, style]} sorted by name.

    Variable fonts (e.g. Bahnschrift) list each named style separately;
    `variation` is that style's name, or "" for ordinary fonts.
    """
    dirs = font_dirs()
    sig = _signature(dirs)
    if cache_file and cache_file.exists():
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            if data.get("signature") == sig:
                return data["fonts"]
        except (OSError, ValueError, KeyError):
            pass

    found: dict[str, list] = {}
    for path in _iter_font_files(dirs):
        indexes = [0]
        if path.lower().endswith(".ttc"):
            indexes = list(range(4))
        for idx in indexes:
            try:
                font = ImageFont.truetype(path, 16, index=idx)
                family, style = font.getname()
            except Exception:  # bad, unsupported or missing face index
                break
            if not family:
                continue
            style = style or "Regular"
            variations: list[str] = []
            try:
                variations = [v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)
                              for v in font.get_variation_names()]
            except Exception:  # not a variable font
                variations = []
            if variations:
                for var in variations:
                    found.setdefault(_display_name(family, var), [path, idx, var, family, var])
            else:
                found.setdefault(_display_name(family, style), [path, idx, "", family, style])
    fonts = dict(sorted(found.items(), key=lambda kv: kv[0].lower()))
    if cache_file:
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps({"signature": sig, "fonts": fonts}), encoding="utf-8")
        except OSError:
            pass
    return fonts


def resolve(fonts: dict[str, list], family: str, style: str = "Regular") -> tuple[str, str]:
    """Find the installed font for a family + style (as stored in layout files).

    Returns (display name, how): how is "exact", "family" (same family, other
    style), "fallback" (Arial Black) or "default" (nothing better installed).
    """
    family = (family or "").strip()
    style = (style or "Regular").strip()
    wanted = _norm(_display_name(family, style))
    by_norm = {_norm(k): k for k in fonts}
    if wanted in by_norm:
        return by_norm[wanted], "exact"
    for key, entry in fonts.items():   # match on the stored family/style fields too
        if len(entry) >= 5 and _norm(entry[3]) == _norm(family) and _norm(entry[4]) == _norm(style):
            return key, "exact"
    if _norm(family) in by_norm:
        return by_norm[_norm(family)], "family"
    for key, entry in fonts.items():
        if len(entry) >= 5 and _norm(entry[3]) == _norm(family):
            return key, "family"
    if LAYOUT_FALLBACK in fonts:
        return LAYOUT_FALLBACK, "fallback"
    return pick_default(fonts), "default"


def split_key(fonts: dict[str, list], key: str) -> tuple[str, str]:
    """Display name -> (family, style), for writing layout files."""
    entry = fonts.get(key)
    if entry and len(entry) >= 5:
        return entry[3], entry[4] or "Regular"
    return key, "Regular"


def pick_default(fonts: dict[str, list]) -> str:
    for name in PREFERRED_DEFAULTS:
        if name in fonts:
            return name
    return next(iter(fonts), "")


class FontResolver:
    """Turns a font display name + pixel size into a Pillow font (cached).

    Each resolver keeps its own cache: give a background thread its own copy
    (see `copy()`) because font objects are not safe to share across threads.
    """

    def __init__(self, fonts: dict[str, list]):
        self.fonts = fonts
        self._cache: dict[tuple, object] = {}
        self._keys: dict[tuple[str, str], tuple[str, str]] = {}

    def copy(self) -> "FontResolver":
        return FontResolver(self.fonts)

    def lookup(self, family: str, style: str = "Regular") -> tuple[str, str]:
        """(display name, how) for a family + style, as `resolve` (cached)."""
        k = (family or "", style or "Regular")
        hit = self._keys.get(k)
        if hit is None:
            hit = resolve(self.fonts, *k) if self.fonts else ("", "default")
            self._keys[k] = hit
        return hit

    def get_family(self, family: str, style: str, px: float):
        """A Pillow font for a family + style, with the shared fallback rules."""
        return self.get(self.lookup(family, style)[0], px)

    def get(self, key: str, px: float):
        px = max(4, int(round(px)))
        entry = self.fonts.get(key)
        if entry is None and self.fonts:
            entry = self.fonts.get(pick_default(self.fonts))
        if entry is None:
            return ImageFont.load_default(px)
        variation = entry[2] if len(entry) > 2 else ""
        ck = (entry[0], int(entry[1]), variation, px)
        font = self._cache.get(ck)
        if font is None:
            if len(self._cache) > 160:
                self._cache.clear()
            try:
                font = ImageFont.truetype(entry[0], px, index=int(entry[1]))
                if variation:
                    try:
                        font.set_variation_by_name(variation.encode("utf-8"))
                    except Exception:
                        try:
                            font.set_variation_by_name(variation)
                        except Exception:
                            pass  # keep the font's default style
            except OSError:
                font = ImageFont.load_default(px)
            self._cache[ck] = font
        return font
