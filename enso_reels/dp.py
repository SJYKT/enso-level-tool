"""ENSO 0.7.1 의 DP(DRAWING POINTS, 코드 이름 pp) 공식. accuracy_manager.gd 와 같은 계산.

게임 안 실시간 표시는 bridge/enso_reels_bridge.gd 의 _live_dp 가 같은 식으로 한다. 여기 것은 검사용이고,
다른 녹화 영상으로 만들 때처럼 게임 기록이 없을 때는 쓰지 않는다."""
from __future__ import annotations

import math

WEIGHTS = (1.0, 0.6667, 0.3334, 0.0, 0.0)      # PERFECT, OK, BAD, MISS, BAD_DRAW


def _round(x: float) -> int:
    """Godot round(): 0.5 는 0 에서 먼 쪽."""
    return int(math.floor(abs(x) + 0.5)) * (1 if x >= 0 else -1)


def _clamp(x: float, a: float = 0.0, b: float = 1.0) -> float:
    return max(a, min(b, x))


def accuracy(counts) -> float:
    total = sum(counts)
    return 100.0 * sum(w * c for w, c in zip(WEIGHTS, counts)) / total if total else 0.0


def score(acc: float, max_combo: int, notes: int, bonus: int = 0, mult: float = 1.0) -> int:
    combo = _clamp(max_combo / notes) * 0.7 if notes > 0 else 0.0
    return _round((int(1000000 * (acc / 100.0 * 0.3 + combo)) + bonus) * mult)


def dp(acc: float, max_combo: int, notes: int, stars: float, bonus: int = 0, mult: float = 1.0) -> int:
    n = max(notes, 1)
    ratio = _clamp(score(acc, max_combo, notes, bonus, mult) / 1000000.0)
    combo = _clamp(max_combo / n)
    return _round(20.0 * stars * math.sqrt(n / 300.0) * _clamp(acc / 100.0) ** 2 * ratio * (0.8 + 0.2 * combo))


def live_dp(counts, judged: int, max_combo: int, notes: int, stars: float, bonus: int = 0, mult: float = 1.0) -> int:
    """아직 안 친 노트를 0점으로 친 DP. 끝까지 치면 dp() 와 같다."""
    total = sum(counts)
    if notes <= 0 or total <= 0:
        return 0
    extra = max(0, total - judged)
    return dp(accuracy(counts) * total / (notes + extra), max_combo, notes, stars, bonus, mult)
