"""Layout and preset files shared with Photo Mode Overlay.

Presets (`format_version` 1) are in the shared Presets folder; a shot's own layout
file (`format_version` 2) sits next to it, see shotfile.py. Fields ModShot doesn't know are kept on re-save, at the file level and
inside each layer. ModShot-only fields (letter spacing, ALL CAPS, banner
details, border) are written for PMO to keep; ModShot's internal fields
(`role`, `brand_logo`) never leave its own project files.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from .. import APP_NAME, VERSION
from . import files
from .fonts import FontResolver
from .locations import presets_dir
from .model import (INTERNAL_FIELDS, PREVIEW, THUMB, YOUTUBE, Border, ImageLayer, Layout, TextLayer)

FORMAT_VERSION = 1          # presets
LAYOUT_VERSION = 2          # layout files (shotfile.py writes them)
FORMATS = (THUMB, PREVIEW, YOUTUBE)
# YouTube's video length badge: bottom-right corner, (width, height) as fractions of the image.
TIMESTAMP_ZONE = (0.12, 0.12)
# "Where it appears" (shared formats doc, `overlays`), fractions of the crop.
PDX_BADGE_ZONE = (0.20, 0.20)        # Thumb: the PDX Mods badge in Select Map, bottom-right (width, height)
LOADING_ZONES = {"logo": (0.41, 0.09, 0.59, 0.80),     # Preview: game logo, "LOADING…" and spinner
                 "tip": (0.30, 0.82, 0.70, 0.96)}      # and the tip box (x0, y0, x1, y1)
DEFAULT_GUIDES = {"thirds": True, "centre": False, "safe_margin": False, "safe_margin_pct": 5,
                  "timestamp_zone": False}


class LayoutError(Exception):
    pass


def _too_new(data: dict, newest: int = FORMAT_VERSION) -> bool:
    try:
        return int(data.get("format_version", 1)) > newest
    except (TypeError, ValueError):
        return True


TOO_NEW = ("{name} was made by a newer version of ModShot or Photo Mode Overlay. "
           "Update ModShot to use it. The file hasn't been changed.")


def load(path: str | Path, newest: int = FORMAT_VERSION) -> dict:
    """Read a layout or preset file (up to `newest` format_version). Raises LayoutError if it can't be used."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise LayoutError(f"Couldn't read {Path(path).name}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("layers", []), list):
        raise LayoutError(f"{Path(path).name} isn't a layout file")
    if _too_new(data, newest):
        raise LayoutError(TOO_NEW.format(name=Path(path).name))
    return data


def save(path: str | Path, doc: dict, newest: int = FORMAT_VERSION) -> None:
    """Write safely: <name>.tmp first, then rename over the real file. A file made
    by a newer version is never replaced."""
    path = Path(path)
    if path.exists():
        try:
            old = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            old = None
        if isinstance(old, dict) and _too_new(old, newest):
            raise LayoutError(TOO_NEW.format(name=path.name))
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# Presets
# ---------------------------------------------------------------------------

def preset_path(data_dir: str | Path, name: str) -> Path:
    return presets_dir(data_dir) / f"{files.sanitize_name(name)}.json"


def list_presets(data_dir: str | Path | None, fmt: str = "",
                 too_new: list | None = None) -> list[tuple[str, Path, str]]:
    """[(name, file, format)]: presets for `fmt` first, then those without a
    format (they work for any), each sorted by name. Presets for another format
    are left out. Broken files are skipped; newer ones are named in too_new."""
    if not data_dir:
        return []
    d = presets_dir(data_dir)
    if not d.is_dir():
        return []
    found = []
    for p in d.glob("*.json"):
        try:
            doc = load(p)
        except LayoutError:
            if too_new is not None:
                try:
                    raw = json.loads(p.read_text(encoding="utf-8-sig"))
                    if isinstance(raw, dict) and _too_new(raw):
                        too_new.append(raw.get("preset") or p.stem)
                except (OSError, ValueError):
                    pass
            continue
        pf = doc.get("format") if doc.get("format") in FORMATS else ""
        if fmt and pf and pf != fmt:
            continue
        found.append((str(doc.get("preset") or p.stem), p, pf))
    return sorted(found, key=lambda it: (0 if it[2] == fmt and fmt else 1, it[0].lower()))


