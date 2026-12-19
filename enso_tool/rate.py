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


def level_meta(level: Level) -> dict[str, str]:
    from .chart import fmt_number
    meta = {"preview_start": str(int(level.preview_start)), "bpm": fmt_number(round(level.bpm, 3)),
            "beat0": str(int(level.beat0))}
    if level.extra_meta.get("end_song_position"):
        meta["end_song_position"] = level.extra_meta["end_song_position"]
    return meta


def scale_meta(meta: dict[str, str], rate: float) -> dict[str, str]:
    from .chart import fmt_number
    out = {}
    for k in ("preview_start", "beat0", "end_song_position"):
        if meta.get(k) and _is_float(meta[k]):
            out[k] = str(_t(meta[k], rate))
    if meta.get("bpm") and _is_float(meta["bpm"]):
        out["bpm"] = fmt_number(round(float(meta["bpm"]) * rate, 3))
    return out


def scaled_meta(level: Level, rate: float) -> dict[str, str]:
    return scale_meta(level_meta(level), rate)


def diff_source(level: Level, name: str) -> tuple[MediaFile, MediaFile | None, dict[str, str]]:
    """난이도가 쓰는 음원, 영상, 메타. 커버처럼 자기 음원이 있으면 그것."""
    dm = level.diff_media.get(name)
    if dm and dm.get("song") is not None:
        meta = level_meta(level)
        meta.update({k: v for k, v in (dm.get("meta") or {}).items() if v})
        return dm["song"], dm.get("video"), meta
    return level.audio, level.video, level_meta(level)


@dataclass
class RateJob:
    rate: float
    keep_pitch: bool


def make_rate_versions(level: Level, bases: list[str], jobs: list[RateJob], *, max_fps: int = 60,
                       video_format: str = "mp4", progress=None) -> list[str]:
    """level 에 배속 난이도를 추가(같은 이름이 있으면 새로 만듦)하고 만든 이름 목록을 돌려준다.
    커버처럼 자기 음원·영상이 있는 난이도는 그 음원·영상으로 만든다."""
    if level.audio is None:
        raise ValueError("음원이 없는 레벨이에요")
    for j in jobs:
        if not (MIN_RATE <= j.rate <= MAX_RATE) or abs(j.rate - 1) < 1e-6:
            raise ValueError(f"배속은 {MIN_RATE}~{MAX_RATE}x 사이, 1x가 아니어야 해요: {j.rate}")
    # 같은 음원·영상·메타를 쓰는 난이도끼리 묶는다 (기본 음원 묶음이 먼저)
    groups: dict[tuple, dict] = {}
    for b in bases:
        song, video, meta = diff_source(level, b)
        key = (song.name, video.name if video else "", tuple(sorted(meta.items())))
        g = groups.setdefault(key, {"song": song, "video": video, "meta": meta, "bases": [],
                                    "main": song.name == level.audio.name and (video.name if video else "")
                                    == (level.video.name if level.video else "")})
        g["bases"].append(b)
    made: list[str] = []
    steps = sum(len(jobs) * (2 if g["video"] else 1) for g in groups.values())
    done = 0

    def report(frac_in_step=0.0, msg=None):
        if progress:
            progress((done + frac_in_step) / max(1, steps), msg)

    # 배속 난이도가 아닌 난이도가 쓰는 파일 이름 (예전 배속 파일은 새로 만들면 바뀌므로 빼고)
    taken = {mf.name for mf in (level.audio, level.bg, level.video) if mf}
    for n, dm in level.diff_media.items():
        if not is_rate_diff(n):
            taken |= {mf.name for mf in (dm.get("song"), dm.get("video")) if mf}
    used: set[str] = set()

    def fresh(name: str, main: bool) -> str:
        """커버 묶음 파일 이름이 다른 것과 겹치지 않게 (기본 묶음 이름은 예전과 같게)."""
        if not main and (name in used or name in taken):
            stem, ext = os.path.splitext(name)
            k = 2
            while f"{stem}_{k}{ext}" in used or f"{stem}_{k}{ext}" in taken:
                k += 1
            name = f"{stem}_{k}{ext}"
        used.add(name)
        return name

    with tempfile.TemporaryDirectory() as d:
        for gi, g in enumerate(sorted(groups.values(), key=lambda g: not g["main"])):
            song0, video0 = g["song"], g["video"]
            src_a = os.path.join(d, f"src{gi}" + (os.path.splitext(song0.name)[1] or ".mp3"))
            with open(src_a, "wb") as f:
                f.write(song0.data)
            src_v = None
            if video0:
                src_v = os.path.join(d, f"src{gi}" + (os.path.splitext(video0.name)[1] or ".mp4"))
                with open(src_v, "wb") as f:
                    f.write(video0.data)
            stem = os.path.splitext(song0.name)[0]
            vstem = "video" if g["main"] else os.path.splitext(video0.name)[0] if video0 else ""
            for j in jobs:
                lab = label(j.rate)
                report(0, f"{lab} 음원 만드는 중 ({song0.name})")
                a_name = fresh(f"{stem}_{lab}{'' if j.keep_pitch else '_nc'}.mp3", g["main"])
                out_a = os.path.join(d, a_name)
                media.rate_audio(src_a, out_a, j.rate, j.keep_pitch)
                with open(out_a, "rb") as f:
                    song = MediaFile(a_name, f.read())
                done += 1
                video = None
                if src_v:
                    report(0, f"{lab} 영상 만드는 중 ({video0.name})")
                    v_name = fresh(f"{vstem}_{lab}{media.video_ext(video_format)}", g["main"])
                    out_v = os.path.join(d, v_name)
                    media.rate_video(src_v, out_v, j.rate, fmt=video_format, max_fps=max_fps,
                                     progress=lambda fr: report(fr, None))
                    with open(out_v, "rb") as f:
                        video = MediaFile(v_name, f.read())
                    done += 1
                meta = scale_meta(g["meta"], j.rate)
                for b in g["bases"]:
                    name = rate_diff_name(b, j.rate)
                    level.diffs[name] = scale_chart(level.diffs[b], j.rate)
                    level.diff_media[name] = {"song": song, "video": video, "meta": dict(meta)}
                    made.append(name)
    report(0, "완료")
    return made
