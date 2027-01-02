"""osu! lazer 한 판에서 모은 것 → 릴스에 쓸 판정 시각, 곡 위치, 일시정지, 곡 정보. 시각은 전부 perf_counter 초."""
from __future__ import annotations

import bisect
import csv
import math
import os
import re
from collections import Counter
from dataclasses import dataclass

from enso_tool.osu import OsuMap, parse_osu

from . import osu_web

LOG_LAG = 0.05          # osu! 가 기록에 적고 우리가 읽기까지
MANIA = 3


@dataclass(slots=True)
class Sample:
    """tosu 가 보낸 한 순간."""
    t: float
    live: float             # 곡 위치 (초)
    counts: tuple           # 300 100 50 놓침, 나머지(슬라이더 틱 등)
    combo: int
    best: int
    acc: float
    pp: float
    score: int

    @classmethod
    def of(cls, t: float, d: dict) -> "Sample":
        p = d["play"]
        return cls(t, d["beatmap"]["time"]["live"] / 1000, counts(p["hits"], p["mode"]["number"]), p["combo"]["current"],
                   p["combo"]["max"], p["accuracy"], p["pp"]["current"], p["score"])


def counts(h: dict, mode: int) -> tuple:
    """mania 의 MAX 는 300 에, 200 은 100 에 더한다 (태고에서 geki 는 덤이라 안 센다)."""
    more = (h["geki"], h["katu"]) if mode == MANIA else (0, 0)
    return (h["300"] + more[0], h["100"] + more[1], h["50"], h["0"],
            h["sliderEndHits"] + h["smallTickHits"] + h["largeTickHits"])


def floor2(x: float) -> float:
    """게임처럼 둘째 자리까지 내림 (99.999% 가 100% 로 안 보이게)."""
    return math.floor(x * 100 + 1e-6) / 100


def whole(pp: float) -> int:
    """게임에 보이는 PP (반올림)."""
    return int(math.floor(pp + 0.5))


class Run:
    """플레이 한 판에서 모은 것."""

    def __init__(self):
        self.marks: list[tuple] = []            # 기록에서 본 (시각, run|stop|seek, 곡 위치)
        self.samples: list[Sample] = []
        self.notes: list[tuple] = []            # (시각, 그때까지 맞힌 노트 수): 숫자보다 자주 온다
        self.last: dict | None = None           # 마지막으로 온 tosu 소식

    def mark(self, t: float, what: str, pos: float = 0.0) -> None:
        self.marks.append((t, what, pos))

    def add(self, t: float, d: dict) -> None:
        self.samples.append(Sample.of(t, d))
        self.last = d

    def count(self, t: float, n: int) -> None:
        if self.notes and n < self.notes[-1][1]:
            self.notes = []                     # 앞 판의 것이 남아 있었다
        if n and (not self.notes or n > self.notes[-1][1]):
            self.notes.append((t, n))

    @property
    def over(self) -> bool:
        """마지막 노트까지 갔는지 (결과 화면이 따로 없는 대전에서 중간에 나간 것과 가린다)."""
        return self.last is not None and self.last["beatmap"]["time"]["live"] >= self.last["beatmap"]["time"]["lastObject"] > 0

    def finish(self, name: dict, unicode: bool) -> dict:
        """클리어했을 때 릴스에 필요한 전부. name = 기록에 적힌 곡 이름. tosu 가 없었으면 곡 이름과 시각만 있다.

        마지막 노트를 치고 1초 뒤에 결과 화면이 뜨니까, 마지막으로 온 숫자가 결과 화면의 숫자다."""
        out = {"chart": name, "mods": {"speed": 1.0}, "back": {}, "hits": []}
        if self.last is not None:
            d, s = self.last, self.samples[-1]
            out["mods"] = mods(d["play"]["mods"])
            bg = (d.get("settings") or {}).get("background") or {}
            dim, blur = bg.get("dim"), bg.get("blur")
            if isinstance(dim, (float, int)) and 0 <= dim <= 100:
                out["back"] = {"kind": "photo", "amount": round(1 - dim / 100, 3), "movie": bg.get("video") is not False,
                               "blur": round(blur / 100, 3) if isinstance(blur, (float, int)) and 0 <= blur <= 100 else 0.0}
            out |= {"chart": chart(d, out["mods"]["speed"], unicode, name), "hits": judged(self.samples, self.notes),
                    "player": osu_web.of_tosu(d.get("profile")), "c": list(s.counts), "acc": floor2(s.acc), "max": s.best, "score": s.score, "dp": whole(s.pp)}
        out["song"], out["pauses"] = timeline(self.marks, self.samples, out["mods"]["speed"])
        return out


