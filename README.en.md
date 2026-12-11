# ENSO Level Tool

[한국어](README.md) | **English** | [Bahasa Indonesia](README.id.md)

A Windows tool for building levels (.ensz) for the rhythm game **ENSO** while timing them in the osu! editor.
Notes in **column 1 (leftmost)** of an osu!mania map become ENSO timings, and you assign shapes in the ENSO level editor.
osu! standard, taiko and catch maps work too: circles and slider starts become timings (slider repeats and ends can be included in Settings), and spinners are skipped.

The program's interface is in Korean.

## Download

Get `ENSO-Level-Tool-win64.zip` from [Releases](../../releases), unzip it, and run `ENSO Level Tool.exe`.
On first launch, set your save folder and mapper name in the **설정 (Settings)** tab.

## Tabs

| Tab | Input | What it does |
| --- | --- | --- |
| 1. 새 레벨 (New level) | An osu! beatmap (.olz/.osz), an mp4, or an audio file | Imports title, image and audio. Fields osu! doesn't have (colors, difficulty values, etc.) are highlighted yellow so you can review them before creating the level |
| 2. 레벨 수정 (Edit level) | An existing .ensz (+ optional .olz) | Edit title, image, difficulty values, names and **order**, any number of shape colors, song end position; add or remove the video (sync is checked automatically); **merge** difficulties from other levels and **split** difficulties out |
| 3. 한 번에 만들기 (All in one) | An osu! standard beatmap (.olz/.osz) | Review level info → auto shapes per difficulty → export, all in one tab. Sliders become long notes |
| 4. 채보 넣기 (Insert chart) | An .ensz + an .olz edited in osu! | Imports column-1 timings per difficulty, keeping shapes whose timings only changed slightly |
| 5. 도형 (Shapes) | Draw, or pick from .ensz/.enso | Save your favourite custom shapes, make variants (flip/rotate/reverse), always-on-top overlay for ENSO |
| 6. 배속 (Rate) | Existing .ensz | Adds rate difficulties such as 1.2x or 0.8x inside the same level (audio, video and chart; choose pitch per rate) |
| 7. 자동 도형 (Auto shapes) | Existing .ensz | Places shapes on notes that have none, following statistics from well-made maps (fast streams become ㅡ, style learning, preview, reroll, lock) |
| 8. 설정 (Settings) | | Save folder, mapper name, default values, maximum video size |

Every export goes to `save folder/Title_YYYY-MM-DD_HHmm/` and contains the `.ensz` (for the game), the `.olz` (for editing in osu!)
and the audio (for video editing). All three use the exact same audio file, so timings and video stay in sync.

## Workflow

1. Create a level in **New level**.
2. Open the exported `.olz` in osu! lazer, place timings in column 1, and export it for editing (.olz).
3. In **Insert chart**, pick the exported `.ensz` and the `.olz` you just saved.
4. Load the new `.ensz` in the ENSO level editor, assign shapes, and export. Favourite shapes can be placed from the **Shapes** overlay.
   After exporting, import that .ensz again with **Import** on the game's main screen, otherwise the game's level list keeps the old copy.
5. For the video, put the exported audio at 0:00 on your editing timeline, export an mp4 **with sound**, and add it in **Edit level**.

## Merge and split difficulties (Edit level tab)

- **다른 레벨에서 난이도 가져오기… (Import difficulties from another level)**: adds difficulties from other .ensz files (several at once) to the open level.
  Level info (title, background, video, colors, BPM) and the audio come from the open level. Imported difficulties go to the bottom of the table; reorder with ▲▼ and export.
  - Clashing names get a suggestion such as `hard_2` (editable).
  - If the audio file differs, the tool compares the two sounds and shifts notes, dead zones and flickers by the measured offset. If it looks like a different song, you get a warning.
  - Difficulties with their own audio (rate difficulties) bring that audio along.
- **난이도 나누기… (Split difficulties)**: saves each chosen difficulty as its own level (`save folder/Title_나누기_date/Title [difficulty].ensz` + .olz).
  The split levels share the same title, so importing them into the game one by one overwrites each other. Edit them in the editor and merge them back.

## Shape overlay

1. In the **Shapes** tab, draw a shape (point order = note order) or import shapes from an existing .ensz/.enso.
   Open shape: N points = N-1 notes (the last point is the tail). Closed shape: N points = N notes.
2. **Calibrate**: in the ENSO editor set the inspector shape to Custom, select 3 notes and press D to open the custom shape panel.
   Hover the top-left and bottom-right corners of the drawing area, the 'closed' checkbox and the confirm button, pressing F8 on each.
3. **Overlay ON** opens an always-on-top window. Select notes in ENSO and click a shape in the overlay:
   the tool presses D and clicks the points in the custom shape panel for you, then confirms.
