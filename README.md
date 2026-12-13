# ENSO Level Tool en0.7.7v

A Windows tool for making levels (.ensz) for the rhythm game **ENSO** from osu! beatmaps, audio files or videos.
The notes of an osu! beatmap become ENSO timings. You then give those timings shapes in the ENSO level editor.

Any osu! mode works: **standard, taiko, catch and mania**. For each difficulty you choose how its notes convert
(which mania columns, what sliders, hold notes and spinners become).

For a step-by-step guide with pictures, see **TUTORIAL.pdf**.

## Install

1. Unzip `ENSO-Level-Tool-en0.7.7v.zip` anywhere, for example to your Desktop.
2. Open the `ENSO Level Tool` folder and run `ENSO Level Tool.exe`.
   Keep the exe inside its folder: it needs the other files next to it (ffmpeg is included, nothing else to install).
3. If Windows SmartScreen says "Windows protected your PC", click **More info → Run anyway**. The exe is not code-signed.
4. On first launch the **Settings** tab opens. Set your save folder and mapper name and press **Save settings**.

## Tabs

| Tab | Input | What it does |
| --- | --- | --- |
| 1. New level | An osu! beatmap (.osz/.olz), an mp4 video, or an audio file | Reads title, artist, background, audio and BPM, and turns the notes of the difficulties you pick into ENSO timings. Things osu! does not have (shape colors, difficulty values) are marked "Please check" |
| 2. Edit level | An existing .ensz | Change title, colors, images, song end, difficulty names, values and order, add or remove the background video (sync is checked automatically), add difficulties from other levels, split difficulties into separate levels, make a description text |
| 3. Rate | An existing .ensz | Adds faster or slower copies of difficulties inside the same level, such as 1.2x or 0.8x (audio, video and chart; pitch chosen per rate) |
| 4. Settings | | Save folder, mapper name, default difficulty values, default note conversion, maximum video size and fps |

## How osu! notes become ENSO notes

Press **Notes…** next to a difficulty in the "Choose difficulties" window. The result (note count) updates as you change things.

| osu! object | Choices |
| --- | --- |
| Circles, taiko hits, fruits, mania notes | one ENSO note each |
| Sliders, drumrolls, juice streams | start only / start, ticks, repeats and end as separate notes / one ENSO long note |
| mania hold notes | head only / head and tail as separate notes / one ENSO long note |
| Spinners, swells, banana showers | flicker / one note at the start / leave out |
| mania columns | use all columns or only the ones you tick |

- Notes closer together than the merge time (default 10 ms) become one note, so mania chords become a single ENSO note.
- A long note with other notes inside it is split into separate notes, because ENSO plays one note at a time.
- Set the defaults in **Settings**.

## Output

Every export makes a new folder `save folder/Title_YYYY-MM-DD_HHmm/` with:

- `.ensz`: the level, for the ENSO level editor and the game.
- `.mp3` (or the level's audio format): the level audio, for lining up a background video in a video editor.

## Workflow

1. Make a level in **New level** and export it.
2. Open the `.ensz` in the ENSO level editor, give the timings shapes, and export.
3. In the game, add the level with **Import** on the main screen.
   Every time you change the .ensz, import it again: the game keeps its own copy and does not see changes to your file.
4. Optional: add a background video in **Edit level**, or rate versions in **Rate**.

## Notes

- The game refuses levels that still have timings without shapes, and mapper names that contain `enso`.
- When the ENSO editor opens a file, it turns custom shapes with 1 to 4 notes into its own built-in shapes.
- Settings are saved in `%APPDATA%\ENSO Level Tool EN\settings.json`.
- Third-party licenses: see `THIRD_PARTY.md`.
