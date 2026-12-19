"""Bundled files (icon, the tour's placeholder picture). Works both from source and inside a PyInstaller build."""
from __future__ import annotations

import sys
from pathlib import Path


def resource_dir() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "modshot" / "resources"
    return Path(__file__).resolve().parent


def icon_path() -> Path | None:
    p = resource_dir() / "modshot.ico"
    return p if p.exists() else None


def palettes_path() -> Path:
    """The built-in palettes (Color Hunt's top 50 of 2026)."""
    return resource_dir() / "palettes.json"


def tour_picture_path() -> Path:
    """The tour's plain placeholder picture (drawn by tools/make_tour_picture.py)."""
    return resource_dir() / "tour_picture.jpg"
