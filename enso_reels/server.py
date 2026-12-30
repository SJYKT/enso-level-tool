"""게임(bridge/enso_reels_bridge.gd)과 주고받는 곳. 127.0.0.1 에서만 열고 한 줄에 JSON 하나."""
from __future__ import annotations

import json
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QHostAddress, QTcpServer, QTcpSocket

from .clock import ClockMap

PORT = 47631        # 47813 은 게임이 쓴다


class BridgeServer(QObject):
    message = Signal(dict)
    online = Signal(bool)
    show_requested = Signal()       # 프로그램을 또 켰을 때
    quit_requested = Signal()       # 다른 폴더의 것(새 버전 등)을 켰을 때

    def __init__(self, port: int = PORT, parent=None):
        super().__init__(parent)
        self.port = port
        self._alone = time.monotonic()      # 게임과 떨어져 있기 시작한 때
        self.clock = ClockMap()
        self.hello: dict = {}
        self.config: dict = {}
        self._game: QTcpSocket | None = None
        self._buf: dict[QTcpSocket, bytearray] = {}
        self._srv = QTcpServer(self)
        self._srv.newConnection.connect(self._accept)

    def listen(self, port: int | None = None) -> bool:
        """port 0 = 비어 있는 아무 통로."""
        if not self._srv.listen(QHostAddress(QHostAddress.SpecialAddress.LocalHost), self.port if port is None else port):
            return False
        self.port, self._alone = self._srv.serverPort(), time.monotonic()
        return True

    @property
    def connected(self) -> bool:
        return self._game is not None

    @property
    def waited(self) -> float:
        """게임을 기다린 시간 (초)."""
        return 0.0 if self.connected else time.monotonic() - self._alone

    def close(self) -> None:
        self._srv.close()
        for s in list(self._buf):
            s.abort()

    def send(self, d: dict) -> None:
        if self._game is not None:
            self._game.write((json.dumps(d, ensure_ascii=False) + "\n").encode("utf-8"))
            self._game.flush()

    def set_config(self, **kw) -> None:
        self.config = kw
        self.send({"e": "config", **kw})

    # ------------------------------------------------------------
    def _accept(self) -> None:
        while self._srv.hasPendingConnections():
            s = self._srv.nextPendingConnection()
            s.setSocketOption(QTcpSocket.SocketOption.LowDelayOption, 1)
            self._buf[s] = bytearray()
            s.readyRead.connect(lambda s=s: self._read(s))
            s.disconnected.connect(lambda s=s: self._gone(s))

    def _read(self, s: QTcpSocket) -> None:
        now = time.perf_counter()
        buf = self._buf.get(s)
        if buf is None:
            return
        buf += bytes(s.readAll())
        while (i := buf.find(b"\n")) >= 0:
            line = bytes(buf[:i])
            del buf[:i + 1]
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict):
                self._handle(s, d, now)

    def _handle(self, s: QTcpSocket, d: dict, now: float) -> None:
        e = d.get("e")
        if e in ("show", "quit"):
            (self.show_requested if e == "show" else self.quit_requested).emit()
            return
        if e == "hello":
            if self._game is not None and self._game is not s:
                s.abort()           # 게임을 또 켠 것 (ensz 더블클릭 등). 하던 판이 먼저고, 앞의 것이 꺼지면 다시 말을 건다
                return
            self._game = s
            self.hello = d
            self.clock = ClockMap()
        if s is not self._game:
            return
        if "u" in d:
            self.clock.feed(d["u"] / 1e6, now)
        if e == "hello":
            if self.config:
                self.send({"e": "config", **self.config})
            self.online.emit(True)
        self.message.emit(d)

    def _gone(self, s: QTcpSocket) -> None:
        self._buf.pop(s, None)
        s.setParent(None)           # 지워지기 전에 서버가 먼저 없어지면 없어진 부모를 건드려서 꺼진다
        s.deleteLater()
        if s is self._game:
            self._game, self._alone = None, time.monotonic()
            self.online.emit(False)


def tell_running(what: str, port: int = PORT) -> bool:
    """이미 켜져 있는 프로그램에게 창을 띄우거나("show") 끝내라고("quit", 0.4.1 부터) 한다."""
    s = QTcpSocket()
    s.connectToHost("127.0.0.1", port)
    if not s.waitForConnected(500):
        return False
    s.write(json.dumps({"e": what}).encode() + b"\n")
    s.waitForBytesWritten(500)
    s.disconnectFromHost()
    return True
