"""잠깐 쓰는 것: 진짜 윈도우와 진짜 인터넷에서 인스타에 올리는 길을 시험한다. 진짜 게시는 하지 않고, 토큰도 가짜다."""
import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
BAD = []


def say(*a):
    print(f"{time.strftime('%H:%M:%S')}", *a, flush=True)


def check(name, ok, *more):
    say("OK  " if ok else "FAIL", name, *more)
    if not ok:
        BAD.append(name)


def part(fn):
    say("=====", fn.__doc__ or fn.__name__)
    try:
        fn()
    except Exception:
        BAD.append(fn.__name__)
        traceback.print_exc()
        sys.stderr.flush()


def running(name):
    r = subprocess.run(["tasklist", "/fi", f"imagename eq {name}", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout
    return sum(name.lower() in x.lower() for x in r.splitlines())


def until(fn, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if x := fn():
            return x
        time.sleep(0.3)
    return None


def meta():
    """진짜 Meta 서버에 가짜 토큰으로 물어보기 (거절을 제대로 읽는지)"""
    from enso_reels import instagram as ig
    fake = "EAA" + "x" * 60
    status, data = ig._ask(ig.GRAPH, "GET", f"/{ig.VERSION}/me?fields=id", {"Authorization": "Bearer " + fake})
    e = (data or {}).get("error") or {}
    say("graph:", status, e.get("type"), e.get("code"), e.get("error_subcode"), e.get("message"))
    check("graph 거절을 읽음", status in (400, 401) and e.get("code") == 190)
    try:
        ig.connect(fake, credentials=lambda: ("", ""))
        check("가짜 토큰을 안 받음", False)
    except ig.Refused as e:
        check("가짜 토큰을 안 받음", e.args[0] == ig.WRONG_COPY, e.args[0])
    size = 8_000_000

    def chunks():
        for _ in range(size // 250_000):
            yield os.urandom(250_000)
    t = time.monotonic()
    try:
        status, data = ig._ask(ig.UPLOAD, "POST", f"/ig-api-upload/{ig.VERSION}/17900000000000000",
                               {"Authorization": "OAuth " + fake, "offset": "0", "file_size": str(size), "Content-Length": str(size),
                                "Content-Type": "application/octet-stream"}, chunks())
        say(f"upload: {time.monotonic() - t:.1f}초", status, json.dumps(data)[:400])
        check("upload 거절을 읽음", 400 <= status < 500)
    except ig.LOST as e:
        say(f"upload: {time.monotonic() - t:.1f}초 끊김", type(e).__name__, str(e)[:200])


def link():
    """임시 주소를 세 번 열어서 60MB 를 밖에서 받아 보기"""
    from enso_reels import tunnel
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "한글 이름 릴스.mp4")
        with open(path, "wb") as f:
            for _ in range(60):
                f.write(os.urandom(1_000_000))
        want = hashlib.sha256(open(path, "rb").read()).hexdigest()
        for i in range(3):
            t = time.monotonic()
            with tunnel.share(path, threading.Event()) as url:
                opened = time.monotonic() - t
                req = urllib.request.Request(url, method="HEAD")
                with urllib.request.urlopen(req, timeout=60) as r:
                    head = r.status, r.headers["Content-Length"], r.headers["Accept-Ranges"], r.headers["Content-Type"]
                t2 = time.monotonic()
                with urllib.request.urlopen(url, timeout=60) as r:
                    got = hashlib.sha256(r.read()).hexdigest()
                took = time.monotonic() - t2
                req = urllib.request.Request(url, headers={"Range": "bytes=1000000-1999999"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    piece = r.status, len(r.read()), r.headers["Content-Range"]
                check(f"임시 주소 {i + 1}", got == want and head[0] == 200 and piece[0] == 206,
                      f"{opened:.1f}초 만에 열림, 60MB 받는 데 {took:.1f}초", head, piece)
            check("닫으면 cloudflared 도 꺼짐", not running("cloudflared.exe"))
            try:
                with urllib.request.urlopen(url, timeout=20) as r:
                    check("닫은 주소는 안 열림", False, r.status)
            except OSError as e:
                say("닫은 주소:", str(e)[:120])


def publish():
    """가짜 Meta 가 진짜 인터넷으로 임시 주소의 영상을 받아 가는 게시 전체"""
    from types import SimpleNamespace

    from enso_reels import instagram as ig
    from enso_reels import tunnel
    from enso_reels.reel_text import Post
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "reel.mp4")
        with open(path, "wb") as f:
            for _ in range(30):
                f.write(os.urandom(1_000_000))
        want, got, calls, said = hashlib.sha256(open(path, "rb").read()).hexdigest(), {}, [], []

        def ask(host, method, where, headers, body=None):
            calls.append((host, method, where.split("?")[0].rsplit("/", 1)[-1]))
            if host == ig.UPLOAD:
                for _ in body:
                    pass
                return 400, {"debug_info": {"retriable": False, "type": "ProcessingFailedError", "message": "Request processing failed"}}
            if where.endswith("fields=id,username"):
                return 200, {"id": "42", "username": "owner"}
            if "quota" in where:
                return 200, {"data": [{"quota_usage": 0}]}
            if where.endswith("/media"):
                d = json.loads(body)
                if "video_url" not in d:
                    return 200, {"id": "1"}

                def take():
                    with urllib.request.urlopen(d["video_url"], timeout=120) as r:
                        got["sha"] = hashlib.sha256(r.read()).hexdigest()
                threading.Thread(target=take, daemon=True).start()
                return 200, {"id": "2"}
            if where.endswith("/media_publish"):
                got["published"] = got.get("published", []) + [json.loads(body)["creation_id"]]
                return 200, {"id": "9"}
            if "/1?" in where:
                return 200, {"status_code": "ERROR", "status": "Error: 2207076"}
            return 200, {"status_code": "FINISHED" if "sha" in got else "IN_PROGRESS"}
        made = SimpleNamespace(video=path, seconds=53, note="")
        info = SimpleNamespace(has_video=True, has_audio=True, width=1080, height=1920, fps=60, duration_ms=53000)
        diag, t = ig.Diagnostic(), time.monotonic()
        out = ig.publish(made, Post("a", tags="b"), "owner", threading.Event(), ask=ask, credentials=lambda: ("42", "EAAx"),
                         probe=lambda _p: info, share=tunnel.share, diagnostic=diag, say=lambda x, **kw: said.append(x))
        say(f"{time.monotonic() - t:.0f}초", out, list(dict.fromkeys(said)), diag.trail)
        check("임시 주소로 게시", out == ig.SUCCESS and got == {"sha": want, "published": ["2"]}, got.get("published"))
        check("cloudflared 안 남음", not running("cloudflared.exe"))


def killed():
    """올리는 도중에 프로그램이 갑자기 꺼지면 임시 주소도 같이 꺼지는지"""
    code = ("import sys, threading, time; sys.path.insert(0, sys.argv[1])\n"
            "from enso_reels import tunnel\n"
            "with tunnel.share(sys.argv[2], threading.Event()) as url:\n    print(url, flush=True); time.sleep(300)")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "a.mp4")
        with open(path, "wb") as f:
            f.write(os.urandom(1000))
        p = subprocess.Popen([sys.executable, "-c", code, ROOT, path], stdout=subprocess.PIPE, text=True)
        url = p.stdout.readline().strip()
        check("켜져 있음", running("cloudflared.exe") == 1 and url.startswith("https://"), url[-20:])
        p.kill()
        p.wait()
        check("같이 꺼짐", until(lambda: not running("cloudflared.exe"), 5) is True)


def looks():
    """편집 창의 자막·게시 탭을 윈도우 글꼴로"""
    home = tempfile.mkdtemp()
    os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = home
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    from test_reels_subtitles import OfflineSource

    from enso_reels import editor, insta_dialog, lang, ui
    from enso_reels.controller import Controller
    from enso_reels.reel_text import Subtitle
    from enso_reels.selftest import fake_play
    from enso_reels.settings import Settings
    ui.apply_style(app)
    lang.use("ko")
    s = Settings(out_dir=home, open_folder=False, insta="example.player", insta_until=int(time.time()) + 59 * 86400)
    s.keep_template("매일 드럼", [Subtitle("Day 12 of drumming")], "y")
    c = Controller(s, OfflineSource(), None, OfflineSource())
    e = editor.Editor(c, fake_play(tempfile.mkdtemp(), 3, "320x180"))
    e.resize(1000, 900)
    e.show()

    def turn(n=30):
        for _ in range(n):
            app.processEvents()
            time.sleep(0.01)

    def pic(w, name):
        turn()
        f = os.path.join(home, name + ".jpg")
        w.grab().save(f, "JPG", 85)
        print(f"PIC {name}.jpg {base64.b64encode(open(f, 'rb').read()).decode()}", flush=True)
    turn()
    e._tab(1)
    e.subs.load_btn.click()
    pic(e, "subs")
    e._tab(2)
    e.post.groups["보컬로이드"].open(True)
    for n in ("miku", "kasaneteto"):
        e.post.groups["보컬로이드"].chips[n].click()
    pic(e, "post")
    a = e.pages.currentWidget()
    a.verticalScrollBar().setValue(10 ** 6)
    pic(e, "post_end")
    d = insta_dialog.TokenDialog(c, "example", e)
    d.show()
    pic(d, "token")
    d.close()
    e.close()
    c.shutdown()
    turn(5)


def exe(path, own):
    """드릴 exe 그대로: Studio 에서 녹화한 판과 모양을 가져오는지. own = 이미 여기서 녹화한 판 수"""
    from pathlib import Path

    from enso_reels.play import Play
    home = Path(tempfile.mkdtemp())
    local, roaming = home / "Local", home / "Roaming"
    os.environ["LOCALAPPDATA"], os.environ["APPDATA"] = str(local), str(roaming)
    old, ours, conf = local / "ENSO Reels Studio", local / "ENSO Reels" / "recordings", roaming / "ENSO Reels"

    def put(root, name):
        d = root / name
        d.mkdir(parents=True)
        (d / "play.mkv").write_bytes(os.urandom(20_000_000))
        Play(id=d.name, dir=str(d), duration=9, chart={"title": name}).save()
    for i in range(5):
        put(old / "recordings", f"20270102_04000{i}_000")
    (old / "config").mkdir()
    (old / "config" / "settings.json").write_text(json.dumps({"layout": {"kind": "basic", "dim": 81}}), encoding="utf-8")
    time.sleep(1)
    mine = [f"20270102_06000{i}_000" for i in range(own)]
    for name in mine:
        put(ours, name)
    conf.mkdir(parents=True)
    (conf / "settings.json").write_text(json.dumps({"layout": {"kind": "basic", "dim": 74}, "lang": "ko"}), encoding="utf-8")

    def tree(root):
        return {str(f): (hashlib.sha256(f.read_bytes()).hexdigest(), f.stat().st_mtime_ns) for f in root.rglob("*") if f.is_file()}
    before, kept = tree(old), {n: tree(ours / n) for n in mine}
    t = time.monotonic()
    p = subprocess.Popen([path, "--tray"])
    try:
        log = conf / "log.txt"
        got = until(lambda: log.is_file() and "녹화 5개를" in log.read_text(encoding="utf-8"), 60)
        say(f"이미 {own}개: {time.monotonic() - t:.1f}초")
        print(log.read_text(encoding="utf-8") if log.is_file() else "log 없음", flush=True)
        s = json.loads((conf / "settings.json").read_text(encoding="utf-8"))
        names = [f"20270102_04000{i}_000" for i in range(5)]
        check("다섯 판을 가져옴", bool(got) and sorted(x.name for x in ours.iterdir()) == names + mine, s.get("studio"))
        check("원본 그대로", tree(old) == before)
        check("있던 판 그대로", {n: tree(ours / n) for n in mine} == kept)
        check("같은 내용", all((ours / n / "play.mkv").read_bytes() == (old / "recordings" / n / "play.mkv").read_bytes() for n in names))
        if own:
            check("여기서 쓰던 모양 그대로", s["layout"]["dim"] == 74 and len(s["studio"]) == 5)
        else:
            check("Studio 에서 쓰던 모양", s["layout"]["dim"] == 81 and len(s["studio"]) == 6)
            check("쓰던 설정을 남겨 둠", "74" in (conf / "settings.json.before-studio").read_text(encoding="utf-8"))
        check("아직 켜져 있음", p.poll() is None)
    finally:
        p.kill()
        p.wait()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        for n in (2, 0):
            part(lambda: exe(os.path.abspath(sys.argv[1]), n))
    else:
        for fn in (meta, link, publish, killed, looks):
            part(fn)
    say("안 된 것:", BAD)
    sys.exit(bool(BAD))
