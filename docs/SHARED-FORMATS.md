# Photo Mode Overlay + ModShot: shared file formats

Nov 30, 2026 · @James

## Overview

Photo Mode Overlay (the CS2 mod, formerly Video Thumbnail Overlay) and ModShot (the Windows app) share four kinds of file: one locations file, capture files in the screenshots folder, preset files and images (logos and other graphics). This page is the contract both apps follow. Current format version: **2**.

## Format version 2 (Photo Mode Overlay 2.0 and ModShot 2.0)

Video Thumbnail Overlay is now **Photo Mode Overlay** (PMO). It frames shots for three formats: PDX Mods thumbnails, PDX Mods preview images and YouTube thumbnails. Both apps use these rules from their 2.0 releases, which come out together. The Capture files section further down describes format 1 (YTShot\_ shots from Video Thumbnail Overlay 0.x), which both apps still read.

**Folders**

- `locations.json` moves to `ModsData\Photo Mode Overlay\locations.json`. The default data folder becomes `Documents\Photo Mode Overlay\`, holding `Presets\` and `Images\`.
- **ModShot** looks in `ModsData\Photo Mode Overlay\`. If it doesn't exist, ModShot creates it. Neither app looks for or moves the old Video Thumbnail Overlay folders.

**Names (both apps)**

- Every new capture, from PMO or from ModShot ("Send to YouTube", "New shot from a screenshot"), is named `Shot_<Format>_<Name>_<YYYY-MM-DD>_<HHMMSS>`. Format is `Thumb`, `Preview` or `YouTube`. Example: `Shot_Thumb_Riverbend_2026-12-03_143205.png`.
- `<Name>` is the optional Name field, with characters Windows doesn't allow removed. Left blank, it's dropped: `Shot_Thumb_2026-12-03_143205.png`.
- **Reading a name back:** the format is the part after `Shot_`; the date and time are always the last two parts before any suffix; everything between is the name, so names with underscores still work.
- The date and time are local time when the shot was taken. A file counts as a shot only if its whole name matches this pattern; any other file starting with Shot\_ is an ordinary image. If a name is still taken, add `_2`, `_3`. Prefix checks are case-insensitive. Dates still come from the file system.
- `created_by` in the layout records which app made the shot. The neutral `Shot_` prefix avoids ModShot's `Thumbnail_` and `Preview_` and Screenshot\_ export prefixes.
- `YTShot_<Name>_<n>` and `capture_numbers.json` are retired for new captures. Both apps keep reading existing `YTShot_` shots as format-1 layouts.

**Files for each capture**

| File | Example | Required |
| --- | --- | --- |
| Clean shot: the full 16:9 frame, no overlays | `Shot_Thumb_Riverbend_2026-12-03_143205.png` | Yes |
| Layout | `Shot_Thumb_Riverbend_2026-12-03_143205.json` | When layout files are on in PMO (always when ModShot makes the shot) |
| Rough preview: cropped to the format, overlays drawn | `Shot_Thumb_Riverbend_2026-12-03_143205_preview.jpg` | No (on by default) |
| Cropped copy: clean, cropped to the format | `Shot_Thumb_Riverbend_2026-12-03_143205_crop.png` | No (off by default) |

- The clean shot is always the full 16:9 frame, even for Thumb. The crop lives in the layout file, so ModShot can move it later and one shot can serve as both a thumbnail and a preview.
- The layout file is saved when the player has turned on layout files in PMO ("Save layout files (for ModShot)", off by default; the first launch asks "Do you use ModShot?" and turns it on). A Shot\_ PNG with no .json is a normal, complete shot: its format and name come from the file name, it has no layers, and its crop is the default for the format (centred 1:1 for Thumb, the full frame for Preview and YouTube). When ModShot saves edits to such a shot, it writes the .json. If an app sees a PNG before its .json, it picks the layout up on its next rescan.
- Every file is written as `<file>.tmp` and then renamed. The `.json` is written last.
- Grouping removes the extension and a trailing `_preview` or `_crop`. `_final.png` from 0.3.0 is retired.

**Layout file, `format_version` 2**

- `format`: `"thumb"`, `"preview"` or `"youtube"`.
- `crop`: `{ "x", "y", "w", "h" }`, fractions of the clean frame. A centred Thumb on a 16:9 frame is `{ "x": 0.21875, "y": 0, "w": 0.5625, "h": 1 }`; Preview and YouTube are `{ "x": 0, "y": 0, "w": 1, "h": 1 }`.
- **Layers are relative to the crop**, not the full frame: `x` and `y` are fractions of the crop's width and height, and lengths (text size, outlines, shadows) are fractions of the crop's height. An image layer's width stays a fraction of the crop's width, as in format 1. If the crop moves in ModShot, the text and logo move with it and stay inside the image. For Thumb the crop's height equals the frame's, so sizes match.
- `overlays` replaces `guides`: `{ "guides": "thirds", "margins": true, "margin_pct": 5, "crop_tint": true, "crop_tint_opacity": 0.6, "logo_text": true, "timestamp_zone": true, "pdx_badge": true, "loading_screen": false }`. Rows that don't apply to the format are left out. Readers ignore overlay keys they don't know (and keep them on re-save). `pdx_badge` (Thumb only, on by default): the round PDX Mods badge in the game's Select Map grid, bottom-right corner, 20% of the crop's width by 20% of its height. `loading_screen` (Preview only, off by default; for maps): the map loading screen, where the preview fills the screen heavily blurred. Its zones, as fractions of the crop: game logo, "LOADING…" and spinner at x 41–59%, y 9–80%; tip box at x 30–70%, y 82–96% (sized for a long tip). Both apps draw these zones at exactly these sizes, like the timestamp zone. Readers still accept a format-1 `guides` object.
- **Guides (`overlays.guides`), confirmed from PMO's code:**
  - A string: `"thirds"`, `"centre"` (British spelling), `"golden"`, `"diagonals"` or `"none"`. Guides off is written as `"none"`; the key is always present, never `false`, `null` or left out. Readers treat any other value as `"thirds"`.
  - Lines are drawn inside the crop, positions as fractions of the crop's width (x) and height (y). Each line is centred on its position and spans the crop's full height (vertical) or width (horizontal). `thirds`: x 1/3, 2/3; y 1/3, 2/3. `centre`: x 0.5; y 0.5. `golden`: x 0.382, 0.618; y 0.382, 0.618. `diagonals`: the crop's two corner-to-corner lines (in Thumb, the square's corners).
  - Style, the same for every format: solid white `rgba(255,255,255,0.75)`, 2 screen px thick at 100% UI scale, not scaled with the image.
  - Margins (`margins`, `margin_pct` 0–25, default 5): solid 2 px green `rgba(123,216,143,0.9)` lines inset `margin_pct`% of the crop's width and height, drawn just inside the inset edge.
  - Drawing order inside the crop: layers, then zones (timestamp, PDX badge, loading screen), then guides and margins on top. Guides and margins never appear in any saved image, including the rough preview.
  - Default for every format: `"thirds"`. PMO keeps one guide setting for all three formats.
  - Reading a format-1 `guides` object (ModShot only; PMO never reads one back and doesn't carry it into format-2 files): `thirds: true` → `"thirds"`, else `centre: true` → `"centre"`, else `"none"`; `safe_margin`/`safe_margin_pct` → `margins`/`margin_pct`; `timestamp_zone` → `timestamp_zone`.
- `map_name` keeps its key and holds the Name field (it may be `""`). Text layers with `follow_name` show it.
- **ModShot-only text layer fields** (format 2; PMO ignores them and keeps them on re-save, like `banner`):
  - `letter_spacing`: extra space between letters as a fraction of the text size; default `0`.
  - `all_caps`: `true` shows the text in capitals without changing `text`; default `false`.
  - `banner` gains `"per_line": true|false` (one box per line, stacked with no gap; default `false`) and `"pad_x"`, `"pad_y"` (padding as fractions of the text size; defaults keep the current look).
  - PMO's preview in the game may look slightly narrower or in lower case when these are set; that's expected.
- An app that sees `format_version` 2 and only knows 1 shows "update needed" and leaves the file alone.

**Presets and backup**

- PMO keeps its own presets in `Presets\`, as now. A preset holds logo and text choices and may record a `format`.
- Back up / Restore packs `Presets\`, `Images\` and the settings into one file: `PMO_Backup_<YYYY-MM-DD>.zip`, or one combined `.json` if the game can't write zip files. Each app backs up only its own settings; either app can restore the shared Presets\\ and Images\\. Photo Mode Overlay 2.0 and ModShot 2.0 are released together, so no ModShot 1.9 update is needed for format version 2.

**Reference image (ModShot writes it, Photo Mode Overlay shows it)**

For lining up the next shot of a split YouTube thumbnail in the game.

- **File:** `<data_dir>\Reference\reference.png`. There is only ever one, however many slots the split has (up to 5): it shows every slot filled so far and opens the one being shot. A new one replaces it. ModShot creates the folder.
- **Picture:** PNG with transparency, 16:9 (to the nearest pixel), 20 MB or less. It covers the whole saved 16:9 frame.
- **Size:** the game’s resolution, cropped to 16:9, the same as PMO’s clean shots (3440 × 1440 in the game gives 2560 × 1440). ModShot takes it from the newest `Shot_` clean shot in the Screenshots folder, or uses 2560 × 1440 if there is none. If the file would be over 20 MB, ModShot makes it smaller. PMO always scales it to fill the 16:9 frame, so a different size (for example after changing the game’s resolution) still lines up.
- **What’s in it:** the filled slots as they’ll look in the thumbnail, with the dividing lines, text and images. The slot being shot is fully transparent, including any text or images over it. Any other empty slots are solid dark grey, so it’s clear which one to frame.
- **Writing:** `.tmp`, then rename, like every other shared file. Only ModShot writes it. Neither app deletes it. If the file is missing for a moment while it’s being replaced, PMO keeps showing the last picture.
- **Not an image layer:** it isn’t listed under + Image, isn’t recorded in layout files or presets, and isn’t in backups.
- **In PMO:** a **Reference image** row under Overlays, YouTube format only, off at the start of every session (so a finished split never reappears by itself), with an opacity slider (10–100%, default 70%) that is remembered. The image fills the centred 16:9 frame, under the text and images layers, zones and guides. Usual image checks apply (really a PNG, 20 MB or less). With no file, the row is disabled. PMO reads the file again when the panel refreshes, when the row is switched on, and when the file’s date changes while the row is on, so the next slot’s picture appears without leaving the game. PMO checks about once a second, and keeps showing the last picture until the new one has loaded.
- **Never in a saved picture:** it’s hidden for the clean shot, rough preview, cropped copy and YouTube preview card.
- **The capture** is a normal `Shot_YouTube_…` shot: the full 16:9 frame. Names and the layout file don’t change, and no `format_version` changes.

**Rules for every JSON file**

1. UTF-8 without a byte-order mark, readable by any standard JSON parser.
2. Every file has `format_version` (a whole number: 2 for layouts made under format version 2; 1 for locations.json, presets and older layouts). A reader that sees a higher version than it knows shows a short message and leaves the file alone.
3. **Write safely:** write to `<name>.tmp` in the same folder, then rename it over the real file. Never write the real file directly.
4. **Keep unknown fields:** when an app re-saves a file, it keeps fields it doesn't understand, at the file level and inside each layer. This lets either app add features without breaking the other.
5. Readers are forgiving: a missing optional field uses its default; a broken file is skipped with a warning, never a crash.
6. Colours are `#RRGGBB` strings. Paths are absolute Windows paths. File names inside layouts are plain names with no folder.
7. Neither app writes the creator's name or handle into any file.

