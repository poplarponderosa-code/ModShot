"""Layout and preset files shared with the Video Thumbnail Overlay mod.

Format version 1 (see the shared file formats spec). Positions are fractions of
the image; lengths are fractions of the image height, except an image layer's
`width`, which is a fraction of the image width. Rotation is clockwise degrees.
Fields an app doesn't understand are kept when the file is saved again.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from .. import APP_NAME, VERSION
from . import files
from .fonts import resolve, split_key
from .locations import presets_dir
from .model import LogoLayer, TextEffects, TextLine, ThumbnailProject

FORMAT_VERSION = 1
SHARED_PREFIX = "shared:"     # logo ids for files in the shared Logos folder
# YouTube's video length badge: bottom-right corner, (width, height) as fractions of the image.
# Fixed by the shared spec so ModShot and the mod draw the same box.
TIMESTAMP_ZONE = (0.12, 0.12)

DEFAULT_GUIDES = {"thirds": True, "centre": False, "safe_margin": False, "safe_margin_pct": 5,
                  "timestamp_zone": False}

_TEXT_KEYS = {"type", "text", "follow_name", "font_family", "font_style", "size", "color", "align",
              "line_spacing", "x", "y", "rotation", "outline", "shadow", "banner", "visible"}
_IMAGE_KEYS = {"type", "file", "x", "y", "width", "rotation", "outline", "visible"}


def _too_new(data: dict) -> bool:
    try:
        return int(data.get("format_version", 1)) > FORMAT_VERSION
    except (TypeError, ValueError):
        return True


class LayoutError(Exception):
    pass


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

def load(path: str | Path) -> dict:
    """Read a layout or preset file. Raises LayoutError if it can't be used."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise LayoutError(f"Couldn't read {Path(path).name}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("layers", []), list):
        raise LayoutError(f"{Path(path).name} isn't a layout file")
    if _too_new(data):
        raise LayoutError(f"{Path(path).name} was made by a newer version of ModShot or Video Thumbnail "
                          f"Overlay. Update ModShot to open it. The file hasn't been changed.")
    return data


def save(path: str | Path, doc: dict) -> None:
    """Write safely: <name>.tmp first, then rename over the real file."""
    path = Path(path)
    if path.exists():   # never replace a file made by a newer version
        try:
            old = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            old = None
        if isinstance(old, dict) and _too_new(old):
            raise LayoutError(f"{path.name} was made by a newer version of ModShot or Video Thumbnail "
                              f"Overlay, so ModShot won't replace it. Update ModShot first.")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def list_presets(data_dir: str | Path | None, too_new: list | None = None) -> list[tuple[str, Path]]:
    """[(preset name, file)] sorted by name. Broken files are skipped; files made by a
    newer version are skipped too and their names added to too_new (if given)."""
    if not data_dir:
        return []
    d = presets_dir(data_dir)
    if not d.is_dir():
        return []
    out = []
    for p in d.glob("*.json"):
        try:
            name = load(p).get("preset") or p.stem
        except LayoutError:
            if too_new is not None:
                try:
                    raw = json.loads(p.read_text(encoding="utf-8-sig"))
                    if isinstance(raw, dict) and _too_new(raw):
                        too_new.append(raw.get("preset") or p.stem)
                except (OSError, ValueError):
                    pass
            continue
        out.append((name, p))
    return sorted(out, key=lambda it: it[0].lower())


def preset_path(data_dir: str | Path, name: str) -> Path:
    return presets_dir(data_dir) / f"{files.sanitize_name(name)}.json"


# ---------------------------------------------------------------------------
# Layout <-> project layers
# ---------------------------------------------------------------------------

def _num(d: dict, key: str, default: float) -> float:
    try:
        return float(d.get(key, default))
    except (TypeError, ValueError):
        return default


def _obj(d: dict, key: str) -> dict:
    v = d.get(key)
    return v if isinstance(v, dict) else {}


