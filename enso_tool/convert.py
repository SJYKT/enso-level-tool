"""osu! map (any mode) -> ENSO timings, with per-difficulty conversion options."""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field

from .chart import EnsoChart, Point, Shape, solo_shapes
from .osu import OsuMap

# How each kind of osu! object becomes ENSO notes
HEAD = "head"      # one note at the start
POINTS = "points"  # separate notes at start, ticks, repeats and end (mania hold: head + tail)
LONG = "long"      # one ENSO long note (line back and forth) through those points
SKIP = "skip"      # left out
FLICKER = "flicker"
NOTE = "note"

LONG_POINTS = [(0.0, 0.5), (1.0, 0.5)]   # horizontal line, same as the ENSO editor's HLine


@dataclass
class ConvertOptions:
    columns: list[int] | None = None   # mania: columns to use (0 = leftmost). None = all
    hold: str = HEAD                   # mania hold notes: HEAD / POINTS / LONG
    slider: str = HEAD                 # sliders, drumrolls, juice streams: HEAD / POINTS / LONG
    spinner: str = FLICKER             # spinners, denden, banana showers: FLICKER / NOTE / SKIP
    merge_ms: int = 10                 # notes closer than this become one
    flicks_per_sec: float = 2.0


@dataclass
class ConvertResult:
    notes: list[int] = field(default_factory=list)          # single timings
    longs: list[list[int]] = field(default_factory=list)    # long notes (times of each point)
    flickers: list[tuple[int, int, int]] = field(default_factory=list)
    merged: int = 0
    split: int = 0     # long notes that had other notes inside, so their points became single notes

    @property
    def note_count(self) -> int:
        return len(self.notes) + sum(len(x) for x in self.longs)

    def summary(self) -> str:
        s = f"{self.note_count} notes"
        extra = []
        if self.longs:
            extra.append(f"{len(self.longs)} long")
        if self.flickers:
            extra.append(f"{len(self.flickers)} flicker")
        if self.split:
            extra.append(f"{self.split} long split by notes inside")
        if self.merged:
            extra.append(f"{self.merged} merged")
        return s + (f" ({', '.join(extra)})" if extra else "")


def hold_end(m: OsuMap, h) -> int | None:
    """mania hold note end time (ms)."""
    try:
        return int(float(h.rest.split(",")[1].split(":")[0]))
    except (ValueError, IndexError):
        return None



def convert(m: OsuMap, opt: ConvertOptions) -> ConvertResult:
    singles: list[float] = []
    longs: list[list[float]] = []
    spins: list[tuple[int, int]] = []
    mania = m.mode == 3
    keys = m.keys if mania else 0
    cols = set(opt.columns) if (mania and opt.columns is not None) else None
    for h in m.hit_objects:
        if mania:
            if cols is not None and h.column(keys) not in cols:
                continue
            if h.type & 128:
                end = hold_end(m, h)
                pts = [h.time] + ([end] if end is not None and end > h.time else [])
                _add(pts, opt.hold, singles, longs)
            else:
                singles.append(h.time)
            continue
        if h.type & 8:                       # spinner
            try:
                end = int(float(h.rest.split(",")[1]))
            except (ValueError, IndexError):
                end = int(h.time)
            if opt.spinner == FLICKER and end > h.time:
                spins.append((int(round(h.time)), end))
            elif opt.spinner in (NOTE, FLICKER):
                singles.append(h.time)
            continue
        if h.type & 2:                       # slider
            _add(m.slider_times(h), opt.slider, singles, longs)
            continue
        singles.append(h.time)
    res = _clean(singles, longs, opt.merge_ms)
    res.flickers = [(a, max(1, round((b - a) / 1000 * opt.flicks_per_sec)), b - a) for a, b in sorted(spins)]
    return res


def _add(pts: list[float], how: str, singles: list, longs: list) -> None:
    if how == HEAD or len(pts) < 2:
        singles.append(pts[0])
    elif how == POINTS:
        singles.extend(pts)
    else:
        longs.append(list(pts))


def _clean(singles: list[float], longs: list[list[float]], merge_ms: int) -> ConvertResult:
    res = ConvertResult()
    merge_ms = max(0, int(merge_ms))
    # long notes: drop points too close to the previous one; overlapping long notes keep the earlier one
    clean, last = [], -10 ** 9
    loose: list[int] = []
    for pts in sorted(longs, key=lambda p: p[0]):
        ts: list[int] = []
        for t in pts:
            t = int(round(t))
            if t < 0:
                continue
            if t - last <= merge_ms or (ts and t - ts[-1] <= merge_ms):
                res.merged += 1
                continue
            ts.append(t)
        if len(ts) >= 2:
            clean.append(ts)
            last = ts[-1]
        elif ts:
            loose.append(ts[0])
            last = ts[0]
    # ENSO plays one note at a time: a long note with other notes inside it becomes separate notes
    single_ts = sorted(int(round(x)) for x in singles + loose if x >= 0)
    keep = []
    for ts in clean:
        i = bisect.bisect_right(single_ts, ts[0] + merge_ms)
        inside = i < len(single_ts) and single_ts[i] < ts[-1] - merge_ms and \
            any(all(abs(t - p) > merge_ms for p in ts) for t in single_ts[i:bisect.bisect_left(single_ts, ts[-1] - merge_ms)])
        if inside:
            res.split += 1
            loose.extend(ts)
        else:
            keep.append(ts)
    clean = keep
    used = sorted(t for s in clean for t in s)
    out: list[int] = []
    for t in sorted(int(round(x)) for x in singles + loose if x >= 0):
        i = bisect.bisect_left(used, t - merge_ms)
        if (i < len(used) and abs(used[i] - t) <= merge_ms) or (out and t - out[-1] <= merge_ms):
            res.merged += 1
            continue
        out.append(t)
    res.notes, res.longs = out, clean
    return res


def long_shape(times: list[int]) -> Shape:
    """ENSO long note: a line drawn back and forth, one point per note plus an untimed tail."""
    a, b = LONG_POINTS
    pts = [Point(*(a if i % 2 == 0 else b), t) for i, t in enumerate(times)]
    x, y = a if len(times) % 2 == 0 else b
    pts.append(Point(x, y, None))
    return Shape(name="hline", closed=False, spam=len(times), points=pts)


def apply(chart: EnsoChart, res: ConvertResult) -> EnsoChart:
    chart.shapes = solo_shapes(res.notes) + [long_shape(ts) for ts in res.longs]
    chart.shapes.sort(key=lambda s: s.first_time())
    if res.flickers:
        chart.add_flickers(res.flickers)
    return chart