- Calibrate again after resizing the ENSO window. Shapes are stored in `%APPDATA%\ENSO Level Tool\shapes.json`.

## Rate difficulties

- Difficulties are named `name_1.2x`, with `audio_1.2x.mp3` (`_nc` when pitch changes) and `video_1.2x.ogv`.
  ENSO reads the song and video of each difficulty separately.
- Note, shape, dead zone and flicker times and durations, preview start and beat0 are divided by the rate; BPM is multiplied. Shape geometry and HP/judgement values stay the same.
- The ENSO level editor writes the same song into every difficulty when exporting. If you re-export a level with rate difficulties from the editor,
  open that .ensz in the **Rate** tab and export again; the rate difficulties are rebuilt from the base ones.

## Auto shapes

- **All in one (tab 3)**: circles become notes and sliders become ENSO long notes. A long note has a note at the slider start, each tick (SliderTickRate), each repeat and the end,
  and goes back and forth on one line (ㅡ ㅣ ↘ ↙) with `spam = note count`, the same format the editor writes when a line shape repeats.
- **Grouped notes**: notes packed tighter than their neighbours become one shape with the same note count.
  2 → L family, 3 → △ ▽ Z (U/∩ rarely), 4 → □, M or a long note (or two Ls when not very short), 5 → star or zigzag5,
  6 → six-point star or hexagon (or 3+3), 7+ → ㅡ stream or chunks of 4 and 3. ▽, M, star, zigzag5, six-point star and hexagon are also added to your shapes in tab 5.
- **Grouped notes before sliders** (tab 3, on by default): each difficulty gets a "group gap", the most common gap inside its grouped notes.
  A slider whose points are all that close becomes a shape with the same note count (together with the notes around it) instead of a long note.
  When a slider start (end) is that close to the note before (after) it, that point (and any tick that close to it) is cut off into the grouped shape; 2+ points left stay a long note, and a single point left becomes a 1-note ㅡ, ㅣ or diagonal.
  Grouped notes (2 to 6) are never taken by ㅡ build-up or wind-down, so 3 grouped notes always become one 3-note shape.
- **슬라이더를 도형으로** (sliders to shapes, tab 3 slider, 0 to 100%, default 30%): where sliders crowd (3+ long notes among the 6 nearby groups),
  some long notes become a shape with the same note count (3 points △ ▽ Z, 4 points □ M …). Long runs of sliders change more often; 7+ points stay long notes.
- **Stream to long note**: pick a stream row and press **이 연타 구간 롱노트로 / ㅡ로** to turn build-up, stream and wind-down into one long note (line back and forth, `spam = note count`).
  **모든 연타 롱노트로 / ㅡ로** switches every section at once. Other sections keep their shapes, and rerolling keeps the long note.
- **모인 3개는 △ ▽ Z S만** (on by default): 3 grouped notes never use U, ∩ or your own shapes. S is Z mirrored left to right and is also added to your shapes in tab 5. When on, 3-note shapes in fast parts (half a beat or faster) also never use U or ∩ (v0.6.8).
- **Streams keep one gap** (v0.6.6): a stream section is cut wherever the gap changes by more than 15%. 7+ notes at one gap are their own ㅡ section; 6 or fewer become a grouped-note shape.
  Build-up and wind-down only take notes at the same gap as the one into (out of) the stream, and when slower than the stream the **(느리면 도형)** box (on by default) turns them into one shape with the same note count.
  Stream to long note also covers only the same-gap stream part.
- **Same gap only** (v0.6.7): all notes are first cut into pieces wherever the gap changes by more than 25%. A note between two gaps joins the narrower side
  (218 218 109 109 → L + triangle). No shape crosses a piece, so every shape has one gap inside. Each piece is decided in this order: ① grouped notes ② ㅡ stream ③ build-up/wind-down ④ the rest.
  Slider long notes are also split where the gap changes (a single point left becomes a 1-note line). **전체 다시 뽑기** (reroll all) also re-picks which sliders become shapes.
- **Sliders follow the same-gap pieces** (v0.6.8): pieces are cut with slider points included, so a slider wider than the notes around it (e.g. a 1-beat slider inside a 1/2-beat rhythm) is not made a long note.
  Its points are grouped with their same-gap neighbours, and a grouped-note piece that a slider crosses becomes one shape.
- **Gap rules per difficulty** (v0.6.8, always on): the most common gap in each difficulty (stream insides not counted, 12% tolerance) is its main gap.
  A gap more than 25% **faster** is never cut into ㅡ/ㅣ singles: those notes always go into one shape (2–6) or a long note (7+).
  A gap more than 25% **slower** is always cut: no shape or long note crosses it (slow sliders become single notes).
