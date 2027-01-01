"""Synthetic, offline reel editor and frame comparisons."""
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QObject, QPointF, Qt, Signal
from PySide6.QtGui import QImage

from enso_reels import backdrop, editor, instagram, lang, subtitles
from enso_reels.canvas import Canvas
from enso_reels.controller import Controller
from enso_reels.layout import BASIC, FILL, H, W, Layout
from enso_reels.play import Edit, FPS, OSU, Play, frame_counts
from enso_reels.player import Player
from enso_reels.reel_controls import PostBox
from enso_reels.reel_text import Post, Subtitle
from enso_reels.render import Job, grab_frame
from enso_reels.selftest import fake_play
from enso_reels.settings import Settings
from enso_tool import media
from test_reels import app, cut_off, home, styled, wait  # noqa: F401


class OfflineSource(QObject):
    message = Signal(dict)
    online = Signal(bool)
    changed = Signal()
    game = None
    popup = None                    # 창 없이 켠 OsuSource 처럼

    def set_config(self, **kw):
        pass

    def close(self):
        pass


@pytest.fixture
def ctl(app, home, monkeypatch):
    monkeypatch.setattr(editor, "Player", lambda path, parent, sound=True, rate=1:
                        Player(path, parent, sound=False, rate=rate))
    monkeypatch.setattr(instagram, "_credentials", lambda: pytest.fail("unexpected credential access"))
    monkeypatch.setattr(instagram, "_request", lambda *args, **kw: pytest.fail("unexpected HTTP request"))
    c = Controller(Settings(out_dir=str(home / "out"), open_folder=False), OfflineSource(), None, OfflineSource())
    yield c
    c.shutdown()


def test_draft_roundtrip_excludes_publish_intent(tmp_path):
    p = Play(dir=str(tmp_path), duration=5, intro="original")
    e = Edit.of(p)
    assert e.saved(p) == {} and p.caption == "original"
    e.subtitles = [Subtitle(text="줄 1\n줄 2", start=0.75, end=2.5, shadow=False, x=245, outline=0)]
    e.post = Post("제목", "설명 두 줄\n끝", "게임, #play")
    e.publish_to = "must_not_be_saved"
    p.edit = e.saved(p)
    p.save()
    raw = (tmp_path / "play.json").read_text(encoding="utf-8")
    assert "must_not_be_saved" not in raw and "publish_to" not in raw
    p = Play.load(p.dir)
    p.edit["publish_to"] = "ignore_me"
    read = Edit.of(p)
    assert read.subtitles == e.subtitles and read.post == e.post and not read.publish_to
    assert p.caption == "제목\n\n설명 두 줄\n끝\n\n#게임 #play"
    p.edit = {"start": 1, "end": 3, "cuts": [[1.5, 2]]}
    assert Edit.of(p).segments(p) == [(1, 1.5), (2, 3)]


def test_frame_boundaries_and_malformed_text(app):
    cue = Subtitle.load({"text": "한글" * 28 + "\n끝", "size": 500, "x": -99, "y": 5000,
                         "start": 0.501, "end": 1.5, "color": "bad", "edge": "#abcdef"})
    assert cue.color == "#ffffff" and cue.size == 200 and cue.edge == "#abcdef"
    r, img = subtitles.sprite(cue)
    assert not img.isNull() and r.left() == 0 and r.bottom() == H - 1 and r.width() <= W
    assert cue.frames(FPS) == (31, 90)
    assert not cue.visible(30, FPS) and cue.visible(31, FPS) and not cue.visible(90, FPS)
    segs = [(0.02, 0.33), (0.78, 1.0)]
    assert subtitles.frame_at(segs, 0.78) == frame_counts(segs)[0]


