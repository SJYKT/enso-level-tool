"""osu! 플레이 뒤의 사진·영상·노트 길. 테스트용 도형과 생성한 맵만 쓴다."""
import copy
import os

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage

from enso_reels import backdrop, osu_lane
from enso_reels.canvas import Canvas
from enso_reels.controller import Take, build_play
from enso_reels.layout import BASIC, FILL, MOVIE, PHOTO, Layout
from enso_reels.osu_data import Run, chart
from enso_reels.play import FPS, LATENCY, OSU, Edit, Play, frame_counts
from enso_reels.recorder import Recorded
from enso_reels.render import Job, grab_frame
from enso_reels.selftest import fake_play, lavfi
from test_reels import app, counting_movie, home, luma, rig, wait  # noqa: F401
from test_reels_osu import PLAYS


def recording(folder, mode=0):
    p = fake_play(str(folder), 3, "640x360", dark=True)
    p.game = OSU
    p.chart.update(mode=mode, keys=4)
    p.back = {"kind": "photo", "amount": 0.0}
    p.cover = "cover.png"
    img = QImage(640, 360, QImage.Format.Format_RGB32)
    img.fill(QColor("white"))
    assert img.save(p.cover_path)
    return p


def frame_times(segs):
    # 잘라 붙인 화면은 누적 장수를 반올림한다. 경계의 첫 장은 반드시 새 구간의 시작 시각이다.
    return [a + i / FPS for (a, _), n in zip(segs, frame_counts(segs)) for i in range(n)]


@pytest.mark.parametrize("event,offset", [("Video", 1250), ("1", -350)])
def test_video_and_offset_saved_together(tmp_path, event, offset):
    d = copy.deepcopy(PLAYS["mania"]["last"])
    d["folders"]["songs"] = str(tmp_path)
    d["directPath"] = {"beatmapFile": "test.osu", "beatmapBackground": "", "beatmapAudio": ""}
    asset = tmp_path / "배경, 1.mp4"
    asset.write_bytes(b"movie")
    (tmp_path / "사진, 1.png").write_bytes(b"photo")
    (tmp_path / "test.osu").write_text(
        f'osu file format v14\n[Events]\n{event},{offset},"{asset.name}",0,0\n'
        '0,0,"사진, 1.png",0,0\n'
        '[TimingPoints]\n0,500,4,1,0,60,1,0\n', encoding="utf-8")
    c = chart(d, 1.0, False, {})
    assert c["keys"] == 5 and c["video_offset"] == offset / 1000
    folder = tmp_path / "play"
    folder.mkdir()
    take = Take(OSU, 1, c, {}, folder=str(folder), song=[(4, 0)])
    build_play(take, Recorded("", 3, 9, 640, 360, True), lambda t: t, "")
    saved = Play.load(str(folder))
    assert saved.movie == "movie.mp4" and (folder / saved.movie).read_bytes() == b"movie"
    assert saved.cover == "cover.png" and (folder / saved.cover).read_bytes() == b"photo"
    assert not os.path.samefile(asset, folder / saved.movie)
    assert backdrop.movie_position(saved, 2 + LATENCY) == pytest.approx(1 - offset / 1000)


def test_only_known_black_osu_recordings_are_changed(app, tmp_path):
    p = recording(tmp_path)
    back = backdrop.look(p)
    assert back.gains(70) == {PHOTO: pytest.approx(0.3)} and not back.gains(100)
    zoom = (1 + 100 / (768 * 16 / 9)) * 1.002             # 게임이 마우스를 따라 움직일 자리만큼 키운다 (진짜 dim 70 화면과 견준 값)
    assert back.part(PHOTO, 640, 360, p.aspect).getRect() == pytest.approx(
        (320 - 320 / zoom, 180 - 180 / zoom, 640 / zoom, 360 / zoom))
    assert back.until == pytest.approx(p.clear, abs=1 / FPS)
    for p.back in ({}, {"kind": "photo"}, {"amount": 1}):
        assert not backdrop.look(p).fits
    for p.back, more in (({"amount": 0.3}, {}), ({"amount": 0.5}, {}), ({"amount": 0.1}, {PHOTO: pytest.approx(0.2)})):
        assert backdrop.look(p).gains(70) == more           # 모자란 만큼만 더하고, 더 밝게 친 판은 그대로
    p.back = {"amount": 0}
    p.movie = "movie.mp4"
    (tmp_path / p.movie).write_bytes(b"bad")
    assert backdrop.look(p).gains(70) == {PHOTO: pytest.approx(0.3)}
    p.cover = ""
    assert not backdrop.look(p).fits


