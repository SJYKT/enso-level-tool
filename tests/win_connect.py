"""진짜 Windows 에서 빌드한 exe 가 처음 보는 PC 의 ENSO 와 연결되는지 (GitHub Actions 의 reels 작업).

ENSO 대신 같은 엔진(Godot)으로 만든 가짜 게임(fake_game)을 enso.exe 로 둔다. 창의 버튼은 사람처럼 화면에서 찾아 누른다.
쓰기: python tests/win_connect.py "ENSO Reels.exe" "Godot 의 exe" [전에 쓰던 "ENSO Reels.exe"]"""
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
import traceback

import psutil
from pywinauto import Desktop

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE, GODOT = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
OLD = sys.argv[3] if len(sys.argv) > 3 else ""
ROAM = os.environ["APPDATA"]
USER = os.path.join(ROAM, "Godot", "app_userdata", "ENSO")
CONF = os.path.join(ROAM, "ENSO Reels")
WORK = os.path.join(os.environ.get("RUNNER_TEMP") or os.environ["TEMP"], "win_connect")
PCK = os.path.join(WORK, "enso.pck")
HOME = "최근에 클리어한 판"          # 메인 창에만 있는 글
JOINED = "ENSO 연결됨"
lines, failed = [], []


def say(*a):
    s = " ".join(str(x) for x in a)
    lines.append(s)
    print(s, flush=True)


def check(name, ok, *more):
    say("  " + ("됨" if ok else "안 됨"), name, *more)
    if not ok:
        failed.append(name)
        raise AssertionError(name)


# ------------------------------------------------------------ 가짜 ENSO
def pack():
    """ENSO 처럼 한 PC 에 하나만 켜지고(127.0.0.1:47813) 창이 있는 게임."""
    p = os.path.join(WORK, "proj")
    shutil.copytree(os.path.join(ROOT, "tests", "fake_game"), p)
    os.remove(os.path.join(p, "driver.gd"))
    f = os.path.join(p, "project.godot")
    t = [x for x in open(f, encoding="utf-8").read().splitlines() if not x.startswith(("EnsoReels=", "Driver="))]
    with open(f, "w", encoding="utf-8") as o:       # 그래픽카드가 없는 PC 라서 ANGLE 로 그린다
        o.write("\n".join([*t, 'Single="*res://single.gd"', "", "[rendering]", "", 'renderer/rendering_method="gl_compatibility"',
                           'gl_compatibility/driver.windows="opengl3_angle"', ""]))
    with open(os.path.join(p, "single.gd"), "w", encoding="utf-8") as o:
        o.write('extends Node\nvar _s := TCPServer.new()\n\nfunc _ready() -> void:\n\tif _s.listen(47813, "127.0.0.1") != OK:\n'
                '\t\tget_tree().quit()\n')
    with open(os.path.join(p, "export_presets.cfg"), "w", encoding="utf-8") as o:
        o.write('[preset.0]\n\nname="pack"\nplatform="Windows Desktop"\nrunnable=true\nexport_filter="all_resources"\n'
                'include_filter=""\nexclude_filter=""\nexport_path=""\n\n[preset.0.options]\n')
    r = subprocess.run([GODOT, "--headless", "--path", p, "--export-pack", "pack", PCK], timeout=120, capture_output=True)
    if not os.path.isfile(PCK):
        raise RuntimeError(r.stdout.decode("utf-8", "replace")[-1500:] + r.stderr.decode("utf-8", "replace")[-1500:])


def place(folder):
    os.makedirs(folder, exist_ok=True)
    shutil.copy(GODOT, os.path.join(folder, "enso.exe"))
    shutil.copy(PCK, os.path.join(folder, "enso.pck"))


def play(folder):
    subprocess.Popen(["explorer.exe", os.path.join(folder, "enso.exe")])
    end = time.time() + 30
    while time.time() < end:
        if (p := named("enso.exe")) and window_of(p[0].pid):
            return p[0]
        time.sleep(0.3)
    raise RuntimeError("가짜 ENSO 가 안 켜짐: " + tail(os.path.join(USER, "logs", "godot.log")))


