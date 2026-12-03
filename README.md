# ModShot

**Thumbnail & preview maker for Cities: Skylines II creators.**

ModShot is a free Windows app that turns your in-game screenshots into polished thumbnails for Paradox Mods. Pick a screenshot, crop it to a square, add your logo and other images, text, banners and a border, then export a 1024 × 1024 JPG under 2 MB in one click.

> Version 1.8 includes all four tabs: **PDX Thumbnail**, **PDX Preview**, **YouTube** (with the Video Thumbnail Overlay mod) and **Screenshot Manager**.

## Features

- **Finds your screenshots.** Opens the newest CS2 screenshot on startup. You can browse in list or gallery view, sorted by date or name. Your own exports are hidden by default.
- **Square crop.** Drag to move the image and scroll to zoom. The frame is always fully covered.
- **Images.** Save your logos and other graphics once, then place them with a 9-point grid or by dragging. Each image gets an optional outline (white by default) and its own size. Add as many as you like, such as a partner or region-pack logo.
- **Text.** Use any font installed on Windows, with live previews. Several lines per layer, left/center/right alignment, line spacing and rotation (5° snapping, Shift for free). Set size and colour, drag the text into place and snap it to the center. Add extra lines for a subtitle or credit. Optional outline, drop shadow and a banner you can resize. Banners that touch can join into one shape.
- **Border.** An optional frame with any thickness, colour and inset, with square or rounded corners.
- **Paradox-ready export.** 1024 × 1024 JPG at the highest quality that fits under 2 MB. You can also choose PNG, any resolution or any quality for social media, and you'll get a warning if the file is over 2 MB.
- **Consistent branding.** Your image placement, text effects and border carry over to the next thumbnail. Save named **style profiles** (images, text lines, fonts, effects, border) for each set or brand and switch in one click. A profile can have its own export folder.
- **Layer order and rotation.** Put any image or text in front of or behind the others, and rotate images too.
- **Works with Video Thumbnail Overlay.** Shares the screenshots folder and a data folder (Presets, Images) with the companion CS2 mod through a small locations file. Shared images appear in ModShot's image list. Example locations, layout and preset files are in `tests/fixtures`.
- **Preview packs.** Pick several screenshots, set their order, crop each to 16:9, choose images and title per picture, add captions, and export them all as `Preview_<Name>_1`, `_2`… (1920 × 1080 PNG by default). Numbering continues after existing files unless you choose to replace the set.
- **YouTube thumbnails.** Captures from the Video Thumbnail Overlay mod show up live. Open one to place its layout with real Windows fonts, adjust it with thirds, safe-margin and timestamp guides, save the layout or a preset, and export `YouTube_<Name>` at the original size or up to 2160p.
- **Screenshots folder manager.** See every file with storage totals, filter and sort, back up (copy or move, never overwriting) and clean up. Mod captures are grouped and orphans flagged. Deleting only moves files to the Recycle Bin, after a clear confirmation.
- **Undo, redo and Delete.** Ctrl+Z / Ctrl+Y in every editing tab; select a text box or image and press Delete to remove it.
- **Move to another PC.** Export your profiles, images and preferences to one .zip and import them elsewhere.
- **Circle crop.** When adding an image, crop it to a transparent circle right in the app.
- **Tidy file names.** Files save as `Thumbnail_<Name>.jpg`, then `_2`, `_3`… so nothing is overwritten unless you choose to replace it.
- Light and dark mode, or follow your Windows setting.

## Install

Download `ModShot-Setup-x.y.z.exe` from [Releases](https://github.com/poplarponderosa-code/ModShot/releases) and run it. No admin rights are needed.

The installer isn't code-signed, so Windows may say "Windows protected your PC". Click **More info → Run anyway**.

## Run from source

Requires Python 3.11 or newer on Windows.

```bat
run.bat
```

The first run creates a virtual environment and installs PySide6 and Pillow. You can also do it by hand:

```bat
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m modshot
```

## Update check

ModShot checks this repository's [latest release](https://github.com/poplarponderosa-code/ModShot/releases) at most once a day and only shows a banner with a link to it; it never downloads anything itself. The repository is set in `modshot/core/updates.py` (`GITHUB_REPO`; empty turns the check off). Release tags must be `v` + the version, e.g. `v1.9.0`.

## Build the installer

```bat
build.bat
```

This runs the tests, builds `dist\ModShot\ModShot.exe` with PyInstaller, and if [Inno Setup 6](https://jrsoftware.org/isinfo.php) is installed, creates `installer\Output\ModShot-Setup-1.7.0.exe`.

## Where things are stored

| What | Where |
| --- | --- |
| Settings, saved images | `%APPDATA%\ModShot` |
| Shared folder locations (with the mod) | `%USERPROFILE%\AppData\LocalLow\Colossal Order\Cities Skylines II\ModsData\Video Thumbnail Overlay\locations.json` |
| Shared presets and images (default) | `Documents\Video Thumbnail Overlay` |
| Gallery and font cache | `%LOCALAPPDATA%\ModShot\cache` |
| CS2 screenshots (default) | `%USERPROFILE%\AppData\LocalLow\Colossal Order\Cities Skylines II\Screenshots` |

## Project layout

```
modshot/
  core/        no UI code: data model, renderer, fonts, file rules, export (tested)
  ui/          PySide6 interface: main window, steps, preview, dialogs, themes
  resources/   app icon
tests/         python -m unittest discover tests
```

The preview and the exported file are drawn by the same renderer (`core/render.py`), so what you see is what you get.

## Licence

MIT. See [LICENSE](LICENSE).

Cities: Skylines II is a trademark of Paradox Interactive. ModShot is a fan-made tool and is not affiliated with Paradox Interactive or Colossal Order.
