"""임시: 진짜 Windows 에서 프로세스 녹음이 언제 실패하는지 (GitHub Actions 전용, 끝나면 지운다)."""
import collections
import ctypes as C
import os
import subprocess
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from enso_reels import wasapi as w  # noqa: E402

TONE = r"""
import winsound, wave, struct, math, tempfile, os, time
p = os.path.join(tempfile.gettempdir(), f"tone{os.getpid()}.wav")
f = wave.open(p, "wb"); f.setnchannels(2); f.setsampwidth(2); f.setframerate(48000)
f.writeframes(b"".join(struct.pack("<hh", *([int(9000 * math.sin(i * .1))] * 2)) for i in range(48000))); f.close()
winsound.PlaySound(p, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
print("ready", flush=True)
time.sleep(600)
"""
HOLD = r"""
import sys, time
sys.path.insert(0, sys.argv[2])
from enso_reels import wasapi as w
r = w.LoopbackRecorder(int(sys.argv[1])); r.start(); r.started.wait(5); time.sleep(.3)
print("hold", len(r.packets), repr(r.error), flush=True)
time.sleep(float(sys.argv[3])); r.stop()
"""
FLAGS = w.STREAM_LOOPBACK | w.STREAM_AUTOCONVERT
tries = []                  # (이름, hr) : _open 이 해 본 것 전부


def spy(self):
    err = None
    for is_float in (True, False):
        client = w._process_client(self.pid)
        hr = init(client, is_float)
        tries.append(hr & 0xFFFFFFFF)
        if hr >= 0:
            return client, is_float
        err = hr
        w._release(client)
    w._check(err, "Initialize")


def init(client, is_float=True):
    fmt = w._format(is_float)
    return w._call(client, 3, 0, FLAGS, 2000000, 0, C.byref(fmt), None,
                   types=(C.c_int, C.c_uint32, C.c_longlong, C.c_longlong, C.c_void_p, C.c_void_p))


w.LoopbackRecorder._open = spy


def notice(title, text, kind="notice"):
    print(f"--- {title}\n{text}", flush=True)
    text = text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::{kind} title={title}::{text}", flush=True)


def count(xs):
    return dict(collections.Counter(xs).most_common())


def rec(pid):
    r = w.LoopbackRecorder(pid)
    r.start()
    return r


def loud(r):
    return max((float(abs(a).max()) for _, a in r.packets), default=0.0)


def one(r):
    return r.error or f"ok"


def sequential(pid, n, gap):
    out = []
    for _ in range(n):
        r = rec(pid)
        r.started.wait(5)
        time.sleep(0.12)
        r.stop()
        out.append(one(r) + (" 무음" if not loud(r) else ""))
        time.sleep(gap)
    return count(out)


def overlap(pid, other, n):
    """앞의 것이 켜져 있는 채로 하나 더."""
    out = []
    for _ in range(n):
        a = rec(pid)
        a.started.wait(5)
        time.sleep(0.2)
        k = len(tries)
        b = rec(other)
        b.started.wait(5)
        time.sleep(0.25)
        n0 = len(a.packets)
        time.sleep(0.1)
        b.stop()
        a.stop()
        out.append(f"{one(a)}|{one(b)} {[hex(x) for x in tries[k:]]} b소리={loud(b) > 0} a계속={len(a.packets) > n0}")
    return count(out)


def race(pid, wait, n):
    """프로그램이 하던 그대로: 앞의 것은 다른 스레드에서 끄고, 바로 새로 켠다."""
    out, after = [], []
    for _ in range(n):
        a = rec(pid)
        a.started.wait(5)
        time.sleep(0.25)
        k = len(tries)
        t = threading.Thread(target=lambda: (time.sleep(wait), a.stop()))
        t.start()
        b = rec(pid)
        b.started.wait(5)
        t.join()
        time.sleep(0.12)
        b.stop()
        out.append(f"{one(b)} {[hex(x) for x in tries[k:]]}")
        if b.error:                     # 실패한 뒤 얼마나 있어야 다시 되는지
            t0 = time.perf_counter()
            for i in range(60):
                c = rec(pid)
                c.started.wait(5)
                ok = not c.error
                c.stop()
                if ok:
                    break
                time.sleep(0.05)
            after.append(f"{i + 1}번째 {time.perf_counter() - t0:.2f}초" if ok else "끝까지 안 됨")
    return f"{count(out)} 다시: {count(after)}"


def raw_overlap(pid):
    """하나씩: 만들기만 / 초기화까지 / 켜기까지 한 상태에서 두 번째를 초기화하면."""
    out = []
    for stage in ("activate", "init", "start", "stopped"):
        a = w._process_client(pid)
        if stage != "activate":
            h = init(a)
            if stage in ("start", "stopped") and h >= 0:
                w._call(a, 10)
                time.sleep(0.1)
            if stage == "stopped":
                w._call(a, 11)
        b = w._process_client(pid)
        hb = [hex(init(b) & 0xFFFFFFFF)]
        hb.append(hex(init(b) & 0xFFFFFFFF))        # 같은 것에 한 번 더
        w._release(b)
        w._release(a)
        c = w._process_client(pid)
        hc = hex(init(c) & 0xFFFFFFFF)
        w._release(c)
        out.append(f"{stage}: 두 번째 {hb} / 다 놓은 뒤 {hc}")
    return "\n".join(out)


