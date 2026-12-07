# ENSO Level Tool

[한국어](README.md) | **English** | [Bahasa Indonesia](README.id.md)

A Windows tool for building levels (.ensz) for the rhythm game **ENSO** while timing them in the osu! editor.
Notes in **column 1 (leftmost)** of an osu!mania map become ENSO timings, and you assign shapes in the ENSO level editor.

The program's interface is in Korean.

## Download

Get `ENSO-Level-Tool-win64.zip` from [Releases](../../releases), unzip it, and run `ENSO Level Tool.exe`.
On first launch, set your save folder and mapper name in the **설정 (Settings)** tab.

## Tabs

| Tab | Input | What it does |
| --- | --- | --- |
| 1. 새 레벨 (New level) | An osu! beatmap (.olz/.osz), an mp4, or an audio file | Imports title, image and audio. Fields osu! doesn't have (colors, difficulty values, etc.) are highlighted yellow so you can review them before creating the level |
| 2. 레벨 수정 (Edit level) | An existing .ensz (+ optional .olz) | Edit title, image, difficulty values and names; add or remove the video (sync is checked automatically) |
| 3. 채보 넣기 (Insert chart) | An .ensz + an .olz edited in osu! | Imports column-1 timings per difficulty, keeping shapes whose timings only changed slightly |
| 4. 설정 (Settings) | | Save folder, mapper name, default values, maximum video size |

Every export goes to `save folder/Title_YYYY-MM-DD_HHmm/` and contains the `.ensz` (for the game), the `.olz` (for editing in osu!)
and the audio (for video editing). All three use the exact same audio file, so timings and video stay in sync.

## Workflow

1. Create a level in **New level**.
2. Open the exported `.olz` in osu! lazer, place timings in column 1, and export it for editing (.olz).
3. In **Insert chart**, pick the exported `.ensz` and the `.olz` you just saved.
4. Load the new `.ensz` in the ENSO level editor, assign shapes, and export.
5. For the video, put the exported audio at 0:00 on your editing timeline, export an mp4 **with sound**, and add it in **Edit level**.

## Good to know

- Timings without a shape are saved as `[[solo_N]]`. The ENSO editor opens them, but the game's level import rejects them as incomplete.
- ENSO starts the music and the video together at 0 seconds and has no video offset setting, so the first video frame must line up with 0:00 of the audio.
  When you add a video, the tool compares the mp4's sound with the level audio and trims the start or adds black frames to fix any offset.
- Videos are converted to Theora (.ogv, no sound). Anything above 1080p/60fps is scaled down (configurable).
- If the mapper name contains `enso`, the game rejects the level.

## Development

```
pip install -r requirements.txt pytest
python -m pytest
python -m enso_tool        # run the GUI (ffmpeg must be on PATH)
```

Pushing to `main` makes GitHub Actions run the tests, build the Windows exe, and publish it to Releases under the version in `enso_tool/__init__.py`. Bump the version to publish a new release.
