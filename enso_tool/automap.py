"""자동 도형 배치.

게임 방식 (gameplay/game.gd, editor/drawing/draw.gd):
- 도형은 화면 어디에 그려도 되고 모양만 비교한다.
- 첫 노트에 누르고, 다음 노트마다 방향을 꺾는다. 열린 도형은 끝점까지 그리고 뗀다.
- 노트 N개 도형 = 점 N+1개 (닫힌 도형은 점 N개, 마지막에 첫 점으로 돌아감).

알고리즘 (v2, 잘 만든 맵 통계 = style.py 프로필 기반):
0. 아주 빠른 연타 구간은 ㅡ 1노트 도형으로 (마우스를 한쪽으로 밀며 Z 연타).
   그 앞 몇 노트는 ㅡ 빌드업, 뒤 몇 노트는 ㅡ 마무리.
1. 노트 묶기: 간격별 '끊김 확률'과 도형 크기 비율로 가장 그럴듯한 묶음을 동적 계획법으로.
   한 도형 안 노트 간격은 최소 간격(약 100ms) 이상.
2. 도형 고르기: 노트 수별 도형 빈도, 마우스 속도 한계, 날카로운 꺾임 비율,
   같은 도형 연속 비율, 비슷한 구간 같은 패턴을 점수로 빔 탐색.
판정 기준은 게임 내부 값을 알 수 없어 추정치이며 슬라이더로 조절한다.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from .chart import EnsoChart, Point, Shape
from . import style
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


def candidates(my_shapes: list[CustomShape] | None = None, variants: bool = False) -> list[Cand]:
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
STREAM_MIN = 4      # 이만큼 이상 빠르게 이어지면 ㅡ 연타
BUILD_N = 3         # 연타 앞 ㅡ 빌드업 노트 수
WIND_N = 2          # 연타 뒤 ㅡ 마무리 노트 수
NOISE_T = 1.0      # 도형 고르기 무작위 세기
# 참고 맵 6개를 solo 로 바꿔 다시 배치했을 때 크기 비율이 원래 맵과 같아지도록 맞춘 값
SIZE_ADJ: dict[int, float] = {1: -0.16, 2: -0.03, 3: 0.08, 4: 0.29, 5: 1.5, 6: 2.5}
TAG_STREAM, TAG_BUILD, TAG_WIND = "ㅡ 연타", "ㅡ 빌드업", "ㅡ 마무리"


@dataclass
class Options:
    level: float = 0.5          # 0 편하게 ~ 1 빡세게
    repetition: float = 0.3     # 0 반복 싫음 ~ 1 반복 괜찮음
    seed: int = 0
    profile: dict | None = None  # style.py 프로필 (None = 기본)
    streams: bool = True        # 빠른 연타를 ㅡ 로

    @property
    def prof(self) -> dict:
        return style.get(self.profile)

    @property
    def vmax(self) -> float:    # 편하게 그릴 수 있는 마우스 속도 (px/ms): 1.6 ~ 3.0
        return 1.6 + 1.4 * self.level

    @property
    def min_inner(self) -> float:
        """한 도형 안 노트 사이 최소 간격 (ms). 참고 맵 기준 약 110ms, 편하게일수록 넉넉하게."""
        return max(70.0, float(self.prof.get("min_inner", 110)) * (1.25 - 0.4 * self.level))

    @property
    def stream_ms(self) -> float:
        """이 간격 이하로 STREAM_MIN 개 이상 이어지면 ㅡ 연타 구간."""
        return max(self.min_inner + 15, 165 - 50 * self.level)

    @property
    def sharp_target(self) -> float:
        return min(0.6, self.prof["sharp"] * (0.4 + 1.2 * self.level))

    @property
    def repeat_target(self) -> float:
        return max(0.03, min(0.6, self.prof["repeat"] * (0.5 + 1.5 * self.repetition)))


@dataclass
class Group:
    times: list[int]
    cand: Cand | None = None
    locked: bool = False
    fixed: bool = False          # 원래 있던 도형 (건드리지 않음)
    fixed_shape: Shape | None = None
    reason: str = ""
    stream: str = ""             # ㅡ 연타 / ㅡ 빌드업 / ㅡ 마무리
    warn: str = ""

    @property
    def start(self) -> int:
        return self.times[0]


def _beat(bpm: float) -> float:
    return 60000.0 / bpm if bpm > 0 else 500.0


# --------------------------------------------------------------------- 0. ㅡ 연타 구간
def mark_streams(times: list[int], bpm: float, opt: Options) -> list[str]:
    """노트마다 '', ㅡ 연타, ㅡ 빌드업, ㅡ 마무리 중 하나."""
    n = len(times)
    tag = [""] * n
    if not opt.streams or n < STREAM_MIN:
        return tag
    beat = _beat(bpm)
    runs = []
    i = 0
    while i < n:
        j = i
        while j + 1 < n and times[j + 1] - times[j] <= opt.stream_ms:
            j += 1
        if j - i + 1 >= STREAM_MIN:
            runs.append((i, j))
            for k in range(i, j + 1):
                tag[k] = TAG_STREAM
        i = j + 1
    near = beat * 1.1
    for i, j in runs:
        k, c = i - 1, 0
        while k >= 0 and c < BUILD_N and not tag[k] and times[k + 1] - times[k] <= near:
            tag[k] = TAG_BUILD
            k, c = k - 1, c + 1
        k, c = j + 1, 0
        while k < n and c < WIND_N and not tag[k] and times[k] - times[k - 1] <= near:
            tag[k] = TAG_WIND
            k, c = k + 1, c + 1
    return tag


# --------------------------------------------------------------------- 1. 노트 묶기
def _phase_cost(t: int, bpm: float, beat0: int) -> float:
    """참고 맵 도형의 95%가 박 또는 반박에서 시작한다."""
    if bpm <= 0:
        return 0.0
    beat = 60000.0 / bpm
    pos = (t - beat0) / beat
    tol = min(25.0, beat * 0.06)
    frac = pos - round(pos)
    if abs(frac) * beat < tol:
        return -0.3 - (0.15 if int(round(pos)) % 4 == 0 else 0.0)
    if abs(abs(frac) - 0.5) * beat < tol:
        return -0.1
    return 1.2


def segment_run(times: list[int], sizes: set[int], bpm: float, beat0: int, opt: Options,
                rng: random.Random) -> list[list[int]]:
    """연속된 solo 노트를 도형 단위로 묶는다 (가장 그럴듯한 끊김 위치)."""
    n = len(times)
    if n == 0:
        return []
    prof = opt.prof
    beat = _beat(bpm)
    # 묶음은 끊김 확률만으로 정하고, 크기 비율은 참고 맵 결과에 맞춘 보정값(SIZE_ADJ)으로 맞춘다.
    # 배운 스타일이면 기본 프로필과의 크기 비율 차이만큼 더 밀어 준다.
    base = style.DEFAULT["size"]
    size_cost = {}
    for k in sizes:
        mine = max(0.002, float(prof["size"].get(str(k), 0.002)))
        size_cost[k] = SIZE_ADJ.get(k, 3.0) + math.log(max(0.002, float(base.get(str(k), 0.002))) / mine)
    brk = prof["brk"]
    gaps = [b - a for a, b in zip(times, times[1:])]
    refs = style.local_refs(gaps, beat / 2)

    def pb(m):      # times[m] 과 times[m+1] 사이에서 끊길 확률
        g = gaps[m]
        if g > beat * style.MAX_INNER_BEATS:
            return 0.995
        return min(0.995, max(0.005, brk[style.bucket(g, refs[m]) - 1]))

    inf = float("inf")
    best = [inf] * (n + 1)
    back = [0] * (n + 1)
    best[0] = 0.0
    for i in range(n):
        if best[i] == inf:
            continue
        inner = 0.0
        for k in range(1, MAX_NOTES + 1):
            j = i + k
            if j > n:
                break
            if k > 1:
                if gaps[j - 2] < opt.min_inner:
                    break                      # 이보다 길게 묶을 수 없다
                inner += -math.log(1 - pb(j - 2))
            if k not in size_cost:
                continue
            c = size_cost[k] + inner
            if j < n:
                c += -math.log(pb(j - 1))
            c += _phase_cost(times[i], bpm, beat0)
            c += rng.uniform(0, 0.4)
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


def hline_cand(cands: list[Cand]) -> Cand:
    for c in cands:
        if c.key == "b:HLine":
            return c
    return _builtin_cand("HLine", BUILTIN["HLine"])


def make_groups(chart: EnsoChart, sizes: set[int], bpm: float, beat0: int, opt: Options,
                rng: random.Random, hline: Cand | None = None) -> list[Group]:
    """기존 도형은 fixed 그룹으로, 그 사이 solo 노트는 ㅡ 연타를 먼저 떼고 나머지를 묶는다."""
    hline = hline or _builtin_cand("HLine", BUILTIN["HLine"])
    fixed = [s for s in chart.shapes if not s.is_solo and s.times]
    solo = sorted(set(t for s in chart.shapes if s.is_solo for t in s.times))
    events: list[Group] = [Group(sorted(s.times), fixed=True, fixed_shape=s) for s in fixed]
    events.sort(key=lambda g: g.start)
    out: list[Group] = []
    run: list[int] = []
    fi = 0

    def flush():
        tags = mark_streams(run, bpm, opt)
        free: list[int] = []
        for t, tg in zip(run, tags):
            if tg:
                for g in segment_run(free, sizes, bpm, beat0, opt, rng):
                    out.append(Group(g))
                free = []
                out.append(Group([t], cand=hline, stream=tg, reason=tg))
            else:
                free.append(t)
        for g in segment_run(free, sizes, bpm, beat0, opt, rng):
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
    return style.turn(a, b)


def _corners(c: Cand) -> tuple[int, int]:
    segs = c.segments()
    turns = [_angle(u, v) for u, v in zip(segs, segs[1:])]
    return sum(1 for t in turns if t >= style.SHARP_DEG), len(turns)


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
    sharp: int = 0
    corners: int = 0
    last: Cand | None = None
    last2: Cand | None = None
    recent: tuple = ()


def _speeds(c: Cand, times: list[int], ga: float) -> list[float]:
    segs = c.segments()
    out = []
    for i in range(len(times) - 1):
        dt = max(1, times[i + 1] - times[i])
        out.append(math.hypot(*segs[i]) * BOX_PX / dt)
    avail = max(60.0, min(ga, 900.0) * 0.85)    # 마지막 선(끝점/닫기)은 다음 도형 전까지
    out.append(math.hypot(*segs[-1]) * BOX_PX / avail)
    return out


def cand_cost(c: Cand, times: list[int], gb: float, ga: float, opt: Options) -> tuple[float, str]:
    """도형 자체의 점수 (낮을수록 좋음): 참고 맵 빈도 + 그리기 어려움. 이유 문자열도 돌려준다."""
    n = len(times)
    fam = opt.prof["fam"].get(str(n), {})
    if c.kind == "mine":
        f = max(fam.get("custom", 0.0), 0.12)
    else:
        f = max(fam.get(c.family, 0.0), 0.02)
    cost, reason = -math.log(f), ""
    if c.kind == "variant":
        cost += 0.8
    vmax = opt.vmax
    sp = _speeds(c, times, ga)
    for i, v in enumerate(sp):
        w = 3.0 if i == len(sp) - 1 else 6.0
        if v > vmax:
            cost += w * (v / vmax - 1) ** 2
            if v > vmax * 1.7 and i < len(sp) - 1:
                cost += 40
    segs = c.segments()
    for i in range(1, n):
        if i >= len(segs):
            break
        th = _angle(segs[i - 1], segs[i])
        dt = min(times[i] - times[i - 1], (times[i + 1] - times[i]) if i + 1 < n else 10 ** 6)
        if th < 35:
            cost += 3.0          # 너무 얕은 꺾임은 게임이 못 알아본다
        if th > 125 and dt < 220:
            cost += (th - 125) / 55 * (220 - dt) / 110 * 2.2
    fastest = min((b - a for a, b in zip(times, times[1:])), default=10 ** 6)
    fast = min(200.0, opt.stream_ms + 25)
    if fastest < fast and n == 3:
        # 빠른 3연타: 한 번에 날리듯 그리는 도형(삼각형, Z 등)이 좋다
        if c.family in ("Triangle", "ZigZag") or c.kind == "mine":
            cost -= 0.8
            reason = f"빠른 3연타({fastest}ms) → 날리듯 그리는 도형"
        else:
            cost += 0.5
    elif fastest < fast and n >= 4:
        cost += 0.8
    return cost, reason


def choose(groups: list[Group], cands: list[Cand], bpm: float, opt: Options, rng: random.Random,
           beam: int = 12) -> None:
    """groups 의 cand 를 채운다 (fixed/locked/ㅡ 연타 는 그대로)."""
    beat = _beat(bpm)
    by_n: dict[int, list[Cand]] = {}
    for c in cands:
        if c.enabled:
            by_n.setdefault(c.notes, []).append(c)
    sigs = [_sig(groups, i, beat) for i in range(len(groups))]
    counterpart: dict[int, int] = {}
    last_seen: dict = {}
    for i in range(1, len(groups)):
        if groups[i].stream or groups[i].fixed:
            continue
        key = (sigs[i - 1], sigs[i])
        if key in last_seen:
            counterpart[i] = last_seen[key]
        last_seen[key] = i
    cache: dict = {}
    corner_cache: dict = {}
    noise: dict = {}
    states = [_State(0.0, (0.0, 0.0), (1.0, 0.0), [])]
    T = opt.sharp_target
    R = opt.repeat_target
    same_cost = math.log((1 - R) / R)
    for gi, g in enumerate(groups):
        gb = g.times[0] - groups[gi - 1].times[-1] if gi > 0 else 10 ** 6
        ga = groups[gi + 1].times[0] - g.times[-1] if gi + 1 < len(groups) else 10 ** 6
        if g.fixed or (g.stream and not g.locked and g.cand):
            if g.fixed:
                fs = g.fixed_shape
                pts = [(p.x, p.y) for p in fs.points if p.has_coords]
                disp = (0.0, 0.0) if fs.closed or len(pts) < 2 else (pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1])
                last_dir = (pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]) if len(pts) >= 2 else (1.0, 0.0)
                if fs.closed and len(pts) >= 2:
                    last_dir = (pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1])
            else:       # ㅡ 연타: 마우스를 한쪽으로 밀며 연타하므로 위치는 따지지 않는다
                disp, last_dir = (0.0, 0.0), (1.0, 0.0)
            for s in states:
                s.pos = (max(-1.5, min(1.5, s.pos[0] + disp[0])), max(-1.5, min(1.5, s.pos[1] + disp[1])))
                s.dir = last_dir
                s.picks = s.picks + [None]
                s.last = s.last2 = None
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
                if c.key not in corner_cache:
                    corner_cache[c.key] = _corners(c)
                base, _ = cache[k]
                nsh, nc = corner_cache[c.key]
                cost = s.cost + base
                # 날카로운 꺾임 비율을 목표에 맞춘다 (슬라이더)
                sh2, co2 = s.sharp + nsh, s.corners + nc
                cost += 1.5 * (abs(sh2 - T * co2) - abs(s.sharp - T * s.corners))
                segs = c.segments()
                # 흐름 (참고 맵에서 약하게만 보임)
                phi = _angle(s.dir, segs[0])
                cost += flow_w * ((phi / 180) ** 2) * 0.6
                # 커서가 한쪽으로 너무 밀리지 않게 (약하게)
                d = c.displacement
                keep = math.exp(-min(gb, 5000) / 400.0)   # 쉬는 동안 손이 제자리로 돌아온다
                np_ = (s.pos[0] * keep + d[0], s.pos[1] * keep + d[1])
                over = max(0.0, max(abs(np_[0]), abs(np_[1])) - 1.5)
                cost += over * over
                # 같은 도형 연속: 참고 맵 비율(약 16%)에 맞춘다
                if s.last is not None:
                    same = (s.last.family and s.last.family == c.family) or s.last is c
                    if same:
                        cost += same_cost
                        if s.last2 is not None and s.last is c and s.last2 is c:
                            cost += 3.0
                cost += 0.4 * max(0, sum(1 for p in s.recent if p is c) - 2) * (1 - opt.repetition)
                # 비슷한 구간은 비슷한 패턴
                if gi in counterpart:
                    h = counterpart[gi]
                    if h < len(s.picks) and s.picks[h] is c:
                        cost -= 1.2 + 1.0 * opt.repetition
                # 무작위: 묶음·도형마다 한 번 뽑는 굼벨 잡음 → 참고 맵 빈도대로 고르게 된다
                nk = (gi, c.key)
                if nk not in noise:
                    noise[nk] = -math.log(-math.log(min(1 - 1e-9, max(1e-9, rng.random())))) * NOISE_T
                cost -= noise[nk]
                nxt.append(_State(cost, np_, segs[-1], s.picks + [c], sh2, co2, c, s.last,
                                  (s.recent + (c,))[-6:]))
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
        g.warn = ""
        if g.fixed:
            g.reason = "원래 있던 도형"
            continue
        if g.stream and not g.locked:
            g.reason = g.stream
            continue
        c = best.picks[gi]
        if c is None:
            g.cand, g.reason = None, "맞는 노트 수의 도형이 없어요"
            continue
        g.cand = c
        gb = g.times[0] - groups[gi - 1].times[-1] if gi > 0 else 10 ** 6
        ga = groups[gi + 1].times[0] - g.times[-1] if gi + 1 < len(groups) else 10 ** 6
        _, why = cand_cost(c, g.times, gb, ga, opt)
        if g.locked:
            g.reason = g.reason or "고정"
            continue
        elif gi in counterpart and best.picks[counterpart[gi]] is c:
            why = "반복 구간 → 같은 도형" + (f" · {why}" if why else "")
        g.reason = why
    mark_warnings(groups, opt)


def mark_warnings(groups: list[Group], opt: Options) -> int:
    """마우스가 너무 빨라야 하는 도형, 너무 빽빽한 구간에 ⚠ 표시. 표시한 수를 돌려준다."""
    times = sorted(t for g in groups for t in g.times)
    import bisect
    dens_lim = 7.0 + 5.0 * opt.level            # 초당 노트
    count = 0
    for gi, g in enumerate(groups):
        g.warn = ""
        if g.fixed or g.cand is None:
            continue
        if not g.stream:
            ga = groups[gi + 1].times[0] - g.times[-1] if gi + 1 < len(groups) else 10 ** 6
            sp = _speeds(g.cand, g.times, ga)[:-1]
            if sp and max(sp) > opt.vmax * 1.25:
                g.warn = f"⚠ 마우스가 빨라야 함 ({max(sp):.1f}px/ms)"
        lo = bisect.bisect_left(times, g.start - 1000)
        hi = bisect.bisect_right(times, g.start + 1000)
        dens = (hi - lo) / 2.0
        if not g.warn and not g.stream and dens > dens_lim:
            g.warn = f"⚠ 빽빽한 구간 (초당 {dens:.0f}노트)"
        if g.warn:
            count += 1
    return count


def auto_map(chart: EnsoChart, cands: list[Cand], bpm: float, beat0: int, opt: Options) -> list[Group]:
    rng = random.Random(opt.seed)
    sizes = {c.notes for c in cands if c.enabled}
    groups = make_groups(chart, sizes, bpm, beat0, opt, rng, hline_cand(cands))
    choose(groups, cands, bpm, opt, rng)
    return groups


def reroll(groups: list[Group], cands: list[Cand], bpm: float, opt: Options, only: set[int] | None = None) -> None:
    """묶음은 그대로, 도형만 다시 고른다. only 가 있으면 그 번호만 바꾼다."""
    saved = [g.locked for g in groups]
    if only is not None:
        for i, g in enumerate(groups):
            if i not in only and g.cand and not g.stream:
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
