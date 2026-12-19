"""ModShot 2.0 settings, in %APPDATA%\\ModShot\\settings-2.json.

2.0 starts fresh: it never reads 1.x's settings.json or logos folder, and
leaves them alone. Unknown keys are kept when saving.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .. import APP_NAME
from .guides import DEFAULTS as GUIDE_DEFAULTS
from .model import BrandKit, Record

SETTINGS_FILE = "settings-2.json"
TEXT_OUTLINE_DEFAULT = {"enabled": False, "color": "#000000", "width": 0.003}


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
class Settings(Record):
    format_version: int = 1
    first_run_done: bool = False
    screenshots_dir: str = ""        # fallback when locations.json is missing
    data_dir: str = ""               # shared Presets\ and Images\
    theme: str = "system"            # "system", "light" or "dark"
    brand: BrandKit = field(default_factory=BrandKit)
    guides: dict = field(default_factory=lambda: dict(GUIDE_DEFAULTS))   # one setting for every format
    text_outline: dict = field(default_factory=lambda: dict(TEXT_OUTLINE_DEFAULT))   # last used, for new text
    tips_seen: list = field(default_factory=list)   # one-time tips answered with "Got it"
    uses: list = field(default_factory=list)        # what it's used for (the tour's first question)
    backup_dir: str = ""             # where Library backs screenshots up to
    youtube_dir: str = ""            # where YouTube thumbnails are exported
    library_view: str = "large"      # like picker_view, for Library
    hide_exports: bool = False       # Library's switch
    picker_view: str = "large"       # Add images window: "list", "small", "medium" or "large"
    last_update_check: float = 0.0
    real_size: dict = field(default_factory=lambda: {"pdx": 218, "youtube": "search"})   # the real-size card
    lineup: dict = field(default_factory=dict)      # the picture waiting for a shot from the game (ui/lineup.py)
    window_geometry: str = ""
    extra: dict = field(default_factory=dict)

    @classmethod
    def children(cls):
        return {"brand": BrandKit}

    @staticmethod
    def path() -> Path:
        return app_data_dir() / SETTINGS_FILE

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        try:
            data = json.loads((path or cls.path()).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            data = {}
        s = cls.from_dict(data if isinstance(data, dict) else {})
        g = dict(GUIDE_DEFAULTS)
        g.update(s.guides if isinstance(s.guides, dict) else {})
        s.guides = g
        o = dict(TEXT_OUTLINE_DEFAULT)
        o.update(s.text_outline if isinstance(s.text_outline, dict) else {})
        s.text_outline = o
        return s

    def save(self, path: Path | None = None) -> None:
        p = path or self.path()
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
