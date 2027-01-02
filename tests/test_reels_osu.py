"""ENSO 릴스의 osu! lazer 쪽: 기록 읽기, 숫자와 시각, tosu, 작은 창, 릴스.

data/osu_plays.json.gz 는 진짜 osu! lazer(2026.1231.0)와 tosu(4.27.0)에서 받은 다섯 판 (맵은 직접 만든 시험용)."""
import copy
import gzip
import json
import os
import pathlib
import re
import stat
import sys
import threading
import time
import types

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6.QtGui import QColor  # noqa: E402

from enso_reels import audio, controller as ctl_mod, finder, leveldata, osu, paths, popup, server, startup, tosu  # noqa: E402
from enso_reels.osu import OsuSource  # noqa: E402
from enso_reels.osu_data import Run, chart, mods, named, timeline  # noqa: E402
from enso_reels.panel import Info, accent_of  # noqa: E402
from enso_reels.play import OSU, OSU_RESULT_SECONDS, Edit, Play  # noqa: E402
from enso_reels.recorder import Method, methods, write_wav  # noqa: E402
from enso_reels.settings import Settings  # noqa: E402
from enso_reels.store import Store  # noqa: E402
from test_reels import FakeRecorder, app, home, wait  # noqa: E402, F401

with gzip.open(os.path.join(os.path.dirname(__file__), "data", "osu_plays.json.gz")) as f:
    PLAYS = json.load(f)
KEYS = ("300", "100", "50", "0", "geki", "katu", "sliderEndHits", "smallTickHits", "largeTickHits")
STACK = "📺 OsuScreenStack#217(depth:5) "
SONG = "Game-wide working beatmap updated to Nobody - Else - Second (Test) [Cut] (tester) [Insane [x]]"


def news(p: dict, row: list, files: str) -> dict:
    """적어 둔 한 줄 → tosu 가 보낸 모양."""
    _t, state, live, hits, combo, best, acc, pp, score, mode = row
    d = copy.deepcopy(p["last"])
    d["state"]["name"], d["beatmap"]["time"]["live"], d["folders"]["songs"] = state, live, files
    d["play"] |= {"hits": dict(zip(KEYS, hits)), "combo": {"current": combo, "max": best}, "accuracy": acc,
                  "pp": {"current": pp}, "score": score, "mode": {"number": mode}}
    return d


class Osu:
    """osu! 인 척: 기록을 적고 tosu 의 소식을 보낸다."""

    def __init__(self, folder, monkeypatch, pop=None):
        self.on, self.front, self.t, self.got, self.src = True, True, 1000.0, [], None
        self.data, self.files = paths.osu_dir(), str(folder / "files")
        os.makedirs(os.path.join(self.data, "logs"))
        os.makedirs(self.files)
        game = finder.Running(7, str(folder / "osu!" / "osu!"), time.time())
        monkeypatch.setattr(finder, "osu", lambda: game if self.on else None)
        monkeypatch.setattr(finder, "window", lambda pid: (5, 1280, 720))
        monkeypatch.setattr(finder, "front", lambda: 7 if self.front else 1)
        monkeypatch.setattr(finder, "ended", lambda r, s, kill=False: not self.on)
        monkeypatch.setattr(osu, "time", types.SimpleNamespace(perf_counter=lambda: self.t, monotonic=time.monotonic))
        self.path = os.path.join(self.data, "logs", f"{int(game.started)}.runtime.log")
        self.log(STACK + "entered MainMenu#31")
        self.src = OsuSource(pop)
        self.src.message.connect(self.got.append)

    def log(self, *lines: str) -> None:
        with open(self.path, "a", encoding="utf-8") as f:
            f.writelines(f"2027-01-01 13:07:52 [verbose]: {x}\n" for x in lines)
        if self.src is not None and self.src.log is not None:
            self.src.read()

    def go(self, *screens: str) -> None:
        """예: "entered SoloPlayer"."""
        self.log(*(f"{STACK}{x}#31" for x in screens))

    def play(self, name: str) -> None:
        p = PLAYS[name]
        what = [(t, 0, x) for t, x in p["log"]] + [(x[0], 1, x) for x in p["states"]] + [(t, 2, n) for t, n in p["notes"]]
        begin = self.t
        for t, kind, x in sorted(what, key=lambda w: w[:2]):
            self.t = begin + 1 + t
            if kind == 0:
                self.log(x)
            elif kind == 1:
                self.src.tosu.state.emit(news(p, x, self.files))
            else:
                self.src.tosu.notes.emit(x)

    def said(self) -> list[str]:
        return [d["e"] for d in self.got if d["e"] != "hello"]

    def last(self, what: str) -> dict:
        return next(d for d in reversed(self.got) if d["e"] == what)


@pytest.fixture
def game(app, home, monkeypatch):
    g = Osu(home, monkeypatch)
    g.src.look()
    yield g
    g.src.close()


def song_at(song: list, t: float, rate: float = 1.0) -> float:
    at, pos = [x for x in song if x[0] <= t][-1]
    return pos + (t - at) * rate


# ------------------------------------------------------------ 진짜 플레이
@pytest.mark.parametrize("name,acc,best,pp,counts", [
    ("pause", 61.23, 40, 9, [28, 31, 0, 3, 0]), ("hddt", 63.79, 57, 47, [29, 31, 0, 2, 2]),
    ("taiko", 93.65, 40, 27, [59, 0, 0, 4, 0]), ("catch", 92.75, 41, 2, [61, 0, 0, 2, 3]), ("mania", 42.83, 11, 0, [32, 2, 0, 43, 0])])
