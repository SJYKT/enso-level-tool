"""임시: 진짜 Windows 에서 다시 하기를 눌러도 게임 소리가 녹음되는지, 프로그램의 녹화 흐름 그대로.

win_audio_check.py <코드 폴더> <이름>. 소리를 내는 다른 프로그램을 ENSO 인 척 녹화한다."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback

ROOT, NAME = os.path.abspath(sys.argv[1]), sys.argv[2]
sys.path.insert(0, ROOT)
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()

import numpy as np  # noqa: E402
from PySide6.QtNetwork import QTcpSocket  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from enso_reels import controller, server, wasapi  # noqa: E402
from enso_reels.audio import decode  # noqa: E402
from enso_reels.settings import Settings  # noqa: E402
from enso_reels.store import Store  # noqa: E402

TONE = r"""
import winsound, wave, struct, math, tempfile, os, time
p = os.path.join(tempfile.gettempdir(), f"tone{os.getpid()}.wav")
f = wave.open(p, "wb"); f.setnchannels(2); f.setsampwidth(2); f.setframerate(48000)
f.writeframes(b"".join(struct.pack("<hh", *([int(9000 * math.sin(i * .1))] * 2)) for i in range(48000))); f.close()
winsound.PlaySound(p, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
print("ready", flush=True)
time.sleep(600)
"""
CHART = {"title": "시험", "diff": "hard", "bpm": 120, "stars": 5.0, "notes": 2, "length": 20.0}
app = QApplication([])


def notice(title, text, kind="notice"):
    print(f"--- {title}\n{text}", flush=True)
    text = text[:3900].replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::{kind} title={NAME} {title}::{text}", flush=True)


def wait(cond, sec=8.0):
    end = time.perf_counter() + sec
    while time.perf_counter() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.004)
    return False


class Game:
    def __init__(self, port):
        self.s = QTcpSocket()
        self.s.connectToHost("127.0.0.1", port)
        assert wait(lambda: self.s.state() == QTcpSocket.SocketState.ConnectedState)

    def say(self, e, **kw):
        self.s.write((json.dumps({"e": e, "u": time.perf_counter() * 1e6, "run": 1, **kw}) + "\n").encode())
        self.s.flush()


def heard(rec):
    a = rec.audio
    if not a.packets:
        return f"소리 없음 ({a.error})"
    top = max(float(np.abs(x).max()) for _, x in list(a.packets))
    return f"소리 {top:.2f}, 켠 뒤 {a.packets[0][0] - rec.began:.2f}초부터" + (f" ({a.error})" if a.error else "")


def saved(c):
    p = c.take.play if c.take is not None else None
    return file_sound(p) if p is not None else "저장 안 됨"


def file_sound(p):
    try:
        a = np.abs(decode(p.video_path)[:, 0])
    except RuntimeError:
        return f"파일 {p.duration:.2f}초, 소리 없음"
    on = np.flatnonzero(a > 0.05) / 48000
    gaps = np.diff(on).max() if len(on) > 1 else 0
    return (f"파일 {p.duration:.2f}초, 소리 {on[0]:.2f}~{on[-1]:.2f}초, 가장 긴 빈틈 {gaps * 1000:.0f}ms" if len(on)
            else f"파일 {p.duration:.2f}초, 무음")


def restarts(c, g):
    """치다가 다시 하기를 6번, 마지막 판은 클리어."""
    out = []
    g.say("start", chart=CHART, mods={})
    for i in range(7):
        old = c.take
        assert wait(lambda: c.recording and c.take is not old and c.take.recorder is not None)
        wait(lambda: False, 1.0)
        out.append(f"{i + 1}번째 판: {heard(c.take.recorder)}")
        if i < 6:
            g.say("end", why="restart")
            g.say("start", chart=CHART, mods={})
    g.say("clear", c=[2, 0, 0, 0, 0], acc=100.0, score=1, dp=7, max=2, live=7)
    wait(lambda: c.take.state in ("saved", "failed"), 15)
    return "\n".join([*out, f"저장: {saved(c)}"])


def from_result(c, g):
    """클리어 화면에서 바로 다시 하기: 앞 판은 저장하는 중, 새 판은 바로 녹화."""
    out = []
    for _ in range(3):
        g.say("start", chart=CHART, mods={})
        assert wait(lambda: c.recording and c.take.recorder is not None)
        wait(lambda: False, 1.2)
        g.say("clear", c=[2, 0, 0, 0, 0], acc=100.0, score=1, dp=7, max=2, live=7)
        wait(lambda: False, 0.3)
        first = c.take
        g.say("leave")
        g.say("start", chart=CHART, mods={})
        assert wait(lambda: c.recording and c.take is not first and c.take.recorder is not None)
        wait(lambda: first.state in ("saved", "failed"), 10)
        wait(lambda: False, 0.8)
        out.append(f"앞 판: {file_sound(first.play) if first.play else first.error} / 새 판: {heard(c.take.recorder)}")
        g.say("end", why="quit")
        wait(lambda: not c.recording)
        wait(lambda: False, 0.3)
    return "\n".join(out)


def burst(c, g):
    """아주 빠르게 다시 하기를 5번."""
    for _ in range(5):
        g.say("start", chart=CHART, mods={})
        wait(lambda: False, 0.04)
        g.say("end", why="restart")
    g.say("start", chart=CHART, mods={})
    wait(lambda: False, 2.0)
    text = heard(c.take.recorder)
    g.say("end", why="quit")
    wait(lambda: not c.recording)
    wait(lambda: False, 0.5)
    return text


def raw(pid):
    """소리 녹음만 40번: 앞의 것을 다른 스레드에서 끄면서 바로 새로 켠다."""
    bad, late, old = [], [], None
    for i in range(40):
        new = wasapi.LoopbackRecorder(pid)
        if old is not None:
            threading.Thread(target=lambda r=old, w=i % 5 * 0.01: (time.sleep(w), r.stop())).start()
        t = time.perf_counter()
        new.start()
        new.started.wait(5)
        late.append(time.perf_counter() - t)
        time.sleep(0.2)
        if new.error or not new.packets:
            bad.append(new.error or "조각 없음")
        old = new
    old.stop()
    return f"40번 중 실패 {len(bad)}번 {sorted(set(bad))}, 여는 데 가장 오래 {max(late) * 1000:.0f}ms"


def main():
    v = sys.getwindowsversion()
    tone = subprocess.Popen([sys.executable, "-c", TONE], stdout=subprocess.PIPE, text=True)
    tone.stdout.readline()
    time.sleep(0.5)
    win = QWidget()
    win.setGeometry(0, 0, 640, 360)
    win.show()
    d = tempfile.mkdtemp()
    s = Settings(out_dir=d, open_folder=False)
    s.encoder = {"name": "gdi-x264"}
    sv = server.BridgeServer(0)
    assert sv.listen()
    c = controller.Controller(s, sv, Store(os.path.join(d, "rec")))
    g = Game(sv._srv.serverPort())
    g.say("hello", pid=tone.pid, hwnd=str(int(win.winId())), win=[640, 360, 0], game="시험")
    assert wait(lambda: c.method is not None)
    notice("Windows", f"{v.major}.{v.minor}.{v.build}, 녹화 방법 {c.method.name}")
    for title, fn in (("다시 하기 6번", lambda: restarts(c, g)), ("클리어 화면에서 다시 하기", lambda: from_result(c, g)),
                      ("연달아 빠르게", lambda: burst(c, g)), ("소리만 40번", lambda: raw(tone.pid))):
        try:
            notice(title, fn())
        except Exception:  # noqa: BLE001
            notice(title, traceback.format_exc() + "\n".join(c.log_lines[-12:]), "warning")
    notice("기록", "\n".join(x for x in c.log_lines if "녹화 시작" not in x and "판 끝" not in x)[-3500:])
    c.shutdown()
    tone.kill()


if __name__ == "__main__":
    main()
