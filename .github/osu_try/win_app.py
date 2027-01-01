"""우리 프로그램을 소스로 켜고, 오가는 소식을 전부 out/app.jsonl 에 적는다. out/cmd 에 적은 줄은 그대로 돌린다 (win ctl osu popup play)."""
import json
import os
import sys
import threading
import time
import traceback

ROOT, OUT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), os.environ["LZ_OUT"]
sys.path.insert(0, ROOT)
from enso_reels import app, controller, osu, window  # noqa: E402

out = open(os.path.join(OUT, "app.jsonl"), "w", buffering=1, encoding="utf-8")


def put(src, d):
    out.write(json.dumps({"t": time.perf_counter(), "src": src, "d": d}, ensure_ascii=False, default=str) + "\n")


old = osu.OsuSource.__init__


def init(self, *a, **k):
    old(self, *a, **k)
    self.message.connect(lambda d: put("msg", d))
    self.tosu.state.connect(lambda d: put("state", d))
    self.tosu.notes.connect(lambda n: put("notes", n))


osu.OsuSource.__init__ = init
say = controller.Controller.log
controller.Controller.log = lambda self, text: (say(self, text), put("log", text), print(text, flush=True))[0]

from PySide6.QtCore import QTimer  # noqa: E402

beat, main = [0.0], threading.get_ident()


def watch():
    """화면 스레드가 0.4초 넘게 멈추면 어디에 있었는지 적는다."""
    last = 0.0
    while True:
        time.sleep(0.1)
        gap = time.perf_counter() - beat[0]
        if beat[0] and gap > 0.4 and time.perf_counter() - last > 0.9:
            last = time.perf_counter()
            stack = traceback.format_stack(sys._current_frames()[main])
            put("stall", [round(gap, 2), *(x.strip().replace("\n", " ").replace(ROOT, "") for x in stack[-5:])])


made = window.MainWindow.__init__


def begin(self, c):
    made(self, c)
    env = {"win": self, "ctl": c, "osu": c.osu, "popup": c.osu.popup, "play": lambda i=0: c.store.all()[i], "put": put}
    cmd = os.path.join(OUT, "cmd")

    def poll():
        if os.path.exists(cmd):
            try:
                with open(cmd, encoding="utf-8") as f:
                    code = f.read()
                os.remove(cmd)
                exec(code, env)
            except Exception as e:  # noqa: BLE001
                put("error", repr(e))
    self._poll = QTimer(self)
    self._poll.setInterval(50)
    self._poll.timeout.connect(poll)
    self._poll.start()
    self._beat = QTimer(self)
    self._beat.setInterval(50)
    self._beat.timeout.connect(lambda: beat.__setitem__(0, time.perf_counter()))
    self._beat.start()
    threading.Thread(target=watch, daemon=True).start()


window.MainWindow.__init__ = begin
sys.exit(app.main(sys.argv[1:]))
