# ENSO Level Tool en0.3.1v: Tutorial

This guide walks through making one ENSO level from start to finish:
osu! beatmap → ENSO level → timings in osu! lazer → shapes in the ENSO editor → play it in the game.

The pictures use a made-up song called "Demo Song". They were taken on a test machine, so the fonts and window frame look a little different on Windows.

**Contents**

1. [Install and first settings](#1-install-and-first-settings)
2. [Make a new level](#2-make-a-new-level)
3. [Place timings in osu! lazer](#3-place-timings-in-osu-lazer)
4. [Insert the chart](#4-insert-the-chart)
5. [Give the timings shapes in the ENSO editor](#5-give-the-timings-shapes-in-the-enso-editor)
6. [Shapes tab and overlay](#6-shapes-tab-and-overlay)
7. [Play it in the game](#7-play-it-in-the-game)
8. [Edit level and background video](#8-edit-level-and-background-video)
9. [Rate versions](#9-rate-versions)
10. [Changing timings later](#10-changing-timings-later)
11. [Problems and fixes](#11-problems-and-fixes)

---

## 1. Install and first settings

1. Unzip `ENSO-Level-Tool-en0.3.1v.zip`.
2. Open the `ENSO Level Tool` folder and run `ENSO Level Tool.exe`.
   Keep the exe in its folder: it uses the files next to it. FFmpeg (for audio and video) is already included.
3. If Windows shows "Windows protected your PC", click **More info → Run anyway**.

On the first launch the **6. Settings** tab opens:

![Settings tab](images/01_settings.png)

- **Save folder**: every export goes into a new folder here.
- **My mapper name**: written into every new level. It must not contain the word `enso`, or the game refuses the level.
- **Default values for new difficulties**: HP gain, HP drain, shape accuracy and timing accuracy (0–10). You can change them per difficulty later.
- **Shape keep tolerance (ms)**: used by Insert chart. A shape is kept if its notes moved by no more than this.
- **Max video size / fps**: background videos above this are scaled down. ENSO plays video on the CPU, so 1080p / 60 fps is a safe limit.

Press **Save settings**.

---

## 2. Make a new level

Open **1. New level** and pick what to start from:

![New level tab](images/02_new_empty.png)

- **osu! beatmap (.olz / .osz)**: takes the title, artist, audio, background image and BPM from the beatmap.
  You can also bring in existing timings from column 1 of its osu!mania difficulties.
- **mp4 video**: takes the sound as mp3 and converts the picture into a background video.
- **Audio file**: just an mp3/ogg/wav/opus. You fill in the rest yourself.

For an osu! beatmap, a window asks which difficulties to bring in:

![Choose difficulties](images/03_pick_diffs.png)

- Ticked difficulties become ENSO difficulties. Their **column 1** notes become timings without shapes.
- "Column 1 notes" shows how many timings each one has. A non-mania difficulty has no columns, so it shows "(not mania)".
- If you tick nothing, one empty difficulty is made. That is normal when you want to time the song yourself.
- Change the **ENSO difficulty name** if you like. Names must be different from each other.

Press **Next**. Now check the level before exporting:

![Review the level](images/04_review.png)

- **Level info**: title, source (artist), mapper, preview start, BPM and beat0 (the first beat, in ms).
- **Colors**: shape colors. osu! has no such field, so the tool marks them "Please check".
  **Suggest from background** picks two colors from the background image. Click a color to change it.
- **Files**: change the audio or background, or add a background video (see [section 8](#8-edit-level-and-background-video)).
- **Difficulties**: select a row to change its name and values, then press **Apply**.

![Difficulty values](images/05_review_bottom.png)

The overall difficulty (stars) is worked out on export, the same way ENSO does it.

Press **Export**. The tool makes a folder such as `Demo Song_2026-12-10_2349` with:

| File | Used for |
| --- | --- |
| `Demo Song.ensz` | the ENSO level (editor and game) |
| `Demo Song.olz` | the same timings as a 4-key osu!mania beatmap, for osu! lazer |
| `Demo Song.mp3` | the level audio, for lining up a video in a video editor |

All three share the exact same audio, so timings in osu! match ENSO to the millisecond.

---

## 3. Place timings in osu! lazer

The `.olz` is a 4-key osu!mania beatmap. **Only column 1 (the leftmost) is used.** The other three columns are ignored.

1. Drag `Demo Song.olz` onto the osu! lazer window to import it.
2. Select the beatmap and open the editor (for example right-click it → Edit).
3. Check the timing (BPM and offset) in the **Timing** screen. A beatmap from step 2 keeps its osu! timing points.
4. In **Compose**, set the beat snap divisor and place a note in **column 1** for every hit in the song.
   Each note becomes one ENSO timing. Long notes count as one timing at their start.
5. Save, then export for editing: **File → Export package → For editing (.olz)**
   (the exact wording can differ between lazer versions). lazer opens its *exports* folder with the new `.olz`.

Tips

- Keep the difficulty names the same as in the .ensz. Insert chart matches difficulties by name.
- To add a difficulty, create a new difficulty in the lazer editor. Insert chart can add it as a new ENSO difficulty.

---

## 4. Insert the chart

Open **3. Insert chart**:

1. **1) Choose .ensz**: the .ensz you exported (always use your newest one).
2. **2) Choose .olz**: the .olz you just exported from lazer.

![Insert chart](images/08_insert_preview.png)

For each osu! difficulty you see:

- **Column 1 notes**: how many timings it has.
- **Insert into**: `Existing: <name>` replaces the timings of that ENSO difficulty, **New difficulty** adds one, **Skip** leaves it out.
- **Redo all shapes**: throw away all shapes of that difficulty and start again with plain timings.

The **Preview** explains what will happen:

- **shapes kept**: shapes whose notes are all still there.
- **only moved**: shapes whose notes moved a little (within the tolerance from Settings). They are kept and moved with the notes.
- **dissolved**: shapes whose notes were removed or moved too far. Their remaining notes become timings without shapes.
- **timings without shape**: new timings that still need a shape.

If many shapes would be dissolved, the preview warns you. Then consider ticking **Redo all shapes**.

If the .olz audio is not the same as the .ensz audio, a warning appears. Make sure you are using files from the same level.

Press **Export**. You get a new folder with the updated .ensz, .olz and mp3. Choose the .ensz from that new folder next time.

---

## 5. Give the timings shapes in the ENSO editor

1. Open the ENSO level editor and open the new `.ensz`.
2. Timings without shapes show up as single notes. Select the notes for one shape and choose a shape for them in the inspector.
   For your own shapes, use the Custom shape (press D to open the custom shape window), or use the overlay from [section 6](#6-shapes-tab-and-overlay).
3. When every timing has a shape, **export** the level from the editor to an `.ensz`.

Important

- The game refuses to import a level that still has timings without shapes ("incomplete").
- When the ENSO editor opens a file, it turns custom shapes with 1 to 4 notes into its own built-in shapes (L, U, square, line).
  Custom shapes with 5 or more notes stay as they are.

---

## 6. Shapes tab and overlay

The **4. Shapes** tab keeps your own custom shapes and can place them in the ENSO editor for you.

![Shapes tab](images/09_shapes.png)

Drawing a shape

- Left click adds a point, dragging moves a point, right click removes the last point.
- Point order is the order the player hits the notes.
- **Open shape**: N points = N-1 notes (the last point is the tail). **Closed shape**: N points = N notes.
- The green line under the canvas tells you how many notes to select in ENSO for this shape.
- **Save** stores it in "My shapes". **Import from ensz/enso** copies shapes from an existing level.
- **Make a variant** makes a mirrored, flipped, rotated (90°) or reversed copy of the selected shape.
- **Show on overlay on/off** chooses which shapes appear on the overlay.

Calibrate (once)

1. In the ENSO level editor set the inspector shape to Custom, select 3 notes and press D to open the custom shape window. Do not place points.
2. In the tool press **Calibrate → Start**. For each of the 4 places it asks for (top-left corner of the drawing area, bottom-right corner, the "Closed" checkbox, the confirm button), hover the mouse there and press **F8**.
3. Close the ENSO custom shape window with Esc.

Calibrate again if you resize the ENSO window or move it to another monitor.

Using the overlay

Press **Overlay ON**. A small window stays on top of ENSO:

![Overlay](images/10_overlay.png)

Select the notes in the ENSO editor (as many as the button says), then click the shape. The tool opens the custom shape window, clicks the points and confirms for you. Don't move the mouse while it works.

---

## 7. Play it in the game

1. On ENSO's main screen use **Import** and choose the `.ensz` you exported from the editor.
2. The level appears in the level list.

**Every time you change the .ensz, import it again.** The game plays its own copy made at import time.
Opening a level from the list in the editor also opens that copy, and exporting from the editor does not update the list.

---

## 8. Edit level and background video

Open **2. Edit level** and press **Open .ensz**:

![Edit level](images/06_edit.png)

Here you can change the title, artist, colors, audio, background image, difficulty names and values. Charts are not changed.
If you also open the .olz from the same folder, its osu! timing points (BPM changes) are kept in the exported .olz.

Background video

ENSO starts the music and the video together at 0 seconds and has no video offset. So:

1. In your video editor, put the exported `.mp3` at 0:00 of the timeline and line the video up to it.
2. Export an mp4 **with sound**.
3. Press **Add / change** next to Video and choose the mp4.

The tool compares the mp4's sound with the level audio. If the video starts early or late, it trims the start or adds black frames so it matches.
The video is converted to .ogv (Theora, no sound) at most at the size and fps from Settings.

---

## 9. Rate versions

**5. Rate** adds faster or slower copies of difficulties inside the same level, like osu!'s DT/HT.

![Rate tab](images/11_rate.png)

1. **Open level (.ensz)**.
2. Tick the **base difficulties** to copy.
3. Tick the rates you want. For each rate choose **Keep pitch** or **Change pitch too** (nightcore/daycore). Add other rates (0.5–2.0x) with **Custom rate**.
4. Press **Export**.

- New difficulties are named like `hard_1.2x` and get their own audio and video at that speed.
- Note times, dead zones, flickers, preview start and beat0 are scaled. BPM goes up or down. Shapes and HP/accuracy values stay the same.
- **Delete existing rate difficulties not ticked here** removes old rate versions you no longer want.

⚠ When the ENSO level editor exports, it writes the same audio into every difficulty. If you export a level with rate difficulties from the editor,
open that .ensz in the Rate tab and export again. The rate difficulties are rebuilt from the base ones.

---

## 10. Changing timings later

1. Open your latest `.olz` in osu! lazer (or the .olz from the newest export folder), fix the timings in column 1, export for editing again.
2. **Insert chart** with your newest `.ensz` (the one exported from the ENSO editor) and that `.olz`.
3. Open the result in the ENSO editor, give shapes to the new timings, export, and import in the game again.

Shapes whose notes did not move (or moved only a little) are kept, so you only redo the parts you changed.

---

## 11. Problems and fixes

| Problem | Fix |
| --- | --- |
| The game says the level is incomplete | Some timings have no shape. Give every timing a shape in the ENSO editor and export again. |
| The game still shows the old level | Import the new .ensz again from the main screen. |
| My 2–4 note custom shapes turned into L/U/square in the editor | The ENSO editor does this when it opens a file. Use the overlay to place them again, or use shapes with 5+ notes. |
| Video is out of sync | Make sure the mp4 was exported with sound and lined up to the exported mp3, then add it again in Edit level. |
| Rate difficulties play at normal speed after editing | Open the .ensz in the Rate tab and export again. |
| Overlay clicks land in the wrong place | Calibrate again with the ENSO window at its current size. |
| "Mapper name" error | The name must not contain `enso`. |