def test_numbers_are_those_of_the_results_screen(game, name, acc, best, pp, counts):
    game.play(name)
    assert game.said() == ["start", "clear"]
    c = game.last("clear")
    assert (c["acc"], c["max"], c["dp"], c["c"]) == (acc, best, pp, counts)
    hits = c["hits"]
    assert hits[-1][1] == counts and hits[-1][3:] == (best, acc, pp)
    assert all(a[0] < b[0] for a, b in zip(hits, hits[1:]))
    assert all(b[5] >= a[5] or sum(b[1][1:4]) > sum(a[1][1:4]) for a, b in zip(hits, hits[1:]))    # PP 는 틀려야 떨어진다


@pytest.mark.parametrize("name,rate", [("pause", 1.0), ("hddt", 1.5)])
def test_numbers_change_when_the_notes_are_hit(game, name, rate):
    """맵: 9초부터 0.25초마다 노트. 여섯째는 일부러 놓쳤다 (칠 수 있는 때가 지나야 놓친 것이 된다)."""
    game.play(name)
    c = game.last("clear")
    for a, b in zip([(0, [0] * 5, 0, 0, 0, 0), *c["hits"]], c["hits"][:12]):
        hit, missed = sum(b[1][:3]), b[1][3]
        new = hit > sum(a[1][:3])
        late = (song_at(c["song"], b[0], rate) - 9 - 0.25 * (hit - 1 + missed if new else 5)) / rate
        assert -0.01 < late < 0.05 if new else 0.1 < late < 0.25, (b, late)
        if missed > a[1][3]:
            assert b[2] <= 1 and b[5] < a[5] / 3                    # 콤보와 PP 가 같이 떨어진다


def test_song_position_through_intro_skip_and_pause(game):
    game.play("pause")
    c = game.last("clear")
    (_, p0), (t1, p1), (t2, p2) = c["song"]
    assert (p0, p1) == (0.0, 6.0) and abs(p2 - 14.04) < 0.05
    [(stop, again)] = c["pauses"]
    assert again == t2 and abs(stop - t1 - (p2 - p1)) < 0.05 and abs(again - stop - 3.67) < 0.05


def test_chart_comes_from_the_map_file(game):
    p = PLAYS["hddt"]["last"]["directPath"]
    os.makedirs(os.path.join(game.files, os.path.dirname(p["beatmapFile"])))
    with open(os.path.join(game.files, p["beatmapFile"]), "w", encoding="utf-8") as f:
        f.write("osu file format v14\n\n[General]\nAudioFilename: a.mp3\nPreviewTime: 12000\nMode: 0\n\n[Difficulty]\nSliderMultiplier:1.2\n\n"
                "[TimingPoints]\n0,500,4,1,0,60,1,0\n21000,300,4,1,0,60,1,0\n\n[Colours]\nCombo2 : 60,200,255\nCombo1 : 255,120,60\n"
                "SliderBorder : 1,2,3\n\n[HitObjects]\n" + "\n".join(f"256,192,{t},1,0" for t in (9000, 23925)))
    with open(os.path.join(game.data, "framework.ini"), "w") as f:
        f.write("ShowUnicode = True\n")
    game.play("hddt")
    c = game.last("clear")
    assert c["mods"] == {"name": "HDDT", "speed": 1.5, "pitch": False} and c["back"] == {"kind": "photo", "amount": 0.3, "movie": True, "blur": 0.0}
    k = c["chart"]
    assert (k["title"], k["source"], k["mapper"], k["diff"]) == ("두 번째 시험", "아무개", "tester", "Insane [x]")
    assert (k["bpm"], k["stars"], k["preview"], k["colors"]) == (120.0, 6.63, 12.0, ["#ff783c", "#3cc8ff"])
    assert abs(k["length"] - 14.925 / 1.5) < 1e-6 and k["bg"] == os.path.join(game.files, p["beatmapBackground"])


def test_play_without_tosu_still_has_its_name_and_song(game):
    for t, x in PLAYS["pause"]["log"]:
        game.t = 1000 + t
        game.log(x)
    c = game.last("clear")
    assert c["chart"] == {"title": "Else - Second (Test) [Cut]", "source": "Nobody", "mapper": "tester", "diff": "Insane [x]"}
    assert c["hits"] == [] and "dp" not in c and [p for _, p in c["song"]][:2] == [0.0, 6.0] and len(c["pauses"]) == 1


# ------------------------------------------------------------ 화면이 바뀌는 것
LOAD, PLAY = ("entered PlayerLoader",), ("suspended PlayerLoader", "entered SoloPlayer")
BACK = ("exit from SoloPlayer", "resume to PlayerLoader")
CLEAR = ("suspended SoloPlayer", "entered SoloResultsScreen")
OUT = ("exit from PlayerLoader", "resume to SoloSongSelect")


