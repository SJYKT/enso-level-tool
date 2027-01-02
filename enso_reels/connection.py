"""ENSO 와 연결되는 길에서 지금 어디까지 왔는지, 안 되면 어디서 막혔는지.

차례: ENSO 가 있는 폴더를 앎 → 그 폴더에 연결 줄이 있음 → 그 뒤에 켠 ENSO → 연결 스크립트가 돎 → 이 프로그램까지 통함."""
from __future__ import annotations

import time
from dataclasses import dataclass

from . import link
from .finder import Running

LOADING = 30.0          # 켠 지 이만큼 지나도 연결 스크립트가 안 돌면 못 읽은 것 (느린 PC 는 켜지는 데 오래 걸린다)
TALKING = 12.0          # 둘 다 켜져 있는데 이만큼 지나도 연결이 안 오면 막힌 것 (스크립트가 한 바퀴 다시 거는 데 약 10초)
FIND, LINK, RESTART = "find", "link", "restart"
BUTTONS = {FIND: "폴더 고르기", LINK: "게임에 연결하기", RESTART: "ENSO 다시 켜기"}


@dataclass(frozen=True)
class State:
    kind: str           # 점 색 (window.DOT)
    text: str           # 창에 보일 글
    do: str = ""        # 버튼이 할 일
    stuck: bool = False     # 사람이 할 수 있는 것을 다 했는데도 안 되는 것 (기록 복사 버튼을 보인다)


def look(game_dir: str, game: Running | None, waited: float, now: float | None = None) -> State:
    """아직 연결이 안 됐을 때의 상태. game = 켜져 있는 ENSO, waited = 이 프로그램이 연결을 기다린 시간 (초)."""
    if game is None:
        if not game_dir:
            return State("off", "ENSO 를 켜 주세요. 켜면 알아서 찾아요.", FIND)
        if not link.ready_since(game_dir):
            return State("error", "ENSO 와 아직 연결되지 않았어요. 한 번만 하면 돼요.", LINK)
        return State("off", "ENSO 를 켜면 자동으로 연결돼요")
    ready = link.ready_since(game.folder)
    if not ready:
        return State("error", "ENSO 와 아직 연결되지 않았어요. 한 번만 하면 돼요.", LINK)
    if game.started < ready - 1:
        return State("wait", "ENSO 를 껐다 켜면 연결돼요.", RESTART)
    age, heard = (time.time() if now is None else now) - game.started, link.heard(game.pid)
    if waited < TALKING or age < (TALKING if heard else LOADING):
        return State("wait", "ENSO 와 연결하는 중이에요")
    if heard:
        return State("error", "백신이나 VPN 이 연결을 막고 있어요. 백신에서 ENSO Reels 를 허용하고 VPN 은 꺼 주세요.", RESTART, True)
    return State("error", "ENSO 가 연결 파일을 읽지 못했어요. 기록을 복사해서 보내 주세요.", RESTART, True)
