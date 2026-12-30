"""(잠깐 쓰는 검사) 올려 둔 ZIP 을 새 윈도우에서 처음부터: 폴더 고르기 → 연결 → ENSO(같은 엔진의 가짜) 켜기 → 붙는지."""
import os
import platform
import shutil
import subprocess
import sys
import time
import traceback

import psutil
from pywinauto import Desktop

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE = os.path.join(sys.argv[1], "ENSO Reels", "ENSO Reels.exe")
GODOT = sys.argv[2]
ROAM = os.environ["APPDATA"]
USER = os.path.join(ROAM, "Godot", "app_userdata", "ENSO")
LOG = os.path.join(ROAM, "ENSO Reels", "log.txt")
PCK = os.path.abspath("enso.pck")
lines = []


def say(*a):
    s = " ".join(str(x) for x in a)
    lines.append(s)
    print(s, flush=True)


def pack():
    p = os.path.abspath("proj")
    shutil.copytree(os.path.join(ROOT, "tests", "fake_game"), p)
    f = os.path.join(p, "project.godot")
    t = [x for x in open(f, encoding="utf-8").read().splitlines() if not x.startswith(("EnsoReels=", "Driver="))]
    open(f, "w", encoding="utf-8").write("\n".join(t + ['Single="*res://single.gd"', ""]))
    os.remove(os.path.join(p, "driver.gd"))
    open(os.path.join(p, "single.gd"), "w", encoding="utf-8").write(
        'extends Node\nvar _s := TCPServer.new()\n\nfunc _ready() -> void:\n\tif _s.listen(47813, "127.0.0.1") != OK:\n\t\tget_tree().quit()\n')
    open(os.path.join(p, "export_presets.cfg"), "w", encoding="utf-8").write(
        '[preset.0]\n\nname="pack"\nplatform="Windows Desktop"\nrunnable=true\nexport_filter="all_resources"\ninclude_filter=""\n'
        'exclude_filter=""\nexport_path=""\n\n[preset.0.options]\n')
    subprocess.run([GODOT, "--headless", "--path", p, "--export-pack", "pack", PCK], timeout=120, check=False)
    say("pck", os.path.getsize(PCK))


def place(folder):
    os.makedirs(folder, exist_ok=True)
    shutil.copy(GODOT, os.path.join(folder, "enso.exe"))
    shutil.copy(PCK, os.path.join(folder, "enso.pck"))


def play(folder):
    return subprocess.Popen([os.path.join(folder, "enso.exe"), "--rendering-driver", "opengl3", "--headless"], cwd=folder)


def stop():
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() in ("enso reels.exe", "enso.exe"):
            try:
                p.kill()
            except psutil.Error:
                pass
    time.sleep(1)


def fresh():
    stop()
    shutil.rmtree(os.path.dirname(LOG), ignore_errors=True)
    shutil.rmtree(USER, ignore_errors=True)


def log():
    try:
        return open(LOG, encoding="utf-8").read()
    except OSError:
        return ""


def windows():
    pids = [p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "enso reels.exe"]
    return [w for w in Desktop(backend="uia").windows() if w.process_id() in pids]


def see(w):
    out = []
    for c in w.descendants():
        kind = c.element_info.control_type
        if kind in ("Text", "Button") and c.window_text().strip():
            out.append(("[%s]" if kind == "Button" else "%s") % c.window_text().replace("\n", " "))
    return " | ".join(out)


def main_window(secs=40):
    end = time.time() + secs
    while time.time() < end:
        for w in windows():
            if any(c.window_text() == "최근에 클리어한 판" for c in w.descendants(control_type="Text")):
                return w
        time.sleep(0.5)
    raise RuntimeError("창이 안 뜸: " + str([x.window_text() for x in windows()]))


def press(w, name):
    for c in w.descendants(control_type="Button"):
        if c.window_text() == name:
            c.invoke()
            return True
    say("버튼 없음:", name, "/", see(w))
    return False


def answer(secs=15):
    """알림 창의 글을 읽고 닫는다."""
    end = time.time() + secs
    while time.time() < end:
        for w in windows():
            t = [c.window_text() for c in w.descendants(control_type="Text")]
            if t and "최근에 클리어한 판" not in t:
                say("  알림:", " ".join(t))
                w.descendants(control_type="Button")[-1].invoke()
                return
        time.sleep(0.3)
    say("  알림 없음")


def pick(folder):
    d = Desktop(backend="win32").window(title_re="ENSO 가 깔린 폴더.*")
    d.wait("ready", 20)
    d.child_window(class_name="Edit", found_index=0).set_edit_text(folder)
    d.child_window(title_re="Select Folder|폴더 선택", class_name="Button").click()


def run(name, folder, how):
    say(f"== {name}")
    fresh()
    place(folder)
    p = play(folder)                    # ENSO 를 한 번 켰다 끈 PC
    time.sleep(5)
    p.kill()
    say("  사용자 폴더:", os.path.isdir(USER))
    app = subprocess.Popen([EXE])
    w = main_window()
    say("  처음:", see(w))
    if how == "pick":
        press(w, "폴더 고르기")
        pick(folder)
    else:
        press(w, "게임에 연결하기")
    answer()
    time.sleep(1)
    say("  연결 뒤:", see(main_window()))
    try:
        say("  override.cfg:", open(os.path.join(folder, "override.cfg"), encoding="utf-8").read().split())
    except OSError as e:
        say("  override.cfg 없음", e)
    say("  넣은 파일:", [x for x in os.listdir(USER) if x.startswith("enso_reels")])
    p = play(folder)
    end = time.time() + 25
    while time.time() < end and "ENSO 연결됨" not in log():
        time.sleep(0.3)
    say("  붙음:", "ENSO 연결됨" in log(), f"{25 - (end - time.time()):.1f}초")
    time.sleep(2)
    say("  붙은 뒤:", see(main_window()))
    # 프로그램을 끄고 ENSO 만 켜면 프로그램이 저절로 켜지는지
    app.kill()
    p.kill()
    time.sleep(1.5)
    n = log().count("ENSO 연결됨")
    p = play(folder)
    end = time.time() + 40
    while time.time() < end and log().count("ENSO 연결됨") == n:
        time.sleep(0.3)
    say("  ENSO 만 켰을 때 저절로 켜져서 붙음:", log().count("ENSO 연결됨") > n, f"{40 - (end - time.time()):.1f}초")
    stop()


def main():
    say(platform.platform(), platform.version())
    pack()
    for job in ((("D 에서 폴더 고르기", r"D:\ENSO", "pick")), ("C 기본 위치", r"C:\Program Files (x86)\ENSO", "auto")):
        try:
            run(*job)
        except Exception:  # noqa: BLE001
            say("  실패:", traceback.format_exc()[-900:])
            say("  창:", [see(w)[:300] for w in windows()])
        say("  기록:", " // ".join(x[15:120] for x in log().splitlines()[:4]))
        if os.path.isdir(r"C:\Program Files (x86)\ENSO"):
            stop()
            shutil.rmtree(r"C:\Program Files (x86)\ENSO", ignore_errors=True)


try:
    main()
finally:
    t = "\n".join(lines).replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::notice title=first-run::{t}")
