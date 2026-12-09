"""도형 복구: ENSO 레벨 에디터가 바꿔 버린 커스텀 도형을 되돌린다.

ENSO 에디터(scripts/editor/level_creator/mapping.gd _import_chart_shape)는 ensz 를 불러올 때
spam 이 없는 노트 1~4개짜리 도형을 ShapeLibrary.infer_name 으로 무조건 기본 도형으로 바꾼다.
  4노트 → Square, 3노트 → Triangle/ZigZag/UInv/U 중 일치하는 것, 없으면 U,
  2노트 → L/L90/L180/LFlip 중 일치하는 것, 없으면 L,
  1노트 → Diag/DiagInv 일치, 아니면 세로로 더 길면 VLine, 아니면 HLine.
게임 플레이(chart_parser.gd)는 파일의 점을 그대로 쓰므로, 에디터를 거치기 전 파일의 점으로 되돌리면 된다.

되돌리는 조건 (모두 만족할 때만):
- 에디터 파일의 도형과 원본 도형의 노트 시간이 모두 같다 (±2ms).
- 원본 도형은 기본 도형과 모양이 다르다 (커스텀/변형).
- 에디터 파일의 도형이 '원본을 에디터가 바꾸면 나올 그 기본 도형'과 같다.
  → 에디터에서 직접 다른 도형으로 고친 것은 건드리지 않는다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .chart import EnsoChart, Point, Shape
from .level import Level

EPS = 1e-3
TIME_TOL = 2

POINTS = {
    "L": [(0, 0), (0, 1), (1, 1)],
    "L90": [(0, 0), (1, 0), (1, 1)],
    "L180": [(1, 0), (1, 1), (0, 1)],
    "LFlip": [(1, 0), (0, 0), (0, 1)],
    "U": [(0, 0), (0, 1), (1, 1), (1, 0)],
    "UInv": [(0, 1), (0, 0), (1, 0), (1, 1)],
    "Square": [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)],
    "Triangle": [(0.5, 0), (1, 1), (0, 1), (0.5, 0)],
    "HLine": [(0, 0.5), (1, 0.5)],
    "VLine": [(0.5, 0), (0.5, 1)],
    "Diag": [(0, 0), (1, 1)],
    "DiagInv": [(1, 0), (0, 1)],
    "ZigZag": [(0, 0), (1, 0), (0, 1), (1, 1)],
}


def _pts(s: Shape) -> list[tuple[float, float]]:
    """에디터가 보는 점 목록 (닫힌 도형은 마지막에 첫 점이 붙는다)."""
    p = [(p.x, p.y) for p in s.points if p.has_coords]
    if s.closed and len(p) >= 2 and not _same(p[0], p[-1]):
        p = p + [p[0]]
    return p


def _same(a, b) -> bool:
    return abs(a[0] - b[0]) < EPS and abs(a[1] - b[1]) < EPS


def matches(a, b) -> bool:
    return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))


def builtin_of(s: Shape) -> str:
    """모양이 기본 도형과 똑같으면 그 이름, 아니면 ''."""
    p = _pts(s)
    for name, q in POINTS.items():
        if matches(p, q):
            return name
    return ""


def infer_name(count: int, pts) -> str:
    """ENSO 에디터의 ShapeLibrary.infer_name 과 같은 결과."""
    if count == 4:
        return "Square"
    if count == 3:
        for c in ("Triangle", "ZigZag", "UInv", "U"):
            if matches(pts, POINTS[c]):
                return c
        return "U"
    if count == 2:
        for c in ("L", "L90", "L180", "LFlip"):
            if matches(pts, POINTS[c]):
                return c
        return "L"
    if count == 1:
        if matches(pts, POINTS["Diag"]):
            return "Diag"
        if matches(pts, POINTS["DiagInv"]):
            return "DiagInv"
        if len(pts) < 2:
            return "HLine"
        dx = max(abs(b[0] - a[0]) for a, b in zip(pts, pts[1:]))
        dy = max(abs(b[1] - a[1]) for a, b in zip(pts, pts[1:]))
        if matches(pts, POINTS["VLine"]) or dy > dx:
            return "VLine"
        return "HLine"
    return ""


def editor_changes(s: Shape) -> bool:
    """이 도형을 ENSO 에디터에서 열면 다른 모양으로 바뀌는가."""
    n = len(s.times)
    if s.is_solo or s.spam > 0 or not 1 <= n <= 4:
        return False
    return not matches(_pts(s), POINTS[infer_name(n, _pts(s))])


@dataclass
class DiffReport:
    edited: str
    source: str = ""
    restored: int = 0
    kept_changed: int = 0          # 원본은 커스텀이었지만 에디터에서 다른 도형으로 직접 고친 것
    examples: list[str] = field(default_factory=list)


def _times_key(times) -> tuple:
    return tuple(sorted(times))


def _find(orig_by_first: dict, times: list[int]) -> Shape | None:
    ts = sorted(times)
    for d in range(-TIME_TOL, TIME_TOL + 1):
        for s in orig_by_first.get(ts[0] + d, []):
            ot = sorted(s.times)
            if len(ot) == len(ts) and all(abs(a - b) <= TIME_TOL for a, b in zip(ot, ts)):
                return s
    return None


def _best_source(edited: EnsoChart, orig: Level) -> str:
    et = set(edited.all_times)
    best, score = "", -1.0
    for name, c in orig.diffs.items():
        ot = set(c.all_times)
        if not ot:
            continue
        sc = len(et & ot) / max(len(et | ot), 1)
        if sc > score:
            best, score = name, sc
    return best if score >= 0.5 else ""


def restore_chart(edited: EnsoChart, orig: EnsoChart, rep: DiffReport) -> EnsoChart:
    out = edited.copy()
    by_first: dict[int, list[Shape]] = {}
    for s in orig.shapes:
        if s.times and not s.is_solo:
            by_first.setdefault(min(s.times), []).append(s)
    for i, s in enumerate(out.shapes):
        if s.is_solo or not s.times or s.spam > 0:
            continue
        o = _find(by_first, s.times)
        if o is None or not editor_changes(o):
            continue
        want = infer_name(len(o.times), _pts(o))
        if builtin_of(s) != want:
            rep.kept_changed += 1
            continue
        times = sorted(s.times)
        pts = []
        k = 0
        for p in o.points:
            if p.time is not None:
                pts.append(Point(p.x, p.y, times[k], p.has_coords))
                k += 1
            else:
                pts.append(Point(p.x, p.y, None))
        out.shapes[i] = Shape(name="custom", closed=o.closed, spam=0, points=pts)
        rep.restored += 1
        if len(rep.examples) < 5:
            rep.examples.append(f"{times[0] // 60000}:{times[0] // 1000 % 60:02d}.{times[0] % 1000:03d} {want} → 커스텀")
    return out


def restore_level(edited: Level, orig: Level) -> list[DiffReport]:
    """edited 의 각 난이도에서 에디터가 바꾼 커스텀 도형을 orig 기준으로 되돌린다 (edited 를 바꾼다)."""
    reps = []
    for name in list(edited.diffs):
        rep = DiffReport(name)
        src = name if name in orig.diffs else _best_source(edited.diffs[name], orig)
        rep.source = src
        if src:
            edited.diffs[name] = restore_chart(edited.diffs[name], orig.diffs[src], rep)
        reps.append(rep)
    return reps


def count_at_risk(level: Level) -> dict[str, int]:
    """에디터에서 열면 바뀔 도형 수 (난이도별)."""
    return {n: sum(1 for s in c.shapes if editor_changes(s)) for n, c in level.diffs.items()}
