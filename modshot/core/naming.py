"""Automatic export names, and what an export will replace.

In the Screenshots folder:
  * Thumbnail_<Name>.png
  * Preview_<Name>.jpg: a map's Preview Image (its first filmstrip image)
  * Screenshot_<Name>_01.jpg onward: every other image, numbered among the
    Screenshots only. An asset has no Preview Image, so all its images are
    Screenshots.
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
_EXT = r"\.(?:png|jpe?g)$"


def ext_for(fmt: str) -> str:
    return "jpg" if fmt == "jpg" else "png"


def thumb_name(name: str, fmt: str) -> str:
    return f"Thumbnail_{files.sanitize_name(name)}.{ext_for(fmt)}"


def preview_image_name(name: str, fmt: str) -> str:
    """A map's Preview Image."""
    return f"Preview_{files.sanitize_name(name)}.{ext_for(fmt)}"


def screenshot_name(name: str, number: int, fmt: str) -> str:
    return f"Screenshot_{files.sanitize_name(name)}_{number:02d}.{ext_for(fmt)}"


def image_names(name: str, count: int, fmt: str, is_map: bool) -> list[str]:
    """The file names of a mod's filmstrip images, in filmstrip order."""
    count = max(0, min(MAX_PREVIEWS, count))
    if count == 0:
        return []
    if is_map:
        return [preview_image_name(name, fmt)] + [screenshot_name(name, n, fmt) for n in range(1, count)]
    return [screenshot_name(name, n, fmt) for n in range(1, count + 1)]


def _safe(name: str) -> str:
    return re.escape(files.sanitize_name(name))


def _thumb_re(name: str) -> re.Pattern:
    return re.compile(rf"^Thumbnail_{_safe(name)}{_EXT}", re.I)


def _preview_re(name: str) -> re.Pattern:
    return re.compile(rf"^Preview_{_safe(name)}{_EXT}", re.I)


def _screenshot_re(name: str) -> re.Pattern:
    return re.compile(rf"^Screenshot_{_safe(name)}_(\d\d){_EXT}", re.I)


@dataclass
class ExportPlan:
    thumb: Path | None = None
    previews: list[Path] = field(default_factory=list)    # filmstrip order
    recycle: list[Path] = field(default_factory=list)     # existing files that go to the Recycle Bin

    @property
    def targets(self) -> list[Path]:
        return ([self.thumb] if self.thumb else []) + list(self.previews)


def plan_export(folder: str | Path, name: str, *, thumb_fmt: str | None = None,
                preview_count: int = 0, preview_fmt: str | None = None, is_map: bool = True) -> ExportPlan:
    """Target files, and the existing files they replace.

    Thumbnail (when thumb_fmt is given): the thumbnail in any file type.
    Filmstrip images (when preview_fmt is given): the Preview Image and every
    Screenshot_<Name>_NN in any file type, including numbers above the new count
    (left over from a bigger set) and a Preview Image left over from when the mod
    was a map.
    """
    folder = Path(folder)
    plan = ExportPlan()
    existing = [p for p in folder.iterdir() if p.is_file()] if folder.is_dir() else []
    if thumb_fmt:
        plan.thumb = folder / thumb_name(name, thumb_fmt)
        rx = _thumb_re(name)
        plan.recycle += [p for p in existing if rx.match(p.name)]
    if preview_fmt:
        plan.previews = [folder / n for n in image_names(name, preview_count, preview_fmt, is_map)]
        rx_p, rx_s = _preview_re(name), _screenshot_re(name)
        plan.recycle += [p for p in existing if rx_p.match(p.name) or rx_s.match(p.name)]
    plan.recycle.sort(key=lambda p: p.name.lower())
    return plan


def is_this_mods_export(path: str | Path, name: str) -> bool:
    """The safety rule, checked again right before recycling."""
    n = Path(path).name
    return bool(_thumb_re(name).match(n) or _preview_re(name).match(n) or _screenshot_re(name).match(n))
