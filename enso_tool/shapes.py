"""내 커스텀 도형 라이브러리.

좌표는 ENSO 편집기와 같은 0~1 정규화 좌표 (왼쪽 위 = 0,0).
- 열린 도형: 점 N개 = 노트 N-1개 (마지막 점은 끝점 '!')
- 닫힌 도형: 점 N개(겹치는 마지막 점 제외) = 노트 N개, 3개 이상
ENSO 커스텀 도형 창은 '선택한 노트 수 + 1'개의 점을 받고,
닫힌 도형이면 마지막 점은 첫 점으로 자동으로 채워진다.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field

from .chart import EnsoChart

# ENSO 커스텀 창에서 점을 새로 찍을 때, 기존 점에서 10px 안이면 '끌기'로 처리된다.
# 캔버스 기본 크기(약 240px) 기준으로 여유를 둔 최소 간격.
MIN_GAP = 0.06


@dataclass
class CustomShape:
    name: str
    points: list[list[float]] = field(default_factory=list)
    closed: bool = False
    overlay: bool = True

    @property
    def notes(self) -> int:
        n = len(self.points)
        return n if self.closed else max(0, n - 1)

    def problems(self) -> list[str]:
        out = []
        if self.closed and len(self.points) < 3:
            out.append("A closed shape needs at least 3 points.")
        if not self.closed and len(self.points) < 2:
            out.append("At least 2 points are needed.")
        for i, a in enumerate(self.points):
            for b in self.points[:i]:
                if abs(a[0] - b[0]) < MIN_GAP and abs(a[1] - b[1]) < MIN_GAP:
                    out.append(f"Point {i + 1} is too close to the previous point. ENSO may treat it as a drag instead of a new point.")
                    break
        return out

    def click_points(self) -> list[tuple[float, float]]:
        """ENSO 커스텀 창에서 실제로 클릭할 점 (닫힌 도형은 마지막 점이 자동 생성)."""
        return [(clamp(x), clamp(y)) for x, y in self.points]

    # 변형 -------------------------------------------------------------
    def flipped_x(self) -> "CustomShape":
        return self._with([[1 - x, y] for x, y in self.points], " (mirror)")

    def flipped_y(self) -> "CustomShape":
        return self._with([[x, 1 - y] for x, y in self.points], " (flip)")

    def rotated(self) -> "CustomShape":
        """시계 방향 90도."""
        return self._with([[1 - y, x] for x, y in self.points], " (90°)")

    def reversed(self) -> "CustomShape":
        return self._with(list(reversed(self.points)), " (reverse)")

    def _with(self, pts, suffix) -> "CustomShape":
        return CustomShape(self.name + suffix, [[round(clamp(x), 4), round(clamp(y), 4)] for x, y in pts],
                           self.closed, self.overlay)


def clamp(v: float) -> float:
    return min(1.0, max(0.0, float(v)))


def shapes_from_chart(chart: EnsoChart) -> list[CustomShape]:
    """채보에 이미 그려진 도형을 커스텀 도형으로 바꾼다 (같은 모양은 한 번만)."""
    out: list[CustomShape] = []
    seen = set()
    for i, s in enumerate(chart.real_shapes):
        pts = [[round(clamp(p.x), 4), round(clamp(p.y), 4)] for p in s.points if p.has_coords]
        if s.closed and len(pts) >= 2 and pts[0] == pts[-1]:
            pts = pts[:-1]
        cs = CustomShape(f"{s.name or 'Shape'} #{i + 1}", pts, s.closed)
        if cs.notes < 1:
            continue
        key = (cs.closed, tuple(map(tuple, pts)))
        if key in seen:
            continue
        seen.add(key)
        out.append(cs)
    return out


class ShapeLibrary:
    def __init__(self, path: str):
        self.path = path
        self.shapes: list[CustomShape] = []

    @classmethod
    def load(cls, path: str) -> "ShapeLibrary":
        lib = cls(path)
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for d in data.get("shapes", []):
                lib.shapes.append(CustomShape(
                    name=str(d.get("name", "Shape")),
                    points=[[clamp(p[0]), clamp(p[1])] for p in d.get("points", [])],
                    closed=bool(d.get("closed", False)),
                    overlay=bool(d.get("overlay", True)),
                ))
        except (OSError, ValueError, TypeError, IndexError):
            pass
        return lib

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "shapes": [asdict(s) for s in self.shapes]}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def unique_name(self, name: str) -> str:
        names = {s.name for s in self.shapes}
        if name not in names:
            return name
        i = 2
        while f"{name} {i}" in names:
            i += 1
        return f"{name} {i}"
