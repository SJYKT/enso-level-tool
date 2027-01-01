"""한 녹화에만 속하는 자막과 Instagram 게시글. 시각은 자르고 이어 붙인 릴스 기준 초."""
from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, fields, replace

# 날마다 세는 글: Day 62, Hari ke-62, 62일차, 62일째
DAYS = re.compile(r"(?<![a-z])(?:day|hari(?:\s+ke)?)[\s#-]*(\d{1,5})(?!\d)|(?<!\d)(\d{1,5})(?=\s*\uc77c\s*[\ucc28\uc9f8])", re.I)
COLOR = re.compile("#[a-fA-F0-9]{6}")
MAX_TAGS = 5                     # 인스타그램은 2025년 12월부터 게시글 하나에 해시태그를 5개까지만 받는다


@dataclass(frozen=True)
class Subtitle:
    text: str = ""
    x: int = 540                 # 1080×1920에서 글상자 중앙
    y: int = 1420
    size: int = 96
    color: str = "#ffffff"
    outline: int = 7
    edge: str = "#10131b"
    shadow: bool = True
    start: float = 0
    end: float = 0               # 0이면 마지막 정지 장면까지
    accent: str = ""             # 여러 줄인 경우 마지막 줄 강조색
    marks: tuple = ()            # 따로 칠한 글자: ((몇 번째 글자부터, 어디까지, "#색"), ...) 겹치지 않게 차례로
    keep: bool = False           # 다음 osu! 릴스에도 넣기

    def frames(self, fps: int) -> tuple[int, int | None]:
        def first(t):
            return math.ceil(t * fps - 1e-7)
        return first(self.start), first(self.end) if self.end else None

    def visible(self, n: int, fps: int) -> bool:
        a, b = self.frames(fps)
        return bool(self.text.strip()) and a <= n and (b is None or n < b)

    @classmethod
    def load(cls, data) -> "Subtitle":
        if not isinstance(data, dict):
            return cls()
        def number(key, high, low=0):
            value = data.get(key)
            if isinstance(value, (int, float)) and math.isfinite(value):
                return min(high, max(low, value))
            return getattr(cls, key)

        def color(key):
            value = data.get(key)
            return value if isinstance(value, str) and COLOR.fullmatch(value) else getattr(cls, key)

        text, marks, at = data.get("text") if isinstance(data.get("text"), str) else "", [], 0
        for mark in data.get("marks") if isinstance(data.get("marks"), (list, tuple)) else ():
            if isinstance(mark, (list, tuple)) and len(mark) == 3 and all(type(v) is int for v in mark[:2]) \
                    and isinstance(mark[2], str) and COLOR.fullmatch(mark[2]) and at <= mark[0] < min(mark[1], len(text)):
                at = min(mark[1], len(text))
                marks.append((mark[0], at, mark[2]))
        return cls(text=text, marks=tuple(marks), keep=data.get("keep") is True,
                   x=round(number("x", 1080)), y=round(number("y", 1920)), size=round(number("size", 200, 20)),
                   outline=round(number("outline", 24)), color=color("color"), edge=color("edge"),
                   shadow=data.get("shadow") is not False, start=number("start", 900), end=number("end", 900),
                   accent=color("accent"))


SAMPLE = Subtitle("Day 1 of playing OSU! till\nI become a 4 digit!", size=76, outline=0, keep=True,
                  marks=((0, 5, "#7be9ff"), (17, 21, "#ff8fd0"), (29, 46, "#7be9ff")))


def later(q: Subtitle, days: int) -> Subtitle:
    """days 일 뒤의 글: 'Day 62' 나 '62일차' 의 수를 그만큼 올린다. 칠한 색은 글자를 따라간다."""
    m = DAYS.search(q.text)
    if not m or not days:
        return q
    a, b = m.span(1 if m[1] else 2)
    new = str(max(1, int(q.text[a:b]) + days))

    def move(i: int) -> int:
        return i if i <= a else i + len(new) - (b - a) if i >= b else min(i, a + len(new))
    return replace(q, text=q.text[:a] + new + q.text[b:], marks=tuple((move(x), move(y), c) for x, y, c in q.marks))


def day(cues: list[Subtitle]) -> int | None:
    """자막에 적힌 날수. 'Day 62' 가 있으면 62."""
    return next((int(m[1] or m[2]) for q in cues if (m := DAYS.search(q.text))), None)


# ------------------------------------------------------------ 자막 템플릿
def template(name: str, cues: list[Subtitle], play: str, old: dict | None = None) -> dict:
    """저장해 둘 자막 한 벌. play = 이것을 마지막으로 쓴 판, days = 판마다 쓴 날수, old = 바꿀 템플릿."""
    n, days = day(cues), (old or {}).get("days", {})
    return {"name": name, "play": play, "days": days if n is None else {**days, play: n},
            "cues": [asdict(replace(q, keep=False)) for q in cues if q.text.strip()]}


def from_template(t: dict, play: str) -> list[Subtitle]:
    """템플릿의 자막. 처음 쓰는 판이면 'Day 3' 이 'Day 4' 가 된다."""
    cues = [Subtitle.load(d) for d in t["cues"]]
    n = day(cues)
    if n is None or play == t["play"]:
        return cues
    return [later(q, t["days"].get(play, n + 1) - n) for q in cues]


def used(t: dict, cues: list[Subtitle], play: str) -> dict:
    """그 템플릿으로 play 의 릴스를 만들었다: 고쳐 적은 날수에서 이어 센다. 전에 만든 판을 다시 만든 것이면 그 판의 날수만 적는다."""
    old = [Subtitle.load(d) for d in t["cues"]]
    n, was = day(cues), day(old)
    if n is None or was is None:
        return t
    new = {**t, "days": {**t["days"], play: n}}
    if play == t["play"] or play not in t["days"]:
        new |= {"play": play, "cues": [asdict(later(q, n - was)) for q in old]}
    return new


def tag_list(text: str) -> list[str]:
    """적은 글에서 태그 이름들. 같은 것은 한 번만."""
    found: dict[str, str] = {}
    for name in re.split(r"[\s,#]+", text):
        if name:
            found.setdefault(name.casefold(), name)
    return list(found.values())


@dataclass(frozen=True)
class Post:
    title: str = ""
    description: str = ""
    tags: str = ""

    @classmethod
    def load(cls, data) -> "Post":
        if not isinstance(data, dict):
            return cls()
        return cls(**{f.name: data[f.name] for f in fields(cls) if isinstance(data.get(f.name), str)})

    @property
    def tag_names(self) -> list[str]:
        return tag_list(self.tags)

    @property
    def caption(self) -> str:
        tags = " ".join("#" + part for part in self.tag_names)
        return "\n\n".join(s for s in (self.title.strip(), self.description.strip(), tags) if s)

    @property
    def hashtags(self) -> int:
        """제목과 설명에 적은 것까지."""
        return len(re.findall(r"#\w", self.caption))

    def error(self) -> str:
        text = self.caption
        if self.hashtags > MAX_TAGS:
            return "인스타는 해시태그를 5개까지만 받아요. 몇 개 빼 주세요."
        if len(text) > 2200 or len(re.findall(r"@[\w.]", text)) > 20:
            return "게시글은 2,200자, 언급 20개까지 가능해요."
        return ""


def account_name(value: str) -> str:
    value = value.strip().removeprefix("@").lower()
    return value if re.fullmatch(r"[a-z0-9_.]{1,30}", value) else ""
