"""자동 도형용 '매핑 스타일' 프로필.

잘 만든 ENSO 맵에서 뽑은 통계:
- size  : 도형 하나에 노트가 몇 개 들어가는지 (비율)
- brk   : 노트 간격이 '주변 보통 간격'(앞뒤 6개 간격의 중앙값)의 몇 배인지(0.5배 단위, 1~8칸,
          8 = 4배 이상)별로 거기서 도형이 끊기는 확률. 박자 대신 상대 간격을 쓰면 쉬운 맵/어려운 맵,
          느린 곡/빠른 곡에 똑같이 맞는다. 2.1박을 넘는 간격은 항상 끊는다.
- fam   : 노트 수별로 어떤 도형(기본 도형 이름 / custom)을 얼마나 쓰는지
- sharp : 꺾임 중 날카로운 꺾임(방향이 110° 이상 바뀜)의 비율
- repeat: 바로 앞 도형과 같은 모양을 또 쓰는 비율
- min_inner: 한 도형 안에서 노트 사이 가장 짧은 간격 (ms, 하위 2%)
"""
from __future__ import annotations

import math
from collections import Counter

from .chart import EnsoChart, Shape

BUCKETS = 8
SHARP_DEG = 110.0
WINDOW = 6
MAX_INNER_BEATS = 2.1


def bucket(gap_ms: float, ref_ms: float) -> int:
    q = int(round(gap_ms / ref_ms * 2)) if ref_ms > 0 else BUCKETS
    return max(1, min(BUCKETS, q))


