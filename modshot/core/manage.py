"""Screenshots folder management: file types, capture groups, orphans, backup.

Nothing here deletes a file. Deleting goes through `recycle.send_to_recycle_bin`
(Windows Recycle Bin only), and only after the user confirms.
"""
from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from .files import IMAGE_EXTS, file_created_time

# File types, in the order the type filter lists them.
ORIGINAL = "Original"
THUMBNAIL = "Thumbnail"
PREVIEW = "Preview"
YT_EXPORT = "YouTube export"
YT_SHOT = "YouTube shot"
ROUGH = "Rough preview"
LAYOUT = "Layout file"
OTHER = "Other"
TYPES = [ORIGINAL, THUMBNAIL, PREVIEW, YT_EXPORT, YT_SHOT, ROUGH, LAYOUT, OTHER]
PLURAL = {ORIGINAL: "Originals", THUMBNAIL: "Thumbnails", PREVIEW: "Previews",
          YT_EXPORT: "YouTube exports", YT_SHOT: "YouTube shots", ROUGH: "Rough previews",
          LAYOUT: "Layout files", OTHER: "Other files"}


def classify(name: str) -> str:
    """File type from the name alone (prefix checks are case-insensitive)."""
    low = name.lower()
    stem, ext = os.path.splitext(low)
    is_image = ext in IMAGE_EXTS
    if low.startswith("ytshot_"):
        if ext == ".json":
            return LAYOUT
        if is_image:
            if stem.endswith("_final"):
                return YT_EXPORT          # the mod's finished image: an export of that shot
            return ROUGH if stem.endswith("_preview") else YT_SHOT
        return OTHER
    if not is_image:
        return OTHER
    if low.startswith("thumbnail_"):
        return THUMBNAIL
    if low.startswith(("preview_", "screenshot_")):
        return PREVIEW
    if low.startswith("youtube_"):
        return YT_EXPORT
    return ORIGINAL


def is_sidecar(name: str) -> bool:
    """The game's small ID file saved next to a picture, e.g. 02-December-22-52-53-02.png.cid."""
    return name.lower().endswith(".cid")


def group_key(name: str) -> str | None:
    """Capture files (YTShot_…) group by name minus the extension and a trailing _preview or _final."""
    low = name.lower()
    if not low.startswith("ytshot_"):
        return None
    stem = os.path.splitext(low)[0]
    for tail in ("_preview", "_final"):
        if stem.endswith(tail):
            return stem[: -len(tail)]
    return stem


@dataclass
class FileInfo:
    path: Path
    name: str
    type: str
    size: int
    created: float
    backed_up: bool = False


@dataclass
class Group:
    """One row: a single file, or a capture's files together."""
    key: str
    files: list[FileInfo] = field(default_factory=list)
    orphan: str = ""          # why it's flagged, e.g. "Layout with no image"

    @property
    def is_capture(self) -> bool:
        own = [f for f in self.files if not is_sidecar(f.name)]
        return len(own) > 1 or (own or self.files)[0].type in (YT_SHOT, ROUGH, LAYOUT)

    @property
    def main(self) -> FileInfo:
        """The file that represents the row (clean shot first, then rough preview, then layout)."""
        order = {YT_SHOT: 0, ROUGH: 1, LAYOUT: 2}
        return sorted(self.files, key=lambda f: (is_sidecar(f.name), order.get(f.type, 3)))[0]

    @property
    def type(self) -> str:
        return YT_SHOT if self.is_capture and any(f.type == YT_SHOT for f in self.files) else self.main.type

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)

    @property
    def created(self) -> float:
        return max(f.created for f in self.files)

    @property
    def name(self) -> str:
        return self.main.name

    @property
    def backed_up(self) -> bool:
        return all(f.backed_up for f in self.files)


