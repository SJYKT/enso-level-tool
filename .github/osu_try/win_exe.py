"""만들어진 exe 를 그대로 진짜 osu! lazer 와 같이 돌려 본다 (잠깐 쓰는 것). win_exe.py osu!.exe "ENSO Reels.exe" ffmpeg폴더
LZ_LATE=1 이면 osu! 가 켜진 뒤에 우리 프로그램을 켜고, F7 은 다른 프로그램(여기)이 먼저 차지해 둔다.
LZ_QUICK=1 이면 첫 판은 건너뛰고 osu! 를 껐다 켜는 것만 본다."""
import ctypes
import glob
import json
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes as w

import win_osu as t
from win_osu import check, key, mouse, say, shot, u, until

EXE, FFMPEG = os.path.abspath(sys.argv[2]), os.path.abspath(sys.argv[3])
LOG = os.path.join(os.environ["APPDATA"], "ENSO Reels", "log.txt")
LATE, QUICK = bool(os.environ.get("LZ_LATE")), bool(os.environ.get("LZ_QUICK"))
FIRST = dict(os.environ)                            # osu! 는 늘 원래 사용자 폴더로 켠다
ENUM = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
u.EnumWindows.argtypes = (ENUM, w.LPARAM)
u.GetWindowDisplayAffinity.argtypes = (w.HWND, ctypes.POINTER(w.DWORD))


