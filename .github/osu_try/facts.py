"""진짜 작은 창(popup.py)을 윈도우에서 띄워서 화면 녹화에서 빠지는지 보고, 빼지 않게 바꿔서 사진을 남긴다 (잠깐 쓰는 것)."""
import base64
import ctypes
import io
import os
import sys
import time
from ctypes import wintypes as w

sys.path.insert(0, os.getcwd())
from PIL import Image, ImageGrab  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QLinearGradient, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from enso_reels import finder, popup  # noqa: E402

u = ctypes.WinDLL("user32", use_last_error=True)
u.SetWindowDisplayAffinity.argtypes = (w.HWND, w.DWORD)
u.GetWindowDisplayAffinity.argtypes = (w.HWND, ctypes.POINTER(w.DWORD))
u.GetWindowLongW.argtypes = (w.HWND, ctypes.c_int)


class Back(QWidget):
    def paintEvent(self, _e):
        p, g = QPainter(self), QLinearGradient(0, 0, self.width(), 0)
        for at, c in ((0, "#101826"), (0.6, "#3a6ea5"), (1, "#f2f2f2")):
            g.setColorAt(at, QColor(c))
        p.fillRect(self.rect(), g)


def turn(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def picture(name):
    im = ImageGrab.grab(include_layered_windows=True).convert("RGB")
    x, y, ww, hh = p.geometry().getRect()
    k = p.devicePixelRatio()
    im = im.crop([round(v * k) for v in (x - 15, y - 15, x + ww + 15, y + hh + 15)])
    im = im.resize((im.width * 2, im.height * 2), Image.NEAREST)
    b = io.BytesIO()
    im.save(b, "PNG")
    text = base64.b64encode(b.getvalue()).decode()
    for i in range(0, len(text), 4000):
        print(f"### {name} {i // 4000:03} {text[i:i + 4000]}", flush=True)
    return len(set(im.getdata()))


app = QApplication([])
print(sys.getwindowsversion(), app.primaryScreen().size(), app.primaryScreen().devicePixelRatio(), flush=True)
back = Back(None, Qt.WindowType.FramelessWindowHint)
back.setGeometry(app.primaryScreen().geometry())
back.show()
turn(0.5)
finder.front = lambda: 7
p = popup.Popup()
for click in (False, True, False):
    win = {"pid": 7, "hwnd": int(back.winId()), "win": [back.width(), back.height(), 0]}
    p.open(win, "방금 플레이 릴스로 제작", click)
    turn(0.6)
    a = w.DWORD()
    u.GetWindowDisplayAffinity(int(p.winId()), ctypes.byref(a))
    hidden = picture(f"hidden{int(click)}")
    u.SetWindowDisplayAffinity(int(p.winId()), 0)
    turn(0.3)
    seen = picture(f"seen{int(click)}")
    print(f"마우스로 {'눌림' if click else '안 눌림'}: 스타일 {u.GetWindowLongW(int(p.winId()), -20) & 0xFFFFFFFF:#x}, 녹화에서 빼기 {a.value:#x}, "
          f"색 {hidden}개 → {seen}개, 글쇠 {p.key}", flush=True)
