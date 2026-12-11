"""채보 넣기 탭의 핵심 로직: osu! 난이도 → ENSO 난이도."""
from __future__ import annotations

from dataclasses import dataclass

from .chart import sanitize_difficulty_filename
from .level import Level
from .osu import OsuMap, find_file
from .timing import MergeReport, merge_timings

SKIP = "__skip__"
NEW = "__new__"


@dataclass
class Row:
    osu: OsuMap
    name: str          # ENSO 난이도 이름 (파일 이름)
    target: str        # 기존 난이도 이름, NEW, SKIP
    fresh: bool = False


def default_rows(level: Level, maps: list[OsuMap]) -> list[Row]:
    rows = []
    for m in maps:
        name = sanitize_difficulty_filename(m.version)
        target = name if name in level.diffs else NEW
        rows.append(Row(m, name, target))
    return rows


def audio_matches(level: Level, files: dict[str, bytes], maps: list[OsuMap]) -> bool | None:
    """olz 음원이 레벨 음원과 같은 파일인지. 확인할 수 없으면 None."""
    if not level.audio or not maps or not files:
        return None
    k = find_file(files, maps[0].audio_filename)
    if not k:
        return None
    return files[k] == level.audio.data


def preview(level: Level, rows: list[Row], tolerance: int) -> dict[str, MergeReport]:
    out = {}
    for r in rows:
        if r.target == SKIP:
            continue
        base = level.diffs.get(r.target) if r.target != NEW else None
        if base is None:
            from .chart import EnsoChart
            base = EnsoChart()
        _, rep = merge_timings(base, r.osu.timing_times(), tolerance=tolerance, fresh=r.fresh)
        out[r.name] = rep
    return out


def apply(level: Level, rows: list[Row], tolerance: int, default_values: dict | None = None,
          flicks_per_sec: float = 2.0) -> dict[str, MergeReport]:
    """level 을 직접 바꾼다. 이름 충돌 등은 ValueError."""
    names = [r.name for r in rows if r.target != SKIP]
    if len(set(names)) != len(names):
        raise ValueError("같은 이름의 난이도가 두 번 들어가요. 이름을 바꿔 주세요.")
    for r in rows:
        if r.target == NEW and r.name in level.diffs:
            raise ValueError(f"'{r.name}' 난이도가 이미 있어요. 기존 난이도에 넣거나 이름을 바꿔 주세요.")
    reports = {}
    for r in rows:
        if r.target == SKIP:
            continue
        if r.target == NEW:
            level.add_empty_diff(r.name, default_values)
            src = r.name
        else:
            src = r.target
            if r.name != r.target:
                src = level.rename_diff(r.target, r.name)
        merged, rep = merge_timings(level.diffs[src], r.osu.timing_times(), tolerance=tolerance, fresh=r.fresh)
        merged.add_flickers(r.osu.spinner_flickers(flicks_per_sec))     # 스피너 → 플리커 (없는 것만)
        level.diffs[src] = merged
        level.osu_templates[src] = r.osu
        reports[src] = rep
    # BPM / beat0 은 osu! 맵의 첫 빨간 줄을 따른다
    for r in rows:
        if r.target != SKIP and r.osu.bpm_beat0:
            bpm, beat0 = r.osu.bpm_beat0
            level.bpm, level.beat0 = round(bpm, 3), beat0
            break
    return reports
