"""빌드한 exe 가 제대로 묶였는지 확인 (GitHub Actions 에서 실행). 결과는 exe 옆 selftest.txt."""
from __future__ import annotations

import os
import sys
import tempfile
import time
import traceback


def lavfi(path: str, seconds: float, *args: str) -> None:
    """ffmpeg 가 그린 그림으로 영상을 만든다."""
    from enso_tool import media
    r = media._run([media._bin("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", *args, "-t", str(seconds), path])
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[-300:])


def fake_play(folder: str, seconds: float = 4.0, size: str = "1280x720", dark: bool = False):
    """시험용 녹화: 움직이는 무늬 + 소리 + 판정 기록. dark = 까만 배경에 흰 노트 하나, 마지막 1초는 회색 클리어 화면."""
    from .play import VIDEO, Play
    w, h = map(int, size.split("x"))
    src = f"testsrc2=s={size}:r=60"
    if dark:
        src = (f"color=black:s={size}:r=60,drawbox=x={w // 2 - h // 10}:y={h // 2 - h // 10}:w={h // 5}:h={h // 5}:c=white"
               f":t=fill,drawbox=c=gray:t=fill:enable='gte(t,{seconds - 1})'")
    lavfi(os.path.join(folder, VIDEO), seconds, src, "-f", "lavfi", "-i", "sine=f=440:r=48000", "-c:v", "libx264",
          "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "flac", "-ac", "2")
    p = Play(id="test", created="2026-01-01T00:00:00", width=w, height=h, duration=seconds, dir=folder,
             chart={"title": "시험 곡 テスト", "source": "Artist", "mapper": "mapper", "bpm": 174.5, "diff": "hard",
                    "stars": 7.25, "colors": ["#ff8844"], "preview": 1.0, "length": seconds - 1.5})
    p.song = [[0.5, 0.0]]
    n = 8
    p.events = [[0.8 + i * 0.25, i + 1, 0, 0, 0, 0, i + 1, i + 1, 100.0, (i + 1) * 9] for i in range(n)]
    p.clear = seconds - 1.0
    p.result = {"c": [n, 0, 0, 0, 0], "acc": 100.0, "score": 1000000, "dp": 72, "max": n}
    p.intro = "소개 글"
    p.save()
    return p


def _wait(app, cond, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    return False


def check_ffmpeg(out) -> None:
    from enso_tool import media
    ff = media._bin("ffmpeg")
    enc = media._run([ff, "-hide_banner", "-encoders"]).stdout.decode("utf-8", "replace")
    flt = media._run([ff, "-hide_banner", "-filters"]).stdout.decode("utf-8", "replace")
    out(media._run([ff, "-version"]).stdout.decode("utf-8", "replace").splitlines()[0])
    need = ["libx264", "aac", "flac"]
    if sys.platform == "win32":
        need += ["h264_nvenc", "h264_amf", "h264_qsv", "h264_mf"]
    missing = [x for x in need if f" {x} " not in enc]
    missing += [x for x in (("gfxcapture", "ddagrab") if sys.platform == "win32" else ()) if f" {x} " not in flt]
    if missing:
        raise RuntimeError(f"ffmpeg 에 없음: {missing}")


def check_files(out) -> None:
    from PySide6.QtGui import QFontInfo

    from . import link, osu_cards, panel, paths
    with open(paths.data_file("bridge", link.SCRIPT), encoding="utf-8") as f:
        assert "extends Node" in f.read()
    assert panel.font_family().startswith("Pretendard"), panel.font_family()
    assert QFontInfo(osu_cards.font(20)).family() == "Quicksand", QFontInfo(osu_cards.font(20)).family()
    assert not osu_cards.flag("KR").isNull(), "국기 그림이 없음"


def check_link(out) -> None:
    """관리자 권한으로 다시 켜져서 게임 폴더에 쓰고 지우는지."""
    from . import link
    with tempfile.TemporaryDirectory() as d:
        game = os.path.join(d, "게임 폴더")
        os.makedirs(game)
        open(os.path.join(game, link.EXE), "wb").close()
        put = link._run_as_admin if sys.platform == "win32" else lambda g, on: link.write_override(g, on) or 0
        for on in (True, False):
            code = put(game, on)
            assert code == 0 and link.is_linked(game) is on, (code, os.listdir(game))
        assert os.listdir(game) == [link.EXE], os.listdir(game)


def check_finder(out) -> None:
    """켜져 있는 ENSO 와, 통로를 연 프로그램을 찾는지 (이름만 enso.exe 인 ping 으로)."""
    import shutil
    import subprocess

    from . import finder, link
    from .server import BridgeServer
    if sys.platform != "win32":
        return
    s = BridgeServer(0)
    assert s.listen() and finder.listener(s.port) == os.getpid() and finder.owner(s.port) is None
    s.close()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        game = os.path.join(d, "게임 폴더")
        os.makedirs(game)
        exe = shutil.copy(os.path.join(os.environ["SystemRoot"], "System32", "ping.exe"), os.path.join(game, link.EXE))
        assert finder.look_around(d) == game
        p = subprocess.Popen([exe, "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            r = finder.running()
            assert r is not None and r.pid == p.pid and os.path.samefile(r.folder, game), r
            assert abs(r.started - time.time()) < 10, (r, time.time())
            assert finder.has_child(finder.Running(os.getpid(), "", 0.0), link.EXE)
            assert finder.ended(r, 5, kill=True) and finder.running() is None
        finally:
            p.kill()


def _orange_movie(play) -> None:
    """까만 배경에서 친 판에 주황색 맵 영상을 넣는다."""
    lavfi(os.path.join(play.dir, "movie.ogv"), play.duration, "color=0xff8040:s=640x360:r=30", "-c:v", "libtheora", "-q:v", "9")
    play.movie, play.back = "movie.ogv", {"kind": "movie", "amount": 0.0, "sway": False}


def check_reel(out) -> None:
    from PySide6.QtGui import QColor

    from enso_tool import media

    from .layout import FILL, MOVIE, PAGE, PLAY, Layout
    from .play import OSU, Play
    from .render import Job, grab_frame
    with tempfile.TemporaryDirectory() as d:
        p = fake_play(d, dark=True)
        _orange_movie(p)
        for lay, spot in ((dict(rear=MOVIE), (200, 800)), (dict(rear=PLAY), (200, 800)), (dict(kind=FILL), (540, 300))):
            made = Job(p, Layout(**lay), out_dir=os.path.join(d, "out")).run()
            shot = grab_frame(Play(video=made.video), 1.5)
            c, behind = (QColor(shot.pixel(*at)).getRgb()[:3] for at in (spot, (540, 1500)))
            assert not made.note and all(abs(a - b * 0.3) < 6 for a, b in zip(c, (255, 128, 64))), (made.note, c)
            assert behind[0] > 60 > behind[2], (lay, behind)        # 뒷배경도 주황색 맵 영상
            pr = media.probe(made.video)
            assert (pr.width, pr.height) == (1080, 1920) and pr.has_audio, pr
            assert abs(pr.duration_ms / 1000 - made.seconds) < 0.05, (pr, made.seconds)
            assert os.path.getsize(made.cover) > 10000 and os.path.isfile(made.intro)
        p.game, p.player = OSU, {"name": "Player", "country": "KR", "pp": 1234, "rank": 56789}
        made = Job(p, Layout(kind=PAGE), out_dir=os.path.join(d, "out")).run()
        shot = grab_frame(Play(video=made.video), 1.5)
        seen = {shot.pixel(x, y) for x in range(100, 1000, 9) for y in range(260, 620, 9)}
        assert not made.note and len(seen) > 30, (made.note, len(seen))     # 프로필 카드


def check_windows(out) -> None:
    """메인 창·편집 창이 열리고 미리보기 장면(녹화와 맵 영상)이 나오는지."""
    from PySide6.QtWidgets import QApplication

    from .controller import Controller
    from .editor import Editor
    from .layout import PAGE
    from .osu import OsuSource
    from .play import OSU
    from .server import BridgeServer
    from .settings import Settings
    from .store import Store
    from .window import MainWindow, SettingsDialog
    app = QApplication.instance()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        os.makedirs(os.path.join(d, "r"))
        p = fake_play(os.path.join(d, "r"), dark=True)
        _orange_movie(p)
        p.save()
        ctl = Controller(Settings(out_dir=d), BridgeServer(0), Store(d), OsuSource())
        ctl.settings.save = lambda: None
        win = MainWindow(ctl)
        win.show()
        SettingsDialog(win).close()
        assert len(win.rows) == 1
        ed = Editor(ctl, p)
        ed.show()
        shots = []
        ed.player.frame.connect(lambda f, t: shots.append(t))
        assert _wait(app, lambda: shots, 20), "미리보기 장면이 안 나옴"
        assert _wait(app, lambda: "movie" in ed.canvas.under, 20), "미리보기에 맵 영상이 안 나옴"
        ed.player.play()
        assert _wait(app, lambda: len(shots) > 10, 20), "미리보기가 재생되지 않음"
        _wait(app, lambda: False, 0.2)
        assert not ed.canvas.image.isNull()
        ed.close()
        _wait(app, lambda: False, 0.2)
        p.game, p.player = OSU, {"name": "Player", "from": "web"}       # 받을 것이 없어서 누리집에는 안 간다
        ed = Editor(ctl, p)
        ed.show()
        _wait(app, lambda: False, 0.5)
        assert ed.lay.kind == PAGE and ed.canvas.info.cards == ("profile", "map") and not ed.grab().isNull(), ed.canvas.info.cards
        ed.close()
        _wait(app, lambda: False, 0.2)
        win.tray.hide()
        win._quitting = True
        win.close()


def check_tosu(out) -> None:
    """같이 든 tosu 가 켜져서 우리와 이어지고, 끄면 안 남는지 (osu! 가 없으면 소식은 안 온다)."""
    from PySide6.QtNetwork import QAbstractSocket
    from PySide6.QtWidgets import QApplication

    from . import finder
    from .tosu import Tosu
    if sys.platform != "win32":
        return
    app, t = QApplication.instance(), Tosu()
    t.start()
    joined = QAbstractSocket.SocketState.ConnectedState
    assert _wait(app, lambda: t._socks and all(s.state() == joined for s, _url in t._socks), 60), t.log
    p = finder.Running(t._p.pid, "", 0.0)
    out(f"tosu: {' / '.join(t.log)}")
    t.stop()
    assert finder.ended(p, 5), "tosu 가 안 꺼짐"


def check_startup(out) -> None:
    """윈도우와 같이 켜기: 시작 프로그램 목록에 적히고 지워지는지."""
    from . import startup
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    import winreg

    def now() -> str:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, startup.KEY) as k:
                return winreg.QueryValueEx(k, startup.NAME)[0]
        except OSError:
            return ""
    was = bool(now())
    try:
        startup.apply(True)
        assert now() == f'"{sys.executable}" --tray', now()
        startup.apply(False)
        assert not now(), now()
    finally:
        startup.apply(was)


def check_credentials(out) -> None:
    """토큰을 윈도우 자격 증명에 넣고 다시 읽기. 쓰던 것을 건드리지 않게 시험용 이름으로 하고 지운다."""
    from . import instagram
    if sys.platform != "win32":
        return
    import ctypes
    real, instagram.SERVICE = instagram.SERVICE, "ENSO Reels/selftest"
    try:
        for token in ("EAAselftest" + "x" * 1200, "EAAagain"):
            instagram.keep(instagram.Link("17841400000000042", "selftest", token))
            assert instagram._credentials() == ("17841400000000042", token)
        assert ctypes.windll.advapi32.CredDeleteW(instagram.SERVICE, 1, 0) and instagram._credentials() == ("", "")
    finally:
        instagram.SERVICE = real


def check_public_link(out) -> None:
    """영상 하나를 임시 주소로 열고 그 주소로 받아 본다. 인터넷 사정으로 못 연 것은 알리기만 한다."""
    import threading
    import urllib.request

    from . import tunnel
    if sys.platform != "win32":
        return
    assert tunnel.source(), "cloudflared 가 없음"
    with tempfile.TemporaryDirectory() as tmp:
        path, t = os.path.join(tmp, "a.mp4"), time.monotonic()
        with open(path, "wb") as f:
            f.write(os.urandom(3_000_000))
        try:
            with tunnel.share(path, threading.Event()) as url:
                opened = time.monotonic() - t
                with urllib.request.urlopen(url, timeout=30) as r, open(path, "rb") as f:
                    same = r.read() == f.read()
            out(f"임시 주소: {opened:.1f}초 만에 열림, 그대로 받아짐 {same}")
        except OSError as e:
            out(f"임시 주소: {type(e).__name__} {e}")


CHECKS = [("ffmpeg", check_ffmpeg), ("파일", check_files), ("게임 연결", check_link), ("ENSO 찾기", check_finder), ("tosu", check_tosu),
          ("윈도우와 같이 켜기", check_startup), ("자격 증명", check_credentials), ("임시 주소", check_public_link),
          ("릴스 만들기", check_reel), ("창", check_windows)]


def main(argv: list[str]) -> int:
    from PySide6.QtWidgets import QApplication

    from .ui import apply_style
    lines: list[str] = []

    def out(x) -> None:
        lines.append(str(x))

    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    apply_style(app)
    ok = True
    for name, fn in CHECKS:
        t = time.monotonic()
        try:
            fn(out)
            out(f"OK   {name} ({time.monotonic() - t:.1f}s)")
        except Exception:  # noqa: BLE001
            ok = False
            out(f"FAIL {name}\n{traceback.format_exc()}")
    base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.getcwd()
    with open(os.path.join(base, "selftest.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    if not getattr(sys, "frozen", False):       # 묶은 exe 는 콘솔이 없다
        print("\n".join(lines))
    return 0 if ok else 1
