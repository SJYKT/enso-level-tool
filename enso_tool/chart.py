"""ENSO 채보(.enso) 읽기/쓰기.

형식은 ENSO 0.6.3 의 ChartParser / ChartExporter 동작을 그대로 따른다.

    [metadata]
    name = ...
    [notes]
    [[open_shape]]        # 열린 도형
    @ <ms> <x> <y>        # 타이밍이 있는 꼭짓점
    ! <x> <y>             # 타이밍 없는 끝점
    [(closed_shape)]      # 닫힌 도형
    [[solo_1]]            # 도형이 아직 없는 타이밍 (에디터용)
    @ <ms>
    {deadzone_spawn} ... {flickers} ...   # 그대로 보존
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

COMMON_KEYS = [
    "name", "source", "mapper", "song", "color_scheme", "preview_start",
    "bpm", "beat0",
]
DIFF_KEYS = ["health_gain", "health_drain", "shape_accuracy", "time_accuracy"]
TRAILING_KEYS = ["bg", "video_bg"]
DEFAULT_DIFF_VALUE = 5.0


def is_solo_name(name: str) -> bool:
    return name.strip().lower().startswith("solo")


def fmt_coord(v: float) -> str:
    if math.isclose(v, round(v), abs_tol=1e-6):
        return str(int(round(v)))
    return ("%.3f" % v).rstrip("0").rstrip(".")


def fmt_number(v: float) -> str:
    """ENSO 내보내기와 같은 방식: 정수면 정수로, 아니면 그대로."""
    v = float(v)
    if math.isclose(v, math.floor(v), abs_tol=1e-9):
        return str(int(math.floor(v)))
    return "%.15g" % v


@dataclass
class Point:
    x: float = 0.5
    y: float = 0.5
    time: int | None = None      # None = '!' 끝점
    has_coords: bool = True      # '@ t' 만 있는 경우 False


@dataclass
class Shape:
    name: str
    closed: bool = False
    spam: int = 0
    points: list[Point] = field(default_factory=list)

    @property
    def is_solo(self) -> bool:
        return is_solo_name(self.name) or not self.name.strip()

    @property
    def times(self) -> list[int]:
        return [p.time for p in self.points if p.time is not None]

    def first_time(self) -> int:
        t = self.times
        return min(t) if t else 2 ** 62


@dataclass
class EnsoChart:
    meta: list[list[str]] = field(default_factory=list)   # [[key, value], ...] 순서 유지
    shapes: list[Shape] = field(default_factory=list)
    tail: str = ""                                          # {deadzone_*}, {flickers} 원문

    # ---------- metadata ----------
    def get(self, key: str, default: str | None = None) -> str | None:
        for k, v in self.meta:
            if k.lower() == key.lower():
                return v
        return default

    def set(self, key: str, value) -> None:
        value = "" if value is None else str(value)
        for kv in self.meta:
            if kv[0].lower() == key.lower():
                kv[1] = value
                return
        self.meta.append([key, value])

    def remove(self, key: str) -> None:
        self.meta = [kv for kv in self.meta if kv[0].lower() != key.lower()]

    def get_float(self, key: str, default: float = 0.0) -> float:
        try:
            return float(self.get(key, ""))
        except (TypeError, ValueError):
            return default

    # ---------- notes ----------
    @property
    def all_times(self) -> list[int]:
        return sorted({t for s in self.shapes for t in s.times})

    @property
    def note_count(self) -> int:
        return sum(len(s.times) for s in self.shapes)

    @property
    def real_shapes(self) -> list[Shape]:
        return [s for s in self.shapes if not s.is_solo]

    @property
    def solo_count(self) -> int:
        return sum(1 for s in self.shapes if s.is_solo)

    def dead_zone_count(self) -> int:
        n, section = 0, ""
        for line in self.tail.splitlines():
            t = line.strip()
            if t.startswith("{") and t.endswith("}"):
                section = t[1:-1].strip()
                continue
            if section.startswith("deadzone_") and t.startswith("#"):
                parts = t[1:].replace("\t", " ").split()
                if len(parts) >= 2 and _is_float(parts[0]):
                    n += 1
        return n

    def overall_difficulty(self) -> float:
        """DifficultyData.overall_difficulty 와 같은 계산."""
        vals = [self.get_float(k, DEFAULT_DIFF_VALUE) for k in DIFF_KEYS]
        property_load = sum(vals) * 0.025
        times = [t for s in self.shapes for t in s.times]
        notes = len(times)
        if times and max(times) > min(times):
            duration = max(1.0, (max(times) - min(times)) / 1000.0)
        else:
            end = self.get_float("end_song_position", 0.0) / 1000.0
            bpm = self.get_float("bpm", 0.0)
            duration = max(1.0, end) if end > 0 else (max(1.0, 60.0 / bpm * 16.0) if bpm > 0 else 1.0)
        dz = self.dead_zone_count()
        chart_load = notes / 100.0 * 0.4 + (notes / duration) / 3.0 * 1.2 + dz / 10.0 * 0.6 + (dz / duration) * 1.2
        return max(0.0, property_load + chart_load)

    # ---------- parse / write ----------
    @classmethod
    def parse(cls, text: str) -> "EnsoChart":
        chart = cls()
        text = text.replace("\r\n", "\n").lstrip("﻿")
        section = ""
        cur: Shape | None = None
        tail_lines: list[str] = []
        in_tail = False
        for raw in text.split("\n"):
            trimmed = raw.strip()
            if trimmed.startswith("{") and trimmed.endswith("}") and len(trimmed) > 2:
                in_tail = True
            if in_tail:
                tail_lines.append(raw.rstrip())
                continue
            line = _strip_comment(raw).strip()
            if not line:
                continue
            if line.startswith("[") and line.endswith("]") and len(line) > 2:
                if line.startswith("[(") or line.startswith("[["):
                    if cur is not None:
                        chart.shapes.append(cur)
                    cur = Shape(name=_shape_name(line), closed=not line.startswith("[["))
                    continue
                section = line[1:-1].strip().lower()
                continue
            if section == "metadata":
                if "=" in line:
                    k, v = line.split("=", 1)
                    chart.meta.append([k.strip(), v.strip()])
            elif section == "notes":
                tok = line.split()
                if tok[0] == "@" and len(tok) >= 2:
                    p = Point(time=int(round(float(tok[1]))))
                    if len(tok) >= 4:
                        p.x, p.y = float(tok[2]), float(tok[3])
                    else:
                        p.has_coords = False
                    if cur is None:
                        cur = Shape(name="", closed=True)
                    cur.points.append(p)
                elif tok[0] == "!" and len(tok) >= 3 and cur is not None:
                    cur.points.append(Point(x=float(tok[1]), y=float(tok[2])))
                elif tok[0] == "spam" and cur is not None:
                    cur.spam = _parse_spam(tok)
        if cur is not None:
            chart.shapes.append(cur)
        chart.tail = "\n".join(tail_lines).strip()
        return chart

    def to_text(self, update_overall: bool = True) -> str:
        if update_overall:
            self.set("overall_difficulty", fmt_number(self.overall_difficulty()))
        order = COMMON_KEYS + ["overall_difficulty"] + DIFF_KEYS + TRAILING_KEYS
        present = {k.lower(): (k, v) for k, v in self.meta}
        lines = ["[metadata]"]
        for key in order:
            if key in present and present[key][1] != "":
                lines.append(f"{key} = {present[key][1]}")
        for k, v in self.meta:
            if k.lower() not in order and v != "":
                lines.append(f"{k} = {v}")
        lines += ["", "[notes]"]
        out = "\n".join(lines) + "\n"

        used_names: dict[str, int] = {}
        blocks = []
        solo_times: list[int] = []
        for shape in sorted(self.shapes, key=lambda s: s.first_time()):
            if not shape.times:
                continue
            if shape.is_solo:
                solo_times.extend(shape.times)
                continue
            name = _unique(shape.name, used_names)
            head = f"[({name})]" if shape.closed else f"[[{name}]]"
            body = [head]
            if shape.spam > 0:
                body.append(f"spam = {shape.spam}")
            for p in shape.points:
                if p.time is not None:
                    body.append(f"@ {p.time} {fmt_coord(p.x)} {fmt_coord(p.y)}" if p.has_coords else f"@ {p.time}")
                else:
                    body.append(f"! {fmt_coord(p.x)} {fmt_coord(p.y)}")
            blocks.append("\n".join(body) + "\n\n")
        for i, t in enumerate(sorted(set(solo_times))):
            blocks.append(f"[[solo_{i + 1}]]\n@ {t}\n\n")
        out += "".join(blocks) if blocks else "\n"
        if self.tail.strip():
            out += ("\n" if not out.endswith("\n\n") else "") + self.tail.strip() + "\n\n"
        return out

    def flickers(self) -> list[tuple[int, str, int, int]]:
        """{flickers}: [(시간, id, 플릭 수, 길이 ms)]."""
        out, section = [], ""
        for line in self.tail.splitlines():
            t = line.strip()
            if t.startswith("{") and t.endswith("}"):
                section = t[1:-1].strip()
            elif section == "flickers" and t.startswith("#"):
                tok = t[1:].split()
                if len(tok) >= 3 and _is_float(tok[0]):
                    pay = tok[2].split(",")
                    if len(pay) >= 2 and _is_float(pay[0]) and _is_float(pay[1]):
                        out.append((int(float(tok[0])), tok[1], int(float(pay[0])), int(float(pay[1]))))
        return out

    def add_flickers(self, items: list[tuple[int, int, int]], near_ms: int = 150) -> int:
        """플리커 [(시간, 플릭 수, 길이 ms)] 추가. 이미 가까운 시간에 있으면 건너뛴다. 추가한 수."""
        have = self.flickers()
        times = [t for t, *_ in have]
        ids = [int(i) for _, i, _, _ in have if i.isdigit()]
        nid = (max(ids) if ids else len(have)) + 1
        new = []
        for t, n, d in sorted(items):
            if any(abs(t - x) <= near_ms for x in times):
                continue
            new.append(f"#{int(t)} {nid} {max(0, int(n))},{max(0, int(d))}")
            times.append(t)
            nid += 1
        if not new:
            return 0
        lines = self.tail.splitlines()
        start = next((k for k, l in enumerate(lines) if l.strip() == "{flickers}"), None)
        if start is None:
            body = "{flickers}\n#song_ms id flicks,dur\n" + "\n".join(new)
            self.tail = (self.tail.strip() + "\n\n" + body).strip()
            return len(new)
        end = start + 1
        while end < len(lines) and not (lines[end].strip().startswith("{") and lines[end].strip().endswith("}")):
            end += 1
        while end > start + 1 and not lines[end - 1].strip():
            end -= 1
        lines[end:end] = new
        self.tail = "\n".join(lines).strip()
        return len(new)

    def shift_tail(self, ms: int) -> None:
        """데드존/플리커 시간(#<ms> ...)을 같이 민다."""
        out, section = [], ""
        for line in self.tail.splitlines():
            t = line.strip()
            if t.startswith("{") and t.endswith("}"):
                section = t[1:-1].strip()
            elif (section.startswith("deadzone_") or section == "flickers") and t.startswith("#"):
                parts = t[1:].split(None, 1)
                if parts and _is_float(parts[0]):
                    new_t = max(0, int(float(parts[0])) + ms)
                    line = f"#{new_t}" + (" " + parts[1] if len(parts) > 1 else "")
            out.append(line)
        self.tail = "\n".join(out)

    def copy(self) -> "EnsoChart":
        import copy
        return copy.deepcopy(self)


def solo_shapes(times) -> list[Shape]:
    return [Shape(name=f"solo_{i + 1}", points=[Point(time=int(t), has_coords=False)]) for i, t in enumerate(sorted(set(times)))]


def _unique(name: str, used: dict[str, int]) -> str:
    base = name.strip() or "shape"
    n = used.get(base, 0) + 1
    used[base] = n
    return base if n == 1 else f"{base}_{n}"


def _strip_comment(raw: str) -> str:
    if raw.startswith("#"):
        return ""
    cut = raw.find(" #")
    if cut == -1:
        cut = raw.find("\t#")
    return raw if cut == -1 else raw[:cut]


def _shape_name(header: str) -> str:
    h = header.strip()
    for p in ("[(", "[["):
        if h.startswith(p):
            h = h[2:]
    for s in (")]", "]]"):
        if h.endswith(s):
            h = h[:-2]
    return h.strip()


def _parse_spam(tok: list[str]) -> int:
    if len(tok) >= 3 and tok[1] == "=":
        try:
            return max(0, int(tok[2]))
        except ValueError:
            return 0
    if len(tok) >= 2:
        raw = tok[1].lstrip("=")
        if re.fullmatch(r"-?\d+", raw):
            return max(0, int(raw))
    return 1


def _is_float(s: str) -> bool:
    try:
        float(s)
        return True
    except ValueError:
        return False


def sanitize_difficulty_filename(raw: str) -> str:
    """ChartExporter._sanitize_difficulty_filename 과 동일."""
    out = raw.strip().lower()
    for ch in '/\\:*?"<>| ':
        out = out.replace(ch, "_")
    while "__" in out:
        out = out.replace("__", "_")
    out = out.strip().rstrip(".").rstrip("_")
    return out or "difficulty"


def _is_up(ch: str) -> bool:
    return ch.isupper()


def _is_low(ch: str) -> bool:
    return ch.islower()


def godot_capitalize(s: str) -> str:
    """Godot String.capitalize (게임이 난이도 파일 이름을 보여 주는 방식: sj's_insane → Sj's Insane)."""
    if not s:
        return s
    out, start = [], 0
    n = len(s)
    for i in range(1, n):
        pu, pl, pd = _is_up(s[i - 1]), _is_low(s[i - 1]), s[i - 1].isdigit()
        cu, cl, cd = _is_up(s[i]), _is_low(s[i]), s[i].isdigit()
        nl = i + 1 < n and _is_low(s[i + 1])
        if (pl and cu) or ((pu or pd) and cu and nl) or (pd and cl and nl) or ((pu or pl) and cd):
            out.append(s[start:i] + "_")
            start = i
    out.append(s[start:])
    aux = "".join(out).lower().replace("_", " ")
    aux = aux.strip("".join(chr(c) for c in range(33)))
    words = [w[0].upper() + w[1:] for w in aux.split(" ") if w]
    return " ".join(words)


def format_overall(x: float) -> str:
    """DifficultyData.format_overall: 소수 둘째 자리, 끝의 0 은 뗀다 (게임 표시와 같게)."""
    return f"{max(x, 0.0):.2f}".rstrip("0").rstrip(".")


def sanitize_folder_name(raw: str) -> str:
    out = raw.strip()
    for ch in '/\\:*?"<>|':
        out = out.replace(ch, "_")
    out = out.strip().rstrip(".")
    while "  " in out:
        out = out.replace("  ", " ")
    if not out:
        out = "untitled"
    return out[:120].strip()
