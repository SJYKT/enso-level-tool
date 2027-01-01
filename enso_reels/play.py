"""녹화한 플레이 한 판: 영상, 판정 기록(시간별 DP·정확도·콤보), 곡 정보.

시간은 전부 녹화 영상 기준 초(t). 폴더 하나에 play.json + 영상 + 커버가 들어 있다."""
from __future__ import annotations

import bisect
import json
import os
import threading
from dataclasses import asdict, dataclass, field

from .lang import tr
from .reel_text import Post, Subtitle

_saving = threading.Lock()
FILE = "play.json"
VIDEO = "play.mkv"
ENSO, OSU = "enso", "osu"       # 어느 게임의 플레이인지
FPS = 60                # 릴스
# 게임이 상태를 바꾼 때부터 그 화면·소리가 녹화에 나타날 때까지 (프레임 1~2장, 소리 버퍼)
LATENCY = 0.04
LEAD_IN = 0.8           # 곡 시작 이만큼 전부터
HOLD = 1.0              # 클리어 화면에서 끝나면 마지막 장면을 이만큼 더
RESULT_SECONDS = 2.4    # 클리어 화면은 이만큼 (bridge 의 RESULT_SECONDS 와 같게: 그 뒤에는 버튼이 뜬다)
OSU_RESULT_SECONDS = 4.6        # osu! 는 결과 화면의 동그라미가 다 찰 때까지


@dataclass
class Stat:
    combo: int = 0
    acc: float = 100.0          # 게임도 100% 에서 시작한다
    dp: int = 0                 # osu! 는 PP
    max_combo: int = 0
    counts: tuple = (0, 0, 0, 0, 0)