# ------------------------------------------------------------ 시각
def judged(samples: list[Sample], notes: list[tuple]) -> list[tuple]:
    """숫자가 바뀐 때마다 (시각, 판정 5개, 콤보, 최대 콤보, 정확도, PP).

    숫자는 0.1초마다 오고, 맞힌 노트 수는 더 자주 와서 그 시각에 바뀐 것으로 친다 (놓친 것은 거기에 안 나온다)."""
    first = max((i for i in range(1, len(samples)) if sum(samples[i].counts) < sum(samples[i - 1].counts)), default=0)
    samples = samples[first:]                       # 앞 판의 숫자가 잠깐 남아 있었다
    times, ns = [t for t, _ in notes], [n for _, n in notes]
    out, before = [], None

    def when(s: Sample) -> float:
        since = before.t if before is not None else s.t - 0.2
        hit = sum(s.counts[:3])
        if before is None or hit > sum(before.counts[:3]):      # 스피너는 수에 안 들어가서, 수가 안 맞으면 그사이 마지막으로 맞힌 때
            for i in (bisect.bisect_left(ns, hit), bisect.bisect_right(times, s.t) - 1):
                if 0 <= i < len(times) and since - 0.05 < times[i] < s.t + 0.1:
                    return min(times[i], s.t)
        return (since + s.t) / 2
    for s, pp in zip(samples, steady_pp(samples)):
        now, row = (list(s.counts), s.combo, s.best), (floor2(s.acc), whole(pp))
        if before is None or now[0] != list(before.counts) or now[1:] != (before.combo, before.best):
            if any(s.counts) or s.combo:
                t = when(s)
                out.append((max(t, out[-1][0] + 0.001) if out else t, *now, *row))
        elif out and row != out[-1][4:]:            # PP 는 그 노트의 시각이 지나야 계산돼서 조금 늦게 온다
            out[-1 if s.t - out[-1][0] < 0.25 else len(out):] = [(out[-1][0] if s.t - out[-1][0] < 0.25 else s.t, *now, *row)]
        before = s
    return out


def steady_pp(samples: list[Sample]) -> list[float]:
    """게임의 카운터처럼 판정이 나올 때만 바뀌는 PP.

    tosu 는 노트의 시각이 지나자마자 그때까지의 판정으로 한 번 계산한다. 그래서 조금 늦게 친 노트는 잠깐 놓친 것으로 쳐서 떨어졌다가
    다음 노트에서 돌아온다. 300 이 아닌 판정이 새로 없으면 최근 네 번 가운데 가장 큰 값을 쓰고, 있으면 그 판정이 들어간 첫 계산부터 쓴다."""
    bad = [sum(s.counts[1:4]) for s in samples]
    made, recent, known = [], [], 0                 # 계산마다 (몇 번째 숫자, 그때까지 300 이 아닌 판정, PP)
    for i in range(1, len(samples)):
        if samples[i].pp != samples[i - 1].pp:
            recent, known = [*(recent[-3:] if bad[i] == known else []), samples[i].pp], bad[i]
            made.append((i, known, max(recent)))
    out, k = [], -1
    for i, s in enumerate(samples):
        while k + 1 < len(made) and made[k + 1][0] <= i:
            k += 1
        use = k
        if k + 1 < len(made) and bad[i] > (made[k][1] if k >= 0 else 0) and made[k + 1][1] >= bad[i] \
                and samples[made[k + 1][0]].t - s.t < 1:
            use = k + 1                             # 방금 놓쳤다: 그것이 들어간 계산이 곧 온다
        out.append(made[use][2] if use >= 0 else 0.0)
    return out


