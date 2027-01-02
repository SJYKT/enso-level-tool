"""osu! 결과 화면 오른쪽 아래에 뜨는 작은 창. F7 을 누르면 방금 플레이를 릴스로 만든다.

osu! 는 전체 화면일 때 다른 창이 앞으로 나오면 스스로 내려가 버리고, 마우스도 게임 안에서만 움직인다. 그래서 이 창은 앞으로 나서지 않고
글쇠로 누르게 한다 (osu! 에서 마우스를 윈도우와 같이 쓰게 해 두었으면 눌러도 된다)."""
from __future__ import annotations

import sys

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QRegion
from PySide6.QtWidgets import QWidget

from . import finder
from .panel import font_family
from .recorder import client_origin
from .ui import ACCENT, CARD, TEXT

WIN = sys.platform == "win32"
if WIN:
    import ctypes
    from ctypes import wintypes as w

    _u = ctypes.WinDLL("user32")
    _u.SetWindowPos.argtypes = (w.HWND, w.HWND, *[ctypes.c_int] * 4, w.UINT)
    _u.SetWindowDisplayAffinity.argtypes = (w.HWND, w.DWORD)
    _u.RegisterHotKey.argtypes = (w.HWND, ctypes.c_int, w.UINT, w.UINT)
    _u.UnregisterHotKey.argtypes = (w.HWND, ctypes.c_int)

DARK = "#0b0d16"
# 글쇠. 여기서 가져와도 osu! 는 눌린 글쇠를 다 보니까 osu! 가 안 쓰는 것이어야 한다. 다른 프로그램이 F7 을 쓰고 있으면 뒤의 것 (4 = Shift)
F7, KEYS = 0x76, (("F7", 0), ("Shift+F7", 4))
AFTER_LEAVE, AFTER_DONE = 5000, 8000        # 결과 화면에서 나간 뒤, 다 만든 뒤에 이만큼 더 보인다 (ms)


