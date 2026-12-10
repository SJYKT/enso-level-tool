# ENSO Level Tool en0.3.1v

A Windows tool for making levels (.ensz) for the rhythm game **ENSO**, with the timing done in the osu! editor.
Notes in **column 1 (the leftmost column)** of an osu!mania map become ENSO timings. You then give those timings shapes in the ENSO level editor.

This is the English build of version 0.3.1. It has the timing, level, shape-overlay and rate tools, and no automatic shape generation.
For a step-by-step guide with pictures, see **TUTORIAL.pdf** (or TUTORIAL.md).

## Install

1. Unzip `ENSO-Level-Tool-en0.3.1v.zip` anywhere, for example to your Desktop.
2. Open the `ENSO Level Tool` folder and run `ENSO Level Tool.exe`.
   Keep the exe inside its folder: it needs the other files next to it (ffmpeg is included, nothing else to install).
3. If Windows SmartScreen says "Windows protected your PC", click **More info → Run anyway**. The exe is not code-signed.
4. On first launch the **Settings** tab opens. Set your save folder and mapper name and press **Save settings**.

## Tabs

| Tab | Input | What it does |
| --- | --- | --- |
| 1. New level | An osu! beatmap (.olz/.osz), an mp4 video, or an audio file | Reads title, artist, background, audio and BPM. Things osu! does not have (shape colors, difficulty values) are marked "Please check" so you can set them before exporting |
| 2. Edit level | An existing .ensz (+ the .olz from the same folder, optional) | Change title, colors, images, difficulty names and values, and add or remove the background video (sync is checked automatically) |
| 3. Insert chart | An .ensz + an .olz you edited in osu! | Brings column-1 timings into each difficulty. Shapes whose timings barely moved are kept |
| 4. Shapes | Draw, or import from an .ensz/.enso | Save your own custom shapes, make variants (mirror, flip, rotate, reverse), and place them in the ENSO editor with an always-on-top overlay |
| 5. Rate | An existing .ensz | Adds faster or slower copies of difficulties inside the same level, such as 1.2x or 0.8x (audio, video and chart; pitch chosen per rate) |
| 6. Settings | | Save folder, mapper name, default difficulty values, shape keep tolerance, maximum video size and fps |

Every export makes a new folder `save folder/Title_YYYY-MM-DD_HHmm/` with three files:

- `.ensz`: the level, for the ENSO level editor and the game.
- `.olz`: the same timings as a 4-key osu!mania beatmap, for editing timings in osu! lazer.
- `.mp3`: the level audio, for lining up a background video in a video editor.

All three use the exact same audio, so timings and video stay in sync.

## Workflow

1. Make a level in **New level** and export it.
2. Open the exported `.olz` in osu! lazer, place notes in column 1 where the song should have hits, and export it from the editor (`.olz`).
3. In **Insert chart**, choose the `.ensz` from step 1 and the `.olz` you just exported, then export.
4. Open the new `.ensz` in the ENSO level editor, give the timings shapes, and export.
   Shapes you use often can be placed with one click from the **Shapes** overlay.
5. In the game, add the level with **Import** on the main screen.
   Every time you change the .ensz, import it again: the game keeps its own copy and does not see changes to your file.
6. Optional: add a background video in **Edit level**, or rate versions in **Rate**.

To change timings later, edit the `.olz` in osu! again and use **Insert chart** with your latest `.ensz`. Shapes that still fit are kept.

## Shape overlay (Windows)

1. In the **Shapes** tab, draw a shape (point order = the order the notes are hit) or import shapes from an existing .ensz/.enso.
   Open shape: N points = N-1 notes (the last point is the tail). Closed shape: N points = N notes.
2. **Calibrate** once: in the ENSO level editor set the inspector shape to Custom, select 3 notes and press D to open the custom shape window.
   Press **Start**, then hover over each place the tool asks for (top-left corner and bottom-right corner of the drawing area, the "Closed" checkbox, the confirm button) and press F8.
3. Press **Overlay ON**. Select notes in the ENSO editor, then click a shape on the overlay.
   The tool opens the custom shape window, clicks the points for you and confirms.

- Calibrate again after you resize or move the ENSO window to another monitor.
- Shapes are saved in `%APPDATA%\ENSO Level Tool\shapes.json`.

## Rate difficulties

- New difficulties are named like `name_1.2x`, with their own audio (`audio_1.2x.mp3`, or `_nc` when the pitch changes too) and video.
  ENSO reads the song and video of each difficulty separately, so they play at the new speed.
- Note, shape, dead zone and flicker times, the preview start and beat0 are divided by the rate. BPM is multiplied. Shapes and HP/accuracy values stay the same.
- When the ENSO level editor exports, it writes the first difficulty's song into every difficulty.
  If you export a level that has rate difficulties from the editor, open that .ensz in **Rate** and export again. The rate difficulties are rebuilt from the base ones.

## Good to know

- Timings without a shape are saved as `[[solo_N]]`. The ENSO editor opens them, but the game refuses to import a level that still has them ("incomplete").
- The ENSO editor turns custom shapes with 1 to 4 notes into its own built-in shapes when it opens a file. Customs with 5 or more notes stay as they are.
- ENSO starts the music and the background video together at 0 seconds and has no video offset setting.
  When you add a video, the tool compares the video's sound with the level audio and trims the start or adds black frames so they match.
- Videos are converted to Theora (.ogv, no sound). Anything above 1080p or 60 fps is scaled down (you can change this in Settings).
- If the mapper name contains `enso`, the game refuses the level.

## Third-party software

The exe includes FFmpeg (GPL v3) and Python libraries. Their licenses (`THIRD_PARTY.md`, `FFMPEG_LICENSE.txt`) are included in the program folder.
