"""Bundled files (icon, the tour's sample picture). Works both from source and inside a PyInstaller build."""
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


def sample_path() -> Path:
    """The tour's sample picture (drawn by tools/make_sample.py)."""
    return resource_dir() / "sample.jpg"
