"""ENSO 릴스: 시간 계산, DP, 연결, 녹화 흐름, 소리, 릴스 만들기, 언어."""
import ast
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtNetwork import QTcpSocket  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QLabel, QLineEdit,  # noqa: E402
                               QScrollArea, QWidget)

from enso_reels import (align, audio, backdrop, colors, connection, dp, finder, lang, link, panel, paths,  # noqa: E402
                        rear, report, server, single, ui, wasapi)
from enso_reels.backdrop import Backdrop  # noqa: E402
from enso_reels import controller as ctl_mod  # noqa: E402
from enso_reels.osu import OsuSource  # noqa: E402
from enso_reels.layout import BASIC, FILL, MOVIE, PHOTO, PLAY, H, W, Layout  # noqa: E402
from enso_reels.play import (HOLD, LATENCY, RESULT_SECONDS, Edit, Play, frame_counts, out_to_rec,  # noqa: E402
                             rec_to_out, stat_changes, total)
from enso_reels.player import Player  # noqa: E402
from enso_reels.recorder import Recorded, Target, methods, write_wav  # noqa: E402
from enso_reels.rolling import SETTLE, Rolling  # noqa: E402
from enso_reels.selftest import fake_play, lavfi  # noqa: E402
from enso_reels.settings import Settings  # noqa: E402
from enso_reels.store import Store  # noqa: E402
from enso_reels.timeline import merge  # noqa: E402
from enso_reels.wasapi import join_packets  # noqa: E402
from enso_tool import level, media  # noqa: E402


GODOT = os.environ.get("GODOT") or shutil.which("godot4") or shutil.which("godot")


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def home(tmp_path, monkeypatch):
    for env in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(env, str(tmp_path / "home"))
    return tmp_path


def wait(app, cond, seconds=20.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.002)
    return False


def play(**kw):
    p = Play(duration=30.0, song=[[2.0, 0.0], [8.0, 4.0]], pauses=[[4.0, 6.0]], clear=25.0,
             result={"c": [3, 0, 0, 1, 0], "acc": 75.0, "score": 1, "dp": 9, "max": 3},
             chart={"length": 23.0, "preview": 5.0})
    p.events = [[3.0, 1, 0, 0, 0, 0, 1, 1, 100.0, 2], [10.0, 2, 0, 0, 0, 0, 2, 2, 100.0, 5],
                [20.0, 2, 0, 0, 1, 0, 0, 2, 66.67, 6]]
    p.__dict__.update(kw)
    return p


# ------------------------------------------------------------ 시간
def test_auto_range_starts_before_song_and_ends_on_result():
    p = play()
    e = Edit.auto(p)
    assert e.start == pytest.approx(1.2)
    assert e.end == pytest.approx(25.0 + RESULT_SECONDS)
    assert e.hold == HOLD
    # 클리어 화면 전에 끝나면 마지막 화면을 멈춰 두지 않는다
    e.end = 12.0
    assert e.fit_hold(p).hold == 0
    # 편집 창에서 잘라 둔 판은 그 모양 그대로
    f = Edit.of(play(edit={"start": 3.0, "end": 9.0, "cuts": [[5.0, 6.0]]}))
    assert (f.start, f.end, f.cuts, f.hold) == (3.0, 9.0, [[5.0, 6.0]], 0)
    assert Edit.of(p) == Edit.auto(p)
    # 판정 기록이 없는 영상은 곡 길이로 끝을 정한다
    q = play(clear=None, pauses=[], song=[[2.0, 0.0]])
    assert Edit.auto(q).end == pytest.approx(2 + 23 + RESULT_SECONDS)


def test_segments_drop_pauses_and_cuts():
    p = play()
    segs = Edit(start=1.0, end=20.0, cuts=[[10.0, 12.0], [11.0, 13.0]]).segments(p)
    assert segs == [(1.0, pytest.approx(4 + LATENCY)), (pytest.approx(6 + LATENCY), 10.0), (13.0, 20.0)]
    n = total(segs)
    for t in np.linspace(0, n - 0.01, 50):
        r = out_to_rec(segs, t)
        assert any(a <= r <= b for a, b in segs)
        assert rec_to_out(segs, r) == pytest.approx(t)
    assert rec_to_out(segs, 5.0) == pytest.approx(3 + LATENCY)       # 빠진 곳은 다음 구간 처음으로
    assert Edit(start=5.0, end=5.01).segments(p) == []


def test_song_position_moves_with_pause():
    p = play()
    assert p.song_start == 2.0
    assert p.song_to_t(1.0) == pytest.approx(3.0)
    assert p.song_to_t(5.0) == pytest.approx(9.0)
    fast = play(rate=2.0, song=[[2.0, 0.0]])
    assert fast.song_to_t(10.0) == pytest.approx(7.0)
    for pos in (-1.0, 1.0, 5.0):
        assert p.t_to_song(p.song_to_t(pos)) == pytest.approx(pos)
    assert fast.t_to_song(7.0) == pytest.approx(10.0) and play(song=[]).t_to_song(3.0) is None


def test_many_cuts_do_not_drift():
    segs = [(i, i + 0.5083) for i in range(40)]
    n = np.cumsum(frame_counts(segs)) / 60
    assert np.abs(n - np.cumsum([b - a for a, b in segs])).max() <= 0.5 / 60 + 1e-9


def test_stat_changes_cover_whole_reel():
    p = play()
    p.events.insert(0, [0.5, 0, 0, 0, 0, 0, 0, 0, 0.0, 0])       # 게임은 첫 노트 전에 정확도 0 을 보낸다
    segs = Edit.auto(p).segments(p)
    ch = stat_changes(p, segs)
    assert ch[0][0] == 0 and ch[0][1].acc == 100.0
    assert [t for t, _ in ch[1:]] == [pytest.approx(rec_to_out(segs, t)) for t in (3.0, 10.0, 20.0, p.clear)]
    assert [s.dp for _, s in ch] == [0, 2, 5, 6, 9]
    assert ch[-1][1].acc == 75.0 and ch[-1][1].combo == 3       # 클리어 화면 값


def test_play_save_and_load(tmp_path):
    p = play(dir=str(tmp_path), id="x", edit={"start": 1, "end": 2, "cuts": []})
    p.save()
    q = Play.load(str(tmp_path))
    assert q == p


def test_merge_cuts():
    assert merge([[5, 6], [3, 1], [2, 4]]) == [[1, 4], [5, 6]]


# ------------------------------------------------------------ DP
def test_live_dp_falls_on_mistakes_and_ends_at_the_result():
    rng = np.random.default_rng(1)
    for _ in range(50):
        notes, stars = int(rng.integers(5, 900)), float(rng.uniform(1, 20))
        kinds = rng.choice(4, size=notes, p=[0.8, 0.1, 0.05, 0.05])
        counts, combo, best, before = [0] * 5, 0, 0, 0
        for i, k in enumerate(kinds):
            counts[k] += 1
            combo = 0 if k == 3 else combo + 1
            best = max(best, combo)
            now = dp.live_dp(counts, i + 1, best, stars)
            assert k != 3 or now <= before                      # 놓치면 절대 안 오른다
            before = now
        assert now == dp.dp(dp.accuracy(counts), best, notes, stars)
    assert dp.live_dp([0] * 5, 0, 0, 5.0) == 0
    assert dp.live_dp([0, 0, 0, 1, 0], 0, 0, 5.0) == 0          # 첫 노트 전에 데드존에 닿음
    ok = dp.live_dp([200, 0, 0, 0, 0], 200, 200, 10.0)
    assert dp.live_dp([200, 0, 0, 1, 0], 201, 200, 10.0) < ok
    assert dp.live_dp([200, 0, 0, 0, 3], 200, 200, 10.0) < ok   # 삐뚤한 도형


# ------------------------------------------------------------ 게임 연결
def test_override_keeps_other_lines(home):
    made = link.add_line("")
    assert link.add_line(made) == made
    assert link.remove_line(made) == ""
    other = "config_version=5\n\n[display]\n\nwindow/size/mode=3\n\n[autoload]\n\nMine=\"*user://mine.gd\"\n"
    both = link.add_line(other)
    assert 'Mine="*user://mine.gd"' in both and link.LINE in both and "window/size/mode=3" in both
    assert both.count("[autoload]") == 1
    back = link.remove_line(both)
    assert [x for x in back.splitlines() if x] == [x for x in other.splitlines() if x]


def test_link_on_and_off(home):
    game = home / "game"
    game.mkdir()
    (game / link.EXE).write_bytes(b"")
    assert link.find_game_dir(str(game)) == str(game)
    assert link.ready_since(str(game)) == 0
    s = Settings(game_dir=str(game), show_dp=False)
    assert link.connect(s) == "" and link.is_linked(str(game))          # ENSO 를 한 번도 안 켠 PC 여도

    def cfg():
        return json.load(open(os.path.join(paths.game_user_dir(), link.CONFIG), encoding="utf-8"))
    assert cfg()["dp"] is False and cfg()["port"] == server.PORT
    assert abs(link.ready_since(str(game)) - time.time()) < 60
    os.remove(os.path.join(paths.game_user_dir(), link.SCRIPT))
    assert link.ready_since(str(game)) == 0                  # 줄만 있고 스크립트가 없으면 연결된 것이 아니다
    s.port = 50123
    assert link.refresh(s) and link.ready_since(str(game)) and cfg()["port"] == 50123
    assert link.set_link(str(game), False) == "" and not link.is_linked(str(game))
    assert not link.refresh(s)
    assert os.listdir(game) == [link.EXE]                    # 게임 폴더에 아무것도 안 남는다
    assert not os.path.isfile(os.path.join(paths.game_user_dir(), link.SCRIPT))
    assert link.admin_main(["--link-on", str(home)]) == 2    # enso.exe 가 없는 폴더에는 안 쓴다


def test_why_the_link_failed(home, monkeypatch):
    game = home / "game"
    game.mkdir()
    s = Settings(game_dir=str(game))
    write = link.write_script
    monkeypatch.setattr(link, "write_script", lambda s: write(s) or os.remove(os.path.join(paths.game_user_dir(), link.SCRIPT)))
    assert link.connect(s) == link.BLOCKED                   # 넣자마자 백신이 지움

    def no(*_a):
        raise PermissionError(13, "안 됨")
    monkeypatch.setattr(link, "write_script", write)
    assert link.connect(s) == ""
    assert link.set_link(str(game), False) == ""
    monkeypatch.setattr(link, "write_override", no)
    assert link.connect(s) == link.BLOCKED
    monkeypatch.setattr("sys.platform", "win32")
    for code, why in ((1223, link.REFUSED), (3, link.BLOCKED), (0, link.BLOCKED)):
        monkeypatch.setattr(link, "_run_as_admin", lambda *_a, code=code: code)
        assert link.set_link(str(game), True) == why
    monkeypatch.setattr(link, "write_script", no)
    assert link.connect(s) == link.BLOCKED


