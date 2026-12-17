"""Library: the game's Screenshots folder, as shots.

A shot's files stay together: the clean picture, its layout file, Photo Mode
Overlay's rough preview and cropped copy, and the game's small .cid ID file.
Shots are sorted by the format in their name (shared formats doc). Scanning
never changes anything in the folder. Used marks are kept in ModShot's own
settings folder, and deleting always goes through the Recycle Bin (recycle.py).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageOps

from . import files, layout as shared, styles
from .manage import FileInfo, is_sidecar
from .model import (PREVIEW, PREVIEW_ASPECT, THUMB, THUMB_ASPECT, YOUTUBE, Crop, Layout, ModProject, Picture,
                    TextLayer)
from .settings import app_data_dir

OTHER = "other"             # an ordinary picture, not taken with Photo Mode Overlay
EXPORT = "export"
IMPORTS = "imports"         # filters only: imported images, and used shots of any kind
USED = "used"
KINDS = (THUMB, PREVIEW, YOUTUBE, OTHER, EXPORT)
KIND_NAMES = {THUMB: "Thumb shot", PREVIEW: "Preview shot", YOUTUBE: "YouTube shot", OTHER: "Screenshot",
              EXPORT: "Export"}
OLD_DAYS = 30
IMPORT_EXTS = (".png", ".jpg", ".jpeg", ".webp")

_NAME_RE = re.compile(r"^Shot_(?P<format>Thumb|Preview|YouTube)_(?:(?P<name>.+)_)?"
                      r"\d{4}-\d{2}-\d{2}_\d{6}(?:_\d+)?$", re.I)
_YT_RE = re.compile(r"^YTShot_(?P<name>.+)_\d+$", re.I)


def shot_format(name: str) -> tuple[str, str]:
    """(format, the Name field) from a file name. Format is "" if it isn't a shot."""
    group = files.capture_group(name)
    if group is None:
        return "", ""
    stem = os.path.splitext(name)[0][: len(group[0])]
    m = _NAME_RE.match(stem)
    if m:
        return m.group("format").lower(), m.group("name") or ""
    m = _YT_RE.match(stem)
    return YOUTUBE, m.group("name") if m else ""


# ---------------------------------------------------------------------------
# Scanning
# ---------------------------------------------------------------------------

@dataclass
class Shot:
    main: FileInfo                              # the clean picture (or what's left, for leftovers)
    kind: str
    files: list[FileInfo] = field(default_factory=list)      # every file that belongs to it, main first
    map_name: str = ""
    leftover: str = ""                          # why there's no clean picture, e.g. "Layout with no picture"

    @property
    def name(self) -> str:
        return self.main.name

    @property
    def path(self) -> str:
        return str(self.main.path)

    @property
    def created(self) -> float:
        return self.main.created

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)

    @property
    def backed_up(self) -> bool:
        return all(f.backed_up for f in self.files)


_NUMBERED = re.compile(r"^(?P<stem>.+)_\d+$")


def _backup_index(folder: str | Path | None) -> set[tuple[str, int]]:
    """(name, size) of everything in the backup folder. A numbered copy (name_2.png,
    made when the name was taken) also counts for the plain name."""
    out: set[tuple[str, int]] = set()
    if not folder or not Path(folder).is_dir():
        return out
    with os.scandir(folder) as it:
        for e in it:
            try:
                if not e.is_file():
                    continue
                size = e.stat().st_size
            except OSError:
                continue
            low = e.name.lower()
            out.add((low, size))
            stem, ext = os.path.splitext(low)
            m = _NUMBERED.match(stem)
            if m:
                out.add((m.group("stem") + ext, size))
    return out


