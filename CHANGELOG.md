# Changelog

## 2.0.0 (in progress, not released)
2.0 starts fresh: presets and settings from 1.x don't carry over.

Phase 1, brand kit and Mod mode (phase builds are for testing only and are never published as releases):
- **One editor for each mod.** New Mod (Map or Asset) makes the PDX Mods thumbnail (1:1) and up to 10 images (16:9) together. For a map, the first image is the **Preview Image** (shown in the new-game menu) and the rest are **Screenshots**; for an asset, every image is a Screenshot. Drag tiles to reorder (for a map, the first becomes the Preview Image) and add several shots at once, numbered in the order you pick them (Photo Mode Overlay's rough previews and cropped copies stay with their shot and aren't listed). The Add images window has List (name and date, sortable), Small, Medium and Large views with readable names, and says how many more images you can select. Delete takes the selected image out of the mod; Ctrl+Z brings it back. Until the thumbnail has a screenshot, its box is a + to pick one. Each image is Branded, Caption or Plain; Brand all applies branding to every one.
- **Brand kit:** your logo (white outline by default), body font, caption style and usual colours, set once in first-run setup and Settings. Each mod has its own title font and an optional palette.
- **Styles:** Clean, Banner, Framed and Label, or Custom (a blank base); adjust anything after picking and save it as a new style (shared with Photo Mode Overlay).
- **Label-style titles:** letter spacing, ALL CAPS, a banner per line, and padding per side. **Picture boost** for a little more colour and contrast, with separate Brightness, Contrast and Saturation under Advanced, and a Reset button. Text outline is off for new text and remembers the last setting you used.
- **Automatic names, no save dialogs:** Thumbnail_<Name>.png, Preview_<Name>.jpg (maps only) and Screenshot_<Name>_01.jpg onward in the Screenshots folder. Exporting again sends this mod's old files to the Recycle Bin (listed before you export), including a Preview Image left over after switching a mod from Map to Asset.
- **Autosave** and undo / redo for the whole mod. Guides like Photo Mode Overlay's (thirds, centre lines, golden ratio, diagonals) and margins, each with its own switch and choice in the bar above the canvas. Dragging text or images shows the distance in pixels to the nearest edges and snaps to the guides, the margins and equal distances (hold Alt to move freely; a tip says so once); X and Y boxes in Layers place a layer exactly.
- **Easier controls:** a click anywhere on a dropdown opens it; the mouse wheel never changes a slider, number or dropdown you scroll past; one set of line icons; tooltips on everything that needs one; a light/dark switch next to Settings.
- Uses the Photo Mode Overlay shared folders.

Phase 2, Library:
- **Library** shows the game's Screenshots folder, sorted by the format in each shot's name: Thumb, Preview, YouTube, Other (not taken with Photo Mode Overlay), Imports, Exports and Used. A shot's layout, rough preview, cropped copy and game ID file stay with it. An Older than 30 days filter, a Hide exports switch, and the same List, Small, Medium and Large views as Add images. New captures appear by themselves.
- **Use this shot** puts it in a mod: as the thumbnail or as one of the images, in a new mod or one you already have. The shot's crop, text and images come with it; they never replace a design you already have unless you switch that on, and Ctrl+Z undoes it.
- **Used marks:** exporting a mod marks its screenshots as used (you can also mark them yourself). The list is kept by ModShot; screenshots are never changed.
- **Import** copies other images (PNG, JPG or WebP) into the Screenshots folder without overwriting anything.
- **Back up** and **Move to Recycle Bin** in the side panel work on whole shots. Before recycling, ModShot says which mods use the shot.

