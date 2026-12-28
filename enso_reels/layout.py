"""릴스 화면 배치 (1080x1920). 편집 창에서 바꾸면 설정에 저장돼 다음 릴스에도 쓰인다."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

W, H = 1080, 1920                   # 릴스에 얹는 것은 다 짝수 자리에 둔다 (영상은 색을 두 화소씩 묶어서, 홀수면 한 화소 밀린다)
BASIC, FILL = "basic", "fill"
KINDS = {BASIC: "기본", FILL: "꽉 채우기"}
PHOTO, MOVIE, PLAY = "photo", "movie", "play"
REARS = {PHOTO: "사진", MOVIE: "맵 영상", PLAY: "플레이 영상"}

# 인스타그램 화면이 덮는 곳 (편집 창에만 표시): 위, 아래, 오른쪽 버튼 줄
COVERED = [(0, 0, W, 270), (0, 1250, W, 670), (850, 1000, 230, 250)]
GRID = (0, 240, W, 1440)            # 프로필 격자에 보이는 가운데 3:4

ITEMS = [("cover", "커버"), ("title", "제목"), ("artist", "아티스트"), ("mapper", "제작자"), ("bpm", "BPM"),
         ("diff", "난이도와 별"), ("dp", "DP"), ("acc", "정확도"), ("combo", "콤보")]

MIN_PANEL, MAX_PANEL = 420, 1080


def _panels():
    return {BASIC: [65, 284, 950], FILL: [40, 930, 800]}       # x, y, 너비 (높이는 내용에 맞춰 정해짐)


@dataclass
class Layout:
    kind: str = BASIC
    panel: dict = field(default_factory=_panels)
    video: list = field(default_factory=lambda: [0, 656, W])   # 기본 배치의 플레이 영상: x, y, 너비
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
        if out.kind not in KINDS:
            out.kind = BASIC
        if out.rear not in REARS:
            out.rear = PHOTO
        for k, v in _panels().items():
            if len(out.panel.get(k) or []) != 3:
                out.panel[k] = v
        if len(out.video) != 3:
            out.video = cls().video
        for k in ("dim", "blur", "shadow"):
            setattr(out, k, min(100, max(0, getattr(out, k))))
        return out

    def to_dict(self) -> dict:
        return asdict(self)

    def shows(self, item: str) -> bool:
        return item not in self.hide

    def video_rect(self, aspect: float) -> tuple[int, int, int, int]:
        """기본 배치에서 플레이 영상이 놓이는 곳."""
        x, y, w = (int(round(v / 2)) * 2 for v in self.video)
        w = max(2, w)
        return x, y, w, max(2, int(round(w / aspect / 2)) * 2)

    def fill_crop(self, width: int, height: int) -> tuple[int, int, int, int]:
        """꽉 채우기에서 원본 영상의 어디를 쓸지: x, y, w, h (원본 픽셀)."""
        if width / height >= W / H:
            h = height
            w = min(width, int(round(h * W / H / 2)) * 2)
            return int(round((width - w) * min(1.0, max(0.0, self.focus)))), 0, w, h
        w = width
        h = min(height, int(round(w * H / W / 2)) * 2)
        return 0, (height - h) // 2, w, h
