"""진짜 Windows 에서 진짜 osu! lazer 와 같이 돌려 본다 (잠깐 쓰는 것). win_osu.py osu!.exe tosu.exe"""
import base64
import ctypes
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import wave
import zipfile
from ctypes import wintypes as w

import numpy as np
from PIL import Image, ImageDraw, ImageGrab

OSU, TOSU = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
HERE, OUT = os.path.dirname(os.path.abspath(__file__)), os.environ["LZ_OUT"]
DATA = os.path.join(os.environ["APPDATA"], "osu")
MODE = os.environ.get("LZ_MODE", "")              # 빈 글자면 osu! 의 기본(전체 화면)
RENDERER = os.environ.get("LZ_RENDERER", "")
u = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32")
u.GetForegroundWindow.restype = w.HWND
u.GetWindowThreadProcessId.argtypes = (w.HWND, ctypes.POINTER(w.DWORD))
u.IsIconic.argtypes = u.IsWindowVisible.argtypes = (w.HWND,)
u.GetWindowRect.argtypes = (w.HWND, ctypes.POINTER(w.RECT))
u.GetWindowLongW.argtypes = (w.HWND, ctypes.c_int)
T0 = time.perf_counter()
bad = []


def say(*a):
    print(f"[{time.perf_counter() - T0:6.1f}]", *a, flush=True)


def check(name, ok, *more):
    say("OK " if ok else "BAD", name, *more)
    if not ok:
        bad.append(name)


# ------------------------------------------------------------ 키보드와 마우스
class KI(ctypes.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]


class MI(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]