def scan(folder: str | Path, backup_dir: str | Path | None = None) -> list[Shot]:
    """Every picture in the folder (not subfolders), newest first, with the files that
    belong to it. Layouts, previews and ID files whose picture is gone are listed as
    leftovers. Anything else (text files, folders…) is left out."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    saved = _backup_index(backup_dir)
    groups: dict[str, list[tuple[FileInfo, str]]] = {}
    shots: list[Shot] = []
    sidecars: list[FileInfo] = []
    with os.scandir(folder) as it:
        for e in it:
            low = e.name.lower()
            if low.endswith((".tmp", ".part")):
                continue
            try:
                if not e.is_file():
                    continue
                st = e.stat()
            except OSError:
                continue
            info = FileInfo(Path(e.path), e.name, "", st.st_size, files.file_created_time(st),
                            (low, st.st_size) in saved)
            ext = os.path.splitext(low)[1]
            group = files.capture_group(e.name)
            if is_sidecar(low):
                sidecars.append(info)
            elif group is not None and (ext in files.IMAGE_EXTS or ext == ".json"):
                groups.setdefault(group[0], []).append((info, group[1]))
            elif ext in files.IMAGE_EXTS:
                shots.append(Shot(info, EXPORT if files.is_export_name(e.name) else OTHER, [info]))
    for members in groups.values():
        def rank(m):
            info, tail = m
            layout = info.name.lower().endswith(".json")
            return layout, bool(tail), not info.name.lower().endswith(".png"), tail, info.name.lower()
        members.sort(key=rank)
        main, tail = members[0]
        kind, name = shot_format(main.name)
        shot = Shot(main, kind, [m[0] for m in members], name)
        if main.name.lower().endswith(".json"):
            shot.leftover = "Layout with no picture"
        elif tail:
            shot.leftover = "Rough preview or copy with no clean shot"
        if shot.leftover:
            shot.kind = OTHER
        shots.append(shot)
    owners = {f.name.lower(): s for s in shots for f in s.files}
    for info in sidecars:
        owner = owners.get(info.name.lower()[:-4])
        if owner is not None:
            owner.files.append(info)
        else:
            shots.append(Shot(info, OTHER, [info], leftover="Game ID file with no picture"))
    return sorted(shots, key=lambda s: (-s.created, s.name.lower()))


@dataclass
class Filter:
    kind: str = ""                  # "" = everything, one of KINDS, IMPORTS or USED
    old: bool = False               # only older than 30 days
    hide_exports: bool = False

    def matches(self, shot: Shot, used: bool = False, imported: bool = False, now: float | None = None) -> bool:
        if shot.leftover and self.kind != OTHER:
            return False            # leftovers only show under "Other"
        if self.kind == USED:
            if not used:
                return False
        elif self.kind == IMPORTS:
            if not imported:
                return False
        elif self.kind and shot.kind != self.kind or self.kind == OTHER and imported:
            return False
        if self.hide_exports and shot.kind == EXPORT and self.kind != EXPORT:
            return False
        return not self.old or ((now or time.time()) - shot.created) / 86400 > OLD_DAYS


def describe(shots: list[Shot]) -> str:
    """"3 images (9 files)", for messages and confirmations."""
    n, total = len(shots), sum(len(s.files) for s in shots)
    text = f"{n} image{'s' if n != 1 else ''}"
    return text + (f" ({total} files)" if total != n else "")


# ---------------------------------------------------------------------------
# Used marks and imported images
# ---------------------------------------------------------------------------

class NameList:
    """File names ModShot remembers something about, in its own settings folder. A
    file from a newer ModShot is read but never written."""
    VERSION = 1
    FILE = KEY = ""

    def __init__(self, path: Path | None = None):
        self.path = path or app_data_dir() / self.FILE
        self.names: dict[str, str] = {}         # lower case -> as written
        self.extra: dict = {}
        self.writable = True
        try:
            data = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        version = data.get("format_version", 1)
        self.writable = isinstance(version, int) and version <= self.VERSION
        names = data.get(self.KEY)
        self.names = {n.lower(): n for n in names if isinstance(n, str)} if isinstance(names, list) else {}
        self.extra = {k: v for k, v in data.items() if k not in ("format_version", self.KEY)}

    def __contains__(self, name: str) -> bool:
        return name.lower() in self.names

    def mark(self, names, used: bool = True) -> None:
        before = dict(self.names)
        for n in names:
            if used:
                self.names.setdefault(n.lower(), n)
            else:
                self.names.pop(n.lower(), None)
        if self.names != before:
            self._save()

    def prune(self, existing) -> None:
        """Forget names whose file is gone. Only call it after a scan that worked."""
        keep = {n.lower() for n in existing}
        self.mark([n for k, n in self.names.items() if k not in keep], used=False)

    def _save(self) -> None:
        if not self.writable:
            return
        doc = {**self.extra, "format_version": self.VERSION, self.KEY: sorted(self.names.values(), key=str.lower)}
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass                    # only a reminder: never worth stopping an export for


class UsedShots(NameList):
    """Shots that were exported in a mod, or marked by hand."""
    FILE, KEY = "used-shots.json", "used"


class ImportedImages(NameList):
    """Images brought in with Import."""
    FILE, KEY = "imported-images.json", "imported"


# ---------------------------------------------------------------------------
# Import and backup
# ---------------------------------------------------------------------------

class ImportProblem(Exception):
    pass


def import_name(name: str) -> str:
    """The name an imported picture gets. One that looks like an export is renamed:
    exporting a mod with that name would otherwise send it to the Recycle Bin."""
    stem, ext = os.path.splitext(name)
    ext = ".png" if ext.lower() == ".webp" else ext.lower()
    return f"{'Imported ' if files.is_export_name(name) else ''}{stem}{ext}"


def import_image(source: str | Path, folder: str | Path) -> Path:
    """Copy a picture into the Screenshots folder (PNG and JPG as they are, WebP as
    PNG). Nothing is overwritten. Returns the new file."""
    source, folder = Path(source), Path(folder)
    if source.suffix.lower() not in IMPORT_EXTS:
        raise ImportProblem(f"{source.name} isn't a PNG, JPG or WebP image.")
    if not folder.is_dir():
        raise ImportProblem("The Screenshots folder can't be found.")
    if source.parent.resolve() == folder.resolve():
        return source
    try:
        with Image.open(source) as im:
            im.load()
            if im.format not in ("PNG", "JPEG", "WEBP", "MPO"):
                raise ImportProblem(f"{source.name} isn't a PNG, JPG or WebP image.")
            picture = ImageOps.exif_transpose(im).copy() if source.suffix.lower() == ".webp" else None
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ImportProblem(f"{source.name} can't be opened as an image.") from exc
    name = Path(import_name(source.name))
    target = files.unique_path(folder, name.stem, name.suffix)
    tmp = target.with_name(target.name + ".tmp")
    if picture is None:
        shutil.copyfile(source, tmp)
    else:
        picture.save(tmp, "PNG")
    os.replace(tmp, target)
    return target


# ---------------------------------------------------------------------------
# Opening a shot in a mod
# ---------------------------------------------------------------------------

ASPECTS = {THUMB: THUMB_ASPECT, PREVIEW: PREVIEW_ASPECT, YOUTUBE: PREVIEW_ASPECT}


@dataclass
class OpenedShot:
    path: str
    format: str = ""                # "" for an ordinary picture
    name: str = ""                  # the Name field
    crop: Crop = field(default_factory=Crop)
    layout: Layout | None = None    # its text and images, if it has any
    look: Picture | None = None     # its boost and spotlight, if ModShot saved them
    problem: str = ""               # why its layout file can't be used

    @property
    def title_font(self) -> tuple[str, str] | None:
        if self.layout is not None:
            for _, layer in self.layout.drawable():
                if isinstance(layer, TextLayer) and layer.follow_name:
                    return layer.font_family, layer.font_style
        return None


def read_shot(path: str | Path, brand_logo: str = "") -> OpenedShot:
    """A picture with what its name and its layout file (if any) say. Nothing is written."""
    path = Path(path)
    fmt, name = shot_format(path.name)
    shot = OpenedShot(str(path), fmt, name)
    if not fmt:
        return shot
    doc_path = path.with_suffix(".json")
    if not doc_path.is_file():
        return shot
    try:
        doc = shared.load(doc_path, newest=shared.LAYOUT_VERSION)
    except shared.LayoutError as exc:
        shot.problem = str(exc)
        return shot
    if doc.get("format") in ASPECTS:
        shot.format = doc["format"]
    if isinstance(doc.get("map_name"), str) and doc["map_name"].strip():
        shot.name = doc["map_name"].strip()
    shot.crop = Crop.from_dict(doc.get("crop"))         # format 1 has none: the whole picture
    if isinstance(doc.get("picture"), dict):
        shot.look = Picture.from_dict(doc["picture"])
    layout = shared.layout_from_doc(doc, brand_logo)
    if layout.drawable():
        shot.layout = layout
    return shot


def add_to_mod(mod: ModProject, shot: OpenedShot, role: str, use_layout: bool) -> str | None:
    """Use a shot as the mod's thumbnail (role THUMB) or as a new filmstrip image
    (role PREVIEW). With `use_layout` its text and images become the thumbnail's
    design, or the branded design every Branded image shares.

    Returns the new image's id ("" for the thumbnail), or None if the mod is full."""
    target = THUMB_ASPECT if role == THUMB else PREVIEW_ASPECT
    source = ASPECTS.get(shot.format, target)
    crop = shot.crop.clone() if source == target else Crop()    # a square crop says nothing about 16:9
    if role == THUMB:
        item = mod.thumb
        item.shot = shot.path
    else:
        item = mod.add_preview(shot.path)
        if item is None:
            return None
    item.crop = crop
    item.own_layout = False
    if shot.look is not None:
        item.copy_look(shot.look)
    if use_layout and shot.layout is not None:
        design = styles.convert(shot.layout, source, target)
        if role == THUMB:
            mod.thumb_layout = design
            styles.refresh_branded(mod)
        else:
            mod.branded, mod.branded_linked = design, False
            item.kind = "branded"
            for p in mod.previews:          # the shared design isn't theirs any more
                p.own_layout = False
        item.own_layout = shot.format == role       # edits go back into the shot's layout file
        mod.set_name(mod.name)          # text that follows the name shows this mod's name
    return "" if role == THUMB else item.id
