"""tosu 켜고 끄기. tosu(github.com/tosuapp/tosu, LGPL-3.0)는 osu! lazer 의 PP·정확도·콤보를 읽어서 이 PC 안의 통로로 보내 주는 프로그램.

사용자가 따로 쓰는 tosu 와 섞이지 않게, 우리 것은 따로 둔 폴더에서 비어 있는 통로로 켠다."""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import socket
import sys
import threading
import time

from PySide6.QtCore import QObject, QProcess, QTimer, QUrl, Signal
from PySide6.QtNetwork import QAbstractSocket, QNetworkProxy
from PySide6.QtWebSockets import QWebSocket

from . import paths

# 나머지는 tosu 의 기본값 그대로. 통로를 여는 번호만 켤 때마다 다르다
SETTINGS = ("ENABLE_AUTOUPDATE=false", "OPEN_DASHBOARD_ON_STARTUP=false", "ENABLE_KEY_OVERLAY=false",
            "ENABLE_INGAME_OVERLAY=false", "POLL_RATE=100", "PRECISE_DATA_POLL_RATE=20", "SERVER_IP=127.0.0.1")
WANT = ["client", "state", "resultsScreen",         # 필요한 것만 받는다
        {"field": "play", "keys": ["mode", "score", "accuracy", "hits", "combo", "mods", "pp"]},
        {"field": "beatmap", "keys": ["artist", "artistUnicode", "title", "titleUnicode", "mapper", "version", "stats", "time"]},
        {"field": "settings", "keys": ["background"]}, {"field": "folders", "keys": ["songs"]},
        {"field": "directPath", "keys": ["beatmapFile", "beatmapBackground", "beatmapAudio"]}]
TRIES, AGAIN = 3, 5000  # 저절로 꺼지면 이만큼까지, 이만큼(ms) 뒤에 다시 켠다
SLOW = 60               # 켠 지 이만큼(초) 지나도 못 읽으면 막힌 것 (tosu 는 osu! 를 켠 지 15초 뒤에 읽기 시작한다)


def source() -> str:
    """같이 들어 있는 tosu. 없으면 빈 글자 (검사할 때)."""
    path = os.environ.get("ENSO_REELS_TOSU") or paths.data_file("bin", "tosu.exe")
    return path if os.path.isfile(path) else ""


def _free_port() -> int:
    """비어 있는 통로. 나가는 연결에 그때그때 쓰이는 번호(윈도우 49152~, 리눅스 32768~)는 피한다: tosu 가 열기를 기다리며 거는 동안
    우리끼리 이어져서 그 번호를 차지할 수 있다."""
    for port in random.sample(range(20000, 32000), 100):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
        return port
    raise OSError("비어 있는 통로가 없음")