@pytest.mark.parametrize("screens,said", [
    ((*LOAD, *OUT), "start end"),                                                          # 준비 화면에서 나감
    ((*LOAD, *PLAY, *BACK, *OUT), "start end"),                                            # 그만두기
    ((*LOAD, *PLAY, *BACK, *PLAY), "start end start"),                                     # 다시 하기
    ((*LOAD, *PLAY, *CLEAR, "exit from SoloResultsScreen", "resume to SoloPlayer", *BACK, *OUT), "start clear leave"),
    ((*LOAD, *PLAY, *CLEAR, "exit from SoloResultsScreen", "resume to SoloPlayer", *BACK, *PLAY), "start clear leave start"),
    ((*LOAD, "suspended PlayerLoader", "entered ReplayPlayer", "entered SoloResultsScreen"), "start end"),     # 자동 플레이
    (("entered ReplayPlayerLoader", "entered ReplayPlayer", "entered SoloResultsScreen"), ""),                 # 리플레이 보기
    (("entered SoloResultsScreen", "exit from SoloResultsScreen"), ""),                                        # 순위에서 남의 결과 보기
    (("entered MultiplayerPlayerLoader", "suspended MultiplayerPlayerLoader", "entered MultiplayerPlayer",
      "suspended MultiplayerPlayer", "entered MultiplayerResultsScreen"), "start clear"),
    (("entered ScreenGameplay", "exit from ScreenGameplay"), "start end")])
def test_only_finished_plays_are_kept(game, screens, said):
    game.go(*screens)
    assert " ".join(game.said()) == said


def test_slow_retry_starts_a_new_play(game):
    """다시 하는데 준비 화면이 잠깐 보일 때."""
    game.go(*LOAD, *PLAY, *BACK)
    game.t += 0.1
    game.src.read()
    assert game.said() == ["start", "end"]                  # 그만둔 것일 수도 있다
    game.t += 0.1
    game.src.read()
    game.go(*PLAY)
    assert game.said() == ["start", "end", "start"]


def test_ranked_play_has_no_results_screen(game):
    game.go("entered ScreenGameplay")
    for row in PLAYS["pause"]["states"]:
        game.t += 0.1
        game.src.tosu.state.emit(news(PLAYS["pause"], [row[0], "play", *row[2:]], game.files))
    game.go("exit from ScreenGameplay")
    assert game.said() == ["start", "clear", "leave"]


def test_program_started_in_the_middle_of_a_play(app, home, monkeypatch):
    g = Osu(home, monkeypatch)
    g.log = lambda *lines: Osu.log.__get__(g)(*lines) if g.src.log else open(g.path, "a", encoding="utf-8").writelines(f"x [verbose]: {x}\n" for x in lines)
    g.log(SONG, f"{STACK}entered SoloPlayer#31")
    g.src.look()
    assert [d["e"] for d in g.got] == ["hello"] and g.got[0]["hwnd"] == 5 and g.src.map.startswith("Nobody - Else")
    g.go(*CLEAR, "exit from SoloResultsScreen")
    assert not g.said()                                     # 앞부분이 없어서 못 쓴다
    g.go(*LOAD)
    assert g.last("start")["chart"]["title"] == "Else - Second (Test) [Cut]"
    online = []
    g.src.online.connect(online.append)
    g.on = False
    g.src.look()
    assert online == [False] and not g.src.connected and g.src.game is None


def test_where_osu_writes_its_log(home):
    at = time.time()
    data, moved, exe = paths.osu_dir(), home / "옮긴 곳", home / "osu"
    game = finder.Running(1, str(exe / "osu!.exe"), at)
    for folder in (data, str(moved), str(exe)):
        os.makedirs(os.path.join(folder, "logs"))
    assert osu.find_log(game) == ""

    def put(folder, when, name="runtime"):
        path = os.path.join(str(folder), "logs", f"{int(when)}.{name}.log")
        open(path, "w").close()
        return path
    put(data, at - 500)                                     # 어제 것
    put(data, at, "performance")
    assert osu.find_log(game) == ""
    first = put(data, at + 1)
    assert osu.find_log(game) == first
    with open(os.path.join(data, "storage.ini"), "w", encoding="utf-8") as f:
        f.write(f"FullPath = {moved}\n")
    assert osu.find_log(game) == first                      # 옮긴 곳에는 아직 없다
    second = put(moved, at + 1)
    assert osu.find_log(game) == second
    (exe / "framework.ini").write_text("")                  # 설정을 실행 파일 옆에 두고 쓰는 사람
    third = put(exe, at)
    assert osu.find_log(game) == third


def test_mouse_moves_with_windows_only_if_chosen(tmp_path):
    def write(**kw):
        (tmp_path / "input.json").write_text(json.dumps({"InputHandlers": [
            {"$type": "osu.Framework.Input.Handlers.Keyboard.KeyboardHandler, osu.Framework", "UseRelativeMode": False},
            {"$type": "osu.Framework.Input.Handlers.Mouse.MouseHandler, osu.Framework", **kw}]}))
        return osu.free_mouse(str(tmp_path))
    assert not osu.free_mouse(str(tmp_path))
    assert not write() and not write(UseRelativeMode=True) and write(UseRelativeMode=False)
    (tmp_path / "input.json").write_text("{")
    assert not osu.free_mouse(str(tmp_path))


def test_seconds_written_in_other_languages(game):
    """나라 설정에 따라 소수점이 쉼표이고 빼기 표시가 다르다."""
    game.go(*LOAD, *PLAY)
    game.log("GameplayClockContainer seeking to \u22121500,5", "GameplayClockContainer seeking to ?", "GameplayClockContainer started via call to StartGameplayClock")
    game.go(*CLEAR)
    assert game.last("clear")["song"][0][1] == -1.5005


