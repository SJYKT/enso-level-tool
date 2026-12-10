"""osu!에서 가져온 타이밍을 ENSO 채보에 넣기 (도형은 최대한 유지)."""
from __future__ import annotations

from dataclasses import dataclass

from .chart import EnsoChart, Shape, solo_shapes

DEFAULT_TOLERANCE_MS = 50
MANY_CHANGES_RATIO = 0.30


@dataclass
class MergeReport:
    kept: int = 0          # 그대로 유지된 도형
    moved: int = 0         # 타이밍만 옮긴 도형
    dissolved: int = 0     # 풀려서 solo 로 돌아간 도형
    new_solo: int = 0      # 결과 solo 타이밍 수
    removed_times: int = 0 # 사라진 기존 타이밍 수
    total_times: int = 0
    global_shift: int = 0  # 채보 전체가 같은 만큼 밀린 것으로 보고 맞춘 값 (ms)

    @property
    def shapes_before(self) -> int:
        return self.kept + self.moved + self.dissolved

    @property
    def many_changes(self) -> bool:
        return self.shapes_before > 0 and self.dissolved / self.shapes_before > MANY_CHANGES_RATIO

    def summary(self) -> str:
        pre = f"Whole chart shift of {self.global_shift:+d}ms detected, " if self.global_shift else ""
        return pre + (f"shapes kept {self.kept}, only moved {self.moved}, dissolved {self.dissolved}, "
                f"timings without shape {self.new_solo}, total timings {self.total_times}")


def merge_timings(chart: EnsoChart, new_times: list[int], *, tolerance: int = DEFAULT_TOLERANCE_MS,
                  fresh: bool = False) -> tuple[EnsoChart, MergeReport]:
    """chart 의 도형을 new_times 에 맞춰 다시 배치한 새 채보와 보고서를 돌려준다."""
    new_times = sorted(set(int(t) for t in new_times))
    out = chart.copy()
    rep = MergeReport(total_times=len(new_times))
    real = [s for s in out.shapes if not s.is_solo and s.times]
    old_all = sorted({t for s in out.shapes for t in s.times})

    if fresh:
        rep.dissolved = len(real)
        out.shapes = solo_shapes(new_times)
        rep.new_solo = len(new_times)
        rep.removed_times = len(set(old_all) - set(new_times))
        return out, rep

    # 0) 채보 전체가 같은 만큼 밀렸는지 (오프셋 변경) 확인
    shift = detect_global_shift(old_all, new_times, tolerance)
    if shift:
        rep.global_shift = shift
        for s in out.shapes:
            for p in s.points:
                if p.time is not None:
                    p.time += shift
        old_all = [t + shift for t in old_all]
        out.shift_tail(shift)

    # 1) 기존 도형 꼭짓점 ↔ 새 타이밍 1:1 매칭 (가까운 쌍부터)
    old_pts = []  # (time, shape_idx, point_idx)
    for si, s in enumerate(real):
        for pi, p in enumerate(s.points):
            if p.time is not None:
                old_pts.append((p.time, si, pi))
    pairs = []
    import bisect
    for k, (t, si, pi) in enumerate(old_pts):
        lo = bisect.bisect_left(new_times, t - tolerance)
        hi = bisect.bisect_right(new_times, t + tolerance)
        for j in range(lo, hi):
            pairs.append((abs(new_times[j] - t), k, j))
    pairs.sort()
    match_old: dict[int, int] = {}
    used_new: set[int] = set()
    for d, k, j in pairs:
        if k in match_old or j in used_new:
            continue
        match_old[k] = j
        used_new.add(j)

    # 2) 도형별 판정
    by_shape: dict[int, list[tuple[int, int]]] = {}
    for k, (t, si, pi) in enumerate(old_pts):
        by_shape.setdefault(si, []).append((k, pi))
    keep_shapes: list[Shape] = []
    taken: set[int] = set()
    for si, s in enumerate(real):
        ks = by_shape.get(si, [])
        if all(k in match_old for k, _ in ks):
            new_ts = [new_times[match_old[k]] for k, _ in ks]
            old_ts = [old_pts[k][0] for k, _ in ks]
            # 꼭짓점 시간 순서가 바뀌면 도형이 망가지므로 풀어버림
            if all(a < b for a, b in zip(new_ts, new_ts[1:])) or len(new_ts) == 1:
                for (k, pi), nt in zip(ks, new_ts):
                    s.points[pi].time = nt
                    taken.add(match_old[k])
                keep_shapes.append(s)
                if new_ts == old_ts:
                    rep.kept += 1
                else:
                    rep.moved += 1
                continue
        rep.dissolved += 1

    # 3) 남은 새 타이밍은 solo 로
    free = [new_times[j] for j in range(len(new_times)) if j not in taken]
    out.shapes = keep_shapes + solo_shapes(free)
    rep.new_solo = len(free)
    rep.removed_times = len(set(old_all) - set(new_times))
    return out, rep


def detect_global_shift(old: list[int], new: list[int], tolerance: int) -> int:
    """대부분(60% 이상)의 기존 타이밍이 같은 거리만큼 밀려 있으면 그 거리를 돌려준다."""
    import bisect
    from collections import Counter
    if len(old) < 4 or not new:
        return 0
    exact = sum(1 for t in old if _has(new, t))
    if exact >= 0.6 * len(old):
        return 0
    votes = Counter()
    for t in old:
        lo = bisect.bisect_left(new, t - 3000)
        hi = bisect.bisect_right(new, t + 3000)
        for j in range(lo, hi):
            votes[new[j] - t] += 1
    best, n = 0, 0
    for d, _ in votes.most_common(50):
        c = sum(votes.get(d + e, 0) for e in range(-2, 3))
        if c > n:
            best, n = d, c
    if n >= 0.6 * len(old) and abs(best) > 2:
        return best
    return 0


def _has(arr, t):
    import bisect
    i = bisect.bisect_left(arr, t - 2)
    return i < len(arr) and arr[i] <= t + 2