## Locations file

Both apps find each other's folders through one small file at:

`%USERPROFILE%\AppData\LocalLow\Colossal Order\Cities Skylines II\ModsData\Video Thumbnail Overlay\locations.json`

This was the format-1 location. From format version 2 the file is at `ModsData\Photo Mode Overlay\locations.json`.

| Field | Type | Meaning |
| --- | --- | --- |
| `format_version` | number | `1` |
| `screenshots_dir` | string | Where the mod saves captures and ModShot looks for screenshots |
| `data_dir` | string | Holds `Presets\` and `Images\`. Default `%USERPROFILE%\Documents\Video Thumbnail Overlay` |
| `updated_by` | string | App and version that last saved it, e.g. `"ModShot 1.3.0"` |

- **Who creates it:** whichever app runs first and finds no file asks for both folders (defaults: the CS2 screenshots folder and the Documents folder above), creates `Presets\` and `Images\` in the data folder, and writes the file.
- **Changes:** either app can change either path in its Settings. Before saving, it reads the file again and changes only the field the user edited, then writes safely (`.tmp`, then rename).
- **Reading:** read on startup and when Settings open. If a path no longer exists, ask the user rather than silently creating it.
- ModShot's own `source_dir` setting is only a fallback when the locations file is missing. The mod never reads or writes ModShot's `settings.json`.
- **Documents folder:** `%USERPROFILE%\Documents` is shorthand only. Both apps ask Windows for the user's Documents folder (its known-folder path), because Windows or OneDrive may have moved it.

## Capture files (format 1: YTShot\_ shots)

Each capture from the mod is up to four files in the screenshots folder, sharing one base name: `YTShot_<Map name>_<n>`.

| File | Example | Required |
| --- | --- | --- |
| Clean shot (PNG, no overlay) | `YTShot_Riverbend_3.png` | Yes |
| Rough preview (JPG, overlay drawn, max 1920×1080) | `YTShot_Riverbend_3_preview.jpg` | No (can be turned off) |
| Layout | `YTShot_Riverbend_3.json` | No (Options → Save layout file for ModShot; on by default) |

**Finished image** (optional, Options → Save a finished image): `YTShot_Riverbend_3_final.png`, the shot with the text and images drawn in as they looked in the game (stand-in font). ModShot treats it as a finished export of the same shot: grouped with it like `_preview.jpg`, hidden by "Hide exports", never opened as a shot to edit.

- **Name:** remove the characters Windows doesn't allow (`< > : " / \ | ? *`), keep spaces. `n` starts at 1 and continues after the highest number already used for that map name; nothing is overwritten.
- **Numbers are never reused:** the mod keeps the highest number used for each map name in `ModsData\Video Thumbnail Overlay\capture_numbers.json`, so deleting `YTShot_Riverbend_3` doesn't let a new capture take number 3 again. If that file is missing, it starts from the highest number found in the screenshots folder.
- **`capture_numbers.json` format (used by both apps; the mod from 0.3.0):** `{"format_version": 1, "maps": {"Riverbend": 6}}`, the highest number used per map name, compared without case. ModShot's "Send to YouTube" (Screenshot Manager) now makes captures too: it picks max(highest in the folder, this record) + 1, writes the `.png`, then the `.json` layout last, then raises the record. Writes re-read the file, keep other maps and unknown fields, and use .tmp then rename. A file with a higher `format_version` is read but never written.
- **Image:** the game's resolution, cropped to the centred 16:9 frame. No guides or mod panels in any saved image.
- **Write order:** clean PNG, then finished image and rough preview (if on), then the layout `.json` **last** (if on). Every file is written as `<file>.tmp` (for example `YTShot_Riverbend_3.png.tmp`) and then renamed.
- **Complete capture:** the rename marks a file as complete, so any `YTShot_*.png` an app sees is whole. The `.json` is optional: a `YTShot_<Name>_<n>.png` without one is a shot with no layers. If an app sees the PNG before its `.json`, it picks the layout up on its next rescan.
- **Grouping:** files belong together when their names match after removing the extension and a trailing `_preview` or `_final`. This works even when the map name contains underscores.
- **The game's own picture:** the mod captures by pressing photo mode's take-picture button, then crops that file to 16:9 and saves it as the clean shot. Unless "Keep the game's own copy" is on, it then deletes the game's file **and** its matching `<name>.png.cid`, so nothing is left behind.
- **Dates:** taken from the file system, never from the name. Prefix checks are case-insensitive.