# ------------------------------------------------------------ 이름과 모드
def test_song_names_in_the_log():
    for text, want in (("A - B (me) [Hard]", ("B", "A", "me", "Hard")), ("A - B (TV Size) (me) [Hard [x]]", ("B (TV Size)", "A", "me", "Hard [x]")),
                       ("A - B [Cut] (me) [x] [y]", ("B [Cut]", "A", "me", "x] [y")), ("A - B [Hard]", ("B", "A", "", "Hard"))):
        assert named(text) == dict(zip(("title", "source", "mapper", "diff"), want)), text
    assert named(" ??? ") == {"title": "???"}


def test_mod_names_and_speeds():
    def m(*names, rate=1, **settings):
        return mods({"array": [{"acronym": x, "settings": settings} for x in names], "name": "".join(names), "rate": rate})
    assert mods({}) == m() == {"name": "", "speed": 1.0, "pitch": False}
    assert m("HD", "DT", rate=1.5) == {"name": "HDDT", "speed": 1.5, "pitch": False}
    assert m("DT", rate=1.3) == {"name": "DT 1.3x", "speed": 1.3, "pitch": False}
    assert m("HT", rate=0.75, adjust_pitch=True) == {"name": "HT", "speed": 0.75, "pitch": True}
    assert m("NC", rate=1.5)["pitch"] and m("DC", rate=0.75)["pitch"]


def test_map_without_a_preview_or_colors(tmp_path):
    d = copy.deepcopy(PLAYS["pause"]["last"])
    d["folders"]["songs"] = str(tmp_path)
    d["directPath"] = {"beatmapFile": "x", "beatmapBackground": "", "beatmapAudio": "a"}
    (tmp_path / "x").write_text("osu file format v14\n[General]\nPreviewTime: -1\n[TimingPoints]\n0,400,4,1,0,60,1,0\n[HitObjects]\n256,192,9000,1,0\n")
    c = chart(d, 1.0, False, {})
    assert (c["bpm"], c["colors"], c["bg"], c["title"]) == (150.0, [], "", "Second (Test) [Cut]") and abs(c["preview"] - 0.4 * 23.925) < 1e-6
    (tmp_path / "x").unlink()
    assert chart(d, 1.5, True, {})["bpm"] == 120 / 1.5              # 맵 파일을 못 읽으면 tosu 가 알려 준 것 (배속이 곱해져 있다)


def test_numbers_left_from_the_last_play_are_dropped():
    run, d = Run(), copy.deepcopy(PLAYS["pause"]["last"])
    run.add(1.0, d)                                                 # 앞 판의 마지막
    d["play"] |= {"hits": dict.fromkeys(KEYS, 0), "combo": {"current": 0, "max": 0}, "accuracy": 100, "pp": {"current": 0}, "score": 0}
    run.add(1.1, copy.deepcopy(d))
    run.count(1.1, 58)
    run.count(1.2, 0)
    d["play"] |= {"hits": {**dict.fromkeys(KEYS, 0), "300": 1}, "combo": {"current": 1, "max": 1}, "pp": {"current": 1.6}}
    run.count(1.55, 1)
    run.add(1.6, d)
    hits = run.finish({}, False)["hits"]
    assert hits == [(1.55, [1, 0, 0, 0, 0], 1, 1, 100.0, 2)]


def test_time_of_the_song_without_numbers():
    marks = [(1.05, "seek", 0.0), (1.05, "run", 0.0), (3.05, "seek", 6.0), (5.05, "stop", 0.0), (8.05, "run", 0.0)]
    song, pauses = timeline(marks, [], 2.0)                         # 배속 2: 2초 동안 곡은 4초 흐른다
    assert np.allclose(song, [(1.0, 0.0), (3.0, 6.0), (8.0, 10.0)]) and np.allclose(pauses, [[5.0, 8.0]])


# ------------------------------------------------------------ tosu
FAKE_TOSU = """#!{python}
import json, os, sys, time
from PySide6.QtCore import QCoreApplication, QTimer
from PySide6.QtNetwork import QHostAddress
from PySide6.QtWebSockets import QWebSocketServer
say = lambda text: print("\\x1b[32m00:00:01.2 \\u2503  INFO " + text, flush=True)
env = dict(x.strip().split("=", 1) for x in open("tosu.env"))
runs = open("runs.txt", "a+"); runs.write(env["SERVER_PORT"] + "\\n"); runs.flush(); runs.seek(0); n = len(runs.readlines())
how = open({how!r}).read()
if how == "busy" and n == 1:
    say("Server experienced an error: listen EADDRINUSE"); time.sleep(60)
if how == "crash" and n == 1:
    sys.exit(3)
app = QCoreApplication([])
srv = QWebSocketServer("x", QWebSocketServer.SslMode.NonSecureMode)
assert srv.listen(QHostAddress("127.0.0.1"), int(env["SERVER_PORT"]))
if how == "new": say("Failed to fetch offsets for 2027.101.0, report to devs")
socks = []
def come():
    s = srv.nextPendingConnection(); socks.append(s); path = s.requestUrl().path()
    s.textMessageReceived.connect(lambda t: open("asked.txt", "a").write(path + " " + t + "\\n"))
srv.newConnection.connect(come)
def tick():
    for s in socks:
        if s.requestUrl().path().endswith("precise"): s.sendTextMessage(json.dumps({{"hitErrors": [1, -2, 3]}}))
        else: s.sendTextMessage(json.dumps({{"client": "lazer", "folders": {{"songs": "" if how == "new" else "/files"}}, "state": {{"name": "play"}}}}))
t = QTimer(); t.timeout.connect(tick); t.start(20)
app.exec()
"""


