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

    def __init__(self, port: int = PORT, parent=None):
        super().__init__(parent)
        self.port = port
        self.clock = ClockMap()
        self.hello: dict = {}
        self.config: dict = {}
        self._game: QTcpSocket | None = None
        self._buf: dict[QTcpSocket, bytearray] = {}
        self._srv = QTcpServer(self)
        self._srv.newConnection.connect(self._accept)

    def listen(self) -> bool:
        return self._srv.listen(QHostAddress(QHostAddress.SpecialAddress.LocalHost), self.port)

    @property
    def connected(self) -> bool:
        return self._game is not None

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
        if e == "show":
            self.show_requested.emit()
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
            self._game = None
            self.online.emit(False)


def ask_running_to_show(port: int = PORT) -> bool:
    """이미 켜져 있는 프로그램에게 창을 띄우라고 한다."""
    s = QTcpSocket()
    s.connectToHost("127.0.0.1", port)
    if not s.waitForConnected(500):
        return False
    s.write(b'{"e":"show"}\n')
    s.waitForBytesWritten(500)
    s.disconnectFromHost()
    return True
