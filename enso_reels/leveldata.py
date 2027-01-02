"""레벨 파일에서 릴스에 쓸 정보 꺼내기: 소개 글, 난이도·별, 커버, 음원."""
from __future__ import annotations

import io
import os
import zipfile

from enso_tool.chart import EnsoChart
from enso_tool.intro import make_intro
from enso_tool.level import Level


def level_from_folder(folder: str) -> Level:
    """게임이 풀어 둔 레벨 폴더 → Level (채보만, 음원·영상은 안 읽음)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in sorted(os.listdir(folder)):
            if f.lower().endswith(".enso"):
                z.write(os.path.join(folder, f), f)
    return Level.from_ensz(buf.getvalue())


def level_video(chart: dict) -> str:
    """플레이한 난이도의 배경 영상 파일 (없으면 "")."""
    path = chart.get("file") or ""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            name = (EnsoChart.parse(f.read()).get("video_bg") or "").strip()
    except (OSError, ValueError):
        return ""
    video = os.path.normpath(os.path.join(os.path.dirname(path), name))
    return video if name and os.path.isfile(video) else ""


def intro_for(chart: dict, handle: str) -> str:
    """소개 글 (레벨 도구와 같은 양식). 레벨 파일을 못 읽으면 플레이한 난이도만으로 만든다."""
    length = int(float(chart.get("length") or 0) * 1000)
    path = chart.get("file") or ""
    if path and os.path.isfile(path):
        try:
            return make_intro(level_from_folder(os.path.dirname(path)), handle, length or None)
        except Exception:  # noqa: BLE001  (소개 글 때문에 릴스까지 못 만들면 안 됨)
            pass
    from enso_tool.chart import format_overall, godot_capitalize
    from enso_tool.intro import _fmt_bpm, _length
    title = chart.get("title") or ""
    if chart.get("source"):
        title += f" - {chart['source']}"
    return "\n".join([
        f"**Map Name**: {title}", f"**Mapped By**: {handle or '@' + (chart.get('mapper') or '')}",
        f"**BPM**: {_fmt_bpm(float(chart.get('bpm') or 0))}", f"**Length**: {_length(length)}", "**Difficulty**:",
        f"- **{godot_capitalize(chart.get('diff') or '')}**: **{format_overall(float(chart.get('stars') or 0))}★**"])


def osu_intro(play) -> str:
    """osu! 맵의 소개 글 (레벨 도구와 같은 양식). 맵을 만든 사람은 그 맵의 제작자."""
    from enso_tool.intro import _length
    c = play.chart
    lines = [f"**Map Name**: {' - '.join(x for x in (c.get('title'), c.get('source')) if x)}",
             f"**Mapped By**: {c.get('mapper') or ''}"]
    if c.get("length"):                 # 숫자를 못 읽은 판은 이름까지만
        lines += [f"**BPM**: {round(c['bpm'] * play.rate)}", f"**Length**: {_length(int(c['length'] * 1000))}"]
    stars = f": **{play.stars_text}★**" if play.stars_text else ""
    return "\n".join([*lines, "**Difficulty**:", f"- **{play.diff_name}{play.more}**{stars}"])


def open_ensz(path: str) -> Level:
    with open(path, "rb") as f:
        return Level.from_ensz(f.read())


def chart_info(level: Level, diff: str, folder: str) -> dict:
    """ensz 의 난이도 하나 → 녹화 기록과 같은 모양의 곡 정보. 음원, 커버, 배경 영상은 folder 에 꺼내 둔다."""
    from enso_tool import media
    own = level.diff_media.get(diff) or {}
    meta = own.get("meta") or {}
    chart: EnsoChart = level.diffs[diff]
    song = own.get("song") or level.audio
    out = {"title": level.name, "source": level.source, "mapper": level.mapper,
           "bpm": float(meta.get("bpm") or level.bpm), "diff": level.file_stems()[diff], "stars": level.stars(diff),
           "notes": chart.note_count, "colors": list(level.colors),
           "preview": float(meta.get("preview_start") or level.preview_start) / 1000, "song": "", "length": 0.0,
           "end": chart.get_float("end_song_position") / 1000}
    if song is not None:
        out["song"] = os.path.join(folder, "song" + os.path.splitext(song.name)[1].lower())
        with open(out["song"], "wb") as f:
            f.write(song.data)
        try:
            out["length"] = media.audio_duration_ms(out["song"]) / 1000
        except Exception:  # noqa: BLE001
            pass
    if level.bg is not None:
        out["bg"] = os.path.join(folder, "cover" + os.path.splitext(level.bg.name)[1].lower())
        with open(out["bg"], "wb") as f:
            f.write(level.bg.data)
    video = own["video"] if "video" in own else level.video
    if video is not None:
        out["video"] = os.path.join(folder, "movie" + os.path.splitext(video.name)[1].lower())
        with open(out["video"], "wb") as f:
            f.write(video.data)
    return out
