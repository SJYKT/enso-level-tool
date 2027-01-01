"""사용자 설정. 릴스 배치와 인포 창 모양도 여기에 기억해서 다음 릴스에 그대로 쓴다."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field

from .paths import config_dir, default_out_dir


@dataclass
class Settings:
    lang: str = "ko"                   # 화면의 언어 (lang.LANGS)
    game_dir: str = ""                 # enso.exe 가 있는 폴더
    linked: bool = False               # 게임 연결을 켜 두었는지 (업데이트 등으로 풀리면 알려 주려고)
    port: int = 0                      # 게임과 이야기하는 통로 (0 = 늘 쓰는 server.PORT. 그것을 못 여는 PC 에서만 다른 것)
    out_dir: str = field(default_factory=default_out_dir)
    show_dp: bool = True               # 게임 화면에 실시간 DP
    start_with_game: bool = True       # ENSO 를 켜면 이 프로그램도 켜기
    start_with_windows: bool = False   # 윈도우를 켜면 이 프로그램도 켜기
    open_folder: bool = True           # 다 만들면 폴더 열기
    level_sound: bool = True           # 소리 크기 맞추기
    screen_capture: bool = False       # 창 대신 화면에서 잘라 녹화 (Windows 10 의 노란 테두리를 피할 때)
    keep: int = 5                      # 남겨 둘 녹화 수
    handle: str = ""                   # 소개 글 @아이디 (비면 레벨 도구에 저장한 것)
    layout: dict = field(default_factory=dict)     # layout.Layout
    encoder: dict = field(default_factory=dict)    # 이 PC 에서 되는 녹화 방법 (recorder 가 찾아서 기억)

    @staticmethod
    def path() -> str:
        return os.path.join(config_dir(), "settings.json")

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        try:
            with open(cls.path(), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return s
        for k, v in data.items():
            if k in cls.__dataclass_fields__:
                setattr(s, k, v)
        return s

    def save(self) -> None:
        os.makedirs(config_dir(), exist_ok=True)
        tmp = self.path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path())

    def intro_handle(self) -> str:
        if self.handle.strip():
            return self.handle.strip()
        from enso_tool.settings import Settings as ToolSettings
        return ToolSettings.load().intro_handle.strip()
