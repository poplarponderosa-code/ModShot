"""Palettes: a set of colours for one mod, offered in every colour picker. The built-in
ones ship in resources/palettes.json; a Color Hunt link holds its own four colours, so
nothing is ever downloaded. Palettes are stored in the project file only."""
from __future__ import annotations

import json
import re
from functools import lru_cache

from ..resources import palettes_path
from .model import ImageLayer, Palette, TextLayer

BLACK_WHITE = ("#000000", "#FFFFFF")
MAX_USED = 8
LINK_NAME = "Color Hunt palette"
_HEX = re.compile(r"#[0-9A-F]{6}")
_LINK = re.compile(r"(?:https?://)?(?:www\.)?colorhunt\.co/palette/([0-9a-f]{24})/?(?:[?#]\S*)?", re.IGNORECASE)


@lru_cache(maxsize=1)
def builtin() -> tuple[Palette, ...]:
    """The palettes that ship with ModShot, most popular first."""
    try:
        data = json.loads(palettes_path().read_text(encoding="utf-8"))
        rows = sorted(data["palettes"], key=lambda p: p["rank"])
    except (OSError, ValueError, KeyError, TypeError):
        return ()
    found = (Palette.from_dict({k: p.get(k) for k in ("name", "colors", "source")}) for p in rows)
    return tuple(p for p in found if p.colors)


def from_link(text: str) -> Palette | None:
    """The palette in a Color Hunt link (its last part is the four hex codes), or None."""
    m = _LINK.fullmatch((text or "").strip())
    if not m:
        return None
    code = m.group(1)
    colours = [f"#{code[i:i + 6]}".upper() for i in range(0, 24, 6)]
    known = next((p for p in builtin() if p.colors == colours), None)
    return known.clone() if known else Palette(name=LINK_NAME, colors=colours,
                                               source=f"https://colorhunt.co/palette/{code.lower()}")


def _clean(colours) -> list[str]:
    """Upper-case #RRGGBB colours in order, without repeats."""
    return list(dict.fromkeys(c.upper() for c in colours if isinstance(c, str) and _HEX.fullmatch(c.upper())))


def _shown_colours(project):
    """The colours showing in a project's designs, the layers added last first."""
    for layout in project.layouts():
        for _, layer in reversed(list(layout.drawable())):
            if isinstance(layer, TextLayer):
                yield layer.color
                yield from layer.line_colors
                if layer.banner.enabled:
                    yield layer.banner.color
                if layer.shadow.enabled:
                    yield layer.shadow.color
            elif isinstance(layer, ImageLayer) and layer.shape:
                yield layer.fill
            if layer.outline.enabled:
                yield layer.outline.color
        if layout.border.enabled:
            yield layout.border.color
    split = getattr(project, "split", None)
    if split is not None and split.kind != "single" and split.line_width > 0:
        yield split.line_color


def note_used(project, colour: str) -> None:
    """Remember a colour just picked, newest first."""
    project.recent_colors = _clean([colour, *project.recent_colors])[:2 * MAX_USED]


def picker_groups(project, usual) -> list[tuple[str, list[str]]]:
    """What every colour picker offers, in order: (heading, colours). Empty groups are
    left out. "Used" holds only colours the groups above it don't already show."""
    palette = list(project.palette.colors) if project is not None else []
    usual = _clean(usual)
    used = []
    if project is not None:
        above = {*BLACK_WHITE, *palette, *usual}
        used = [c for c in _clean([*project.recent_colors, *_shown_colours(project)]) if c not in above][:MAX_USED]
    groups = [("Black and white", list(BLACK_WHITE)), ("Palette", palette), ("Usual colours", usual),
              ("Used here", used)]
    return [(name, colours) for name, colours in groups if colours]