def timeline(marks: list[tuple], samples: list[Sample], rate: float) -> tuple[list, list]:
    """곡이 안 끊기고 흐른 구간마다 (시작, 그때의 곡 위치), 그리고 일시정지 [멈춤, 다시 시작].

    기록은 0.1초쯤 늦게 보인다. tosu 의 곡 위치는 늦게 올 수는 있어도 먼저 올 수는 없으니, 구간마다 (온 때 - 곡 위치)의
    가장 작은 값이 맞다."""
    parts, on, pos = [], False, 0.0                 # [기록에서 본 시작, 곡 위치, 끝, 멈춰서 끝났는지]
    for t, what, x in marks:
        if on and what != "run":
            parts[-1][2:] = [t, what == "stop"]
        if what == "stop":
            on, pos = False, None
            continue
        if what == "seek":
            pos = x
        if what == "run" and not on or what == "seek" and on:       # 흐르는 중의 seek 은 인트로 건너뛰기
            on = True
            parts.append([t, pos, math.inf, False])
    song, pauses, held, stopped = [], [], 0.0, None
    for i, (t0, pos, t1, halt) in enumerate(parts):
        pos = held if pos is None else pos
        guess = t0 - LOG_LAG - pos / rate
        seen = [x for s in samples if t0 <= s.t < t1 - 0.3 and s.live > 0 and abs((x := s.t - s.live / rate) - guess) < 0.6]
        zero = min(seen, default=guess)             # 곡 위치 0 의 시각
        song.append((zero + pos / rate, pos))
        if stopped is not None:
            pauses.append([stopped, song[-1][0]])
            stopped = None
        if halt:                                    # 멈춘 동안에는 멈춘 위치가 그대로 온다
            until = parts[i + 1][0] if i + 1 < len(parts) else math.inf
            held = (t1 - LOG_LAG - zero) * rate
            still = [s.live for s in samples if t1 + 0.1 <= s.t < until - 0.1 and abs(s.live - held) < 0.6]
            held = still[-1] if still else held
            stopped = zero + held / rate
    return song, pauses


# ------------------------------------------------------------ 곡 정보
def named(text: str) -> dict:
    """기록에 적힌 곡 이름 "아티스트 - 제목 (제작자) [난이도]"."""
    text = text.strip()
    m = re.fullmatch(r"(.*?) - (.*) \(([^()]*)\) \[(.*)\]", text) or re.fullmatch(r"(.*?) - (.*?)() \[(.*)\]", text)    # 제작자가 없기도 하다
    return {"title": m[2], "source": m[1], "mapper": m[3], "diff": m[4]} if m else {"title": text}


def mods(m: dict) -> dict:
    """name 은 화면에 보일 이름. 정해진 배속(DT 1.5 등)이 아니면 배속도 붙인다. pitch = 음 높이도 같이 바뀌는지."""
    items = m.get("array") or []
    names, rate = [x.get("acronym", "") for x in items], float(m.get("rate") or 1)
    usual = 1.5 if {"DT", "NC"} & set(names) else 0.75 if {"HT", "DC"} & set(names) else 1.0
    name = m.get("name", "") + (f" {rate:g}x" if abs(rate - usual) > 1e-3 else "")
    return {"name": name.strip(), "speed": rate,
            "pitch": bool({"NC", "DC"} & set(names)) or any((x.get("settings") or {}).get("adjust_pitch") for x in items)}


