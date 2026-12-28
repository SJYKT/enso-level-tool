"""ENSO 릴스: 시간 계산, DP, 연결, 녹화 흐름, 소리, 릴스 만들기."""
import json
import os
import re
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtNetwork import QTcpSocket  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from enso_reels import align, audio, dp, link, paths, server  # noqa: E402
from enso_reels import controller as ctl_mod  # noqa: E402
from enso_reels.layout import BASIC, FILL, H, W, Layout  # noqa: E402
from enso_reels.play import (HOLD, LATENCY, RESULT_SECONDS, Edit, Play, out_to_rec, rec_to_out, stat_changes,  # noqa: E402
                             total)
from enso_reels.recorder import Recorded, Target, methods, write_wav  # noqa: E402
from enso_reels.selftest import fake_play  # noqa: E402
from enso_reels.settings import Settings  # noqa: E402
from enso_reels.store import Store  # noqa: E402
from enso_reels.timeline import merge  # noqa: E402
from enso_reels.wasapi import join_packets  # noqa: E402
from enso_tool import media  # noqa: E402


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


def test_stat_changes_cover_whole_reel():
    p = play()
    p.events.insert(0, [0.5, 0, 0, 0, 0, 0, 0, 0, 0.0, 0])       # 게임은 첫 노트 전에 정확도 0 을 보낸다
    segs = Edit.auto(p).segments(p)
    ch = stat_changes(p, segs, hold=1.0)
    assert ch[0][0] == 0 and ch[0][2].acc == 100.0
    for (a, d, _), (b, _, _) in zip(ch, ch[1:]):
        assert a + d == pytest.approx(b)
    assert ch[-1][0] + ch[-1][1] == pytest.approx(total(segs) + 1.0)
    assert [s.dp for _, _, s in ch] == [0, 2, 5, 6, 9]
    assert ch[-1][2].acc == 75.0 and ch[-1][2].combo == 3       # 클리어 화면 값


def test_play_save_and_load(tmp_path):
    p = play(dir=str(tmp_path), id="x", edit={"start": 1, "end": 2, "cuts": []})
    p.save()
    q = Play.load(str(tmp_path))
    assert q == p


def test_merge_cuts():
    assert merge([[5, 6], [3, 1], [2, 4]]) == [[1, 4], [5, 6]]


# ------------------------------------------------------------ DP
def test_live_dp_rises_to_final():
    rng = np.random.default_rng(1)
    for _ in range(50):
        notes, stars = int(rng.integers(5, 900)), float(rng.uniform(1, 20))
        kinds = rng.choice(4, size=notes, p=[0.8, 0.1, 0.05, 0.05])
        counts, combo, best = [0] * 5, 0, 0
        for i, k in enumerate(kinds):
            counts[k] += 1
            combo = 0 if k == 3 else combo + 1
            best = max(best, combo)
            now = dp.live_dp(counts, i + 1, best, notes, stars)
            assert now <= dp.dp(100.0, notes, notes, stars)
        assert now == dp.dp(dp.accuracy(counts), best, notes, stars)
    assert dp.live_dp([0] * 5, 0, 0, 100, 5.0) == 0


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
    os.makedirs(paths.game_user_dir())
    assert link.write_script(True, False)
    cfg = json.load(open(os.path.join(paths.game_user_dir(), link.CONFIG), encoding="utf-8"))
    assert cfg["dp"] is False and cfg["port"] == server.PORT
    assert link.set_link(str(game), True) and link.is_linked(str(game))
    assert link.set_link(str(game), False) and not link.is_linked(str(game))
    assert os.listdir(game) == [link.EXE]                    # 게임 폴더에 아무것도 안 남는다
    assert not os.path.isfile(os.path.join(paths.game_user_dir(), link.SCRIPT))
    assert link.admin_main(["--link-on", str(home)]) == 2    # enso.exe 가 없는 폴더에는 안 쓴다


def test_bridge_matches_app():
    src = open(paths.data_file("bridge", link.SCRIPT), encoding="utf-8").read()
    assert float(re.search(r"RESULT_SECONDS := ([\d.]+)", src).group(1)) == RESULT_SECONDS
    assert int(re.search(r'"port": (\d+)', src).group(1)) == server.PORT
    assert link.SCRIPT.endswith(".gd") and src.startswith("extends Node")


# ------------------------------------------------------------ 배치
def test_layout_from_bad_settings():
    lay = Layout.from_dict({"kind": "?", "panel": {"basic": [1]}, "video": [], "focus": "x", "extra": 1})
    assert lay == Layout()
    assert Layout.from_dict(Layout(kind=FILL, hide=["dp"]).to_dict()).hide == ["dp"]


def test_video_places():
    lay = Layout()
    x, y, w, h = lay.video_rect(16 / 9)
    assert (x, w) == (0, W) and h == 608 and y + h < H
    for focus in (0.0, 0.5, 1.0):
        x, y, w, h = Layout(kind=FILL, focus=focus).fill_crop(1920, 1080)
        assert h == 1080 and w % 2 == 0 and 0 <= x <= 1920 - w and w / h == pytest.approx(W / H, abs=0.01)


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


# ------------------------------------------------------------ 게임 소식 → 녹화
class FakeRecorder:
    made = []

    def __init__(self, target, folder, method):
        self.folder, self.target, self.state = folder, target, "new"
        self.began = time.perf_counter()
        self.video = type("V", (), {"log": []})()
        self.audio = type("A", (), {"error": ""})()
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
        return Recorded(os.path.join(self.folder, "play.mkv"), self.began, 30.0, 1920, 1080, True)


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
    c = ctl_mod.Controller(Settings(out_dir=str(home / "out"), open_folder=False), sv, Store(str(home / "rec")))
    g = Game(app, sv._srv.serverPort())
    g.say("hello", pid=1, hwnd="2", win=[1280, 720, 0], game="0.7.1")
    assert wait(app, lambda: c.method is not None and any(m["e"] == "config" for m in g.got))
    yield c, g, home / "rec"
    c.shutdown()
    sv.close()


CHART = {"title": "곡", "diff": "hard", "bpm": 120, "stars": 5.0, "notes": 2, "length": 20.0}


def play_one(app, c, g, clear=True):
    n = len(FakeRecorder.made)
    g.say("start", chart=CHART, mods={"speed": 1.0})
    assert wait(app, lambda: len(FakeRecorder.made) > n and c.recording)
    g.say("song", pos=0.0, rate=1.0)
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
    ed.canvas._move("panel", ed.lay.panel[BASIC], QPointF(-30, 40))
    ed._make()
    _play, edit, lay = calls[0]
    assert edit.cuts == [[1.0, 1.5]] and edit.volume == 0.5
    assert lay.hide == ["bpm"] and lay.panel[BASIC] == [35, 324, 950]
    assert Layout.from_dict(c.settings.layout) == lay        # 다음 릴스에도 쓴다
    ed.high_len.setValue(5)
    ed._highlight()
    assert ed.edit.cuts == [] and ed.edit.start >= p.auto_range()[0]
    ed.close()
    app.processEvents()
    assert p.dir not in c.busy
    assert Play.load(str(d)).edit == p.edit


def test_main_window_lists_plays(rig, app):
    from enso_reels.window import MainWindow
    c, g, _root = rig
    w = MainWindow(c)
    assert not w.rows and not w.empty.isHidden()
    play_one(app, c, g)
    assert wait(app, lambda: len(w.rows) == 1)
    assert w.empty.isHidden()
    w.tray.hide()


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
