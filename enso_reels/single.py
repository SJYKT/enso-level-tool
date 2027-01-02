"""프로그램은 하나만 켜 둔다.

다른 폴더의 것(대개 전 버전)이 켜져 있으면 그것을 끄고 방금 켠 것이 대신한다. 그대로 두면 새 버전을 켜도 작업 표시줄에 숨어 있던
전 버전의 창이 떠서, 바뀐 줄 알고 쓰게 된다."""
from __future__ import annotations

import os
import sys
import time

from . import finder
from .server import PORT, BridgeServer, tell_running
from .settings import Settings

GO, SHOWN, STUCK, FAILED = "go", "shown", "stuck", "failed"


def claim(server: BridgeServer, settings: Settings, tray: bool) -> str:
    """게임과 이야기할 통로를 연다.

    GO = 켜면 됨, SHOWN = 이미 켜져 있어서 그 창을 띄움, STUCK = 다른 폴더의 것이 켜져 있는데 끌 수 없음, FAILED = 통로를 못 엶.
    tray = ENSO 가 켜 준 것. 그때는 켜져 있는 것을 그대로 둔다."""
    for port in dict.fromkeys((settings.port or PORT, PORT)):
        if port == PORT and server.listen():
            return _opened(server, settings)
        other = finder.owner(port)
        if other is None or not os.path.basename(other.exe).lower().startswith("enso reels"):
            continue
        if tray or os.path.normcase(other.exe) == os.path.normcase(sys.executable):
            if not tray:
                tell_running("show", port)
            return SHOWN
        if not _stop(other, port):
            return STUCK
        end = time.monotonic() + 2          # 앞의 것이 쓰던 통로가 풀릴 때까지
        while time.monotonic() < end:
            if server.listen():
                return _opened(server, settings)
            time.sleep(0.1)
        break
    # 다른 프로그램이 쓰고 있거나 윈도우가 미리 떼어 둔 번호(Hyper-V 등)라서 못 여는 PC: 아무 통로나 쓰고 게임에 알려 준다
    return _opened(server, settings) if server.listen(0) else FAILED


def _opened(server: BridgeServer, settings: Settings) -> str:
    port = 0 if server.port == PORT else server.port
    if port != settings.port:
        settings.port = port
        settings.save()
    return GO


def _stop(other: finder.Running, port: int) -> bool:
    """다른 폴더의 것을 끈다. 녹화하거나 릴스를 만드는 중이면(ffmpeg 이 돌고 있으면) 그대로 둔다."""
    if finder.has_child(other, "ffmpeg.exe"):
        return False
    tell_running("quit", port)              # 0.4.0 까지는 못 알아들어서 강제로 끈다
    return finder.ended(other, 2) or finder.ended(other, 3, kill=True)
