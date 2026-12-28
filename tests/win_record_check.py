"""진짜 Windows 에서 녹화가 되는지 확인 (GitHub Actions windows 러너에서 실행, pytest 아님).

1초마다 하얗게 번쩍이고 '삑' 하는 창을 띄워 놓고 프로그램과 똑같은 방법으로 녹화한 다음,
번쩍임과 소리가 실제 시각에 맞게 들어갔는지 본다. 결과는 Actions 알림(annotation)으로 남긴다."""
import os
import sys
import tempfile
import threading
import time
import traceback

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from enso_reels import recorder  # noqa: E402
from enso_reels.audio import decode  # noqa: E402
from enso_tool import media  # noqa: E402

W, H, SECONDS, FLASH = 960, 540, 5.0, 0.1


class Flash(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setGeometry(0, 0, W, H)
        self.base = time.perf_counter()
        self.shown: list[float] = []         # 하얗게 그린 시각
        t = QTimer(self)
        t.setTimerType(Qt.TimerType.PreciseTimer)
        t.setInterval(8)
        t.timeout.connect(self.update)
        t.start()

    def paintEvent(self, _e):
        now = time.perf_counter() - self.base
        p = QPainter(self)
        on = now % 1.0 < FLASH
        p.fillRect(self.rect(), QColor("white") if on else QColor(20, 30, 60))
        p.fillRect(int(now * 400) % W, 0, 40, 40, QColor(255, 120, 0))
        if on and (not self.shown or now - self.shown[-1] > 0.5):
            self.shown.append(now)


def click_wav(path):
    t = np.arange(int(48000 * 12)) / 48000
    a = np.where(t % 1.0 < 0.08, np.sin(2 * np.pi * 1000 * t) * 0.5, 0.0)
    recorder.write_wav(path, np.repeat(a[:, None], 2, axis=1).astype(np.float32))


def onsets(level, rate, high):
    on = level > high
    idx = np.flatnonzero(on[1:] & ~on[:-1]) + 1
    return idx / rate


def frames(path):
    r = media._run([media._bin("ffmpeg"), "-v", "error", "-i", path, "-vf", "scale=32:18,format=gray,fps=60",
                    "-f", "rawvideo", "-"])
    a = np.frombuffer(r.stdout, np.uint8).reshape(-1, 32 * 18)
    return a.mean(axis=1) / 255


def notice(title, text, kind="notice"):
    print(f"--- {title}\n{text}", flush=True)
    text = text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::{kind} title={title}::{text}", flush=True)


def with_adapter(n):
    """그래픽카드가 없는 러너용: 소프트웨어 어댑터를 번호로 골라서 쓴다."""
    real = recorder.capture_args

    def args(m, t):
        head = ["-init_hw_device", f"d3d11va=dx:{n}", "-filter_hw_device", "dx"] if m.capture in ("wgc", "dda") else []
        return head + real(m, t)
    recorder.capture_args = args
    return real


def raw_log(target, name):
    m = recorder.method_by_name(name)
    r = media._run([media._bin("ffmpeg"), "-hide_banner", "-loglevel", "verbose", "-nostats",
                    *recorder.capture_args(m, target), "-t", "0.5", "-f", "null", "-"], timeout=20)
    lines = [x for x in r.stderr.decode("utf-8", "replace").splitlines() if not recorder._STAMP.match(x)]
    return "\n".join(lines)[-3500:]


def work(win, target, out):
    for n in (None, 0, 1):
        real = with_adapter(n) if n is not None else recorder.capture_args
        for name in ("wgc-x264", "dda-x264"):
            ok, why = recorder.probe_method(target, recorder.method_by_name(name))
            out.append((f"어댑터 {n} {name} {'OK' if ok else 'no'}", why if ok else raw_log(target, name)))
            if ok:
                break
        if ok:
            break
        recorder.capture_args = real
    lines = []
    ok = {}
    for m in recorder.methods():
        ok[m.name], why = recorder.probe_method(target, m)
        lines.append(f"{m.name}: {'OK' if ok[m.name] else 'no'} {why[-300:]}")
    out.append(("녹화 방법", "\n".join(lines)))
    first = next((n for n, good in ok.items() if good), None)
    if first is None:
        out.append(("결과", "되는 방법 없음"))
        return
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        wav = os.path.join(d, "click.wav")
        click_wav(wav)
        r = recorder.Recorder(target, d, recorder.method_by_name(first))
        r.start()
        time.sleep(1.2)
        import winsound
        sound_at = time.perf_counter()
        try:
            winsound.PlaySound(wav, winsound.SND_FILENAME | winsound.SND_ASYNC)
        except RuntimeError as e:
            out.append(("소리 내기", str(e)))
        time.sleep(SECONDS)
        rec = r.finish()
        winsound.PlaySound(None, 0)
        pr = media.probe(rec.path)
        text = [f"{first}: {pr.width}x{pr.height} {pr.fps}fps {rec.duration:.2f}초, 시각 {len(r.video.stamps)}개, "
                f"t0-began {rec.t0 - r.began:.3f}"]
        seen = onsets(frames(rec.path), 60, 0.6)
        want = [win.base + x - rec.t0 for x in win.shown]
        diff = [round(1000 * (s - min(want, key=lambda w: abs(w - s)))) for s in seen]
        text.append(f"번쩍임 {len(seen)}번, 어긋남(ms) {diff}")
        text.append(f"소리 조각 {len(r.audio.packets)}개, 오류 '{r.audio.error}', 소리 있음 {rec.has_audio}")
        if rec.has_audio:
            a = np.abs(decode(rec.path)[:, 0])
            level = a[:len(a) // 48 * 48].reshape(-1, 48).max(axis=1)
            beeps = onsets(level, 1000, 0.05)
            beeps = [b for i, b in enumerate(beeps) if i == 0 or b - beeps[i - 1] > 0.5]
            text.append(f"삑 {[round(b, 3) for b in beeps]}, 튼 시각 {sound_at - rec.t0:.3f}")
        out.append(("녹화 결과", "\n".join(text)))


def main():
    app = QApplication([])
    win = Flash()
    win.show()
    win.raise_()
    ratio = win.devicePixelRatioF()
    target = recorder.Target(int(win.winId()), os.getpid(), int(W * ratio), int(H * ratio))
    out = []

    def run():
        try:
            work(win, target, out)
        except Exception:  # noqa: BLE001
            out.append(("오류", traceback.format_exc()))
    t = threading.Thread(target=run, daemon=True)
    QTimer.singleShot(500, t.start)
    poll = QTimer()
    poll.setInterval(100)
    poll.timeout.connect(lambda: t.ident is not None and not t.is_alive() and app.quit())
    poll.start()
    QTimer.singleShot(240000, app.quit)
    app.exec()
    ver = sys.getwindowsversion()
    notice("Windows", f"{ver.major}.{ver.minor}.{ver.build}, 화면 {app.primaryScreen().size().toTuple()} x{ratio}")
    for title, text in out:
        notice(title, text, "error" if title == "오류" else "notice")


if __name__ == "__main__":
    main()