def test_missing_dim_does_not_mean_dim_100(tmp_path):
    d = copy.deepcopy(PLAYS["mania"]["last"])
    d["folders"]["songs"] = str(tmp_path)
    run = Run()
    run.add(1, d)
    for d["settings"] in (None, {}, {"background": None}, {"background": {"dim": -1}}):
        assert run.finish({}, False)["back"] == {}
    d["settings"] = {"background": {"dim": 100}}
    assert run.finish({}, False)["back"]["amount"] == 0


def test_movie_sections_follow_seek_pause_and_cut():
    p = Play(game=OSU, song=[[0, 0], [0.75, 4], [2.0, 5.125]], rate=1.5,
             pauses=[[1.5, 2.0]], chart={"video_offset": 0.375})
    segs = Edit(0.1, 3.5, cuts=[[2.4, 2.8]]).segments(p)
    counts = frame_counts(segs)
    parts = backdrop.pieces(p, segs, counts, 6)
    assert sum(n for _, n in parts) == sum(counts)
    got = [None if pos is None else pos + j * p.rate / FPS for pos, n in parts for j in range(n)]
    for t, actual in zip(frame_times(segs), got, strict=True):
        expect = p.t_to_song(round(t - LATENCY, 9)) - 0.375
        if 0 <= expect < 6:
            assert actual == pytest.approx(expect, abs=0.001)
        else:
            assert actual is None


def test_lane_detected_off_centre_and_clipped_to_fill():
    screen = np.zeros((180, 320), np.uint8)
    screen[:, [12, 89]] = 128
    lane = osu_lane.lane(3, 16 / 9, 4, [screen] * 3)
    assert lane[0] < 12 / 320 and lane[2] > 89 / 320
    assert not osu_lane.bounds(lane, (540, 960), (0.6, 0, 0.35, 1))
    x, y, w, h = osu_lane.bounds(lane, (540, 960), (0.18, 0, 0.35, 1))
    assert x == y == 0 and 120 < w < 190 and h == 960
    screen.fill(0)
    screen[[40, 85], :] = 120
    lane = osu_lane.lane(1, 16 / 9, 0, [screen] * 3)
    assert lane[1] < 40 / 180 and lane[3] > 85 / 180
    screen.fill(0)
    screen[:, [132, 188]] = 120  # 안쪽 구분선만 있는 스킨
    lane = osu_lane.lane(3, 16 / 9, 4, [screen] * 3)
    assert lane == osu_lane.lane(3, 16 / 9, 4, [])


def test_osu_editor_stops_movie_when_paused(rig, app, tmp_path, monkeypatch):
    from enso_reels import editor
    from enso_reels.player import Player

    # 오디오 장치 없이도 실제 두 Qt 플레이어가 함께 재생되고 멈추는지 확인한다.
    monkeypatch.setattr(editor, "Player", lambda path, parent, sound=True, rate=1:
                        Player(path, parent, sound=False, rate=rate))
    p = recording(tmp_path)
    p.movie = "movie.mp4"
    counting_movie(p.path(p.movie), 2)
    p.chart["video_offset"] = 0.25
    ed = editor.Editor(rig[0], p)
    try:
        assert wait(app, lambda: ed.movie is not None and ed.movie._ready and ed.player._ready)
        assert ed.back.isEnabled() and ed.back.dim.value() == 70
        ed._scrub(1.0)
        assert wait(app, lambda: not ed.movie.seeking and not ed.player.seeking)
        assert ed.movie.t == pytest.approx(0.25 - LATENCY)
        ed.player.play()
        assert wait(app, lambda: ed.movie.playing and ed.player.t > 1.1)
        ed.player.pause()
        assert not ed.movie.playing
        assert ed.movie.t == pytest.approx(backdrop.movie_position(p, ed.player.t), abs=0.001)
        ed._scrub(0.55)
        assert not ed.movie.playing and ed.movie.t == 0
    finally:
        ed.close()
        app.processEvents()


