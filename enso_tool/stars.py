"""ENSO 0.7.1 난이도 별점 (DifficultyData.overall_difficulty) 계산.

0.7.0 부터 데드존 개수는 별에 더하지 않는다. 대신 데드존이 화면을 평균 얼마나 막는지
(안전 면적 = 1 - 데드존 합집합 넓이, 시간 평균)에 따라 별이 최대 2배가 된다.

    별 = (속성 부하 + 노트/100*0.4 + 초당 노트/3*1.2) * (2 - 평균 안전 면적)

안전 면적은 게임(0.7.1)과 같은 방법으로 구한다: 데드존 이벤트가 1000개 미만이면 100ms 마다 재서 평균,
1000개 이상이면 48×48 칸 방식(움직이는 데드존은 250ms 마다 맞춤). 이동 중 상태는 Tween.interpolate_value 식.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

SAMPLE_STEP_MS = 100.0

# deadzone 이름 → 게임 Tween 상수 대신 쓰는 이름 (TRANS_QUINTIC 은 게임에서도 QUART 로 바뀜)
_TRANS = {
    "TRANS_LINEAR": "linear", "LINEAR": "linear", "TRANS_SINE": "sine", "TRANS_QUINT": "quint",
    "TRANS_QUAD": "quad", "TRANS_CUBIC": "cubic", "TRANS_QUART": "quart", "TRANS_QUINTIC": "quart",
    "TRANS_EXPO": "expo", "TRANS_ELASTIC": "elastic", "TRANS_BOUNCE": "bounce", "TRANS_BACK": "back",
    "TRANS_CIRC": "circ",
}
_EASE = {"EASE_OUT": "out", "EASE_IN": "in", "EASE_IN_OUT": "in_out"}


# ------------------------------------------------------------------ Godot easing_equations.h (b=0, c=1, d=1)
def _bounce_out(t: float) -> float:
    if t < 1 / 2.75:
        return 7.5625 * t * t
    if t < 2 / 2.75:
        t -= 1.5 / 2.75
        return 7.5625 * t * t + 0.75
    if t < 2.5 / 2.75:
        t -= 2.25 / 2.75
        return 7.5625 * t * t + 0.9375
    t -= 2.625 / 2.75
    return 7.5625 * t * t + 0.984375


def _bounce_in(t: float) -> float:
    return 1 - _bounce_out(1 - t)


def _elastic_in(t: float) -> float:
    if t == 0:
        return 0.0
    if t == 1:
        return 1.0
    t -= 1
    p = 0.3
    s = p / 4
    return -(math.pow(2, 10 * t) * math.sin((t - s) * (2 * math.pi) / p))


def _elastic_out(t: float) -> float:
    if t == 0:
        return 0.0
    if t == 1:
        return 1.0
    p = 0.3
    s = p / 4
    return math.pow(2, -10 * t) * math.sin((t - s) * (2 * math.pi) / p) + 1


def _elastic_in_out(t: float) -> float:
    if t == 0:
        return 0.0
    t *= 2
    if t == 2:
        return 1.0
    p = 0.3 * 1.5
    s = p / 4
    if t < 1:
        t -= 1
        return -0.5 * (math.pow(2, 10 * t) * math.sin((t - s) * (2 * math.pi) / p))
    t -= 1
    return math.pow(2, -10 * t) * math.sin((t - s) * (2 * math.pi) / p) * 0.5 + 1


def _expo_in(t: float) -> float:
    return 0.0 if t == 0 else math.pow(2, 10 * (t - 1)) - 0.001


def _expo_out(t: float) -> float:
    return 1.0 if t == 1 else 1.001 * (-math.pow(2, -10 * t) + 1)


def _expo_in_out(t: float) -> float:
    if t == 0:
        return 0.0
    if t == 1:
        return 1.0
    t *= 2
    if t < 1:
        return 0.5 * math.pow(2, 10 * (t - 1)) - 0.0005
    return 0.5 * 1.0005 * (-math.pow(2, -10 * (t - 1)) + 2)


def _back_in(t: float) -> float:
    s = 1.70158
    return t * t * ((s + 1) * t - s)


def _back_out(t: float) -> float:
    s = 1.70158
    t -= 1
    return t * t * ((s + 1) * t + s) + 1


def _back_in_out(t: float) -> float:
    s = 1.70158 * 1.525
    t *= 2
    if t < 1:
        return 0.5 * (t * t * ((s + 1) * t - s))
    t -= 2
    return 0.5 * (t * t * ((s + 1) * t + s) + 2)


def _pow_in(n):
    return lambda t: t ** n


def _pow_out(n):
    if n % 2:
        return lambda t: (t - 1) ** n + 1
    return lambda t: -((t - 1) ** n - 1)


def _pow_in_out(n):
    def f(t):
        t *= 2
        if t < 1:
            return 0.5 * t ** n
        t -= 2
        return 0.5 * (t ** n + 2) if n % 2 else -0.5 * (t ** n - 2)
    return f


def _quad_in_out(t: float) -> float:
    t *= 2
    if t < 1:
        return 0.5 * t * t
    t -= 1
    return -0.5 * (t * (t - 2) - 1)


def _circ_in(t: float) -> float:
    return -(math.sqrt(max(0.0, 1 - t * t)) - 1)


def _circ_out(t: float) -> float:
    t -= 1
    return math.sqrt(max(0.0, 1 - t * t))


def _circ_in_out(t: float) -> float:
    t *= 2
    if t < 1:
        return -0.5 * (math.sqrt(max(0.0, 1 - t * t)) - 1)
    t -= 2
    return 0.5 * (math.sqrt(max(0.0, 1 - t * t)) + 1)


_EASE_FN = {
    ("linear", "in"): lambda t: t, ("linear", "out"): lambda t: t, ("linear", "in_out"): lambda t: t,
    ("sine", "in"): lambda t: 1 - math.cos(t * math.pi / 2),
    ("sine", "out"): lambda t: math.sin(t * math.pi / 2),
    ("sine", "in_out"): lambda t: -0.5 * (math.cos(math.pi * t) - 1),
    ("quad", "in"): _pow_in(2), ("quad", "out"): lambda t: -t * (t - 2), ("quad", "in_out"): _quad_in_out,
    ("cubic", "in"): _pow_in(3), ("cubic", "out"): _pow_out(3), ("cubic", "in_out"): _pow_in_out(3),
    ("quart", "in"): _pow_in(4), ("quart", "out"): _pow_out(4), ("quart", "in_out"): _pow_in_out(4),
    ("quint", "in"): _pow_in(5), ("quint", "out"): _pow_out(5), ("quint", "in_out"): _pow_in_out(5),
    ("expo", "in"): _expo_in, ("expo", "out"): _expo_out, ("expo", "in_out"): _expo_in_out,
    ("elastic", "in"): _elastic_in, ("elastic", "out"): _elastic_out, ("elastic", "in_out"): _elastic_in_out,
    ("bounce", "in"): _bounce_in, ("bounce", "out"): _bounce_out,
    ("bounce", "in_out"): lambda t: 0.5 * _bounce_in(t * 2) if t < 0.5 else 0.5 * _bounce_out(t * 2 - 1) + 0.5,
    ("back", "in"): _back_in, ("back", "out"): _back_out, ("back", "in_out"): _back_in_out,
    ("circ", "in"): _circ_in, ("circ", "out"): _circ_out, ("circ", "in_out"): _circ_in_out,
}


def ease_value(trans: str, ease: str, t: float) -> float:
    """0..1 진행도 → 게임 Tween 곡선 값 (이름이 이상하면 게임처럼 CUBIC / EASE_OUT)."""
    tr = _TRANS.get(str(trans).strip().upper(), "cubic")
    ea = _EASE.get(str(ease).strip().upper(), "out")
    return _EASE_FN[(tr, ea)](t)


# ------------------------------------------------------------------ 데드존 이벤트
def parse_deadzones(tail: str) -> list[dict]:
    """{deadzone_spawn/trans/del} 줄 → 게임이 불러온 순서 그대로의 이벤트 (ChartParser + _normalize_dz_events)."""
    out: list[dict] = []
    section = ""
    for line in tail.splitlines():
        t = line.strip()
        if t.startswith("{") and t.endswith("}"):
            section = t[1:-1].strip()
            continue
        if section not in ("deadzone_spawn", "deadzone_trans", "deadzone_del"):
            continue
        if not t.startswith("#"):
            continue
        tok = t[1:].replace("\t", " ").split()
        if len(tok) < 2:
            continue
        try:
            ms = float(int(float(tok[0])))
        except ValueError:
            continue
        e = {"action": section[len("deadzone_"):], "time_ms": ms, "id": tok[1]}
        if e["action"] != "del":
            if len(tok) < 3:
                continue
            parts = [p for p in tok[2].split(",") if p != ""]
            if len(parts) < 4:
                continue
            try:
                e["x"], e["y"], e["w"], e["h"] = (float(v) for v in parts[:4])
            except ValueError:
                continue
            e["trans"], e["ease"], e["duration_ms"] = "TRANS_CUBIC", "EASE_OUT", 1000
            if e["action"] == "trans" and len(parts) >= 7:
                e["trans"], e["ease"] = parts[4].strip(), parts[5].strip()
                try:
                    e["duration_ms"] = max(0, int(float(parts[6])))
                except ValueError:
                    pass
        e["g"] = _geometry(e) if e["action"] != "del" else None
        out.append(e)
    # 게임(ChartParser)은 시간만 보고 Godot sort_custom 으로 정렬한다 (같은 ms 끼리 순서가 섞일 수 있음).
    out = godot_sort(out, lambda a, b: int(a["time_ms"]) < int(b["time_ms"]))
    for i, e in enumerate(out):
        e["order"] = i
    return out


def _geometry(e: dict):
    if "g" in e:
        return e["g"]
    return (e["x"], e["y"], min(1.0, max(0.0, e["w"])), min(1.0, max(0.0, e["h"])))


def _settled(e: dict, at: float) -> bool:
    if e["action"] in ("spawn", "del"):
        return True
    d = e["duration_ms"]
    return d <= 0 or at >= e["time_ms"] + d


def _apply(state, e: dict, at: float):
    if e["action"] == "del":
        return None
    if e["action"] == "spawn":
        return _geometry(e)
    target = _geometry(e)
    if state is None:
        return target
    d = e["duration_ms"]
    if d <= 0 or at >= e["time_ms"] + d:
        return target
    k = ease_value(e["trans"], e["ease"], min(1.0, max(0.0, (at - e["time_ms"]) / d)))
    return tuple(a + (b - a) * k for a, b in zip(state, target))


def _state_at(evs: list[dict], last: int, at: float):
    base = last
    while base >= 0 and not _settled(evs[base], at):
        base -= 1
    state, start = None, 0
    if base >= 0:
        b = evs[base]
        state = None if b["action"] == "del" else _geometry(b)
        start = base + 1
    for i in range(start, last + 1):
        state = _apply(state, evs[i], at)
    return state


def union_area(rects) -> float:
    """화면(0..1) 안에서 사각형들의 합집합 넓이 (좌표 압축 + 2차원 누적합, 정확한 값)."""
    if not rects:
        return 0.0
    a = np.asarray(rects, dtype=float)
    x0 = np.clip(a[:, 0], 0.0, 1.0)
    y0 = np.clip(a[:, 1], 0.0, 1.0)
    x1 = np.clip(a[:, 0] + a[:, 2], 0.0, 1.0)
    y1 = np.clip(a[:, 1] + a[:, 3], 0.0, 1.0)
    ok = (x1 > x0) & (y1 > y0)
    if not ok.any():
        return 0.0
    x0, y0, x1, y1 = x0[ok], y0[ok], x1[ok], y1[ok]
    if len(x0) == 1:
        return float((x1[0] - x0[0]) * (y1[0] - y0[0]))
    xs = np.unique(np.concatenate([x0, x1]))
    ys = np.unique(np.concatenate([y0, y1]))
    i0, i1 = np.searchsorted(xs, x0), np.searchsorted(xs, x1)
    j0, j1 = np.searchsorted(ys, y0), np.searchsorted(ys, y1)
    d = np.zeros((len(xs), len(ys)), dtype=np.int32)
    np.add.at(d, (i0, j0), 1)
    np.add.at(d, (i1, j0), -1)
    np.add.at(d, (i0, j1), -1)
    np.add.at(d, (i1, j1), 1)
    cov = d.cumsum(0).cumsum(1)[:-1, :-1] > 0
    area = float(np.diff(xs) @ cov @ np.diff(ys))
    return min(1.0, area)


class _Sweep:
    """시간이 늘어나는 순서로 물을 때 빠르게 데드존 사각형을 돌려준다."""

    def __init__(self, events: list[dict]):
        self.events = events
        self.by_id: dict[str, list[dict]] = {}
        for e in events:
            self.by_id.setdefault(e["id"], []).append(e)
        self.ptr = {k: -1 for k in self.by_id}
        self.gi = -1
        self.active: dict[str, None] = {}      # 순서 유지 (게임의 order 배열)

    def rects(self, at: float) -> list:
        ev = self.events
        while self.gi + 1 < len(ev) and ev[self.gi + 1]["time_ms"] <= at:
            self.gi += 1
            e = ev[self.gi]
            if e["action"] == "del":
                self.active.pop(e["id"], None)
            elif e["id"] not in self.active:
                self.active[e["id"]] = None
        out = []
        for i in self.active:
            evs = self.by_id[i]
            p = self.ptr[i]
            while p + 1 < len(evs) and evs[p + 1]["time_ms"] <= at:
                p += 1
            self.ptr[i] = p
            if p < 0:
                continue
            e = evs[p]
            if e["action"] == "del":
                continue
            st = e["g"] if _settled(e, at) else _state_at(evs, p, at)
            if st is None or st[2] <= 0 or st[3] <= 0:
                continue
            out.append(st)
        return out


def average_safezone_area(events: list[dict], duration_sec: float) -> float:
    """게임(0.7.1) _compute_safezone_area 와 같은 계산 (0..1, 1 = 데드존 없음).
    이벤트 1000개 미만: 100ms 마다 한 번씩 합집합 넓이를 잰다.
    1000개 이상: 48×48 칸으로 나눠 칸 가운데가 덮였는지 세고, 움직이는 데드존은 250ms 마다 맞춘다."""
    if not events:
        return 1.0
    duration_ms = max(0.0, duration_sec * 1000.0)
    last_ms = 0.0
    for e in events:
        last_ms = max(last_ms, e["time_ms"])
        if e["action"] == "trans":
            last_ms = max(last_ms, e["time_ms"] + e["duration_ms"])
    duration_ms = max(duration_ms, last_ms)
    if duration_ms <= 0:
        return min(1.0, max(0.0, 1.0 - union_area(_Sweep(events).rects(0.0))))
    if len(events) >= GRID_EVENT_THRESHOLD:
        return _grid_safe_area(events, duration_ms)
    sw = _Sweep(events)
    count = max(1, math.ceil(duration_ms / SAMPLE_STEP_MS))
    dt = duration_ms / count
    covered = 0.0
    for i in range(count):
        covered += min(1.0, max(0.0, 1.0 - union_area(sw.rects((i + 0.5) * dt)))) * dt
    return min(1.0, max(0.0, covered / duration_ms))


# ------------------------------------------------------------------ 0.7.1 칸 방식 (이벤트 1000개 이상)
GRID_EVENT_THRESHOLD = 1000
GRID_STEP_MS = 250.0
GRID_RES = 48
_EPS = 1e-6


def _f32(v: float) -> float:
    return float(np.float32(v))


def _f32_end(pos: float, size: float) -> float:
    return float(np.float32(pos) + np.float32(size))


def _clamp_rect(r):
    """게임 _dz_clamp_rect (Rect2 는 32비트 float). 빈 사각형 = None."""
    if r is None:
        return None
    px, py, sx, sy = r
    x0 = min(1.0, max(0.0, px))
    y0 = min(1.0, max(0.0, py))
    x1 = min(1.0, max(0.0, _f32_end(px, sx)))
    y1 = min(1.0, max(0.0, _f32_end(py, sy)))
    if x1 <= x0 + _EPS or y1 <= y0 + _EPS:
        return None
    return (_f32(x0), _f32(y0), _f32(x1 - x0), _f32(y1 - y0))


def _event_rect(e: dict):
    return _clamp_rect((_f32(e["x"]), _f32(e["y"]), _f32(e["w"]), _f32(e["h"])))


def _cell_bounds(r):
    c = _clamp_rect(r)
    if c is None or c[2] <= 0 or c[3] <= 0:
        return None
    n = GRID_RES
    x0 = min(n - 1, max(0, math.ceil(c[0] * n - 0.5)))
    y0 = min(n - 1, max(0, math.ceil(c[1] * n - 0.5)))
    x1 = min(n - 1, max(x0, math.floor(_f32_end(c[0], c[2]) * n - 0.5)))
    y1 = min(n - 1, max(y0, math.floor(_f32_end(c[1], c[3]) * n - 0.5)))
    return x0, y0, x1, y1


def _same(a, b) -> bool:
    a = a or (0.0, 0.0, 0.0, 0.0)
    b = b or (0.0, 0.0, 0.0, 0.0)
    return all(abs(p - q) <= _EPS for p, q in zip(a, b))


def _interp(info: dict, at: float):
    s, tg = info["start"], info["target"]
    a, b = info["start_ms"], info["end_ms"]
    if at <= a:
        return s
    if at >= b or b <= a:
        return tg
    k = ease_value(info["trans"], info["ease"], min(1.0, max(0.0, (at - a) / (b - a))))
    out = []
    for p, q in zip(s, tg if tg is not None else (0.0, 0.0, 0.0, 0.0)):
        end = p + (q - p)
        out.append(_f32(p + (end - p) * k))
    return tuple(out)


class _Grid:
    def __init__(self):
        self.cov = np.zeros((GRID_RES, GRID_RES), dtype=np.int32)
        self.active: dict[str, tuple] = {}

    def covered(self) -> int:
        return int(np.count_nonzero(self.cov))

    def _paint(self, r, d: int):
        b = _cell_bounds(r)
        if b is not None:
            x0, y0, x1, y1 = b
            self.cov[y0:y1 + 1, x0:x1 + 1] += d

    def remove(self, i: str):
        r = self.active.pop(i, None)
        if r is not None:
            self._paint(r, -1)

    def add(self, i: str, r):
        c = _clamp_rect(r)
        if c is None:
            return
        self.active[i] = c
        self._paint(c, 1)

    def move(self, i: str, old, new):
        if _cell_bounds(old) is None:
            self.add(i, new)
            return
        if _cell_bounds(new) is None:
            self.remove(i)
            return
        self._paint(old, -1)
        self.active[i] = new
        self._paint(new, 1)

    def sync_one(self, i: str, info: dict, at: float):
        nxt = _interp(info, at)
        cur = self.active.get(i)
        if cur is None:
            self.add(i, nxt)
        elif not _same(cur, nxt):
            self.move(i, cur, nxt)

    def sync_all(self, moving: dict, at: float):
        done = []
        for i, info in moving.items():
            self.sync_one(i, info, at)
            if at >= info["end_ms"] - _EPS:
                done.append(i)
        for i in done:
            del moving[i]


def _grid_safe_area(events: list[dict], duration_ms: float) -> float:
    g = _Grid()
    moving: dict[str, dict] = {}
    cells = GRID_RES * GRID_RES
    safe_sum = 0.0
    now = 0.0
    last_sync = 0.0
    for e in events:
        t = max(0.0, e["time_ms"])
        while now < t - _EPS:
            nxt = t
            if moving and t - last_sync >= GRID_STEP_MS - _EPS:
                nxt = min(max(now, last_sync + GRID_STEP_MS), t)
                g.sync_all(moving, nxt)
                last_sync = nxt
            safe_sum += min(1.0, max(0.0, 1.0 - g.covered() / cells)) * (nxt - now)
            now = nxt
        i, act = e["id"], e["action"]
        if i in moving:
            g.sync_one(i, moving[i], t)
        prev = g.active.get(i)
        moving.pop(i, None)
        if act == "del":
            g.remove(i)
            continue
        target = _event_rect(e)
        if act == "trans":
            dur = max(0, int(e["duration_ms"]))
            if dur <= 0 or _same(prev, target):
                if prev is None or not _same(prev, target):
                    g.remove(i)
                    g.add(i, target)
            elif prev is None:
                g.add(i, target)
            else:
                moving[i] = {"start": prev, "target": target, "start_ms": t, "end_ms": t + float(dur),
                             "trans": e["trans"], "ease": e["ease"]}
        elif prev is None or not _same(prev, target):
            g.remove(i)
            g.add(i, target)
    while now < duration_ms - _EPS:
        nxt = duration_ms
        if moving:
            nxt = min(now + GRID_STEP_MS, duration_ms)
            g.sync_all(moving, nxt)
        safe_sum += min(1.0, max(0.0, 1.0 - g.covered() / cells)) * (nxt - now)
        now = nxt
    return min(1.0, max(0.0, safe_sum / duration_ms))


@lru_cache(maxsize=64)
def _safe_area_cached(tail: str, duration_sec: float) -> float:
    return average_safezone_area(parse_deadzones(tail), duration_sec)


def safe_area(tail: str, duration_sec: float) -> float:
    if "deadzone_" not in tail:
        return 1.0
    return _safe_area_cached(tail, round(duration_sec, 6))


def overall_difficulty(chart) -> float:
    """ENSO 0.7.1 DifficultyData.overall_difficulty."""
    from .chart import DEFAULT_DIFF_VALUE, DIFF_KEYS
    vals = [chart.get_float(k, DEFAULT_DIFF_VALUE) for k in DIFF_KEYS]
    property_load = sum(vals) * 0.025
    times = [t for s in chart.shapes for t in s.times]
    notes = len(times)
    end_sec = chart.get_float("end_song_position", 0.0) / 1000.0
    bpm = chart.get_float("bpm", 0.0)
    if times and max(times) > min(times):
        duration = max(1.0, (max(times) - min(times)) / 1000.0)
    elif end_sec > 0:
        duration = max(1.0, end_sec)
    elif bpm > 0:
        duration = max(1.0, 60.0 / (bpm / 60.0) * 16.0)
    else:
        duration = 1.0
    beat_star = property_load + notes / 100.0 * 0.4 + (notes / duration) / 3.0 * 1.2
    last_note_sec = max(0.0, max(times) / 1000.0) if times else 0.0
    sa = safe_area(chart.tail, max(end_sec, last_note_sec))
    return max(0.0, beat_star * (2.0 - sa))


# ------------------------------------------------------------------ Godot sort_custom (SortArray, introsort)
_INTRO_THRESHOLD = 16


def godot_sort(arr: list, less) -> list:
    """Godot 의 Array.sort_custom 과 같은 순서로 정렬 (안정 정렬이 아님: 같은 값끼리 순서가 바뀔 수 있다).
    게임은 데드존 이벤트를 시간만으로 이렇게 정렬하므로, 같은 ms 이벤트의 실제 순서를 알 수 있다."""
    a = list(arr)
    n = len(a)

    def median_of_3(x, y, z):
        if less(x, y):
            if less(y, z):
                return y
            if less(x, z):
                return z
            return x
        if less(x, z):
            return x
        if less(y, z):
            return z
        return y

    def push_heap(first, hole, top, value):
        parent = (hole - 1) // 2
        while hole > top and less(a[first + parent], value):
            a[first + hole] = a[first + parent]
            hole = parent
            parent = (hole - 1) // 2
        a[first + hole] = value

    def adjust_heap(first, hole, length, value):
        top = hole
        second = 2 * hole + 2
        while second < length:
            if less(a[first + second], a[first + second - 1]):
                second -= 1
            a[first + hole] = a[first + second]
            hole = second
            second = 2 * (second + 1)
        if second == length:
            a[first + hole] = a[first + second - 1]
            hole = second - 1
        push_heap(first, hole, top, value)

    def pop_heap_to(first, last, result, value):
        a[result] = a[first]
        adjust_heap(first, 0, last - first, value)

    def make_heap(first, last):
        if last - first < 2:
            return
        length = last - first
        parent = (length - 2) // 2
        while True:
            adjust_heap(first, parent, length, a[first + parent])
            if parent == 0:
                return
            parent -= 1

    def sort_heap(first, last):
        while last - first > 1:
            pop_heap_to(first, last - 1, last - 1, a[last - 1])
            last -= 1

    def partial_sort(first, last, middle):
        make_heap(first, middle)
        for i in range(middle, last):
            if less(a[i], a[first]):
                pop_heap_to(first, middle, i, a[i])
        sort_heap(first, middle)

    def partitioner(first, last, pivot):
        while True:
            while less(a[first], pivot):
                first += 1
            last -= 1
            while less(pivot, a[last]):
                last -= 1
            if not first < last:
                return first
            a[first], a[last] = a[last], a[first]
            first += 1

    def introsort(first, last, depth):
        while last - first > _INTRO_THRESHOLD:
            if depth == 0:
                partial_sort(first, last, last)
                return
            depth -= 1
            cut = partitioner(first, last, median_of_3(a[first], a[first + (last - first) // 2], a[last - 1]))
            introsort(cut, last, depth)
            last = cut

    def unguarded_linear_insert(last, value):
        nxt = last - 1
        while less(value, a[nxt]):
            a[last] = a[nxt]
            last = nxt
            nxt -= 1
        a[last] = value

    def linear_insert(first, last):
        val = a[last]
        if less(val, a[first]):
            for i in range(last, first, -1):
                a[i] = a[i - 1]
            a[first] = val
        else:
            unguarded_linear_insert(last, val)

    def insertion_sort(first, last):
        if first == last:
            return
        for i in range(first + 1, last):
            linear_insert(first, i)

    if n > 1:
        depth = 0
        k = n
        while k != 1:
            k >>= 1
            depth += 1
        introsort(0, n, depth * 2)
        if n > _INTRO_THRESHOLD:
            insertion_sort(0, _INTRO_THRESHOLD)
            for i in range(_INTRO_THRESHOLD, n):
                unguarded_linear_insert(i, a[i])
        else:
            insertion_sort(0, n)
    return a