def prepare() -> tuple[str, int]:
    """설정과 받은 표를 자기 옆에 적는 프로그램이라, 마음대로 쓸 수 있는 폴더에 옮겨 둔다. (실행 파일, 통로)."""
    src, folder = source(), paths.tosu_dir()
    if not src:
        raise OSError("tosu 가 들어 있지 않음")
    os.makedirs(folder, exist_ok=True)
    exe = os.path.join(folder, os.path.basename(src))
    a = os.stat(src)
    if not os.path.isfile(exe) or (a.st_size, int(a.st_mtime)) != ((b := os.stat(exe)).st_size, int(b.st_mtime)):
        shutil.copy2(src, exe)
    port = _free_port()
    with open(os.path.join(folder, "tosu.env"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join((*SETTINGS, f"SERVER_PORT={port}")) + "\n")
    return exe, port


class Tosu(QObject):
    state = Signal(dict)            # 0.1초마다: 화면, 숫자, 곡
    notes = Signal(int)             # 0.02초마다: 지금까지 맞힌 노트 수
    changed = Signal()              # live 나 missing 이 바뀜
    _ready = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.live = False           # osu! 의 숫자를 읽고 있는지
        self.missing = False        # osu! 가 막 업데이트되어서 아직 못 읽는 버전인지
        self.log: list[str] = []
        self._on, self._left, self._port, self._since = False, 0, 0, 0.0
        self._p: QProcess | None = None
        self._socks: list[tuple[QWebSocket, QUrl]] = []
        self._job = None
        self._ready.connect(self._run)
        self._dial = QTimer(self)
        self._dial.setInterval(500)
        self._dial.timeout.connect(self._connect)

    def start(self) -> None:
        """osu! 가 켜지면 부른다."""
        if not self._on:
            self._on, self._left, self.log, self._since = True, TRIES, [], time.monotonic()
            self._prepare()

    def stop(self) -> None:
        self._on = False
        self._hang_up()
        if self._p is not None:
            p, self._p = self._p, None
            p.finished.disconnect()
            p.readyRead.disconnect()
            p.kill()
            p.waitForFinished(2000)
            p.deleteLater()

    @property
    def stuck(self) -> bool:
        """백신이 막은 것처럼, 모르는 까닭으로 못 읽는 중인지."""
        return self._on and not self.live and not self.missing and time.monotonic() - self._since > SLOW

    # ------------------------------------------------------------ 켜기
    def _prepare(self) -> None:
        if not self._on:
            return

        def work():
            try:
                res = prepare()
            except OSError as e:
                res = e
            try:
                self._ready.emit(res)
            except RuntimeError:            # 그새 프로그램을 껐다
                pass
        threading.Thread(target=work, daemon=True).start()

    def _run(self, got) -> None:
        if not self._on or self._p is not None:
            return
        if isinstance(got, OSError):
            self._note(f"켜지 못함: {got}")
            return
        exe, self._port = got
        p = self._p = QProcess(self)
        p.setWorkingDirectory(os.path.dirname(exe))
        p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        # 람다로 self 를 붙잡으면 p 가 지워질 때 self 까지 같이 지워지면서 p 를 두 번 지운다 (프로그램이 튕긴다)
        p.started.connect(self._tie)
        p.readyRead.connect(self._listen)
        p.finished.connect(self._ended)
        p.errorOccurred.connect(self._broken)
        p.start(exe, ["--update=false"])
        for path, want, got in (("v2", WANT, self._on_state), ("v2/precise", ["hitErrors"], self._on_notes)):
            s = QWebSocket(parent=self)
            s.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
            s.connected.connect(lambda s=s, want=want: s.sendTextMessage("applyFilters:" + json.dumps(want)))
            s.textMessageReceived.connect(got)
            s.disconnected.connect(self._cut)
            self._socks.append((s, QUrl(f"ws://127.0.0.1:{self._port}/websocket/{path}")))
        self._dial.start()

    def _ended(self, why) -> None:
        self._note(f"꺼짐: {why}")
        self._hang_up()
        if self._p is not None:
            self._p.deleteLater()
            self._p = None
        if self._on and self._left > 0:
            self._left -= 1
            QTimer.singleShot(AGAIN, self, self._prepare)

    def _broken(self, why) -> None:
        if why == QProcess.ProcessError.FailedToStart and self._p is not None:
            self._ended(self._p.errorString())

    def _tie(self) -> None:
        """이 프로그램이 갑자기 꺼져도 tosu 가 혼자 남지 않게, 우리가 꺼지면 윈도우가 같이 끄게 묶는다."""
        if sys.platform != "win32" or self._p is None:
            return
        import ctypes
        from ctypes import wintypes as w
        k = ctypes.WinDLL("kernel32")
        k.CreateJobObjectW.restype = k.OpenProcess.restype = w.HANDLE
        k.SetInformationJobObject.argtypes = (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
        k.AssignProcessToJobObject.argtypes = (w.HANDLE, w.HANDLE)
        k.CloseHandle.argtypes = (w.HANDLE,)
        if self._job is None:
            limits = (ctypes.c_byte * 144)()                            # JOBOBJECT_EXTENDED_LIMIT_INFORMATION (64비트)
            ctypes.c_uint32.from_buffer(limits, 16).value = 0x2000      # LimitFlags = KILL_ON_JOB_CLOSE
            self._job = k.CreateJobObjectW(None, None)
            k.SetInformationJobObject(self._job, 9, limits, 144)
        h = k.OpenProcess(0x0101, False, self._p.processId())           # SET_QUOTA | TERMINATE
        if h:
            k.AssignProcessToJobObject(self._job, h)
            k.CloseHandle(h)

    def _note(self, line: str) -> None:
        self.log.append(line)
        del self.log[:-30]

    def _listen(self) -> None:
        text = bytes(self._p.readAll()).decode("utf-8", "replace")
        for line in re.sub(r"\x1b\[[\d;]*m", "", text).splitlines():
            if line.strip():
                self._note(re.sub(r"^\S+\s+┃\s+", "", line.strip()))
            if re.search(r"Failed to fetch offsets for|Unable to find osu! version", line):
                self.missing = True
                self.changed.emit()
            if "Server experienced an error" in line:       # 그새 다른 프로그램이 그 통로를 가져갔다: 꺼지면 다른 통로로 다시 켠다
                self._p.kill()

    # ------------------------------------------------------------ 받기
    def _connect(self) -> None:
        """tosu 가 통로를 열 때까지, 그리고 끊기면 다시 건다."""
        for s, url in self._socks:
            if s.state() == QAbstractSocket.SocketState.UnconnectedState:
                s.open(url)

    def _hang_up(self) -> None:
        self._dial.stop()
        for s, _url in self._socks:
            s.abort()
            s.deleteLater()
        self._socks = []
        was, self.live, self.missing = self.live or self.missing, False, False
        if was:
            self.changed.emit()

    def _cut(self) -> None:
        self._is_live(False)

    def _is_live(self, on: bool) -> None:
        if on != self.live:
            self.live, self.missing = on, self.missing and not on
            self.changed.emit()

    def _on_state(self, text: str) -> None:
        d = json.loads(text)
        self._is_live(d.get("client") == "lazer" and bool((d.get("folders") or {}).get("songs")))   # 못 읽는 동안은 빈 값이 온다
        if self.live:
            self.state.emit(d)

    def _on_notes(self, text: str) -> None:
        i = text.find("[")
        if self.live and i >= 0:
            self.notes.emit(0 if text[i + 1:i + 2] == "]" else text.count(",", i) + 1)