def test_finding_enso_from_a_nearby_folder(tmp_path):
    game = tmp_path / "게임" / "리듬" / "ENSO"
    (game / "addons").mkdir(parents=True)
    (tmp_path / "Windows" / "ENSO").mkdir(parents=True)
    for x in (game, tmp_path / "Windows" / "ENSO"):
        (x / "enso.exe").write_bytes(b"")
    for picked in (tmp_path, tmp_path / "게임", game, game / "addons"):
        assert finder.look_around(str(picked)) == str(game), picked
    empty = tmp_path / "빈 폴더"
    empty.mkdir()
    assert finder.look_around(str(empty)) == ""
    for name, ok in (("ENSO-0.7.1.exe", True), ("ENSO Reels.exe", False), ("ENSO-Multi.exe", False), ("enso.console.exe", False),
                     ("enso-setup.exe", False), ("Uninstall.exe", False)):
        d = tmp_path / name[:-4]
        d.mkdir()
        (d / name).write_bytes(b"")
        assert bool(finder.game_exe(str(d))) is ok, name
    assert finder.exe_in(r'"D:\내 게임\ENSO\enso.exe" "%1"') == r"D:\내 게임\ENSO\enso.exe"
    assert finder.exe_in(r"C:\ENSO\Uninstall.exe /S") == r"C:\ENSO\Uninstall.exe" and finder.exe_in("") == ""


def test_every_step_of_connecting_says_what_to_do(home):
    """연결되는 길의 어디서 멈춰도 창이 지금 할 일을 알려 준다."""
    game = home / "D" / "ENSO"
    game.mkdir(parents=True)
    exe = str(game / "enso.exe")
    open(exe, "wb").close()
    now = time.time()

    def look(folder, started=None, at=0.0, waited=1000.0):
        g = None if started is None else finder.Running(7, exe, now + started)
        s = connection.look(str(folder), g, waited, now + at)
        return s.do, s.stuck, s.text
    assert look("")[:2] == ("find", False)
    assert look(game)[:2] == ("link", False)
    assert look("", -100)[:2] == ("link", False)             # 어디 있는지 몰라도 켜져 있으면 된다
    assert link.connect(Settings(game_dir=str(game))) == ""
    assert look(game) == ("", False, "ENSO 를 켜면 자동으로 연결돼요")
    assert look(home, -100)[:2] == ("restart", False)        # 연결하기 전에 켠 것
    assert look(game, 5, 10) == ("", False, "ENSO 와 연결하는 중이에요")
    lost = look(game, 5, 5 + connection.LOADING)
    assert lost[:2] == ("restart", True) and "읽지 못했어요" in lost[2]
    state = os.path.join(paths.game_user_dir(), link.STATE)
    for who, text in ((7, "막고 있어요"), (8, "읽지 못했어요")):
        with open(state, "w") as f:
            f.write(f"{who} waiting\n")
        assert look(game, 5, 6) == ("", False, "ENSO 와 연결하는 중이에요")
        assert look(game, 5, 500, waited=3)[2] == "ENSO 와 연결하는 중이에요"      # 이 프로그램을 방금 켬
        assert text in look(game, 5, 5 + connection.LOADING)[2]
    text = report.report(str(game), finder.Running(8, exe, now), "막힘", ["기록 한 줄", os.path.expanduser("~") + "/x"], 47631, OsuSource())
    assert "waiting" in text and link.KEY in text and "기록 한 줄" in text and "~/x" in text and "47631" in text
    assert os.path.expanduser("~") + "/" not in text


def test_report_hides_the_user_name(home, monkeypatch):
    monkeypatch.setattr(os.path, "expanduser", lambda p: r"C:\Users\홍길동" if p == "~" else p)
    log = [r"C:\Users\홍길동\Videos 1", r"c:/users/홍길동/Videos 2", json.dumps({"x": r"C:\Users\홍길동\AppData"}, ensure_ascii=False)]
    osu = OsuSource()
    osu.game = finder.Running(9, r"C:\Users\홍길동\AppData\Local\osulazer\current\osu!.exe", 0.0)
    osu.tosu.log = ["Failed to fetch offsets for 2027.101.0"]
    text = report.report("", None, "", log, 1, osu)
    assert "홍길동" not in text and r"~\Videos 1" in text and "~/Videos 2" in text
    assert r"켜진 osu!: ~\AppData\Local\osulazer" in text and "Failed to fetch" in text


def test_only_one_copy_runs_and_a_new_one_takes_over(app, home, monkeypatch):
    """새 버전을 켜면 작업 표시줄에 숨어 있던 전 버전 대신 새 버전이 켜진다. 통로를 못 쓰는 PC 에서는 다른 통로를 연다."""
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    monkeypatch.setattr(single, "PORT", port)
    monkeypatch.setattr("sys.executable", "/new/ENSO Reels.exe")
    said, busy, killed = [], [], []
    owners: dict = {}
    tell = server.tell_running
    monkeypatch.setattr(single, "tell_running", lambda what, p: said.append(what) or tell(what, p))
    monkeypatch.setattr(finder, "owner", lambda p: owners.get(p))
    monkeypatch.setattr(finder, "has_child", lambda r, name: name == "ffmpeg.exe" and bool(busy))

    def claim(tray=False):
        sv = server.BridgeServer(port)
        s = Settings.load()
        got = single.claim(sv, s, tray)
        assert Settings.load().port == s.port and (got != single.GO or (s.port or port) == sv.port)
        return got, sv

    def ended(r, seconds, kill=False):
        app.processEvents()
        wait(app, lambda: not old._srv.isListening(), 0.3)
        if kill:
            killed.append(r.pid)
            old.close()
        return not old._srv.isListening()
    monkeypatch.setattr(finder, "ended", ended)
    got, old = claim()
    assert got == single.GO and Settings.load().port == 0
    # 같은 것을 또 켬
    owners[port] = finder.Running(5, "/new/ENSO Reels.exe", 1.0)
    shown = []
    old.show_requested.connect(lambda: shown.append(1))
    assert claim()[0] == single.SHOWN and wait(app, lambda: shown) and said == ["show"]
    assert claim(tray=True)[0] == single.SHOWN and said == ["show"]
    # 다른 폴더의 것: 하던 일이 있으면 그대로 두고, 없으면 끄고 대신한다. "quit" 을 못 알아듣는 전 버전은 강제로 끈다
    owners[port] = finder.Running(5, "/old/ENSO Reels.exe", 1.0)
    busy.append(1)
    assert claim()[0] == single.STUCK and claim(tray=True)[0] == single.SHOWN and old._srv.isListening()
    busy.clear()
    got, new = claim()
    assert got == single.GO and new.port == port and killed == [5] and said[-1] == "quit"
    old = new
    old.quit_requested.connect(old.close)
    got, new = claim()
    assert got == single.GO and new.port == port and killed == [5]
    new.close()
    # 다른 프로그램이 쓰는 통로
    with socket.create_server(("127.0.0.1", port)):
        owners[port] = finder.Running(6, "/other.exe", 1.0)
        got, sv = claim()
        assert got == single.GO and sv.port not in (0, port) and Settings.load().port == sv.port
        owners[sv.port] = finder.Running(5, "/new/ENSO Reels.exe", 1.0)
        assert claim(tray=True)[0] == single.SHOWN           # 다른 통로로 켜져 있어도 하나만
        sv.close()
        owners.clear()
        got, sv = claim()
        assert got == single.GO
        sv.close()
    got, sv = claim()
    assert got == single.GO and sv.port == port and Settings.load().port == 0
    sv.close()


def test_bridge_matches_app():
    src = open(paths.data_file("bridge", link.SCRIPT), encoding="utf-8").read()
    assert float(re.search(r"RESULT_SECONDS := ([\d.]+)", src).group(1)) == RESULT_SECONDS
    assert int(re.search(r'"port": (\d+)', src).group(1)) == server.PORT
    assert link.SCRIPT.endswith(".gd") and src.startswith("extends Node")