def image_aspect(doc: dict, default: float = 16 / 9) -> float:
    img = doc.get("image")
    if isinstance(img, dict) and img.get("width") and img.get("height"):
        return float(img["width"]) / float(img["height"])
    return default


def to_layers(doc: dict, fonts: dict, map_name: str = "") -> tuple[list[TextLine], list[LogoLayer], list[str]]:
    """Turn a layout's layers into ModShot text lines and logo layers.

    Returns (lines, logos, warnings). Warnings name fonts that aren't installed.
    """
    aspect = image_aspect(doc)
    lines: list[TextLine] = []
    logos: list[LogoLayer] = []
    warnings: list[str] = []
    name = map_name or doc.get("map_name", "")
    for z, layer in enumerate(doc.get("layers", [])):
        if not isinstance(layer, dict):
            continue
        kind = layer.get("type")
        if kind == "text":
            family = layer.get("font_family") or "Arial Black"
            style = layer.get("font_style") or "Regular"
            key, how = resolve(fonts, family, style) if fonts else ("", "default")
            if how in ("fallback", "default"):
                warnings.append(f"The font “{family} {style}” isn't installed. Using {key or 'a default'}.")
            elif how == "family":
                warnings.append(f"“{family}” has no “{style}” style installed. Using {key}.")
            eff = TextEffects()
            o = _obj(layer, "outline")
            eff.outline_on = bool(o.get("enabled", False))
            eff.outline_color = o.get("color", eff.outline_color)
            eff.outline_pct = _num(o, "width", eff.outline_pct)
            sh = _obj(layer, "shadow")
            eff.shadow_on = bool(sh.get("enabled", False))
            eff.shadow_color = sh.get("color", eff.shadow_color)
            eff.shadow_opacity = _num(sh, "opacity", eff.shadow_opacity)
            eff.shadow_dx_pct = _num(sh, "offset_x", eff.shadow_offset_pct)
            eff.shadow_dy_pct = _num(sh, "offset_y", eff.shadow_offset_pct)
            eff.shadow_blur_pct = _num(sh, "blur", eff.shadow_blur_pct)
            b = _obj(layer, "banner")
            eff.banner_on = bool(b.get("enabled", False))
            eff.banner_color = b.get("color", eff.banner_color)
            eff.banner_opacity = _num(b, "opacity", eff.banner_opacity)
            eff.banner_h_pct = _num(b, "height", eff.banner_h_pct)
            eff.banner_w_pct = _num(b, "width", eff.banner_w_pct)
            follow = bool(layer.get("follow_name", False))
            line = TextLine(
                text=name if follow and name else str(layer.get("text", "")),
                follow_name=follow, font_key=key, size_pct=_num(layer, "size", 0.12),
                color=layer.get("color", "#FFFFFF"), cx=_num(layer, "x", 0.5), cy=_num(layer, "y", 0.5),
                effects=eff, visible=bool(layer.get("visible", True)),
                align=layer.get("align", "center") if layer.get("align") in ("left", "center", "right")
                else "center",
                line_spacing=_num(layer, "line_spacing", 1.0), rotation=_num(layer, "rotation", 0.0),
                z=float(z),
                extra={k: copy.deepcopy(v) for k, v in layer.items() if k not in _TEXT_KEYS})
            lines.append(line)
        elif kind == "image":
            o = _obj(layer, "outline")
            out_h = _num(o, "width", 0.005)
            logos.append(LogoLayer(
                logo_id=SHARED_PREFIX + str(layer.get("file", "")), size_pct=_num(layer, "width", 0.15),
                anchor="custom", cx=_num(layer, "x", 0.5), cy=_num(layer, "y", 0.5),
                outline_on=bool(o.get("enabled", False)), outline_color=o.get("color", "#FFFFFF"),
                outline_pct=out_h / aspect,          # file: fraction of height; ModShot: of width
                visible=bool(layer.get("visible", True)), rotation=_num(layer, "rotation", 0.0),
                z=float(z),
                extra={k: copy.deepcopy(v) for k, v in layer.items() if k not in _IMAGE_KEYS}))
        else:
            # Unknown layer type from a newer app: keep it so saving doesn't lose it.
            warnings.append(f"Skipped a “{kind}” layer this version of ModShot doesn't know.")
    return lines, logos, warnings


