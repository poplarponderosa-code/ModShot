"""App settings and data folders (stored as JSON in %APPDATA%\\ModShot)."""
from __future__ import annotations

import json
import os
import shutil
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .. import APP_NAME


def app_data_dir() -> Path:
    base = os.environ.get("APPDATA")
    root = Path(base) / APP_NAME if base else Path.home() / f".{APP_NAME.lower()}"
    root.mkdir(parents=True, exist_ok=True)
    return root


def cache_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) / APP_NAME / "cache" if base else app_data_dir() / "cache"
    root.mkdir(parents=True, exist_ok=True)
    return root


def default_screenshot_dir() -> Path:
    """Where Cities: Skylines II saves screenshots on Windows."""
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    return home / "AppData" / "LocalLow" / "Colossal Order" / "Cities Skylines II" / "Screenshots"


@dataclass
class LogoEntry:
    id: str
    name: str
    file: str   # file name inside the logos folder


@dataclass
class Settings:
    first_run_done: bool = False
    source_dir: str = ""
    dest_dir: str = ""
    data_dir: str = ""
    backup_dir: str = ""             # Screenshots tab backups               # shared with Video Thumbnail Overlay: Presets\ and Logos\
    theme: str = "system"            # "system", "light" or "dark"
    remember_text_style: bool = False
    hide_exports: bool = True
    image_view: str = "gallery"      # "gallery" or "list"
    image_sort: str = "date_desc"
    backup_move: bool = False        # Screenshots tab: move instead of copy
    last_tab: int = 0                # tab open when ModShot was last closed
    gallery_icon: int = 112          # PDX tab pickers: gallery thumbnail width
    manager_icon: int = 160          # Screenshot Manager gallery thumbnail width
    last_update_check: float = 0.0
    export_shared: bool = True       # settings export: include shared Presets and Images
    logos: list = field(default_factory=list)   # list of LogoEntry dicts
    style: dict = field(default_factory=dict)   # remembered look (see model.remembered_style)
    window_geometry: str = ""
    splitter_state: str = ""
    profiles: list = field(default_factory=list)  # [{"id", "name", "style", "dest_dir"}]
    active_profile: str = ""                      # "" = last used settings

    # -- persistence -------------------------------------------------------
    @staticmethod
    def path() -> Path:
        return app_data_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        try:
            data = json.loads(cls.path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        names = {f.name for f in fields(cls)}
        for k, v in data.items():
            if k in names:
                setattr(s, k, v)
        return s

    def save(self) -> None:
        p = self.path()
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        os.replace(tmp, p)

    # -- logo library -----------------------------------------------------
    @staticmethod
    def logos_dir() -> Path:
        d = app_data_dir() / "logos"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def logo_entries(self) -> list[LogoEntry]:
        out = []
        for d in self.logos:
            try:
                out.append(LogoEntry(**d))
            except TypeError:
                continue
        return out

    def add_logo(self, src: str | Path, name: str | None = None) -> LogoEntry:
        src = Path(src)
        logo_id = uuid.uuid4().hex[:10]
        dest_name = f"{logo_id}{src.suffix.lower()}"
        shutil.copy2(src, self.logos_dir() / dest_name)
        entry = LogoEntry(logo_id, name or src.stem, dest_name)
        self.logos.append(asdict(entry))
        return entry

    def add_logo_image(self, img, name: str) -> LogoEntry:
        """Save a PIL image (e.g. a circle crop) as a new logo."""
        logo_id = uuid.uuid4().hex[:10]
        dest_name = f"{logo_id}.png"
        img.save(self.logos_dir() / dest_name, "PNG")
        entry = LogoEntry(logo_id, name, dest_name)
        self.logos.append(asdict(entry))
        return entry

    def remove_logo(self, logo_id: str) -> None:
        keep = []
        for d in self.logos:
            if d.get("id") == logo_id:
                try:
                    (self.logos_dir() / d["file"]).unlink(missing_ok=True)
                except OSError:
                    pass
            else:
                keep.append(d)
        self.logos = keep

    def rename_logo(self, logo_id: str, name: str) -> None:
        for d in self.logos:
            if d.get("id") == logo_id:
                d["name"] = name

    # -- style profiles ----------------------------------------------------
    def profile(self, profile_id: str) -> dict | None:
        return next((p for p in self.profiles if p.get("id") == profile_id), None)

    def save_profile(self, name: str, style: dict, profile_id: str = "") -> dict:
        existing = self.profile(profile_id) if profile_id else None
        if existing:
            existing["style"] = style
            return existing
        prof = {"id": uuid.uuid4().hex[:10], "name": name, "style": style, "dest_dir": ""}
        self.profiles.append(prof)
        return prof

    def delete_profile(self, profile_id: str) -> None:
        self.profiles = [p for p in self.profiles if p.get("id") != profile_id]
        if self.active_profile == profile_id:
            self.active_profile = ""

    def export_dir(self) -> str:
        """The active profile's export folder if it has one, else the normal destination."""
        prof = self.profile(self.active_profile) if self.active_profile else None
        if prof and prof.get("dest_dir"):
            return prof["dest_dir"]
        return self.dest_dir or self.source_dir
