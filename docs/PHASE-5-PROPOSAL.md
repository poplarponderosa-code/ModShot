# Phase 5 proposal: reference image for split thumbnails

**Reviewed by Photo Mode Overlay, Dec 19, 2026: agreed, with its points added below.** ModShot's side is
built; Photo Mode Overlay's isn't yet. The section below goes into the master copy of the shared formats
doc, then into `docs/SHARED-FORMATS.md` in both repos, and this file can go.

## Section to add to the shared formats doc

**Reference image (ModShot writes it, Photo Mode Overlay shows it)**

For lining up the next shot of a split YouTube thumbnail in the game.

- **File:** `<data_dir>\Reference\reference.png`. There is only ever one, however many slots the split has (up to 5): it shows every slot filled so far and opens the one being shot. A new one replaces it. ModShot creates the folder.
- **Picture:** PNG with transparency, 16:9 (to the nearest pixel), 20 MB or less. It covers the whole saved 16:9 frame.
- **Size:** the game's resolution, cropped to 16:9, the same as PMO's clean shots (3440 × 1440 in the game gives 2560 × 1440). ModShot takes it from the newest `Shot_` clean shot in the Screenshots folder, or uses 2560 × 1440 if there is none. If the file would be over 20 MB, ModShot makes it smaller. PMO always scales it to fill the 16:9 frame, so a different size (for example after changing the game's resolution) still lines up.
- **What's in it:** the filled slots as they'll look in the thumbnail, with the dividing lines, text and images. The slot being shot is fully transparent, including any text or images over it. Any other empty slots are solid dark grey, so it's clear which one to frame.
- **Writing:** `.tmp`, then rename, like every other shared file. Only ModShot writes it. Neither app deletes it. If the file is missing for a moment while it's being replaced, PMO keeps showing the last picture.
- **Not an image layer:** it isn't listed under + Image, isn't recorded in layout files or presets, and isn't in backups.
- **In PMO:** a **Reference image** row under Overlays, YouTube format only, off at the start of every session (so a finished split never reappears by itself), with an opacity slider (10–100%, default 70%) that is remembered. The image fills the centred 16:9 frame, under the text and images layers, zones and guides. Usual image checks apply (really a PNG, 20 MB or less). With no file, the row is disabled. PMO reads the file again when the panel refreshes, when the row is switched on, and when the file's date changes while the row is on, so the next slot's picture appears without leaving the game. PMO checks about once a second, and keeps showing the last picture until the new one has loaded.
- **Never in a saved picture:** it's hidden for the clean shot, rough preview, cropped copy and YouTube preview card.
- **The capture** is a normal `Shot_YouTube_…` shot: the full 16:9 frame. Names and the layout file don't change, and no `format_version` changes.

## What ModShot does (no shared format involved)

1. In a split thumbnail with at least one picture, an empty slot gets a **Line up in game…** button. It writes the reference image and says what to do in the game.
2. ModShot remembers which thumbnail and slot are waiting.
3. When a new `Shot_YouTube_…` shot appears in the Screenshots folder, ModShot asks **"Use this shot in slot 2?"**. It never fills the slot without asking. The `.png` alone is enough, since the layout file is optional. ModShot only asks once you're back in its window, so nothing appears over the game.
4. On yes, the slot's crop is set to the slot's own place in the frame, so the shot lands where it was lined up. It can still be moved and zoomed, and Ctrl+Z undoes it.
5. If slots are still empty, ModShot then offers to write the reference image for the next one.

## Who builds what

- **ModShot:** everything under "What ModShot does", on `v2`.
- **Photo Mode Overlay:** the Reference image row, its slider, noticing a new file, and hiding it when capturing, in its own repo. It needs testing in the game.
