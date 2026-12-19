"""난이도 합치기 / 나누기.

합치기: 기준 레벨에 다른 .ensz 의 난이도를 붙인다. 레벨 정보(제목, 배경, 영상, 색, BPM)는 기준 레벨 것.
음원이 다른 파일이면 소리를 비교해 어긋난 만큼 노트·데드존·플리커를 밀어 기준 음원에 맞춘다.
나누기: 한 레벨의 난이도를 하나씩 따로 된 레벨로 만든다 (음원·배속 음원은 그대로).
"""
from __future__ import annotations

import copy
import datetime as _dt
import os
import tempfile
from dataclasses import dataclass, field

from .chart import EnsoChart, fmt_number, sanitize_difficulty_filename
from .level import Level, MediaFile, _win_safe

MIN_CONFIDENCE = 0.5


@dataclass
class AudioCheck:
    same_file: bool
    offset_ms: int = 0              # 가져오는 난이도 시간에 더할 값 (기준 음원 시간 = t + offset)
    confidence: float | None = None  # 소리 비교 결과 (같은 파일이면 None)

    @property
    def reliable(self) -> bool:
        return self.same_file or (self.confidence or 0) >= MIN_CONFIDENCE

    def describe(self) -> str:
        if self.same_file:
            return "같은 음원 파일"
        if not self.reliable:
            return "음원이 달라요 (커버나 다른 곡 같아요)"
        if self.offset_ms == 0:
            return "음원 파일은 다르지만 소리가 맞아요"
        return f"음원이 {abs(self.offset_ms)}ms {'늦어요' if self.offset_ms < 0 else '빨라요'} → 노트를 {self.offset_ms:+d}ms 옮겨요"


def check_audio(base: Level, other: Level) -> AudioCheck:
    """other 의 음원이 base 음원과 얼마나 어긋났는지."""
    if base.audio is None or other.audio is None:
        return AudioCheck(False, 0, 0.0)
    if base.audio.data == other.audio.data:
        return AudioCheck(True)
    from . import media  # noqa: PLC0415 (ffmpeg 는 필요할 때만)
    with tempfile.TemporaryDirectory() as d:
        pa = os.path.join(d, "base" + (os.path.splitext(base.audio.name)[1] or ".mp3"))
        po = os.path.join(d, "other" + (os.path.splitext(other.audio.name)[1] or ".mp3"))
        with open(pa, "wb") as f:
            f.write(base.audio.data)
        with open(po, "wb") as f:
            f.write(other.audio.data)
        r = media.measure_sync(po, pa)      # + : other 소리가 base 보다 늦음
    off = -r.lag_ms if abs(r.lag_ms) > media.SYNC_FIX_THRESHOLD_MS // 2 else 0
    return AudioCheck(False, off if r.reliable else 0, r.confidence)


def shift_chart(c: EnsoChart, ms: int) -> None:
    """노트, 데드존, 플리커 시간을 ms 만큼 옮긴다."""
    if not ms:
        return
    for s in c.shapes:
        for p in s.points:
            if p.time is not None:
                p.time = max(0, p.time + ms)
    c.shift_tail(ms)


@dataclass
class Pick:
    name: str           # 가져오는 레벨 안의 난이도 이름
    new_name: str       # 합친 레벨에서 쓸 이름


@dataclass
class MergeResult:
    added: list[str] = field(default_factory=list)
    renamed_media: list[str] = field(default_factory=list)


def suggest_names(base: Level, other: Level, taken: set[str] | None = None) -> dict[str, str]:
    """겹치지 않는 이름 제안 (hard → hard_2)."""
    used = set(base.diffs) | set(taken or ())
    out = {}
    for n in other.diffs:
        b = sanitize_difficulty_filename(n).lstrip("_") or "difficulty"
        cand, k = b, 1
        while cand in used:
            k += 1
            cand = f"{b}_{k}"
        used.add(cand)
        out[n] = cand
    return out


def _media_names(level: Level) -> dict[str, bytes]:
    return {mf.name: mf.data for mf in level.media_files()}


def own_media(other: Level, name: str) -> dict:
    """커버/다른 곡으로 가져올 때 난이도가 들고 갈 음원·영상·메타."""
    dm = other.diff_media.get(name)
    if dm and dm.get("song") is not None:
        return dm
    meta = {"preview_start": str(int(other.preview_start)), "bpm": fmt_number(round(other.bpm, 3)),
            "beat0": str(int(other.beat0))}
    if other.extra_meta.get("end_song_position"):
        meta["end_song_position"] = other.extra_meta["end_song_position"]
    return {"song": other.audio, "video": other.video, "meta": meta}


