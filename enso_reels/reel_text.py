"""한 녹화에만 속하는 자막과 Instagram 게시글. 시각은 자르고 이어 붙인 릴스 기준 초."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, fields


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
            return value if isinstance(value, str) and re.fullmatch("#[a-fA-F0-9]{6}", value) else getattr(cls, key)

        return cls(text=data.get("text") if isinstance(data.get("text"), str) else "",
                   x=round(number("x", 1080)), y=round(number("y", 1920)), size=round(number("size", 200, 20)),
                   outline=round(number("outline", 24)), color=color("color"), edge=color("edge"),
                   shadow=data.get("shadow") is not False, start=number("start", 900), end=number("end", 900),
                   accent=color("accent"))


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
        return [part for part in re.split(r"[\s,#]+", self.tags) if part]

    @property
    def caption(self) -> str:
        tags = " ".join("#" + part for part in self.tag_names)
        return "\n\n".join(s for s in (self.title.strip(), self.description.strip(), tags) if s)

    def error(self) -> str:
        text = self.caption
        if len(text) > 2200 or len(re.findall(r"#\w", text)) > 30 or len(re.findall(r"@[\w.]", text)) > 20:
            return "게시글은 2,200자, 해시태그 30개, 언급 20개까지 가능해요."
        return ""


def account_name(value: str) -> str:
    value = value.strip().removeprefix("@").lower()
    return value if re.fullmatch(r"[a-z0-9_.]{1,30}", value) else ""
