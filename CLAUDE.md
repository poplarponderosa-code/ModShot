# ModShot

Windows desktop app (Python 3.11+, PySide6, Pillow) for Cities: Skylines II creators:
PDX Mods thumbnails and preview images, YouTube thumbnails, and a screenshot library.
Works with the Photo Mode Overlay mod through shared files.

## Specs

- Follow `docs/SPEC.md` (ModShot 2.0). **Build Phase 1 only** until told otherwise.
- Follow `docs/SHARED-FORMATS.md` for everything the mod also reads or writes:
  file names (`Shot_…`), folders, `locations.json`, layout files, presets, images.
  If the two docs disagree, `SHARED-FORMATS.md` wins.
- Never change a shared format on your own. If a change seems needed, stop and say so:
  it must be agreed with Photo Mode Overlay and updated in both repos.

## Rules

- No creator name or handle anywhere in the code, UI or files the app writes
  (the GitHub repo in `modshot/core/updates.py` is the only exception).
- Deleting files means the Windows Recycle Bin only, always after a confirmation.
- Write files safely: `<name>.tmp`, then rename. Keep unknown JSON fields when re-saving.
- Run `python -m pytest -q tests` before calling anything done.
