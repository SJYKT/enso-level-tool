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

import copy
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
KOR = {"S": "S", "L": "ㄴ", "L90": "ㄱ", "L180": "」", "LFlip": "「", "U": "U", "UInv": "∩", "Square": "□", "Triangle": "△",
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
    spam: int = 0            # 롱노트(선 왕복): 노트 수
    weight: float = 1.0      # 사용 비율 (1 = 보통, 0.1 = 약 10분의 1만)

    @property
    def notes(self) -> int:
        if self.spam:
            return self.spam
        return len(self.points) if self.closed else len(self.points) - 1

    def segments(self) -> list[tuple[float, float]]:
        pts = self.all_points() + ([self.points[0]] if self.closed else [])
        return [(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]

    def all_points(self) -> list[tuple[float, float]]:
        """노트마다의 점 + 끝점. 롱노트는 두 끝을 왔다 갔다 한다 (ENSO 에디터의 반복과 같은 모양)."""
        if not self.spam:
            return self.points
        a, b = self.points[0], self.points[1]
        return [a if i % 2 == 0 else b for i in range(self.spam + 1)]

    @property
    def displacement(self) -> tuple[float, float]:
        if self.closed:
            return (0.0, 0.0)
        pts = self.all_points()
        return (pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1])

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


def _star(n_out: int, step: int, start_deg: float = -90.0) -> list[tuple[float, float]]:
    pts = []
    for i in range(n_out):
        a = math.radians(start_deg + 360.0 * ((i * step) % n_out) / n_out)
        pts.append((math.cos(a), math.sin(a)))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    return [((x - min(xs)) / w, (y - min(ys)) / h) for x, y in pts]


def _hexagon() -> list[tuple[float, float]]:
    return _star(6, 1)


def _star6() -> list[tuple[float, float]]:
    """한 붓 육각별: 위 → 오른쪽 아래 → 왼쪽 위 → 오른쪽 위 → 왼쪽 아래 → 아래 → (위로 닫힘)."""
    h = _hexagon()      # 0 위, 1 오른쪽 위, 2 오른쪽 아래, 3 아래, 4 왼쪽 아래, 5 왼쪽 위
    return [h[0], h[2], h[5], h[1], h[4], h[3]]


# 추천 커스텀 도형 (사용자 요청 v0.6): (이름, 표시, 점, 닫힘)
PRESETS = [
    ("TriInv", "▽ 역삼각형", [(0, 0), (1, 0), (0.5, 1)], True),
    ("M", "M", [(0, 1), (0, 0), (0.5, 0.6), (1, 0), (1, 1)], False),
    ("Star5", "☆ 별", _star(5, 2), True),
    ("ZigZag5", "Z 지그재그5", [(0, 0), (1, 0), (0, 0.5), (1, 0.5), (0, 1), (1, 1)], False),
    ("Star6", "✡ 육각별", _star6(), True),
    ("Hexagon", "⬡ 육각형", _hexagon(), True),
    ("S", "S S자", [(1, 0), (0, 0), (1, 1), (0, 1)], False),     # v0.6.5
]
LINES = ("HLine", "VLine", "Diag", "DiagInv")


def preset_shapes() -> list[CustomShape]:
    """4번 탭 '내 도형'에 넣을 추천 도형."""
    return [CustomShape(lab.split()[-1] if " " in lab else lab, [list(p) for p in _norm_pts(pts)], closed)
            for _, lab, pts, closed in PRESETS]


def _preset_cands() -> list[Cand]:
    return [Cand(f"p:{fam}", lab, "custom", _norm_pts(pts), closed, "preset", family=fam)
            for fam, lab, pts, closed in PRESETS]


def long_cand(family: str, n: int) -> Cand:
    """롱노트: 선(ㅡ ㅣ ↘ ↙)을 n 노트 동안 왔다 갔다 (spam = n)."""
    pts = _norm_pts(BUILTIN[family])
    return Cand(f"long:{family}:{n}", f"{KOR[family]} 롱노트×{n}", family.lower(), pts, False, "long",
                family=family, spam=n)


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


def _same_pts(a, b) -> bool:
    return len(a) == len(b) and all(abs(x1 - x2) < 2e-3 and abs(y1 - y2) < 2e-3 for (x1, y1), (x2, y2) in zip(a, b))


def preset_family(s: CustomShape) -> str | None:
    """내 도형이 추천 도형(▽, M, 별 …)과 같은 모양이면 그 이름."""
    pts = _norm_pts(s.points)
    for fam, _lab, ppts, closed in PRESETS:
        if bool(s.closed) == closed and _same_pts(pts, _norm_pts(ppts)):
            return fam
    return None


def mine_key(name: str) -> str:
    return f"m:{name}"


def candidates(my_shapes: list[CustomShape] | None = None, variants: bool = False) -> list[Cand]:
    """고를 수 있는 도형. my_shapes = 5번 탭 내 도형 (None 이면 추천 도형을 모두 넣은 기본 상태).
    추천 도형(▽, 육각별 …)은 내 도형에 있을 때만 후보가 된다."""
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
    if my_shapes is None:
        for c in _preset_cands():
            add(c)
    used_fam = set()
    for s in my_shapes or []:
        if s.notes < 1:
            continue
        fam = preset_family(s)
        if fam and fam not in used_fam:
            used_fam.add(fam)
            add(Cand(f"p:{fam}", f"★ {s.name}", "custom", _norm_pts(s.points), s.closed, "preset", family=fam))
        else:
            add(Cand(mine_key(s.name), f"★ {s.name}", "custom", _norm_pts(s.points), s.closed, "mine"))
    if variants:
        for c in base:
            for v in _variants(c):
                add(v)
    return out


# --------------------------------------------------------------------- 설정
STREAM_MIN = 7      # 이만큼 이상 빠르게 이어지면 ㅡ 연타 (6개 이하는 모인 노트 = 한 도형)
CLUSTER_RATIO = 1.6  # 앞뒤 간격이 안쪽 간격의 이 배 이상이면 '모인 노트'
CLUSTER_EVEN = 1.35  # 모인 노트 안 간격의 최대/최소
SPLIT_L_MS = 150     # 모인 4개를 ㄴ 두 개로 나눠도 되는 최소 간격
GAP_TOL = 1.1        # 난이도 '모인 간격'의 허용 오차 (10%)
GAP_VS_MEDIAN = 0.8  # 모인 간격이 난이도 보통 간격보다 이만큼은 좁아야 '모인 노트'
BUILD_N = 3         # 연타 앞 ㅡ 빌드업 노트 수
WIND_N = 2          # 연타 뒤 ㅡ 마무리 노트 수
NOISE_T = 1.0      # 도형 고르기 무작위 세기
WEIGHT_K = 1.35    # 사용 비율 세기 (반복 구간 맞추기 등이 섞여도 0.1 → 약 10분의 1이 되게 맞춤)
SAME_GAP = 1.25    # 간격이 이 배 넘게 바뀌면 '다른 박자' (1/4↔1/3박 = 1.33배는 나뉘고, 손으로 찍은 오차는 같게)
# 참고 맵 6개를 solo 로 바꿔 다시 배치했을 때 크기 비율이 원래 맵과 같아지도록 맞춘 값
SIZE_ADJ: dict[int, float] = {1: -0.16, 2: -0.03, 3: 0.08, 4: 0.29, 5: 1.5, 6: 2.5}
TAG_STREAM, TAG_BUILD, TAG_WIND = "ㅡ 연타", "ㅡ 빌드업", "ㅡ 마무리"
LONG_GAP_DEFAULT = 300.0   # 이보다 느린 슬라이더(쉬운 맵의 한 박 슬라이더 등)는 롱노트가 지루하니 도형으로
LONG_GAP_MAX = 800.0       # 막대 끝 = 모든 슬라이더 롱노트


@dataclass
class Options:
    level: float = 0.5          # 0 편하게 ~ 1 빡세게
    repetition: float = 0.3     # 0 반복 싫음 ~ 1 반복 괜찮음
    seed: int = 0
    profile: dict | None = None  # style.py 프로필 (None = 기본)
    streams: bool = True        # 빠른 연타를 ㅡ 로
    build: bool = True          # 연타 앞 ㅡ 빌드업
    wind: bool = True           # 연타 뒤 ㅡ 마무리
    stream_off: set = field(default_factory=set)   # 끈 연타 구간 (시작 시간)
    clusters: bool = True       # 모인 노트 = 노트 수와 같은 도형
    relong: bool = False        # 롱노트(선 spam) 모양도 다시 고르기 (한 번에 만들기 탭)
    cluster_first: bool = True  # 모인 노트를 슬라이더보다 먼저 (난이도별 모인 간격, 슬라이더 앞뒤 끊기)
    slider_shape: float = 0.3   # 슬라이더가 몰린 곳에서 롱노트 대신 같은 노트 수 도형으로 바꾸는 정도 (0~1)
    stream_long: set = field(default_factory=set)  # 롱노트로 바꾼 연타 구간 (시작 시간)
    stream_short: set = field(default_factory=set)  # ㅡ 연타로 둔 구간 (기본이 롱노트일 때)
    streams_long: bool = True   # 연타는 기본으로 롱노트 (ㅡ ㅣ 대각선 선 왕복)
    gap_rules: bool = True      # 난이도 기본 간격 기준: 빠른 간격은 절대 안 나누고, 느린 간격은 항상 나눈다
    tri_only: bool = True       # 모인 3개는 △ ▽ Z S 만 (U·∩·내 도형 안 씀)
    group_seed: int | None = None  # 묶음 나누기 난수 (None = seed). 전체 다시 뽑기는 seed 만 바꿔 묶음은 유지
    slow_build_shapes: bool = True  # 연타보다 느린 빌드업·마무리는 ㅡ 대신 같은 노트 수 도형
    stream_gap: float | None = None  # 연타 판정 (ms): 이 간격 이하로 7개 이상 이어져야 연타(롱노트). None = 자동
    line_gap: float | None = None    # 직선 판정 (ms): 이 간격 이하로 붙은 노트는 ㅡ ㅣ 한 노트 금지. None = 자동, 0 = 끔
    tri_keys: tuple | None = None    # 모인 3개에 쓸 도형 키 (None = △ ▽ Z S)
    split_long: bool = True          # 7점 이상 긴 슬라이더도 연타 판정보다 느리면 롱노트 대신 쪼개서 도형
    long_gap: float = LONG_GAP_MAX  # 롱노트 판정 (GUI 기본 300) (ms): 점 간격이 이보다 넓은 슬라이더는 롱노트 대신 일반 노트처럼 도형

    @property
    def tri_pool(self) -> dict | None:
        """모인 3개 도형 (tri_only 를 끄면 None = 모든 3노트 도형)."""
        if not self.tri_only:
            return None
        keys = TRI_ONLY_POOL if self.tri_keys is None else self.tri_keys
        return {k: 1.0 for k in keys} or None

    @property
    def tri_allows_u(self) -> bool:
        p = self.tri_pool
        return bool(p) and any(k in p for k in ("b:U", "b:UInv"))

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
    sid: int | None = None       # 연타 구간 번호 (시작 시간)
    was_sid: int | None = None   # 꺼 둔 연타 구간에 속한 묶음
    pool: dict | None = None     # 고를 수 있는 도형 키 → 가중치 (모인 노트, 롱노트)
    long: bool = False           # 슬라이더 롱노트
    why0: str = ""               # 묶을 때 정해진 이유 (모인 노트 등)
    long_sid: int | None = None  # 롱노트로 바꾼 연타 구간 번호
    no_u: bool = False           # 빠른 구간 3노트: U·∩ 안 씀 (△ ▽ Z S 등만)
    strict_sid: int | None = None  # 연타 판정 밖이라 롱노트 대신 쪼갠 연타 구간 번호
    yellow: bool = False         # 노란 글씨로 알려 줄 판정 (직선 판정 등)

    @property
    def start(self) -> int:
        return self.times[0]


def _beat(bpm: float) -> float:
    return 60000.0 / bpm if bpm > 0 else 500.0


# --------------------------------------------------------------------- 0. ㅡ 연타 구간
def fast_runs(times: list[int], opt: Options) -> list[tuple[int, int]]:
    """간격이 stream_ms 이하로 이어지는 구간 (노트 2개 이상)."""
    out, i, n = [], 0, len(times)
    while i < n:
        j = i
        while j + 1 < n and times[j + 1] - times[j] <= opt.stream_ms:
            j += 1
        if j > i:
            out.append((i, j))
        i = j + 1
    return out


def _same(a: float, b: float) -> bool:
    return max(a, b) <= min(a, b) * SAME_GAP


def same_gap_pieces(times: list[int], i: int, j: int) -> list[tuple[int, int]]:
    """times[i..j] 를 같은 간격끼리 조각낸다 [(a, b)] (b 포함). 간격이 바뀌는 곳에서 끊는다."""
    out, a = [], i
    while a <= j:
        b = a
        if b < j:
            ref = times[b + 1] - times[b]
            while b < j and _same(times[b + 1] - times[b], ref):
                b += 1
        out.append((a, b))
        a = b + 1
    return out


def stream_pieces(times: list[int], opt: Options) -> list[tuple[int, int]]:
    """빠른 구간을 같은 간격끼리 나눈 조각 중 STREAM_MIN 개 이상 = ㅡ 연타 구간."""
    return [(a, b) for i, j in fast_runs(times, opt) for a, b in same_gap_pieces(times, i, j)
            if b - a + 1 >= STREAM_MIN]


def lim_runs(times: list[int], lim: float | None) -> list[tuple[int, int]]:
    """lim(난이도 모인 간격) 이하로 이어지는 2~6개 묶음 [(i, j)]."""
    out: list[tuple[int, int]] = []
    if not lim:
        return out
    i, n = 0, len(times)
    while i < n:
        j = i
        while j + 1 < n and times[j + 1] - times[j] <= lim:
            j += 1
        if 2 <= j - i + 1 <= MAX_NOTES:
            out.append((i, j))
        i = j + 1
    return out


def gap_pieces(times: list[int], limit: float | None = None) -> list[tuple[int, int]]:
    """모든 노트를 같은 간격끼리 조각낸다 [(i, j)] (j 포함).
    간격이 SAME_GAP 배 넘게 바뀌면 끊고, 두 간격 사이의 경계 노트는 간격이 좁은 쪽에 붙는다
    (예: 218 218 109 109 → [0, 1] + [2, 3, 4] = ㄴ + 세모).
    limit: 느린 간격 기준. 혼자 남은 노트끼리 이 간격 안이면 같은 간격끼리 다시 묶는다."""
    out = _gap_pieces(times)
    if limit:
        out = _join_fast_singles(times, out, limit)
    return out


def _join_fast_singles(times, pieces, limit):
    """좁은 간격부터 묶고 남은 노트(혼자 남은 조각)끼리 다시 같은 간격으로 묶는다.
    간격이 다르면 절대 한 도형으로 묶지 않는다 (가장 위 규칙). limit 보다 먼 노트는 잇지 않는다 (느린 간격).
    그래도 짝이 없는 노트만 ㅡ ㅣ 한 노트."""
    out: list = []
    k = 0
    while k < len(pieces):
        i, j = pieces[k]
        if i != j:
            out.append((i, j))
            k += 1
            continue
        q = k       # 이어진 '혼자 남은 노트'들
        while q + 1 < len(pieces) and pieces[q + 1][0] == pieces[q + 1][1] and \
                times[pieces[q + 1][0]] - times[pieces[q][0]] <= limit:
            q += 1
        idx = [pieces[r][0] for r in range(k, q + 1)]
        sub = _gap_pieces([times[x] for x in idx]) if len(idx) > 1 else [(0, 0)]
        out += [(idx[a], idx[b]) for a, b in sub]
        k = q + 1
    return out


def _gap_pieces(times: list[int]) -> list[tuple[int, int]]:
    n = len(times)
    if n <= 1:
        return [(0, n - 1)] if n else []
    gaps = [times[k + 1] - times[k] for k in range(n - 1)]
    run_of, r, lo, hi = [0] * (n - 1), 0, gaps[0], gaps[0]
    for k, g in enumerate(gaps):
        if k and not (max(hi, g) <= min(lo, g) * SAME_GAP):
            r, lo, hi = r + 1, g, g
        lo, hi = min(lo, g), max(hi, g)
        run_of[k] = r
    owner = []
    for k in range(n):
        if k == 0:
            owner.append(run_of[0])
        elif k == n - 1:
            owner.append(run_of[-1])
        elif run_of[k - 1] == run_of[k]:
            owner.append(run_of[k])
        else:
            owner.append(run_of[k - 1] if gaps[k - 1] < gaps[k] else run_of[k])
    out, a = [], 0
    for k in range(1, n + 1):
        if k == n or owner[k] != owner[a]:
            out.append((a, k - 1))
            a = k
    return out


def _piece_gap(times, i, j) -> float:
    g = sorted(times[k + 1] - times[k] for k in range(i, j))
    return float(g[len(g) // 2]) if g else float("inf")


def is_long_section(opt: Options, sid) -> bool:
    return sid in opt.stream_long or (opt.streams_long and sid not in opt.stream_short)


@dataclass
class GapLevels:
    main: float     # 난이도에서 가장 많이 나오는 간격 (연타 안 간격 제외)
    fast: float     # 직선 판정: 이보다 가까운 같은 간격 노트가 있으면 ㅡ ㅣ 한 노트 금지 (자동 = 느린 간격 기준)
    slow: float     # 이보다 느리면 '느린 간격' (항상 나눈다)
    fast_auto: float = 0.0   # 자동 직선 판정 값 (기본 간격 ÷ 1.25). 연타·스피드 구간 판단은 이걸 쓴다


def gap_levels(times: list[int], opt: Options) -> GapLevels | None:
    """난이도 기준 간격. 오차 12% 안은 같은 간격, 연타 구간 안 간격은 뺀다."""
    ts = sorted(set(times))
    inside = {k for a, b in stream_pieces(ts, opt) for k in range(a, b)}
    gaps = sorted(ts[k + 1] - ts[k] for k in range(len(ts) - 1) if k not in inside and 0 < ts[k + 1] - ts[k] < 4000)
    if len(gaps) < 8:
        if opt.line_gap:
            return GapLevels(0.0, opt.line_gap + 0.5, float("inf"), 0.0)
        return None
    import bisect
    best, best_n = None, 0
    for g in sorted(set(round(x / 5) * 5 for x in gaps)):
        lo, hi = bisect.bisect_left(gaps, g / 1.12), bisect.bisect_right(gaps, g * 1.12)
        if hi - lo > best_n:
            best, best_n = gaps[lo:hi], hi - lo
    main = float(best[len(best) // 2])
    # 직선 판정 자동 = 느린 간격 기준까지: 이어 줄 같은 간격 노트가 있으면 ㅡ ㅣ 한 노트로 떼지 않는다
    lv = GapLevels(main, main * SAME_GAP, main * SAME_GAP, main / SAME_GAP)
    if opt.line_gap is not None:
        lv.fast = opt.line_gap + 0.5 if opt.line_gap > 0 else 0.0
        lv.slow = max(lv.slow, lv.fast)
    return lv


def auto_stream_ok(g: float, opt: Options, lv: GapLevels | None) -> bool:
    """자동 연타 판정: 연타 기준 간격 이하 또는 난이도 기준으로 빠른 간격."""
    return g <= opt.stream_ms or bool(lv and g < lv.fast_auto)


def stream_gap_ok(g: float, opt: Options, lv: GapLevels | None) -> bool:
    """연타(7개 이상 → 롱노트/ㅡ) 후보인가: 자동 기준 또는 사용자 연타 판정 이하."""
    return auto_stream_ok(g, opt, lv) or (opt.stream_gap is not None and g <= opt.stream_gap)


def strict_out(g: float, opt: Options) -> bool:
    """사용자 연타 판정보다 느려서 롱노트 대신 도형으로 쪼갤 연타인가."""
    return opt.stream_gap is not None and g > opt.stream_gap


def analyze_run(times: list[int], bpm: float, opt: Options, lim: float | None = None,
                lv: GapLevels | None = None):
    """연속된 solo 노트를 같은 간격 조각으로 나누고 조각마다 역할을 정한다.
    중요한 순서: ① ㅡ 연타(같은 간격 빠른 7개 이상) ② 모인 노트(양옆보다 좁은 2~6개) ③ 빌드업·마무리 ④ 나머지.
    돌려주는 것: 노트별 (태그, 연타 번호, 꺼 둔 연타 번호, 조각 번호), 도형으로 묶을 빌드업·마무리 [(i, j, 이름)],
    모인 노트 [(i, j)]."""
    n = len(times)
    tag: list[str] = [""] * n
    sid: list = [None] * n
    off: list = [None] * n
    pid: list = [0] * n
    bw: list = []
    clusters: list = []
    if n == 0:
        return tag, sid, off, pid, bw, clusters
    beat = _beat(bpm)
    near = beat * 1.1
    pieces = gap_pieces(times, lv.slow if lv else None)
    for p, (i, j) in enumerate(pieces):
        for k in range(i, j + 1):
            pid[k] = p
    role = [""] * len(pieces)
    # ① 연타
    for p, (i, j) in enumerate(pieces):
        g = _piece_gap(times, i, j)
        if j - i + 1 >= STREAM_MIN and stream_gap_ok(g, opt, lv):
            role[p] = "stream"      # 빠른 간격 7개 이상: 롱노트(기본) 또는 ㅡ 연타
    # ② 모인 노트
    if opt.clusters:
        for p, (i, j) in enumerate(pieces):
            size = j - i + 1
            if role[p] or not 2 <= size <= MAX_NOTES:
                continue
            if is_cluster_piece(times, i, j, bpm, opt, lim, lv):
                role[p] = "cluster"
                clusters.append((i, j))
    taken = [role[pid[k]] != "" for k in range(n)]

    def side(p, step, cap):
        """연타 조각 p 옆 조각에서 같은 간격으로 이어지는 노트 (빌드업·마무리)."""
        q = p + step
        if not 0 <= q < len(pieces) or role[q]:
            return [], 0
        i, j = pieces[p]
        qi, qj = pieces[q]
        edge = i if step < 0 else j
        k = qj if step < 0 else qi
        ref = abs(times[edge] - times[k])
        if ref > near:
            return [], 0
        got = []
        while qi <= k <= qj and len(got) < cap and not taken[k] and \
                _same(abs(times[k - step] - times[k]), ref):
            got.append(k)
            k += step
        return sorted(got), ref

    # ③ 빌드업·마무리 (연타가 켜진 구간만 ㅡ, 꺼 둔 구간은 표시만)
    for p, (i, j) in enumerate(pieces):
        if role[p] != "stream":
            continue
        key = times[i]
        before, gb = side(p, -1, BUILD_N)
        after, ga = side(p, +1, WIND_N)
        if not opt.streams or key in opt.stream_off:
            for k in before + list(range(i, j + 1)) + after:
                off[k] = key
            role[p] = "off"
            clusters.append((i, j))     # 꺼 둔 연타 = 모인 노트처럼 나눠 넣기
            continue
        for k in range(i, j + 1):
            tag[k], sid[k] = TAG_STREAM, key
        for part, gap, on, t, name in ((before, gb, opt.build, TAG_BUILD, "빌드업"),
                                       (after, ga, opt.wind, TAG_WIND, "마무리")):
            if not part or not on:
                continue
            for k in part:
                taken[k] = True
            if opt.slow_build_shapes and gap > opt.stream_ms:
                if not (lv and gap > lv.slow):      # 느린 간격이면 묶지 않고 한 노트씩
                    bw.append((part[0], part[-1], name))
                continue
            for k in part:
                tag[k], sid[k] = t, key
    return tag, sid, off, pid, bw, sorted(clusters)


# --------------------------------------------------------------------- 0-2. 모인 노트
def _even(gaps) -> bool:
    return bool(gaps) and max(gaps) <= min(gaps) * CLUSTER_EVEN


def find_clusters(times: list[int], taken: list[bool], opt: Options, beat: float = 500.0,
                  lim: float | None = None) -> list[tuple[int, int]]:
    """다른 노트보다 촘촘하게 모인 노트 묶음 [(i, j)] (j 포함).
    1) 빠르게 이어지는 2~6개 (또는 ㅡ 연타를 끈 7개 이상)
    2) lim(난이도 모인 간격) 이하로 이어지는 2~6개
    3) 간격이 고른 2~6개이고 앞뒤 간격이 안쪽보다 CLUSTER_RATIO 배 이상 넓은 것"""
    n = len(times)
    out: list[tuple[int, int]] = []
    used = list(taken)
    for ri, rj in fast_runs(times, opt):
        for i, j in same_gap_pieces(times, ri, rj):     # 같은 간격끼리만
            if j == i or any(used[k] for k in range(i, j + 1)):
                continue
            out.append((i, j))
            for k in range(i, j + 1):
                used[k] = True
    if lim:
        i = 0
        while i < n:
            j = i
            while j + 1 < n and not used[i] and not used[j + 1] and times[j + 1] - times[j] <= lim:
                j += 1
            if 2 <= j - i + 1 <= MAX_NOTES:
                out.append((i, j))
                for k in range(i, j + 1):
                    used[k] = True
            i = j + 1
    i = 0
    while i < n - 1:
        if used[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and not used[j + 1] and _even([times[k + 1] - times[k] for k in range(i, j + 1)]):
            j += 1
        size = j - i + 1
        if 2 <= size <= MAX_NOTES:
            inner = max(times[k + 1] - times[k] for k in range(i, j))
            before = times[i] - times[i - 1] if i > 0 else 10 ** 9
            after = times[j + 1] - times[j] if j + 1 < n else 10 ** 9
            if inner <= beat * 1.05 and before >= inner * CLUSTER_RATIO and after >= inner * CLUSTER_RATIO:
                out.append((i, j))
                for k in range(i, j + 1):
                    used[k] = True
                i = j + 1
                continue
        i += 1
    return sorted(out)


def cluster_gap(times: list[int], opt: Options, bpm: float, owner: dict | None = None) -> float | None:
    """난이도의 '모인 간격': 모인 노트 묶음 안 간격 중 가장 많이 나온 값 (없으면 None).
    owner: 시간 → 슬라이더 번호. 슬라이더 하나 안에서만 모인 묶음은 세지 않는다."""
    ts = sorted(set(times))
    if len(ts) < 3:
        return None
    owner = owner or {}
    clusters = find_clusters(ts, [False] * len(ts), opt, _beat(bpm))
    inner = [ts[k + 1] - ts[k] for i, j in clusters if j - i + 1 <= MAX_NOTES
             and not (owner.get(ts[i]) is not None and all(owner.get(ts[k]) == owner.get(ts[i])
                                                            for k in range(i, j + 1)))
             for k in range(i, j)]
    if not inner:
        return None
    best, best_n = None, 0
    for g in sorted(set(inner)):
        near = [x for x in inner if g <= x <= g * GAP_TOL]
        if len(near) > best_n:
            best, best_n = max(near), len(near)
    inside = {k for i, j in clusters for k in range(i, j)}
    gaps = sorted(ts[k + 1] - ts[k] for k in range(len(ts) - 1) if k not in inside)
    if not gaps:
        return None
    median = gaps[len(gaps) // 2]     # 모인 노트가 아닌 곳의 보통 간격
    if best is None or best > median * GAP_VS_MEDIAN:
        return None
    return float(best)


NO_U_FAMILIES = ("U", "UInv")


def is_speed(times: list[int], bpm: float, lv: "GapLevels | None" = None) -> bool:
    """스피드 구간인가: 안쪽 간격이 반 박 이하, 또는 난이도 기준으로 빠른 간격."""
    if len(times) < 2:
        return False
    g = max(b - a for a, b in zip(times, times[1:]))
    return g <= _beat(bpm) / 2 * 1.12 or bool(lv and g < lv.fast_auto)


LINE1_POOL = {"b:HLine": 1.0, "b:VLine": 1.0, "b:Diag": 0.5, "b:DiagInv": 0.5}


def is_cluster_piece(times: list[int], i: int, j: int, bpm: float, opt: Options, lim: float | None,
                     lv: GapLevels | None = None) -> bool:
    """같은 간격 조각 times[i..j] 가 '모인 노트'인가: 2~6개이고
    - 난이도 기준으로 빠른 간격이면 무조건 (빠른 간격은 나누지 않는다)
    - 느린 간격이면 아님 (느린 간격은 항상 나눈다)
    - 그 밖에는 한 박 이하 간격이면서 연타 기준 이하, 모인 간격 이하, 또는 양옆 간격이 1.6배 이상 넓을 때."""
    size = j - i + 1
    if not 2 <= size <= MAX_NOTES:
        return False
    g = _piece_gap(times, i, j)
    if lv and g < lv.fast_auto:
        return True
    if lv and g > lv.slow:
        return False
    if g > _beat(bpm) * 1.05:
        return False
    before = times[i] - times[i - 1] if i > 0 else 10 ** 9
    after = times[j + 1] - times[j] if j + 1 < len(times) else 10 ** 9
    return g <= opt.stream_ms or bool(lim and g <= lim) or \
        (before >= g * CLUSTER_RATIO and after >= g * CLUSTER_RATIO)


def cluster_release(longs: list[Shape], solo: list[int], fixed: list[int], bpm: float, opt: Options,
                    lim: float | None, lv: GapLevels | None = None) -> set:
    """슬라이더 점까지 모든 노트를 같은 간격 조각으로 나눠, 모인 노트 조각에 걸친 슬라이더 점을 풀어 준다.
    (모인 노트가 슬라이더보다 먼저. 슬라이더 하나 안에서만 모인 조각은 그대로 둔다.)"""
    owner = {t: k for k, sh in enumerate(longs) for t in sh.times}
    fixed_set = set(fixed)
    ts = sorted(set(solo) | set(owner) | fixed_set)
    out: set = set()
    for i, j in gap_pieces(ts, lv.slow if lv else None):
        part = ts[i:j + 1]
        if not any(t in owner for t in part) or any(t in fixed_set for t in part):
            continue
        if len({owner.get(t) for t in part}) == 1:      # 한 슬라이더 안에서만
            continue
        g = _piece_gap(ts, i, j)
        fast_run = len(part) >= STREAM_MIN and stream_gap_ok(g, opt, lv)
        if fast_run or is_cluster_piece(ts, i, j, bpm, opt, lim, lv):
            out.update(t for t in part if t in owner)
    return out


def split_sliders(longs: list[Shape], free: list[int], fixed: list[int], lim: float | None):
    """슬라이더(롱노트)를 모인 노트 기준으로 나눈다.
    → [(원래 도형, 남는 롱노트 시간, 끊은 쪽 설명)], 풀어 준 시간들.
    - 점 사이가 모두 모인 간격이면 통째로 풀어서 모인 노트로
    - 앞(뒤) 노트와 모인 간격이면 시작(끝) 한 칸을 떼어 모인 노트로"""
    longs = sorted(longs, key=lambda s: min(s.times))
    out, released = [], []
    if not lim:
        return [(s, sorted(s.times), "") for s in longs], released
    free_set = set(free)
    for s in longs:
        free_set.update(s.times)
    alltimes = sorted(set(free) | set(fixed) | {t for s in longs for t in s.times})
    import bisect

    def neighbour(t, side):
        k = bisect.bisect_left(alltimes, t)
        k = k - 1 if side < 0 else k + 1
        return alltimes[k] if 0 <= k < len(alltimes) else None

    for s in longs:
        ts = sorted(s.times)
        if all(b - a <= lim for a, b in zip(ts, ts[1:])):
            released += ts
            out.append((s, [], "모인 간격 슬라이더"))
            continue
        p, q = neighbour(ts[0], -1), neighbour(ts[-1], +1)
        cut_h = p is not None and p in free_set and ts[0] - p <= lim
        cut_t = q is not None and q in free_set and q - ts[-1] <= lim
        # 떼어 낸 점과 모인 간격으로 이어진 점(틱·끝 등)도 같이 떼어 모인 노트에 넣는다
        h = 0
        if cut_h:
            h = 1
            while h < len(ts) and ts[h] - ts[h - 1] <= lim:
                h += 1
        t = 0
        if cut_t:
            t = 1
            while t < len(ts) - h and ts[-t] - ts[-t - 1] <= lim:
                t += 1
        rest = ts[h: len(ts) - t]
        released += ts[:h] + (ts[len(ts) - t:] if t else [])
        why = {(True, True): "앞뒤 끊음", (True, False): "앞 끊음", (False, True): "끝 끊음"}.get((cut_h, cut_t), "")
        out.append((s, rest, why))
    return out, sorted(released)


def _chunks(n: int) -> list[int]:
    """7개 이상을 4·3개 덩어리로 (7 → 4+3, 8 → 4+4, 9 → 3+3+3 …)."""
    out = []
    while n > 0:
        if n <= 4:
            out.append(n)
            break
        if n % 3 == 0:
            out.append(3)
            n -= 3
        else:
            out.append(4)
            n -= 4
    return out


TRI_ONLY_POOL = {"b:Triangle": 1, "p:TriInv": 1, "b:ZigZag": 1, "p:S": 1}


def cluster_pool(n: int, tri: dict | bool | None = None) -> dict:
    """모인 노트 n개에 쓸 도형과 가중치 (사용자 지정 규칙). tri = 모인 3개 도형 (True = △ ▽ Z S)."""
    if n == 3 and tri:
        return dict(TRI_ONLY_POOL) if tri is True else dict(tri)
    if n == 1:
        return {"b:HLine": 1, "b:VLine": 1, "b:Diag": 0.3, "b:DiagInv": 0.3, "mine": 0.5}
    if n == 2:
        return {"b:L": 1, "b:L90": 1, "b:L180": 1, "b:LFlip": 1, "mine": 0.8}
    if n == 3:     # U/∩ 는 빠르면 그리기 힘들어서 조금만
        return {"b:Triangle": 1, "p:TriInv": 1, "b:ZigZag": 1, "p:S": 1, "b:U": 0.1, "b:UInv": 0.1, "mine": 0.8}
    if n == 4:
        return {"b:Square": 1, "p:M": 1, "long:HLine:4": 0.2, "long:VLine:4": 0.2, "long:Diag:4": 0.1,
                "long:DiagInv:4": 0.1, "mine": 0.8}
    if n == 5:
        return {"p:Star5": 1, "p:ZigZag5": 1, "mine": 0.8}
    return {"p:Star6": 1, "p:Hexagon": 1, "mine": 0.8}


LONG_POOL = {"HLine": 1.0, "VLine": 1.0, "Diag": 0.5, "DiagInv": 0.5}
CROWD_WIN = 3        # 앞뒤 이만큼의 묶음 (총 6개)을 보고
CROWD_MIN = 3        # 그중 롱노트가 이만큼 이상이면 '슬라이더가 몰린 곳'
SLIDER_SHAPE_MAX = 0.9


def slider_shape_share(groups: list[Group], gi: int, opt: Options) -> float:
    """gi 번 롱노트를 같은 노트 수 도형으로 바꿀 비율 (몰린 곳만, 연달아 이어질수록 높게)."""
    g = groups[gi]
    if not g.long or g.long_sid is not None or opt.slider_shape <= 0 or not 2 <= len(g.times) <= MAX_NOTES:
        return 0.0
    near = [groups[k] for k in range(max(0, gi - CROWD_WIN), min(len(groups), gi + CROWD_WIN + 1)) if k != gi]
    k = sum(1 for x in near if x.long)
    if k < CROWD_MIN:
        return 0.0
    f = min(1.0, 0.5 + 0.17 * (k - CROWD_MIN))
    if 0 < gi < len(groups) - 1 and groups[gi - 1].long and groups[gi + 1].long:
        f = min(1.0, f + 0.3)
    return min(SLIDER_SHAPE_MAX, opt.slider_shape * f)


def long_pool(groups: list[Group], gi: int, opt: Options) -> dict:
    """롱노트 그룹이 고를 수 있는 것: 롱노트 (1-p) + 같은 노트 수 도형 (p)."""
    g = groups[gi]
    p = slider_shape_share(groups, gi, opt)
    if p <= 0:
        return g.pool
    lt = sum(g.pool.values()) or 1.0
    shapes = {k: w for k, w in cluster_pool(len(g.times), opt.tri_pool).items() if not k.startswith("long:")}
    st = sum(shapes.values()) or 1.0
    out = {k: w / lt * (1 - p) for k, w in g.pool.items()}
    out.update({k: w / st * p for k, w in shapes.items()})
    return out


STRICT_SIZES = {2: 1.0, 3: 2.0, 4: 2.0, 5: 0.6, 6: 1.0}


def strict_sizes(n: int, rng: random.Random) -> list[int]:
    """빡센 연타: n개를 2~6개 덩어리로 아무렇게나 (1개 남는 일 없이)."""
    out, rem = [], n
    while rem > 0:
        if 2 <= rem <= 6 and (rem <= 3 or rng.random() < 0.35):
            out.append(rem)
            break
        ok = [k for k in STRICT_SIZES if k <= rem and rem - k != 1]
        k = rng.choices(ok, weights=[STRICT_SIZES[x] for x in ok])[0]
        out.append(k)
        rem -= k
    return out


def cluster_groups(ts: list[int], rng: random.Random, why: str, tri: dict | bool | None = None) -> list[Group]:
    """모인 노트 → 노트 수와 같은 도형 하나 (가끔 나누기)."""
    n = len(ts)
    gaps = [b - a for a, b in zip(ts, ts[1:])]
    if n == 4 and min(gaps) >= SPLIT_L_MS and rng.random() < 0.3:
        sizes = [2, 2]
    elif n == 6 and rng.random() < 0.35:
        sizes = [3, 3]
    elif n > MAX_NOTES:
        sizes = _chunks(n)
    else:
        sizes = [n]
    out, k = [], 0
    for sz in sizes:
        part = ts[k:k + sz]
        k += sz
        label = why if len(sizes) == 1 else f"모인 {n}개 → {'+'.join(map(str, sizes))}로 나눔"
        out.append(Group(part, pool=cluster_pool(sz, tri), reason=label, why0=label))
    return out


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
                rng: random.Random, no_single: bool = False, extra: dict | None = None) -> list[list[int]]:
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
            if k not in size_cost or (no_single and k == 1 and n > 1):
                continue
            c = size_cost[k] + inner + (extra or {}).get(k, 0.0)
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


def _seg_rng(opt: Options, t: int) -> random.Random:
    """구간마다 따로 정해지는 난수 (한 구간을 바꿔도 다른 구간 묶음은 그대로)."""
    base = opt.seed if opt.group_seed is None else opt.group_seed
    return random.Random(base * 1000003 + t)


def is_long_shape(s: Shape) -> bool:
    """우리가 만든 슬라이더 롱노트 (선 도형 + spam)."""
    if s.spam <= 0 or not s.times:
        return False
    base = s.name.split("_")[0].lower()
    return base in {x.lower() for x in LINES}


def make_groups(chart: EnsoChart, sizes: set[int], bpm: float, beat0: int, opt: Options,
                rng: random.Random | None = None, hline: Cand | None = None) -> list[Group]:
    """기존 도형은 fixed 그룹으로. 그 사이 solo 노트는 ㅡ 연타 → 모인 노트 → 나머지 묶기 순서로."""
    hline = hline or _builtin_cand("HLine", BUILTIN["HLine"])
    dp_sizes = {k for k in sizes if k <= 4} or sizes
    events: list[Group] = []
    solo = sorted(set(t for s in chart.shapes if s.is_solo for t in s.times))
    longs = [s for s in chart.shapes if not s.is_solo and s.times and opt.relong and is_long_shape(s)]
    fixed_t: list[int] = []
    for s in chart.shapes:
        if s.is_solo or not s.times or s in longs:
            continue
        events.append(Group(sorted(s.times), fixed=True, fixed_shape=s))
        fixed_t += s.times
    lim = None
    if opt.clusters and opt.cluster_first:
        owner = {t: k for k, s in enumerate(longs) for t in s.times}
        gap = cluster_gap(solo + fixed_t + list(owner), opt, bpm, owner)
        lim = gap * GAP_TOL if gap else None
    lv = gap_levels(solo + fixed_t + [t for sh in longs for t in sh.times], opt) if opt.gap_rules else None
    parts, released = split_sliders(longs, solo, fixed_t, lim if opt.relong else None)
    if opt.clusters and opt.cluster_first and longs:
        extra = cluster_release(longs, solo, fixed_t, bpm, opt, lim, lv)
        if extra:
            parts2 = []
            for s, rest, why in parts:
                keep = [t for t in rest if t not in extra]
                if len(keep) < len(rest):
                    why = ", ".join(x for x in (why, "모인 노트에 양보") if x)
                parts2.append((s, keep, why))
            parts = parts2
            released = sorted(set(released) | extra)
    # 슬라이더 점까지 모든 노트를 같은 간격 조각으로: 롱노트는 한 조각 안에서만 (넓은 간격을 롱노트로 묶지 않는다)
    full = sorted(set(solo) | set(fixed_t) | {t for sh in longs for t in sh.times})
    pid = {}
    for k, (a, b) in enumerate(gap_pieces(full, lv.slow if lv else None)):
        for t in full[a:b + 1]:
            pid[t] = k
    rel_set = set(released)
    long_split: set = set()
    slow_slider: set = set()
    for s, rest, why in parts:
        cuts, a = [], 0
        for k in range(1, len(rest) + 1):
            if k == len(rest) or pid.get(rest[k]) != pid.get(rest[a]):
                cuts.append(rest[a:k])
                a = k
        for ts in cuts:
            n = len(ts)
            how = ", ".join(x for x in (why, "간격 달라 나눔" if len(cuts) > 1 else "") if x)
            if n >= 2 and lv and min(b - a for a, b in zip(ts, ts[1:])) > lv.slow:
                rel_set.update(ts)      # 느린 간격 슬라이더는 롱노트로 묶지 않는다 (한 노트씩)
                continue
            if n >= 2 and opt.long_gap < LONG_GAP_MAX and _piece_gap(ts, 0, n - 1) > opt.long_gap:
                rel_set.update(ts)      # 느린 슬라이더 → 롱노트 대신 일반 노트처럼 묶어서 도형
                slow_slider.update(ts)
                continue
            if n >= STREAM_MIN and opt.split_long and not stream_gap_ok(_piece_gap(ts, 0, n - 1), opt, lv):
                rel_set.update(ts)      # 칠 수 있는 속도의 긴 슬라이더 → 롱노트 대신 쪼개서 도형
                long_split.update(ts)
                continue
            if n >= 2:
                label = f"슬라이더 → 롱노트×{n}" + (f" ({how})" if how else "")
                events.append(Group(ts, fixed_shape=s, long=True, why0=label,
                                    pool={f"long:{f}:{n}": w for f, w in LONG_POOL.items()}))
            elif why and len(cuts) == 1:
                # 모인 노트에 앞뒤를 내주고 1칸만 남은 슬라이더 = 선 한 노트 (사용자 규칙)
                events.append(Group(ts, pool=dict(LINE1_POOL), why0=f"슬라이더 ({why}) → 1칸은 선 한 노트"))
            else:
                rel_set.update(ts)      # 간격이 달라 혼자 남은 점은 같은 간격 이웃과 같이 묶는다
    solo = sorted(set(solo) | rel_set)
    events.sort(key=lambda g: g.start)
    out: list[Group] = []
    run: list[int] = []
    fi = 0

    off_of: dict = {}

    def free_part(ts, _was=None):
        slow = lv and len(ts) > 1 and min(b - a for a, b in zip(ts, ts[1:])) > lv.slow
        # 직선 판정 안 간격으로만 이어진 조각은 한 노트(ㅡ ㅣ)로 떼지 않는다
        no1 = bool(lv and len(ts) > 1 and max(b - a for a, b in zip(ts, ts[1:])) < lv.fast)
        szs = dp_sizes | ({5} & sizes) if ts and long_split.issuperset(ts) else dp_sizes
        parts = [[t] for t in ts] if slow else (segment_run(ts, szs, bpm, beat0, opt, _seg_rng(opt, ts[0]),
                                                            no_single=no1, extra={5: 0.43}) if ts else [])
        for g in parts:
            g2 = Group(g)
            if slow_slider.intersection(g):
                g2.why0 = g2.reason = "느린 슬라이더 → 롱노트 대신 도형"
            if long_split.issuperset(g):
                g2.why0 = g2.reason = f"긴 슬라이더 ({g[1] - g[0] if len(g) > 1 else ''}ms) → 쪼개서 도형".replace(" (ms)", "")
            if no1 and len(parts) > 1 and opt.line_gap is not None:
                g2.why0 = g2.reason = f"직선 판정 안 ({ts[1] - ts[0]}ms) → ㅡ ㅣ 한 노트 없이 도형"
                g2.yellow = True
            g2.was_sid = next((off_of[t] for t in g if off_of.get(t) is not None), None)
            g2.no_u = opt.tri_only and len(g) == 3 and is_speed(g, bpm, lv) and not opt.tri_allows_u
            out.append(g2)

    def flush():
        if not run:
            return
        tags, sids, offs, pids, bw, clusters = analyze_run(run, bpm, opt, lim, lv)
        off_of.update({t: o for t, o in zip(run, offs) if o is not None})
        bw_at = {i: (j, name) for i, j, name in bw}
        cl_at = {i: j for i, j in clusters}
        free: list[int] = []
        free_was = None
        i = 0
        while i < len(run):
            if tags[i] or i in cl_at or i in bw_at or (free and pids[i] != pids[i - 1]):
                free_part(free, free_was)       # 도형은 같은 간격 조각을 넘지 않는다
                free, free_was = [], None
            if i in bw_at:
                j, name = bw_at[i]
                ts = run[i:j + 1]
                gap = f", {ts[1] - ts[0]}ms" if len(ts) > 1 else ""
                for g in cluster_groups(ts, _seg_rng(opt, ts[0]), f"느린 {name} {len(ts)}개{gap} → 도형",
                                        opt.tri_pool):
                    out.append(g)
                i = j + 1
                continue
            if tags[i] == TAG_STREAM and is_long_section(opt, sids[i]):
                j = i
                while j + 1 < len(run) and tags[j + 1] == TAG_STREAM and sids[j + 1] == sids[i]:
                    j += 1
                ts = run[i:j + 1]
                n = len(ts)
                gap = sorted(b - a for a, b in zip(ts, ts[1:]))[(n - 1) // 2]
                if sids[i] not in opt.stream_long and strict_out(gap, opt):
                    # 연타 판정(ms)보다 느린 연타: 롱노트 대신 2~6개 도형으로 쪼갠다
                    sizes = strict_sizes(n, _seg_rng(opt, ts[0]))
                    why = f"연타 판정 밖 {n}개 ({gap}ms > {opt.stream_gap:g}ms) → {'+'.join(map(str, sizes))} 도형"
                    k = 0
                    for sz in sizes:
                        g2 = Group(ts[k:k + sz], pool=cluster_pool(sz, opt.tri_pool), reason=why, why0=why,
                                   strict_sid=sids[i])
                        g2.no_u = opt.tri_only and sz == 3 and not opt.tri_allows_u
                        out.append(g2)
                        k += sz
                    i = j + 1
                    continue
                out.append(Group(ts, long=True, long_sid=sids[i], why0=f"빠른 연타 {n}개 → 롱노트",
                                 pool={f"long:{f}:{n}": w for f, w in LONG_POOL.items()}))
                i = j + 1
                continue
            if tags[i]:
                out.append(Group([run[i]], cand=hline, stream=tags[i], reason=tags[i], sid=sids[i]))
                i += 1
                continue
            if i in cl_at:
                j = cl_at[i]
                ts = run[i:j + 1]
                why = f"모인 {len(ts)}개 → 한 도형" + (" (슬라이더 끊음)" if rel_set.intersection(ts) else "")
                for g in cluster_groups(ts, _seg_rng(opt, ts[0]), why, opt.tri_pool):
                    g.was_sid = next((o for o in offs[i:j + 1] if o is not None), None)
                    out.append(g)
                i = j + 1
                continue
            free.append(run[i])
            free_was = free_was or offs[i]
            i += 1
        free_part(free, free_was)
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
    # 슬라이더가 몰린 곳은 롱노트 일부를 같은 노트 수 도형으로 (묶을 때 정하고, 전체 다시 뽑기 때 다시 정함)
    for gi, g in enumerate(out):
        p = slider_shape_share(out, gi, opt)
        if p > 0 and len(g.times) in sizes and random.Random(opt.seed * 7919 + g.start).random() < p:
            g.long = False
            g.pool = {k: w for k, w in cluster_pool(len(g.times), opt.tri_pool).items() if not k.startswith("long:")}
            g.why0 = f"슬라이더 많음 → 도형 ({len(g.times)}칸)"
    if lv and lv.fast > 0:
        mark_lone_lines(out, lv.fast, opt.line_gap is not None)
    return split_unavailable(out, sizes, opt.tri_pool)


def mark_lone_lines(groups: list[Group], fast: float, yellow: bool = True) -> None:
    """직선 판정 안 간격인데 같은 간격 짝이 없어 한 노트로 남은 곳을 표시한다."""
    allt = sorted(t for g in groups for t in g.times)
    import bisect
    for g in groups:
        if len(g.times) != 1 or g.fixed or g.stream or g.long or g.pool is not None:
            continue
        t = g.times[0]
        k = bisect.bisect_left(allt, t)
        near = [abs(allt[q] - t) for q in (k - 1, k + 1) if 0 <= q < len(allt)]
        if near and min(near) < fast:
            g.why0 = g.reason = f"같은 간격 짝 없음 ({min(near)}ms) → 선 한 노트"
            g.yellow = yellow


def _split_sizes(n: int, sizes: set[int]) -> list[int] | None:
    """n 을 쓸 수 있는 노트 수로 나눈다: 덩어리 수가 적고 고른 것 (6 → 3+3, 5 → 3+2)."""
    best: dict[int, list[int]] = {0: []}
    for k in range(1, n + 1):
        opts = [best[k - s] + [s] for s in sizes if s <= k and (k - s) in best]
        if opts:
            best[k] = min(opts, key=lambda p: (len(p), max(p) - min(p)))
    p = best.get(n)
    return sorted(p, reverse=True) if p else None


def split_unavailable(groups: list[Group], sizes: set[int], tri: dict | None = None) -> list[Group]:
    """켜 둔 도형 중에 그 노트 수가 없으면 쓸 수 있는 노트 수로 나눈다 (예: 6노트 도형을 다 끄면 3+3)."""
    if not sizes:
        return groups
    out = []
    for g in groups:
        n = len(g.times)
        if g.fixed or g.stream or g.long or g.cand is not None or n in sizes:
            out.append(g)
            continue
        parts = _split_sizes(n, sizes)
        if not parts:
            out.append(g)
            continue
        k = 0
        for sz in parts:
            ts = g.times[k:k + sz]
            k += sz
            why = (g.why0 + " · " if g.why0 else "") + f"{n}노트 도형이 꺼져 있어 나눔"
            ng = Group(ts, reason=why, why0=why, was_sid=g.was_sid, no_u=g.no_u and sz == 3)
            if g.pool is not None:
                ng.pool = {k2: w for k2, w in cluster_pool(sz, False).items() if not k2.startswith("long:")} \
                    if sz != 3 else dict(tri) if tri and any(x in g.pool for x in tri) else \
                    cluster_pool(sz, None)
            out.append(ng)
    return out


# --------------------------------------------------------------------- 2. 도형 고르기
def _angle(a, b) -> float:
    return style.turn(a, b)


def _corners(c: Cand) -> tuple[int, int]:
    if c.kind == "long":
        return 0, 0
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


def cand_cost(c: Cand, times: list[int], gb: float, ga: float, opt: Options,
              prior: float | None = None) -> tuple[float, str]:
    """도형 자체의 점수 (낮을수록 좋음): 참고 맵 빈도(또는 prior) + 그리기 어려움. 이유 문자열도 돌려준다."""
    n = len(times)
    fam = opt.prof["fam"].get(str(n), {})
    if prior is not None:
        f = prior
    elif c.kind in ("mine", "preset"):
        f = max(fam.get("custom", 0.0), 0.12)
    else:
        f = max(fam.get(c.family, 0.0), 0.02)
    cost, reason = -math.log(max(f, 1e-4)), ""
    if c.weight != 1.0:     # 사용자가 정한 사용 비율 (잡음 세기만큼 곱해서 빈도가 비율대로)
        cost -= WEIGHT_K * math.log(max(0.01, c.weight))
    if c.kind == "variant":
        cost += 0.8
    vmax = opt.vmax
    sp = _speeds(c, times, ga)
    # 모인 노트(prior 있음)는 한 번에 날리듯 그리므로 속도 벌점을 아주 약하게
    soft = 0.15 if prior is not None else 1.0
    for i, v in enumerate(sp):
        w = (3.0 if i == len(sp) - 1 else 6.0) * soft
        if v > vmax:
            cost += w * (v / vmax - 1) ** 2
            if v > vmax * 1.7 and i < len(sp) - 1 and prior is None:
                cost += 40
    segs = c.segments()
    for i in range(1, n if (c.kind != "long" and prior is None) else 0):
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
    if prior is not None or c.kind == "long":
        pass
    elif fastest < fast and n == 3:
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
    by_key = {c.key: c for c in cands if c.enabled}
    line_w = {c.family: c.weight for c in cands if c.kind == "builtin" and c.family in LINES and c.enabled}
    long_cache: dict = {}

    def pool_options(pool: dict, n: int) -> list[tuple[Cand, float]]:
        res = []
        has_shape = False
        for k, w in pool.items():
            if not k.startswith("long:"):
                has_shape = True
            if k == "mine":
                mine = [c for c in cands if c.enabled and c.kind == "mine" and c.notes == n]
                res += [(c, w / len(mine)) for c in mine]
            elif k.startswith("long:"):
                _, fam, cnt = k.split(":")
                if line_w and fam not in line_w:
                    continue        # 끈 선 방향은 롱노트에도 안 쓴다 (선을 다 끄면 모두 허용)
                if k not in long_cache:
                    long_cache[k] = long_cand(fam, int(cnt))
                res.append((long_cache[k], w * line_w.get(fam, 1.0)))
            elif k in by_key and by_key[k].notes == n:
                res.append((by_key[k], w))
        if has_shape and not any(c.kind != "long" for c, _ in res):
            # 규칙에 있는 도형을 모두 껐으면 켜 둔 같은 노트 수 도형으로
            alt = by_n.get(n, [])
            if opt.tri_only and n == 3 and not opt.tri_allows_u:
                alt = [c for c in alt if c.family not in NO_U_FAMILIES] or alt
            res += [(c, 1.0 / len(alt)) for c in alt]
        tot = sum(w for _, w in res) or 1.0
        return [(c, w / tot) for c, w in res]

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
        priors: dict = {}
        if g.locked and g.cand:
            options = [g.cand]
        elif g.pool:
            po = pool_options(g.pool, len(g.times))
            options = [c for c, _ in po]
            priors = {c.key: w for c, w in po}
            if not options:
                options = by_n.get(len(g.times), [])
        else:
            options = by_n.get(len(g.times), [])
            if g.no_u:      # 빠른 구간 3노트는 U·∩ 대신 △ ▽ Z S 등
                options = [c for c in options if c.family not in NO_U_FAMILIES] or options
        if not options and len(g.times) == 1:     # 한 노트 선을 다 꺼도 빈칸으로 두지 않는다
            options = [c for c in cands if c.kind == "builtin" and c.family == "HLine"]
        if not options:
            for s in states:
                s.picks = s.picks + [None]
            continue
        flow_w = max(0.0, min(1.0, 1 - (gb - 160) / 650))
        nxt: list[_State] = []
        for s in states:
            for c in options:
                k = (c.key, tuple(g.times), gb, ga, priors.get(c.key))
                if k not in cache:
                    cache[k] = cand_cost(c, g.times, gb, ga, opt, priors.get(c.key))
                if c.key not in corner_cache:
                    corner_cache[c.key] = _corners(c)
                base, _ = cache[k]
                nsh, nc = corner_cache[c.key] if not g.pool else (0, 0)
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
        _, why = cand_cost(c, g.times, gb, ga, opt, 1.0 if g.pool else None)
        if g.locked:
            g.reason = g.reason or "고정"
            continue
        elif gi in counterpart and best.picks[counterpart[gi]] is c:
            why = "반복 구간 → 같은 도형" + (f" · {why}" if why else "")
        g.reason = " · ".join(x for x in (g.why0, why) if x)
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
        if not g.stream and not g.pool:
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


@dataclass
class StreamSection:
    sid: int
    notes: int
    start: int
    end: int
    forced: bool = False     # '이 연타 롱노트로'로 직접 롱노트로 정한 구간
    gap: float = 0.0         # 구간 안 간격 (중앙값, ms)
    auto: bool = True        # 자동 연타 판정으로도 연타인가

    @property
    def ms(self) -> int:
        return self.end - self.start


STREAM_GAP_MAX = 400     # 연타·직선 판정 막대 최대 (ms)


def chart_times(chart: EnsoChart, opt: Options) -> list[int]:
    """난이도 기준 간격을 잴 노트 시간 (solo + 기존 도형 + 다시 고를 롱노트)."""
    return sorted({t for s in chart.shapes for t in s.times})


def chart_levels(chart: EnsoChart, opt: Options) -> GapLevels | None:
    return gap_levels(chart_times(chart, opt), opt)


def stream_sections(chart: EnsoChart, cands: list[Cand], bpm: float, beat0: int, opt: Options) -> list[StreamSection]:
    """롱노트 후보 연타 구간 (연타 판정 막대 끝까지 전부). ㅡ 로 둔 구간은 뺀다."""
    o = copy.copy(opt)
    o.stream_gap = STREAM_GAP_MAX
    lv = chart_levels(chart, opt)
    sizes = {c.notes for c in cands if c.enabled}
    out = []
    for g in make_groups(chart, sizes, bpm, beat0, o, None, hline_cand(cands)):
        if g.long_sid is not None:
            gap = _piece_gap(g.times, 0, len(g.times) - 1)
            out.append(StreamSection(g.long_sid, len(g.times), g.times[0], g.times[-1], g.long_sid in opt.stream_long,
                                     gap, auto_stream_ok(gap, opt, lv)))
    return out


def stream_summary(secs: list[StreamSection], stream_gap: float | None) -> dict:
    """연타 판정 stream_gap(ms, None = 자동)에서 롱노트가 될 구간 / 판정 밖이라 도형으로 쪼갤 구간 통계."""
    if stream_gap is None:
        long = [x for x in secs if x.forced or x.auto]
        split: list = []
    else:
        long = [x for x in secs if x.forced or x.gap <= stream_gap]
        split = [x for x in secs if x.auto and not (x.forced or x.gap <= stream_gap)]

    def agg(xs):
        return {"sections": len(xs), "notes": sum(x.notes for x in xs), "ms": sum(x.ms for x in xs)}
    return {"all": agg(long + split), "long": agg(long), "split": agg(split)}


def auto_stream_gap(chart: EnsoChart, opt: Options) -> float:
    """자동 연타 판정 값 (ms): 이 간격 이하로 7개 이상이면 연타."""
    lv = chart_levels(chart, opt)
    return max(opt.stream_ms, (lv.fast_auto - 0.5) if lv else 0.0)


def line_info(chart: EnsoChart, opt: Options) -> dict:
    """직선 판정 정보: 자동 값, 기본 간격, 판정 안에 드는 노트 수 (이웃 노트와 간격이 판정 이하)."""
    ts = chart_times(chart, opt)
    o = copy.copy(opt)
    o.line_gap = None
    lv = gap_levels(ts, o)
    auto = lv.fast - 0.5 if lv else 0.0
    thr = auto if opt.line_gap is None else opt.line_gap
    n = 0
    for k, t in enumerate(ts):
        near = [abs(ts[q] - t) for q in (k - 1, k + 1) if 0 <= q < len(ts)]
        if thr > 0 and near and min(near) <= thr:
            n += 1
    return {"auto": auto, "main": lv.main if lv else 0.0, "thr": thr, "notes": n, "total": len(ts)}


def long_info(chart: EnsoChart, long_gap: float) -> dict:
    """롱노트 판정 정보: 슬라이더(롱노트) 수, 그중 점 간격이 판정보다 넓어 도형이 될 것."""
    longs = [sh for sh in chart.shapes if is_long_shape(sh)]
    slow = [sh for sh in longs if len(sh.times) >= 2 and long_gap < LONG_GAP_MAX
            and _piece_gap(sorted(sh.times), 0, len(sh.times) - 1) > long_gap]
    return {"sliders": len(longs), "notes": sum(len(sh.times) for sh in longs),
            "slow": len(slow), "slow_notes": sum(len(sh.times) for sh in slow)}


def beat_text(ms: float, bpm: float) -> str:
    """ms 를 박자로 (예: 136ms @110bpm → '1/4박')."""
    if bpm <= 0 or ms <= 0:
        return ""
    b = ms / _beat(bpm)
    best = min(((abs(b - n / d) / (n / d), n, d) for d in (1, 2, 3, 4, 6, 8, 16) for n in range(1, 2 * d + 1)),
               key=lambda x: (x[0], x[2]))
    if best[0] > 0.06:
        return f"{b:.2f}박"
    _, n, d = best
    return f"{n}박" if d == 1 else f"{n}/{d}박"


def auto_map(chart: EnsoChart, cands: list[Cand], bpm: float, beat0: int, opt: Options) -> list[Group]:
    rng = random.Random(opt.seed)
    sizes = {c.notes for c in cands if c.enabled}
    groups = make_groups(chart, sizes, bpm, beat0, opt, None, hline_cand(cands))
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


def cand_shape(c: Cand, times: list[int]) -> Shape:
    """도형 후보 + 노트 시간 → .enso 도형. 롱노트는 spam 과 왕복 점으로."""
    allp = c.all_points()
    pts = [Point(x, y, t) for (x, y), t in zip(allp, times)]
    if not c.closed and len(allp) > len(times):
        x, y = allp[len(times)]
        pts.append(Point(x, y, None))
    return Shape(name=c.file_name, closed=c.closed, spam=c.spam, points=pts)


def apply(chart: EnsoChart, groups: list[Group]) -> EnsoChart:
    """그룹 결과를 채보에 넣은 새 채보 (solo 와 다시 고른 롱노트만 바뀜)."""
    out = chart.copy()
    used = {t for g in groups if not g.fixed and g.cand for t in g.times}
    fixed_times = {tuple(sorted(g.fixed_shape.times)) for g in groups if g.fixed and g.fixed_shape is not None}
    keep, back = [], []
    for s in out.shapes:
        if s.is_solo:
            rest = [t for t in s.times if t not in used]
            if not rest:
                continue
            s.points = [p for p in s.points if p.time is None or p.time in rest]
        elif s.spam and is_long_shape(s) and tuple(sorted(s.times)) not in fixed_times \
                and any(t in used for t in s.times):
            # 다시 고른(또는 끊은) 롱노트: 원래 것은 빼고, 도형을 못 받은 점은 타이밍 노트로 남긴다
            back += [t for t in s.times if t not in used]
            continue
        keep.append(s)
    if back:
        from .chart import solo_shapes
        keep += solo_shapes(sorted(set(back)))
    for g in groups:
        if g.fixed or not g.cand:
            continue
        keep.append(cand_shape(g.cand, g.times))
    out.shapes = sorted(keep, key=lambda s: s.first_time())
    return out


def toggle_stream(chart: EnsoChart, groups: list[Group], gi: int, cands: list[Cand], bpm: float, beat0: int,
                  opt: Options) -> list[Group]:
    """gi 번 묶음이 속한 ㅡ 연타 구간을 끄거나 켠다. 다른 구간의 도형은 그대로 둔다."""
    g = groups[gi]
    sid = g.sid if g.stream else (g.long_sid if g.long_sid is not None else g.was_sid)
    if sid is None:
        return groups
    if g.stream or g.long_sid is not None:
        opt.stream_off.add(sid)
        opt.stream_long.discard(sid)
        opt.stream_short.discard(sid)
    else:
        opt.stream_off.discard(sid)
    return _regroup(chart, groups, {sid}, cands, bpm, beat0, opt)


def toggle_stream_long(chart: EnsoChart, groups: list[Group], gi: int, cands: list[Cand], bpm: float, beat0: int,
                       opt: Options) -> list[Group]:
    """gi 번 묶음이 속한 ㅡ 연타 구간(빌드업·마무리 포함)을 롱노트 하나로, 또는 다시 ㅡ 로."""
    g = groups[gi]
    sid = g.long_sid if g.long_sid is not None else (g.sid if g.stream else g.strict_sid)
    if sid is None:
        return groups
    if g.strict_sid is not None and sid not in opt.stream_long:     # 빡세게 쪼갠 연타 → 롱노트
        opt.stream_short.discard(sid)
        opt.stream_long.add(sid)
    elif g.long_sid is not None and sid in opt.stream_long and strict_out(_piece_gap(g.times, 0, len(g.times) - 1), opt):
        opt.stream_long.discard(sid)        # 연타 판정 밖으로 되돌리기 (다시 도형으로 쪼갬)
    elif is_long_section(opt, sid):
        opt.stream_long.discard(sid)
        opt.stream_short.add(sid)
    else:
        opt.stream_short.discard(sid)
        opt.stream_long.add(sid)
    return _regroup(chart, groups, {sid}, cands, bpm, beat0, opt)


def all_streams_long(chart: EnsoChart, groups: list[Group], cands: list[Cand], bpm: float, beat0: int,
                     opt: Options, on: bool = True) -> list[Group]:
    """켜져 있는 ㅡ 연타 구간을 모두 롱노트로 (on=False 면 모두 ㅡ 로)."""
    sids = {g.sid for g in groups if g.stream and g.sid is not None} | \
           {g.long_sid for g in groups if g.long_sid is not None} | \
           ({g.strict_sid for g in groups if g.strict_sid is not None} if on else set())
    if on:
        opt.stream_long |= sids
        opt.stream_short -= sids
    else:
        opt.stream_long -= sids
        opt.stream_short |= sids
    return _regroup(chart, groups, sids, cands, bpm, beat0, opt)


def regroup_all(chart: EnsoChart, groups: list[Group], cands: list[Cand], bpm: float, beat0: int,
                opt: Options) -> list[Group]:
    """전체 다시 뽑기: 슬라이더→도형도 다시 정하고 도형도 다시 고른다. 고정한 줄은 그대로."""
    sizes = {c.notes for c in cands if c.enabled}
    new = make_groups(chart, sizes, bpm, beat0, opt, None, hline_cand(cands))
    old = {tuple(x.times): x for x in groups if x.locked and x.cand}
    for ng in new:
        og = old.get(tuple(ng.times))
        if og is not None and not ng.fixed:
            ng.cand, ng.locked, ng.reason = og.cand, True, og.reason
    choose(new, cands, bpm, opt, random.Random(opt.seed))
    return new


def _regroup(chart: EnsoChart, groups: list[Group], sids: set, cands: list[Cand], bpm: float, beat0: int,
             opt: Options) -> list[Group]:
    """묶음을 다시 만들고, sids 구간 밖에서 묶음이 같은 곳은 도형을 그대로 둔다."""
    sizes = {c.notes for c in cands if c.enabled}
    new = make_groups(chart, sizes, bpm, beat0, opt, None, hline_cand(cands))
    old = {(tuple(x.times), x.stream): x for x in groups}
    changed = set()
    for i, ng in enumerate(new):
        og = old.get((tuple(ng.times), ng.stream))
        if og is not None and og.cand and not ({og.sid, og.was_sid, og.long_sid, og.strict_sid} & sids) and not ng.fixed:
            ng.cand, ng.locked, ng.reason = og.cand, og.locked, og.reason
        elif not ng.fixed:
            changed.add(i)
    reroll(new, cands, bpm, opt, only=changed)
    return new