def is_backed_up(info: FileInfo, backup_dir: str | Path | None) -> bool:
    """Backed up = a file with the same name and size is in the backup folder, or a
    numbered copy of it (name_2.png…) made when the name was already taken."""
    if not backup_dir:
        return False
    folder = Path(backup_dir)
    try:
        if (folder / info.name).stat().st_size == info.size:
            return True
    except OSError:
        pass
    stem, ext = os.path.splitext(info.name)
    try:
        for p in folder.glob(f"{glob_escape(stem)}_*{glob_escape(ext)}"):
            tail = p.stem[len(stem) + 1:]
            if tail.isdigit() and p.stat().st_size == info.size:
                return True
    except OSError:
        pass
    return False


def glob_escape(text: str) -> str:
    return "".join(f"[{c}]" if c in "*?[" else c for c in text)


def scan(folder: str | Path, backup_dir: str | Path | None = None) -> list[Group]:
    """Every file in the folder (not subfolders), as rows. Capture files are grouped."""
    folder = Path(folder)
    infos: list[FileInfo] = []
    if folder.is_dir():
        with os.scandir(folder) as it:
            for e in it:
                if not e.is_file() or e.name.endswith((".tmp", ".part")):
                    continue
                try:
                    st = e.stat()
                except OSError:
                    continue
                info = FileInfo(Path(e.path), e.name, classify(e.name), st.st_size, file_created_time(st))
                info.backed_up = is_backed_up(info, backup_dir)
                infos.append(info)
    groups: dict[str, Group] = {}
    rows: list[Group] = []
    for info in infos:
        key = group_key(info.name)
        if key is None:
            rows.append(Group(info.name.lower(), [info]))
            continue
        g = groups.get(key)
        if g is None:
            g = groups[key] = Group(key)
            rows.append(g)
        g.files.append(info)
    # The game's .cid files go with the picture they name, so they're backed up,
    # recycled and counted with it. One with no picture left is flagged.
    by_name = {g.files[0].name.lower(): g for g in rows if len(g.files) == 1}
    for g in [g for g in rows if len(g.files) == 1 and is_sidecar(g.files[0].name)]:
        base = g.files[0].name[:-4].lower()
        owner = by_name.get(base) or groups.get(group_key(base) or "")
        if owner is not None and owner is not g:
            owner.files.append(g.files[0])
            rows.remove(g)
        else:
            g.orphan = "Game ID file with no picture"
    for g in groups.values():
        kinds = {f.type for f in g.files}
        if LAYOUT in kinds and YT_SHOT not in kinds:
            g.orphan = "Layout with no image"
        elif ROUGH in kinds and YT_SHOT not in kinds:
            g.orphan = "Rough preview with no clean shot"
    return rows


def complete_captures(folder: str | Path) -> set[str]:
    """Group keys of captures whose layout file exists (only those show in pickers)."""
    keys = set()
    folder = Path(folder)
    if folder.is_dir():
        for p in folder.glob("*.json"):
            k = group_key(p.name)
            if k:
                keys.add(k)
    return keys


def summary(rows: list[Group]) -> dict[str, tuple[int, int]]:
    """{type: (file count, bytes)} counting every file, plus 'All'."""
    out = {t: (0, 0) for t in TYPES}
    total = [0, 0]
    for g in rows:
        for f in g.files:
            n, b = out[f.type]
            out[f.type] = (n + 1, b + f.size)
            total[0] += 1
            total[1] += f.size
    out["All"] = (total[0], total[1])
    return out


# ---------------------------------------------------------------------------
# Filters and clean-up choices
# ---------------------------------------------------------------------------

def matches_type(g: Group, wanted: str) -> bool:
    if wanted in ("", "All"):
        return True
    return any(f.type == wanted for f in g.files)


def matches_age(g: Group, age: str, now: float | None = None) -> bool:
    """age: '' (any), 'new7' (last 7 days), 'old30', 'old90'."""
    if not age:
        return True
    now = now or time.time()
    days = (now - g.created) / 86400
    return {"new7": days <= 7, "old30": days > 30, "old90": days > 90}.get(age, True)


