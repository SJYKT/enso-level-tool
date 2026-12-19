"""내 커스텀 도형 라이브러리 + ENSO 0.7.0 도형 라이브러리 파일(.ensh) 내보내기·가져오기.

좌표는 ENSO 편집기와 같은 0~1 정규화 좌표 (왼쪽 위 = 0,0).
- 열린 도형: 점 N개 = 노트 N-1개 (마지막 점은 끝점 '!')
- 닫힌 도형: 점 N개(겹치는 마지막 점 제외) = 노트 N개, 3개 이상

.ensh (게임 scripts/editor/level_creator/shape_templates.gd, ShapeTemplateStore):
{"version": 1, "type": "enso_shape_templates", "templates": [
  {"name", "points": [{"x", "y"}], "closed", "base_beats", "chart_name", "mapper"}]}
- 닫힌 도형은 마지막 점 = 첫 점 (canonicalize_points), 점은 0~1 로 자름
- base_beats = 노트 수 (기본: 점 수 - 1)
- 이름은 기본 도형 이름·"Custom" 이면 안 되고, 같은 이름(대소문자 무시)은 가져올 때 건너뜀
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field

from .chart import EnsoChart

# 게임의 기본 도형 이름 (ShapeLibrary.NAMES) 과 커스텀 이름
BUILTIN_NAMES = ("L", "L90", "L180", "LFlip", "U", "UInv", "Square", "Triangle", "HLine", "VLine",
                 "Diag", "DiagInv", "ZigZag")
CUSTOM_NAME = "Custom"
ENSH_TYPE = "enso_shape_templates"


@dataclass
class CustomShape:
    name: str
    points: list[list[float]] = field(default_factory=list)
    closed: bool = False

    @property
    def notes(self) -> int:
        n = len(self.points)
        return n if self.closed else max(0, n - 1)

    def problems(self) -> list[str]:
        out = []
        if self.closed and len(self.points) < 3:
            out.append("닫힌 도형은 점이 3개 이상 필요해요.")
        if not self.closed and len(self.points) < 2:
            out.append("점이 2개 이상 필요해요.")
        return out

    # 변형 -------------------------------------------------------------
    def flipped_x(self) -> "CustomShape":
        return self._with([[1 - x, y] for x, y in self.points], " (좌우)")

    def flipped_y(self) -> "CustomShape":
        return self._with([[x, 1 - y] for x, y in self.points], " (상하)")

    def rotated(self) -> "CustomShape":
        """시계 방향 90도."""
        return self._with([[1 - y, x] for x, y in self.points], " (90°)")

    def reversed(self) -> "CustomShape":
        return self._with(list(reversed(self.points)), " (역순)")

    def _with(self, pts, suffix) -> "CustomShape":
        return CustomShape(self.name + suffix, [[round(clamp(x), 4), round(clamp(y), 4)] for x, y in pts],
                           self.closed)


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
        cs = CustomShape(f"{s.name or '도형'} #{i + 1}", pts, s.closed)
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
                    name=str(d.get("name", "도형")),
                    points=[[clamp(p[0]), clamp(p[1])] for p in d.get("points", [])],
                    closed=bool(d.get("closed", False)),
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


# ---------------------------------------------------------------- .ensh (ENSO 0.7.0 도형 라이브러리)
def _norm_id(name: str) -> str:
    """게임 에디터가 채보에 쓰는 도형 id 를 다시 읽을 때 보는 이름 (소문자, 빈칸→_, 끝 _숫자 뗌)."""
    parts = [p for p in name.strip().lower().replace(" ", "_").split("_") if p]
    if len(parts) > 1 and re.fullmatch(r"[+-]?\d+", parts[-1]):
        parts = parts[:-1]
    return "_".join(parts)


def name_is_reserved(name: str) -> bool:
    """기본 도형 이름이나 Custom 이면 게임이 거부하거나, 채보를 다시 열 때 기본 도형으로 바뀐다."""
    reserved = {n.lower() for n in BUILTIN_NAMES} | {CUSTOM_NAME.lower()}
    return name.strip().lower() in reserved or _norm_id(name) in reserved


def ensh_names(names: list[str]) -> list[str]:
    """내보낼 이름: 비지 않고, 기본 도형·Custom 과 안 겹치고, 서로 (대소문자 무시) 안 겹치게."""
    out, used = [], set()
    for n in names:
        base = (n or "").strip() or "도형"
        if name_is_reserved(base):
            base += " (내 도형)"
        cand, k = base, 2
        while cand.lower() in used:
            cand = f"{base} ({k})"
            k += 1
        used.add(cand.lower())
        out.append(cand)
    return out


def to_ensh(shapes: list[CustomShape], mapper: str = "", chart_name: str = "") -> str:
    """ENSO 에디터의 도형 라이브러리 '가져오기'로 읽을 수 있는 .ensh 내용."""
    templates = []
    for s, name in zip(shapes, ensh_names([s.name for s in shapes])):
        pts = [[clamp(x), clamp(y)] for x, y in s.points]
        if s.closed and len(pts) >= 2:
            pts.append(list(pts[0]))
        if len(pts) < 2:
            continue
        templates.append({
            "name": name,
            "points": [{"x": float(x), "y": float(y)} for x, y in pts],
            "closed": bool(s.closed),
            "base_beats": max(1, len(pts) - 1),
            "chart_name": chart_name.strip(),
            "mapper": mapper.strip(),
        })
    return json.dumps({"version": 1, "type": ENSH_TYPE, "templates": templates}, ensure_ascii=False, indent="\t")


def _point(v):
    if isinstance(v, dict) and "x" in v and "y" in v:
        return [float(v["x"]), float(v["y"])]
    if isinstance(v, (list, tuple)) and len(v) >= 2:
        return [float(v[0]), float(v[1])]
    return None


def from_ensh(text: str) -> list[CustomShape]:
    """.ensh 또는 게임의 shape_templates.json → 내 도형 (이름 그대로, 닫힌 도형은 겹친 끝점 뺌)."""
    data = json.loads(text)
    items = data.get("templates", []) if isinstance(data, dict) else data if isinstance(data, list) else []
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        try:
            pts = [p for p in (_point(v) for v in it.get("points", []) or []) if p is not None]
        except (TypeError, ValueError):
            continue
        pts = [[round(clamp(x), 4), round(clamp(y), 4)] for x, y in pts]
        closed = bool(it.get("closed", False))
        if closed and len(pts) >= 2 and pts[0] == pts[-1]:
            pts = pts[:-1]
        if closed and len(pts) < 3:          # 닫힌 2점 = 갔다가 돌아오는 선
            closed, pts = False, pts + pts[:1]
        if len(pts) < 2:
            continue
        name = str(it.get("name", "") or "").strip() or "도형"
        out.append(CustomShape(name, pts, closed))
    return out


def game_library_dir() -> str:
    """ENSO 가 도형 라이브러리(shape_templates.json)를 두는 폴더 (user://ENSO_FILES)."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "Godot", "app_userdata", "ENSO", "ENSO_FILES")