## Layout file

A layout describes everything drawn over one clean shot. Everything is relative to the image, so a layout looks the same at any resolution.

| Field | Type | Meaning |
| --- | --- | --- |
| `format_version` | number | `1` |
| `created_by` | string | e.g. `"Video Thumbnail Overlay 0.1.0"` or `"ModShot 1.5.0"` (last app to save) |
| `map_name` | string | Used for the `YouTube_<Name>` export name |
| `image` | object or `null` | `{ "file": "YTShot_Riverbend_3.png", "width": 2560, "height": 1440 }`. `null` in presets |
| `preset` | string | Name of the preset this started from, or `""` |
| `guides` | object | Which guides were on (below) |
| `layers` | array | Text and image layers, **back to front** |

**Guides**

| Field | Type | Default |
| --- | --- | --- |
| `thirds` | boolean | `true` |
| `centre` | boolean | `false` |
| `safe_margin` | boolean | `false` |
| `safe_margin_pct` | number | `5` (percent of width and height, each side) |
| `timestamp_zone` | boolean | `false` (YouTube's duration badge, bottom-right) |

**Timestamp zone size:** the bottom-right corner, 12% of the image width by 12% of the image height (sized to cover YouTube's duration badge on phones as well as desktop). Both apps draw it at exactly this size so it matches in the game and in ModShot.

**Coordinates and units**

- **Position** `x`, `y`: the layer's anchor point as a fraction of image width and height. `0, 0` is the top-left corner, `1, 1` the bottom-right.
- **Lengths** (text size, outline widths, shadow offset and blur): a fraction of the image **height**. Example: `0.1` on a 1440 px shot is 144 px.
- **Image layer `width`**: a fraction of the image **width**. Height follows from the logo's aspect ratio.
- **Rotation**: degrees, **clockwise is positive**, around the anchor point. Editors snap to 5° steps (Shift = free); any value is valid in the file. Range −180 to 180.
- **Text size** is the font's em size (the size you'd type in a font menu), not the height of capital letters.

## Layers

Every layer has `type` (`"text"` or `"image"`), an optional `id` (any short string, kept as-is) and `visible` (default `true`).

**Text layer**

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `text` | string | `""` | Use `\n` for line breaks |
| `follow_name` | boolean | `false` | Text is the map name; refilled when the name changes |
| `font_family` | string | `"Arial Black"` | Real Windows family name, e.g. `"Segoe UI"`, `"Bebas Neue"` |
| `font_style` | string | `"Regular"` | e.g. `"Bold"`, `"Semibold"`, `"Bold Italic"`, `"Black"` |
| `size` | number | `0.12` | Em size, fraction of image height |
| `color` | string | `"#FFFFFF"` | Fill colour |
| `align` | string | `"center"` | `"left"`, `"center"` or `"right"` |
| `line_spacing` | number | `1.0` | Line height multiplier; `1.0` is the font's normal spacing |
| `x`, `y` | number | `0.5`, `0.5` | Anchor point (see below) |
| `rotation` | number | `0` | Degrees, clockwise |
| `outline` | object | off | `{ "enabled", "color", "width" }`, width a fraction of height |
| `shadow` | object | off | `{ "enabled", "color", "opacity" (0–1), "offset_x", "offset_y", "blur" }`, lengths a fraction of height |
| `banner` | object | off | Optional, ModShot only: `{ "enabled", "color", "opacity", "height", "width" }`. The mod may ignore it but must keep it |

**Text anchor rule:** the anchor's horizontal position is the alignment edge of the text block: its left edge for `left`, its centre for `center`, its right edge for `right`. Vertically it's the middle of the whole block (from the top of the first line to the bottom of the last). If the real Windows font is wider or narrower than the mod's stand-in font, the text grows or shrinks away from that point instead of drifting.

**Fonts:** the mod draws a stand-in font in the game but records the real Windows family and style. ModShot matches the exact family and style; if it isn't installed it uses the family's regular style, then **Arial Black**, and shows a warning naming the missing font.

**Image layer**

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `file` | string | required | Image file name in the shared `Images\` folder |
| `x`, `y` | number | `0.5`, `0.5` | Centre of the logo |
| `width` | number | `0.15` | Fraction of image width; keeps the logo's aspect ratio |
| `rotation` | number | `0` | Degrees, clockwise, around the centre |
| `outline` | object | off | `{ "enabled", "color", "width" }`, width a fraction of height, traced around the logo's visible shape |

A missing image file shows a placeholder box with the file name; the layout still loads.

## Presets and images

**Presets** live in `<data_dir>\Presets\`, one file per preset.

- Same format as a layout, with `"image": null` and `map_name` set to `""`. The `preset` field holds the preset's own name.
- File name: the preset name with Windows-illegal characters removed, plus `.json`. Example: `Bold yellow title.json`.
- Text layers that should show the map name use `"follow_name": true` and an empty `text`. Fixed text (for example `"Netherlands Region Packs"`) is stored as normal text.
- Both apps create, edit and use presets. Because each preset is its own file and every write goes through `.tmp` then rename, the two apps never half-overwrite each other.

**Images** live in `<data_dir>\Images\`.

Images are logos or any other graphic placed on a thumbnail (the folder was called `Logos\` in early drafts). An app that finds `<data_dir>\Logos\` and no `Images\` renames it to `Images\`; if both exist, it reads both, `Images\` first.

- Both apps accept only PNG, JPG or WebP files of 20 MB or less whose contents are checked to really be an image; anything else is skipped with a warning (in a layout it shows the missing-image placeholder). PNG with transparency recommended. At least 512 px wide keeps them sharp.
- Layouts and presets refer to images by **file name only**, so renaming an image file breaks the link (it then shows the missing-image placeholder).
- Outlines are a layer setting, never baked into the image file.
- Both apps have an **Open images folder** button (opens File Explorer) and a **Refresh** button.

## Examples

These are the exact files ModShot's tests read, so the mod can use them to check its own output.

**`locations.json`**

```json
{
  "format_version": 1,
  "screenshots_dir": "C:\\Users\\Example\\AppData\\LocalLow\\Colossal Order\\Cities Skylines II\\Screenshots",
  "data_dir": "C:\\Users\\Example\\Documents\\Video Thumbnail Overlay",
  "updated_by": "Video Thumbnail Overlay 0.1.0"
}
```

**`YTShot_Riverbend_3.json`**: a rotated, outlined title that follows the map name, a two-line subtitle and a logo.

```json
{
  "format_version": 1,
  "created_by": "Video Thumbnail Overlay 0.1.0",
  "map_name": "Riverbend",
  "image": { "file": "YTShot_Riverbend_3.png", "width": 2560, "height": 1440 },
  "preset": "Bold title left",
  "guides": { "thirds": true, "centre": false, "safe_margin": true, "safe_margin_pct": 5, "timestamp_zone": true },
  "layers": [
    {
      "type": "text",
      "id": "title",
      "text": "Riverbend",
      "follow_name": true,
      "font_family": "Bebas Neue",
      "font_style": "Regular",
      "size": 0.2,
      "color": "#FFFFFF",
      "align": "left",
      "line_spacing": 1.0,
      "x": 0.06,
      "y": 0.3,
      "rotation": -5,
      "outline": { "enabled": true, "color": "#000000", "width": 0.006 },
      "shadow": { "enabled": true, "color": "#000000", "opacity": 0.6, "offset_x": 0.004, "offset_y": 0.006, "blur": 0.008 }
    },
    {
      "type": "text",
      "id": "subtitle",
      "text": "Episode 4\nThe new harbour",
      "font_family": "Segoe UI",
      "font_style": "Bold",
      "size": 0.07,
      "color": "#FFD23F",
      "align": "left",
      "line_spacing": 1.1,
      "x": 0.06,
      "y": 0.55,
      "rotation": 0,
      "outline": { "enabled": true, "color": "#000000", "width": 0.004 }
    },
    {
      "type": "image",
      "id": "logo",
      "file": "channel-logo.png",
      "x": 0.9,
      "y": 0.16,
      "width": 0.12,
      "rotation": 0,
      "outline": { "enabled": true, "color": "#FFFFFF", "width": 0.006 }
    }
  ]
}
```

**`Presets\Bold title left.json`**: the preset that layout started from. Same layers, but the title's text is empty (it follows the map name), the subtitle isn't part of it, and there's no image.

```json
{
  "format_version": 1,
  "created_by": "Video Thumbnail Overlay 0.1.0",
  "map_name": "",
  "image": null,
  "preset": "Bold title left",
  "guides": { "thirds": true, "centre": false, "safe_margin": true, "safe_margin_pct": 5, "timestamp_zone": true },
  "layers": [
    {
      "type": "text",
      "id": "title",
      "text": "",
      "follow_name": true,
      "font_family": "Bebas Neue",
      "font_style": "Regular",
      "size": 0.2,
      "color": "#FFFFFF",
      "align": "left",
      "line_spacing": 1.0,
      "x": 0.06,
      "y": 0.3,
      "rotation": -5,
      "outline": { "enabled": true, "color": "#000000", "width": 0.006 },
      "shadow": { "enabled": true, "color": "#000000", "opacity": 0.6, "offset_x": 0.004, "offset_y": 0.006, "blur": 0.008 }
    },
    {
      "type": "image",
      "id": "logo",
      "file": "channel-logo.png",
      "x": 0.9,
      "y": 0.16,
      "width": 0.12,
      "rotation": 0,
      "outline": { "enabled": true, "color": "#FFFFFF", "width": 0.006 }
    }
  ]
}
```