@dataclass
class Play:
    id: str = ""
    game: str = ENSO
    created: str = ""                                   # 2026-12-28T21:30:12
    chart: dict = field(default_factory=dict)           # title source mapper bpm diff stars notes colors preview length
    mods: dict = field(default_factory=dict)
    video: str = VIDEO                                  # 폴더 안 파일 이름 또는 전체 경로
    width: int = 1920
    height: int = 1080
    duration: float = 0.0                               # 쓸 수 있는 데까지 (영상은 조금 더 길 수 있다)
    has_audio: bool = True
    heard: bool = True                                  # 게임 소리(히트 사운드)가 녹음됐는지. 아니면 맵 음원만 있다
    events: list = field(default_factory=list)          # [t, 판정 5개, 콤보, 최대 콤보, 정확도, DP]
    pauses: list = field(default_factory=list)          # [[멈춤, 다시 시작], ...]
    song: list = field(default_factory=list)            # [[t, 곡 위치], ...]
    rate: float = 1.0
    clear: float | None = None                          # 클리어 화면이 뜬 때
    result: dict = field(default_factory=dict)          # acc score dp max c
    cover: str = ""
    intro: str = ""
    movie: str = ""                                     # 맵의 배경 영상 (폴더 안 파일 이름, 없으면 "")
    back: dict = field(default_factory=dict)            # 녹화할 때 보이던 배경: kind amount sway (모르면 빈 칸)
    made: str = ""                                      # 만든 릴스 폴더
    player: dict = field(default_factory=dict)          # osu! 를 친 계정의 프로필 (osu_web)
    page: dict = field(default_factory=dict)            # osu! 누리집에 있는 그 맵의 정보 (osu_web)
    edit: dict = field(default_factory=dict)            # 편집 창에서 마지막으로 자른 모양 (start end cuts)
    dir: str = ""

    # ------------------------------------------------------------ 저장
    def save(self) -> None:
        with _saving:                   # 누리집에서 받은 것은 다른 스레드에서 적는다
            d = asdict(self)
            d.pop("dir")
            tmp = os.path.join(self.dir, FILE + ".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, os.path.join(self.dir, FILE))

    @classmethod
    def load(cls, folder: str) -> "Play":
        with open(os.path.join(folder, FILE), encoding="utf-8") as f:
            data = json.load(f)
        p = cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
        p.dir = folder
        return p

    def path(self, name: str) -> str:
        return name if not name or os.path.isabs(name) else os.path.join(self.dir, name)

    @property
    def video_path(self) -> str:
        return self.path(self.video)

    @property
    def cover_path(self) -> str:
        return self.path(self.cover)

    @property
    def caption(self) -> str:
        return Post.load(self.edit.get("post")).caption or self.intro

    # ------------------------------------------------------------ 곡 정보
    @property
    def title(self) -> str:
        return (self.chart.get("title") or "").strip() or tr("제목 없음")

    @property
    def aspect(self) -> float:
        return self.width / self.height if self.width and self.height else 16 / 9

    @property
    def diff_name(self) -> str:
        from enso_tool.chart import godot_capitalize
        name = self.chart.get("diff") or ""
        return godot_capitalize(name) if self.game == ENSO else name.strip()

    @property
    def stars_text(self) -> str:
        from enso_tool.chart import format_overall
        s = float(self.chart.get("stars") or 0)
        return "" if s <= 0 else format_overall(s) if self.game == ENSO else f"{s:.2f}"

    @property
    def more(self) -> str:
        """난이도 이름 뒤에 붙는 것: ENSO 는 배속, osu! 는 모드."""
        if self.game == OSU:
            return f" +{self.mods['name']}" if self.mods.get("name") else ""
        return f" {self.rate:g}x" if self.rate not in (0, 1) else ""

    @property
    def points(self) -> str:
        """점수의 이름. 기록에서는 둘 다 dp 라고 적는다."""
        return "DP" if self.game == ENSO else "PP"

    @property
    def result_seconds(self) -> float:
        """클리어 화면을 이만큼 보여 준다."""
        return RESULT_SECONDS if self.game == ENSO else OSU_RESULT_SECONDS

    @property
    def has_stats(self) -> bool:
        return bool(self.events)

    # ------------------------------------------------------------ 시간
    def stat_at(self, t: float) -> Stat:
        """t 초에 게임 화면에 보이던 값. 클리어 뒤에는 클리어 화면의 값."""
        if self.clear is not None and self.result and t >= self.clear:
            r = self.result
            return Stat(int(r.get("max", 0)), float(r.get("acc", 0)), int(r.get("dp", 0)), int(r.get("max", 0)),
                        tuple(r.get("c") or (0,) * 5))
        i = bisect.bisect_right(self.events, t, key=lambda e: e[0]) - 1
        if i < 0:
            return Stat()
        e = self.events[i]
        if not any(e[1:6]):             # 첫 노트 전
            return Stat()
        return Stat(int(e[6]), float(e[8]), int(e[9]), int(e[7]), tuple(e[1:6]))

    @property
    def song_start(self) -> float | None:
        """곡 위치 0 이 들리는 때."""
        if not self.song:
            return None
        t, pos = self.song[0]
        return t - pos / (self.rate or 1.0)

    def song_to_t(self, pos: float) -> float | None:
        """곡 위치(초) → 녹화 시간. 일시정지로 밀린 만큼도 반영된다."""
        if not self.song:
            return None
        i = max(0, bisect.bisect_right(self.song, pos, key=lambda s: s[1]) - 1)
        t, p = self.song[i]
        return t + (pos - p) / (self.rate or 1.0)

    def t_to_song(self, t: float) -> float | None:
        """녹화 시간 → 곡 위치 (곡이 시작하기 전이면 음수)."""
        if not self.song:
            return None
        i = max(0, bisect.bisect_right(self.song, t, key=lambda s: s[0]) - 1)
        at, p = self.song[i]
        return p + (t - at) * (self.rate or 1.0)

    def auto_range(self) -> tuple[float, float]:
        """자동 제작에서 쓰는 처음과 끝: 곡 시작 조금 전 ~ 클리어 화면 숫자가 다 나온 뒤."""
        a = self.song_start
        start = max(0.0, a - LEAD_IN) if a is not None else 0.0
        if self.game == OSU and a is not None:
            start = self._osu_start()
        end = self.duration
        length = float(self.chart.get("length") or 0)
        if self.clear is not None:
            end = min(end, self.clear + self.result_seconds)
        elif a is not None and length > 0:
            end = min(end, self.song_to_t(length) + self.result_seconds)
        return start, max(start, end)

    def _osu_start(self) -> float:
        """곡이 시작하기 전은 곡 고르는 쪽 화면이라 플레이 화면이 뜬 때부터. 인트로를 건너뛰었으면 건너뛴 곳부터."""
        start = max(0.0, self.song[0][0], self.song_start - 2)
        for (t0, p0), (t, pos) in zip(self.song, self.song[1:]):
            if pos - p0 > (t - t0) * self.rate + 0.5 and not (self.events and self.events[0][0] < t):
                start = t
        return start


@dataclass
class Edit:
    """릴스에 넣을 구간. 기본값은 자동 제작과 같다 (자르지 않은 곡 전체)."""
    start: float = 0.0
    end: float = 0.0
    cuts: list = field(default_factory=list)       # 중간에 뺄 구간 [[a, b], ...]
    volume: float = 1.0
    fade_in: float = 0.0
    fade_out: float = 0.8
    hold: float = HOLD                             # 마지막 화면을 이만큼 더 보여 준다
    subtitles: list[Subtitle] = field(default_factory=list)
    given: bool = False                            # 글자가 지난 릴스에서 저절로 따라왔는지 (Settings.texts)
    template: str = ""                             # 불러온 자막 템플릿 이름
    post: Post = field(default_factory=Post)
    publish_to: str = ""       # 편집기에서 이번 제작에만 전달한다. 저장하거나 복원하지 않는다.

    @classmethod
    def auto(cls, play: Play, **kw) -> "Edit":
        a, b = play.auto_range()
        return cls(start=a, end=b, **kw).fit_hold(play)

    @classmethod
    def of(cls, play: Play, texts=(), **kw) -> "Edit":
        """편집 창에서 잘라 둔 것이 있으면 그대로, 없으면 자동. texts = 글자를 아직 안 고른 판에 넣을 것."""
        e, old = cls.auto(play, **kw), play.edit
        if old.get("end"):
            e.start, e.end = float(old["start"]), float(old["end"])
            e.cuts = [list(c) for c in old.get("cuts") or []]
        if isinstance(old.get("subtitles"), list):
            e.subtitles = [Subtitle.load(q) for q in old["subtitles"] if isinstance(q, dict)]
        elif texts:
            e.subtitles, e.given = list(texts), True
        e.template = old["template"] if isinstance(old.get("template"), str) else ""
        e.post = Post.load(old.get("post"))
        return e.fit_hold(play)

    def saved(self, play: Play) -> dict:
        auto = Edit.auto(play)
        same = not self.cuts and abs(self.start - auto.start) < 0.01 and abs(self.end - auto.end) < 0.01
        out = {} if same else {"start": self.start, "end": self.end, "cuts": [list(c) for c in self.cuts]}
        if any(q.text.strip() for q in self.subtitles):
            out["subtitles"] = [asdict(q) for q in self.subtitles if q.text.strip()]
            if self.template:
                out["template"] = self.template
        elif self.given:
            out["subtitles"] = []                  # 따라온 글자를 이 판에서는 지웠다
        if self.post.caption:
            out["post"] = asdict(self.post)
        return out

    def fit_hold(self, play: Play) -> "Edit":
        """클리어 화면에서 끝날 때만 마지막 화면을 멈춰서 조금 더 보여 준다."""
        self.hold = HOLD if play.clear is not None and self.end >= play.clear + 1 else 0.0
        return self

    def segments(self, play: Play) -> list[tuple[float, float]]:
        """남는 구간들 (녹화 시간). 일시정지한 동안은 항상 뺀다."""
        cuts = [(a + LATENCY, b + LATENCY) for a, b in play.pauses] + [tuple(c) for c in self.cuts]
        end = min(self.end, play.duration) if play.duration else self.end
        out, at = [], self.start
        for a, b in sorted(cuts):
            if b <= at:
                continue
            if a >= end:
                break
            if a - at >= 0.05:
                out.append((at, a))
            at = max(at, b)
        if end - at >= 0.05:
            out.append((at, end))
        return out


def total(segments) -> float:
    return sum(b - a for a, b in segments)


def frame_counts(segments) -> list[int]:
    """구간마다 릴스에서 몇 장인지. 더해 가며 반올림해서 구간이 많아도 소리와 안 밀린다."""
    out, at, before = [], 0.0, 0
    for a, b in segments:
        at += b - a
        n = round(at * FPS)
        out.append(n - before)
        before = n
    return out


def out_to_rec(segments, t: float) -> float:
    """릴스 시간 → 녹화 시간."""
    for a, b in segments:
        if t < b - a:
            return a + max(0.0, t)
        t -= b - a
    return segments[-1][1] if segments else 0.0


def rec_to_out(segments, t: float) -> float:
    """녹화 시간 → 릴스 시간 (잘린 곳이면 바로 다음에 남는 곳)."""
    acc = 0.0
    for a, b in segments:
        if t < a:
            return acc
        if t <= b:
            return acc + t - a
        acc += b - a
    return acc


def stat_changes(play: Play, segments) -> list[tuple[float, Stat]]:
    """릴스 시간 순서로 (바뀌는 때, 값)."""
    out: list[tuple[float, Stat]] = []
    at = 0.0
    for a, b in segments:
        marks = [a] + [e[0] for e in play.events if a < e[0] < b]
        if play.clear is not None and a < play.clear < b:
            marks.append(play.clear)
        for t in sorted(marks):
            s = play.stat_at(t)
            o = at + t - a
            if out and out[-1][1] == s:
                continue
            if out and o - out[-1][0] < 1e-3:
                out.pop()
            out.append((o, s))
        at += b - a
    return out
