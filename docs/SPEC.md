# ModShot 2.0 — Spec

Dec 3, 2026 · @James

## Overview

ModShot 2.0 is a fresh start built around **what you're making** rather than separate tools. One editor with three modes replaces the four 1.x tabs and their duplicated controls.

- **Mod:** one project per map or asset. The PDX thumbnail and preview images are made together.
- **YouTube:** a standalone YouTube thumbnail, in its own session.
- **Library:** the game's Screenshots folder, where shots are found and opened in the right mode.

Principles:

- **Fresh start:** no migration of 1.x presets or settings.
- **The format decides:** size, file type and aspect come from what you're exporting; anything else sits under an "Advanced" fold.
- **No name or handle** in the code or UI, apart from the GitHub repo used by the update check.
- **Keeps from 1.9:** rendering, fonts and font fallback, export encoding, Recycle Bin, update check, safe file writes.

## Brand kit

**Global defaults** (set once, in first-run setup and Settings):

- Logo, with a white outline by default
- Body font
- Caption style
- Usual colours

**Per mod:**

- Name
- Title font (picked fresh for each map or asset)
- Optional palette

**Two text styles:**

- **Title style:** the map or asset name on the thumbnail, the branded preview and the YouTube image.
- **Body style:** captions and small text, in a readable standard font.

## Mod mode

Start with **New Mod** and a **Map / Asset** switch. The switch only changes defaults; assets need no special tools.

**Thumbnail:** 1:1, made in the same session as the previews.

**Previews:**

- A 16:9 filmstrip of up to 10 images in total. For a **map**, the first is the **Preview Image** (shown in the new-game menu) and the rest, up to 9, are **Screenshots** (shown only on PDX Mods). An **asset** has no Preview Image, so all of its up to 10 images are Screenshots. A "+" slot adds one and disappears at 10.
- Drag to reorder. For a map, whichever image is first becomes the Preview Image.
- Each preview is **Branded**, **Caption** or **Plain**.
  - Default: the first image is Branded (the thumbnail layout reworked for 16:9) and the rest are Plain.
  - One control applies branding to all, for creators who brand every image.
- Caption styles: a strip along the bottom, or text over the image. The style is set once per set.

**Where it appears** (maps only): two guide overlays, drawn at the exact sizes in the shared formats doc. Thumb: the PDX Mods badge zone (bottom-right, 20% × 20% of the crop), on by default. Preview, maps only: the loading screen zones (game logo at x 41–59%, y 9–80%; tip box at x 30–70%, y 82–96%) over a heavily blurred copy of the image, off by default. The preview also shows in full on the PDX Mods page, Select Map and Map Options (smallest about 684 px wide at 1080p), so those need no overlay. Assets skip the loading screen.

## YouTube mode

- Starts from the global brand kit, with no map or asset setup.
- Optional **Use title style from…** dropdown borrows a mod's name and title font.
- Export defaults carry over from 1.9: PNG (JPG optional), original capture resolution, optional 1080p / 1440p / 2160p, 16:9, and a warning when the file is too big for a desktop upload.
- Shows the timestamp zone (bottom-right, 12% × 12%), drawn like Photo Mode Overlay's: a solid red (#FF0000) rounded rectangle filling the zone, corners about 22% of its height, with "00:00" in bold white. The overlay toggle for logo and text is labelled "Text and images", as in PMO. ModShot doesn't write empty text layers to a layout file, matching PMO.

## Library

- Reads the game's Screenshots folder and sorts shots by format from their `Shot_Thumb_`, `Shot_Preview_` and `Shot_YouTube_` names (older `YTShot_` shots count as YouTube). Other screenshots show as ordinary shots, and exports show under a filter.
- An **Import** button brings in any other image (e.g. Map Thumbnail Generator output).
- Opening a shot launches the right mode with its layout applied. The crop stays adjustable, because the full 16:9 frame is always saved.
- Shots are **marked as used** after export instead of being deleted.

## Ease of use

**Top priorities:** format-driven export, real-size preview, automatic file names.