class U(ctypes.Union):
    _fields_ = [("ki", KI), ("mi", MI)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", U)]


VK = {"enter": 0x0D, "esc": 0x1B, "space": 0x20, "f7": 0x76, "shift": 0x10, "down": 0x28, **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz"}}


def key(name, down=None):
    for up in ([False, True] if down is None else [not down]):
        scan = u.MapVirtualKeyW(VK[name], 0)
        i = INPUT(1, U(ki=KI(0, scan, 8 | (2 if up else 0) | (1 if name == "down" else 0), 0, 0)))
        u.SendInput(1, ctypes.byref(i), ctypes.sizeof(INPUT))
        if down is None and not up:
            time.sleep(0.04)


def mouse(x, y, click=False):
    sw, sh = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    i = INPUT(0, U(mi=MI(round(x * 65535 / (sw - 1)), round(y * 65535 / (sh - 1)), 0, 0x8001, 0, 0)))
    u.SendInput(1, ctypes.byref(i), ctypes.sizeof(INPUT))
    if click:
        time.sleep(0.15)
        for f in (2, 4):
            i = INPUT(0, U(mi=MI(0, 0, 0, f, 0, 0)))
            u.SendInput(1, ctypes.byref(i), ctypes.sizeof(INPUT))
            time.sleep(0.05)


def shot(name, wide=480):
    """화면 사진. 기록에도 작게 남긴다 (### 이름 번호 base64)."""
    try:
        im = ImageGrab.grab(include_layered_windows=True, all_screens=True).convert("RGB")
    except OSError as e:
        say("화면 사진 실패", e)
        return
    im.save(os.path.join(OUT, name + ".jpg"), quality=90)
    small(im, name, wide)


def small(im, name, wide):
    b = io.BytesIO()
    im.resize((wide, round(im.height * wide / im.width)), Image.LANCZOS).save(b, "JPEG", quality=50)
    text = base64.b64encode(b.getvalue()).decode()
    for i in range(0, len(text), 4000):
        print(f"### {name} {i // 4000:03} {text[i:i + 4000]}", flush=True)


def front():
    h, pid = u.GetForegroundWindow(), w.DWORD()
    u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    return h, pid.value


# ------------------------------------------------------------ osu!
NOTES = [3000 + 500 * i for i in range(22)]


def make_map(path):
    rate, secs = 44100, 20
    t = np.arange(rate * secs) / rate
    a = 0.1 * np.sin(2 * np.pi * 220 * t)
    for ms in NOTES:
        s, n = int(ms / 1000 * rate), int(0.05 * rate)
        a[s:s + n] += 0.5 * np.sin(2 * np.pi * (700 + ms % 700) * t[:n]) * np.exp(-t[:n] * 60)
    wav = os.path.join(OUT, "a.wav")
    with wave.open(wav, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes((np.clip(a, -1, 1) * 32000).astype("<i2").tobytes())
    im = Image.new("RGB", (1280, 720), (40, 60, 120))
    d = ImageDraw.Draw(im)
    for i in range(0, 1280, 80):
        d.rectangle([i, 0, i + 40, 720], fill=(60, 110, 160))
    im.save(os.path.join(OUT, "bg.jpg"), quality=88)
    objs = "\n".join(f"256,192,{ms},1,0,0:0:0:0:" for ms in NOTES)
    text = f"""osu file format v14

[General]
AudioFilename: audio.wav
AudioLeadIn: 0
PreviewTime: 3000
Countdown: 0
SampleSet: Normal
StackLeniency: 0
Mode: 0

[Metadata]
Title:Reels Test
TitleUnicode:릴스 시험
Artist:Nobody
ArtistUnicode:아무개
Creator:tester
Version:Windows
Source:
Tags:test
BeatmapID:0
BeatmapSetID:-1

[Difficulty]
HPDrainRate:0
CircleSize:2
OverallDifficulty:0
ApproachRate:5
SliderMultiplier:1.4
SliderTickRate:1

[Events]
0,0,"bg.jpg",0,0

[TimingPoints]
0,500,4,1,0,70,1,0

[HitObjects]
{objs}
"""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Nobody - Reels Test (tester) [Windows].osu", text)
        z.write(wav, "audio.wav")
        z.write(os.path.join(OUT, "bg.jpg"), "bg.jpg")


def osu_log():
    d = os.path.join(DATA, "logs")
    try:
        names = [n for n in os.listdir(d) if n.endswith(".runtime.log")]
    except OSError:
        return ""
    return os.path.join(d, max(names)) if names else ""


def osu_text():
    try:
        with open(osu_log(), encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def screen_line():
    return ([x for x in osu_text().splitlines() if "OsuScreenStack" in x] or [""])[-1]


def until(cond, seconds, step=0.1):
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        if (got := cond()):
            return got
        time.sleep(step)
    return None


# ------------------------------------------------------------ 우리 프로그램이 적는 것
rows, now = [], {"zero": None, "live": 0.0, "state": ""}


def listen():
    path = os.path.join(OUT, "app.jsonl")
    while not os.path.exists(path):
        time.sleep(0.1)
    with open(path, encoding="utf-8") as f:
        rest = ""
        while True:
            rest += f.read()
            *whole, rest = rest.split("\n")
            for line in whole:
                r = json.loads(line)
                rows.append(r)
                if r["src"] == "state":
                    d = r["d"]
                    live, st = d["beatmap"]["time"]["live"] / 1000, d["state"]["name"]
                    now.update(live=live, state=st)
                    if st == "play" and live > 0:
                        z = r["t"] - live
                        now["zero"] = z if now["zero"] is None or abs(z - now["zero"]) > 0.3 else min(z, now["zero"])
                    elif st != "play":
                        now["zero"] = None
            time.sleep(0.01)


def do(code, wait=0.4):
    p = os.path.join(OUT, "cmd")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        f.write(code)
    os.replace(p + ".tmp", p)
    until(lambda: not os.path.exists(p), 10)
    time.sleep(wait)


def ask(expr):
    do(f"put('answer', {expr})")
    return next((r["d"] for r in reversed(rows) if r["src"] == "answer"), None)


def said(text, since=0):
    return next((r for r in rows[since:] if r["src"] == "log" and text in r["d"]), None)


def news(e, since=0):
    return next((r["d"] for r in rows[since:] if r["src"] == "msg" and r["d"]["e"] == e), None)


def play(miss=(10,)):
    """노래 고르는 화면에서 한 판."""
    n0 = len(rows)
    key("enter")
    if not until(lambda: now["state"] == "play" and now["zero"], 30, 0.02):
        say("판이 안 시작됨", now, screen_line())
        return n0
    time.sleep(0.5)
    sw, sh = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    mouse(sw / 2, sh / 2)
    for i, ms in enumerate(NOTES):
        while time.perf_counter() < (now["zero"] or 0) + ms / 1000 - 0.005:
            time.sleep(0.001)
        if i not in miss:
            key("zx"[i % 2])
    return n0


def prepare():
    """osu! 의 첫 설정을 건너뛰게 적고, 맵 파일을 만든다."""
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "game.ini"), "w") as f:
        f.write("ShowFirstRunSetup = False\nMenuVoice = False\nMenuMusic = False\nVersion = 2026.1231.0-lazer\nReleaseStream = Lazer\n")
    with open(os.path.join(DATA, "framework.ini"), "w") as f:
        f.write((f"WindowMode = {MODE}\n" if MODE else "") + (f"Renderer = {RENDERER}\n" if RENDERER else "") + "VolumeUniversal = 0.6\nFrameSync = VSync\n")
    with open(os.path.join(DATA, "input.json"), "w") as f:
        json.dump({"InputHandlers": [{"$type": "osu.Framework.Input.Handlers.Mouse.MouseHandler, osu.Framework",
                                      "UseRelativeMode": False, "Sensitivity": 1.0, "Enabled": True}]}, f)
    osz = os.path.join(OUT, "test.osz")
    make_map(osz)
    return osz


def start_osu(osz):
    game = subprocess.Popen([OSU, osz], cwd=os.path.dirname(OSU), env={**os.environ, "OSU_EXTERNAL_UPDATE_PROVIDER": "1"})
    # 그래픽카드가 없어서 osu! 가 높은 우선순위로 CPU 를 다 써 버린다. 보통 PC 처럼 반은 남겨 둔다
    k32.SetProcessAffinityMask(w.HANDLE(int(game._handle)), ctypes.c_size_t((1 << max(1, os.cpu_count() // 2)) - 1))
    return game


def to_songs():
    """메인 메뉴에서 노래 고르는 화면으로."""
    sw, sh = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    for i in range(15):                             # 처음에는 로그인 창이 떠서 글쇠를 가져간다: 빈 곳을 누르면 닫힌다
        if "SoloSongSelect" in screen_line():
            break
        mouse(sw * 0.15, sh * 0.85, True)
        time.sleep(0.5)
        key("p")
        time.sleep(1.5)
        if i in (3, 8):
            shot(f"menu{i}")
    check("노래 고르는 화면", "SoloSongSelect" in screen_line(), screen_line())
    time.sleep(3)
    shot("songs")


def main():
    osz = prepare()
    threading.Thread(target=listen, daemon=True).start()
    env = {**os.environ, "ENSO_REELS_TOSU": TOSU, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    app = subprocess.Popen([sys.executable, os.path.join(HERE, "win_app.py"), "--tray"], env=env,
                           stdout=open(os.path.join(OUT, "app.out"), "wb"), stderr=subprocess.STDOUT)
    game = start_osu(osz)
    say("osu!", game.pid, "프로그램", app.pid, "CPU", os.cpu_count())
    check("메인 메뉴", until(lambda: "entered MainMenu" in osu_text(), 150, 1), screen_line())
    check("osu! 와 연결", until(lambda: said("osu! 연결됨"), 30), [r["d"] for r in rows if r["src"] == "log"])
    check("tosu 가 읽음", until(lambda: any(r["src"] == "state" for r in rows), 60), ask("osu.tosu.log[-12:]"))
    say("창", ask("osu.hello"), "앞", front(), "osu", game.pid)
    time.sleep(3)
    shot("menu")
    to_songs()
    if bad:
        return
    say("녹화 방법", [r["d"] for r in rows if r["src"] == "log"][-6:])

    n0 = play()
    check("클리어", until(lambda: news("clear", n0), 25), screen_line())
    c = news("clear", n0) or {}
    say({k: v for k, v in c.items() if k not in ("hits", "chart")}, c.get("chart"))
    for h in c.get("hits", []):
        say("   ", h)
    time.sleep(1.0)
    do("import ctypes; ctypes.windll.user32.SetWindowDisplayAffinity(int(popup.winId()), 0)")       # 사진에는 나오게
    shot("result", 800)
    if bad:
        return
    about = ask("[popup.isVisible(), popup.key, popup.state, popup.text, popup.geometry().getRect(), int(popup.winId()), popup.devicePixelRatio()]")
    check("작은 창이 보임", about and about[0], about)
    check("글쇠 F7", about and about[1] == "F7")
    h = about[5]
    r = w.RECT()
    u.GetWindowRect(h, ctypes.byref(r))
    say("작은 창 자리", r.left, r.top, r.right, r.bottom, "스타일", hex(u.GetWindowLongW(h, -20) & 0xFFFFFFFF), "앞", front())
    check("osu! 가 그대로 앞에 있음", front()[1] == game.pid and not u.IsIconic(front()[0]), front())
    check("녹화 저장", until(lambda: said("저장:", n0), 30), [r["d"] for r in rows[n0:] if r["src"] == "log"])
    n1, t1 = len(rows), time.perf_counter()
    key("f7")
    check("F7 로 만들기 시작", until(lambda: news("make", n1), 15))
    say("F7 부터", next((round(r["t"] - t1, 3) for r in rows[n1:] if r["src"] == "msg" and r["d"]["e"] == "make"), None), "초")
    time.sleep(1.5)
    shot("making")
    check("만드는 동안에도 osu! 가 앞", front()[1] == game.pid and not u.IsIconic(front()[0]), front())
    check("릴스 완성", until(lambda: said("릴스 완성", n1) or said("실패", n1), 150), [r["d"] for r in rows[n1:] if r["src"] == "log"])
    shot("made")
    say(ask("[popup.isVisible(), popup.key, popup.state, popup.text]"))

    key("esc")
    time.sleep(3)
    shot("after")
    n0 = play(miss=())
    check("두 번째 클리어", until(lambda: news("clear", n0), 25), screen_line())
    time.sleep(1.5)
    about = ask("[popup.isVisible(), popup.key, popup.geometry().getRect(), int(popup.winId())]")
    say("두 번째 작은 창", about)
    do("import ctypes; ctypes.windll.user32.SetWindowDisplayAffinity(int(popup.winId()), 0)")
    u.GetWindowRect(about[3], ctypes.byref(r))
    check("녹화 저장 2", until(lambda: said("저장:", n0), 30))
    n1 = len(rows)
    mouse((r.left + r.right) / 2, (r.top + r.bottom) / 2, True)
    check("마우스로 누르기", until(lambda: news("make", n1), 5))
    time.sleep(1)
    shot("clicked")
    check("눌러도 osu! 가 앞", front()[1] == game.pid and not u.IsIconic(front()[0]), front())
    until(lambda: said("릴스 완성", n1) or said("실패", n1), 150)

    key("esc")
    time.sleep(3)
    n0 = len(rows)
    key("enter")
    until(lambda: now["state"] == "play" and now["live"] > 1, 40, 0.02)
    p0 = osu_text().count("stopped via call to StopGameplayClock")
    for _ in range(5):
        key("esc")
        if until(lambda: osu_text().count("stopped via call to StopGameplayClock") > p0, 2):
            break
    time.sleep(1.5)
    shot("pause")
    for _ in range(3):
        key("down")
        time.sleep(0.15)
    key("enter")
    check("그만두면 지워짐", until(lambda: said("녹화 지움", n0), 8), [r["d"] for r in rows[n0:] if r["src"] == "log"])
    left = ask("[x.id for x in ctl.store.all()]")
    check("남은 녹화 두 개", left and len(left) == 2, left)
    say("한 상태", ask("[ctl.status('osu'), osu.tosu.live, osu.tosu.missing]"))

    tosu = [x for x in subprocess.run(["tasklist", "/fi", "imagename eq tosu.exe", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout.splitlines() if "tosu" in x]
    say("tosu", tosu)
    subprocess.run(["taskkill", "/pid", str(game.pid)], capture_output=True)
    if not until(lambda: game.poll() is not None, 20):
        game.kill()
    check("osu! 를 끄면 알아챔", until(lambda: said("osu! 연결 끊김", n0), 10))
    time.sleep(1)
    left = subprocess.run(["tasklist", "/fi", "imagename eq tosu.exe", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout
    check("tosu 도 꺼짐", "tosu.exe" not in left, left.strip())
    app.kill()


def run(main):
    try:
        main()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        shot("error")
        bad.append("오류")
    finally:
        say("로그", [r["d"] for r in rows if r["src"] in ("log", "error")])
        for p in (osu_log(), *(os.path.join(os.environ["APPDATA"], "ENSO Reels", x) for x in ("log.txt", "settings.json"))):
            if p and os.path.isfile(p):
                shutil.copy(p, OUT)
        for root, _d, files in os.walk(os.path.join(os.environ["LOCALAPPDATA"], "ENSO Reels")):
            for n in files:
                if n.endswith((".json", ".mkv", ".env", ".log", ".jpg")):
                    shutil.copy(os.path.join(root, n), os.path.join(OUT, os.path.basename(root) + "_" + n))
        for root, _d, files in os.walk(os.path.join(os.path.expanduser("~"), "Videos")):
            for i, n in enumerate(files):
                shutil.copy(os.path.join(root, n), os.path.join(OUT, f"reel{len(root)}_{i}{os.path.splitext(n)[1]}"))
        try:
            reel = max((os.path.join(r, n) for r, _d, f in os.walk(os.path.join(os.path.expanduser("~"), "Videos")) for n in f if n.endswith(".mp4")),
                       key=os.path.getmtime)
            for t in (4, 12, 20.5):
                p = os.path.join(OUT, f"reel_{t}.jpg")
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", reel, "-frames:v", "1", "-strict", "unofficial", p])
                if os.path.isfile(p):
                    im = Image.open(p).convert("RGB")
                    small(im.crop((0, im.height * 2 // 7, im.width, im.height)), f"reel{int(t)}", 360)     # 프로필은 안 남긴다
            print(subprocess.run(["ffmpeg", "-hide_banner", "-i", reel], capture_output=True, text=True, encoding="utf-8").stderr[-900:], flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        for r in rows:
            if r["src"] == "stall":
                say("멈춤", round(r["t"] - T0, 1), r["d"])
        print("안 된 것:", bad, flush=True)
        subprocess.run(["taskkill", "/f", "/im", "osu!.exe"], capture_output=True)
        os._exit(1 if bad else 0)


if __name__ == "__main__":
    run(main)