def spoiled(pid):
    """켤 때 준 값(params)을 초기화 전에 망가뜨리면: Windows 가 복사하지 않고 주소만 들고 있는지."""
    out = []
    real = w.LoopbackParams
    for what in ("그대로", "pid=0", "쓰레기"):
        kept = []

        def make(*a):
            kept.append(real(*a))
            return kept[-1]
        w.LoopbackParams = make
        C_addr = C.addressof
        try:
            c = w._process_client(pid)
        finally:
            w.LoopbackParams = real
        x = kept[-1]
        if what == "pid=0":
            x.pid = 0
        elif what == "쓰레기":
            C.memset(C_addr(x), 0xCC, C.sizeof(x))
        out.append(f"{what}: {hex(init(c) & 0xFFFFFFFF)}")
        w._release(c)
    return "\n".join(out)


def restless(root):
    """소리를 짧게 틀었다 껐다 하는 프로그램을 차례로 녹음."""
    p = subprocess.Popen([sys.executable, "-c", TONE.replace("time.sleep(600)", """
for i in range(400):
    winsound.PlaySound(None, 0); time.sleep(.02)
    winsound.PlaySound(p, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP); time.sleep(.03)
""")], stdout=subprocess.PIPE, text=True)
    p.stdout.readline()
    k = len(tries)
    a = race(p.pid, 0, 10)
    p.kill()
    return f"{a} {count(hex(x) for x in tries[k:])}"


def device_change(pid):
    """소리 장치가 꺼졌다 켜지는 동안."""
    ps = "$d = Get-PnpDevice -Class AudioEndpoint -Status OK; $m = Get-PnpDevice -Class MEDIA -Status OK; " \
         "1..3 | % { $m | Disable-PnpDevice -Confirm:$false; Start-Sleep -Milliseconds 700; " \
         "$m | Enable-PnpDevice -Confirm:$false; Start-Sleep -Milliseconds 1200 }"
    p = subprocess.Popen(["powershell", "-NoProfile", "-Command", ps], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    k, out, t0 = len(tries), [], time.perf_counter()
    long = rec(pid)
    while p.poll() is None and time.perf_counter() - t0 < 25:
        r = rec(pid)
        r.started.wait(5)
        time.sleep(0.05)
        r.stop()
        out.append(one(r))
    n = len(long.packets)
    time.sleep(0.5)
    more = len(long.packets) - n
    long.stop()
    return f"{count(out)} {count(hex(x) for x in tries[k:])} 계속 켜 둔 것: {one(long)} 끝에도 조각 {more}개 " \
           f"{p.stdout.read().decode('utf-8', 'replace')[-300:]}"


def many(pid, n):
    k = len(tries)
    rs = [rec(pid) for _ in range(n)]
    for r in rs:
        r.started.wait(8)
    time.sleep(0.2)
    for r in rs:
        r.stop()
    return f"{count(one(r) for r in rs)} {count(hex(x) for x in tries[k:])}"


def main():
    C.WinDLL("ole32.dll").CoInitializeEx(None, 0)
    v = sys.getwindowsversion()
    tone = [subprocess.Popen([sys.executable, "-c", TONE], stdout=subprocess.PIPE, text=True) for _ in range(2)]
    for p in tone:
        p.stdout.readline()
    time.sleep(1)
    pid, pid2 = tone[0].pid, tone[1].pid
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def outside():
        """다른 프로그램(Discord 방송 등)이 같은 게임 소리를 녹음하고 있을 때."""
        h = subprocess.Popen([sys.executable, "-c", HOLD, str(pid), root, "3"], stdout=subprocess.PIPE, text=True)
        first = h.stdout.readline().strip()
        k = len(tries)
        s = sequential(pid, 5, 0)
        h.wait()
        return f"{first} / 여기서: {s} {count(hex(x) for x in tries[k:])}"

    steps = [
        ("하나씩 차례로", lambda: f"간격 0: {sequential(pid, 25, 0)}\n간격 0.2: {sequential(pid, 8, 0.2)}"),
        ("겹쳐서 (같은 프로그램)", lambda: overlap(pid, pid, 8)),
        ("겹쳐서 (다른 프로그램)", lambda: overlap(pid, pid2, 6)),
        ("단계별로 겹치기", lambda: raw_overlap(pid)),
        ("다시 하기처럼", lambda: "\n".join(f"{int(x * 1000)}ms: {race(pid, x, 8)}" for x in (0, .01, .03, .1))),
        ("한꺼번에 6개", lambda: many(pid, 6)),
        ("다른 프로그램이 녹음 중", outside),
        ("없는 pid", lambda: sequential(999999, 3, 0)),
        ("켤 때 준 값 망가뜨리기", lambda: spoiled(pid)),
        ("껐다 켰다 하는 소리", lambda: restless(root)),
        ("소리 장치 껐다 켜기", lambda: device_change(pid)),
    ]
    first = rec(pid)
    first.started.wait(5)
    time.sleep(0.5)
    first.stop()
    print("::group::x\n::endgroup::")
    notice("Windows", f"{v.major}.{v.minor}.{v.build} 소리 장치 {C.WinDLL('winmm').waveOutGetNumDevs()}개, 첫 녹음 {one(first)} 가장 큰 소리 {loud(first):.3f}")
    half = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    for title, fn in (steps[:6], steps[6:])[half]:
        t0 = time.perf_counter()
        try:
            text = str(fn())
        except Exception:  # noqa: BLE001
            text = traceback.format_exc()
        notice(title, f"{text}\n({time.perf_counter() - t0:.1f}초)")
    for p in tone:
        p.kill()


if __name__ == "__main__":
    main()