- **Format-driven export:** the format sets size, file type and aspect. Anything else is under an "Advanced" fold.
- **Style presets** (e.g. Clean, Banner, Framed) replace the separate banner and border controls. Each can be adjusted after picking.
- **Automatic file names:** `Thumbnail_<Name>.png`, `Preview_<Name>.jpg` (maps only) and `Screenshot_<Name>_01.jpg` onward in the Screenshots folder; `YouTube_<Name>.png` in the YouTube folder. **Open folder** after export. No save dialogs; exporting again replaces the file and sends the old one to the Recycle Bin.
- **Autosave everything.** No Save button.
- **Edit on the canvas:** drag the logo and text, snapping to guides and safe zones.
- **Real-size preview:** the thumbnail at the size it appears in the PDX Mods grid or YouTube search.
- **Checks before export** against each site's upload requirements.
- **First-run setup:** logo, body font, folders.
- **Onboarding:** a skippable 3–4 step tutorial using a built-in sample image, replayable from Help.

## Shared with Photo Mode Overlay

- **Same file names:** `Shot_<Format>_<Name>_<YYYY-MM-DD>_<HHMMSS>` and, when PMO saves one, a versioned layout file (`format_version` 2). From Photo Mode Overlay 2.1.0, layout files are off unless the player uses ModShot, so a shot may be the PNG alone. An older app shows "update needed" and leaves the file alone.
- **Shared folder** for presets and settings, with **Back up / Restore** as a single file.
- **Same terms** in both tools: Mod, Thumb, Preview, YouTube.
- **Either can be built first**, as long as both follow the shared formats and each works on its own.
- Kept from 1.x: `locations.json`, safe writes (.tmp then rename), unknown fields kept on re-save, Windows' Documents known folder.
- **Retired:** `capture_numbers.json`. New shots are named by date and time, so there are no capture numbers to track.
- **Presets carry a format:** Photo Mode Overlay keeps separate text and images for each format and saves one preset per format, with `format` set to `"thumb"`, `"preview"` or `"youtube"`. ModShot lists the presets that match the shot's format first. A preset without `format` works for any format. Presets ModShot saves include `format` when it's known.

## Build plan

1. **Phase 1 — Brand kit and Mod mode:** first-run setup, brand kit, New Mod, thumbnail and previews, style presets, automatic names, autosave, format-driven export.
2. **Phase 2 — Library:** reading the Screenshots folder, Import, opening shots in the right mode, marking shots as used, plus whichever Screenshot Manager tools stay.
3. **Phase 3 — YouTube mode and shared formats:** YouTube mode, "Use title style from…", `Shot_` names, layout `format_version` 2, the Photo Mode Overlay folders, shapes, spotlight and split layouts (see Phase 3 additions), Back up / Restore.
4. **Phase 4 — Polish:** real-size preview, "where it appears", export checks, onboarding.
5. **Phase 5 — Split shots in the game (later, with Photo Mode Overlay):** ModShot exports a half-finished split thumbnail as a full-size **reference image**: the filled slots as they'll look, and the empty slot transparent. Photo Mode Overlay shows that image over the game view, filling the screen, so you line up the next shot through the empty slot. The capture is saved as a normal full-frame shot, and ModShot drops it into the slot in the same place it was lined up. PMO only needs a "show a reference image" overlay with an opacity setting, hidden when capturing. Agreed with PMO: see Reference image in `docs/SHARED-FORMATS.md`. Needs Photo Mode Overlay 2.1.0 or later.

**Phase 1 details (decided)**

