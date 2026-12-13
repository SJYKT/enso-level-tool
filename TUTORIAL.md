# ENSO Level Tool en0.7.7v: Tutorial

This guide walks through making one ENSO level from start to finish:
osu! beatmap → ENSO level → shapes in the ENSO editor → play it in the game.

The pictures use a made-up song called "Demo Song". They were taken on a test machine, so the fonts and window frame look a little different on Windows.

**Contents**

1. [Install and first settings](#1-install-and-first-settings)
2. [Make a new level](#2-make-a-new-level)
3. [Choose difficulties and how notes convert](#3-choose-difficulties-and-how-notes-convert)
4. [Check the level and export](#4-check-the-level-and-export)
5. [Give the timings shapes in the ENSO editor](#5-give-the-timings-shapes-in-the-enso-editor)
6. [Play it in the game](#6-play-it-in-the-game)
7. [Edit level](#7-edit-level)
8. [Rate versions](#8-rate-versions)
9. [Problems and fixes](#9-problems-and-fixes)

---

## 1. Install and first settings

1. Unzip `ENSO-Level-Tool-en0.7.7v.zip`.
2. Open the `ENSO Level Tool` folder and run `ENSO Level Tool.exe`.
   Keep the exe in its folder: it uses the files next to it. FFmpeg (for audio and video) is already included.
3. If Windows shows "Windows protected your PC", click **More info → Run anyway**.

On the first launch the **4. Settings** tab opens:

![Settings tab](images/01_settings.png)

- **Save folder**: every export goes into a new folder here.
- **My mapper name**: written into every new level. It must not contain the word `enso`, or the game refuses the level.
- **Default values for new difficulties**: HP gain, HP drain, shape accuracy and timing accuracy (0 to 10). You can change them per difficulty later.
- **Max video size / fps**: background videos above this are scaled down. ENSO plays video on the CPU, so 1080p / 60 fps is a safe limit.
- **Default note conversion**: what sliders, hold notes and spinners become when you bring in an osu! beatmap.
  You can still change it for each difficulty (see [section 3](#3-choose-difficulties-and-how-notes-convert)).

Press **Save settings**.

---

## 2. Make a new level

Open **1. New level** and pick what to start from:

![New level tab](images/02_new_empty.png)

- **osu! beatmap (.osz / .olz)**: takes the title, artist, audio, background image and BPM from the beatmap,
  and turns the notes of the difficulties you pick into ENSO timings. Standard, taiko, catch and mania beatmaps all work.
- **mp4 video**: takes the sound as mp3 and converts the picture into a background video.
- **Audio file**: just an mp3/ogg/wav/opus. You fill in the rest yourself.

Tip: to get an .osz, use the download button on a beatmap's page on the osu! website, or export a beatmap from osu!.

---

## 3. Choose difficulties and how notes convert

For an osu! beatmap, a window lists every difficulty in it:

![Choose difficulties](images/03_pick_diffs.png)

- Tick **Use** for each difficulty you want in ENSO.
- **ENSO notes** shows how many notes it will have, and how its notes convert.
- Change the **ENSO difficulty name** if you like. Names must be different from each other.
- If you tick nothing, one empty difficulty is made. That is normal when you want to time the song yourself in the ENSO editor.

Press **Notes…** to choose how that difficulty converts. The result line at the bottom updates as you change things.

**Standard, taiko and catch**

![Note options for standard](images/04_notes_standard.png)

| osu! object | Start only | Start, ticks, repeats and end as separate notes | One long note |
| --- | --- | --- | --- |
| Slider (standard), drumroll (taiko), juice stream (catch) | one note where it starts | one note at every slider tick, repeat and the end | one ENSO long note: a line drawn back and forth, one stroke per point |

Spinners (standard), swells (taiko) and banana showers (catch) can become a **flicker**, **one note at the start**, or be **left out**.
The number of flicks comes from the length of the spinner and **Flicks per second** in Settings.

**mania**

![Note options for mania](images/05_notes_mania.png)

- **Columns to use**: tick the columns to take notes from (1 = leftmost). The number after each column is how many notes it has.
  Notes from different columns at the same time (chords) become one ENSO note.
- **Hold notes**: head only, head and tail as separate notes, or one ENSO long note from head to tail.

**For every mode**

- **Merge notes closer than (ms)**: notes closer than this become one note. 10 ms is a good default.
- A long note that has other notes inside it is split into separate notes, because ENSO plays one note at a time.
- **Use these settings for every … difficulty** copies your choice to the other difficulties of the same mode.

Press **OK**, then **Next**.

---

## 4. Check the level and export

Now check the level before exporting:

![Review the level](images/06_review.png)

- **Level info**: title, source (artist), mapper, preview start, BPM, beat0 (the first beat, in ms) and song end
  (the level ends at this time; leave it empty to play to the end of the song).
- **Shape colors**: shapes are colored with these colors in turn (1 to 12 colors). osu! has no such field, so the tool marks them "Please check".
  **Suggest from background** picks colors from the background image. Click a color to change it.
- **Files**: change the audio or background, or add a background video (see [section 7](#7-edit-level)).

![Difficulties](images/07_review_bottom.png)

- **Difficulties**: select a row to change its name and values, then press **Apply**.
  **Timings** is the number of notes, **Shapes** how many already have a shape (long notes count as shapes), **No shape** how many still need one.
- **▲ Up / ▼ Down** sets the order. The game shows difficulties in this order.
- The overall difficulty (★) is worked out the same way ENSO does it.

Press **Export**. The tool makes a folder such as `Demo Song_2026-12-13_1200` with:

| File | Used for |
| --- | --- |
| `Demo Song.ensz` | the ENSO level (editor and game) |
| `Demo Song.mp3` | the level audio, for lining up a background video in a video editor |

---

## 5. Give the timings shapes in the ENSO editor

1. Open the ENSO level editor and open the new `.ensz`.
2. Timings without shapes show up as single notes. Select the notes for one shape and choose a shape for them in the inspector.
   Long notes and flickers made by the tool are already there.
3. When every timing has a shape, **export** the level from the editor to an `.ensz`.

**Important**

- The game refuses to import a level that still has timings without shapes ("incomplete").
- When the ENSO editor opens a file, it turns custom shapes with 1 to 4 notes into its own built-in shapes (L, U, square, line).
  Custom shapes with 5 or more notes stay as they are.

---

## 6. Play it in the game

1. On ENSO's main screen use **Import** and choose the `.ensz` you exported from the editor.
2. The level appears in the level list.

**Every time you change the .ensz, import it again.** The game plays its own copy made at import time.
Opening a level from the list in the editor also opens that copy, and exporting from the editor does not update the list.

---

## 7. Edit level

Open **2. Edit level** and press **Open .ensz**:

![Edit level](images/08_edit.png)

Here you can change the title, artist, colors, song end, audio, background image, and difficulty names, values and order. Charts are not changed.

### Background video

ENSO starts the music and the video together at 0 seconds and has no video offset. So:

1. In your video editor, put the exported `.mp3` at 0:00 of the timeline and line the video up to it.
2. Export an mp4 **with sound**.
3. Press **Add / change** next to Video and choose the mp4.

The tool compares the mp4's sound with the level audio. If the video starts early or late, it trims the start or adds black frames so it matches.
The video is converted to .ogv (Theora, no sound) at most at the size and fps from Settings.

### Add difficulties from another level

**Add difficulties from another level…** copies difficulties from other .ensz files into this one.

- **Same song**: the tool compares the audio. If the other level's audio starts earlier or later, its notes are moved to match this level.
- **Another song or cover**: the difficulty keeps its own audio, video and BPM inside this level.

Added difficulties go to the bottom of the list. Set the order with ▲▼ and export.

### Split difficulties

**Split difficulties…** saves each chosen difficulty as its own level (`Title [difficulty].ensz`). Your level is not changed.
All split levels have the same title, so importing them into the game one by one overwrites each other.

### Description text

**Description text** makes a short text for sharing your level (name, mapper, BPM, length and each difficulty's stars):

![Description text](images/09_intro.png)

Type your handle in **Mapped By handle**, press **Remake**, then **Copy**. You can also edit the text directly.

---

## 8. Rate versions

**3. Rate** adds faster or slower copies of difficulties inside the same level, like osu!'s DT/HT.

![Rate tab](images/10_rate.png)

1. **Open level (.ensz)**.
2. Tick the **base difficulties** to copy.
3. Tick the rates you want. For each rate choose **Keep pitch** or **Change pitch too** (nightcore/daycore). Add other rates (0.5x to 2.0x) with **Custom**.
4. Press **Export**.

- New difficulties are named like `hard_1.2x` and get their own audio and video at that speed.
- Note times, dead zones, flickers, preview start and beat0 are scaled. BPM goes up or down. Shapes and HP/accuracy values stay the same.
- **Delete existing rate difficulties that are not ticked here** removes old rate versions you no longer want.

⚠ When the ENSO level editor exports, it writes the same audio into every difficulty. If you export a level with rate difficulties from the editor,
open that .ensz in the Rate tab and export again. The rate difficulties are rebuilt from the base ones.

---

## 9. Problems and fixes

| Problem | Fix |
| --- | --- |
| The game says the level is incomplete | Some timings have no shape. Give every timing a shape in the ENSO editor and export again. |
| The game still shows the old level | Import the new .ensz again from the main screen. |
| Too many notes from a mania map | Press **Notes…** and use fewer columns, or raise the merge time. |
| A slider or hold note became separate notes instead of a long note | Another note is inside it. ENSO plays one note at a time, so the tool splits it. |
| My 2 to 4 note custom shapes turned into L/U/square in the editor | The ENSO editor does this when it opens a file. Use shapes with 5+ notes, or place them again before exporting. |
| Video is out of sync | Make sure the mp4 was exported with sound and lined up to the exported mp3, then add it again in Edit level. |
| Rate difficulties play at normal speed after editing | Open the .ensz in the Rate tab and export again. |
| "Mapper name" error | The name must not contain `enso`. |
| Difficulties show in the wrong order in the game | Names that start with a number or symbol cannot be ordered. Start them with a letter. |
