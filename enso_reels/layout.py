"""릴스 화면 배치 (1080x1920). 편집 창에서 바꾸면 설정에 저장돼 다음 릴스에도 쓰인다."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

W, H = 1080, 1920                   # 릴스에 얹는 것은 다 짝수 자리에 둔다 (영상은 색을 두 화소씩 묶어서, 홀수면 한 화소 밀린다)
BASIC, FILL, PAGE, BOTH = "basic", "fill", "page", "both"
KINDS = {BASIC: "기본", FILL: "꽉 채우기"}
# 위에 프로필, 가운데 플레이, 아래에 비트맵 / 위에 인포 창, 가운데 플레이, 아래에 프로필: ENSO 에는 없는 것들이라 osu! 에만
OSU_KINDS = {PAGE: "osu! 프로필", BOTH: "기본 + 프로필", **KINDS}
PHOTO, MOVIE, PLAY = "photo", "movie", "play"
REARS = {PHOTO: "사진", MOVIE: "맵 영상", PLAY: "플레이 영상"}

# 인스타그램 화면이 덮는 곳 (편집 창에만 표시): 위, 아래, 오른쪽 버튼 줄
COVERED = [(0, 0, W, 270), (0, 1250, W, 670), (850, 1000, 230, 250)]
GRID = (0, 240, W, 1440)            # 프로필 격자에 보이는 가운데 3:4

ITEMS = [("cover", "커버"), ("title", "제목"), ("artist", "아티스트"), ("mapper", "제작자"), ("bpm", "BPM"),
         ("diff", "난이도와 별"), ("dp", "DP"), ("acc", "정확도"), ("combo", "콤보")]

MIN_PANEL, MAX_PANEL = 420, 1080
PAGE_ITEMS = [("profile", "프로필"), ("map", "비트맵"), ("counter", "PP 카운터")]      # osu! 배치에서 켜고 끄는 것
FONTS = [("name", "이름"), ("country", "나라"), ("rank", "순위"), ("daily", "Ranked·Daily"), ("totals", "메달·pp·시간"), ("grades", "등급 수"),
         ("table", "기록 표"), ("follow", "팔로워"), ("level", "레벨")]        # 프로필에서 글자 크기를 따로 바꾸는 곳
SMALLEST, BIGGEST = 70, 160                                 # 그 크기 %
CARDS = {"profile": 400 / 984, "map": 370 / 984}           # 그 카드의 높이 / 너비 (osu_cards)


def _even(v: float) -> int:
    return int(round(v / 2)) * 2


def _panels():
    return {BASIC: [65, 284, 950], FILL: [40, 930, 800]}       # x, y, 너비 (높이는 내용에 맞춰 정해짐)


@dataclass
class Layout:
    kind: str = BASIC
    panel: dict = field(default_factory=_panels)
    video: list = field(default_factory=lambda: [0, 656, W])   # 기본 배치의 플레이 영상: x, y, 너비
    stack: list = field(default_factory=list)                  # osu! 배치의 덩어리: x, y, 너비 (비면 화면 가운데에 꽉 차게)
    card: list = field(default_factory=list)                   # 기본 + 프로필의 프로필: x, y, 너비 (비면 영상 바로 아래에)
    fonts: dict = field(default_factory=dict)                  # 프로필 글자 크기 %: FONTS 의 이름 → 숫자 (없으면 100)
    counter: list = field(default_factory=lambda: [0.016, 0.19, 0.037])    # 그 안의 PP 카운터: 영상 너비·높이의 몇 배 자리, 글자 크기
    focus: float = 0.5                                         # 꽉 채우기에서 보여 줄 곳 (0 왼쪽 ~ 1 오른쪽)
    backdrop: bool = True                                      # 플레이 뒤에 맵 영상(없으면 사진) 깔기
    dim: int = 70                                              # 그 배경의 어둡기 % (100 = 까맣게)
    rear: str = PHOTO                                          # 기본 배치에서 영상과 인포 창 뒤에 흐리게 깔 것
    blur: int = 50                                             # 그 흐림 % (0 = 또렷하게)
    shadow: int = 50                                           # 영상과 인포 창 뒤의 그림자 %
    hide: list = field(default_factory=list)                   # 안 보일 항목
    accent: str = ""                                           # 강조색: "" = 알아서, bg1 bg2 = 배경에서 뽑은 색, note1… = 노트 색, #색
    star_color: bool = False                                   # 난이도 표시를 게임의 난이도 색으로
    panel_color: str = "#0e1120"
    panel_alpha: float = 0.8
    volume: float = 1.0
    fade_in: float = 0.0                                       # 첫 장면이 까맣게 시작하지 않게
    fade_out: float = 0.8

    @classmethod
    def from_dict(cls, d: dict | None) -> "Layout":
        out = cls()
        for k, v in (d or {}).items():
            if k in cls.__dataclass_fields__ and isinstance(v, type(getattr(out, k))):
                setattr(out, k, v)
        if out.kind not in OSU_KINDS:
            out.kind = BASIC
        if out.rear not in REARS:
            out.rear = PHOTO
        for k, v in _panels().items():
            if len(out.panel.get(k) or []) != 3:
                out.panel[k] = v
        for k, sizes in (("video", (3,)), ("stack", (0, 3)), ("card", (0, 3)), ("counter", (3,))):
            v = getattr(out, k)
            if len(v) not in sizes or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in v):
                setattr(out, k, getattr(cls(), k))
        out.fonts = {k: min(BIGGEST, max(SMALLEST, v)) for k, _ in FONTS if type(v := out.fonts.get(k)) is int}
        for k in ("dim", "blur", "shadow"):
            setattr(out, k, min(100, max(0, getattr(out, k))))
        return out

    def to_dict(self) -> dict:
        return asdict(self)

    def shows(self, item: str) -> bool:
        return item not in self.hide

    @property
    def has_profile(self) -> bool:
        return self.kind in (PAGE, BOTH)

    @property
    def spot(self) -> list:
        """인포 창의 자리. 기본 + 프로필은 기본과 같이 쓴다."""
        return self.panel[FILL if self.kind == FILL else BASIC]

    def card_rect(self, aspect: float) -> tuple[int, int, int, int]:
        """기본 + 프로필에서 프로필이 놓이는 곳."""
        x, y, w, h = self.video_rect(aspect)
        x, y, w = map(_even, self.card) if self.card else (x, y + h, w)
        w = max(2, w)
        return x, y, w, max(2, _even(w * CARDS["profile"]))

    def parts(self, aspect: float, cards=tuple(CARDS)) -> dict[str, tuple[int, int, int, int]]:
        """osu! 배치에서 프로필·영상·비트맵이 놓이는 곳. 셋이 한 덩어리로 붙어 있다. cards = 보일 카드."""
        ratio = {"profile": CARDS["profile"], "video": 1 / aspect, "map": CARDS["map"]}
        names = [n for n in ratio if n == "video" or n in cards]
        w = max(2, _even(self.stack[2] if self.stack else W))
        high = {n: max(2, _even(w * ratio[n])) for n in names}
        x, y = self.stack[:2] if self.stack else ((W - w) / 2, (H - sum(high.values())) / 2)
        x, y, out = _even(x), _even(y), {}
        for n in names:
            out[n] = (x, y, w, high[n])
            y += high[n]
        return out

    def video_rect(self, aspect: float, cards=tuple(CARDS)) -> tuple[int, int, int, int]:
        """플레이 영상이 놓이는 곳 (꽉 채우기 말고)."""
        if self.kind == PAGE:
            return self.parts(aspect, cards)["video"]
        x, y, w = map(_even, self.video)
        w = max(2, w)
        return x, y, w, max(2, _even(w / aspect))

    def fill_crop(self, width: int, height: int) -> tuple[int, int, int, int]:
        """꽉 채우기에서 원본 영상의 어디를 쓸지: x, y, w, h (원본 픽셀)."""
        if width / height >= W / H:
            h = height
            w = min(width, int(round(h * W / H / 2)) * 2)
            return int(round((width - w) * min(1.0, max(0.0, self.focus)))), 0, w, h
        w = width
        h = min(height, int(round(w * H / W / 2)) * 2)
        return 0, (height - h) // 2, w, h