def log():
    try:
        with open(LOG, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def windows(pid):
    """그 프로그램의 보이는 창들: (창, 자리, 글자, 화면 사진에서 빠지는지)."""
    out = []

    def one(h, _):
        p = w.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u.IsWindowVisible(h):
            r, a = w.RECT(), w.DWORD()
            u.GetWindowRect(h, ctypes.byref(r))
            u.GetWindowDisplayAffinity(h, ctypes.byref(a))
            out.append((h, (r.left, r.top, r.right, r.bottom), hex(u.GetWindowLongW(h, -20) & 0xFFFFFFFF), a.value))
        return True
    u.EnumWindows(ENUM(one), 0)
    return out


def tosu():
    r = subprocess.run(["tasklist", "/fi", "imagename eq tosu.exe", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout
    return [x for x in r.splitlines() if "tosu.exe" in x]


def play():
    """노래 고르는 화면에서 한 판 (박자에 맞춰 누르기만 한다)."""
    a, b = t.osu_text().count("entered SoloPlayer"), t.osu_text().count("entered SoloResultsScreen")
    key("enter")
    until(lambda: t.osu_text().count("entered SoloPlayer") > a, 40, 0.05)
    t0 = time.perf_counter()
    mouse(u.GetSystemMetrics(0) / 2, u.GetSystemMetrics(1) / 2)
    i = 0
    while time.perf_counter() < t0 + 60 and t.osu_text().count("entered SoloResultsScreen") == b:
        while time.perf_counter() < t0 + i * 0.5:
            time.sleep(0.002)
        key("zx"[i % 2])
        i += 1
    return t.osu_text().count("entered SoloResultsScreen") > b


def again(osz):
    """osu! 를 다시 켠다: 새 기록 파일이 생길 때까지 기다린다."""
    before, mine = t.osu_log(), dict(os.environ)
    os.environ.update(FIRST)
    game = t.start_osu(osz)
    os.environ.update(mine)
    until(lambda: t.osu_log() != before, 60, 0.05)
    return game


def saved():
    """마지막 녹화: (폴더, 적힌 것)."""
    folder = max(glob.glob(os.path.join(os.environ["LOCALAPPDATA"], "ENSO Reels", "recordings", "*", "play.json")))
    with open(folder, encoding="utf-8") as f:
        return os.path.dirname(folder), json.load(f)


def no_box(r, o):
    """녹화의 끝(결과 화면)에서 작은 창이 있던 자리에 검은 상자가 없는지."""
    pic = os.path.join(t.OUT, "end.png")
    subprocess.run([os.path.join(FFMPEG, "ffmpeg"), "-v", "error", "-y", "-sseof", "-0.4", "-i", os.path.join(saved()[0], "play.mkv"),
                    "-frames:v", "1", "-update", "1", pic], check=True)
    im = t.Image.open(pic).convert("RGB")
    k = im.width / (o[2] - o[0])
    box = [round(v * k) for v in (r[0] - o[0], r[1] - o[1], r[2] - o[0], r[3] - o[1])]
    a = t.np.asarray(im.crop(box)).max(2)
    check("녹화 끝에 검은 상자가 없음", (a < 8).mean() < 0.3, box, im.size, round(float((a < 8).mean()), 2), round(float(a.mean()), 1))
    t.small(im, "end", 480)


def look():
    """새 배치가 나왔는지. 프로필 부분은 받아졌는지만 보고 사진은 안 남긴다."""
    folder, p = saved()
    files = sorted(os.listdir(folder))
    check("osu! 사이트에서 프로필을 받음", p["player"].get("from") == "web", sorted(p["player"]))
    check("프로필 사진도", {os.path.splitext(f)[0] for f in files} >= {"avatar", "banner"}, files)
    check("못 받은 것 없음", "누리집에서 못 받음" not in log())
    say("맵", {k: p["chart"].get(k) for k in ("id", "set", "stats", "osu_file")}, "배경", p["back"])
    reel = max(glob.glob(os.path.join(os.environ["USERPROFILE"], "Videos", "ENSO 릴스", "*", "릴스.mp4")), key=os.path.getmtime)
    pic = os.path.join(t.OUT, "reel.png")
    subprocess.run([os.path.join(FFMPEG, "ffmpeg"), "-v", "error", "-y", "-ss", "6", "-i", reel, "-frames:v", "1", pic], check=True)
    im = t.Image.open(pic).convert("RGB")
    a = t.np.asarray(im)
    check("프로필 카드가 그려짐", a[240:640].std() > 20, a.shape, round(float(a[240:640].std()), 1))
    t.small(im.crop((0, 660, 1080, 1700)), "reel", 480)


def first(app, game):
    """첫 판: 녹화, 작은 창, 릴스."""
    t.to_songs()
    if t.bad:
        return
    check("클리어", play(), t.screen_line())
    check("녹화됨", until(lambda: "클리어: PP" in log(), 10), log()[-700:])
    time.sleep(1.5)
    say("작은 창", windows(app.pid), "저장됨" if "저장:" in log() else "아직 녹화 중")
    until(lambda: windows(app.pid), 15)
    w1, before = windows(app.pid), windows(game.pid)
    check("노트의 숫자를 읽음", re.search(r"클리어: PP \d+, 판정 [1-9]", log()))
    check("작은 창이 보임", len(w1) == 1, w1)
    r, o = w1[0][1], before[0][1]
    high = (o[3] - o[1]) / 1080
    check("작은 창의 자리", abs(o[2] - 30 * high - r[2]) < 3 and abs(o[3] - 120 * high - r[3]) < 3 and abs((r[3] - r[1]) - 62 * high) < 3, r, o)
    check("녹화와 사진에서는 빠짐", w1 and w1[0][3] == 0x11)
    check("osu! 가 그대로 앞에 있음", t.front()[1] == game.pid, t.front())
    shot("result", 480)
    check("저장", until(lambda: "저장:" in log(), 40), log()[-400:])
    no_box(r, o)
    if LATE:
        key("shift", True)
        time.sleep(0.05)
    key("f7")
    if LATE:
        key("shift", False)
    check("릴스 완성", until(lambda: "릴스 완성" in log(), 150), log()[-500:])
    look()
    check("작은 창이 그대로", len(windows(app.pid)) == 1, windows(app.pid))
    check("osu! 창도 그대로", windows(game.pid) == before, before, windows(game.pid))


def restart(app, game, osz):
    """osu! 를 끄고 다시 켠다: 알아채고, 다시 연결되고, 또 녹화한다."""
    plays = log().count("클리어: PP")
    subprocess.run(["taskkill", "/pid", str(game.pid)], capture_output=True)
    if not until(lambda: game.poll() is not None, 20):
        game.kill()
    check("osu! 를 끄면 알아챔", until(lambda: "osu! 연결 끊김" in log(), 10))
    check("tosu 도 꺼짐", until(lambda: not tosu(), 5), tosu())
    check("프로그램은 그대로 켜져 있음", app.poll() is None)

    game = again(osz)                                # 다시 켜자마자 꺼졌다가 또 켜진다 (업데이트할 때처럼)
    check("다시 연결", until(lambda: log().count("osu! 연결됨") == 2, 90, 0.02), log()[-300:])
    game.kill()
    game.wait()
    game = again(osz)
    check("또 연결", until(lambda: log().count("osu! 연결됨") == 3, 90), log()[-300:])
    time.sleep(18)
    check("tosu 는 하나", len(tosu()) == 1, tosu())
    t.to_songs()
    check("다시 켠 뒤에도 클리어", play(), t.screen_line())
    check("다시 켠 뒤에도 숫자를 읽음", until(lambda: len(re.findall(r"클리어: PP \d+, 판정 [1-9]", log())) == plays + 1, 10), log()[-400:])
    check("다시 켠 뒤에도 저장", until(lambda: log().count("저장:") == plays + 1, 40), log()[-400:])
    check("작은 창도 다시 보임", until(lambda: len(windows(app.pid)) == 1, 10), windows(app.pid))      # 녹화가 끝나고 잠깐 뒤에 보인다
    r, o = windows(app.pid)[0][1], windows(game.pid)[0][1]
    no_box(r, o)
    made = log().count("릴스 완성")
    for name in ("shift", "f7") if LATE else ("f7",):
        key(name, True)
        time.sleep(0.05)
    for name in ("f7", "shift") if LATE else ("f7",):
        key(name, False)
    check("다시 켠 뒤에도 릴스 완성", until(lambda: log().count("릴스 완성") == made + 1, 150), log()[-400:])
    game.kill()
    check("tosu 가 안 남음", until(lambda: not tosu(), 10), tosu())


def main():
    osz = t.prepare()
    if LATE:
        check("F7 을 먼저 차지함", u.RegisterHotKey(None, 99, 0x4000, 0x76))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "ENSO_REELS"))}
    user = r"C:\lz\상준 PC"                         # 한글과 빈칸이 든 사용자 폴더
    mine = {"USERPROFILE": user, "LOCALAPPDATA": user + r"\AppData\Local"}
    for d in (mine["LOCALAPPDATA"], user + r"\Videos"):
        os.makedirs(d, exist_ok=True)
    env.update(mine)
    if os.environ.get("LZ_SCALE"):                  # 윈도우의 배율
        env["QT_SCALE_FACTOR"] = os.environ["LZ_SCALE"]
    conf = os.path.join(env["APPDATA"], "ENSO Reels")       # 로그인하지 않은 osu! 라서, 전에 적어 둔 아이디(누구나 보는 예시 계정)로
    os.makedirs(conf, exist_ok=True)
    with open(os.path.join(conf, "settings.json"), "w", encoding="utf-8") as f:
        json.dump({"osu_user": {"id": 2, "name": "peppy"}, "osu_texts": [{
            "date": "2026-12-01", "text": "Day 62 of playing OSU! till\nI become a 4 digit!", "x": 540, "y": 1376, "size": 76, "outline": 0,
            "keep": True, "marks": [[0, 6, "#7be9ff"], [18, 22, "#ff8fd0"], [30, 47, "#7be9ff"]]}]}, f)
    app = None
    if not LATE:
        app = subprocess.Popen([EXE, "--tray"], env=env)
        time.sleep(6)
    game = t.start_osu(osz)
    check("메인 메뉴", until(lambda: "entered MainMenu" in t.osu_text(), 150, 1), t.screen_line())
    if LATE:
        time.sleep(5)
        app = subprocess.Popen([EXE], env=env)
    os.environ.update(mine)
    t0 = time.perf_counter()
    say("osu!", game.pid, "프로그램", app.pid, "늦게 켬" if LATE else "")
    check("osu! 와 연결", until(lambda: "osu! 연결됨" in log(), 40), log()[-600:])
    say("연결까지", round(time.perf_counter() - t0, 1), "초")
    if LATE:
        time.sleep(4)
        say("우리 창", windows(app.pid), "앞", t.front())
        shot("ours", 800)
        for h, *_ in windows(app.pid):
            u.PostMessageW(h, 0x10, 0, 0)            # 창을 닫으면 아이콘으로 들어간다
        time.sleep(2)
        check("창을 닫아도 켜져 있음", app.poll() is None, windows(app.pid))
    time.sleep(14)                                   # tosu 는 osu! 가 켜지고 조금 뒤에 읽기 시작한다
    say("tosu", tosu())
    if not QUICK:
        first(app, game)
    restart(app, game, osz)
    os.environ["PATH"] = FFMPEG + os.pathsep + os.environ["PATH"]
    print(log(), flush=True)
    app.kill()


t.run(main)