# ------------------------------------------------------------ 켜져 있는 것들
def named(name):
    return [p for p in psutil.process_iter(["name", "exe"]) if (p.info["name"] or "").lower() == name]


def stop(*names):
    for p in (x for n in names for x in named(n)):
        try:
            p.kill()
            p.wait(10)
        except psutil.Error:
            pass


def fresh():
    stop("enso reels.exe", "enso.exe")
    for d in (CONF, USER):
        shutil.rmtree(d, ignore_errors=True)


def tail(path, n=1200):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()[-n:]
    except OSError:
        return "(없음)"


def log():
    return tail(os.path.join(CONF, "log.txt"), 100000)


def until(cond, seconds):
    t = time.time()
    while time.time() - t < seconds:
        if cond():
            return f"{time.time() - t:.1f}초"
        time.sleep(0.2)
    return ""


# ------------------------------------------------------------ 창
def window_of(pid):
    return [w for w in Desktop(backend="win32").windows() if w.process_id() == pid and w.is_visible()]


def inside(w, kind):
    """창 안의 것들. 보는 사이에 창이 닫혔으면 없는 것으로 친다."""
    try:
        return [(c, c.window_text()) for c in w.descendants(control_type=kind)]
    except Exception:  # noqa: BLE001
        return []


def windows():
    pids = {p.pid for p in named("enso reels.exe")}
    try:
        return [w for w in Desktop(backend="uia").windows() if w.process_id() in pids]
    except Exception:  # noqa: BLE001
        return []


def texts(w, kind="Text"):
    return [t.replace("\n", " ") for _c, t in inside(w, kind) if t.strip()]


