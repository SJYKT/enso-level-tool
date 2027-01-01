"""osu! lazer 를 지켜보다가 ENSO 쪽(server.BridgeServer)과 같은 소식을 보낸다: hello start clear end leave, 그리고 버튼을 누르면 make open.

화면이 바뀌는 것과 곡이 흐르고 멈추는 것은 osu! 가 바로바로 적는 기록(logs/<켠 때>.runtime.log)에서, PP·정확도·콤보는 tosu 에서 온다.
osu! 의 파일은 읽기만 한다."""
from __future__ import annotations

import json
import os
import re
import time

from PySide6.QtCore import QObject, QTimer, Signal

from . import finder, osu_data, paths
from .clock import ClockMap
from .osu_data import LOG_LAG, Run
from .tosu import Tosu

LOADERS = {"PlayerLoader", "MultiplayerPlayerLoader"}
# 직접 치는 화면. 리플레이·자동 플레이·관전·에디터 시험은 이름이 다르다
PLAYERS = {"SoloPlayer", "PlaylistsPlayer", "DailyChallengePlayer", "MultiplayerPlayer", "ScreenGameplay"}
LOAD, PLAY, RESULT = "load", "play", "result"
RETRY = 0.15            # 준비 화면으로 돌아와서 이만큼 있으면 다시 하기 (그만둔 것이면 바로 그 화면도 닫힌다)
SCREEN = re.compile(r"\S* ?OsuScreenStack#\d+\(depth:\d+\) (entered|exit from|resume to|suspended) (\w+)#")
CLOCK = re.compile(r"GameplayClockContainer (?:(seek)ing to (\S+)|(started|stopped) via)")
MAP = re.compile(r"Game-wide working beatmap updated to (.*)")


class Log:
    """osu! 의 기록 파일에서 새로 적힌 줄만 읽는다."""

    def __init__(self, path: str):
        self.path, self._f, self._rest = path, open(path, "rb", buffering=0), b""

    def lines(self) -> list[str]:
        *whole, self._rest = (self._rest + (self._f.read() or b"")).split(b"\n")
        return [x.decode("utf-8", "replace").rstrip("\r").partition("]: ")[2] for x in whole]

    def close(self) -> None:
        self._f.close()


def _ini(folder: str, name: str, key: str) -> str:
    try:
        with open(os.path.join(folder, name), encoding="utf-8-sig", errors="replace") as f:
            return next((v.strip() for k, _, v in (x.partition("=") for x in f) if k.strip() == key), "")
    except OSError:
        return ""


def base(game: finder.Running) -> str:
    """osu! 의 설정이 있는 폴더 (framework.ini 를 실행 파일 옆에 두면 거기)."""
    return game.folder if os.path.isfile(os.path.join(game.folder, "framework.ini")) else paths.osu_dir()


def find_log(game: finder.Running) -> str:
    """지금 켜져 있는 osu! 가 적고 있는 기록. 파일 이름이 켠 때다. 저장 위치를 옮겼으면 그곳부터 본다."""
    for folder in (_ini(base(game), "storage.ini", "FullPath"), base(game)):
        try:
            at = max(int(m[1]) for n in os.listdir(os.path.join(folder, "logs")) if (m := re.fullmatch(r"(\d+)\.runtime\.log", n)))
        except (OSError, ValueError):
            continue
        if at >= game.started - 10:
            return os.path.join(folder, "logs", f"{at}.runtime.log")
    return ""


def free_mouse(folder: str) -> bool:
    """osu! 의 마우스가 윈도우의 마우스와 같이 움직이는지 (처음에는 아니다: 마우스 설정의 High precision mouse)."""
    try:
        with open(os.path.join(folder, "input.json"), encoding="utf-8-sig") as f:
            return any("MouseHandler" in x.get("$type", "") and x.get("UseRelativeMode") is False
                       for x in json.load(f).get("InputHandlers", []))
    except (OSError, ValueError):
        return False


