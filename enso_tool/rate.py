"""배속 버전 (osu! DT/HT 같은 1.2x, 0.8x 난이도) 만들기.

ENSO는 난이도(.enso)마다 song/video_bg 를 따로 읽는다 (ChartData.song_path, game.gd).
그래서 레벨 하나 안에 'hyper 1.2x' 난이도를 두고, 그 난이도만 배속 음원/영상을 쓰게 한다.
주의: ENSO 레벨 에디터로 다시 내보내면 모든 난이도가 첫 난이도의 음원으로 바뀐다.
"""
from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass

from . import media
from .chart import EnsoChart, _is_float, sanitize_difficulty_filename
from .level import Level, MediaFile

RATE_RE = re.compile(r"[ _](\d+(?:\.\d+)?)x$")
PRESETS = [0.7, 0.8, 0.9, 1.1, 1.2, 1.3, 1.5]
MIN_RATE, MAX_RATE = 0.5, 2.0


def label(rate: float) -> str:
    return f"{rate:g}x"


def is_rate_diff(name: str) -> bool:
    return bool(RATE_RE.search(name))


def base_diffs(level: Level) -> list[str]:
    return [n for n in level.diffs if not is_rate_diff(n)]


def rate_diff_name(base: str, rate: float) -> str:
    return sanitize_difficulty_filename(f"{base} {label(rate)}")


def _t(ms: float, rate: float) -> int:
    return max(0, int(round(float(ms) / rate)))


def scale_tail(tail: str, rate: float) -> str:
    """데드존/플리커: 시간과 지속 시간을 같이 줄이거나 늘린다."""
    out, section = [], ""
    for line in tail.splitlines():
        t = line.strip()
        if t.startswith("{") and t.endswith("}"):
            section = t[1:-1].strip()
        elif (section.startswith("deadzone_") or section == "flickers") and t.startswith("#"):
            tok = t[1:].split()
            if tok and _is_float(tok[0]):
                tok[0] = str(_t(tok[0], rate))
                if len(tok) >= 3:
                    parts = tok[2].split(",")
                    if section == "flickers" and len(parts) >= 2 and _is_float(parts[1]):
                        parts[1] = str(_t(parts[1], rate))
                    if section == "deadzone_trans" and len(parts) >= 7 and _is_float(parts[6]):
                        parts[6] = str(_t(parts[6], rate))
                    tok[2] = ",".join(parts)
                line = "#" + " ".join(tok)
        out.append(line)
    return "\n".join(out)


def scale_chart(chart: EnsoChart, rate: float) -> EnsoChart:
    c = chart.copy()
    for s in c.shapes:
        for p in s.points:
            if p.time is not None:
                p.time = _t(p.time, rate)
    c.tail = scale_tail(c.tail, rate)
    return c


def scaled_meta(level: Level, rate: float) -> dict[str, str]:
    from .chart import fmt_number
    meta = {
        "preview_start": str(_t(level.preview_start, rate)),
        "bpm": fmt_number(round(level.bpm * rate, 3)),
        "beat0": str(_t(level.beat0, rate)),
    }
    esp = level.extra_meta.get("end_song_position")
    if esp and _is_float(esp):
        meta["end_song_position"] = str(_t(esp, rate))
    return meta


@dataclass
class RateJob:
    rate: float
    keep_pitch: bool


def make_rate_versions(level: Level, bases: list[str], jobs: list[RateJob], *, max_fps: int = 60,
                       progress=None) -> list[str]:
    """level 에 배속 난이도를 추가(같은 이름이 있으면 새로 만듦)하고 만든 이름 목록을 돌려준다."""
    if level.audio is None:
        raise ValueError("This level has no audio")
    for j in jobs:
        if not (MIN_RATE <= j.rate <= MAX_RATE) or abs(j.rate - 1) < 1e-6:
            raise ValueError(f"Rate must be between {MIN_RATE}x and {MAX_RATE}x and not 1x: {j.rate}")
    made: list[str] = []
    steps = len(jobs) * (2 if level.video else 1)
    done = 0

    def report(frac_in_step=0.0, msg=None):
        if progress:
            progress((done + frac_in_step) / max(1, steps), msg)

    with tempfile.TemporaryDirectory() as d:
        src_a = os.path.join(d, "src" + (os.path.splitext(level.audio.name)[1] or ".mp3"))
        with open(src_a, "wb") as f:
            f.write(level.audio.data)
        src_v = None
        if level.video:
            src_v = os.path.join(d, "src.ogv")
            with open(src_v, "wb") as f:
                f.write(level.video.data)
        stem = os.path.splitext(level.audio.name)[0]
        for j in jobs:
            lab = label(j.rate)
            report(0, f"Making {lab} audio")
            a_name = f"{stem}_{lab}{'' if j.keep_pitch else '_nc'}.mp3"
            out_a = os.path.join(d, a_name)
            media.rate_audio(src_a, out_a, j.rate, j.keep_pitch)
            with open(out_a, "rb") as f:
                song = MediaFile(a_name, f.read())
            done += 1
            video = None
            if src_v:
                report(0, f"Making {lab} video")
                v_name = f"video_{lab}.ogv"
                out_v = os.path.join(d, v_name)
                media.rate_video(src_v, out_v, j.rate, max_fps=max_fps,
                                 progress=lambda fr: report(fr, None))
                with open(out_v, "rb") as f:
                    video = MediaFile(v_name, f.read())
                done += 1
            meta = scaled_meta(level, j.rate)
            for b in bases:
                name = rate_diff_name(b, j.rate)
                level.diffs[name] = scale_chart(level.diffs[b], j.rate)
                level.diff_media[name] = {"song": song, "video": video, "meta": dict(meta)}
                made.append(name)
    report(0, "Done")
    return made
