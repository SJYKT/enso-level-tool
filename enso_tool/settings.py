"""사용자 설정 (저장 위치, 제작자 이름 등)."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field

from .chart import DEFAULT_DIFF_VALUE, DIFF_KEYS


def _config_dir() -> str:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "ENSO Level Tool")


def config_dir() -> str:
    return _config_dir()


def shapes_path() -> str:
    return os.path.join(_config_dir(), "shapes.json")


def default_save_dir() -> str:
    docs = os.path.join(os.path.expanduser("~"), "Documents")
    return os.path.join(docs if os.path.isdir(docs) else os.path.expanduser("~"), "ENSO 레벨")


@dataclass
class Settings:
    save_dir: str = field(default_factory=default_save_dir)
    mapper: str = ""
    diff_values: dict = field(default_factory=lambda: {k: DEFAULT_DIFF_VALUE for k in DIFF_KEYS})
    tolerance_ms: int = 50
    max_height: int = 1080
    max_fps: int = 60
    video_format: str = "mp4"      # 영상 변환 형식: mp4 (H.264, ENSO 0.7.0+) / ogv (Theora)
    open_folder: bool = True
    first_run: bool = True
    osu_slider_ends: bool = False
    small_slider_ratio: float = 1.0   # 작은 슬라이더: 길이 ≤ 원 반지름 × 이 값 → 왕복은 앞+끝, 한 번은 앞만 (0 = 끔)
    style_profile: dict = field(default_factory=dict)    # 자동 도형 '스타일 배우기' 결과 (비면 기본값)
    intro_handle: str = ""         # 소개 글 Mapped By (@아이디)
    presets_added: bool = False    # 추천 도형을 내 도형에 넣었는지
    presets_seeded: list = field(default_factory=list)   # 내 도형에 넣은 추천 도형 이름 (지운 건 다시 안 넣음)
    shape_off: list = field(default_factory=list)        # 자동 도형에 안 쓰는 도형 키 (쓸 도형 고르기)
    shape_weight: dict = field(default_factory=dict)     # 도형 키 → 사용 비율 (기본 1)
    spinner_flicks_per_sec: float = 2.0   # 스피너 → 플리커: 1초에 몇 번 플릭
    stream_gap: float | None = None       # 연타 판정 (ms): 이 간격 이하 7개 이상 = 연타. None = 자동
    line_gap: float | None = None         # 직선 판정 (ms): 이 간격 이하로 붙은 노트는 ㅡ ㅣ 한 노트 금지. None = 자동, 0 = 끔
    tri_keys: list | None = None          # 모인 3개에 쓸 도형 키 (None = △ ▽ Z S)
    long_gap: float = 300.0               # 롱노트 판정 (ms): 이보다 느린 슬라이더는 도형 (800 = 모두 롱노트)

    @classmethod
    def load(cls) -> "Settings":
        path = os.path.join(_config_dir(), "settings.json")
        s = cls()
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for k, v in data.items():
                if hasattr(s, k):
                    setattr(s, k, v)
        except (OSError, ValueError):
            pass
        return s

    def save(self) -> None:
        d = _config_dir()
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "settings.json"), "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=2)