@pytest.mark.parametrize("kind", [BASIC, FILL])
def test_same_subtitle_in_preview_and_mp4_after_cuts(app, tmp_path, kind):
    p = fake_play(str(tmp_path), 4, "640x360", dark=True)
    p.game = OSU
    p.back = {"amount": 0}
    p.chart["mode"] = 3
    p.cover = "cover.png"
    photo = QImage(640, 360, QImage.Format.Format_RGB32)
    photo.fill(Qt.GlobalColor.darkCyan)
    assert photo.save(p.cover_path)
    p.pauses = [[0.96, 1.21]]
    lay = Layout(kind=kind, shadow=0, blur=0)
    q = Subtitle("두 줄 자막\n100% : [a] ' %", size=90, y=1480, color="#ffce41",
                 outline=9, edge="#26182f", start=0.5, end=1.0)
    other = Subtitle("다음", y=1480, color="#38cafa", shadow=False, outline=0, start=1.0, end=1.25)
    e = Edit(start=0.5, end=2.75, cuts=[[1.5, 1.75]], hold=0, fade_out=0, subtitles=[q, other],
             post=Post("테스트", "둘", "#map, 123"))
    p.edit = e.saved(p)
    made = Job(p, lay, e, out_dir=str(tmp_path / "out")).run()
    assert not made.note and Path(made.intro).read_text(encoding="utf8").strip() == e.post.caption
    cv = Canvas(p, lay)
    cv.guides = False
    cv.resize(W, H)
    cv.set_segments(e.segments(p))
    cv.set_back(backdrop.look(p))
    times = [a + i / FPS for (a, _), count in zip(cv.segments, frame_counts(cv.segments)) for i in range(count)]
    indices = [29, 30, 44, 59, 60, 74, 75]
    sel = "+".join(f"eq(n,{i})" for i in indices)
    r = media._run([media._bin("ffmpeg"), "-v", "error", "-i", made.video, "-an", "-vf",
                    f"select='{sel}',crop=1080:400:0:1280,scale=in_color_matrix=bt709,format=bgr24",
                    "-fps_mode", "passthrough", "-f", "rawvideo", "-"])
    assert r.returncode == 0
    frames = np.frombuffer(r.stdout, np.uint8).reshape(len(indices), 400, W, 3)
    for i, img in zip(indices, frames):
        cv.t = times[i]
        cv.image = grab_frame(p, cv.t)
        shown = cv.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
        pixels = backdrop.pixels(shown)[1280:1680, :, :3].astype(int)
        delta = np.abs(pixels - img)
        assert delta.max(axis=2).mean() < 6, (i, delta.mean())
        gold = (img[:, :, 2] > 200) & (img[:, :, 1] > 130) & (img[:, :, 0] < 130)
        cyan = (img[:, :, 0] > 200) & (img[:, :, 1] > 130) & (img[:, :, 2] < 130)
        assert (gold.sum() > 4000) == (30 <= i < 60), i
        assert (cyan.sum() > 1000) == (60 <= i < 75), i
    cv.close()


def test_drag_resize_and_edit_text(ctl, app, tmp_path, monkeypatch):
    p = fake_play(str(tmp_path), 3, "640x360", dark=True)
    ed = editor.Editor(ctl, p)
    try:
        ed.show()
        ed.tabs.button(1).click()
        ed.subs.text.setPlainText("첫째 줄\n둘째 줄")
        ed.subs.guides.setChecked(False)
        ed.subs.emphasis.setChecked(True)
        assert ed.edit.subtitles[0].accent == "#ffe063"
        ed.subs.start.setValue(0.1)
        ed.subs.end.setValue(2.5)
        assert not ed.canvas.guides
        ed.subs.text.setFocus()
        app.processEvents()
        assert not any(q.isEnabled() for q in ed.shortcuts)
        ed.subs._add()
        ed.subs.text.setPlainText("another")
        ed.subs._delete()
        assert len(ed.edit.subtitles) == 1 and ed.subs.text.toPlainText() == "첫째 줄\n둘째 줄"
        monkeypatch.setattr(editor.QColorDialog, "getColor", lambda *args: editor.QColor("#ff6677"))
        ed.subs.color.click()
        assert ed.edit.subtitles[0].color == "#ff6677"
        canvas = ed.canvas
        canvas.t = 1.0
        ed._tab(0)

        def drag(corner):
            rect, _ = subtitles.sprite(ed.edit.subtitles[0])
            pt = rect.bottomRight() if corner else rect.center()
            k, x, y = canvas._fit()
            at = QPointF(pt.x() * k + x, pt.y() * k + y)
            event = SimpleNamespace(position=lambda: at, button=lambda: Qt.MouseButton.LeftButton)
            canvas.mousePressEvent(event)
            at += QPointF(40, 30)
            canvas.mouseMoveEvent(event)
            canvas.mouseReleaseEvent(event)
        drag(False)
        assert ed.pages.currentIndex() == 1 and ed.subs.x.value() > 540 and ed.subs.y.value() > 1420
        drag(True)
        assert ed.subs.size.value() > 96
        ed.subs.end.setValue(0.05)
        ed._make()
        assert ed.subs.warning.text() and not ctl.jobs
        ed.subs.end.setValue(1.5)
        ed._seek_subtitle(0.501)
        assert ed.player.output_time() == pytest.approx(31 / 60)
        ed._tab(2)
        ed.post.title.setText("제목")
        ed.post.description.setPlainText("한 줄\n두 줄")
        ed.post.tags.setText("tag1, #demo")
        assert ed.post.preview.toPlainText() == "제목\n\n한 줄\n두 줄\n\n#tag1 #demo"
        assert not ed.post.send.isChecked()
        ed.post.send.setChecked(True)
        ed._make()
        assert ed.post.warning.text() and not ctl.jobs
    finally:
        ed.close()
        app.processEvents()
    restored = Edit.of(Play.load(p.dir))
    assert restored.post == ed.edit.post and not restored.publish_to
    assert restored.subtitles == ed.edit.subtitles


