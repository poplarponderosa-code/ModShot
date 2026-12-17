"""Mod projects: one file per mod in %APPDATA%\\ModShot\\Projects\\, autosaved.

Files are named by the project's id, so renaming a mod never renames its file.
Unknown fields are kept; a file from a newer ModShot is listed as "update
needed" and never written.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from .model import PROJECT_VERSION, BrandKit, ModProject, new_id
from .settings import app_data_dir
from . import styles


class ProjectError(Exception):
    pass


def projects_dir(root: Path | None = None) -> Path:
    d = (root or app_data_dir()) / "Projects"
    d.mkdir(parents=True, exist_ok=True)
    return d


def project_path(project: ModProject, root: Path | None = None) -> Path:
    return projects_dir(root) / f"{project.id}.json"


def create(name: str, kind: str, brand: BrandKit, title_family: str, title_style: str = "Regular",
           preset: str = "Clean") -> ModProject:
    mod = ModProject(id=new_id(), name=name.strip(), kind=kind if kind in ("map", "asset") else "map",
                     title_family=title_family, title_style=title_style or "Regular")
    mod.caption_mode = brand.caption.mode if brand.caption.mode in ("strip", "over") else "strip"
    styles.new_mod_layout(brand, mod, preset)
    mod.touch()
    return mod


def _version(data: dict) -> int:
    try:
        return int(data.get("format_version", 1))
    except (TypeError, ValueError):
        return PROJECT_VERSION + 1


def load(path: str | Path) -> ModProject:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ProjectError(f"Couldn't read {path.name}.") from exc
    if not isinstance(data, dict):
        raise ProjectError(f"{path.name} isn't a ModShot mod.")
    if _version(data) > PROJECT_VERSION:
        raise ProjectError(f"{path.name} was saved by a newer ModShot. Update ModShot to open it.")
    mod = ModProject.from_dict(data)
    if not mod.id:
        mod.id = path.stem
    return mod


def save(mod: ModProject, root: Path | None = None) -> Path:
    """Write safely (.tmp, then rename). Never replaces a newer file."""
    path = project_path(mod, root)
    if path.exists():
        try:
            old = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(old, dict) and _version(old) > PROJECT_VERSION:
                raise ProjectError(f"{path.name} was saved by a newer ModShot, so it wasn't replaced.")
        except (OSError, ValueError):
            pass
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(mod.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return path


@dataclass
class Recent:
    path: Path
    name: str
    kind: str
    modified: float
    thumb_shot: str
    status: str = "ok"          # "ok", "too_new" or "broken"


def shots_in_mods(root: Path | None = None) -> dict[str, list[str]]:
    """{screenshot path (normcase): names of the mods that use it}."""
    out: dict[str, list[str]] = {}
    for p in projects_dir(root).glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        previews = data.get("previews")
        pictures = [data.get("thumb")] + (previews if isinstance(previews, list) else [])
        name = str(data.get("name") or "Untitled")
        for shot in {str(x.get("shot") or "") for x in pictures if isinstance(x, dict)} - {""}:
            out.setdefault(os.path.normcase(shot), []).append(name)
    return out


def list_recent(root: Path | None = None) -> list[Recent]:
    """Every mod, most recently edited first."""
    out = []
    for p in projects_dir(root).glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError
        except (OSError, ValueError):
            out.append(Recent(p, p.stem, "", p.stat().st_mtime, "", "broken"))
            continue
        thumb = data.get("thumb") if isinstance(data.get("thumb"), dict) else {}
        modified = data.get("modified") if isinstance(data.get("modified"), (int, float)) else p.stat().st_mtime
        out.append(Recent(p, str(data.get("name") or "Untitled"), str(data.get("kind") or "map"),
                          float(modified), str(thumb.get("shot") or ""),
                          "too_new" if _version(data) > PROJECT_VERSION else "ok"))
    return sorted(out, key=lambda r: -r.modified)