def layout_from_doc(doc: dict, brand_logo: str = "") -> Layout:
    """A layout or preset document -> Layout. Text that follows the name is the
    title; an image using the brand logo's file follows the brand logo."""
    layout = Layout.from_dict({"layers": doc.get("layers", [])})
    layout.preset = str(doc.get("preset") or "")
    layout.border = Border.from_dict(doc.get("border"))
    if isinstance(doc.get("banner_join"), bool):
        layout.banner_join = doc["banner_join"]
    for _, layer in layout.drawable():
        if isinstance(layer, TextLayer):
            layer.role = "title" if layer.follow_name else "body"
            if layer.align not in ("left", "center", "right"):
                layer.align = "center"
        elif brand_logo and layer.file.lower() == brand_logo.lower():
            layer.brand_logo = True
    return layout


def missing_fonts(layout: Layout, fonts: FontResolver) -> list[str]:
    """Messages naming fonts a layout uses that aren't installed."""
    out = []
    for _, layer in layout.drawable():
        if not isinstance(layer, TextLayer):
            continue
        key, how = fonts.lookup(layer.font_family, layer.font_style)
        if how in ("fallback", "default"):
            msg = f"The font “{layer.font_family} {layer.font_style}” isn't installed. Using {key or 'a default'}."
        elif how == "family":
            msg = f"“{layer.font_family}” has no “{layer.font_style}” style installed. Using {key}."
        else:
            continue
        if msg not in out:
            out.append(msg)
    return out


def layers_to_doc(layout: Layout, for_preset: bool) -> list:
    """Layers for a shared file, back to front, unknown fields and layer types kept."""
    out = []
    for layer in layout.layers:
        if isinstance(layer, dict):            # a layer type this version doesn't know
            out.append(copy.deepcopy(layer))
            continue
        d = layer.to_dict()
        for key in INTERNAL_FIELDS:
            d.pop(key, None)
        if isinstance(layer, ImageLayer) and not layer.shape:
            for key in ("shape", "fill", "flip_x", "flip_y"):       # only shapes have these
                d.pop(key)
        elif isinstance(layer, TextLayer) and not any(layer.line_colors):
            d.pop("line_colors")
        if isinstance(layer, TextLayer) and for_preset and layer.follow_name:
            d["text"] = ""
        elif isinstance(layer, TextLayer) and not for_preset and not layer.text.strip():
            continue                            # like PMO: no empty text in a layout file
        out.append(d)
    return out


def preset_doc(layout: Layout, name: str, fmt: str = "", base: dict | None = None) -> dict:
    """A preset document. `base` is the file being replaced: its unknown fields are kept."""
    doc = copy.deepcopy(base) if base else {}
    doc.update({
        "format_version": FORMAT_VERSION,
        "created_by": f"{APP_NAME} {VERSION}",
        "map_name": "",
        "image": None,
        "preset": name,
        "guides": doc.get("guides") if isinstance(doc.get("guides"), dict) else dict(DEFAULT_GUIDES),
        "layers": layers_to_doc(layout, for_preset=True),
        "border": layout.border.to_dict(),
        "banner_join": layout.banner_join,
    })
    if fmt:
        doc["format"] = fmt
    return doc


def save_preset(data_dir: str | Path, layout: Layout, name: str, fmt: str) -> Path:
    path = preset_path(data_dir, name)
    base = None
    if path.exists():
        try:
            base = load(path)
        except LayoutError:
            base = None
    presets_dir(data_dir).mkdir(parents=True, exist_ok=True)
    save(path, preset_doc(layout, name, fmt, base))
    return path
