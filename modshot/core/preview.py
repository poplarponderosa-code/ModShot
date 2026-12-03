"""Preview Images: a pack of 16:9 images exported together as Preview_<Name>_1, _2…

The pack shares its logos and title text (copied from the Thumbnail tab) across
all images; each image chooses which of them to show and can add its own
captions. Positions are relative, so the same layout works at any size.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import files
from .model import (Border, Crop, ExportSettings, LogoLayer, TextLine, ThumbnailProject)

PREVIEW_WIDTH = 1920
PREVIEW_HEIGHT = 1080
SIZES = [(1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)]


def preview_export() -> ExportSettings:
    """Preview defaults: 1920 × 1080 PNG."""
    return ExportSettings(fmt="png", width=PREVIEW_WIDTH, height=PREVIEW_HEIGHT, auto_quality=False,
                          quality=92)


@dataclass
class PreviewItem:
    path: str
    crop: Crop = field(default_factory=Crop)
    logo_on: list[bool] = field(default_factory=list)   # one per pack logo
    title_on: bool = True
    captions: ThumbnailProject = field(default_factory=ThumbnailProject)  # its own text lines

    def __post_init__(self):
        if not isinstance(self.captions, ThumbnailProject):
            self.captions = ThumbnailProject()
        self.captions.lines = list(self.captions.lines)


@dataclass
class PreviewPack:
    name: str = ""
    logos: list[LogoLayer] = field(default_factory=list)
    titles: list[TextLine] = field(default_factory=list)
    items: list[PreviewItem] = field(default_factory=list)
    export: ExportSettings = field(default_factory=preview_export)

    # -- building ----------------------------------------------------------
    def take_overlays(self, thumb: ThumbnailProject) -> None:
        """Copy logos and title text from the Thumbnail tab (positions are relative)."""
        self.logos = copy.deepcopy(thumb.logos)
        self.titles = copy.deepcopy(thumb.lines)
        for item in self.items:
            item.logo_on = [layer.visible for layer in self.logos]

    def add(self, path: str) -> PreviewItem:
        for item in self.items:
            if item.path == path:
                return item
        item = PreviewItem(path, logo_on=[layer.visible for layer in self.logos])
        item.captions.export = self.export
        item.captions.name = self.name
        self.items.append(item)
        return item

    def remove(self, path: str) -> None:
        self.items = [i for i in self.items if i.path != path]

    def index_of(self, path: str) -> int:
        return next((n for n, i in enumerate(self.items) if i.path == path), -1)

    def reorder(self, paths: list[str]) -> None:
        by_path = {i.path: i for i in self.items}
        self.items = [by_path[p] for p in paths if p in by_path]

    def set_name(self, name: str) -> None:
        self.name = name
        lines = list(self.titles)
        for item in self.items:
            item.captions.name = name
            lines += item.captions.lines
        for line in lines:
            if line.follow_name:
                line.text = name

    def apply_to_all(self, source: PreviewItem) -> None:
        for item in self.items:
            item.logo_on = list(source.logo_on)
            item.title_on = source.title_on

    def clear_all(self) -> None:
        for item in self.items:
            item.logo_on = [False] * len(self.logos)
            item.title_on = False

    # -- rendering ---------------------------------------------------------
    def project_for(self, item: PreviewItem) -> tuple[ThumbnailProject, list[int], int]:
        """A drawable project for one image.

        Returns (project, logo_map, title_count): logo_map[k] is the pack logo
        index of the project's k-th logo; text lines below title_count are pack
        titles, the rest are this image's captions.
        """
        while len(item.logo_on) < len(self.logos):
            item.logo_on.append(self.logos[len(item.logo_on)].visible)
        p = ThumbnailProject(name=self.name)
        p.crop = item.crop
        p.export = self.export
        logo_map = [i for i, on in enumerate(item.logo_on[:len(self.logos)]) if on]
        p.logos = [self.logos[i] for i in logo_map]
        titles = list(self.titles) if item.title_on else []
        p.lines = titles + list(item.captions.lines)
        p.banner_join = item.captions.banner_join
        p.border = Border()
        return p, logo_map, len(titles)


# ---------------------------------------------------------------------------
# File numbering
# ---------------------------------------------------------------------------

def existing_numbers(folder: str | Path, base: str) -> dict[int, list[Path]]:
    """Numbers already used by `<base>_<n>.png/jpg/jpeg` in `folder` (case-insensitive)."""
    folder = Path(folder)
    pattern = re.compile(re.escape(base) + r"_(\d+)\.(png|jpe?g)$", re.IGNORECASE)
    used: dict[int, list[Path]] = {}
    if folder.is_dir():
        for p in folder.iterdir():
            m = pattern.match(p.name)
            if m:
                used.setdefault(int(m.group(1)), []).append(p)
    return used


def plan_files(folder: str | Path, name: str, count: int, fmt: str,
               replace: bool = False) -> tuple[list[Path], list[Path]]:
    """Target paths for a pack, and the existing files that would be replaced.

    Default: continue after the highest number in use, so nothing is replaced.
    replace=True: start again at _1; the second list is the files that will be
    overwritten. A file of the other format (an old _1.jpg when saving _1.png)
    isn't touched: ModShot never deletes anything outside the Screenshots tab.
    """
    base = files.default_basename("Preview", name or "Untitled")
    used = existing_numbers(folder, base)
    start = 1 if replace else (max(used) + 1 if used else 1)
    ext = "jpg" if fmt == "jpg" else "png"
    targets = [Path(folder) / f"{base}_{start + k}.{ext}" for k in range(count)]
    replaced: list[Path] = []
    if replace:
        wanted = {t.name.lower() for t in targets}
        for k in range(count):
            replaced += [p for p in used.get(start + k, []) if p.name.lower() in wanted]
    return targets, replaced
