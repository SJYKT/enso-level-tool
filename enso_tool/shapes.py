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

import datetime as _dt
import hashlib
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


# ---------------------------------------------------------------- 내 도형 정리
CLOSE_TOL = 0.05     # 열린 도형의 끝점이 첫 점에서 이만큼(가로·세로 모두) 안이면 닫힌 도형을 잘못 만든 것
SAME_TOL = 0.002     # 좌표가 이만큼 안으로 같으면 같은 도형


def _near(a, b, tol) -> bool:
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def tidy_shapes(shapes: list[CustomShape]) -> tuple[list[CustomShape], list[str]]:
    """(1) 첫 점과 끝점이 (거의) 같은 열린 도형 → 닫힌 도형 (끝점 뺌, 노트 수 그대로)
    (2) 닫힌 도형에 첫 점이 끝에 한 번 더 있으면 뺌
    (3) 좌표가 같은 도형은 앞의 것 하나만 남김.  바뀐 내용을 글로 돌려준다."""
    out: list[CustomShape] = []
    notes: list[str] = []
    for sh in shapes:
        pts = [list(p) for p in sh.points]
        closed = sh.closed
        if len(pts) >= 4 and _near(pts[0], pts[-1], CLOSE_TOL):
            if not closed:
                notes.append(f"'{sh.name}' 닫힌 도형으로 바꿈")
            closed, pts = True, pts[:-1]
        dup = next((o for o in out if o.closed == closed and len(o.points) == len(pts)
                    and all(_near(a, b, SAME_TOL) for a, b in zip(o.points, pts))), None)
        if dup is not None:
            notes.append(f"'{sh.name}' 지움 (같은 좌표: '{dup.name}')")
            continue
        if closed != sh.closed or pts != sh.points:
            sh = CustomShape(sh.name, pts, closed)
        out.append(sh)
    return out, notes


# ---------------------------------------------------------------- 게임 도형 라이브러리 맞추기
GAME_LIBRARY_FILE = "shape_templates.json"
BACKUP_DIR = "tool_backups"
BACKUP_KEEP = 20


def _template_id(name: str) -> str:
    return "tmpl_tool_" + hashlib.sha1(name.strip().lower().encode("utf-8")).hexdigest()[:12]


def game_templates(shapes: list[CustomShape]) -> list[dict]:
    """게임 shape_templates.json 의 templates.
    - 좌표는 채보와 같은 소수 셋째 자리: 게임은 레벨을 가져올 때 채보 도형과 라이브러리 도형을
      '%.4f' 좌표로 비교해서 같으면 새로 안 넣는다 (ensz_archive.gd _store_has_template_signature_with_origin)
    - chart_name·mapper 는 비움: 비어 있으면 어느 레벨에서 온 같은 모양이든 같은 것으로 본다"""
    out = []
    for sh, name in zip(shapes, ensh_names([x.name for x in shapes])):
        pts = [[round(clamp(x), 3), round(clamp(y), 3)] for x, y in sh.points]
        if sh.closed and len(pts) >= 2:
            pts.append(list(pts[0]))
        if len(pts) < 2:
            continue
        out.append({
            "id": _template_id(name),
            "name": name,
            "points": [{"x": float(x), "y": float(y)} for x, y in pts],
            "closed": bool(sh.closed),
            "base_beats": max(1, len(pts) - 1),
            "chart_name": "",
            "mapper": "",
        })
    return out


def _comparable(templates) -> list:
    keys = ("name", "closed", "base_beats", "chart_name", "mapper")
    res = []
    for t in templates if isinstance(templates, list) else []:
        if not isinstance(t, dict):
            return [None]
        pts = []
        for v in t.get("points", []) or []:
            p = _point(v)
            pts.append(None if p is None else (round(p[0], 4), round(p[1], 4)))
        res.append(tuple(str(t.get(k, "")) for k in keys) + (tuple(pts),))
    return res


@dataclass
class SyncResult:
    status: str            # written / same / no_game / error
    count: int = 0
    path: str = ""
    backup: str = ""
    removed: int = 0       # 게임에만 있던 도형 수 (지운 것)
    error: str = ""


def sync_game_library(shapes: list[CustomShape], lib_dir: str | None = None,
                      now: _dt.datetime | None = None) -> SyncResult:
    """게임의 커스텀 도형 라이브러리를 내 도형과 똑같게 덮어쓴다 (기본 도형은 게임 안에 따로 있음).
    바뀔 때만 쓰고, 쓰기 전 원래 파일은 tool_backups/ 에 남긴다 (최근 20개)."""
    lib_dir = lib_dir or game_library_dir()
    path = os.path.join(lib_dir, GAME_LIBRARY_FILE)
    if not os.path.isdir(os.path.dirname(lib_dir)):
        return SyncResult("no_game", path=path)
    templates = game_templates(shapes)
    old_raw, old_templates = None, None
    try:
        with open(path, "rb") as f:
            old_raw = f.read()
        data = json.loads(old_raw.decode("utf-8-sig"))
        old_templates = data.get("templates") if isinstance(data, dict) else None
    except (OSError, ValueError):
        pass
    if old_templates is not None and _comparable(old_templates) == _comparable(templates):
        return SyncResult("same", len(templates), path)
    mine = {t["name"].strip().lower() for t in templates}
    removed = sum(1 for t in old_templates or [] if isinstance(t, dict)
                  and str(t.get("name", "")).strip().lower() not in mine)
    try:
        os.makedirs(lib_dir, exist_ok=True)
        backup = ""
        if old_raw:
            bdir = os.path.join(lib_dir, BACKUP_DIR)
            os.makedirs(bdir, exist_ok=True)
            stamp = (now or _dt.datetime.now()).strftime("%Y%m%d_%H%M%S_%f")
            backup = os.path.join(bdir, f"shape_templates_{stamp}.json")
            with open(backup, "wb") as f:
                f.write(old_raw)
            olds = sorted(x for x in os.listdir(bdir) if x.startswith("shape_templates_") and x.endswith(".json"))
            for x in olds[:-BACKUP_KEEP]:
                try:
                    os.remove(os.path.join(bdir, x))
                except OSError:
                    pass
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps({"version": 1, "templates": templates}, ensure_ascii=False, indent="\t"))
        os.replace(tmp, path)
    except OSError as e:
        return SyncResult("error", len(templates), path, error=str(e))
    return SyncResult("written", len(templates), path, backup, removed)