@pytest.mark.skipif(not GODOT, reason="Godot 이 없음")
def test_bridge_never_touches_a_missing_scene(home):
    """나가기·다시 하기·실패·클리어로 장면이 바뀌는 프레임에도 오류가 없어야 한다. (배포판 게임은 오류 대신 꺼진다)"""
    game = home / "game"
    shutil.copytree(os.path.join(os.path.dirname(__file__), "fake_game"), game)
    shutil.copy(paths.data_file("bridge", link.SCRIPT), game)
    user = home / "home" / "godot" / "app_userdata" / "ENSO"
    user.mkdir(parents=True)
    with socket.create_server(("127.0.0.1", 0)) as srv:
        srv.settimeout(20)
        cfg = {"port": srv.getsockname()[1], "exe": "", "texts": {"make": "Buat reel dari permainan ini"}}
        (user / link.CONFIG).write_text(json.dumps(cfg))
        p = subprocess.Popen([GODOT, "--headless", "--path", str(game)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            conn, _ = srv.accept()
            conn.settimeout(20)
            got = [json.loads(x) for x in b"".join(iter(lambda: conn.recv(65536), b"")).splitlines()]
            out = p.communicate(timeout=20)[0].decode("utf-8", "replace")
        finally:
            p.kill()
    assert "DONE" in out and "SCRIPT ERROR" not in out and "BUTTON Buat reel dari permainan ini" in out, out[-3000:]
    assert (user / link.STATE).read_text().split() == [str(p.pid), "online"]
    assert [d["why"] for d in got if d["e"] == "end"] == ["quit", "restart", "fail", "quit", "quit"]
    names = [d["e"] for d in got]
    assert (names.count("start"), names.count("clear"), names.count("leave"), names.count("make")) == (8, 3, 3, 1)
    assert all(d["back"] == {"kind": "movie", "amount": pytest.approx(0.2 * 0.386, abs=1e-3), "sway": False}
               for d in got if d["e"] == "song")
    lives = [[(d["c"], d["dp"]) for d in got if d["e"] == "hit" and d["run"] == n + 1] for n in range(8)]
    judged = [[0, 0, 0, 0, 0], [1, 0, 0, 0, 0], [2, 0, 0, 0, 0], [2, 0, 0, 1, 0], [2, 0, 0, 1, 1], [2, 1, 0, 1, 1]]
    want = [(c, dp.live_dp(c, sum(c[:4]), min(2, c[0]), 50.0)) for c in judged]     # 노트 4개, 삐뚤한 도형 1개
    assert lives == [want] * 8 and want[2][1] > want[3][1] > want[4][1], (lives[0], want)


@pytest.mark.skipif(not GODOT, reason="Godot 이 없음")
def test_bridge_follows_the_app_to_another_port(home):
    """켜져 있는 ENSO 도 프로그램이 새로 연 통로를 찾아가고, 어디까지 됐는지 적어 둔다."""
    game = home / "game"
    shutil.copytree(os.path.join(os.path.dirname(__file__), "fake_game"), game)
    shutil.copy(paths.data_file("bridge", link.SCRIPT), game)
    (game / "driver.gd").write_text("extends Node\n")
    user = home / "home" / "godot" / "app_userdata" / "ENSO"
    user.mkdir(parents=True)
    note = user / link.STATE

    def noted(want):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if note.is_file() and note.read_text() == want:
                return True
            time.sleep(0.02)
        return False
    with socket.create_server(("127.0.0.1", 0)) as srv, socket.socket() as closed:
        srv.settimeout(10)
        closed.bind(("127.0.0.1", 0))                        # 듣지 않는 통로 (놓아 주면 다른 검사가 가져갈 수 있다)
        (user / link.CONFIG).write_text(json.dumps({"port": closed.getsockname()[1], "exe": ""}))
        p = subprocess.Popen([GODOT, "--headless", "--path", str(game)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            assert noted(f"{p.pid} waiting\n")
            note.write_text("1 loaded\n")                    # ensz 를 더블클릭해서 잠깐 켜졌다 꺼진 ENSO
            assert noted(f"{p.pid} waiting\n")
            (user / link.CONFIG).write_text(json.dumps({"port": srv.getsockname()[1], "exe": ""}))
            conn, _ = srv.accept()
            conn.settimeout(10)
            hello = json.loads(conn.recv(65536).splitlines()[0])
            assert hello["e"] == "hello" and hello["pid"] == p.pid and noted(f"{p.pid} online\n")
        finally:
            p.kill()
            out = p.communicate()[0].decode("utf-8", "replace")
    assert "SCRIPT ERROR" not in out, out[-3000:]


# ------------------------------------------------------------ 배치
def test_layout_from_bad_settings():
    lay = Layout.from_dict({"kind": "?", "panel": {"basic": [1]}, "video": [], "focus": "x", "extra": 1, "rear": "?"})
    assert lay == Layout()
    lay = Layout.from_dict({"dim": -5, "blur": 300, "shadow": 101})
    assert (lay.dim, lay.blur, lay.shadow) == (0, 100, 100)
    assert Layout.from_dict(Layout(kind=FILL, hide=["dp"]).to_dict()).hide == ["dp"]


def test_video_places():
    lay = Layout()
    x, y, w, h = lay.video_rect(16 / 9)
    assert (x, w) == (0, W) and h == 608 and y + h < H
    for focus in (0.0, 0.5, 1.0):
        x, y, w, h = Layout(kind=FILL, focus=focus).fill_crop(1920, 1080)
        assert h == 1080 and w % 2 == 0 and 0 <= x <= 1920 - w and w / h == pytest.approx(W / H, abs=0.01)


# ------------------------------------------------------------ 인포 창
def digits(r: Rolling, t: float) -> list[int]:
    """그 시간에 칸마다 보이는 숫자 (1의 자리부터). 구르는 중이면 -1, 안 보이는 자리는 없다."""
    at, _move, see = r.state(t)
    out = []
    for f in r.fields:
        n = slice(f.first, f.first + f.places)
        out.append([round(a) % 10 if abs(a - round(a)) < 0.02 else -1 for a, s in zip(at[n], see[n]) if s > 0.5])
    return out


def test_numbers_roll_and_stop_on_the_right_digits(app):
    """값이 어떻게 뛰어도(9→10, 345→0) 멈추면 그 값이고, 올라가면 위에서 내려오고 내려가면 아래에서 올라온다."""
    values = [(1, 100.0, 1), (2, 99.87, 2), (9, 99.91, 9), (10, 99.12, 10), (131, 98.4, 345), (131, 97.02, 0), (1034, 9.5, 1)]
    events = [[i + 1.0, 1, 0, 0, 0, 0, c, c, a, d] for i, (d, a, c) in enumerate(values)]
    p = play(clear=None, pauses=[], events=events)
    r = Rolling(panel.Info.of(p), Layout(), p, [(0.0, 9.0)])
    for i, (d, a, c) in enumerate(values):
        acc = f"{a:.2f}".replace(".", "")
        want = [[int(x) for x in reversed(str(v))] for v in (d, acc, c)]
        assert digits(r, i + 1 + SETTLE) == want, (d, a, c)
        same = play(clear=None, pauses=[], events=[p.events[i]])
        still = Rolling(panel.Info.of(same), Layout(), same, [(5.0, 9.0)])
        if all(f.places == g.places for f, g in zip(r.fields, still.fields)):       # 처음부터 그 값이던 것과 같은 그림
            assert np.array_equal(r.draw(i + 1 + SETTLE + 0.01), still.draw(0))
    assert -1 in digits(r, 2.08)[0]
    first = [f.first for f in r.fields]
    one, none = r.state(1.9)[0], r.state(5.95)[0]
    assert r.state(2.05)[0][first[0]] > one[first[0]] and r.state(6.05)[0][first[2]] < none[first[2]]
    f = r.fields[0]
    rows = np.arange(f.height)
    middle = [np.average(rows, weights=f._window(at, 0).sum(axis=1)) for at in (1.0, 1.1)]
    assert middle[1] - middle[0] > 0.05 * f.pitch                    # 띠의 번호가 커지면 숫자가 아래로


def test_rolling_catches_up_when_notes_come_fast(app):
    """1초에 12개씩 쳐도 다음 숫자가 오기 전에 한 번은 제자리에 온다."""
    p = play(clear=None, pauses=[], events=[[1 + i / 12, 1, 0, 0, 0, 0, i + 1, i + 1, 100.0, 5] for i in range(60)])
    r = Rolling(panel.Info.of(p), Layout(), p, [(0.0, 9.0)])
    ones = r.fields[2].first
    for i in range(3, 55):
        assert abs(r.state(1 + (i + 0.97) / 12)[0][ones] - (i + 1)) < 0.25


def test_accent_choices_come_from_the_map(app, tmp_path):
    pic = QImage(200, 100, QImage.Format.Format_RGB32)
    pic.fill(QColor("#101014"))
    q = QPainter(pic)
    q.fillRect(0, 0, 90, 100, QColor("#c02030"))
    q.fillRect(150, 0, 50, 100, QColor("#2060d0"))
    q.end()
    pic.save(str(tmp_path / "cover.png"))
    p = play(dir=str(tmp_path), cover="cover.png", chart={"colors": '["#ff8844", "#30e0a0", "#ff8844"]', "stars": 7.25})
    c = panel.accent_choices(p)
    assert list(c) == ["bg1", "bg2", "note1", "note2"]
    assert [round(QColor(c[k]).hslHue() / 30) % 12 for k in c] == [0, 7, 1, 5]      # 빨강, 파랑, 주황, 초록
    for choice, want in (("bg2", c["bg2"]), ("note2", c["note2"]), ("#ffffff", "#ffffff"), ("", c["note1"])):
        assert panel.Info.of(p, Layout(accent=choice)).accent.name() == want
    assert panel.accent_of(p, "note5").name() == c["note1"]            # 다른 맵에서 고른 색이 이 맵에는 없을 때
    p.cover = ""
    assert list(panel.accent_choices(p)) == ["note1", "note2"]


def test_difficulty_color_is_the_games(app):
    assert [colors.star_color(s).name() for s in (0, 1.25, 4.2, 9, 12)] == ["#aaaaaa", "#4fc0ff", "#ff8068", "#000000", "#000000"]
    p = play(chart={"stars": 7.25, "colors": ["#ff8844"]})
    plain, star = (panel.Info.of(p, Layout(star_color=on)) for on in (False, True))
    assert plain.pill == plain.accent == star.accent and star.pill == colors.star_color(7.25)
    assert colors.ink_on(star.pill) == QColor("white") and colors.ink_on(QColor("#4fc0ff")) == QColor("#0b0d16")


def test_shadow_only_darkens_around_the_boxes(app):
    p = play(chart={"title": "a"})

    def behind(**kw):
        lay = Layout(**kw)
        img = QImage(W, H, QImage.Format.Format_RGB32)
        img.fill(QColor(200, 200, 200))
        q = QPainter(img)
        panel.draw_behind(q, panel.Info.of(p, lay), lay, 16 / 9, PHOTO)
        q.end()
        return backdrop.pixels(img)[..., 1].astype(int)
    none, some, most = (behind(shadow=v) for v in (0, 50, 100))
    x, y, w, h = Layout().video_rect(16 / 9)
    r = panel.panel_rect(panel.Info.of(p, Layout()), Layout())
    for px, py in ((W // 2, y + h + 6), (int(r.x()) - 6, int(r.center().y())), (W // 2, int(r.y()) - 6)):
        assert none[py, px] - 8 > some[py, px] > most[py, px] + 8
    assert np.array_equal(none[y + h + 140:], most[y + h + 140:])        # 멀리는 그대로


# ------------------------------------------------------------ 녹화
def test_record_size_and_order():
    assert Target(width=2560, height=1440).out_size() == (1920, 1080)
    w, h = Target(width=1281, height=721).out_size()
    assert w % 2 == 0 and h % 2 == 0 and abs(w - 1281) <= 1 and abs(h - 721) <= 1
    names = [m.name for m in methods()]
    assert len(names) == len(set(names))


# ------------------------------------------------------------ 소리
def test_join_packets_places_by_time():
    a = np.ones((480, 2), np.float32)
    # 이어진 조각은 시각이 조금 흔들려도 틈 없이, 크게 벌어지면 그 시각에
    out = join_packets([(10.0, a), (10.013, a), (10.5, a)], 9.9, 1.0)
    on = np.flatnonzero(out[:, 0])
    assert on[0] == 4800 and out[4800:5760].all()
    assert out[28800:29280].all() and not out[5760:28800].any()


def test_audio_build_length_and_level(tmp_path):
    p = play(duration=10.0, pauses=[[4.0, 5.0]], clear=None, song=[])
    t = np.arange(10 * audio.RATE) / audio.RATE
    src = np.repeat((np.sin(2 * np.pi * 440 * t) * 0.05).astype(np.float32)[:, None], 2, axis=1)
    e = Edit(start=1.0, end=9.0, cuts=[[7.0, 7.5]], hold=1.0)
    segs = e.segments(p)
    out = audio.build(p, e, segs, src=src)
    assert len(out) == round((total(segs) + 1.0) * audio.RATE)
    assert audio.loudness(out[:-audio.RATE]) == pytest.approx(audio.TARGET_LUFS, abs=1.5)
    assert np.abs(out).max() <= audio.PEAK + 1e-3
    assert not out[-audio.RATE // 2:].any()
    assert abs(out[0]).max() == 0


def test_find_song_in_recording(tmp_path):
    rng = np.random.default_rng(3)
    k = np.hanning(9)
    song = np.convolve(rng.normal(size=20 * 8000), k / k.sum(), "same")
    song = np.repeat(song, 6)[:, None].repeat(2, axis=1) * 0.5
    write_wav(str(tmp_path / "song.wav"), song)
    rec = np.zeros((26 * 48000, 2))
    at = int(3.21 * 48000)
    rec[at:at + len(song)] = song
    rec += rng.normal(size=rec.shape) * 0.05
    write_wav(str(tmp_path / "rec.wav"), rec)
    found = align.find_song(str(tmp_path / "rec.wav"), str(tmp_path / "song.wav"))
    assert found and found[0] == pytest.approx(3.21, abs=0.003)
    write_wav(str(tmp_path / "other.wav"), rng.normal(size=song.shape) * 0.1)
    assert align.find_song(str(tmp_path / "rec.wav"), str(tmp_path / "other.wav")) is None


# ------------------------------------------------------------ ENSO 소리 녹음
class OldWindows:
    """Windows 11 24H2 전처럼: 이미 열어 둔 게임의 소리를 또 열면 거절한다 (Windows Server 2022 에서 확인한 것).

    broken 번까지는 무조건 못 열고, lost 번째 조각에서 한 번 끊긴다."""

    def __init__(self, monkeypatch, broken=0, lost=0):
        self.held, self.tries, self.refused, self.broken, self.lost, self.sent = [], 0, 0, broken, lost, 0
        self.sound = (wasapi.C.c_float * 960)(*[0.5] * 960)
        dll = type("Dll", (), {"CoInitializeEx": staticmethod(lambda *a: 0), "CoUninitialize": staticmethod(lambda: 0)})
        monkeypatch.setattr(wasapi.C, "WinDLL", lambda name: dll, raising=False)
        monkeypatch.setattr(wasapi, "_process_client", lambda pid: {"next": 0.0})
        monkeypatch.setattr(wasapi, "_release", self.release)
        monkeypatch.setattr(wasapi, "_call", self.call)

    def release(self, obj):
        if obj in self.held:
            time.sleep(0.03)            # 닫는 데 걸리는 시간
            self.held.remove(obj)

    def call(self, obj, index, *args, types=()):
        if isinstance(obj, dict):       # IAudioClient
            if index == 3:              # Initialize
                self.tries += 1
                if self.held or self.tries <= self.broken:
                    self.refused += 1
                    return 0x8000FFFF - 2 ** 32
                self.held.append(obj)
            return 0
        if index == 5:                  # GetNextPacketSize: 10ms 마다 하나
            new = time.perf_counter() > self.held[0]["next"]
            args[0]._obj.value = 480 if new else 0
            self.sent += new
            if new and self.sent == self.lost:
                return 0x88890004 - 2 ** 32
        elif index == 3:                # GetBuffer
            now = time.perf_counter()
            self.held[0]["next"] = now + 0.01
            for ref, v in zip(args, (wasapi.C.addressof(self.sound), 480, 0, 0, int(now * 1e7))):
                ref._obj.value = v
        return 0


def test_restart_opens_the_sound_after_the_last_one_closed(monkeypatch):
    win, old = OldWindows(monkeypatch), None
    for _ in range(5):
        new = wasapi.LoopbackRecorder(1)
        if old is not None:             # 다시 하기: 앞 판은 다른 스레드에서 끄고 새 판을 바로 켠다
            threading.Thread(target=old.stop).start()
        new.start()
        assert new.started.wait(3)
        time.sleep(0.05)
        assert not new.error and len(new.packets) > 1 and new.packets[0][1].max() == 0.5
        old = new
    old.stop()
    assert win.refused == 0 and not win.held


def test_sound_is_opened_again_until_it_works(monkeypatch):
    win = OldWindows(monkeypatch, broken=5)
    r = wasapi.LoopbackRecorder(1)
    r.start()
    assert r.started.wait(3)
    time.sleep(0.05)
    r.stop()
    assert r.packets and r.error == "Initialize 0x8000FFFF" and not win.held

    # 끝까지 안 되면: 쉬지 않고 두드리지 않고, 끄면 바로 끝난다
    win = OldWindows(monkeypatch, broken=10 ** 6)
    r = wasapi.LoopbackRecorder(1)
    r.start()
    time.sleep(0.6)
    began = time.perf_counter()
    r.stop()
    assert time.perf_counter() - began < 0.5 and not r.packets and 4 <= win.tries <= 20


def test_sound_comes_back_after_it_was_cut(monkeypatch):
    win = OldWindows(monkeypatch, lost=5)
    r = wasapi.LoopbackRecorder(1)
    r.start()
    time.sleep(0.4)
    r.stop()
    assert len(r.packets) > 10 and r.error == "GetNextPacketSize 0x88890004" and not win.held


# ------------------------------------------------------------ 게임 소식 → 녹화
class FakeRecorder:
    made = []
    sound = ""                  # 소리를 못 녹음한 이유

    def __init__(self, target, folder, method):
        self.folder, self.target, self.state = folder, target, "new"
        self.began = time.perf_counter()
        self.video = type("V", (), {"log": []})()
        self.audio = type("A", (), {"error": self.sound})()
        self.running = True
        FakeRecorder.made.append(self)

    def start(self):
        self.state = "rec"
        open(os.path.join(self.folder, "video.mkv"), "wb").close()

    def cancel(self):
        self.state = "cancel"

    def finish(self):
        self.state = "done"
        open(os.path.join(self.folder, "play.mkv"), "wb").close()
        return Recorded(os.path.join(self.folder, "play.mkv"), self.began, 30.0, 1920, 1080, not self.sound)


class Game:
    """게임인 척 말을 거는 쪽."""

    def __init__(self, app, port):
        self.app, self.s, self.u, self.got = app, QTcpSocket(), 1_000_000, []
        self.s.connectToHost("127.0.0.1", port)
        assert wait(app, lambda: self.s.state() == QTcpSocket.SocketState.ConnectedState)
        self.s.readyRead.connect(lambda: self.got.extend(
            json.loads(x) for x in bytes(self.s.readAll()).decode("utf-8").splitlines() if x))

    def say(self, e, **kw):
        self.u += 100_000
        self.s.write((json.dumps({"e": e, "u": self.u, "run": 1, **kw}) + "\n").encode("utf-8"))
        self.s.flush()


@pytest.fixture
def rig(app, home, monkeypatch):
    monkeypatch.setattr(ctl_mod, "Recorder", FakeRecorder)
    monkeypatch.setattr(ctl_mod, "find_method", lambda *a: methods()[0])
    monkeypatch.setattr(ctl_mod, "RESULT_SECONDS", 0.05)
    FakeRecorder.made = []
    sv = server.BridgeServer(0)
    assert sv.listen()
    c = ctl_mod.Controller(Settings(out_dir=str(home / "out"), open_folder=False), sv, Store(str(home / "rec")), OsuSource())
    g = Game(app, sv._srv.serverPort())
    g.say("hello", pid=1, hwnd="2", win=[1280, 720, 0], game="0.7.1")
    assert wait(app, lambda: c.method is not None and any(m["e"] == "config" for m in g.got))
    yield c, g, home / "rec"
    c.shutdown()
    sv.close()


CHART = {"title": "곡", "diff": "hard", "bpm": 120, "stars": 5.0, "notes": 2, "length": 20.0}


def play_one(app, c, g, clear=True, chart=CHART, **song):
    n = len(FakeRecorder.made)
    g.say("start", chart=chart, mods={"speed": 1.0})
    assert wait(app, lambda: len(FakeRecorder.made) > n and c.recording)
    g.say("song", pos=0.0, rate=1.0, **song)
    g.say("hit", c=[1, 0, 0, 0, 0], combo=1, max=1, acc=100.0, dp=3)
    if clear:
        g.say("clear", c=[2, 0, 0, 0, 0], acc=100.0, score=1000000, dp=7, max=2, live=7)
        assert wait(app, lambda: c.take is not None and c.take.state == "saved")


def test_clear_is_saved_and_others_are_dropped(rig, app):
    c, g, root = rig
    for why in ("restart", "quit", "fail"):
        play_one(app, c, g, clear=False)
        g.say("end", why=why)
        assert wait(app, lambda: not c.recording and not os.listdir(root))
        assert FakeRecorder.made[-1].state == "cancel"
    play_one(app, c, g)
    p = c.store.all()[0]
    assert p.title == "곡" and p.result["dp"] == 7 and p.clear is not None
    assert p.events[0][9] == 3 and p.events[0][0] > p.song[0][0]
    assert "**BPM**: 120" in p.intro
    # 게임을 꺼도 클리어한 판은 남는다
    g.s.disconnectFromHost()
    assert wait(app, lambda: not c.server.connected)
    assert len(c.store.all()) == 1


def test_play_without_the_game_sound_says_so(rig, app, monkeypatch):
    from enso_reels.window import PlayRow
    c, g, _ = rig
    told = []
    c.notify.connect(lambda title, text: told.append(title))
    play_one(app, c, g)
    assert c.take.play.heard and not told
    monkeypatch.setattr(FakeRecorder, "sound", "Initialize 0x8000FFFF")
    play_one(app, c, g)
    assert told == ["ENSO 소리가 녹음되지 않았어요"]
    row = type("Row", (), {"play": c.store.all()[0]})
    assert not row.play.heard and "히트 사운드 없음" in PlayRow._numbers(row)
    assert wait(app, lambda: g.got[-1].get("text") == "릴스로 제작 (히트 사운드 없음)" and g.got[-1]["action"] == "make")



def test_level_video_is_kept_with_the_recording(rig, app, tmp_path):
    c, g, _root = rig
    level = tmp_path / "level"
    level.mkdir()
    (level / "hard.enso").write_text("[METADATA]\nname = 곡\nvideo_bg = ./배경.ogv\n", encoding="utf-8")
    (level / "배경.ogv").write_bytes(b"movie")
    back = {"kind": "movie", "amount": 0.077, "sway": False}
    play_one(app, c, g, chart={**CHART, "file": str(level / "hard.enso")}, back=back)
    (level / "배경.ogv").unlink()                            # 맵을 지워도 릴스는 만들 수 있다
    p = c.store.all()[0]
    assert p.back == back and open(p.path(p.movie), "rb").read() == b"movie"
    play_one(app, c, g)                                      # 영상이 없는 맵, 배경을 안 알려 주는 옛 연결
    assert (c.store.all()[0].movie, c.store.all()[0].back) == ("", {})


def test_keeps_latest_five(rig, app):
    c, g, root = rig
    for _ in range(7):
        play_one(app, c, g)
    assert wait(app, lambda: len(c.store.all()) == 5)
    assert c.take.folder == c.store.all()[0].dir


def test_other_videos_do_not_push_out_recordings(home):
    st = Store(str(home / "rec"))
    for i in range(6):
        d = st.new_folder()
        play(dir=d, id=str(i), video="play.mkv" if i % 2 else str(home / "x.mp4")).save()
    st.prune(2)
    left = [p.id for p in st.all()]
    assert left == ["5", "4", "3", "2"]


def test_make_from_game_button(rig, app, monkeypatch):
    c, g, root = rig
    jobs = []

    class Job:
        def __init__(self, play, layout, edit, progress=None, **kw):
            self.play, self.progress = play, progress
            jobs.append(self)

        def run(self):
            self.progress(0.5)
            from enso_reels.render import Made
            return Made(str(root), "", "", "", 1.0)

        def cancel(self):
            pass
    monkeypatch.setattr(ctl_mod, "Job", Job)
    play_one(app, c, g)
    g.say("make")
    assert wait(app, lambda: any(m.get("state") == "done" for m in g.got))
    assert jobs[0].play.title == "곡"
    assert [m["state"] for m in g.got if m["e"] == "make"][0] == "work"
    assert c.store.all()[0].made == str(root)


def test_second_game_does_not_stop_the_first(rig, app):
    c, g, _root = rig
    play_one(app, c, g, clear=False)
    other = Game(app, c.server._srv.serverPort())
    other.say("hello", pid=2, hwnd="3", win=[1280, 720, 0], game="0.7.1")
    assert wait(app, lambda: other.s.state() == QTcpSocket.SocketState.UnconnectedState)
    assert c.recording and c.server.hello["pid"] == 1


def test_lost_connection_midplay_drops_recording(rig, app):
    c, g, root = rig
    play_one(app, c, g, clear=False)
    g.s.abort()
    assert wait(app, lambda: c.take is None and not os.listdir(root))


# ------------------------------------------------------------ 릴스
@pytest.mark.parametrize("kind", [BASIC, FILL])
def test_reel_file(app, tmp_path, kind):
    from enso_reels.render import COVER_NAME, INTRO_NAME, Job
    p = fake_play(str(tmp_path), 3.0, "640x360")
    p.pauses = [[1.2, 1.6]]
    seen = []
    made = Job(p, Layout(kind=kind), out_dir=str(tmp_path / "out"), progress=seen.append).run()
    pr = media.probe(made.video)
    want = total(Edit.auto(p).segments(p)) + HOLD
    assert (pr.width, pr.height, round(pr.fps)) == (1080, 1920, 60) and pr.has_audio
    assert pr.duration_ms / 1000 == pytest.approx(want, abs=0.04)
    assert sorted(os.listdir(made.folder)) == sorted([COVER_NAME, INTRO_NAME, os.path.basename(made.video)])
    assert seen[0] == 0 and seen[-1] == 1.0
    assert media.probe(made.cover).width == 1080


@pytest.mark.parametrize("look", [dict(rear=PLAY), dict(kind=FILL)])
def test_numbers_in_the_reel_are_on_time(app, tmp_path, look):
    """장면마다 그 시간의 숫자다. 자른 곳 뒤에서도, 멈춰 둔 마지막 화면에서도."""
    from enso_reels.render import Job
    p = fake_play(str(tmp_path), 4.0, "320x180", dark=True)
    counting_movie(str(tmp_path / "movie.mp4"), 4.0)
    p.movie, p.back = "movie.mp4", {"kind": "movie", "amount": 0.0}
    p.events = [[0.5 + i * 0.13, i, 0, 0, 0, 0, i, i, 100.0, 5] for i in range(1, 19)]
    e = Edit(start=0.61, end=2.6, cuts=[[1.2, 1.517]], fade_out=0, hold=0.4)
    segs = e.segments(p)
    lay = Layout(hide=["dp", "acc"], panel_alpha=1.0, **look)
    made = Job(p, lay, e, out_dir=str(tmp_path / "out")).run()
    assert not made.note
    r = Rolling(panel.Info.of(p, lay), lay, p, segs)
    h, w = (n // 2 * 2 for n in r.alpha.shape)
    raw = media._run([media._bin("ffmpeg"), "-v", "error", "-i", made.video, "-vf",
                      f"crop={w}:{h}:{r.x}:{r.y},format=gray,scale=out_range=pc", "-f", "rawvideo", "-"]).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(float)
    assert len(f) == sum(frame_counts(segs)) + 24
    want = [r.draw(i / 60)[:h, :w].astype(float) for i in range(len(f) + 1)]
    moving = [i for i in range(1, len(f)) if min(np.abs(want[i] - want[j]).mean() for j in (i - 1, i + 1)) > 0.3]
    assert len(moving) > 60 and moving[-1] > sum(frame_counts(segs)) + 3
    for i in moving:
        seen = (f[i] - 17) * 255 / 238                       # 인포 창 바탕색 위의 흰 글자
        assert np.argmin([np.abs(seen - want[j]).mean() for j in (i - 1, i, i + 1)]) == 1, i


def test_reel_without_recorded_sound_uses_level_song(app, tmp_path):
    p = fake_play(str(tmp_path), 3.0, "320x180")
    song = str(tmp_path / "song.wav")
    t = np.arange(2 * 48000) / 48000
    write_wav(song, np.repeat(np.sin(2 * np.pi * 300 * t)[:, None] * 0.3, 2, axis=1))
    silent = str(tmp_path / "silent.mkv")
    media._run([media._bin("ffmpeg"), "-v", "error", "-i", p.video_path, "-an", "-c", "copy", silent])
    os.replace(silent, p.video_path)
    p.has_audio, p.chart["song"] = False, song
    assert audio.add_level_song(p) and p.has_audio
    a = np.abs(audio.decode(p.video_path)[:, 0])
    first = np.argmax(a > 0.05) / audio.RATE
    assert first == pytest.approx(p.song_start, abs=0.01)


# ------------------------------------------------------------ 플레이 뒤의 배경
def test_dim_is_how_much_to_add():
    b = Backdrop(movie="m", photo="p")
    assert b.gains(70) == {MOVIE: pytest.approx(0.3)} and b.gains(100) == {}
    assert Backdrop(photo="p").gains(70) == {PHOTO: pytest.approx(0.3)}
    # 게임에 이미 보이던 만큼은 뺀다 (뺄 것이 먼저)
    b.shown, b.shown_kind = 0.2, PHOTO
    assert list(b.gains(70).items()) == [(PHOTO, -0.2), (MOVIE, pytest.approx(0.3))]
    b.movie = ""
    assert [b.gains(d).get(PHOTO, 0) for d in (70, 80, 90)] == [pytest.approx(0.1), 0, pytest.approx(-0.1)]


def test_background_sits_like_in_the_game():
    b = Backdrop(photo="p")
    r = b.part(PHOTO, 1000, 1000, 16 / 9)                    # 화면을 꽉 채우고 1.1배
    assert (r.width(), r.height()) == (pytest.approx(1000 / 1.1), pytest.approx(562.5 / 1.1))
    assert (r.center().x(), r.center().y()) == (pytest.approx(500), pytest.approx(500))
    r = b.part(MOVIE, 1920, 1080, 16 / 9, (0.25, 0, 0.5, 1))
    assert r.getRect() == (480, 0, 960, 1080)


def test_mixing_keeps_notes_and_changes_only_the_background():
    under, note = np.array([200, 100, 40.0]), np.array([240, 255, 90.0])
    img = QImage(3, 1, QImage.Format.Format_RGB32)
    for x, a in enumerate((0.0, 0.5, 1.0)):                  # 배경만, 반투명한 노트, 노트
        img.setPixelColor(x, 0, QColor(*[round(v) for v in a * note + (1 - a) * under * 0.2]))
    pic = QImage(3, 1, QImage.Format.Format_RGB32)
    pic.fill(QColor(200, 100, 40))
    backdrop.mix(img, backdrop.light(pic, 0.3 - 0.2), 0.2)
    got = [QColor(img.pixel(x, 0)).getRgb()[:3] for x in range(3)]
    assert np.abs(got[0] - under * 0.3).max() <= 1 and got[2] == (240, 255, 90)
    assert np.abs(got[1] - (note * 0.5 + under * 0.15)).max() <= 3


def test_brightness_behind_the_play():
    """플레이 영상을 뒤에 깔 때: 어둡게 깐 배경은 밝히고, 환한 배경은 어둡게."""
    b = Backdrop(movie="m")
    assert rear.gain(Layout(dim=70), b) == pytest.approx(1.5) and rear.gain(Layout(dim=0), b) == pytest.approx(0.45)
    assert rear.gain(Layout(dim=100), b) == 1.5 and rear.gain(Layout(backdrop=False), b) == 1.5
    assert rear.gain(Layout(), Backdrop(fits=False, shown=0.9)) == pytest.approx(0.5)
    assert [rear.kind(Layout(rear=MOVIE), x) for x in (b, Backdrop(photo="p"), None)] == [MOVIE, PHOTO, PHOTO]
    assert rear.kind(Layout(kind=FILL, rear=PLAY), b) == ""


def test_choosing_the_background(app, tmp_path):
    p = fake_play(str(tmp_path), 3.0, "320x180", dark=True)
    pic = QImage(320, 180, QImage.Format.Format_RGB32)
    pic.fill(QColor("orange"))
    pic.save(str(tmp_path / "cover.png"))
    assert not backdrop.look(p).fits                         # 깔 것이 없다
    p.cover = "cover.png"
    b = backdrop.look(p)                                     # 까맣게 치던 녹화
    assert b.gains(70) == {PHOTO: pytest.approx(0.3)} and b.until == pytest.approx(p.clear, abs=0.02)
    p.back = {"kind": "photo", "amount": 0.2, "sway": False}
    assert backdrop.look(p).gains(70) == {PHOTO: pytest.approx(0.1)}
    for back in ({"kind": "photo", "amount": 0.2, "sway": True}, {"kind": "other", "amount": 0.2},
                 {"kind": "movie", "amount": 0.08}, {"kind": "photo", "amount": 1.0}):
        p.back = back                                        # 무엇이 보이는지 정확히 모르면 녹화한 그대로
        b = backdrop.look(p)
        assert b.gains(70) == {} and b.shown == back["amount"]
    p.back = {"kind": "photo", "amount": 0.0}
    (tmp_path / "movie.ogv").write_bytes(b"broken")
    p.movie = "movie.ogv"
    assert backdrop.look(p).gains(70) == {PHOTO: pytest.approx(0.3)}
    lavfi(str(tmp_path / "movie.mp4"), 1.0, "color=s=64x36:r=30")
    p.movie = "movie.mp4"
    b = backdrop.look(p)
    assert b.gains(70) == {MOVIE: pytest.approx(0.3)} and b.size == (64, 36) and b.length == pytest.approx(1.0, abs=0.05)
    os.makedirs(tmp_path / "b")
    bright = fake_play(str(tmp_path / "b"), 3.0, "320x180")
    bright.cover = str(tmp_path / "cover.png")
    b = backdrop.look(bright)                                # 배경이 있는 채로 따로 녹화한 영상
    assert b.gains(70) == {} and b.shown > 0.5 and b.photo


def counting_movie(path, seconds):
    """장면 번호를 2진수 막대로 그린 영상 (1초에 30장)."""
    lavfi(path, seconds, "nullsrc=s=160x90:r=30,geq=lum='16+219*mod(floor(N/pow(2,floor(X/20))),2)':cb=128:cr=128",
          "-pix_fmt", "yuv420p", *(("-c:v", "libtheora", "-q:v", "8") if path.endswith("ogv") else ("-c:v", "libx264")))


def luma(path, x, y, w, h):
    """영상 한 부분의 밝기를 저장된 그대로 16~235 로 (장, 줄, 칸). ffmpeg 로 0~255 로 바꾸면 버전마다 다르게 반올림된다."""
    r = media._run([media._bin("ffmpeg"), "-v", "error", "-i", path, "-vf", f"extractplanes=y,crop={w}:{h}:{x}:{y}",
                    "-f", "rawvideo", "-"])
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w)


@pytest.mark.parametrize("ext,behind", [("ogv", PHOTO), ("mp4", MOVIE)])
def test_reel_shows_the_level_video_in_time(app, tmp_path, ext, behind):
    """까만 배경에서 친 녹화 → 곡에 맞는 장면이 dim 만큼 어둡게. 노트와 클리어 화면은 그대로. 뒷배경도 같은 장면."""
    from enso_reels.render import Job
    p = fake_play(str(tmp_path), 5.0, "320x180", dark=True)
    counting_movie(str(tmp_path / f"movie.{ext}"), 5.0)
    p.movie, p.back, p.rate = f"movie.{ext}", {"kind": "movie", "amount": 0.0}, 1.5
    p.song, p.pauses = [[0.6, 0.0], [2.2, 1.5]], [[1.6, 2.2]]
    e = Edit(start=0.2, end=5.0, cuts=[[2.895, 3.3]], fade_out=0, hold=0)
    made = Job(p, Layout(rear=behind, blur=0, shadow=0), e, out_dir=str(tmp_path / "out")).run()
    assert not made.note
    f = luma(made.video, *Layout().video_rect(p.aspect))     # 1080x608
    segs = e.segments(p)
    assert len(f) == sum(frame_counts(segs))
    until = round(rec_to_out(segs, p.clear) * 60)
    bars = (f[:until, 68:203].reshape(until, 135, 8, 135)[..., 34:101].mean(axis=(1, 3)) - 16) * 255 / 219
    assert np.abs(bars - np.where(bars > 38, 255 * 0.3, 0)).max() < 6
    got = (bars > 38) @ (1 << np.arange(8))
    want = [max(0, int((p.t_to_song(out_to_rec(segs, i / 60) - LATENCY)) * 30 + 1e-6)) for i in range(until)]
    late = got - np.array(want)
    assert np.abs(late).max() <= 1 and abs(late.mean()) < 0.6, late.tolist()
    assert f[:until, 277:331, 513:567].mean(axis=(1, 2)).min() > 233                                # 노트 (235)
    assert np.abs(f[until:].reshape(-1, 76, 8, 135, 8).mean(axis=(2, 4)) - 126).max() < 2           # 클리어 화면
    if behind == MOVIE:                                      # 영상 아래에 보이는 넷째·다섯째 막대가 같은 장면
        r = media._run([media._bin("ffmpeg"), "-v", "error", "-i", made.video, "-vf",
                        "crop=1080:100:0:1400,scale=54:1:flags=area,format=gray", "-f", "rawvideo", "-"])
        rows = np.frombuffer(r.stdout, np.uint8).reshape(-1, 54)[:until]
        assert np.array_equal(rows[:, 10:20].mean(axis=1) > 70, got >> 3 & 1 == 1)
        assert np.array_equal(rows[:, 32:42].mean(axis=1) > 70, got >> 4 & 1 == 1)


@pytest.mark.parametrize("shown,look", [
    (0.0, dict(dim=70)), (0.0, dict(dim=40, kind=FILL)), (0.2, dict(dim=90, blur=15, shadow=100, star_color=True)),
    (0.2, dict(dim=70, rear=PLAY)), (0.0, dict(dim=20, rear=PLAY, blur=0, panel={BASIC: [65, 700, 950]})),
    (0.0, dict(backdrop=False, rear=MOVIE, blur=30, accent="bg2")), (0.0, dict(rear=MOVIE, blur=100, shadow=0))])
def test_preview_looks_like_the_reel(app, tmp_path, shown, look):
    from enso_reels.canvas import Canvas
    from enso_reels.render import Job, grab_frame
    pic = str(tmp_path / "cover.png")
    lavfi(pic, 1, "testsrc=s=800x600", "-frames:v", "1")
    p = fake_play(str(tmp_path), 3.0, "1280x720", dark=True)
    p.cover, p.back = "cover.png", {"kind": "photo", "amount": shown, "sway": False}
    if look.get("rear") == MOVIE:
        p.movie = "movie.mp4"
        lavfi(p.path(p.movie), 3, "testsrc2=s=640x360:r=30", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "12")
    if shown:                                                # 게임이 사진을 흐리게 보여 주던 녹화
        img = QImage(pic)
        scene = backdrop.cut(img, Backdrop().part(PHOTO, 800, 600, p.aspect), 1280, 720)
        backdrop.pixels(scene)[..., :3] = backdrop.light(scene, shown)
        q = QPainter(scene)
        q.fillRect(568, 288, 144, 144, QColor("white"))
        q.end()
        scene.save(str(tmp_path / "scene.png"))
        r = media._run([media._bin("ffmpeg"), "-v", "error", "-y", "-loop", "1", "-r", "60", "-i", str(tmp_path / "scene.png"),
                        "-i", p.video_path, "-map", "0:v", "-map", "1:a", "-t", "3", "-vf",
                        "scale=out_color_matrix=bt709", "-colorspace", "bt709", "-c:v", "libx264", "-crf", "10", "-pix_fmt",
                        "yuv420p", "-c:a", "copy", str(tmp_path / "shown.mkv")])
        assert r.returncode == 0, r.stderr
        p.video = "shown.mkv"
    lay = Layout.from_dict(look)
    e = Edit(start=1.0, end=1.6, fade_out=0, hold=0)
    made = Job(p, lay, e, out_dir=str(tmp_path / "out")).run()
    assert not made.note
    at = 0.35                                                # 1.3초에 바뀐 숫자가 구르는 중
    reel = grab_frame(Play(video=made.video), at).scaledToWidth(540, Qt.TransformationMode.SmoothTransformation)
    cv = Canvas(p, lay)
    cv.resize(540, 960)
    cv.guides = False
    cv.set_segments(e.segments(p))
    cv.set_back(backdrop.look(p))
    cv.image, cv.t = grab_frame(p, 1 + at), 1 + at
    if p.movie:
        cv.under[MOVIE] = grab_frame(Play(video=p.path(p.movie)), int(p.t_to_song(1 + at - LATENCY) * 30) / 30)
    # pixels()는 QImage의 메모리를 빌린다. 배열을 복사할 때까지 원본을 살려 둔다.
    frames = [x.convertToFormat(QImage.Format.Format_RGB32) for x in (reel, cv.grab().toImage())]
    a, b = (backdrop.pixels(x)[..., :3].astype(int) for x in frames)
    assert a.shape == b.shape
    off = np.abs(a - b).max(axis=2)
    x, y, w, h = (v // 2 for v in panel.stats_box(cv.info, lay))
    assert off.mean() < 4.5 and off[y:y + h, x:x + w].mean() < 7, (off.mean(), off[y:y + h, x:x + w].mean())


# ------------------------------------------------------------ 창
def test_editor_changes_reach_the_reel(rig, app, tmp_path):
    from PySide6.QtCore import QPointF
    from enso_reels.editor import Editor
    c, _g, _root = rig
    d = tmp_path / "p"
    d.mkdir()
    p = fake_play(str(d), 4.0, "320x180")
    calls = []
    c.make = lambda play, edit=None, layout=None: calls.append((play, edit, layout))
    ed = Editor(c, p)
    ed.show()
    assert p.dir in c.busy
    ed.line.set_selection((1.0, 1.5))
    ed.cut_btn.click()
    ed.items["bpm"].setChecked(False)
    ed.volume.setValue(50)
    ed.back.dim.setValue(55)
    ed.canvas._move("panel", ed.lay.panel[BASIC], QPointF(-30, 40))
    ed._make()
    _play, edit, lay = calls[0]
    assert edit.cuts == [[1.0, 1.5]] and edit.volume == 0.5
    assert lay.hide == ["bpm"] and lay.panel[BASIC] == [35, 324, 950] and (lay.backdrop, lay.dim) == (True, 55)
    assert Layout.from_dict(c.settings.layout) == lay        # 다음 릴스에도 쓴다
    ed.high_len.setValue(5)
    ed._highlight()
    assert ed.edit.cuts == [] and ed.edit.start >= p.auto_range()[0]
    ed.close()
    app.processEvents()
    assert p.dir not in c.busy
    assert Play.load(str(d)).edit == p.edit


def test_playing_from_the_start_of_a_part_goes_forward(app, tmp_path):
    """구간의 처음이 1000분의 1초로 안 떨어져도 처음과 잘린 곳에서 되돌아가지 않는다. (드드드드 반복되던 버그)"""
    class Counted(Player):
        moves = 0

        def _send(self):
            before = self._sent
            super()._send()
            self.moves += self._sent != before

    fake_play(str(tmp_path), 3.0, "320x180")
    p = Counted(str(tmp_path / "play.mkv"))
    p.set_segments([(0.5004, 1.0), (1.5004, 2.5)])
    p.seek(0.5004)
    assert wait(app, lambda: p._ready and not p.seeking)
    seen = []
    p.moved.connect(seen.append)
    p.play()
    done = wait(app, lambda: p.t > 1.8, 8)
    p.close()
    assert done and p.moves == 2                    # 처음으로 한 번, 잘린 곳을 건너뛰느라 한 번
    assert seen == sorted(seen) and min(seen) == 0.5004


def test_main_window_lists_plays(rig, app):
    from enso_reels.window import MainWindow
    c, g, _root = rig
    w = MainWindow(c)
    assert not w.rows and not w.empty.isHidden()
    play_one(app, c, g)
    assert wait(app, lambda: len(w.rows) == 1)
    assert w.empty.isHidden()
    w.tray.hide()


def test_first_connection_with_enso_open_somewhere(app, home, monkeypatch):
    """처음 받은 PC: ENSO 가 켜져 있기만 하면 폴더를 안 골라도 연결되고, 다시 켜는 것까지 해 준다."""
    from enso_reels import window
    game = home / "게임" / "ENSO"
    game.mkdir(parents=True)
    exe = str(game / "enso.exe")
    open(exe, "wb").close()
    on, told, asked, clients = [], [], [], []
    monkeypatch.setattr(finder, "running", lambda: on[0] if on else None)
    monkeypatch.setattr(finder, "places", lambda: [])
    monkeypatch.setattr(finder, "close", lambda g: on.remove(g) or True)
    monkeypatch.setattr(finder, "start", lambda x: on.append(finder.Running(12, x, time.time() + 2)))
    monkeypatch.setattr(window, "tell", lambda _w, text, ok=True: told.append((text, ok)))
    monkeypatch.setattr(window, "ask", lambda _w, text, yes, no: asked.append(yes) or True)
    sv = server.BridgeServer(0)
    assert sv.listen()
    c = ctl_mod.Controller(Settings(out_dir=str(home / "out")), sv, Store(str(home / "rec")), OsuSource())
    monkeypatch.setattr(ctl_mod, "find_method", lambda *a: methods()[0])
    w = window.MainWindow(c)
    w.show()
    try:
        assert w.enso.state.text() == "ENSO 를 켜 주세요. 켜면 알아서 찾아요." and w.connect_btn.text() == "폴더 고르기"
        on.append(finder.Running(11, exe, time.time() - 50))
        assert wait(app, lambda: w.connect_btn.text() == "게임에 연결하기", 5)
        w.connect_btn.click()
        assert asked == ["다시 켜기"] and link.is_linked(str(game)) and not told
        assert Settings.load().game_dir == str(game) and Settings.load().linked
        assert wait(app, lambda: w.enso.state.text() == "ENSO 와 연결하는 중이에요", 5) and on[0].pid == 12
        assert not w.connect_btn.isVisible() and not w.enso.copy.isVisible()
        clients.append(Game(app, sv._srv.serverPort()))
        clients[0].say("hello", pid=12, hwnd="2", win=[1280, 720, 0], game="0.7.1")
        assert wait(app, lambda: "ENSO 연결됨" in w.enso.state.text(), 5)
        # 막혔을 때: 이유와 기록 복사 버튼
        monkeypatch.setattr(sv, "_game", None)
        on[0] = finder.Running(12, exe, time.time() - 1)
        monkeypatch.setattr(connection, "LOADING", 0.0)
        monkeypatch.setattr(connection, "TALKING", 0.0)
        monkeypatch.setattr(link, "ready_since", lambda _d: 1.0)
        w.refresh_status()
        assert "읽지 못했어요" in w.enso.state.text() and w.enso.copy.isVisible() and w.connect_btn.text() == "ENSO 다시 켜기"
        w.enso.copy.click()
        assert w.enso.copy.text() == "복사됨" and "enso.exe" in QApplication.clipboard().text()
        # 다른 폴더의 ENSO 를 고르면 그것을 연결한다 (켜져 있는 것은 그대로)
        other = home / "D" / "ENSO"
        other.mkdir(parents=True)
        (other / "enso.exe").write_bytes(b"")
        monkeypatch.setattr(window.QFileDialog, "getExistingDirectory", lambda *a: str(home / "D"))
        w.pick_and_connect()
        assert link.is_linked(str(other)) and told == [("연결했어요. 이제 ENSO 를 켜면 돼요.", True)] and len(asked) == 1
        told.clear()
        # ENSO 가 안 꺼지면 직접 하라고 한다
        monkeypatch.setattr(finder, "close", lambda g: False)
        w.connect_btn.click()
        assert wait(app, lambda: told, 5) and "직접 끈" in told[0][0]
    finally:
        w.tray.hide()
        w.hide()
        c.shutdown()
        sv.close()


def test_hidden_window_tells_when_enso_is_not_connected(rig, app, home, monkeypatch):
    from enso_reels import window
    c, _g, _root = rig
    monkeypatch.setattr(c.server, "_game", None)
    monkeypatch.setattr(finder, "running", lambda: finder.Running(5, str(home / "ENSO" / "enso.exe"), 1.0))
    w = window.MainWindow(c)
    shown = []
    monkeypatch.setattr(w.tray, "showMessage", lambda *a: shown.append(a[1]))
    w.refresh_status()
    assert not shown                                         # 연결한 적이 없으면 조용히
    c.settings.linked = True
    for _ in range(3):
        w.refresh_status()
    assert shown == ["ENSO 와 아직 연결되지 않았어요. 한 번만 하면 돼요."]
    w.tray.hide()


def test_settings_change_the_dim(rig, app, tmp_path):
    from enso_reels.window import MainWindow, SettingsDialog
    c, _g, _root = rig
    c.settings.layout = Layout(kind=FILL).to_dict()
    d = tmp_path / "p"
    d.mkdir()
    w = MainWindow(c)
    w.open_editor(fake_play(str(d), 3.0, "320x180"))
    s = SettingsDialog(w)
    assert s.back.on.isChecked() and s.back.dim.value() == 70
    s.back.dim.setValue(45)
    s.accept()
    assert Layout.from_dict(Settings.load().layout) == Layout(kind=FILL, dim=45)
    assert w.editors[0].lay.dim == 45                        # 열려 있는 편집 창에도
    s = SettingsDialog(w)
    s.back.on.setChecked(False)
    s.accept()
    assert not Layout.from_dict(c.settings.layout).backdrop
    w.editors[0].close()
    w.tray.hide()


def test_look_choices_reach_the_reel(rig, app, tmp_path):
    from enso_reels.editor import Editor
    from enso_reels.window import MainWindow, SettingsDialog
    c, _g, _root = rig
    d = tmp_path / "p"
    d.mkdir()
    p = fake_play(str(d), 3.0, "320x180")
    p.chart["colors"] = ["#ff8844", "#30e0a0"]
    pic = QImage(64, 64, QImage.Format.Format_RGB32)
    pic.fill(QColor("#c02030"))
    pic.save(str(d / "cover.png"))
    p.cover = "cover.png"
    calls = []
    c.make = lambda play, edit=None, layout=None: calls.append(layout)
    w = MainWindow(c)
    w.open_editor(p)
    ed = w.editors[0]
    assert isinstance(ed, Editor) and [k for k, x in ed.swatches.items() if x.isChecked()] == ["note1"]     # 자동으로 고른 색
    ed.swatches["bg1"].click()
    assert [k for k, x in ed.swatches.items() if x.isChecked()] == ["bg1"]
    assert ed.canvas.info.accent == ed.swatches["bg1"].color
    ed.star.setChecked(True)
    next(b for b in ed.rear.kinds.buttons() if b.kind == PLAY).click()
    ed.rear.blur.setValue(20)
    ed.rear.shadow.setValue(80)
    ed._make()
    want = Layout(accent="bg1", star_color=True, rear=PLAY, blur=20, shadow=80)
    assert calls == [want] and Layout.from_dict(c.settings.layout) == want       # 다음 릴스에도
    next(b for b in ed.kinds.buttons() if b.kind == FILL).click()
    assert not ed.rear.blur.isEnabled() and ed.rear.shadow.isEnabled()           # 뒤가 안 보이는 배치
    next(b for b in ed.kinds.buttons() if b.kind == BASIC).click()
    s = SettingsDialog(w)                                                        # 설정 창에서 바꾸면 열린 편집 창에도
    assert s.rear.kinds.checkedButton().kind == PLAY and s.star.isChecked()
    next(b for b in s.rear.kinds.buttons() if b.kind == MOVIE).click()
    s.star.setChecked(False)
    s.accept()
    assert ed.lay == Layout.from_dict(c.settings.layout) == Layout(accent="bg1", rear=MOVIE, blur=20, shadow=80)
    ed._use_accent("")
    assert ed.canvas.info.accent.name() == panel.accent_choices(p)["note1"]
    ed._reset_look()
    assert ed.lay == Layout()
    ed.close()
    w.tray.hide()


def test_reel_is_made_even_if_the_background_fails(app, tmp_path, monkeypatch):
    from enso_reels.render import Job
    monkeypatch.setattr(rear, "lay", lambda g, *a: g.add("[없는것]null[rear0]"))
    p = fake_play(str(tmp_path), 2.0, "320x180")
    made = Job(p, Layout(rear=PLAY), out_dir=str(tmp_path / "out")).run()
    assert made.note.startswith("배경을 깔지 못함") and media.probe(made.video).has_video


def test_cancel_stops_at_once(app, tmp_path):
    from enso_reels.render import Cancelled, Job
    p = fake_play(str(tmp_path), 8.0, "1280x720")
    job = Job(p, Layout(), out_dir=str(tmp_path / "out"), progress=lambda x: x > 0.09 and job.cancel())
    t = time.monotonic()
    with pytest.raises(Cancelled):
        job.run()
    assert time.monotonic() - t < 15 and job._p.poll() is not None and not os.path.exists(str(tmp_path / "out"))


def test_import_other_recording(app, home, tmp_path):
    """따로 녹화한 영상 + ensz → DP 없는 릴스."""
    from enso_reels.import_dialog import play_from_video
    from enso_tool.level import Level, MediaFile
    rng = np.random.default_rng(5)
    song = np.repeat(np.convolve(rng.normal(size=6 * 8000), np.ones(5) / 5, "same"), 6)[:, None].repeat(2, 1) * 0.4
    write_wav(str(tmp_path / "s.wav"), song)
    lv = Level.from_audio(MediaFile("audio.wav", (tmp_path / "s.wav").read_bytes()), title="곡", mapper="나")
    name = lv.add_empty_diff("easy")
    rec = np.concatenate([np.zeros((2 * 48000, 2)), song])
    write_wav(str(tmp_path / "r.wav"), rec)
    video = str(tmp_path / "v.mp4")
    r = media._run([media._bin("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "color=s=320x180:r=30", "-i",
                    str(tmp_path / "r.wav"), "-shortest", "-c:v", "libx264", "-c:a", "aac", video])
    assert r.returncode == 0, r.stderr
    folder = Store(str(tmp_path / "rec")).new_folder()
    p = play_from_video(video, lv, name, folder, "@나")
    assert not p.has_stats and p.song_start == pytest.approx(2.0, abs=0.06)
    assert p.video_path == video and "@나" in p.intro


# ------------------------------------------------------------ 언어
HANGUL = re.compile("[가-힣]")


@pytest.fixture
def styled(app):
    """프로그램과 같은 글꼴과 모양. 끝나면 되돌린다."""
    font = app.font()
    ui.apply_style(app)
    yield
    lang.use("ko")
    app.removeTranslator(app.findChild(ui._QtTexts))
    app.setStyleSheet("")
    app.setFont(font)


def korean(path) -> set[str]:
    """코드에 있는 한국어 글. 설명글과 기록(log)에만 남는 글은 뺀다."""
    tree, skip = ast.parse(open(path, encoding="utf-8").read()), set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant):
            skip.add(n.value)
        elif isinstance(n, ast.Call) and getattr(n.func, "attr", "") in ("log", "note", "_note", "_end"):
            skip.update(ast.walk(n))
    return {n.value for n in ast.walk(tree) if n not in skip and isinstance(n, ast.Constant)
            and isinstance(n.value, str) and HANGUL.search(n.value)}


def test_every_text_is_translated():
    here = os.path.dirname(lang.__file__)
    quiet = {"lang.py", "recorder.py", "wasapi.py", "selftest.py", "report.py", "osu_web.py"}       # 번역표와, 기록에만 남는 글
    used = set().union(*(korean(os.path.join(here, f)) for f in os.listdir(here)
                         if f.endswith(".py") and f not in quiet)) - {"배경을 깔지 못함: ", "배경을 못 읽음: ",
                                                                    "tosu 가 들어 있지 않음", "비어 있는 통로가 없음",
                                                                    "저장 공간이 모자람", "모르는 서버", "윈도우에서만 저장할 수 있음",
                                                                    "자격 증명을 저장하지 못함 ("}
    assert used <= lang.TEXTS.keys(), used - lang.TEXTS.keys()
    tool = korean(media.__file__) | korean(level.__file__) | {"ffmpeg 를 찾지 못했어요. 프로그램 폴더에 ffmpeg.exe 가 있어야 해요."}
    assert lang.TEXTS.keys() <= used | tool, lang.TEXTS.keys() - used - tool    # 안 쓰는 글
    for ko, both in lang.TEXTS.items():
        for text in both:
            assert text and not HANGUL.search(text), ko
            assert re.findall(r"{\w+}", text) == re.findall(r"{\w+}", ko) and text.endswith(" ") == ko.endswith(" "), ko
    src = open(paths.data_file("bridge", link.SCRIPT), encoding="utf-8").read()
    assert json.loads(re.search(r'"texts": ({.*?})', src).group(1)) == link.texts()


def test_errors_keep_their_details(styled):
    lang.use("en")
    assert lang.tr_error("영상을 만들지 못했어요. x264: 오류 3") == "Couldn't make the video. x264: 오류 3"
    assert lang.tr_error(RuntimeError("Permission denied")) == "Permission denied"
    assert lang.tr("릴스 만드는 중… {n}%", n=45) == "Making the reel… 45%"
    lang.use("??")                                           # 모르는 언어가 적혀 있으면 한국어
    assert lang.now() == "ko" and lang.tr("설정") == "설정"


def said(*windows) -> list[str]:
    """창에 보이는 글과 도움말."""
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)          # 지운 줄은 빼고
    out = [w.windowTitle() for w in windows]
    for w in (x for win in windows for x in win.findChildren(QWidget) if x.window() is win):
        out += [getattr(w, f)() for f in ("text", "suffix", "toolTip") if callable(getattr(w, f, None))]
    return [t for t in out if t]


def test_language_changes_everywhere_at_once(rig, app, tmp_path, monkeypatch, styled):
    from enso_reels.window import MainWindow, SettingsDialog
    c, g, _root = rig
    monkeypatch.setattr(link, "is_linked", lambda _d: True)
    os.makedirs(paths.game_user_dir())
    play_one(app, c, g, chart={**CHART, "title": "Song"})
    d = tmp_path / "p"
    d.mkdir()
    p = fake_play(str(d), 3.0, "320x180")
    p.chart["title"] = "Song"
    w = MainWindow(c)
    w.open_editor(p)
    ed = w.editors[0]
    ed.line.set_selection((1.0, 1.5))
    first = said(w, ed, SettingsDialog(w))
    for code in ("en", "id", "ko"):
        s = SettingsDialog(w)
        s.lang.setCurrentIndex(s.lang.findData(code))
        s.accept()
        assert Settings.load().lang == code
        texts = said(w, ed, SettingsDialog(w)) + [a.text() for a in w._menu.actions()]
        assert code == "ko" or not [t for t in texts if HANGUL.search(t) and not t.startswith("#")]     # 해시태그는 그대로
        assert {"en": "Make reel", "id": "Buat reel", "ko": "릴스로 제작"}[code] in texts
        with open(os.path.join(paths.game_user_dir(), link.CONFIG), encoding="utf-8") as f:
            assert json.load(f)["texts"] == link.texts()     # 프로그램이 꺼져 있을 때 게임 안에 보일 글
        assert wait(app, lambda: g.got[-1].get("texts") == link.texts())
    assert said(w, ed, SettingsDialog(w)) == first
    ed.close()
    w.tray.hide()


def cut_off(win) -> list[str]:
    """자리가 모자라서 잘린 글."""
    out = []
    for w in (x for x in win.findChildren(QWidget) if x.isVisibleTo(win)):
        if isinstance(w, QScrollArea):
            out += ["스크롤 칸"] * (w.widget().minimumSizeHint().width() > w.viewport().width())
        elif isinstance(w, QAbstractSpinBox):
            room = w.findChild(QLineEdit).width() - 4
            out += [w.text()] * (w.fontMetrics().horizontalAdvance(w.text()) > room)
        elif isinstance(w, QAbstractButton) or isinstance(w, QLabel) and not w.wordWrap():
            out += [w.text()] * (w.sizeHint().width() > w.width())
    return out


@pytest.mark.parametrize("code", lang.LANGS)
def test_texts_fit(rig, app, tmp_path, monkeypatch, styled, code):
    from enso_reels import window
    from enso_reels.import_dialog import ImportDialog
    c, g, _root = rig
    lang.use(code)
    monkeypatch.setattr(window, "shows_border", lambda: True)
    play_one(app, c, g)
    d = tmp_path / "p"
    d.mkdir()
    p = fake_play(str(d), 3.0, "320x180")
    w = window.MainWindow(c)
    w.open_editor(p)
    ed = w.editors[0]
    ed.line.set_selection((1.0, 1.5))
    for x in (w, ed, window.SettingsDialog(w), ImportDialog(c, w)):
        x.show()
        x.resize(1, 1)                                       # 가장 작게 줄여도
        assert wait(app, lambda: x.width() < 1000 and not cut_off(x), 2), (type(x).__name__, x.size(), cut_off(x))
        x.hide()
    monkeypatch.setattr(c.server, "_game", None)             # 연결이 안 될 때: 긴 글 옆에 버튼 두 개
    for begin, do, stuck in (("ENSO 를 켜 주세요", "find", False), ("백신이나 VPN", "restart", True),
                             ("ENSO 가 연결 파일을", "restart", True)):
        st = connection.State("error", next(t for t in lang.TEXTS if t.startswith(begin)), do, stuck)
        monkeypatch.setattr(connection, "look", lambda *_a, st=st: st)
        w.refresh_status()
        w.show()
        assert wait(app, lambda: not cut_off(w) and w.enso.state.height() >= w.enso.state.heightForWidth(w.enso.state.width()), 2), \
            (st, w.size(), cut_off(w), w.enso.state.size(), w.enso.state.heightForWidth(w.enso.state.width()))
    for begin, kind in (("osu! 를 녹화할 수는", "error"), ("osu! 연결됨. 이 버전은", "on"), ("osu! 와 연결하지", "error")):
        text = lang.tr(next(t for t in lang.TEXTS if t.startswith(begin)))
        monkeypatch.setattr(c, "status", lambda game="enso", kind=kind, text=text: (kind, text) if game == "osu" else ("off", ""))
        w.refresh_status()
        assert w.osu.copy.isVisibleTo(w) is (kind == "error")
        assert wait(app, lambda: not cut_off(w) and w.osu.state.height() >= w.osu.state.heightForWidth(w.osu.state.width()), 2), (text, cut_off(w))
    ed.close()
    w.tray.hide()