def main_window(seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        for w in windows():
            if HOME in texts(w):
                return w
        time.sleep(0.4)
    raise RuntimeError(f"창이 안 뜸: {[texts(w) for w in windows()]}")


def state():
    """메인 창 맨 위의 글과 버튼들."""
    w = main_window()
    t = [x for x in texts(w) if x not in ("ENSO 릴스", HOME) and not x.startswith("맵을 하나")]
    b = [x for x in texts(w, "Button") if x not in ("설정", "다른 녹화 영상으로 만들기…", "닫기", "최소화", "최대화", "Close", "Minimize",
                                                    "Maximize")]
    return (t[0] if t else ""), b


def press(name, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        for c in (c for w in windows() for c, t in inside(w, "Button") if t == name):
            try:
                c.invoke()
            except Exception:  # noqa: BLE001
                pass                # 눌러서 창이 닫히면 오류가 나기도 한다
            return
        time.sleep(0.3)
    raise RuntimeError(f"버튼 없음: {name} / {[(texts(w), texts(w, 'Button')) for w in windows()]}")


def message(seconds=15):
    """알림 창의 글. (알림 창은 메인 창 안쪽의 창으로 잡힌다)"""
    end = time.time() + seconds
    while time.time() < end:
        for w in windows():
            for d in [c for c, _t in inside(w, "Window")] if HOME in texts(w) else [w]:
                if t := texts(d):
                    return " ".join(t)
        time.sleep(0.3)
    return ""


def clipboard():
    r = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"],
                       capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", "replace")


# ------------------------------------------------------------ 해 보기
def running_enso():
    """전에 쓰던 프로그램과 ENSO 가 켜져 있는 PC: 새 것이 대신 켜지고, 켜진 ENSO 를 찾아 연결하고, 다시 켜서 붙는다."""
    game = r"D:\내 게임\리듬\ENSO" if os.path.isdir("D:\\") else r"C:\내 게임\리듬\ENSO"
    place(game)
    play(game)
    old = OLD or os.path.join(shutil.copytree(os.path.dirname(EXE), os.path.join(WORK, "old copy")), os.path.basename(EXE))
    subprocess.Popen([old])
    say("  전에 쓰던 것:", *state())
    before = {p.pid for p in named("enso reels.exe")}
    subprocess.Popen([EXE])
    took = until(lambda: (n := named("enso reels.exe")) and not before & {p.pid for p in n}, 30)
    check("새로 켠 것이 전에 켠 것을 대신함", took, took, [p.info["exe"] for p in named("enso reels.exe")])
    check("켜진 ENSO 를 찾음", until(lambda: "게임에 연결하기" in state()[1], 15), *state())
    first = named("enso.exe")[0].pid
    press("게임에 연결하기")
    t = message()
    check("다시 켤지 물음", "지금 다시 켤까요?" in t, t)
    press("다시 켜기")
    took = until(lambda: JOINED in log(), 40)
    check("ENSO 를 다시 켜서 연결됨", took and named("enso.exe")[0].pid != first, took, *state(), "/", open(
        os.path.join(game, "override.cfg"), encoding="utf-8").read().split())
    stop("enso reels.exe", "enso.exe")
    n = log().count(JOINED)
    play(game)
    took = until(lambda: log().count(JOINED) > n, 40)
    check("ENSO 만 켜도 프로그램이 켜져서 연결됨", took, took)


def busy_port():
    """늘 쓰는 통로를 다른 프로그램이 쓰는 PC. ENSO 는 꺼져 있고 기본 위치에 있다. 붙은 뒤에 막히면 이유가 나온다."""
    game = r"C:\Program Files (x86)\ENSO"
    place(game)
    with socket.create_server(("127.0.0.1", 47631)):
        subprocess.Popen([EXE])
        check("꺼져 있는 ENSO 를 찾음", "게임에 연결하기" in state()[1], *state())
        press("게임에 연결하기")
        t = message()
        check("켜면 된다고 함", "이제 ENSO 를 켜면 돼요" in t, t)
        press("확인")
        play(game)
        took = until(lambda: JOINED in log(), 40)
        conf = os.path.join(USER, "enso_reels.json")
        with open(conf, encoding="utf-8") as f:
            d = json.load(f)
        check("다른 통로로 연결됨", took and d["port"] != 47631, took, d["port"])
    # 백신처럼 중간에서 받아 버리는 것
    stop("enso.exe")
    with socket.create_server(("127.0.0.1", 0)) as wall:
        d["port"] = wall.getsockname()[1]
        with open(conf, "w", encoding="utf-8") as f:
            json.dump(d, f)
        play(game)
        took = until(lambda: "막고 있어요" in state()[0], 40)
        check("막혔다고 알려 줌", took, took, *state())
        press("기록 복사")
        time.sleep(1)
        t = clipboard()
        check("기록 복사", "waiting" in t or "online" in t, "\n" + t[:900])
    # 연결 파일을 못 읽는 것
    stop("enso.exe")
    with open(os.path.join(USER, "enso_reels_bridge.gd"), "w", encoding="utf-8") as f:
        f.write("이건 코드가 아님\n")
    play(game)
    took = until(lambda: "읽지 못했어요" in state()[0], 60)
    check("못 읽었다고 알려 줌", took, took, *state())


def main():
    say(platform.platform())
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    pack()
    for job in (running_enso, busy_port):
        say("==", job.__doc__)
        t = time.time()
        fresh()
        try:
            job()
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, AssertionError):
                failed.append(repr(e))
                say("  실패:", traceback.format_exc()[-900:])
            say("  창:", [texts(w)[:6] for w in windows()])
            say("  기록:", " // ".join(log().splitlines()[-12:])[-1500:])
            say("  godot.log:", tail(os.path.join(USER, "logs", "godot.log"), 700))
        say(f"  {time.time() - t:.0f}초")
    fresh()


try:
    main()
finally:
    t = "\n".join(lines).replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::{'error' if failed else 'notice'} title=win-connect::{t}")
sys.exit(1 if failed else 0)
