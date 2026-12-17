"""Split layouts for YouTube thumbnails: where each slot is, and the lines between.

Everything is in fractions of the image (0..1). A slot is a polygon; its picture
fills the slot's bounding box and is cut to the polygon.
"""
from __future__ import annotations

from .model import PREVIEW_ASPECT, Split

SLANT = 0.08                    # a slanted line leans this far to each side
STRIP_COUNTS = (3, 4, 5)
Point = tuple[float, float]


def _rect(x0: float, y0: float, x1: float, y1: float) -> list[Point]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def strip_count(split: Split) -> int:
    return min(STRIP_COUNTS[-1], max(STRIP_COUNTS[0], split.count))


def areas(split: Split) -> list[list[Point]]:
    """The slots, left to right and top to bottom."""
    if split.kind == "two":
        s = SLANT if split.slanted else 0.0
        return [[(0.0, 0.0), (0.5 + s, 0.0), (0.5 - s, 1.0), (0.0, 1.0)],
                [(0.5 + s, 0.0), (1.0, 0.0), (1.0, 1.0), (0.5 - s, 1.0)]]
    if split.kind == "strips":
        n = strip_count(split)
        return [_rect(i / n, 0.0, (i + 1) / n, 1.0) for i in range(n)]
    if split.kind == "grid":
        return [_rect(x, y, x + 0.5, y + 0.5) for y in (0.0, 0.5) for x in (0.0, 0.5)]
    return [_rect(0.0, 0.0, 1.0, 1.0)]


def lines(split: Split) -> list[tuple[Point, Point]]:
    """The dividing lines."""
    if split.kind == "two":
        s = SLANT if split.slanted else 0.0
        return [((0.5 + s, 0.0), (0.5 - s, 1.0))]
    if split.kind == "strips":
        n = strip_count(split)
        return [((i / n, 0.0), (i / n, 1.0)) for i in range(1, n)]
    if split.kind == "grid":
        return [((0.5, 0.0), (0.5, 1.0)), ((0.0, 0.5), (1.0, 0.5))]
    return []


def bounds(area: list[Point]) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in area], [p[1] for p in area]
    return min(xs), min(ys), max(xs), max(ys)


def aspect(area: list[Point]) -> float:
    """Width / height of the picture in a slot of a 16:9 image."""
    x0, y0, x1, y1 = bounds(area)
    return (x1 - x0) / (y1 - y0) * PREVIEW_ASPECT


def centre(area: list[Point]) -> Point:
    return sum(p[0] for p in area) / len(area), sum(p[1] for p in area) / len(area)


def _inside(area: list[Point], x: float, y: float) -> bool:
    """Slots are convex with corners clockwise: inside is right of every edge."""
    return all((bx - ax) * (y - ay) - (by - ay) * (x - ax) >= -1e-9
               for (ax, ay), (bx, by) in zip(area, area[1:] + area[:1]))


def slot_at(split: Split, x: float, y: float) -> int:
    """The slot at a point (points outside the image count for the nearest edge)."""
    x, y = min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)
    return next((i for i, a in enumerate(areas(split)) if _inside(a, x, y)), 0)