def from_layers(project: ThumbnailProject, fonts: dict, aspect: float,
                for_preset: bool = False) -> list[dict]:
    """ModShot layers -> layout layers, back to front, keeping unknown fields."""
    from .model import layer_order
    out: list[dict] = []
    for kind, _i, layer in layer_order(project):
        d = copy.deepcopy(layer.extra)
        if kind == "text":
            family, style = split_key(fonts, layer.font_key) if layer.font_key else ("Arial Black", "Regular")
            e = layer.effects
            dx, dy = e.shadow_offset()
            d.update({
                "type": "text",
                "text": "" if (for_preset and layer.follow_name) else layer.text,
                "follow_name": layer.follow_name,
                "font_family": family, "font_style": style,
                "size": round(layer.size_pct, 5), "color": layer.color, "align": layer.align,
                "line_spacing": round(layer.line_spacing, 3),
                "x": round(layer.cx, 5), "y": round(layer.cy, 5), "rotation": round(layer.rotation, 2),
                "outline": {"enabled": e.outline_on, "color": e.outline_color, "width": round(e.outline_pct, 5)},
                "shadow": {"enabled": e.shadow_on, "color": e.shadow_color, "opacity": e.shadow_opacity,
                           "offset_x": round(dx, 5), "offset_y": round(dy, 5),
                           "blur": round(e.shadow_blur_pct, 5)},
                "banner": {"enabled": e.banner_on, "color": e.banner_color, "opacity": e.banner_opacity,
                           "height": round(e.banner_h_pct, 5), "width": round(e.banner_w_pct, 5)},
                "visible": layer.visible,
            })
        else:
            file = layer.logo_id[len(SHARED_PREFIX):] if layer.logo_id.startswith(SHARED_PREFIX) else ""
            d.update({
                "type": "image", "file": file,
                "x": round(layer.cx, 5), "y": round(layer.cy, 5),
                "width": round(layer.size_pct, 5), "rotation": round(layer.rotation, 2),
                "outline": {"enabled": layer.outline_on, "color": layer.outline_color,
                            "width": round(layer.outline_pct * aspect, 5)},
                "visible": layer.visible,
            })
        out.append(d)
    return out


def make_doc(project: ThumbnailProject, fonts: dict, base: dict | None = None, *, image: dict | None = None,
             preset: str = "", guides: dict | None = None, for_preset: bool = False) -> dict:
    """A complete layout (or preset) document. `base` is the file being re-saved:
    its unknown top-level fields are kept."""
    doc = copy.deepcopy(base) if base else {}
    if for_preset:
        image = None
    elif image is None:
        image = doc.get("image")
    aspect = image_aspect({"image": image}) if image else 16 / 9
    doc.update({
        "format_version": FORMAT_VERSION,
        "created_by": f"{APP_NAME} {VERSION}",
        "map_name": "" if for_preset else project.name,
        "image": image,
        "preset": preset or doc.get("preset", ""),
        "guides": guides or doc.get("guides") or dict(DEFAULT_GUIDES),
        "layers": from_layers(project, fonts, aspect, for_preset=for_preset),
    })
    # Layers of a type this version doesn't know (from a newer app) go back where they were.
    if base:
        for i, layer in enumerate(base.get("layers", [])):
            if isinstance(layer, dict) and layer.get("type") not in ("text", "image"):
                doc["layers"].insert(min(i, len(doc["layers"])), copy.deepcopy(layer))
    return doc