class Popup(QWidget):
    pressed = Signal(str)                   # make | open

    def __init__(self):
        kind = Qt.WindowType
        super().__init__(None, kind.Tool | kind.FramelessWindowHint | kind.WindowStaysOnTopHint
                         | kind.WindowDoesNotAcceptFocus | kind.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.state, self.text, self.action, self.key = "", "", "", ""
        self._win: dict = {}                # osu! 의 창
        self._on, self._left = False, False
        self.not_yet = lambda: False        # 지금 보이면 녹화에 찍히는지 (controller 가 정한다)
        self._u = 1.0                       # 1080p 에서 1픽셀인 길이
        self._timer = QTimer(self)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._sync)
        self._bye = QTimer(self)
        self._bye.setSingleShot(True)
        self._bye.timeout.connect(self.off)

    # ------------------------------------------------------------ 밖에서 부르는 것
    def open(self, win: dict, text: str, click: bool = False) -> None:
        """결과 화면이 떴다. click = 마우스로도 누를 수 있는지."""
        self.off()
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, not click)
        self._win, self._on, self._left = win, True, False
        self.tell("", text, "make")
        self._timer.start()

    def tell(self, state: str, text: str, action: str) -> None:
        self.state, self.text, self.action = state, text, action
        if not self._on:
            return
        if state == "work":
            self._bye.stop()
        elif self._left:
            self._bye.start(AFTER_DONE)
        self._sync()

    def leave(self) -> None:
        """결과 화면에서 나갔다."""
        self._left = True
        if self._on and self.state != "work":
            self._bye.start(AFTER_LEAVE)

    def off(self) -> None:
        self._on = False
        self._timer.stop()
        self._bye.stop()
        self.hide()

    # ------------------------------------------------------------ 보이기
    def _sync(self) -> None:
        """osu! 가 맨 앞일 때만 보인다 (다른 프로그램을 쓰는 동안 글쇠를 가로채지 않게)."""
        if self.not_yet() or finder.front() != self._win.get("pid"):
            self.hide()
            return
        self._place()
        if not self.isVisible():
            self.show()
            self._on_top(True)
            self._place()                   # 글쇠를 얻었는지에 따라 너비가 달라진다
        else:
            self._on_top(False)
        self.update()

    def _font(self, px: float) -> QFont:
        f = QFont(font_family())
        f.setPixelSize(max(8, round(px * self._u)))
        f.setBold(True)
        return f

    def _place(self) -> None:
        """osu! 창의 오른쪽 아래, 맨 밑의 버튼 줄보다 위. osu! 의 창은 실제 픽셀이고 Qt 는 배율을 나눈 값을 쓴다."""
        wide, high = self._win["win"][:2]
        x, y = client_origin(self._win["hwnd"]) if WIN else (0, 0)
        for screen in (*QGuiApplication.screens(), QGuiApplication.primaryScreen()):
            k, g = screen.devicePixelRatio(), screen.geometry()
            if QRectF(g.x(), g.y(), g.width() * k, g.height() * k).contains(x + wide / 2, y + high / 2):
                break
        u = self._u = high / 1080 / k
        need = QFontMetricsF(self._font(23)).horizontalAdvance(self.text) + 48 * u
        if self.key and self.action:
            need += QFontMetricsF(self._font(19)).horizontalAdvance(self.key) + 32 * u
        right, bottom = g.x() + (x + wide - g.x()) / k - 30 * u, g.y() + (y + high - g.y()) / k - 120 * u
        self.setGeometry(round(right - need), round(bottom - 62 * u), round(need), round(62 * u))

    def resizeEvent(self, _e) -> None:
        """모서리를 둥글게 오려 낸다. 반투명한 창으로 만들면 윈도우 10 에서는 녹화에서 뺄 수가 없다."""
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 15 * self._u, 15 * self._u)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def paintEvent(self, _e) -> None:
        u, r = self._u, QRectF(self.rect())
        p = QPainter(self)
        p.fillRect(r, QColor(DARK))                                     # 오려 낸 가장자리는 계단져서 어두운 테두리로 가린다
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENT if self.action else CARD))
        edge = max(1.5, 2 * u)
        p.drawRoundedRect(r.adjusted(edge, edge, -edge, -edge), 13 * u, 13 * u)
        x = 24 * u
        if self.key and self.action:
            p.setFont(self._font(19))
            box = QRectF(18 * u, 14 * u, p.fontMetrics().horizontalAdvance(self.key) + 20 * u, r.height() - 28 * u)
            p.setBrush(QColor(DARK))
            p.drawRoundedRect(box, 8 * u, 8 * u)
            p.setPen(QColor(TEXT))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, self.key)
            x = box.right() + 12 * u
        p.setPen(QColor(DARK if self.action else TEXT))
        p.setFont(self._font(23))
        p.drawText(QRectF(x, 0, r.right() - x, r.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text)

    def press(self) -> None:
        if self._on and self.action:
            self.pressed.emit(self.action)

    def mousePressEvent(self, _e) -> None:
        self.press()

    # ------------------------------------------------------------ 윈도우
    def _on_top(self, first: bool) -> None:
        """다른 창 위로 올린다 (앞으로 나서지는 않게). 처음 보일 때 글쇠도 가져온다."""
        if not WIN:
            self.key = KEYS[0][0]
            return
        hwnd = int(self.winId())
        _u.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x13)                     # HWND_TOPMOST, NOSIZE | NOMOVE | NOACTIVATE
        if first:
            _u.SetWindowDisplayAffinity(hwnd, 0x11)                     # 화면에서 잘라 녹화하는 PC 에서도 안 찍히게
            self.key = next((name for name, mod in KEYS if _u.RegisterHotKey(hwnd, 1, 0x4000 | mod, F7)), "")

    def hideEvent(self, e) -> None:
        if WIN:
            _u.UnregisterHotKey(int(self.winId()), 1)
        super().hideEvent(e)

    def nativeEvent(self, kind, message):
        if WIN and w.MSG.from_address(int(message)).message == 0x312:   # WM_HOTKEY
            self.press()
            return True, 0
        return super().nativeEvent(kind, message)