@pytest.mark.parametrize("code", ["ko", "en", "id"])
def test_editor_tabs_fit_offscreen(ctl, styled, app, tmp_path, code):
    lang.use(code)
    p = fake_play(str(tmp_path), 3, "320x180")
    ed = editor.Editor(ctl, p)
    try:
        ed.show()
        ed.resize(980, 780)
        for i in (1, 2):
            ed._tab(i)
            app.processEvents()
            assert not cut_off(ed), cut_off(ed)
    finally:
        ed.close()
        app.processEvents()


def test_frequent_tags_follow_manual_edits_and_draft(app, tmp_path):
    play = Play(dir=str(tmp_path), duration=4)
    edit = Edit.of(play)
    box = PostBox(edit, "")
    names = ("osu", "rhythmgame", "drawing", "indiegame", "vocaloid", "teto", "tetoris", "kasaneteto")
    assert tuple(box.tag_buttons) == names
    assert not any(b.isChecked() for b in box.tag_buttons.values())
    assert box.preview.toPlainText() == ""
    for name in names:
        box.tag_buttons[name].click()
    assert box.preview.toPlainText() == " ".join("#" + name for name in names)
    box.tag_buttons["teto"].click()
    assert edit.post.tag_names == [name for name in names if name != "teto"]
    box.tags.setText("manual #OSU, #osu#Teto #한글")
    assert {n for n, b in box.tag_buttons.items() if b.isChecked()} == {"osu", "teto"}
    box.tag_buttons["osu"].click()
    assert edit.post.caption == "#manual #Teto #한글"
    box.tag_buttons["vocaloid"].click()
    play.edit = edit.saved(play)
    play.save()
    restored = PostBox(Edit.of(Play.load(play.dir)), "")
    assert restored.preview.toPlainText() == "#manual #Teto #한글 #vocaloid"
    assert {n for n, b in restored.tag_buttons.items() if b.isChecked()} == {"teto", "vocaloid"}
    restored.tags.clear()
    assert not any(b.isChecked() for b in restored.tag_buttons.values())
    assert not restored.preview.toPlainText() and not restored.send.isChecked()
    assert not box.send.isChecked()


def test_edit_export_automatically_posts_only_on_opt_in(ctl, app, tmp_path, monkeypatch):
    p = fake_play(str(tmp_path), 3.25, "640x360", dark=True)
    secret = "mock-" + str(id(p))
    monkeypatch.setattr(instagram, "_credentials", lambda: ("42", secret))
    sessions = []
    videos = []
    published = []

    def local_meta(host, method, path, headers, data, *, diagnostic):
        assert headers["Authorization"].endswith(secret)
        if path.endswith("fields=id,username"):
            return {"id": "42", "username": "target"}
        if "quota_usage" in path:
            return {"data": [{"quota_usage": 1}]}
        if path.endswith("/media"):
            sessions.append(json.loads(data))
            return {"id": "9", "uri": "https://rupload.facebook.com/ig-api-upload/v27.0/9"}
        if host == instagram.UPLOAD:
            videos.append(b"".join(data))
            return {"success": True}
        if path.endswith("fields=status_code"):
            return {"status_code": "FINISHED"}
        published.append(json.loads(data))
        return {"id": "99"}

    monkeypatch.setattr(instagram, "_request", local_meta)
    e = editor.Editor(ctl, p)
    try:
        e.subs.text.setPlainText("우리의 플레이")
        e.post.title.setText("제목")
        e.post.tags.setText("게임, #tap")
        e.post.tag_buttons["osu"].click()
        e.post.tag_buttons["drawing"].click()
        e.post.tag_buttons["tetoris"].click()
        e.post.tag_buttons["drawing"].click()
        assert not e.post.send.isChecked()
        expected = "제목\n\n#게임 #tap #osu #tetoris"
        assert e.post.preview.toPlainText() == expected
        e.post.target.setText("@target")
        e.post.send.setChecked(True)
        e._make()
        assert not e.post.send.isChecked()
        assert wait(app, lambda: ctl.jobs[p.id]["state"] in ("done", "fail"), 30)
        assert ctl.jobs[p.id].get("publication") == instagram.SUCCESS, ctl.jobs[p.id]
        assert len(sessions) == len(videos) == 1 and published == [{"creation_id": "9"}]
        assert sessions[0]["caption"] == expected
        out, = Path(p.made).glob("*.mp4")
        buf = out.read_bytes()
        assert videos[0] == buf and buf.index(b"moov") < buf.index(b"mdat")
        assert b"elst" not in buf[:buf.index(b"mdat")]
        assert media.probe(str(out)).fps == FPS
        assert secret not in str(ctl.jobs) + str(ctl.log_lines) + e.pub_status.text()
        for item in tmp_path.rglob("*"):
            if item.suffix in (".json", ".txt"):
                assert secret not in item.read_text(encoding="utf8")
        # Closing and reopening a draft, or exporting again, must not repost it.
        assert not Edit.of(Play.load(p.dir)).publish_to
        assert not e.post.send.isChecked()
        e._make()
        assert wait(app, lambda: ctl.jobs[p.id]["state"] == "done", 30)
        assert len(published) == 1 and "publication" not in ctl.jobs[p.id]
    finally:
        e.close()
        app.processEvents()


