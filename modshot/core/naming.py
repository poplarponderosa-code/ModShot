"""Automatic export names, and what an export will replace.

Thumbnail_<Name>.png and Preview_<Name>_01.jpg … _10, in the Screenshots folder.
Exporting again replaces those files; the old ones go to the Recycle Bin. Only
files whose names match *this* mod's export names are ever put on that list.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import files
from .model import MAX_PREVIEWS

EXTS = ("png", "jpg", "jpeg")


def ext_for(fmt: str) -> str:
    return "jpg" if fmt == "jpg" else "png"


def thumb_name(name: str, fmt: str) -> str:
    return f"Thumbnail_{files.sanitize_name(name)}.{ext_for(fmt)}"


def preview_name(name: str, number: int, fmt: str) -> str:
    return f"Preview_{files.sanitize_name(name)}_{number:02d}.{ext_for(fmt)}"


def _thumb_re(name: str) -> re.Pattern:
    return re.compile(rf"^Thumbnail_{re.escape(files.sanitize_name(name))}\.(?:png|jpe?g)$", re.I)


def _preview_re(name: str) -> re.Pattern:
    return re.compile(rf"^Preview_{re.escape(files.sanitize_name(name))}_(\d\d)\.(?:png|jpe?g)$", re.I)


@dataclass
class ExportPlan:
    thumb: Path | None = None
    previews: list[Path] = field(default_factory=list)
    recycle: list[Path] = field(default_factory=list)     # existing files that go to the Recycle Bin

    @property
    def targets(self) -> list[Path]:
        return ([self.thumb] if self.thumb else []) + list(self.previews)


def plan_export(folder: str | Path, name: str, *, thumb_fmt: str | None = None,
                preview_count: int = 0, preview_fmt: str | None = None) -> ExportPlan:
    """Target files, and the existing files they replace.

    Thumbnail (when thumb_fmt is given): the thumbnail in any file type.
    Previews (when preview_fmt is given): every Preview_<Name>_NN in any file
    type, including numbers above the new count (left over from a bigger set).
    """
    folder = Path(folder)
    plan = ExportPlan()
    existing = [p for p in folder.iterdir() if p.is_file()] if folder.is_dir() else []
    if thumb_fmt:
        plan.thumb = folder / thumb_name(name, thumb_fmt)
        rx = _thumb_re(name)
        plan.recycle += [p for p in existing if rx.match(p.name)]
    if preview_fmt:
        count = max(0, min(MAX_PREVIEWS, preview_count))
        plan.previews = [folder / preview_name(name, n, preview_fmt) for n in range(1, count + 1)]
        rx = _preview_re(name)
        for p in existing:
            m = rx.match(p.name)
            if m and 1 <= int(m.group(1)) <= 99:
                plan.recycle.append(p)
    plan.recycle.sort(key=lambda p: p.name.lower())
    return plan


def is_this_mods_export(path: str | Path, name: str) -> bool:
    """The safety rule, checked again right before recycling."""
    n = Path(path).name
    return bool(_thumb_re(name).match(n) or _preview_re(name).match(n))