- **Mod projects:** one file per mod in `%APPDATA%\ModShot\Projects\`, autosaved. It holds the name, title font, palette, the thumbnail's shot, crop and layout, and the preview shots with their order and styles. The start screen lists recent mods to reopen.
- **Temporary screenshot picker:** until Library arrives in Phase 2, Mod mode picks shots from the Screenshots folder, newest first, with thumbnails. Library replaces it.
- **Style presets:** **Clean** (logo with white outline; title with outline and soft shadow), **Banner** (title on a semi-transparent band across the image, plus the logo) and **Framed** (Clean plus a thin border). Each can be adjusted after picking.
- **Start from scratch:** a button that starts a new style from a blank base (no effects) instead of a preset, which can then be saved as the user's own preset.
- **Who builds:** Claude Code, working in the ModShot repo on the `v2` branch, following `CLAUDE.md` and `docs/`.
- **Name field placeholder:** use invented names only: "e.g. Pine Harbour or Garden Benches" (not real published maps or assets).
- **Image rules (shared with PMO):** images for logos and graphics (the shared `Images\` folder, and anything added to it) must be PNG, JPG or WebP, 20 MB or less, and checked to really be an image; others are refused with a short message. This doesn't apply to screenshots.
- **Guides:** draw `overlays.guides` values as listed in the shared formats doc (thirds, centre, golden, diagonals, none, plus green margins), at the same positions and style as PMO. Any value ModShot doesn't know is treated as thirds, as PMO does.

**Phase 1 additions: label-style titles** (from a reference thumbnail: spaced capitals, each line on its own solid box)

- **Letter spacing:** a slider on text layers, 0 = normal. Saved as `letter_spacing`, a ModShot-only field PMO keeps but doesn't draw.
- **ALL CAPS:** a switch that shows the text in capitals without retyping it, so a title that follows the name still comes out in caps. Saved as `all_caps`, ModShot-only like letter spacing.
- **Banner per line:** a "Banner: whole block / each line" switch. With "each line", every line gets a box sized to that line, and the boxes stack with no gap.
- **Banner padding per side:** separate left/right and top/bottom padding.
- **Label preset:** bold sans-serif in caps, wide letter spacing, a solid box on each line with dark text, left-aligned in the top-left. Joins Clean, Banner and Framed.
- **Picture boost:** a small saturation and contrast slider for the screenshot.

**Palette (replaces Accent)**

- **Rename:** the toolbar's **Accent** becomes **Palette**. Each mod has one palette, or **No palette**. YouTube projects get one too once YouTube mode exists.
- **Choosing a palette:** a picker showing **50 built-in palettes** (Color Hunt's top 50 of 2026, four colours each, shipped in `palettes.json`), plus **Paste a Color Hunt link**: ModShot reads the four hex codes from the link itself (e.g. `colorhunt.co/palette/f9ed69f08a5db83b5e6a2c70`), with nothing downloaded.
- **What it does:** a palette's colours are offered in every colour picker. It doesn't recolour anything on its own. An optional **Apply palette** button recolours the current style: banner and label boxes and the frame border take the palette's first colour, and text on boxes switches to black or white, whichever reads better.
- **Every colour picker shows, in order:**
  1. black and white
  2. the mod's palette
  3. the brand kit's usual colours
  4. colours already used in this mod (up to about 8, newest first, no repeats)
  5. **More colours…**, which opens the full colour window
- **Tooltip:** "Palette: a set of colours for this mod, offered in every colour picker."
- **Shared format:** none. The palette is stored in the mod project file only.

**Phase 3 additions: shapes, spotlight and split layouts** (from a reference YouTube thumbnail with a curved arrow and a darkened surround)

- **Shapes:** a small built-in set (curved arrow, straight arrow, circle, underline, map pin), placed like a logo: move, resize, rotate, flip, a fill colour, and the same outline as images. No drawing tools.
- **Spotlight:** one slider with the picture settings (next to picture boost) that darkens the picture's edges around a point you drag onto the subject.
- **Left out on purpose:** outlining or cutting out a subject (e.g. an island). That needs selection and masking tools. Do it in an image editor and bring the result in with Import.
- **Shared format:** no change for now. ModShot copies a shape's image into the shared `Images\` folder the first time it's used, so PMO shows it (in its own colour) instead of a missing-image box. The fill colour and spotlight are ModShot-only fields that PMO keeps on re-save. Tell PMO only if that turns out not to be enough.
- **Split layouts (YouTube mode):** several screenshots in one thumbnail, picked from a short list rather than built by hand: **Single**, **Split in two** (straight or slanted line), **Strips** (3, 4 or 5 vertical slices) and **Grid** (2 × 2). Click a slot to pick its screenshot, drag inside it to reposition and scroll to zoom. The dividing lines share one colour and thickness. Text, images and shapes sit on top as usual. Saved as a ModShot YouTube project, like mod projects; a shot from the game is still one picture with one layout, so the shared format doesn't change.
- **Colour for each line of text** (optional, small): lets one text block use a different colour per line (e.g. white title, yellow subtitle) instead of two layers. A ModShot-only field PMO keeps on re-save.

Each phase ends with a build to try on Windows before the next starts.

## Open questions

**To decide**

- [x] **Replacing files:** exporting again replaces the same file name. The old file goes to the Recycle Bin, and a short message that fades says it was replaced and can be restored from the Recycle Bin.
- [x] **Library tools:** backup and Move to Recycle Bin stay, in one side panel. "Clean up by rule" is replaced by filters (Used, Older than 30 days, Not a shot). Library shows exports too (a filter hides them) and can back them up and recycle them.
- [x] **"Marked as used":** a small list of file names in ModShot's own settings folder. Each Library scan removes names whose screenshot is gone, so it cleans itself up. Screenshots are never changed.
- [x] **Who saves the layout:** ModShot saves your edits back into the shot's own `.json` (keeping unknown fields), so edits stay with the shot. The mod writes that file at most once, at capture (only when its layout files are on); if a shot has none, ModShot makes it when it first saves edits.
- [x] **Where exports go:** no per-mod folders. The PDX thumbnail, Preview Image and Screenshots go to the CS2 Screenshots folder as `Thumbnail_<Name>.png`, `Preview_<Name>.jpg` (maps only) and `Screenshot_<Name>_01.jpg` onward, ready to pick when publishing in the editor. YouTube thumbnails go to a folder set in Settings, as `YouTube_<Name>.png`.
- [x] **Update banner:** the 2.0 release notes say "2.0 starts fresh: presets and settings from 1.x don't carry over."
- [x] **Old files:** existing `YTShot_` shots stay readable as format-1 layouts in both apps (shared doc).
- [x] **New names and format:** new captures are `Shot_<Format>_<Name>_<YYYY-MM-DD>_<HHMMSS>` with layout `format_version` 2, from both PMO and ModShot (shared doc).
- [x] **Shared folders:** renamed to Photo Mode Overlay. ModShot looks in `ModsData\Photo Mode Overlay\` and creates it if it doesn't exist. There is no fallback to, or move from, the old Video Thumbnail Overlay folders.
- [x] **Backup:** each app backs up only its own settings; either can restore the shared Presets and Images.
- [x] **Release order:** Photo Mode Overlay 2.0 and ModShot 2.0 launch together, so there's no ModShot 1.9.1.

**To look up**

- [x] **Paradox Mods (CS2 wiki, publishing guide):** thumbnail 512×512 to 1024×1024, 1:1, JPG recommended, **2 MB max**. Up to **10 screenshots**, JPG recommended, **2 MB max each**, no set size. The page has no separate rules for maps.
- [x] **YouTube (official Help page):** recommended 3840×2160, minimum 640 wide, 16:9, JPG or PNG, **50 MB max**. Some guides still say 2 MB when uploading from a phone.
- [x] **Display sizes, for the real-size preview:** YouTube search on desktop is about 360×202, the home feed about 320×180, suggested videos about 168×94 (third-party measurements; YouTube publishes none). Paradox Mods publishes no grid size: measure it on the site and make the preview size adjustable. Measured (Dec 17, 2026): 218 × 218 in the mod list at 1920 px wide; ModShot uses that by default and lets you change it.
- [x] **File type defaults:** the PDX thumbnail exports as **PNG** by default (it scales better, and a 1024×1024 PNG usually stays under 2 MB). Previews export as **JPG** by default, with automatic quality to stay under 2 MB. Both have a PNG/JPG toggle. If a PNG would go over 2 MB, the pre-export check says so and offers JPG.

**Waiting on**

- [x] Example screenshots for "where it appears": received; now the PDX badge and loading screen overlays (shared formats doc).
- [ ] Website page (later).

**Shelved**

- Auto-grouping shots by an "active mod" set in the game. Possible later improvement: export a layered PSD (screenshot, logo and text as separate layers) that Photoshop and Affinity can open; text would come through as images, not editable type. Not planned for any phase yet.
