"""Back up / Restore as a single zip file: the shared Presets and Images folders, and
ModShot's own settings.

  Presets/<file>.json     Images/<file>     ModShot/settings-2.json

A Photo Mode Overlay backup restores its Presets and Images the same way; its own
settings are left alone. Folder paths stay out of the backup: they belong to one
computer.
"""
from __future__ import annotations

import json
import os
import time
import zipfile
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Callable

from .. import APP_NAME
from . import files, recycle
from .export import write_file
from .layout import _too_new
from .locations import LOGO_EXTS, ensure_data_dirs, list_shared_logos, logos_dir, presets_dir
from .settings import SETTINGS_FILE, Settings

PRESETS, IMAGES = "Presets", "Images"
SETTINGS_ENTRY = f"{APP_NAME}/{SETTINGS_FILE}"
SETTINGS_VERSION = 1
MAX_ENTRY = 64 * 1024 * 1024            # nothing in these folders is anywhere near this big
# Settings that belong to this computer: never backed up, never changed by a restore.
LOCAL = ("screenshots_dir", "data_dir", "backup_dir", "youtube_dir", "window_geometry", "last_update_check",
         "first_run_done")


class BackupError(Exception):
    pass


def _entries(data_dir: str | Path) -> list[tuple[str, Path]]:
    out = []
    d = presets_dir(data_dir)
    if d.is_dir():
        out += [(f"{PRESETS}/{p.name}", p) for p in sorted(d.glob("*.json")) if p.is_file()]
    return out + [(f"{IMAGES}/{p.name}", p) for p in list_shared_logos(data_dir)]


def _quiet(text: str, done: int, total: int) -> None:
    pass


def make(folder: str | Path, data_dir: str | Path, settings: Settings,
         progress: Callable[[str, int, int], None] = _quiet) -> tuple[Path, int, int]:
    """Write ModShot_Backup_<date>.zip (nothing is replaced). Returns it, and how many
    presets and images are in it."""
    folder = Path(folder)
    target = files.unique_path(folder, f"{APP_NAME}_Backup_{time.strftime('%Y-%m-%d')}", ".zip")
    own = {k: v for k, v in settings.to_dict().items() if k not in LOCAL}
    entries = _entries(data_dir) if data_dir else []
    tmp = target.with_name(target.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for n, (name, path) in enumerate(entries):
            progress("Backing up…", n, len(entries))
            # Images are compressed already; doing it again is slow and saves nothing.
            z.write(path, name, zipfile.ZIP_STORED if name.startswith(IMAGES) else None)
        z.writestr(SETTINGS_ENTRY, json.dumps(own, indent=2, ensure_ascii=False))
    os.replace(tmp, target)
    presets = sum(name.startswith(PRESETS) for name, _ in entries)
    return target, presets, len(entries) - presets


@dataclass
class Plan:
    """What a restore would do."""
    new: list[Path] = field(default_factory=list)
    replaced: list[Path] = field(default_factory=list)      # these go to the Recycle Bin first
    same: int = 0
    kept: list[str] = field(default_factory=list)           # made by a newer version, so left alone
    data: dict[Path, bytes] = field(default_factory=dict)
    settings: dict | None = None


def _safe_name(name: str, folder: str) -> bool:
    """A plain file name of the right type, nothing that could land somewhere else."""
    ext = os.path.splitext(name)[1].lower()
    return (bool(name) and files.sanitize_name(name) == name and not name.startswith(".")
            and (ext == ".json" if folder == PRESETS else ext in LOGO_EXTS))


def _json(data: bytes) -> dict | None:
    try:
        doc = json.loads(data.decode("utf-8-sig"))
    except ValueError:
        return None
    return doc if isinstance(doc, dict) else None


def read(backup: str | Path, data_dir: str | Path) -> Plan:
    """Compare a backup with the shared folders. Nothing is written."""
    plan = Plan()
    folders = {PRESETS.lower(): (PRESETS, presets_dir(data_dir)), IMAGES.lower(): (IMAGES, logos_dir(data_dir))}
    try:
        with zipfile.ZipFile(backup) as z:
            for info in z.infolist():
                parts = info.filename.replace("\\", "/").split("/")     # .NET can write backslashes
                if info.is_dir() or len(parts) != 2 or info.file_size > MAX_ENTRY:
                    continue
                if "/".join(parts).lower() == SETTINGS_ENTRY.lower():
                    doc = _json(z.read(info))
                    if doc is not None and not _too_new(doc, SETTINGS_VERSION):
                        plan.settings = doc
                    continue
                found = folders.get(parts[0].lower())
                if found is None or not _safe_name(parts[1], found[0]):
                    continue
                target, data = found[1] / parts[1], z.read(info)
                if found[0] == PRESETS and _json(data) is None or target in plan.data:
                    continue
                old = target.read_bytes() if target.is_file() else None
                if old == data:
                    plan.same += 1
                    continue
                if old is not None and found[0] == PRESETS and _too_new(_json(old) or {}):
                    plan.kept.append(target.name)
                    continue
                plan.data[target] = data
                (plan.new if old is None else plan.replaced).append(target)
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError) as exc:
        raise BackupError(f"{Path(backup).name} can't be read as a backup.") from exc
    if not plan.data and not plan.same and not plan.kept and plan.settings is None:
        raise BackupError(f"{Path(backup).name} has no presets, images or ModShot settings in it.")
    return plan


def restore(plan: Plan, data_dir: str | Path, recycle_fn: Callable[[list], None] | None = None,
            progress: Callable[[str, int, int], None] = _quiet) -> None:
    """Write the presets and images. Files that differ go to the Recycle Bin first, and
    files that aren't in the backup stay as they are."""
    ensure_data_dirs(data_dir)
    old = [p for p in plan.replaced if p.exists()]
    if old:
        progress("Moving the current versions to the Recycle Bin…", 0, 0)
        (recycle_fn or recycle.send_to_recycle_bin)(old)
    for n, (path, data) in enumerate(plan.data.items()):
        progress("Restoring…", n, len(plan.data))
        write_file(path, data)


def apply_settings(settings: Settings, saved: dict) -> None:
    """Take the backed-up settings over, except the ones that belong to this computer."""
    new = Settings.from_dict({k: v for k, v in saved.items() if k not in LOCAL})
    for f in fields(Settings):
        if f.name in saved and f.name not in LOCAL and f.name not in ("format_version", "extra"):
            value = getattr(new, f.name)
            if isinstance(value, dict):             # keep defaults the backup doesn't mention
                value = {**getattr(settings, f.name), **value}
            setattr(settings, f.name, value)