@pytest.mark.parametrize("outcome", ["failed", "cancelled", "locally_saved"])
def test_no_publish_when_export_fails_is_cancelled_or_has_no_opt_in(ctl, app, tmp_path, monkeypatch, outcome):
    p = Play(id="example", dir=str(tmp_path))
    sent = []
    monkeypatch.setattr(instagram, "publish", lambda *a, **kw: sent.append(a))
    pending = []
    monkeypatch.setattr(ctl, "aside", lambda work, done: pending.append(done))
    e = Edit(start=0, end=4, publish_to="" if outcome == "locally_saved" else "test")
    ctl.make(p, e)
    if outcome == "cancelled":
        ctl.cancel_make(p.id)
    if outcome == "failed":
        pending.pop()(None, RuntimeError("synthetic error"))
    else:
        pending.pop()(SimpleNamespace(folder=p.dir, note="", seconds=4), None)
    assert not sent and not pending and not ctl._publishing


def test_subtitles_during_last_frozen_second(ctl, app, tmp_path):
    p = fake_play(str(tmp_path), 3, "320x180", dark=True)
    ed = editor.Editor(ctl, p)
    try:
        ed.subs.text.setPlainText("끝")
        ed.subs.start.setValue(3.25)
        ed.subs.end.setValue(3.75)
        assert ed.player.hold == 1
        assert wait(app, lambda: ed.player._ready)
        ed._seek_subtitle(3.5)
        assert ed.canvas.tail_frame == 210 and list(ed.canvas._visible_subtitles())
        assert ed.canvas.dark == pytest.approx(0.375)
        ed.player.play()
        assert wait(app, lambda: ed.player.output_time() >= 3.76)
        assert not list(ed.canvas._visible_subtitles())
        assert wait(app, lambda: not ed.player.playing)
        ed._scrub(2.78)
        assert ed.canvas.tail_frame is None and ed.canvas.dark == 0
        assert wait(app, lambda: not ed.player.seeking)
        ed.player.play()
        assert wait(app, lambda: ed.player.held is not None, 3)
        ed.player.pause()
    finally:
        ed.close()
        app.processEvents()


def test_outline_shadow_and_last_line_use_separate_ink(app):
    q = Subtitle("글자색\n강조색", color="#ffffff", accent="#ff9020", edge="#0070ff")
    rect, img = subtitles.sprite(q)
    rgba = img.convertToFormat(QImage.Format.Format_RGBA8888)
    pixels = backdrop.pixels(rgba).copy()
    top, bottom = np.split(pixels, 2)
    assert (top[..., :3].min(axis=2) == 255).sum() > 1000
    assert ((bottom[..., 0] > 230) & (bottom[..., 2] < 50)).sum() > 1000
    assert ((pixels[..., 2] > 230) & (pixels[..., 0] < 10)).sum() > 1000
    assert rect.width() > subtitles.sprite(replace(q, shadow=False))[0].width()
    assert Subtitle.load(dict(q.__dict__)) == q


def test_publish_error_cannot_reach_generic_exception_logger(ctl, app, tmp_path, monkeypatch):
    p = Play(id="test", dir=str(tmp_path))
    st = ctl.jobs[p.id] = {"state": "done", "p": 1}
    def fail(*_, diagnostic):
        raise OSError("sensitive upstream failure")
    monkeypatch.setattr(instagram, "publish", fail)
    ctl._publish(p, st, None, Edit(publish_to="test"))
    assert wait(app, lambda: not ctl._publishing)
    assert st["publication"] == instagram.UNKNOWN
    assert "sensitive" not in str(st) + str(ctl.log_lines)