@pytest.fixture
def fake_tosu(app, home, monkeypatch):
    how, exe = home / "how", home / "tosu"
    exe.write_text(FAKE_TOSU.format(python=sys.executable, how=str(how)), encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("ENSO_REELS_TOSU", str(exe))
    monkeypatch.setattr(tosu, "AGAIN", 20)
    made = []

    def start(what):
        how.write_text(what)
        t = tosu.Tosu()
        made.append(t)
        t.got, t.counts = [], []
        t.state.connect(t.got.append)
        t.notes.connect(t.counts.append)
        t.start()
        return t
    yield start
    for t in made:
        t.stop()


@pytest.mark.skipif(sys.platform == "win32", reason="윈도우에서는 exe 의 selftest 가 진짜 tosu 로 본다")
def test_tosu_is_started_and_read(fake_tosu, app):
    t = fake_tosu("ok")
    assert wait(app, lambda: t.live and t.got and t.counts), t.log
    assert t.got[0]["state"] == {"name": "play"} and t.counts[0] == 3 and not t.missing
    with open(os.path.join(paths.tosu_dir(), "tosu.env")) as f:
        env = dict(x.strip().split("=", 1) for x in f)
    assert env["ENABLE_AUTOUPDATE"] == "false" and env["OPEN_DASHBOARD_ON_STARTUP"] == "false" and env["SERVER_IP"] == "127.0.0.1"
    said = os.path.join(paths.tosu_dir(), "asked.txt")
    assert wait(app, lambda: os.path.isfile(said) and open(said).read().count("\n") == 2)
    with open(said) as f:
        asked = dict(x.split(" applyFilters:") for x in f.read().splitlines())
    assert json.loads(asked["/websocket/v2"]) == tosu.WANT and json.loads(asked["/websocket/v2/precise"]) == ["hitErrors"]
    t.stop()
    assert not t.live and t._p is None
    n = len(t.got)
    wait(app, lambda: False, 0.1)
    assert len(t.got) == n


@pytest.mark.skipif(sys.platform == "win32", reason="윈도우에서는 exe 의 selftest 가 진짜 tosu 로 본다")
@pytest.mark.parametrize("how", ["busy", "crash"])
def test_tosu_is_started_again(fake_tosu, app, how):
    """통로를 다른 프로그램이 가져갔거나 저절로 꺼졌을 때."""
    t = fake_tosu(how)
    assert wait(app, lambda: t.live), t.log
    with open(os.path.join(paths.tosu_dir(), "runs.txt")) as f:
        ports = f.read().split()
    assert len(ports) == 2


@pytest.mark.skipif(sys.platform == "win32", reason="윈도우에서는 exe 의 selftest 가 진짜 tosu 로 본다")
def test_osu_version_tosu_does_not_know_yet(fake_tosu, app):
    t = fake_tosu("new")
    assert wait(app, lambda: t.missing), t.log
    wait(app, lambda: False, 0.3)
    assert not t.live and not t.got                         # 빈 값을 숫자로 쓰지 않는다


def test_program_works_without_tosu(app, home):
    t = tosu.Tosu()
    t.start()
    assert wait(app, lambda: t.log) and "tosu 가 들어 있지 않음" in t.log[0]
    t.stop()


@pytest.mark.skipif(sys.platform == "win32", reason="윈도우에서는 exe 의 selftest 가 진짜 tosu 로 본다")
def test_osu_closes_and_opens_again(fake_tosu, app):
    t = fake_tosu("ok")
    for _ in range(3):
        t.stop()                                            # 켜는 사이에 (osu! 가 업데이트하느라 바로 다시 켜졌다)
        t.start()
    assert wait(app, lambda: t.live and t.got), t.log
    p = t._p
    t.stop()                                                # 읽는 중에
    assert p.poll() is not None and not t.live
    t.got.clear()
    t.start()
    assert wait(app, lambda: t.live and t.got) and t._p is not p, t.log


@pytest.mark.skipif(sys.platform == "win32", reason="윈도우에서는 exe 의 selftest 가 진짜 tosu 로 본다")
def test_tosu_that_comes_up_after_osu_has_closed_is_ended(fake_tosu, app, monkeypatch):
    made, real = [], tosu._open
    monkeypatch.setattr(tosu, "_open", lambda exe: (time.sleep(0.2), made.append(real(exe)), made[-1])[-1])
    t = fake_tosu("ok")
    t.stop()                                                # 켜는 사이에 osu! 를 껐다
    assert wait(app, lambda: made and made[0].poll() is not None) and t._p is None and not t._socks


def test_other_programs_are_not_started_with_qprocess():
    """QProcess 는 윈도우에서 다른 스레드가 켜던 ffmpeg 의 통로까지 물려준다: 그 ffmpeg 를 기다리는 쪽이 영영 기다리게 된다."""
    for f in pathlib.Path(tosu.__file__).parent.glob("*.py"):
        assert not re.search(r"^[^#]*\bQProcess\(|import .*\bQProcess\b", f.read_text(encoding="utf-8"), re.M), f.name


# ------------------------------------------------------------ 작은 창
@pytest.fixture
def pop(app, home, monkeypatch):
    monkeypatch.setattr(popup, "AFTER_LEAVE", 30)
    monkeypatch.setattr(popup, "AFTER_DONE", 60)
    p = popup.Popup()
    p.pressed_keys = []
    p.pressed.connect(p.pressed_keys.append)
    yield p
    p.off()


def test_popup_is_seen_only_over_osu(pop, app, home, monkeypatch):
    at = [7]
    monkeypatch.setattr(finder, "front", lambda: at[0])
    pop._timer.setInterval(5)
    pop.open({"pid": 7, "hwnd": 1, "win": [1920, 1080, 0]}, "방금 플레이 릴스로 제작")
    assert pop.isVisible() and pop.text == "방금 플레이 릴스로 제작" and pop.action == "make"
    screen = app.primaryScreen()
    k, r = screen.devicePixelRatio(), pop.geometry()
    assert abs(r.right() * k - (1920 - 30)) < 4 and abs(r.bottom() * k - (1080 - 120)) < 4
    at[0] = 1                                               # 다른 창으로 갔다
    assert wait(app, lambda: not pop.isVisible(), 1)
    at[0] = 7
    assert wait(app, pop.isVisible, 1)
    pop.press()
    assert pop.pressed_keys == ["make"]
    pop.tell("work", "릴스 만드는 중... 10%", "")
    pop.press()                                             # 만드는 동안은 안 눌린다
    pop.leave()
    wait(app, lambda: False, 0.1)
    assert pop.isVisible() and pop.pressed_keys == ["make"]         # 결과 화면에서 나가도 다 만들 때까지는 보인다
    pop.tell("done", "릴스 완성", "open")
    pop.press()
    assert pop.pressed_keys == ["make", "open"] and wait(app, lambda: not pop.isVisible(), 1)


def test_popup_goes_away_after_the_results_screen(pop, app, monkeypatch):
    monkeypatch.setattr(finder, "front", lambda: 7)
    win = {"pid": 7, "hwnd": 1, "win": [1280, 720, 0]}
    pop.open(win, "x")
    pop.leave()
    assert pop.isVisible() and wait(app, lambda: not pop.isVisible(), 1)
    pop.press()
    assert not pop.pressed_keys
    from PySide6.QtCore import Qt
    for click in (False, True):
        pop.open(win, "x", click)
        assert bool(pop.windowFlags() & Qt.WindowType.WindowTransparentForInput) is not click
        assert pop.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus


# ------------------------------------------------------------ 녹화부터 릴스까지
@pytest.fixture
def rig(app, home, monkeypatch):
    monkeypatch.setattr(ctl_mod, "Recorder", FakeRecorder)
    monkeypatch.setattr(ctl_mod, "find_method", lambda *a: methods()[0])
    monkeypatch.setattr(ctl_mod, "OSU_RESULT_SECONDS", 0.05)
    FakeRecorder.made = []
    g = Osu(home, monkeypatch, popup.Popup())
    sv = server.BridgeServer(0)
    assert sv.listen()
    c = ctl_mod.Controller(Settings(out_dir=str(home / "out"), open_folder=False), sv, Store(str(home / "rec")), g.src)
    yield c, g
    c.shutdown()
    g.src.close()
    sv.close()


def test_play_started_while_the_way_to_record_is_being_found(rig, app, monkeypatch):
    c, g = rig
    found = threading.Event()
    monkeypatch.setattr(ctl_mod, "find_method", lambda *a: methods()[0] if found.wait(5) else None)
    g.src.look()
    g.go(*LOAD, *PLAY)
    assert not c.recording and c.status("osu")[0] == "wait"
    g.go(*BACK, *OUT, *LOAD, *PLAY)                                 # 그만두고 다른 판을 시작했다
    found.set()
    assert wait(app, lambda: c.recording) and len(FakeRecorder.made) == 1


def test_osu_play_becomes_a_reel(rig, app, home, monkeypatch):
    c, g = rig
    assert c.status("osu") == ("off", "osu! lazer 를 켜면 자동으로 녹화해요")
    g.src.look()
    assert wait(app, lambda: c.method is not None) and c.status("osu")[0] == "on" and c.status()[0] == "off"
    pic = os.path.join(g.files, PLAYS["hddt"]["last"]["directPath"]["beatmapBackground"])
    os.makedirs(os.path.dirname(pic))
    with open(pic, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
    g.go(*LOAD, *PLAY)
    assert c.recording and c.status("osu")[0] == "rec"
    g.go(*BACK, *OUT)
    assert not c.recording and FakeRecorder.made[-1].state == "cancel" and not c.store.all()

    real = time.perf_counter() - PLAYS["hddt"]["log"][-1][0] - 2        # 녹화기는 진짜 시각을 쓴다
    g.t = real
    g.play("hddt")
    assert g.src.popup.isVisible() and g.src.popup.text == "방금 플레이 릴스로 제작"
    assert wait(app, lambda: c.take.state == "saved"), c.log_lines
    [p] = c.store.all()
    assert (p.game, p.title, p.more, p.rate, p.result["dp"], p.cover) == ("osu", "Second (Test) [Cut]", " +HDDT", 1.5, 47, "cover.png")
    assert p.intro.splitlines()[-1] == "- **Insane [x] +HDDT**: **6.63★**" and "**BPM**: 180" in p.intro
    jobs = []

    class Job:
        def __init__(self, play, layout, edit, progress=None, **kw):
            jobs.append(play)
            self.progress = progress

        def run(self):
            self.progress(0.5)
            from enso_reels.render import Made
            return Made(str(home), "", "", "", 1.0)

        def cancel(self):
            pass
    monkeypatch.setattr(ctl_mod, "Job", Job)
    g.src.popup.press()
    assert wait(app, lambda: g.src.popup.action == "open") and jobs[0].game == "osu"
    assert g.src.popup.text == "릴스 완성 · 폴더 열기"


def test_small_window_waits_while_the_screen_itself_is_copied(rig, app, monkeypatch):
    """gdigrab 에는 녹화에서 빼 둔 창도 검은 상자로 찍힌다 (윈도우 2022 에서 본 것). 다른 방법에서는 바로 보인다."""
    c, g = rig
    monkeypatch.setattr(ctl_mod, "OSU_RESULT_SECONDS", 0.6)
    monkeypatch.setattr(ctl_mod, "find_method", lambda *a: Method("gdi-x264", "gdi", False, ()))
    g.src.popup._timer.setInterval(5)
    g.src.look()
    assert wait(app, lambda: c.method is not None)
    for capture, soon in (("gdi", False), ("wgc", True)):
        c.method = Method(capture, capture, False, ())
        g.t = time.perf_counter() - PLAYS["hddt"]["log"][-1][0]
        g.play("hddt")
        assert c.take.clear is not None and c.take.state == "rec"
        wait(app, lambda: False, 0.1)
        assert g.src.popup.isVisible() is soon and FakeRecorder.made[-1].state == "rec"
        assert wait(app, lambda: c.take.state == "saved", 5), c.log_lines
        assert wait(app, g.src.popup.isVisible, 1) and g.src.popup.action == "make"


def test_both_games_at_once_do_not_mix(rig, app):
    """ENSO 를 켜 둔 채로 osu! 를 할 때: 다른 게임에서 온 소식이 지금 판을 건드리지 않는다."""
    c, g = rig
    g.src.look()
    assert wait(app, lambda: c.method is not None)
    g.go(*LOAD, *PLAY)
    assert c.recording
    c.server.message.emit({"e": "end", "u": 0, "why": "quit"})
    c.server.online.emit(False)
    assert c.recording and c.take.game == "osu"
    g.on = False
    g.src.look()
    assert not c.recording


def test_connecting_to_osu_is_explained(rig, app, monkeypatch):
    c, g = rig
    monkeypatch.setattr(finder, "window", lambda pid: None)         # 내려 두었다
    g.src.look()
    assert c.status("osu") == ("wait", "osu! 와 연결하는 중이에요") and not g.src.connected
    g.src._since -= 1000
    assert c.status("osu")[0] == "wait"                             # 올릴 때까지 기다린다
    g.src._gone()
    os.remove(g.path)
    g.src.look()
    assert c.status("osu")[0] == "wait"
    g.src._since -= 30
    assert c.status("osu")[0] == "error" and "기록을 복사" in c.status("osu")[1]       # 기록이 없다
    monkeypatch.setattr(finder, "window", lambda pid: (5, 1280, 720))
    g.log("🎮 osu! 가 켜지는 중")
    g.src.look()
    assert c.status("osu")[0] == "wait" and not g.src.connected     # 켜지는 중에는 녹화 방법을 시험하지 않는다
    g.src._since -= 100
    assert c.status("osu")[0] == "error"                            # 기록의 모양이 바뀌어서 못 알아볼 때
    g.go("entered IntroTriangles")
    g.src.look()
    assert wait(app, lambda: c.method is not None) and c.status("osu")[0] == "on"
    g.src.tosu.missing = True
    assert c.status("osu")[0] == "on" and "이 버전은 아직 PP 를 못 읽어서" in c.status("osu")[1]
    g.src.tosu.missing = False
    assert "자동으로 녹화" in c.status("osu")[1]
    g.src.tosu._since -= tosu.SLOW                                  # 백신이 tosu 를 막은 것처럼 계속 못 읽을 때
    assert c.status("osu")[0] == "error" and "PP 를 못 읽어요" in c.status("osu")[1]
    g.src.tosu.live = True
    assert "자동으로 녹화" in c.status("osu")[1]


def test_taskbar_icon_is_left_alone_while_nothing_changes(rig, app, monkeypatch):
    """작업 표시줄이 바쁘면 아이콘을 바꾸는 데서 프로그램이 통째로 기다린다. 녹화하는 1초마다 그러면 안 된다."""
    from enso_reels.window import MainWindow
    c, _g = rig
    w, now = MainWindow(c), {"osu": ("on", "osu! 연결됨"), "enso": ("off", "")}
    monkeypatch.setattr(c, "status", lambda game="enso": now[game])
    tips = []
    monkeypatch.setattr(w.tray, "setToolTip", tips.append)
    for s in range(3):
        now["osu"] = ("rec", f"녹화 중 1:0{s}")
        w.refresh_status()
        assert w.osu.state.text() == f"녹화 중 1:0{s}"
    now["osu"] = ("on", "osu! 연결됨")
    w.refresh_status()
    assert [t.partition("\n")[2] for t in tips] == ["녹화 중", "osu! 연결됨"]
    w.tray.hide()


# ------------------------------------------------------------ 릴스의 모양, 소리, 길이
def osu_play(**kw) -> Play:
    p = Play(game=OSU, duration=40.0, rate=1.5, clear=30.0, song=[[2.0, 0.0]], chart={
        "title": "곡", "diff": "another_one", "bpm": 180.4, "stars": 6.129, "length": 20.0, "colors": []}, mods={"name": "HDDT", "speed": 1.5})
    p.events = [[10.0, 1, 0, 0, 0, 0, 1, 1, 100.0, 2]]
    p.__dict__.update(kw)
    return p


def test_panel_shows_what_osu_players_look_for(app):
    from enso_reels.layout import Layout
    i = Info.of(osu_play(), Layout(star_color=True))
    assert (i.points, i.diff, i.stars, i.bpm) == ("PP", "another_one +HDDT", "6.13", "271")     # 180.4 × 1.5 = 270.6
    assert Info.of(osu_play(chart={"stars": 9.3, "title": "x"}), Layout(star_color=True)).pill == QColor("black")
    assert Info.of(osu_play(mods={}, rate=1.0)).diff == "another_one"
    enso = Info.of(Play(chart={"title": "곡", "diff": "another_one", "bpm": 180.4, "stars": 6.129}, rate=1.5))
    assert (enso.points, enso.diff, enso.bpm) == ("DP", "Another One 1.5x", "270.6")


def test_accent_of_a_map_without_combo_colors_comes_from_its_photo(app, tmp_path):
    from PySide6.QtGui import QImage
    img = QImage(64, 64, QImage.Format.Format_RGB32)
    img.fill(QColor("#20c060"))
    img.save(str(tmp_path / "cover.png"))
    p = osu_play(dir=str(tmp_path), cover="cover.png")
    assert abs(accent_of(p, "").hsvHue() - QColor("#20c060").hsvHue()) < 12
    p.chart["colors"] = ["#ff3030"]
    assert accent_of(p, "").hsvHue() in range(0, 12)
    assert leveldata.osu_intro(osu_play(chart={"title": "곡", "diff": "x"}, mods={})) == "**Map Name**: 곡\n**Mapped By**: \n**Difficulty**:\n- **x**"


def test_reel_begins_at_the_play_or_after_the_skipped_intro():
    [(a, b)] = Edit.auto(osu_play()).segments(osu_play())
    assert a == 2.0 and abs(b - (30.0 + OSU_RESULT_SECONDS)) < 0.05
    skipped = osu_play(song=[[2.0, 0.0], [5.0, 12.0]])
    assert Edit.auto(skipped).segments(skipped)[0][0] == 5.0
    middle = osu_play(song=[[2.0, 0.0], [12.0, 40.0]])              # 노트를 친 뒤에 쉬는 곳을 건너뛴 것은 그대로 둔다
    assert Edit.auto(middle).segments(middle)[0][0] == 2.0


@pytest.mark.parametrize("pitch", [False, True])
def test_song_is_laid_where_it_played(tmp_path, pitch):
    """녹음된 소리가 없을 때 맵의 음원을 놓는 자리: 배속, 건너뛴 인트로, 일시정지."""
    n = audio.RATE
    a = np.zeros((n * 30, 2), np.float32)
    for s in (1, 11, 14):                                           # 곡의 1, 11, 14초에 '삑'
        a[n * s:n * s + n // 20] = 0.5 * np.sin(np.arange(n // 20) * 0.2)[:, None]
    write_wav(str(tmp_path / "song.wav"), a)
    p = osu_play(dir=str(tmp_path), has_audio=False, duration=14.0, clear=13.0, song=[[1.0, -0.75], [4.0, 9.0], [10.0, 12.0]], pauses=[[6.0, 10.0]],
                 mods={"name": "NC" if pitch else "DT", "speed": 1.5, "pitch": pitch})
    p.chart["song"] = str(tmp_path / "song.wav")
    out = np.abs(audio.source(p)[:, 0])
    for t in (1.5 + 1 / 1.5, 4 + 2 / 1.5, 10 + 2 / 1.5):
        near = out[int((t - 0.2) * n):int((t + 0.2) * n)]
        begin = np.argmax(near > 0.1) / n - 0.2
        assert near.max() > 0.2 and abs(begin) < 0.03, (t, begin, near.max())
    assert out[int(6.05 * n):int(9.95 * n)].max() < 1e-3            # 멈춘 동안은 조용하다


# ------------------------------------------------------------ 윈도우를 켤 때
def test_start_with_windows(monkeypatch):
    run = {}

    class Key:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    def delete(_k, name):
        if name not in run:
            raise FileNotFoundError(name)
        del run[name]
    reg = types.SimpleNamespace(HKEY_CURRENT_USER=1, REG_SZ=1, CreateKey=lambda _r, k: Key(), DeleteValue=delete,
                                SetValueEx=lambda _k, name, _z, _t, v: run.__setitem__(name, v))
    monkeypatch.setitem(sys.modules, "winreg", reg)
    startup.apply(True)
    assert not run                                                  # 소스에서 돌릴 때는 안 건드린다
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"D:\ENSO Reels\ENSO Reels.exe")
    startup.apply(False)                                            # 원래 없어도 된다
    startup.apply(True)
    assert run == {"ENSO Reels": r'"D:\ENSO Reels\ENSO Reels.exe" --tray'}
    startup.apply(False)
    assert not run