Phase 3, YouTube mode and shared formats:
- **YouTube** has its own tab: a thumbnail in its own session, starting from your brand kit. **Use title style from…** borrows a mod's name and title font. It shows where YouTube puts the video's length, and a switch hides the text and images for a moment.
- **Several pictures in one thumbnail:** Single, Split in two (straight or slanted), Strips (3, 4 or 5) or Grid (2 × 2), with one colour and thickness for the dividing lines. Click an empty part to pick its screenshot, drag to move a picture, scroll to zoom.
- **YouTube export:** YouTube_<Name>.png (or JPG) at the original size, 1080p, 1440p or 2160p, into a YouTube folder you choose once. The old file goes to the Recycle Bin. ModShot warns when a file is over YouTube's 50 MB.
- **Shapes:** curved arrow, straight arrow, circle, underline and map pin, in any colour, with flip, rotation and an outline. **Spotlight** darkens the picture around a point you drag onto your subject. **A colour for each line** of a text, with a button per line that says which words it colours.
- **Handles on the canvas:** drag a corner of the selected text or image to resize it (Shift resizes from the middle), or the round handle to turn it in 5° steps (Shift for any angle). **Double-click text to edit it** right there. Typing into a title that shows the mod's or thumbnail's name turns "Show the name" off for that text and keeps what you typed: the name itself only changes in the name field. Letter and line spacing have reset buttons.
- **Even spacing from the edges:** with margins on, dragging also snaps to a margin with the same number of pixels on every side (dashed lines while you drag), besides the green percentage lines. Distances and X / Y for text are measured from the visible letters.
- **Edits stay with the shot:** when you close or export, changes to a shot's own design are saved in its layout file (format version 2; made if the shot has none, since Photo Mode Overlay 2.1.0 only saves one when you use ModShot), so they're there the next time you open it. A design made in the game is only replaced by edits that started from it, and split thumbnails never change a shot's file.
- **Library** opens YouTube shots in YouTube mode, and **Send to YouTube** (or New shot from this, in the right-click menu) makes a new `Shot_…` capture from any picture. The numbered `YTShot_` names are no longer used for new shots; old ones still open.
- **Back up / Restore** in Settings: presets, images and ModShot's settings as one zip file. Presets and images from a Photo Mode Overlay backup can be restored too. You see what changes first, and replaced files go to the Recycle Bin. A progress bar shows how far it is, and it carries on if you close Settings.
- **Fixed:** text boxes and the Settings tabs followed Windows' light or dark setting instead of ModShot's when the two differed.

Phase 4, polish:
- **Real size:** a button above the canvas shows the thumbnail as big as people see it: 218 px in the Paradox Mods list (measured on the site at 1920 px wide; you can change it), or YouTube's search results, home page and suggested videos, with the video's length on it.
- **Where it appears (maps):** the PDX Mods badge on the thumbnail, where it sits in the game's Select Map list (on by default), and the loading screen over a heavily blurred Preview Image, with the game's logo and tip box (off by default). Both have a switch above the canvas and are never in the exported images.
- **Checks before export:** the export window lists what meets Paradox Mods' or YouTube's rules and what may look wrong: text or images under the PDX badge or the video's length, cut off at an edge, too small to read at real size, or a picture enlarged past its screenshot's own size. A missing screenshot stops the export until it's fixed.
- **The tour:** on first start ModShot asks what you'll make (code mods, maps, assets, YouTube videos, the screenshot library) and shows only those tours. A tab whose tour you didn't pick offers it once, the first time you open it. The Mods and YouTube tours run over the real editor with a plain placeholder picture and logo, never saved or exported, and include the palette. Help (the ? next to Settings) runs it again, brings back the one-time tips, and says which version you have.
- **Palette** replaces Accent, for mods and YouTube thumbnails: choose one of 50 popular Color Hunt palettes or paste a Color Hunt link (nothing is downloaded). Its colours are offered in every colour picker. It recolours nothing by itself; **Apply palette**, under Style, gives banner and label boxes and the frame its first colour and turns text on boxes black or white.
- **Colour pickers** open as a small list: black and white, the palette, your usual colours, colours already used here, then More colours… for the full window.
- **The logo starts top left** in new layouts (top right in Label, whose title is top left).
- **Empty pictures** show a "Pick a screenshot…" button.
- **The loading screen** blur is smooth and a little lighter, so the picture behind it still reads.
- **After exporting**, "Show files" opens File Explorer with the new files selected, and replaced files get today's dates, so sorting by date shows them first.