CLEANUPS = {
    "rough": "Rough previews only",
    "originals30": "Originals older than 30 days",
    "shots30": "YouTube shots older than 30 days (whole captures)",
    "layouts": "Layout files only",
    "orphans": "Orphaned files",
    "other": "Other files",
    "thumbs": "Thumbnails",
    "previews": "Previews",
}


def cleanup_files(rows: list[Group], choice: str, now: float | None = None) -> list[FileInfo]:
    """The files a clean-up choice would move to the Recycle Bin."""
    now = now or time.time()
    out: list[FileInfo] = []
    for g in rows:
        if choice == "rough":
            out += [f for f in g.files if f.type == ROUGH]
        elif choice == "originals30":
            out += [f for f in g.files if f.type == ORIGINAL and (now - f.created) / 86400 > 30]
        elif choice == "shots30":
            if g.is_capture and (now - g.created) / 86400 > 30:
                out += g.files
        elif choice == "layouts":
            out += [f for f in g.files if f.type == LAYOUT]
        elif choice == "orphans":
            if g.orphan:
                out += g.files
        elif choice == "other":
            out += [f for f in g.files if f.type == OTHER]
        elif choice == "thumbs":
            out += [f for f in g.files if f.type == THUMBNAIL]
        elif choice == "previews":
            out += [f for f in g.files if f.type == PREVIEW]
    return out


def describe(file_list: list[FileInfo]) -> str:
    """'4 YouTube shots (12 files), 2 Originals' style counts for confirmations."""
    by_type: dict[str, int] = {}
    captures = set()
    for f in file_list:
        if f.type in (YT_SHOT, ROUGH, LAYOUT):
            captures.add(group_key(f.name))
        else:
            by_type[f.type] = by_type.get(f.type, 0) + 1
    parts = []
    if captures:
        n_cap_files = sum(1 for f in file_list if f.type in (YT_SHOT, ROUGH, LAYOUT))
        word = "YouTube shot" if len(captures) == 1 else "YouTube shots"
        parts.append(f"{len(captures)} {word}" + (f" ({n_cap_files} files)" if n_cap_files != len(captures)
                                                  else ""))
    for t in TYPES:
        n = by_type.get(t, 0)
        if n:
            parts.append(f"{n} {PLURAL[t] if n != 1 else t}")
    return ", ".join(parts)


# ---------------------------------------------------------------------------
# Backup
# ---------------------------------------------------------------------------

def _free_name(folder: Path, name: str) -> Path:
    target = folder / name
    if not target.exists():
        return target
    stem, ext = os.path.splitext(name)
    n = 2
    while (folder / f"{stem}_{n}{ext}").exists():
        n += 1
    return folder / f"{stem}_{n}{ext}"


def backup(file_list: list[FileInfo], backup_dir: str | Path, move: bool = False) -> dict:
    """Copy (or move) files to the backup folder.

    Files already backed up (same name and size) are skipped; when moving, the
    original of an already-backed-up file is left alone (it's still only
    removed by the user, via the Recycle Bin). A name clash with different
    content gets a number instead of overwriting.
    """
    dest = Path(backup_dir)
    dest.mkdir(parents=True, exist_ok=True)
    result = {"copied": 0, "moved": 0, "skipped": 0, "renamed": [], "failed": []}
    for info in file_list:
        if is_backed_up(info, dest):
            result["skipped"] += 1
            continue
        target = _free_name(dest, info.name)
        if target.name != info.name:
            result["renamed"].append(target.name)
        try:
            if move:
                shutil.move(str(info.path), str(target))
                result["moved"] += 1
            else:
                tmp = target.with_name(target.name + ".tmp")
                shutil.copy2(str(info.path), str(tmp))
                os.replace(tmp, target)
                result["copied"] += 1
        except OSError as exc:
            result["failed"].append(f"{info.name}: {exc}")
    return result