- **Streams are long notes by default** (v0.6.8): a fast stream of 7+ becomes one ㅡ/ㅣ/diagonal long note. **이 연타 구간 롱노트로 / ㅡ로** switches one section back to ㅡ singles.
- **ㅡ stream / build-up / wind-down** can each be switched on or off, and **이 연타 구간 ㅡ 끄기/켜기** switches one stream section.
- **소개 글** (intro text): builds the Map Name / Mapped By / BPM / Length / Difficulty post and copies it. In tabs 2, 3 and 7.
  Difficulties use the same order and names as the game list (e.g. sj's_insane → Sj's Insane), and stars show two decimals like the game (v0.7.0).
- The default style comes from 6 well-made ENSO maps (1,246 shapes): how likely a shape ends at each gap, notes per shape
  (1 about 46%, 2 23%, 3 18%, 4 12%), shape frequency per note count, and how often the same shape repeats back to back (about 16%).
- Notes inside one shape are at least about 100ms apart. The **편하게↔빡세게** (easy↔hard) slider changes the mouse speed limit (1.6 to 3.0 px/ms),
  that minimum gap and the share of sharp corners. Spots that are too fast or dense are marked with ⚠.
- **Very fast streams** (7 notes or more) become 1-note ㅡ shapes, drawn by sliding the mouse one way while tapping Z.
  2 to 3 notes before a stream get ㅡ as a build-up and 2 notes after it get ㅡ as a wind-down, so you can see the stream coming and ending. Untick the option to use normal shapes.
- Fast triplets prefer flowing shapes such as triangles and Z; repeated rhythms reuse the same shape.
- **쓸 도형·비율 고르기…** (pick shapes and weights, v0.6.9): lists the game's built-in shapes and your shapes from tab 5. Only ticked shapes are used, and each has a weight (default 1, 0.1–3). At 0.1 a shape shows up about a tenth as often.
  Preset shapes such as ▽ or the six-point star are used only while they are in your tab 5 shapes. If every shape with some note count is off, those groups are split into counts you can use (e.g. 6 → 3+3). The choice is saved and shared by tabs 3 and 7.
  Tick the variants box to list flipped/rotated variants too. Long notes follow the ticked lines (ㅡ ㅣ ↘ ↙) and their weights.
- **스타일 배우기** (learn style): pick your own maps (.ensz, several allowed) and the next placement follows their statistics.
  Small samples are blended with the default style. **기본 스타일로** goes back to the default.
- **Several difficulties**: pick a difficulty, auto-place, press **이 난이도 저장** (save this difficulty), pick another difficulty (the table clears), place and save again,
  then press **출력** (export) once to put every saved difficulty into one .ensz. **저장 취소** (unsave) puts a difficulty back as it was.
- **Note**: when the ENSO level editor opens an .ensz, it turns custom shapes with 1 to 4 notes into built-in shapes
  (4 notes → □, 3 → U unless another matches, 2 → L, 1 → ㅡ/ㅣ). The game reads the file's points as written,
  so import the exported .ensz with the game's **Import** directly.
- **도형 복구** (restore shapes, tab 5): if the editor already changed them, pick the .ensz from before the editor and the one exported from the editor.
  Only shapes the editor changed on its own go back to your custom shapes, in a new folder. Shapes you changed yourself in the editor, or whose timing moved, stay as they are.

## Good to know

- Timings without a shape are saved as `[[solo_N]]`. The ENSO editor opens them, but the game's level import rejects them as incomplete.
- ENSO starts the music and the video together at 0 seconds and has no video offset setting, so the first video frame must line up with 0:00 of the audio.
  When you add a video, the tool compares the mp4's sound with the level audio and trims the start or adds black frames to fix any offset.
- Videos are converted to Theora (.ogv, no sound). Anything above 1080p/60fps is scaled down (configurable).
- If the mapper name contains `enso`, the game rejects the level.
- **Difficulty order** (v0.7.0): the game lists difficulties in .enso file name order. Set the order with ▲ / ▼ in tab 2 and the tool
  adds just enough `_` in front of file names to get it. The game turns `_` into spaces and trims leading spaces, so nothing shows on screen.
  Exporting from the ENSO editor collapses the `_` and can lose the order, so set it again in tab 2 after that. Names starting with a digit or symbol can't be ordered.
- **Shape colors**: any number of colors (up to 12 in the tool). Shapes take them in turn.

## Development

```
pip install -r requirements.txt pytest
python -m pytest
python -m enso_tool        # run the GUI (ffmpeg must be on PATH)
```

Pushing to `main` makes GitHub Actions run the tests, build the Windows exe, and publish it to Releases under the version in `enso_tool/__init__.py`. Bump the version to publish a new release.
