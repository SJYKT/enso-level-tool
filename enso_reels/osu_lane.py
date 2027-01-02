"""dim 100에서는 검은 노트 길과 배경의 색이 같다. 길 안에서는 배경을 전혀 더하지 않는다."""
from __future__ import annotations

import math

import numpy as np

TAIKO, MANIA = 1, 3


def lane(mode: int, aspect: float, keys: int, frames: list[np.ndarray]) -> tuple | None:
    """전체 녹화에서 보호할 (왼쪽, 위, 오른쪽, 아래) 비율. 보이는 테두리가 있으면 스킨 위치를 따른다."""
    if mode == TAIKO:
        top = 135 / 480
        height = min(1 / 3, 200 / 768 * max(1, aspect / (16 / 9)))
        a, b = _edges(frames, True, top, top + height)
        return 0, a, 1, b
    if mode == MANIA:
        # 기본 스킨은 세로 768 기준 한 칸 80. 변환된 맵에서는 원래 맵의 CS와 실제 키 수가 다를 수 있다.
        width = min(0.94, (keys if 1 <= keys <= 18 else 7) * 80 / (768 * aspect))
        a, b = _edges(frames, False, (1 - width) / 2, (1 + width) / 2)
        return a, 0, b, 1
    return None


def _edges(frames, horizontal, start, end):
    """여러 시각에 같은 자리에 길게 남는 선을 찾는다. 노트나 짧은 글자는 제외한다."""
    margin = 0.01
    if frames:
        fixed = np.median(frames, axis=0) > 12
        profile = fixed.mean(axis=1 if horizontal else 0)
        points = (np.flatnonzero(profile > 0.65) + 0.5) / len(profile)
        if len(points) > 1:
            lo, hi = points[0], points[-1]
            span = hi - lo
            likely = (0.15 <= span <= 0.42 and 0.1 < lo < 0.6 if horizontal
                      else 0.6 * (end - start) <= span <= 0.94)
            if likely and not (start <= lo <= hi <= end):
                # 바깥 테두리 없이 안쪽 구분선만 잡힌 경우에도 기본 폭을 보장한다.
                pad = max(0, (end - start - span) / 2)
                start, end = lo - pad, hi + pad
            margin = max(margin, 2 / len(profile))
    return max(0, start - margin), min(1, end + margin)


def bounds(lane, size, region):
    """꽉 채우기로 잘라낸 뒤의 보호 범위. 색 정보가 두 칸 단위라 바깥쪽 짝수까지 포함한다."""
    if lane is None:
        return None
    x, y, rw, rh = region
    w, h = size
    l, t, r, b = lane
    left = max(0, 2 * math.floor((l - x) * w / rw / 2))
    top = max(0, 2 * math.floor((t - y) * h / rh / 2))
    right = min(w, 2 * math.ceil((r - x) * w / rw / 2))
    bottom = min(h, 2 * math.ceil((b - y) * h / rh / 2))
    if left < right and top < bottom:
        return left, top, right - left, bottom - top
    return None
