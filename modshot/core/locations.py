"""The shared locations file used with the Video Thumbnail Overlay mod.

Both apps read and write:
  %USERPROFILE%\\AppData\\LocalLow\\Colossal Order\\Cities Skylines II\\ModsData\\
      Video Thumbnail Overlay\\locations.json
holding the screenshots folder and the data folder (Presets + Images).
See the shared file formats spec.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .. import APP_NAME, VERSION

FORMAT_VERSION = 1
MOD_FOLDER = "Video Thumbnail Overlay"   # fixed: never follows the mod's display name
LOGO_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def _home() -> Path:
    return Path(os.environ.get("USERPROFILE") or Path.home())


def cs2_dir() -> Path:
    return _home() / "AppData" / "LocalLow" / "Colossal Order" / "Cities Skylines II"


def locations_path() -> Path:
    return cs2_dir() / "ModsData" / MOD_FOLDER / "locations.json"


def _known_documents() -> Path | None:
    """Ask Windows for the Documents known folder (FOLDERID_Documents). This follows
    OneDrive and "Move folder" changes, which %USERPROFILE%\\Documents does not."""
    import ctypes
    import uuid
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

    u = uuid.UUID("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}")   # FOLDERID_Documents
    guid = GUID(u.fields[0], u.fields[1], u.fields[2],
                (ctypes.c_ubyte * 8).from_buffer_copy(u.bytes[8:]))
    out = ctypes.c_wchar_p()
    shell32, ole32 = ctypes.windll.shell32, ctypes.windll.ole32
    try:
        if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) == 0 and out.value:
            return Path(out.value)
    finally:
        ole32.CoTaskMemFree(out)
    return None


def documents_dir() -> Path:
    """The user's real Documents folder, as Windows reports it (it may be moved,
    e.g. into OneDrive). Same lookup as the Video Thumbnail Overlay mod."""
    if os.name == "nt":
        try:
            found = _known_documents()
            if found:
                return found
        except Exception:
            pass
        try:   # older API, same answer on current Windows
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:  # CSIDL_PERSONAL
                return Path(buf.value)
        except Exception:
            pass
    return _home() / "Documents"


def default_data_dir() -> Path:
    return documents_dir() / MOD_FOLDER


def game_installed() -> bool:
    """True when the CS2 user folder exists, so a locations file has somewhere to live."""
    return cs2_dir().is_dir()


TOO_NEW_MESSAGE = ("The shared folder settings (locations.json) were saved by a newer version of "
                   "Video Thumbnail Overlay or ModShot. ModShot will use its own folder settings and "
                   "won't change that file. Update ModShot to share folders again.")


class LocationsTooNew(Exception):
    """locations.json has a higher format_version than this ModShot understands."""


def _version(data: dict) -> int:
    try:
        return int(data.get("format_version", 1))
    except (TypeError, ValueError):
        return FORMAT_VERSION + 1   # unreadable version: treat as newer and leave it alone


def locations_status(path: Path | None = None) -> tuple[str, dict | None]:
    """("ok", data), ("missing", None), ("broken", None) or ("too_new", None)."""
    path = path or locations_path()
    if not path.exists():
        return "missing", None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return "broken", None
    if not isinstance(data, dict):
        return "broken", None
    if _version(data) > FORMAT_VERSION:
        return "too_new", None
    return "ok", data


def read_locations(path: Path | None = None) -> dict | None:
    """The locations file as a dict, or None if it's missing, broken or too new."""
    return locations_status(path)[1]


def write_locations(screenshots_dir: str | None = None, data_dir: str | None = None,
                    path: Path | None = None) -> dict:
    """Change one or both paths. Re-reads the file first so the other app's change
    to the other field is kept, then writes safely (.tmp, then rename)."""
    path = path or locations_path()
    status, data = locations_status(path)
    if status == "too_new":
        raise LocationsTooNew(TOO_NEW_MESSAGE)   # never overwrite a newer file
    data = data or {}
    data["format_version"] = FORMAT_VERSION
    if screenshots_dir is not None:
        data["screenshots_dir"] = str(screenshots_dir)
    if data_dir is not None:
        data["data_dir"] = str(data_dir)
    data["updated_by"] = f"{APP_NAME} {VERSION}"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return data


IMAGES = "Images"
OLD_IMAGES = "Logos"      # name used in early drafts of the shared spec


def migrate_images_dir(data_dir: str | Path) -> None:
    """Rename an old Logos\ folder to Images\ (only if there's no Images\ yet)."""
    old, new = Path(data_dir) / OLD_IMAGES, Path(data_dir) / IMAGES
    if old.is_dir() and not new.exists():
        try:
            old.rename(new)
        except OSError:
            pass   # in use or read-only: both folders are still read


def ensure_data_dirs(data_dir: str | Path) -> None:
    migrate_images_dir(data_dir)
    for sub in ("Presets", IMAGES):
        (Path(data_dir) / sub).mkdir(parents=True, exist_ok=True)


def logos_dir(data_dir: str | Path) -> Path:
    """The shared Images folder (logos and other graphics)."""
    return Path(data_dir) / IMAGES


def presets_dir(data_dir: str | Path) -> Path:
    return Path(data_dir) / "Presets"


def list_shared_logos(data_dir: str | Path | None) -> list[Path]:
    """Images in the shared folder. Reads Images\ first, then an old Logos\ folder
    if one is still there; a file name found in both counts once."""
    if not data_dir:
        return []
    seen: dict[str, Path] = {}
    for folder in (Path(data_dir) / IMAGES, Path(data_dir) / OLD_IMAGES):
        if not folder.is_dir():
            continue
        for p in folder.iterdir():
            if p.suffix.lower() in LOGO_EXTS and p.is_file():
                seen.setdefault(p.name.lower(), p)
    return sorted(seen.values(), key=lambda p: p.name.lower())