@pytest.mark.parametrize("mode,movie,kind", [(0, False, BASIC), (1, True, BASIC), (3, False, BASIC),
                                              (2, True, FILL), (3, True, FILL)])
def test_osu_preview_and_output(app, tmp_path, mode, movie, kind):
    p = recording(tmp_path, mode)
    p.song[0][0] = 0.505  # 출력 첫 장 직후에 시작한다. 그 앞은 곡 선택 화면으로 취급한다.
    if movie:
        p.movie = "movie.mp4"
        p.chart["video_offset"] = 0.1
        lavfi(p.path(p.movie), 0.8, "color=c=gray:s=640x360:r=30", "-c:v", "libx264")
    layout = Layout(kind=kind, dim=70, rear=MOVIE, blur=0, shadow=0, focus=0.3)
    edit = Edit(start=0.5, end=2.25, fade_out=0, hold=0)
    made = Job(p, layout, edit, out_dir=str(tmp_path / "out")).run()
    assert not made.note
    cv = Canvas(p, layout)
    cv.resize(540, 960)
    cv.guides = False
    cv.set_segments(edit.segments(p))
    cv.set_back(backdrop.look(p))
    if movie:
        cv.under[MOVIE] = grab_frame(Play(video=p.path(p.movie)), 0.2)
    for t in (0.5, 0.55, 1.0, 1.7, 2.15):
        cv.image, cv.t = grab_frame(p, t), t
        shown = cv.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
        rendered = grab_frame(Play(video=made.video), t - edit.start).scaledToWidth(
            540, Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_RGB32)
        a, b = (backdrop.pixels(img)[..., :3].astype(int) for img in (shown, rendered))
        assert np.abs(a - b).max(axis=2).mean() < 5, (mode, t)
        if kind == BASIC:
            # 결과 화면은 회색 그대로. 영상 시작 전과 끝난 뒤에는 사진. 길 안쪽은 항상 검정.
            expected = 0 if t == 0.5 else 128 if t >= 2 else 38 if movie and t == 1 else 76
            for rgb in (a, b):
                assert abs(rgb[360, 80].mean() - expected) < 5
                if mode == 1:
                    assert abs(rgb[450, 80].mean() - (128 if t >= 2 else 0)) < 5
                if mode == 3:
                    assert abs(rgb[360, 265].mean() - (128 if t >= 2 else 0)) < 5
                if t < 2:
                    assert rgb[480, 270].mean() > 245


def test_osu_movie_is_on_song_time_in_export(app, tmp_path):
    p = recording(tmp_path)
    p.movie = "movie.mp4"
    counting_movie(p.path(p.movie), 4)
    p.chart["video_offset"] = -0.25
    p.rate, p.song, p.pauses = 1.5, [[0.5, 0], [0.9, 1.25], [1.4, 1.7]], [[1.2, 1.4]]
    e = Edit(start=0.5, end=1.95, cuts=[[1.6, 1.75]], fade_out=0, hold=0)
    lay = Layout(rear=MOVIE, blur=0, shadow=0)
    made = Job(p, lay, e, out_dir=str(tmp_path / "out")).run()
    assert not made.note
    f = luma(made.video, *lay.video_rect(p.aspect))
    segs = e.segments(p)
    assert len(f) == sum(frame_counts(segs))
    bars = f[:, 68:203].reshape(len(f), 135, 8, 135)[..., 34:101].mean(axis=(1, 3))
    got = (bars > 48) @ (1 << np.arange(8))
    want = [int((p.t_to_song(round(t - LATENCY, 9)) + 0.25) * 30) for t in frame_times(segs)]
    assert np.abs(got - want).max() <= 1, (got, want)