class OsuSource(QObject):
    message = Signal(dict)
    online = Signal(bool)
    changed = Signal()                  # 창에 보일 상태가 바뀜

    def __init__(self, popup=None, parent=None):
        super().__init__(parent)
        self.clock, self.hello = ClockMap(), {}         # 시각은 처음부터 이 프로그램의 것이라 맞출 것이 없다
        self.game: finder.Running | None = None
        self.log: Log | None = None
        self.map = ""                                   # 고른 곡 (기록에 적힌 글)
        self.ready = False                              # osu! 가 다 켜져서 첫 화면이 떴는지
        self.run: Run | None = None
        self._at, self._again, self._n, self._since = "", 0.0, 0, 0.0
        self.popup, self._texts = popup, {}
        if popup is not None:
            popup.pressed.connect(lambda what: self._send(what, time.perf_counter()))
        self.tosu = Tosu(self)
        self.tosu.state.connect(self._on_state)
        self.tosu.notes.connect(lambda n: self._at == PLAY and self.run is not None and self.run.count(time.perf_counter(), n))
        self.tosu.changed.connect(self.changed)
        self._looking, self._reading = QTimer(self), QTimer(self)
        for timer, ms, fn in ((self._looking, 1500, self.look), (self._reading, 40, self.read)):
            timer.setInterval(ms)
            timer.timeout.connect(fn)

    # ------------------------------------------------------------ 다른 곳에서 쓰는 것 (BridgeServer 와 같은 모양)
    @property
    def connected(self) -> bool:
        return bool(self.hello)

    @property
    def waited(self) -> float:
        """osu! 가 켜져 있는데 아직 연결이 안 된 시간 (초)."""
        return 0.0 if self.game is None or self.connected else time.monotonic() - self._since

    def watch(self) -> None:
        self._looking.start()
        self.look()

    def close(self) -> None:
        self._looking.stop()
        self._gone()

    def set_config(self, texts: dict, **_kw) -> None:
        self._texts = texts

    def send(self, d: dict) -> None:
        """만드는 상태를 작은 창에 보인다. 상태가 비었으면 처음 모양으로."""
        if self.popup is not None:
            what = (d["text"], d["action"]) if d["state"] else (self._texts.get("make", ""), "make")
            self.popup.tell(d["state"], *what)

    # ------------------------------------------------------------ 켜지고 꺼지는 것
    def look(self) -> None:
        if self.game is not None and finder.ended(self.game, 0):
            self._gone()
        if self.game is None:
            self.game = finder.osu()
            if self.game is None:
                return
            self._since = time.monotonic()
            self.tosu.start()
            self.changed.emit()
        path = find_log(self.game)
        if path and (self.log is None or self.log.path != path):
            if self.log is not None:
                self.log.close()
            self.log = Log(path)
            lines = self.log.lines()                # 그동안 적힌 것에서는 곡과, 다 켜졌는지만 본다
            self.map = next((m[1] for x in reversed(lines) if (m := MAP.match(x))), "")
            self.ready = any(map(SCREEN.match, lines))
            self._reading.start()
        if self.ready and not self.hello and self._window():        # 켜지는 중에는 녹화 방법을 제대로 시험할 수 없다
            self.online.emit(True)
            self.message.emit({"e": "hello", "game": "osu! lazer", **self.hello})

    def _window(self) -> dict:
        """녹화할 창. 크기를 바꿨을 수 있어서 판마다 다시 본다."""
        win = finder.window(self.game.pid)
        if win is not None:
            self.hello = {"pid": self.game.pid, "hwnd": win[0], "win": [win[1], win[2], 0]}
        return self.hello

    def _gone(self) -> None:
        self._reading.stop()
        self.tosu.stop()
        if self.popup is not None:
            self.popup.off()
        if self.log is not None:
            self.log.close()
        was = self.connected
        self.game, self.log, self.run, self.hello, self._at, self._again, self.ready = None, None, None, {}, "", 0.0, False
        if was:
            self.online.emit(False)
        self.changed.emit()

    # ------------------------------------------------------------ 기록 읽기
    def read(self) -> None:
        now = time.perf_counter()
        for line in self.log.lines():
            if m := SCREEN.match(line):
                self.ready = True
                self._screen(now, m[1], m[2])
            elif m := MAP.match(line):
                self.map = m[1]
            elif self._at == PLAY and self.run is not None and (m := CLOCK.match(line)):
                self._clock(now, m)
        if self._again and now - self._again > RETRY:
            self._begin(now)

    def _clock(self, t: float, m: re.Match) -> None:
        if not m[1]:
            self.run.mark(t, "run" if m[3] == "started" else "stop")
            return
        try:                            # 윈도우의 나라 설정에 따라 소수점이 , 이거나 빼기 표시가 다르다
            self.run.mark(t, "seek", float(m[2].replace(",", ".").replace("\u2212", "-")) / 1000)
        except ValueError:
            pass

    def _screen(self, t: float, what: str, name: str) -> None:
        if name in LOADERS:
            if what == "entered":
                self._begin(t)
            elif what == "resume to":
                self._again = t
            elif what == "exit from":
                self._end("그만둠")
        elif name in PLAYERS:
            if what == "entered":
                if self.run is None:
                    self._begin(t)
                self._at = PLAY
            elif what == "exit from" and self._at == PLAY:
                if name == "ScreenGameplay" and self.run is not None and self.run.over:     # 이 대전은 결과 화면이 따로 없다
                    self._clear(t)
                    self._leave(t)
                else:
                    self._end("그만두거나 다시 함")
        elif "ResultsScreen" in name:
            if what == "entered" and self._at == PLAY:
                self._clear(t)
            elif what in ("exit from", "suspended") and self._at == RESULT:
                self._leave(t)
        elif what == "entered" and name.endswith("Player"):
            self._end("직접 치지 않음")

    def _begin(self, t: float) -> None:
        self.run, self._at, self._again, self._n = Run(), LOAD, 0.0, self._n + 1
        if self.popup is not None:
            self.popup.off()
        self._send("start", t, run=self._n, chart=osu_data.named(self.map), **self._window())

    def _clear(self, t: float) -> None:
        self._at, run, self.run = RESULT, self.run, None
        if run is None:                 # 이 프로그램을 플레이하는 중에 켰다
            self._at = ""
            return
        unicode = _ini(base(self.game), "framework.ini", "ShowUnicode") == "True"
        self._send("clear", t - LOG_LAG, **run.finish(osu_data.named(self.map), unicode))
        if self.popup is not None:
            self.popup.open(self.hello, self._texts.get("make", ""), free_mouse(base(self.game)))

    def _leave(self, t: float) -> None:
        self._at = ""
        self._send("leave", t - LOG_LAG)
        if self.popup is not None:
            self.popup.leave()

    def _end(self, why: str) -> None:
        self._at, self._again = "", 0.0
        if self.run is not None:
            self.run = None
            self._send("end", time.perf_counter(), why=why)

    def _on_state(self, d: dict) -> None:
        if self._at == PLAY and self.run is not None and d["state"]["name"] == "play":
            self.run.add(time.perf_counter(), d)

    def _send(self, what: str, t: float, **kw) -> None:
        self.message.emit({"e": what, "u": t * 1e6, **kw})