def chart(d: dict, rate: float, unicode: bool, named: dict) -> dict:
    """tosu 가 알려 준 파일(.osu, 사진, 음원)과 값 → 곡 정보. unicode = 게임에서 원래 언어의 제목으로 보는지."""
    b, where = d["beatmap"], d["directPath"]
    files = [os.path.join(d["folders"]["songs"], where[k]) if where.get(k) else ""
             for k in ("beatmapFile", "beatmapBackground", "beatmapAudio")]
    out = {"title": b["title"], "source": b["artist"], "mapper": b["mapper"], "diff": b["version"]}
    if unicode:
        out |= {"title": b["titleUnicode"] or b["title"], "source": b["artistUnicode"] or b["artist"]}
    out = {k: v or named.get(k, "") for k, v in out.items()}
    time = b["time"]
    out |= {"stars": b["stats"]["stars"]["total"], "notes": b["stats"]["objects"]["total"],
            "bpm": b["stats"]["bpm"]["common"] / rate, "length": max(0, time["lastObject"] - time["firstObject"]) / 1000 / rate,
            "mode": d["play"]["mode"]["number"], "bg": files[1], "song": files[2], "colors": [], "preview": 0.0, "stats": values(b)}
    for key in ("id", "set"):
        if isinstance(b.get(key), int) and b[key] > 0:                  # 누리집에 있는 맵
            out[key] = b[key]
    if out["mode"] == MANIA:
        keys = (b["stats"].get("cs") or {}).get("converted")
        if isinstance(keys, (int, float)) and 1 <= keys <= 18:
            out["keys"] = round(keys)
    try:
        with open(files[0], encoding="utf-8", errors="replace") as f:
            m = parse_osu(f.read())
    except OSError:
        return out
    out |= {"bpm": usual_bpm(m) or out["bpm"], "colors": combo_colors(m),
            "preview": (0.4 * time["lastObject"] if m.preview_time is None else m.preview_time) / 1000}     # 안 정한 맵은 게임도 40% 쯤
    for line in m.sections.get("Events", []):
        # 파일 이름 안에 쉼표가 있어도 하나로 읽는다. 시작 시각은 배속을 적용하기 전의 곡 위치다.
        try:
            row = next(csv.reader([line], skipinitialspace=True))
            if len(row) < 3 or not row[2].strip():
                continue
            if row[0].strip() in ("Background", "0") and "photo_name" not in out:
                out.update(osu_file=files[0], photo_name=row[2].strip())
            elif row[0].strip() in ("Video", "1") and "video_name" not in out:
                offset = float(row[1]) / 1000
                if math.isfinite(offset):
                    out.update(osu_file=files[0], video_name=row[2].strip(), video_offset=offset)
        except (csv.Error, ValueError):
            continue
    return out


def values(b: dict) -> dict:
    """맵의 난이도 값 (모드를 넣은 것)과 노트 수. 릴스의 비트맵 카드에 쓴다."""
    s, out = b["stats"], {}
    for key in ("cs", "ar", "od", "hp"):
        v = (s.get(key) or {}).get("converted")
        if isinstance(v, (int, float)) and math.isfinite(v):
            out[key] = round(v, 2)
    objects = s.get("objects") or {}
    out |= {k: objects[k] for k in ("circles", "sliders") if isinstance(objects.get(k), int)}
    if out.get("cs") and not out["cs"] % 1:
        out["keys"] = int(out["cs"])                                    # mania 는 키 수가 여기에 온다
    status = str((b.get("status") or {}).get("name") or "").lower()
    return out | ({"status": status} if status else {})


def usual_bpm(m: OsuMap) -> float:
    """가장 오래 나오는 BPM (게임의 곡 고르는 화면에 보이는 것)."""
    lines, end = m.red_lines, max((h.time for h in m.hit_objects), default=0.0)
    seconds: Counter = Counter()
    for i, (t, beat) in enumerate(lines):
        if t <= end or i == 0:
            seconds[round(beat, 3)] += (lines[i + 1][0] if i + 1 < len(lines) else end) - (t if i else 0.0)
    return 60000 / seconds.most_common(1)[0][0] if seconds else 0.0


def combo_colors(m: OsuMap) -> list[str]:
    """맵의 콤보 색 (맵에서 안 정했으면 빈 목록)."""
    out = []
    for k, v in sorted(m.kv("Colours").items()):
        if k.startswith("Combo"):
            try:
                r, g, b = (min(255, max(0, int(x))) for x in v.split(",")[:3])
            except ValueError:
                continue
            out.append(f"#{r:02x}{g:02x}{b:02x}")
    return out
