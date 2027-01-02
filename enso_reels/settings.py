"""사용자 설정. 릴스 배치와 인포 창 모양도 여기에 기억해서 다음 릴스에 그대로 쓴다."""
from __future__ import annotations

import copy
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import date

from .layout import BASIC, KINDS, OSU_KINDS, PAGE, Layout
from .paths import config_dir, default_out_dir
from .play import OSU, Play
from .reel_text import Subtitle, later, template, used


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
    layout: dict = field(default_factory=dict)     # layout.Layout. 두 게임이 같이 쓰고, 배치의 종류만 osu! 는 따로
    osu_kind: str = PAGE
    osu_user: dict = field(default_factory=dict)   # 마지막으로 본 osu! 계정 (id name). 누가 쳤는지 안 적힌 녹화에 쓴다
    osu_texts: list = field(default_factory=list)  # 다음 osu! 릴스에도 넣을 글자 (reel_text.Subtitle) 와 그 날짜
    templates: list = field(default_factory=list)  # 저장해 둔 자막 (reel_text.template), 최근에 쓴 것부터
    tags: dict = field(default_factory=dict)       # 해시태그 묶음마다 직접 더한 것
    insta: str = ""                    # 게시할 인스타 아이디
    insta_until: int = -1              # 인스타 토큰이 끝나는 때 (유닉스 시각, 0 = 안 끝남, -1 = 모름)
    insta_link: bool = True            # 바로 올리기가 막히면 잠깐 여는 주소에서 받아 가게 하기
    encoder: dict = field(default_factory=dict)    # 이 PC 에서 되는 녹화 방법 (recorder 가 찾아서 기억)
    studio: list = field(default_factory=list)     # ENSO Reels Studio 에서 이미 가져온 것 (studio.py)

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
        kinds = {"name": str, "play": str, "days": dict, "cues": list}
        s.templates = [t for t in s.templates if isinstance(t, dict) and all(isinstance(t.get(k), v) for k, v in kinds.items())
                       and all(type(n) is int for n in t["days"].values())] if isinstance(s.templates, list) else []
        s.tags = s.tags if isinstance(s.tags, dict) else {}
        return s

    def save(self) -> None:
        os.makedirs(config_dir(), exist_ok=True)
        tmp = self.path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path())

    def look(self, game: str) -> Layout:
        """그 게임의 릴스 모양."""
        lay = Layout.from_dict(copy.deepcopy(self.layout))
        if game == OSU:
            lay.kind = self.osu_kind if self.osu_kind in OSU_KINDS else PAGE
        elif lay.kind not in KINDS:
            lay.kind = BASIC
        return lay

    def keep_look(self, game: str, lay: Layout) -> None:
        d = lay.to_dict()
        if game == OSU:
            self.osu_kind, d["kind"] = lay.kind, self.look("").kind
        self.layout = d

    def texts(self, play: Play) -> list[Subtitle]:
        """새 osu! 릴스에 처음부터 넣어 둘 글자. 'Day 62' 같은 날수는 그 판을 친 날에 맞춘다."""
        out = []
        for d in self.osu_texts if play.game == OSU else []:
            q = Subtitle.load(d)
            try:
                days = (date.fromisoformat(play.created[:10]) - date.fromisoformat(d["date"])).days
            except (KeyError, TypeError, ValueError):
                days = 0
            if q.text.strip():
                out.append(later(q, days))
        return out

    def keep_texts(self, play: Play, cues: list[Subtitle]) -> None:
        self.osu_texts = [{"date": play.created[:10], **asdict(q)} for q in cues if q.keep and q.text.strip()]

    # ------------------------------------------------------------ 자막 템플릿
    def template(self, name: str) -> dict | None:
        return next((t for t in self.templates if t["name"] == name), None)

    def keep_template(self, name: str, cues: list[Subtitle], play: str) -> None:
        """같은 이름이 있으면 바꾼다."""
        self._first(template(name, cues, play, self.template(name)))

    def drop_template(self, name: str) -> None:
        self.templates = [t for t in self.templates if t["name"] != name]

    def used_template(self, name: str, cues: list[Subtitle], play: str) -> None:
        """그 템플릿을 불러온 릴스를 만들었다."""
        t = self.template(name)
        if t is not None:
            self._first(used(t, cues, play))

    def _first(self, t: dict) -> None:
        self.drop_template(t["name"])
        self.templates.insert(0, t)

    def intro_handle(self) -> str:
        if self.handle.strip():
            return self.handle.strip()
        from enso_tool.settings import Settings as ToolSettings
        return ToolSettings.load().intro_handle.strip()
