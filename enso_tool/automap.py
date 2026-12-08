"""자동 도형 배치.

게임 방식 (gameplay/game.gd, editor/drawing/draw.gd):
- 도형은 화면 어디에 그려도 되고 모양만 비교한다.
- 첫 노트에 누르고, 다음 노트마다 방향을 꺾는다. 열린 도형은 끝점까지 그리고 뗀다.
- 노트 N개 도형 = 점 N+1개 (닫힌 도형은 점 N개, 마지막에 첫 점으로 돌아감).

알고리즘:
1. 노트 묶기: 간격·강박·도형 크기 선호로 동적 계획법 (solo 노트만, 기존 도형 사이 구간별).
2. 도형 고르기: 마우스 속도·꺾임·앞 도형과의 흐름·커서 위치·반복을 점수로 매겨 빔 탐색.
판정 기준(속도/각도)은 게임 내부 값을 알 수 없어 추정치이며 난이도 슬라이더로 조절한다.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from .chart import EnsoChart, Point, Shape
from .shapes import CustomShape

BOX_PX = 260.0          # 플레이어가 도형을 그리는 대략적인 크기 (px)
MAX_NOTES = 6

# ENSO 기본 도형 (scripts/editor/level_creator/shape_library.gd)
BUILTIN = {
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
KOR = {"L": "ㄴ", "L90": "ㄱ", "L180": "」", "LFlip": "「", "U": "U", "UInv": "∩", "Square": "□", "Triangle": "△",
       "HLine": "ㅡ", "VLine": "ㅣ", "Diag": "↘", "DiagInv": "↙", "ZigZag": "Z"}


@dataclass
class Cand:
    key: str                 # 고유 키
    label: str               # 화면 표시 이름
    file_name: str           # .enso 블록 이름 (기본 도형은 그 이름, 아니면 custom)
    points: list[tuple[float, float]]   # 닫힌 도형은 마지막 중복 점 없이
    closed: bool
    kind: str                # builtin / variant / mine
    enabled: bool = True
    family: str = ""         # 원래 기본 도형 이름 (변형 포함)

    @property
    def notes(self) -> int:
        return len(self.points) if self.closed else len(self.points) - 1

    def segments(self) -> list[tuple[float, float]]:
        pts = self.points + ([self.points[0]] if self.closed else [])
        return [(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]

    @property
    def displacement(self) -> tuple[float, float]:
        if self.closed:
            return (0.0, 0.0)
        return (self.points[-1][0] - self.points[0][0], self.points[-1][1] - self.points[0][1])

    def shape_points(self) -> CustomShape:
        return CustomShape(self.label, [list(p) for p in self.points], self.closed)


def _norm_pts(pts):
    return [(round(float(x), 4), round(float(y), 4)) for x, y in pts]


def _builtin_cand(name, pts) -> Cand:
    pts = _norm_pts(pts)
    closed = len(pts) >= 3 and pts[0] == pts[-1]
    if closed:
        pts = pts[:-1]
    lab = name if KOR.get(name, name) == name else f"{KOR[name]} {name}"
    return Cand(f"b:{name}", lab, name.lower(), pts, closed, "builtin", family=name)


def _variants(c: Cand) -> list[Cand]:
    tfs = {
        "좌우": lambda x, y: (1 - x, y), "상하": lambda x, y: (x, 1 - y),
        "90°": lambda x, y: (1 - y, x), "180°": lambda x, y: (1 - x, 1 - y), "270°": lambda x, y: (y, 1 - x),
    }
    out = []
    for tn, f in tfs.items():
        for rev in (False, True):
            pts = [f(x, y) for x, y in c.points]
            if rev:
                pts = list(reversed(pts)) if not c.closed else [pts[0]] + list(reversed(pts[1:]))
            out.append(Cand(f"v:{c.key}:{tn}:{rev}", f"{c.label} {tn}{' 역' if rev else ''}", "custom",
                            _norm_pts(pts), c.closed, "variant", family=c.family))
    rev = list(reversed(c.points)) if not c.closed else [c.points[0]] + list(reversed(c.points[1:]))
    out.append(Cand(f"v:{c.key}:rev", f"{c.label} 역", "custom", _norm_pts(rev), c.closed, "variant",
                    family=c.family))
    return out


def candidates(my_shapes: list[CustomShape] | None = None, variants: bool = True) -> list[Cand]:
    out: list[Cand] = []
    seen = set()

    def add(c: Cand):
        sig = (c.closed, tuple(c.points))
        if c.closed:   # 닫힌 도형은 시작점/방향이 같으면 같은 것
            sig = (True, tuple(c.points))
        if sig in seen or c.notes < 1 or c.notes > MAX_NOTES:
            return
        seen.add(sig)
        out.append(c)

    base = [_builtin_cand(n, p) for n, p in BUILTIN.items()]
    for c in base:
        add(c)
    for i, s in enumerate(my_shapes or []):
        if s.notes >= 1:
            add(Cand(f"m:{i}:{s.name}", f"★ {s.name}", "custom", _norm_pts(s.points), s.closed, "mine"))
    if variants:
        for c in base:
            for v in _variants(c):
                add(v)
    return out


# --------------------------------------------------------------------- 설정
@dataclass
class Options:
    level: float = 0.5          # 0 편하게 ~ 1 빡세게
    repetition: float = 0.3     # 0 반복 싫음 ~ 1 반복 괜찮음
    seed: int = 0

    @property
    def vmax(self) -> float:    # 편하게 그릴 수 있는 마우스 속도 (px/ms)
        return 1.1 + 2.6 * self.level

    @property
    def min_corner_ms(self) -> float:
        return 150 - 85 * self.level


@dataclass
class Group:
    times: list[int]
    cand: Cand | None = None
    locked: bool = False
    fixed: bool = False          # 원래 있던 도형 (건드리지 않음)
    fixed_shape: Shape | None = None
    reason: str = ""

    @property
    def start(self) -> int:
        return self.times[0]


# --------------------------------------------------------------------- 1. 노트 묶기
def _phase_bonus(t: int, bpm: float, beat0: int) -> float:
    if bpm <= 0:
        return 0.0
    beat = 60000.0 / bpm
    pos = (t - beat0) / beat
    frac = pos - round(pos)
    if abs(frac) * beat < 25:
        return -0.45 - (0.45 if int(round(pos)) % 4 == 0 else 0.0)
    if abs(abs(frac) - 0.5) * beat < 25:
        return -0.1
    return 0.25


def segment_run(times: list[int], sizes: set[int], bpm: float, beat0: int, opt: Options,
                rng: random.Random) -> list[list[int]]:
    """연속된 solo 노트를 도형 단위로 묶는다."""
    n = len(times)
    if n == 0:
        return []
    beat = 60000.0 / bpm if bpm > 0 else 500.0
    size_cost = {1: 0.9, 2: 0.25, 3: 0.0, 4: 0.35, 5: 1.0, 6: 1.6}
    inf = float("inf")
    best = [inf] * (n + 1)
    back = [0] * (n + 1)
    best[0] = 0.0
    for i in range(n):
        if best[i] == inf:
            continue
        gb = times[i] - times[i - 1] if i > 0 else 10 ** 6
        for k in range(1, MAX_NOTES + 1):
            j = i + k
            if j > n:
                break
            if k not in sizes:
                continue
            gaps = [times[m + 1] - times[m] for m in range(i, j - 1)]
            ga = times[j] - times[j - 1] if j < n else 10 ** 6
            c = size_cost.get(k, 2.0)
            for g in gaps:
                if g > beat * 1.05:
                    c += 1.0 + 2.0 * (g / beat - 1)
                if g < opt.min_corner_ms * 0.55:
                    c += 4.0
            if gaps and gb < max(gaps) * 0.9:
                c += 1.4
            if gaps and ga < max(gaps) * 0.9 and j < n:
                c += 0.6
            if k == 1 and min(gb, ga) < 170:
                c += 1.6
            c += _phase_bonus(times[i], bpm, beat0)
            c += rng.uniform(0, 0.35)
            if best[i] + c < best[j]:
                best[j] = best[i] + c
                back[j] = i
    if best[n] == inf:          # 크기가 맞는 도형이 없으면 1개씩
        return [[t] for t in times]
    out, j = [], n
    while j > 0:
        i = back[j]
        out.append(times[i:j])
        j = i
    return list(reversed(out))


def make_groups(chart: EnsoChart, sizes: set[int], bpm: float, beat0: int, opt: Options,
                rng: random.Random) -> list[Group]:
    """기존 도형은 fixed 그룹으로, 그 사이 solo 노트는 묶어서 새 그룹으로."""
    fixed = [s for s in chart.shapes if not s.is_solo and s.times]
    solo = sorted(t for s in chart.shapes if s.is_solo for t in s.times)
    events: list[Group] = [Group(sorted(s.times), fixed=True, fixed_shape=s) for s in fixed]
    events.sort(key=lambda g: g.start)
    out: list[Group] = []
    run: list[int] = []
    fi = 0

    def flush():
        for g in segment_run(run, sizes, bpm, beat0, opt, rng):
            out.append(Group(g))
        run.clear()

    for t in solo:
        while fi < len(events) and events[fi].start <= t:
            flush()
            out.append(events[fi])
            fi += 1
        run.append(t)
    flush()
    out.extend(events[fi:])
    out.sort(key=lambda g: g.start)
    return out


# --------------------------------------------------------------------- 2. 도형 고르기
def _angle(a, b) -> float:
    la, lb = math.hypot(*a), math.hypot(*b)
    if la < 1e-9 or lb < 1e-9:
        return 0.0
    c = max(-1.0, min(1.0, (a[0] * b[0] + a[1] * b[1]) / (la * lb)))
    return math.degrees(math.acos(c))


def _sig(groups: list[Group], i: int, beat: float):
    g = groups[i]
    q = lambda ms: min(16, int(round(ms / beat * 4)))  # noqa: E731
    gb = g.times[0] - groups[i - 1].times[-1] if i > 0 else 10 ** 6
    return (len(g.times), tuple(q(b - a) for a, b in zip(g.times, g.times[1:])), q(gb))


@dataclass
class _State:
    cost: float
    pos: tuple[float, float]
    dir: tuple[float, float]
    picks: list = field(default_factory=list)


def cand_cost(c: Cand, times: list[int], gb: float, ga: float, opt: Options) -> tuple[float, str]:
    """도형 자체의 그리기 어려움 (흐름 제외). 이유 문자열도 돌려준다."""
    segs = c.segments()
    cost, reason = 0.0, ""
    vmax = opt.vmax
    fastest = 10 ** 9
    for i in range(len(times) - 1):
        dt = max(1, times[i + 1] - times[i])
        fastest = min(fastest, dt)
        v = math.hypot(*segs[i]) * BOX_PX / dt
        if v > vmax:
            cost += 6.0 * (v / vmax - 1) ** 2
            if v > vmax * 1.7:
                cost += 40
    # 마지막 선(끝점/닫기)은 다음 도형 전까지
    avail = max(60.0, min(ga, 900.0) * 0.85)
    v = math.hypot(*segs[-1]) * BOX_PX / avail
    if v > vmax:
        cost += 3.0 * (v / vmax - 1) ** 2
    # 꺾임: 너무 얕으면 게임이 못 알아보고, 빠를 때 급반전은 어렵다
    for i in range(1, len(times)):
        if i >= len(segs):
            break
        th = _angle(segs[i - 1], segs[i])
        dt = min(times[i] - times[i - 1], (times[i + 1] - times[i]) if i + 1 < len(times) else 10 ** 6)
        if th < 35:
            cost += 3.0
        if th > 125 and dt < 220:
            cost += (th - 125) / 55 * (220 - dt) / 110 * 2.2
        if dt < opt.min_corner_ms:
            cost += 1.5 * (opt.min_corner_ms - dt) / opt.min_corner_ms * (len(times) - 1)
    total_len = sum(math.hypot(*s) for s in segs)
    if fastest < 200 and len(times) >= 3:
        # 빠른 연타: 한 번에 날리듯 그리는 도형(삼각형, Z 등)이 좋다
        if c.family in ("Triangle", "ZigZag") or (c.kind == "mine" and len(times) == 3):
            cost -= 2.2
            reason = f"빠른 {len(times)}연타({fastest}ms) → 날리듯 그리는 도형"
        else:
            cost += 1.2 + (0.8 if total_len > 3.2 else 0.0)
    elif fastest < opt.min_corner_ms and not reason:
        reason = f"빠름({fastest}ms) → 쉬운 도형"
    if c.kind == "variant":
        cost += 0.25
    elif c.kind == "mine":
        cost -= 0.3
    return cost, reason


def choose(groups: list[Group], cands: list[Cand], bpm: float, opt: Options, rng: random.Random,
           beam: int = 10) -> None:
    """groups 의 cand 를 채운다 (fixed/locked 는 그대로)."""
    beat = 60000.0 / bpm if bpm > 0 else 500.0
    by_n: dict[int, list[Cand]] = {}
    for c in cands:
        if c.enabled:
            by_n.setdefault(c.notes, []).append(c)
    sigs = [_sig(groups, i, beat) for i in range(len(groups))]
    counterpart: dict[int, int] = {}
    last_seen: dict = {}
    for i in range(1, len(groups)):
        key = (sigs[i - 1], sigs[i])
        if key in last_seen:
            counterpart[i] = last_seen[key]
        last_seen[key] = i
    cache: dict = {}
    states = [_State(0.0, (0.0, 0.0), (1.0, 0.0), [])]
    rep_pen = 2.6 * (1 - opt.repetition) + 0.4
    for gi, g in enumerate(groups):
        gb = g.times[0] - groups[gi - 1].times[-1] if gi > 0 else 10 ** 6
        ga = groups[gi + 1].times[0] - g.times[-1] if gi + 1 < len(groups) else 10 ** 6
        if g.fixed:
            fs = g.fixed_shape
            pts = [(p.x, p.y) for p in fs.points if p.has_coords]
            disp = (0.0, 0.0) if fs.closed or len(pts) < 2 else (pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1])
            last_dir = (pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]) if len(pts) >= 2 else (1.0, 0.0)
            if fs.closed and len(pts) >= 2:
                last_dir = (pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1])
            for s in states:
                s.pos = (s.pos[0] + disp[0], s.pos[1] + disp[1])
                s.dir = last_dir
                s.picks = s.picks + [None]
            continue
        options = [g.cand] if (g.locked and g.cand) else by_n.get(len(g.times), [])
        if not options:
            for s in states:
                s.picks = s.picks + [None]
            continue
        flow_w = max(0.0, min(1.0, 1 - (gb - 160) / 650))
        nxt: list[_State] = []
        for s in states:
            for c in options:
                k = (c.key, tuple(g.times), gb, ga)
                if k not in cache:
                    cache[k] = cand_cost(c, g.times, gb, ga, opt)
                base, _ = cache[k]
                cost = s.cost + base
                segs = c.segments()
                # 흐름: 앞 도형이 끝난 방향에서 이어지는가
                phi = _angle(s.dir, segs[0])
                cost += flow_w * ((phi / 180) ** 2) * 2.4
                # 커서 위치가 화면 밖으로 밀려나지 않게
                d = c.displacement
                np_ = (s.pos[0] + d[0], s.pos[1] + d[1])
                over = max(0.0, max(abs(np_[0]), abs(np_[1])) - 1.0)
                cost += over * over * 3.0
                # 반복
                prev = [p for p in s.picks[-6:] if p is not None]
                if prev and prev[-1] is c:
                    cost += rep_pen
                    if len(prev) >= 2 and prev[-2] is c:
                        cost += rep_pen * 1.5
                cost += 0.35 * max(0, sum(1 for p in prev if p is c) - 1) * (1 - opt.repetition)
                if prev and prev[-1] is not c and prev[-1].family and prev[-1].family == c.family:
                    cost += rep_pen * 0.45          # 방향만 바꾼 같은 도형이 연달아 나오는 것도 조금 감점
                fam = sum(1 for p in prev if p.family and p.family == c.family)
                cost += 0.25 * max(0, fam - 2) * (1 - opt.repetition)
                # 비슷한 구간은 비슷한 패턴
                if gi in counterpart:
                    h = counterpart[gi]
                    if h < len(s.picks) and s.picks[h] is c:
                        cost -= 1.2 + 1.0 * opt.repetition
                cost += rng.uniform(0, 0.55)
                nxt.append(_State(cost, np_, segs[-1], s.picks + [c]))
        nxt.sort(key=lambda st: st.cost)
        # 같은 마지막 선택만 남지 않게 조금 섞어서 자른다
        kept, seen_last = [], {}
        for st in nxt:
            key = st.picks[-1].key
            if seen_last.get(key, 0) >= 3:
                continue
            seen_last[key] = seen_last.get(key, 0) + 1
            kept.append(st)
            if len(kept) >= beam:
                break
        states = kept or nxt[:beam]
    best = min(states, key=lambda st: st.cost)
    for gi, g in enumerate(groups):
        if g.fixed:
            g.reason = "원래 있던 도형"
            continue
        c = best.picks[gi]
        if c is None:
            g.cand, g.reason = None, "맞는 노트 수의 도형이 없어요"
            continue
        g.cand = c
        gb = g.times[0] - groups[gi - 1].times[-1] if gi > 0 else 10 ** 6
        ga = groups[gi + 1].times[0] - g.times[-1] if gi + 1 < len(groups) else 10 ** 6
        _, why = cand_cost(c, g.times, gb, ga, opt)
        if gi in counterpart and best.picks[counterpart[gi]] is c:
            why = "반복 구간 → 같은 도형" + (f" · {why}" if why else "")
        g.reason = why or ("흐름 이어짐" if gb < 600 else "")


def auto_map(chart: EnsoChart, cands: list[Cand], bpm: float, beat0: int, opt: Options) -> list[Group]:
    rng = random.Random(opt.seed)
    sizes = {c.notes for c in cands if c.enabled}
    groups = make_groups(chart, sizes, bpm, beat0, opt, rng)
    choose(groups, cands, bpm, opt, rng)
    return groups


def reroll(groups: list[Group], cands: list[Cand], bpm: float, opt: Options, only: set[int] | None = None) -> None:
    """묶음은 그대로, 도형만 다시 고른다. only 가 있으면 그 번호만 바꾼다."""
    saved = [g.locked for g in groups]
    if only is not None:
        for i, g in enumerate(groups):
            if i not in only and g.cand:
                g.locked = True
    choose(groups, cands, bpm, opt, random.Random(opt.seed))
    for g, lk in zip(groups, saved):
        g.locked = lk


def apply(chart: EnsoChart, groups: list[Group]) -> EnsoChart:
    """그룹 결과를 채보에 넣은 새 채보 (solo 중 도형이 정해진 것만 바뀜)."""
    out = chart.copy()
    used = {t for g in groups if not g.fixed and g.cand for t in g.times}
    keep = []
    for s in out.shapes:
        if s.is_solo:
            rest = [t for t in s.times if t not in used]
            if not rest:
                continue
            s.points = [p for p in s.points if p.time is None or p.time in rest]
        keep.append(s)
    for g in groups:
        if g.fixed or not g.cand:
            continue
        c = g.cand
        pts = [Point(x, y, t) for (x, y), t in zip(c.points, g.times)]
        if not c.closed:
            x, y = c.points[len(g.times)]
            pts.append(Point(x, y, None))
        keep.append(Shape(name=c.file_name, closed=c.closed, points=pts))
    out.shapes = sorted(keep, key=lambda s: s.first_time())
    return out