Phase 5, split shots in the game (needs Photo Mode Overlay 2.1.0 or later, which has the Reference image row):
- **Line up in game…** on an empty part of a split YouTube thumbnail writes a reference image: the thumbnail so far, with that part see-through. Photo Mode Overlay shows it over the game view, so you can line up the next shot through the gap.
- **When you come back** to ModShot after capturing, it asks whether to use the new shot (or which one, if you took several). The shot lands exactly where you lined it up, you can still move and zoom it, and Ctrl+Z undoes it. Then it offers to line up the next picture.

## 1.9.0
Works with Video Thumbnail Overlay 0.3.0.
- **Shots without a layout file** (the mod's "Save layout file for ModShot" switched off) now show on the YouTube tab, marked "no layout yet". They open with no layers, and **Save layout** creates the file. They also show in the PDX pickers and are no longer flagged as orphans in Screenshot Manager. If the layout file arrives just after the shot and you haven't edited it, ModShot reopens the shot with its layers.
- **Finished images** (`YTShot_<Name>_<n>_final.png`) are treated as exports of that shot: grouped with it in Screenshot Manager, hidden by "Hide exports", never opened as a shot.
- **Capture numbers** also count `_final` files and read the mod's pre-0.3.0 record, so numbers are never reused.
- **First public release on GitHub:** the update check is on and looks at github.com/poplarponderosa-code/ModShot releases.

## 1.8.2
- **Timestamp zone guide** is now 12% × 12% (bottom-right), matching the shared spec and the mod.
- **YouTube tab without the mod:** a "New shot from a screenshot…" button turns any screenshot into a shot to edit.
- **Screenshot Manager:** the game's small `.cid` ID files now go with the picture they belong to (backed up and recycled with it). One whose picture is gone is flagged as orphaned, so "Clean up by rule → Orphaned files" removes it.

## 1.8.1
- **Fixed:** ModShot could close when moving files to the Recycle Bin. The Windows call now sets up COM on the background thread it runs on.
- ModShot now writes `crash.log` in its settings folder if it ever closes unexpectedly.
- YouTube tab: "Project name" instead of "Map name" (also in Send to YouTube).
- No up and down arrows in the Custom width and height boxes.

## 1.8.0
Making the tabs work alike.
- **One Export section everywhere** (PDX Thumbnail, PDX Preview, YouTube): format, a Size dropdown ending in "Custom…", quality under "More options" with "Reset to defaults", then the file name and Export. Each tab keeps its own defaults: 1024 × 1024 JPG under 2 MB; 1920 × 1080 PNG; original size PNG.
- **One map or asset name field** in a bar above both PDX tabs (shown only on those tabs).
- **Screenshot Manager:**
  - The selection bar is gone. The side panel has **Back up** (Selected or All) and **Recycle Bin** (Selected or Clean up by rule). Both switch to "Selected" when you pick files.
  - **Right-click** any file: Open large preview, Show in Explorer, **Go to PDX Thumbnail**, **Go to PDX Preview** (adds it to the pack), **Send to YouTube…**, Back up, Move to Recycle Bin.
  - The gallery has a thumbnail size slider (remembered). The detailed list view is unchanged.
- **Send to YouTube** makes a new capture from any screenshot: `YTShot_<Map>_<n>.png` plus a starting layout with the map name as the title, ready to edit on the YouTube tab. Numbers follow the mod's record in `capture_numbers.json`, so they're never reused.
- **YouTube tab:** steps now run Shot → Images → Text → Layout and presets, like the PDX tabs. Guides moved to a **Guides** button above the preview.

## 1.7.2
- **Fixed:** the screenshot gallery on the Thumbnail and Preview tabs showed only a thin strip of each picture and no date.
- **Tabs renamed** to "PDX Thumbnail" and "PDX Preview" so they aren't confused with the YouTube tab.
- ModShot **opens on the tab you used last**.

## 1.7.1
Matches the shared file formats agreed with the Video Thumbnail Overlay mod.
- **Documents folder:** the default shared data folder now comes from Windows' Documents known folder, the same lookup the mod uses, so it's right when OneDrive or "Move folder" has moved Documents.
- **Timestamp zone guide (YouTube tab):** now exactly the shared size, bottom-right corner, 10% of the width × 7% of the height, so it lines up with the mod.
- **Files from a newer version are never changed:** a newer `locations.json` shows a message and ModShot uses its own folder settings without touching the file. A newer layout or preset can't be opened or replaced (newer presets are hidden, with a note saying how many). A settings export from a newer ModShot is refused.

## 1.7.0
- **Images instead of Logos:** everything placed on a thumbnail is now called an image (logos, badges, arrows…). The shared folder is now `Images\`; an existing `Logos\` folder is renamed automatically (if both exist, both are read). On the Thumbnail tab, step 1 is now "Screenshot" and step 3 "Images".
- **Delete key:** click a text box or image in the preview and press Delete (or Backspace) to remove it. On the Preview Images tab, shared images and title are hidden on that picture only; captions are deleted.
- **Undo and redo** on the Thumbnail, Preview Images and YouTube tabs: Ctrl+Z, Ctrl+Y or Ctrl+Shift+Z, or the ↶ ↷ buttons above the preview. About 50 steps per tab. History starts fresh with a new thumbnail, a new screenshot or another capture.
- **Screenshot Manager:** the storage cards are now toggles. Switch on several types to see them together; "All files" shows everything. The type dropdown follows along.
- **YouTube tab:** delete a preset (it goes to the Recycle Bin).
- **Screenshot picker:** keeps your scroll position and selection when the list refreshes, and the Gallery view has a thumbnail size slider (remembered).
- **Settings:** export everything to one .zip and import it on another PC (profiles, saved images, preferences, and optionally the shared presets and images). Folder locations aren't copied. "Open settings folder" button.
- **Update check:** checks GitHub for a newer version at most once a day and shows a banner with a download link; "Check for updates now" in Settings. Turned off until a GitHub repository is set in `modshot/core/updates.py`.

## 1.6.0
- New **YouTube** tab (3rd) for captures from the Video Thumbnail Overlay mod:
  - Lists complete captures (clean shot + layout file), newest first, and watches the folder while ModShot is open. New captures get a "New shot" badge and the tab shows a count ("YouTube · 2").
  - Opening a capture places every text and logo layer from its layout with your real Windows fonts. A missing font falls back to Arial Black with a warning naming it.
  - Edit with the same text and logo controls as the Thumbnail tab (fonts, alignment, line spacing, outline, shadow, banner, rotation, layer order). Arrow keys nudge the layer you clicked (Shift for bigger steps).
  - Guides: rule of thirds, centre lines, safe margin (adjustable) and YouTube's timestamp zone. Shown only in the preview.
  - Save layout writes your changes back to the capture's layout file (unknown fields kept). Save as preset and Apply preset use the shared Presets folder. You're asked before leaving a capture with unsaved changes.
  - Export: Original size (default, no resizing), 1080p, 1440p or 2160p; labelled "(original)" or "upscaled from W×H". PNG by default or JPG. Warns over YouTube's 50 MB limit. Saved as `YouTube_<Map name>`; an existing file is only replaced if you choose Replace.
- Tab order is now Thumbnail · Preview Images · YouTube · Screenshot Manager.
- Arrow-key nudging works in every tab's preview.

## 1.5.1
- The Screenshots tab is now called **Screenshot Manager**.
- Its Backup and Clean up panel opens wide enough to show everything.
- Click a column heading (Name, Type, Date, Size, Backed up) to sort; click again to reverse. Sizes and dates sort by their real values.

## 1.5.0
- New **Screenshots** tab for the whole screenshots folder:
  - Every file type: Originals, Thumbnails, Previews, YouTube exports, YouTube shots, rough previews, layout files and other files, with a storage summary for each.
  - Filter by type (or orphaned files) and date, sort by date, name or size, list or gallery view. Double-click for a large preview; "Open in Explorer".
  - A mod capture (clean shot + layout + rough preview) is one row that expands to its files; acting on the row acts on all of them. Orphans are flagged.
  - Backup: choose a folder, copy or move, back up selected or all. Already-backed-up files (same name and size) are skipped; a taken name gets a number instead of overwriting.
  - Clean up: rough previews only, old Originals, old YouTube shots, layout files, orphans, other files, Thumbnails or Previews.
  - Deleting only ever moves files to the Windows Recycle Bin, after a confirmation listing what goes, with a warning and "Back up first" for files that aren't backed up.
- Preview Images: a size slider for each logo (applies to every image).
- Image pickers now also hide YouTube exports and rough previews with "Hide exports", and show a mod capture only once its layout file exists.
- Settings: optional backup folder.

## 1.4.0
- New **Preview Images** tab: tick screenshots to build a pack, drag the filmstrip to set the order, crop each image to 16:9, choose which logos and title show on each image (Apply to all / Clear all), and add captions per image. Logos and title come from the Thumbnail tab; dragging them moves them on every image. Exports every image at once as `Preview_<Name>_1`, `_2`… (1920 × 1080 PNG by default; 720p, 1440p, 2160p and JPG available). Numbering continues after existing files; "Replace the existing set" starts again at _1 after a warning listing the files.
- Text: a 9-point "Quick position" grid (left and right spots also align the text).
- Fix: rotated text with a banner no longer gets darker where banners overlap. With "Join touching banners" on, all banners of the same colour are drawn as one shape, rotated or not.
- Removed the Guides switch from the Thumbnail tab (centre guides always appear while dragging).

## 1.3.0
- Text: several lines per text layer (press Enter), Left / Center / Right alignment, and line spacing. Aligned text stays pinned at its edge when the font changes.
- Rotation for text and logos: snaps to 5° steps, hold Shift for any angle, "0°" straightens. Selection outlines and dragging follow the rotated shape.
- Layer order: "Bring to front" and "Send to back" for any text line or logo (logos can now sit behind text).
- Fonts: each weight of variable fonts (like Bahnschrift) is listed separately; fonts are matched by family and style.
- Shared folders with the Video Thumbnail Overlay mod: a locations file both apps read and write, a shared data folder (Presets and Logos), "Open logos folder" in Settings, and shared logos in the logo list. Refresh (F5) picks up new logos.
- Layout and preset files (format version 1) can be read and written, ready for the YouTube tab. Unknown fields from newer versions are kept.
- A missing logo shows a placeholder with its file name instead of disappearing.
- Shadows can be offset separately right and down (from layout files).
- "Manage" button: back to the grey dropdown arrow; removed the white ▾ symbol.

## 1.2.1
- Fixed the selected tab's name being cut off at both ends.
- Removed the extra arrow next to "Manage ▾".

## 1.2.0
- Style profiles: save the current look (logos, text lines, fonts, effects, border) as a named profile and switch between them from the steps panel. Each profile can have its own export folder; otherwise the normal one is used.
- New text lines fill in with the map or asset name and follow it until you edit them. "Match name" works on any line.
- Crop to circle: when adding a logo in Settings, cut it to a transparent circle (drag to move, scroll or slide to resize).
- The font list is now a short, scrollable dropdown instead of filling the screen.
- The mouse wheel no longer changes sliders, number boxes or dropdowns you scroll past; click one first to use the wheel on it.
- Folder paths on screen show ~ instead of your Windows user folder.
- Fresh installs start with text effects, banner and border off (checked by a test).

## 1.1.0
- The steps panel is now resizable: drag the divider between it and the preview.
- Chip rows (lines, logos) wrap instead of squeezing the panel.
- Text: remove any line, including the last one. The font list is now a proper dropdown in alphabetical order, with a separate search box.
- Banners: set the height (or fit the text) and the width (fit text, custom or full width).
- Banners: new "Join touching banners" option, so overlapping banners don't get darker and small gaps close up. All banners now sit under all text.
- Border: rounded corners.
- Logo: the outline label now just says "Outline".
- New name field example: "e.g. Lyons Bay or Cheeky Benches".

## 1.0.0
- First release: Thumbnail tab with image picker, crop, logos, text, border and Paradox-ready export.