def local_refs(gaps: list[float], fallback: float) -> list[float]:
    """gaps[i] 마다 주변(앞뒤 WINDOW개) 간격의 중앙값."""
    out = []
    n = len(gaps)
    for i in range(n):
        w = sorted(gaps[max(0, i - WINDOW):i + WINDOW + 1])
        out.append(w[len(w) // 2] if len(w) >= 3 else fallback)
    return out


def turn(a, b) -> float:
    la, lb = math.hypot(*a), math.hypot(*b)
    if la < 1e-9 or lb < 1e-9:
        return 0.0
    c = max(-1.0, min(1.0, (a[0] * b[0] + a[1] * b[1]) / (la * lb)))
    return math.degrees(math.acos(c))


def _builtin_table():
    from .automap import BUILTIN
    tab = {}
    for name, pts in BUILTIN.items():
        p = [(round(x, 3), round(y, 3)) for x, y in pts]
        closed = len(p) >= 3 and p[0] == p[-1]
        if closed:
            p = p[:-1]
        tab[(closed, tuple(p))] = name
    return tab


def shape_family(s: Shape, table=None) -> str:
    """파일 속 도형이 어떤 기본 도형인지. 모양이 같으면 그 이름, 이름만 같아도 그 이름, 아니면 custom."""
    from .automap import BUILTIN
    table = table or _builtin_table()
    pts = [(round(p.x, 3), round(p.y, 3)) for p in s.points if p.has_coords]
    if s.closed and len(pts) > 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    hit = table.get((s.closed, tuple(pts)))
    if hit:
        return hit
    low = {k.lower(): k for k in BUILTIN}
    return low.get(s.name.lower(), "custom")


def _shape_segments(s: Shape):
    pts = [(p.x, p.y) for p in s.points if p.has_coords]
    if s.closed and len(pts) > 2 and pts[0] != pts[-1]:
        pts = pts + [pts[0]]
    return [(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]


class _Acc:
    def __init__(self):
        self.size = Counter()
        self.brk = [[0, 0] for _ in range(BUCKETS + 1)]   # [끊김, 전체]
        self.fam = {}
        self.sharp = [0, 0]
        self.rep = [0, 0]
        self.inner = []
        self.shapes = 0

    def add_chart(self, c: EnsoChart) -> None:
        table = _builtin_table()
        bpm = c.get_float("bpm", 120.0) or 120.0
        beat = 60000.0 / bpm
        shapes = sorted((s for s in c.shapes if s.times and not s.is_solo), key=lambda s: s.first_time())
        notes = []
        for si, s in enumerate(shapes):
            for t in s.times:
                notes.append((t, si))
        notes.sort()
        pairs = [(t2 - t1, a != b) for (t1, a), (t2, b) in zip(notes, notes[1:]) if t2 > t1]
        refs = local_refs([g for g, _ in pairs], beat / 2)
        for (g, br), ref in zip(pairs, refs):
            if not br:
                self.inner.append(g)
            if g > beat * MAX_INNER_BEATS:
                continue
            q = bucket(g, ref)
            self.brk[q][1] += 1
            if br:
                self.brk[q][0] += 1
        prev = None
        for s in shapes:
            if s.spam:          # 연타(spam) 도형은 통계에서 뺀다
                prev = None
                continue
            n = len(s.times)
            self.size[n] += 1
            self.shapes += 1
            fam = shape_family(s, table)
            self.fam.setdefault(n, Counter())[fam] += 1
            segs = _shape_segments(s)
            for u, v in zip(segs, segs[1:]):
                self.sharp[1] += 1
                if turn(u, v) >= SHARP_DEG:
                    self.sharp[0] += 1
            if prev is not None:
                self.rep[1] += 1
                if prev == fam:
                    self.rep[0] += 1
            prev = fam

    def profile(self, base: dict | None, weight: float, name: str) -> dict:
        """base 가 있으면 weight 만큼의 가짜 표본으로 섞어서 표본이 적어도 안정적으로."""
        def mix(cnt, tot, bv):
            if base is None:
                return cnt / tot if tot else bv
            return (cnt + weight * bv) / (tot + weight)

        b = base or DEFAULT
        tot = sum(self.size.values())
        size = {str(k): round(mix(self.size.get(k, 0), tot, b["size"].get(str(k), 0.005)), 4) for k in range(1, 7)}
        brk = [round(mix(self.brk[q][0], self.brk[q][1], b["brk"][q - 1]), 4) for q in range(1, BUCKETS + 1)]
        fam = {}
        for n in range(1, 7):
            cnt = self.fam.get(n, Counter())
            tn = sum(cnt.values())
            bf = b["fam"].get(str(n), {})
            keys = set(cnt) | set(bf)
            d = {k: round(mix(cnt.get(k, 0), tn, bf.get(k, 0.0)), 4) for k in keys}
            d = {k: v for k, v in d.items() if v > 0}
            if d:
                fam[str(n)] = d
        inner = sorted(self.inner)
        min_inner = inner[int(len(inner) * 0.02)] if len(inner) >= 50 else b["min_inner"]
        return {
            "name": name,
            "shapes": self.shapes + (0 if base is None else 0),
            "size": size,
            "brk": brk,
            "fam": fam,
            "sharp": round(mix(*self.sharp, b["sharp"]), 4),
            "repeat": round(mix(*self.rep, b["repeat"]), 4),
            "min_inner": int(min_inner),
        }


def learn(charts: list[EnsoChart], name: str = "내 스타일", base: dict | None = None,
          weight: float = 25.0) -> dict:
    acc = _Acc()
    for c in charts:
        acc.add_chart(c)
    if acc.shapes == 0:
        raise ValueError("도형이 있는 난이도가 없어요 (solo 노트만 있는 맵은 배울 게 없어요).")
    return acc.profile(base if base is not None else DEFAULT, weight, name)


def get(profile: dict | None) -> dict:
    """설정에 저장된 프로필 (없거나 깨졌으면 기본값)."""
    if not profile or not all(k in profile for k in ("size", "brk", "fam", "sharp", "repeat")):
        return DEFAULT
    if len(profile["brk"]) != BUCKETS:
        return DEFAULT
    return profile


# 참고 맵 6개 (ITS GOING DOWN, Looping the Rooms, Chronomia, Fragile, Medicine, KyuKurarin) 에서 계산.
# brk 는 단조 증가가 되게 조금 다듬었다.
DEFAULT: dict = {
    "name": "기본 (참고 맵 6개)",
    "shapes": 1246,
    "size": {
        "1": 0.4759,
        "2": 0.2175,
        "3": 0.1798,
        "4": 0.1164,
        "5": 0.0056,
        "6": 0.0016
    },
    "brk": [
        0.07,
        0.41,
        0.87,
        0.9,
        0.9,
        0.95,
        1.0,
        1.0
    ],
    "fam": {
        "1": {
            "custom": 0.0051,
            "HLine": 0.4418,
            "Diag": 0.0556,
            "VLine": 0.4368,
            "DiagInv": 0.0607
        },
        "2": {
            "L180": 0.1476,
            "custom": 0.0627,
            "L": 0.4613,
            "L90": 0.2251,
            "LFlip": 0.1033
        },
        "3": {
            "custom": 0.0312,
            "UInv": 0.1786,
            "Triangle": 0.1696,
            "U": 0.5446,
            "ZigZag": 0.0759
        },
        "4": {
            "custom": 0.0069,
            "Square": 0.9931
        },
        "5": {
            "custom": 1.0
        },
        "6": {
            "custom": 1.0
        }
    },
    "sharp": 0.1609,
    "repeat": 0.1621,
    "min_inner": 112
}