def merge_into(base: Level, other: Level, picks: list[Pick], audio: AudioCheck,
               keep_own_media: bool = False) -> MergeResult:
    """other 의 난이도들을 base 끝에 붙인다.
    keep_own_media: 다른 곡/커버 — 난이도가 자기 음원·영상·BPM 등을 그대로 들고 온다 (노트는 안 옮김)."""
    names = [sanitize_difficulty_filename(p.new_name).lstrip("_") or "difficulty" for p in picks]
    if len(set(names)) != len(names):
        raise ValueError("가져오는 난이도 이름이 서로 겹쳐요")
    clash = [n for n in names if n in base.diffs]
    if clash:
        raise ValueError("이미 있는 난이도 이름이에요: " + ", ".join(clash))
    res = MergeResult()
    for p, new in zip(picks, names):
        c = other.diffs[p.name].copy()
        dm = own_media(other, p.name) if keep_own_media else other.diff_media.get(p.name)
        if dm:
            # 배속 난이도처럼 자기 음원이 따로 있으면 그 음원 기준이라 옮기지 않고 음원을 같이 가져온다
            dm = {"song": dm.get("song"), "video": dm.get("video"), "meta": dict(dm.get("meta") or {})}
            have = _media_names(base)
            for key in ("song", "video"):
                mf = dm.get(key)
                if mf is None:
                    continue
                if mf.name in have and have[mf.name] != mf.data:
                    stem, ext = os.path.splitext(mf.name)
                    k = 2
                    while f"{stem}_{k}{ext}" in have:
                        k += 1
                    mf = MediaFile(f"{stem}_{k}{ext}", mf.data)
                    res.renamed_media.append(mf.name)
                dm[key] = mf
                have[mf.name] = mf.data
            base.diff_media[new] = dm
        else:
            shift_chart(c, audio.offset_ms)
        base.diffs[new] = c
        if p.name in other.osu_templates and not audio.offset_ms and not keep_own_media:
            base.osu_templates[new] = other.osu_templates[p.name]
        res.added.append(new)
    # 상대 레벨의 도형 묶음(.ensh)도 같이 (같은 내용이면 하나만)
    have = {mf.name: mf.data for mf in base.extra_files}
    for mf in other.extra_files:
        if mf.data in have.values():
            continue
        name = mf.name
        if name in have:
            stem, ext = os.path.splitext(name)
            k = 2
            while f"{stem}_{k}{ext}" in have:
                k += 1
            name = f"{stem}_{k}{ext}"
        base.extra_files.append(MediaFile(name, mf.data))
        have[name] = mf.data
    return res


# ---------------------------------------------------------------- 나누기
def split_level(level: Level, names: list[str] | None = None) -> dict[str, Level]:
    """난이도 하나씩 든 레벨들. 레벨 정보와 음원은 그대로, 배속 난이도는 자기 음원도 같이."""
    out = {}
    for n in names or list(level.diffs):
        lv = copy.copy(level)
        lv.diffs = {n: level.diffs[n].copy()}
        lv.diff_media = {n: level.diff_media[n]} if n in level.diff_media else {}
        lv.osu_templates = {n: level.osu_templates[n]} if n in level.osu_templates else {}
        lv.extra_meta = dict(level.extra_meta)
        lv.colors = list(level.colors)
        lv.needs_check = set(level.needs_check)
        out[n] = lv
    return out


def export_split(level: Level, root: str, names: list[str] | None = None,
                 now: _dt.datetime | None = None) -> str:
    """root/<제목_나누기_YYYY-MM-DD_HHmm>/ 에 난이도마다 '제목 [난이도].ensz/.olz' + 음원 하나."""
    now = now or _dt.datetime.now()
    title = _win_safe(level.name) or "untitled"
    base = os.path.join(root, f"{title}_나누기_{now:%Y-%m-%d_%H%M}")
    path, k = base, 1
    while os.path.exists(path):
        k += 1
        path = f"{base}_{k}"
    parts = split_level(level, names)
    os.makedirs(path)
    for n, lv in parts.items():
        stem = _win_safe(f"{title} [{n}]")
        with open(os.path.join(path, stem + ".ensz"), "wb") as f:
            f.write(lv.to_ensz())
        with open(os.path.join(path, stem + ".olz"), "wb") as f:
            f.write(lv.to_olz())
    if level.audio:
        ext = os.path.splitext(level.audio.name)[1].lower() or ".mp3"
        with open(os.path.join(path, f"{title}{ext}"), "wb") as f:
            f.write(level.audio.data)
    return path
