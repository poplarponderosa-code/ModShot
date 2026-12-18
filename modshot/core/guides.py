"""Guides, drawn like Photo Mode Overlay's (shared formats doc, `overlays.guides`).

Lines are inside the crop, positions as fractions of its width (x) and height
(y). Style: solid white rgba(255,255,255,0.75), 2 screen px. Margins: solid
2 px green rgba(123,216,143,0.9), inset margin_pct % of the crop's width and
height. Guides never appear in a saved image.
"""
from __future__ import annotations

KINDS = ("thirds", "centre", "golden", "diagonals", "none")
TYPES = ("thirds", "centre", "golden", "diagonals")          # the choices shown; off is a switch
NAMES = {"thirds": "Thirds", "centre": "Centre lines", "golden": "Golden ratio",
         "diagonals": "Diagonals", "none": "None"}
LINE_RGBA = (255, 255, 255, 191)      # 0.75
MARGIN_RGBA = (123, 216, 143, 230)    # 0.9
LINE_PX = 2
DEFAULTS = {"guides": "thirds", "margins": False, "margin_pct": 5,
            "pdx_badge": True, "loading_screen": False}     # "where it appears" (maps)

_POS = {"thirds": (1 / 3, 2 / 3), "centre": (0.5,), "golden": (0.382, 0.618)}


def normalise(kind) -> str:
    """Any value ModShot doesn't know is treated as thirds, as PMO does."""
    return kind if kind in KINDS else "thirds"


def lines(kind) -> list[tuple[float, float, float, float]]:
    """Guide lines as (x0, y0, x1, y1), fractions of the crop."""
    kind = normalise(kind)
    if kind == "none":
        return []
    if kind == "diagonals":
        return [(0.0, 0.0, 1.0, 1.0), (1.0, 0.0, 0.0, 1.0)]
    out = [(p, 0.0, p, 1.0) for p in _POS[kind]]
    out += [(0.0, p, 1.0, p) for p in _POS[kind]]
    return out


def margin_rect(margin_pct: float) -> tuple[float, float, float, float]:
    """The margin box (x0, y0, x1, y1), fractions of the crop; margin_pct 0..25."""
    m = max(0.0, min(25.0, float(margin_pct))) / 100
    return m, m, 1 - m, 1 - m


def even_margin(margin_pct: float, width: int, height: int) -> tuple[float, float]:
    """The margin as the same number of pixels on every side: the smaller of the two green
    margins, as fractions of the width and the height. Only for placing things: the green
    lines themselves follow the shared format (a percentage of each side)."""
    px = margin_rect(margin_pct)[0] * min(width, height)
    return px / width, px / height


def snap_targets(kind, margins: bool, margin_pct: float) -> tuple[list[float], list[float]]:
    """x and y values a dragged layer snaps to: the centre, guide lines and margins."""
    xs, ys = [0.5], [0.5]
    for x0, y0, x1, y1 in lines(kind):
        if x0 == x1:
            xs.append(x0)
        if y0 == y1:
            ys.append(y0)
    if margins:
        m0, _, m1, _ = margin_rect(margin_pct)
        xs += [m0, m1]
        ys += [m0, m1]
    return sorted(set(xs)), sorted(set(ys))


# -- on/off switch and type (ModShot's settings) ------------------------------
# Off is stored as "none", as the shared format writes it. The last type is
# remembered in "guides_type" (ModShot-only) so switching back on restores it.

def is_on(g: dict) -> bool:
    return normalise(g.get("guides")) != "none"


def current_type(g: dict) -> str:
    kind = normalise(g.get("guides"))
    if kind != "none":
        return kind
    remembered = g.get("guides_type")
    return remembered if remembered in TYPES else "thirds"


def set_on(g: dict, on: bool) -> None:
    kind = current_type(g)
    g["guides_type"] = kind
    g["guides"] = kind if on else "none"


def set_type(g: dict, kind: str) -> None:
    kind = kind if kind in TYPES else "thirds"
    g["guides_type"] = kind
    if is_on(g):
        g["guides"] = kind
