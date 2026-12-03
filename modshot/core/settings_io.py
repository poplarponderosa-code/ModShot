"""Export ModShot's settings to one .zip and import them on another PC.

The zip holds profiles, remembered style, preferences and ModShot's saved
images; optionally the shared Presets and Images folders too. Folder paths
are PC-specific, so they're never exported and never overwritten on import.
"""
from __future__ import annotations

import json
import zipfile
from dataclasses import asdict
from pathlib import Path

from .. import VERSION
from . import locations
from .settings import Settings

PC_SPECIFIC = {"source_dir", "dest_dir", "data_dir", "backup_dir", "window_geometry", "splitter_state",
               "first_run_done", "last_update_check"}
MANIFEST = "modshot-settings.json"


def export_zip(settings: Settings, target: str | Path, include_shared: bool = True) -> dict:
    target = Path(target)
    data = {k: v for k, v in asdict(settings).items() if k not in PC_SPECIFIC}
    counts = {"images": 0, "presets": 0, "shared_images": 0}
    tmp = target.with_name(target.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(MANIFEST, json.dumps({"format_version": 1, "app_version": VERSION, "settings": data},
                                        indent=2, ensure_ascii=False))
        for entry in settings.logo_entries():
            p = Settings.logos_dir() / entry.file
            if p.is_file():
                z.write(p, f"images/{entry.file}")
                counts["images"] += 1
        if include_shared and settings.data_dir:
            for p in sorted(locations.presets_dir(settings.data_dir).glob("*.json")):
                z.write(p, f"shared/Presets/{p.name}")
                counts["presets"] += 1
            for p in locations.list_shared_logos(settings.data_dir):
                z.write(p, f"shared/Images/{p.name}")
                counts["shared_images"] += 1
    tmp.replace(target)
    return counts


def import_zip(settings: Settings, source: str | Path, include_shared: bool = True) -> dict:
    """Merge an exported zip into these settings. Nothing here is overwritten:
    profiles and images with the same id are replaced by the imported ones
    (they're the same items), and shared files that already exist are skipped."""
    counts = {"images": 0, "profiles": 0, "presets": 0, "shared_images": 0, "skipped": 0}
    with zipfile.ZipFile(source) as z:
        try:
            manifest = json.loads(z.read(MANIFEST).decode("utf-8"))
        except KeyError as exc:
            raise ValueError("This isn't a ModShot settings file.") from exc
        try:
            newer = int(manifest.get("format_version", 1)) > 1
        except (TypeError, ValueError):
            newer = True
        if newer:
            raise ValueError("These settings were exported by a newer version of ModShot. "
                             "Update ModShot to import them. Nothing was changed.")
        incoming = manifest.get("settings", {})
        names = set(z.namelist())

        # Saved images first, so the logo entries point at real files.
        known = {d.get("id") for d in settings.logos}
        for d in incoming.get("logos", []):
            member = f"images/{d.get('file')}"
            if member not in names:
                continue
            (Settings.logos_dir() / d["file"]).write_bytes(z.read(member))
            if d.get("id") in known:
                settings.logos = [x for x in settings.logos if x.get("id") != d["id"]]
            settings.logos.append(d)
            counts["images"] += 1

        mine = {p.get("id"): i for i, p in enumerate(settings.profiles)}
        for prof in incoming.get("profiles", []):
            prof = dict(prof)
            if prof.get("dest_dir") and not Path(prof["dest_dir"]).is_dir():
                prof["dest_dir"] = ""          # that folder is on the other PC
            if prof.get("id") in mine:
                settings.profiles[mine[prof["id"]]] = prof
            else:
                settings.profiles.append(prof)
            counts["profiles"] += 1

        for key, value in incoming.items():
            if key in PC_SPECIFIC or key in ("logos", "profiles"):
                continue
            if hasattr(settings, key):
                setattr(settings, key, value)
        if settings.active_profile and not settings.profile(settings.active_profile):
            settings.active_profile = ""

        if include_shared and settings.data_dir:
            locations.ensure_data_dirs(settings.data_dir)
            for member in names:
                for prefix, folder, key in (("shared/Presets/", locations.presets_dir(settings.data_dir), "presets"),
                                            ("shared/Images/", locations.logos_dir(settings.data_dir), "shared_images")):
                    if member.startswith(prefix) and not member.endswith("/"):
                        dest = folder / Path(member).name
                        if dest.exists():
                            counts["skipped"] += 1
                        else:
                            dest.write_bytes(z.read(member))
                            counts[key] += 1
    return counts
