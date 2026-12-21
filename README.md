# ModShot

**Thumbnails, preview images and YouTube thumbnails for Cities: Skylines II creators.**

ModShot is a free Windows app that turns your in-game screenshots into finished images: the Paradox Mods thumbnail and preview images for your mods, and thumbnails for your YouTube videos. It works on its own, and works best with the **Photo Mode Overlay** mod, which frames shots in the game and shares its folders, styles and images with ModShot.

## What it does

- **One editor per mod.** New Mod (Map or Asset) makes the 1:1 Paradox Mods thumbnail and up to 10 16:9 images together: the Preview Image and Screenshots for a map, Screenshots for an asset. Each image is Branded, Caption or Plain.
- **Your brand kit.** Your logo, body font, caption style and usual colours, set once. Each mod has its own title font and an optional palette (50 Color Hunt palettes, or paste a link).
- **Styles.** Clean, Banner, Framed and Label to start from; adjust anything and save your own, shared with Photo Mode Overlay.
- **Text, images and shapes.** Any Windows font, outline, shadow, banners, letter spacing, a colour for each line. Your logo and other images. Arrows, circle, underline and map pin. Drag, resize and rotate on the canvas, with guides, margins and snapping.
- **The picture.** Crop by dragging and scrolling. Picture boost, brightness, contrast, saturation and a spotlight that darkens the edges around your subject.
- **YouTube thumbnails.** A tab of their own: one picture, or two side by side, strips or a 2 × 2 grid, with the video's length shown where YouTube puts it. Export at the original size, 1080p, 1440p or 2160p.
- **Line up split shots in the game.** For a split YouTube thumbnail, ModShot writes a reference image that Photo Mode Overlay shows over the game, so you can frame the next shot through the gap. Back in ModShot, the new shot drops into place. Needs Photo Mode Overlay 2.1.0 or later.
- **See it at real size.** The thumbnail as big as it appears on Paradox Mods and YouTube, where the PDX badge and loading screen cover it, and checks before export (text under the badge, cut off, too small to read, over the size limit).
- **Library.** Your Screenshots folder sorted by format (Thumb, Preview, YouTube, Other, Imports, Exports, Used), with import, back up and Move to Recycle Bin.
- **No save dialogs.** Files are named for you: `Thumbnail_<Name>.png`, `Preview_<Name>.jpg` and `Screenshot_<Name>_01.jpg` onward in the Screenshots folder, `YouTube_<Name>.png` in your YouTube folder. Exporting again sends the old files to the Recycle Bin.
- **Autosave and undo** for everything. Light and dark mode. A short tour on first start.
- **Back up / Restore** your styles, images and settings as one file.

ModShot never deletes a file: anything it replaces or removes goes to the Windows Recycle Bin, and it asks first.

## Install

1. Download `ModShot-Setup-2.0.0.exe` from [Releases](https://github.com/poplarponderosa-code/ModShot/releases/latest).
2. Run it. No admin rights are needed.

The installer isn't code-signed, so Windows may say "Windows protected your PC". Click **More info → Run anyway**.

ModShot 2.0 starts fresh: styles and settings from 1.x don't carry over.

## Run from source

Requires Python 3.11 or newer on Windows.

```bat
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m modshot
```

## Build the installer

```bat
build.bat
```

This runs the tests, builds `dist\ModShot\ModShot.exe` with PyInstaller and, if [Inno Setup 6](https://jrsoftware.org/isinfo.php) is installed, `installer\Output\ModShot-Setup-<version>.exe`.

## Update check

ModShot checks this repository's [latest release](https://github.com/poplarponderosa-code/ModShot/releases/latest) at most once a day and shows a banner with a link; it never downloads anything itself. The repository is set in `modshot/core/updates.py` (`GITHUB_REPO`; empty turns the check off). Release tags are `v` + the version, e.g. `v2.0.0`.

## Where things are stored

| What | Where |
| --- | --- |
| Settings, mods and YouTube thumbnails | `%APPDATA%\ModShot` |
| Shared folder locations (with Photo Mode Overlay) | `%USERPROFILE%\AppData\LocalLow\Colossal Order\Cities Skylines II\ModsData\Photo Mode Overlay\locations.json` |
| Shared styles and images (default) | `Documents\Photo Mode Overlay` |
| Thumbnail and font cache | `%LOCALAPPDATA%\ModShot\cache` |
| CS2 screenshots (default) | `%USERPROFILE%\AppData\LocalLow\Colossal Order\Cities Skylines II\Screenshots` |

The files both apps share are described in [docs/SHARED-FORMATS.md](docs/SHARED-FORMATS.md).

## Project layout

```
modshot/
  core/        no UI code: data model, renderer, fonts, shared files, export (tested)
  ui/          PySide6 interface: editors, Library, dialogs, themes
  resources/   app icon, palettes, the tour's picture
tests/         python -m pytest -q tests
docs/          the spec and the shared file formats
```

The canvas and the exported file are drawn by the same renderer (`core/render.py`), so what you see is what you get.

## Licence

MIT. See [LICENSE](LICENSE).

Cities: Skylines II is a trademark of Paradox Interactive. ModShot is a fan-made tool and is not affiliated with Paradox Interactive or Colossal Order.
