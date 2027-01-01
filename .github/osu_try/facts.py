"""윈도우에서 두 가지를 확인한다 (잠깐 쓰는 것).
1. 다른 스레드가 ffmpeg 를 켜는 사이에 QProcess 로 다른 것을 켜면, ffmpeg 가 끝나도 그것이 꺼질 때까지 기다리게 되는지 (Popen 으로 켜면 괜찮은지)
2. 어떤 창이 화면 녹화에서 빠지는지 (SetWindowDisplayAffinity)"""
import ctypes
import subprocess
import sys
import threading
import time
from ctypes import wintypes as w

from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import QApplication, QWidget

u = ctypes.WinDLL("user32", use_last_error=True)
u.SetWindowDisplayAffinity.argtypes = (w.HWND, w.DWORD)
u.GetWindowDisplayAffinity.argtypes = (w.HWND, ctypes.POINTER(w.DWORD))
u.GetWindowLongW.argtypes = (w.HWND, ctypes.c_int)
app = QApplication([])
print(sys.getwindowsversion(), flush=True)

real = subprocess._winapi.CreateProcess
slow = threading.local()


def create(*a):
    if getattr(slow, "on", False):
        time.sleep(1.0)                 # 백신이 들여다보느라 느린 것처럼: 그동안 물려줄 통로가 열려 있다
    return real(*a)


subprocess._winapi.CreateProcess = create
PING = ["ping", "-n", "9", "127.0.0.1"]


def race(how):
    took = []

    def probe():
        slow.on = True
        t = time.perf_counter()
        r = subprocess.run(["cmd", "/c", "echo hi"], capture_output=True, stdin=subprocess.DEVNULL)
        took.append((round(time.perf_counter() - t, 1), r.stdout))
    th = threading.Thread(target=probe)
    th.start()
    time.sleep(0.5)
    if how == "QProcess":
        p = QProcess()
        p.start(PING[0], PING[1:])
        p.waitForStarted()
    else:
        p = subprocess.Popen(PING, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    th.join()
    print(f"{how}: 1초 걸릴 일이 {took[0][0]}초", took[0][1], flush=True)
    p.kill()
    if how == "QProcess":
        p.waitForFinished()


race("QProcess")
race("Popen")

K = Qt.WindowType
for name, flags, clear in (("반투명", 0, True), ("반투명, 눌러도 통과", K.WindowTransparentForInput, True), ("그냥", 0, False),
                           ("그냥, 눌러도 통과", K.WindowTransparentForInput, False)):
    x = QWidget(None, K.Tool | K.FramelessWindowHint | K.WindowStaysOnTopHint | K.WindowDoesNotAcceptFocus | flags)
    x.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    if clear:
        x.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    x.setGeometry(100, 100, 200, 60)
    x.show()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.01)
    h, a = int(x.winId()), w.DWORD()
    ctypes.set_last_error(0)
    ok = u.SetWindowDisplayAffinity(h, 0x11)
    err = ctypes.get_last_error()
    u.GetWindowDisplayAffinity(h, ctypes.byref(a))
    print(f"창 {name}: 스타일 {u.GetWindowLongW(h, -20) & 0xFFFFFFFF:#x} 됨 {ok} 오류 {err} 지금 {a.value:#x}", flush=True)
    x.hide()
