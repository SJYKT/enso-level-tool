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

from enso_reels import backdrop, editor, instagram, lang, subtitles, tunnel
from enso_reels.canvas import Canvas
from enso_reels.controller import Controller
from enso_reels.layout import BASIC, FILL, H, W, Layout
from enso_reels.play import Edit, FPS, OSU, Play, frame_counts
from enso_reels.player import Player
from enso_reels.reel_controls import PostBox, SubtitleBox
from enso_reels.reel_text import Post, Subtitle, day, from_template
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
    monkeypatch.setattr(instagram, "_ask", lambda *args, **kw: pytest.fail("unexpected HTTP request"))
    monkeypatch.setattr(tunnel, "source", lambda: pytest.fail("unexpected public address"))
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
        ctl.settings.insta_until = 0
        ed.post.refresh_texts()
        for g in ed.post.groups.values():
            g.open(True)
        for i in (1, 2):
            ed._tab(i)
            app.processEvents()
            assert not cut_off(ed), cut_off(ed)
    finally:
        ed.close()
        app.processEvents()


def chips(box, name):
    return [g.chips[name] for g in box.groups.values() if name in g.chips]


def picked(box):
    return {c.name for g in box.groups.values() for c in g.chips.values() if c.isChecked()}


def test_tags_follow_manual_edits_and_draft(app, tmp_path):
    play = Play(dir=str(tmp_path), duration=4)
    edit = Edit.of(play)
    box = PostBox(edit, "")
    old = ("osu", "rhythmgame", "drawing", "indiegame", "vocaloid", "teto", "tetoris", "kasaneteto")
    assert all(len(chips(box, name)) == 1 for name in old)
    assert not picked(box) and box.preview.toPlainText() == "" and box.tag_count.text() == "0 / 5"
    for name in ("osu", "teto", "tetoris", "kasaneteto"):
        chips(box, name)[0].click()
    assert box.preview.toPlainText() == "#osu #teto #tetoris #kasaneteto"
    chips(box, "teto")[0].click()                       # 이름이 비슷한 다른 태그는 남는다
    assert edit.post.tag_names == ["osu", "tetoris", "kasaneteto"]
    box.tags.setText("manual #OSU, #osu#Teto #한글")
    assert picked(box) == {"osu", "teto"}
    chips(box, "osu")[0].click()
    assert edit.post.caption == "#manual #Teto #한글"
    chips(box, "vocaloid")[0].click()
    play.edit = edit.saved(play)
    play.save()
    restored = PostBox(Edit.of(Play.load(play.dir)), "")
    assert restored.preview.toPlainText() == "#manual #Teto #한글 #vocaloid"
    assert picked(restored) == {"teto", "vocaloid"}
    restored.tags.clear()
    assert not picked(restored)
    assert not restored.preview.toPlainText() and not restored.send.isChecked()
    assert not box.send.isChecked()


def test_only_five_hashtags(app, tmp_path):
    edit = Edit.of(Play(dir=str(tmp_path), duration=4))
    box = PostBox(edit, "")
    box.title.setText("Day 1 #mine")
    for name in ("osu", "teto", "miku", "gumi", "art"):
        chips(box, name)[0].click()
    assert edit.post.tags == "#osu #teto #miku #gumi" and picked(box) == {"osu", "teto", "miku", "gumi"}
    assert box.tag_count.text() == "5개까지만 돼요"         # 제목에 적은 것까지 다섯
    chips(box, "gumi")[0].click()
    assert box.tag_count.text() == "4 / 5"
    box.tags.setText("#a1 #a2 #a3 #a4 #a5")              # 손으로 더 적으면 올리기 전에 알려 준다
    assert box.tag_count.text() == "6 / 5"
    box.send.setChecked(True)
    assert not box.check(30) and "5개" in box.warning.text()


def test_tag_groups_open_and_keep_own_tags(ctl, app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    edit = Edit.of(Play(dir=str(tmp_path), duration=4))
    box = PostBox(edit, "", ctl)
    assert list(box.groups) == ["보컬로이드", "리듬게임", "게임", "그림", "음악·애니", "릴스", "내 태그"]
    group = box.groups["보컬로이드"]
    assert all(g.body.isHidden() for g in box.groups.values()) and group.head.text() == "▶  보컬로이드"
    group.head.click()
    assert not group.body.isHidden() and box.groups["리듬게임"].body.isHidden()
    chips(box, "miku")[0].click()
    assert group.head.text() == "▼  보컬로이드   1"
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("#KasaneTeto, neru  #neru 아키타네루", True))
    group.more.click()                                  # 있던 것과 같은 이름은 다시 안 넣는다
    assert group.own == ["neru", "아키타네루"] and ctl.settings.tags == {"보컬로이드": ["neru", "아키타네루"]}
    assert group.flow.itemAt(group.flow.count() - 1).widget() is group.more
    chips(box, "neru")[0].click()
    assert edit.post.tags == "#miku #neru"
    again = PostBox(edit, "", SimpleNamespace(settings=Settings.load()))
    assert picked(again) == {"miku", "neru"} and again.groups["보컬로이드"].own == ["neru", "아키타네루"]
    chip = chips(again, "neru")[0]
    chip.dropped.emit(chip)
    assert not chips(again, "neru") and again.settings.tags == {"보컬로이드": ["아키타네루"]}
    assert edit.post.tags == "#miku #neru"              # 목록에서만 뺀다


def test_chips_wrap_inside_the_panel(styled, app):
    from enso_reels.tags import TagGroup
    g = TagGroup("보컬로이드", [])
    g.setFixedWidth(280)
    g.open(True)
    g.show()
    app.processEvents()
    spots = [c.geometry() for c in (*g.chips.values(), g.more)]
    assert len({r.top() for r in spots}) > 2 and max(r.right() for r in spots) < 280
    assert not any(a.intersects(b) for i, a in enumerate(spots) for b in spots[:i])
    assert g.body.height() >= max(r.bottom() for r in spots)
    g.close()


def test_edit_export_automatically_posts_only_on_opt_in(ctl, app, tmp_path, monkeypatch):
    p = fake_play(str(tmp_path), 3.25, "640x360", dark=True)
    secret = "mock-" + str(id(p))
    monkeypatch.setattr(instagram, "_credentials", lambda: ("42", secret))
    sessions = []
    videos = []
    published = []

    def local_meta(host, method, path, headers, data=None):
        assert headers["Authorization"].endswith(secret)
        if path.endswith("fields=id,username"):
            return 200, {"id": "42", "username": "target"}
        if "quota_usage" in path:
            return 200, {"data": [{"quota_usage": 1}]}
        if path.endswith("/media"):
            sessions.append(json.loads(data))
            return 200, {"id": "9", "uri": "https://rupload.facebook.com/ig-api-upload/v27.0/9"}
        if host == instagram.UPLOAD:
            videos.append(b"".join(data))
            return 200, {"success": True}
        if "fields=status_code" in path:
            return 200, {"status_code": "FINISHED"}
        published.append(json.loads(data))
        return 200, {"id": "99"}

    monkeypatch.setattr(instagram, "_ask", local_meta)
    e = editor.Editor(ctl, p)
    try:
        e.subs.text.setPlainText("우리의 플레이")
        e.post.title.setText("제목")
        e.post.tags.setText("게임, #tap")
        chips(e.post, "osu")[0].click()
        chips(e.post, "drawing")[0].click()
        chips(e.post, "tetoris")[0].click()
        chips(e.post, "drawing")[0].click()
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
        assert ctl.log_lines[-1].endswith("인스타: " + instagram.SUCCESS) and ctl.settings.insta == "target"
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


@pytest.mark.parametrize("attempted", [True, False])
def test_publish_error_cannot_reach_generic_exception_logger(ctl, app, tmp_path, monkeypatch, attempted):
    p = Play(id="test", dir=str(tmp_path))
    st = ctl.jobs[p.id] = {"state": "done", "p": 1}

    def fail(*_, diagnostic, **kw):
        diagnostic.attempted = attempted
        raise OSError("sensitive upstream failure")
    monkeypatch.setattr(instagram, "publish", fail)
    ctl._publish(p, st, None, Edit(publish_to="test"))
    assert wait(app, lambda: not ctl._publishing)
    assert st["publication"] == (instagram.UNKNOWN if attempted else instagram.FAILED)
    assert "sensitive" not in str(st) + str(ctl.log_lines)


@pytest.mark.parametrize("link", [True, False])
def test_publishing_is_told_and_logged(ctl, app, tmp_path, monkeypatch, link):
    p = Play(id="test", dir=str(tmp_path))
    st = ctl.jobs[p.id] = {"state": "done", "p": 1}
    ctl.settings.insta_link = link
    seen, notes = [], []
    ctl.make_changed.connect(lambda i: seen.append(st.get("publication")))
    ctl.notify.connect(lambda *a: notes.append(a))

    def publish(made, post, target, stop, *, diagnostic, say, share):
        assert (share is tunnel.share) == link and target == "test"
        for n in (1, 1, 2):
            say("인스타에 올리는 중… {n}%", n=n)
        diagnostic.begin("MP4 업로드")
        diagnostic.status, diagnostic.reason = 400, "Request processing failed"
        diagnostic.note("80 MB")
        return instagram.STUCK
    monkeypatch.setattr(instagram, "publish", publish)
    ctl._publish(p, st, None, Edit(publish_to="test"))
    assert st["state"] == "publishing"
    assert wait(app, lambda: not ctl._publishing)
    assert seen == ["인스타에 올리는 중… 1%", "인스타에 올리는 중… 2%", instagram.STUCK] and st["state"] == "done"
    assert st["publication_detail"] == "막힌 곳  MP4 업로드 · HTTP 400\nRequest processing failed"
    assert [x.split(" ", 2)[2] for x in ctl.log_lines] == [
        "인스타: MP4 업로드 · HTTP 400: Request processing failed: 80 MB", "인스타: " + instagram.STUCK]
    assert notes == [("Instagram 자동 게시", instagram.STUCK)]


def test_finished_reel_is_posted_without_making_it_again(ctl, app, tmp_path, monkeypatch):
    p = fake_play(str(tmp_path), 3.5, "320x180")
    (tmp_path / "made").mkdir()
    video = tmp_path / "made" / "릴스.mp4"
    video.write_bytes(Path(p.video_path).read_bytes())
    p.made = str(video.parent)
    asked, answer, sent, told = [], [False], [], []
    monkeypatch.setattr(editor, "ask", lambda _w, text, *a: asked.append(text) or answer[0])
    monkeypatch.setattr(editor, "tell", lambda _w, text, ok: told.append(text))
    monkeypatch.setattr(ctl, "make", lambda *a: pytest.fail("다시 만들면 안 됨"))

    def publish(made, post, target, stop, **kw):
        sent.append((made.video, round(made.seconds, 1), made.note, post.caption, target))
        return instagram.EXPIRED if len(sent) == 1 else instagram.SUCCESS
    monkeypatch.setattr(instagram, "publish", publish)
    ed = editor.Editor(ctl, p)
    try:
        ed.show()
        assert ed.post_btn.isVisible()                  # 전에 만들어 둔 것도
        ed.post_btn.click()
        assert ed.pages.currentIndex() == 2 and ed.post.warning.text() and not asked
        ed.post.target.setText("@owner")
        ed.post.title.setText("제목")
        ed.post_btn.click()
        assert len(asked) == 1 and "@owner" in asked[0] and not sent
        answer[0] = True
        for result in (instagram.EXPIRED, instagram.SUCCESS):
            ed.post_btn.click()
            assert not ed.post_btn.isEnabled() and ed.ctl.jobs[p.id]["state"] == "publishing"
            assert not ctl.post_made(p, ed.edit)        # 올리는 중에 또 올리지 않는다
            assert wait(app, lambda: ed.post_btn.isEnabled()) and ed.pub_status.text() == result
        assert sent == [(str(video), 3.5, "", "제목", "owner")] * 2 and not ed.post.send.isChecked()
        assert not Edit.of(Play.load(p.dir)).publish_to
        video.unlink()
        ed.post_btn.click()
        assert told == ["만든 영상이 폴더에 없어요. 다시 제작해 주세요."] and len(sent) == 2
    finally:
        ed.close()
        app.processEvents()


# ------------------------------------------------------------ 토큰 넣는 창
def test_token_dialog_keeps_only_a_checked_token(ctl, app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QLineEdit

    from enso_reels import insta_dialog
    kept, asked = [], []

    def connect(token, wanted):
        asked.append((token, wanted))
        if token == "bad":
            raise instagram.Refused(instagram.EXPIRED)
        if token == "odd":
            raise OSError("secret odd")
        return instagram.Link("42", "owner", token, 0)
    monkeypatch.setattr(instagram, "connect", connect)
    monkeypatch.setattr(instagram, "keep", kept.append)
    d = insta_dialog.TokenDialog(ctl, "owner")
    assert d.token.echoMode() == QLineEdit.EchoMode.Password and not d.ok.isEnabled()
    for text, said in (("bad", instagram.EXPIRED), ("odd", "저장하지 못했어요. (OSError)")):
        d.token.setText(text)
        d.ok.click()
        assert not d.ok.isEnabled()
        assert wait(app, lambda: d.ok.isEnabled()) and d.state.text() == said and not kept and d.link is None
    d.token.setText("good")
    d.ok.click()
    assert wait(app, lambda: d.result() == d.DialogCode.Accepted)
    assert kept == [d.link] and asked[-1] == ("good", "owner")
    d.deleteLater()

    late = insta_dialog.TokenDialog(ctl, "owner")               # 확인하는 사이에 취소하면 저장하지 않는다
    late.token.setText("good")
    late.ok.click()
    late.reject()
    late.deleteLater()
    assert wait(app, lambda: len(asked) == 4)
    for _ in range(20):
        app.processEvents()
    monkeypatch.setattr(instagram, "keep", lambda link: 1 / 0)
    d = insta_dialog.TokenDialog(ctl, "owner")
    d.token.setText("good")
    d.ok.click()
    assert wait(app, lambda: d.ok.isEnabled()) and d.state.text() == "저장하지 못했어요. (ZeroDivisionError)" and d.link is None
    assert len(kept) == 1 and "secret" not in str(ctl.log_lines) and "Traceback" not in str(ctl.log_lines)
    d.deleteLater()

    box = PostBox(Edit.of(Play(dir=str(tmp_path), duration=4)), "", ctl)
    assert box.token_state.isHidden()
    monkeypatch.setattr(insta_dialog.TokenDialog, "exec", lambda self: setattr(self, "link", instagram.Link("42", "owner", "t", 0)))
    box._token()
    assert box.target.text() == "@owner" and not box.token_state.isHidden() and not box.send.isChecked()
    s = Settings.load()
    assert (s.insta, s.insta_until) == ("owner", 0) and PostBox(box.edit, "", SimpleNamespace(settings=s)).target.text() == "@owner"


def test_until_text():
    from enso_reels.insta_dialog import until_text
    now = 1_800_000_000
    assert until_text(0, now).startswith("토큰은 기간이 없어요.") and until_text(-1, now) == ""
    assert until_text(now - 5, now) == "토큰이 끝났어요. 새로 넣어 주세요."
    assert until_text(now + 5000, now).startswith("토큰이 1시간 뒤에 끝나요.")
    assert until_text(now + 60 * 86400, now).startswith("토큰은 2027-03-1")


# ------------------------------------------------------------ 자막 템플릿
def make_box(ctl, tmp_path, name, *texts):
    (tmp_path / name).mkdir()
    play = Play(id=name, dir=str(tmp_path / name), duration=20)
    edit = Edit.of(play)
    edit.subtitles = [Subtitle(text=t, size=90 + i) for i, t in enumerate(texts)]
    return play, edit, SubtitleBox(edit, lambda: 0, lambda t: None, None, ctl.settings, play.id)


def test_subtitle_template_is_saved_loaded_and_counts_days(ctl, app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    from enso_reels import reel_controls
    asked, answer = [], [True]
    monkeypatch.setattr(reel_controls, "ask", lambda *a: asked.append(a[1]) or answer[0])
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, text="", **kw: asked.append(text) or (text, True))

    play, edit, box = make_box(ctl, tmp_path, "first", "Learning drums\nevery evening\nDay 1", "두 번째")
    assert not box.load_btn.isEnabled() and not box.drop_btn.isEnabled()
    box._save()
    assert asked == ["Learning drums every evening"[:24]] and edit.template == asked[0]
    assert box.saved.currentText() == asked[0] and box.load_btn.isEnabled()
    kept, = Settings.load().templates
    assert [q["text"] for q in kept["cues"]] == ["Learning drums\nevery evening\nDay 1", "두 번째"] and kept["play"] == "first"

    asked.clear()                                       # 다음 판에서 불러오면 글, 크기, 자리는 그대로 날수만 하나 는다
    play, edit, box = make_box(ctl, tmp_path, "second")
    cues, seen = edit.subtitles, []
    box.changed.connect(lambda: seen.append(1))
    box.load_btn.click()
    assert not asked and edit.subtitles is cues and seen        # 미리보기가 같은 목록을 본다
    assert [(q.text, q.size) for q in cues] == [("Learning drums\nevery evening\nDay 2", 90), ("두 번째", 91)]
    assert box.pick.count() == 2 and box.text.toPlainText() == cues[0].text
    assert box.text.textCursor().selectedText() == "2"          # 바로 고쳐 적게
    box.load_btn.click()
    assert not asked and day(cues) == 2                         # 또 눌러도 더 늘지 않는다

    box.text.setPlainText(cues[0].text.replace("Day 2", "Day 7"))
    play.edit = edit.saved(play)
    play.save()
    assert Edit.of(Play.load(play.dir)).template == "Learning drums every eve"
    ctl.settings.used_template(edit.template, edit.subtitles, play.id)      # 그 판의 릴스를 만들었다
    _, edit, box = make_box(ctl, tmp_path, "third")
    box.load_btn.click()
    assert day(edit.subtitles) == 8
    ctl.settings.used_template(edit.template, edit.subtitles, "third")
    ctl.settings.used_template(edit.template, [Subtitle("Day 1")], "first")     # 전에 만든 것을 다시 만들어도
    assert [day(from_template(ctl.settings.templates[0], x)) for x in ("first", "second", "third", "new")] == [1, 7, 8, 9]

    answer[0] = False                                   # 따로 적어 둔 글이 있으면 물어본다
    _, edit, box = make_box(ctl, tmp_path, "fourth", "내가 새로 쓴 글")
    box.load_btn.click()
    assert len(asked) == 1 and edit.subtitles[0].text == "내가 새로 쓴 글" and not edit.template
    answer[0] = True
    box.load_btn.click()
    assert day(edit.subtitles) == 9
    ctl.settings.used_template(edit.template, [Subtitle("Day 1")], "fourth")    # 새로 세기 시작하면 거기서부터
    assert day(from_template(ctl.settings.templates[0], "new")) == 2
    box._drop()
    assert not ctl.settings.templates and not box.saved.isEnabled() and not Settings.load().templates
    assert day(edit.subtitles) == 9                     # 지금 편집하던 글은 남는다


def test_added_subtitle_shows_from_the_start(ctl, app, tmp_path):
    """멈춰 둔 곳에서 '추가' 를 눌러도 처음부터 끝까지 나온다. 전에 늦게 적힌 것은 한 번 눌러 고친다."""
    ed = editor.Editor(ctl, fake_play(str(tmp_path), 3, "640x360", dark=True))
    try:
        ed.show()
        ed._tab(1)
        ed.subs.text.setPlainText("one")
        ed.player.seek(2.0)
        ed.subs._add()
        ed.subs.text.setPlainText("Day 3")
        one, two = ed.edit.subtitles
        assert two.start == 0 and two.end == 0 and not subtitles.sprite(one)[0].intersects(subtitles.sprite(two)[0])
        assert all(q.visible(n, 60) for q in (one, two) for n in (0, 179)) and not ed.subs.late.isVisible()
        ed.subs.start.setValue(1.5)
        ctl.settings.keep_template("t", ed.edit.subtitles, ed.play.id)
        ed.edit.template = "t"
        assert ed.subs.late.isVisible() and "0:02" in ed.subs.late.text()
        ed.subs.late_btn.click()
        assert ed.edit.subtitles[1].start == 0 and not ed.subs.late.isVisible() and not ed.subs.late_btn.isVisible()
        assert [d["start"] for d in ctl.settings.template("t")["cues"]] == [0, 0]
    finally:
        ed.close()


def test_templates_same_name_is_replaced_and_latest_comes_first(ctl, app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    names = ["하나", "둘", "하나", " ", "셋"]
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: (names.pop(0), len(names) != 0))
    _, edit, box = make_box(ctl, tmp_path, "first", "😀 Day 3")
    for _ in range(5):
        box._save()
        edit.subtitles[0] = replace(edit.subtitles[0], text=edit.subtitles[0].text + "!")
    assert [(t["name"], t["cues"][0]["text"]) for t in ctl.settings.templates] == [("하나", "😀 Day 3!!"), ("둘", "😀 Day 3!")]
    edit.template = ""
    box.saved.setCurrentText("둘")
    monkeypatch.setattr("enso_reels.reel_controls.ask", lambda *a: True)
    box.load_btn.click()
    assert edit.template == "둘" and box.text.textCursor().selectedText() == "3"       # 그림 글자가 앞에 있어도
    edit.subtitles[:] = [Subtitle()]
    box.select(0)
    box._save()
    assert box.warning.text() == "자막을 먼저 적어 주세요."


def test_template_follows_the_made_reel(ctl, app, tmp_path, monkeypatch):
    p = fake_play(str(tmp_path), 3, "320x180")
    ctl.settings.keep_template("매일", [Subtitle("Day 4 of osu")], "earlier")
    monkeypatch.setattr(ctl, "make", lambda *a: None)
    ed = editor.Editor(ctl, p)
    try:
        ed.subs.load_btn.click()
        assert ed.canvas.subtitles is ed.edit.subtitles and ed.edit.subtitles[0].text == "Day 5 of osu"
        ed.subs.text.setPlainText("Day 9 of osu")
        ed._make()
        kept, = Settings.load().templates
        assert kept["play"] == p.id and kept["cues"][0]["text"] == "Day 9 of osu"
    finally:
        ed.close()
        app.processEvents()


def test_broken_saved_settings_are_ignored():
    from enso_reels.settings import Settings as S
    import os
    from enso_reels import paths
    os.makedirs(paths.config_dir(), exist_ok=True)
    good = {"name": "a", "play": "", "days": {"x": 1}, "cues": [{"text": "b"}]}
    with open(os.path.join(paths.config_dir(), "settings.json"), "w", encoding="utf-8") as f:
        json.dump({"templates": [good, 5, {**good, "name": 3}, {**good, "days": {"x": "1"}}, {"name": "x"}], "tags": {"그림": ["a", 5]}}, f)
    assert S.load().templates == [good]
    assert PostBox(Edit.of(Play(duration=4)), "", SimpleNamespace(settings=S.load())).groups["그림"].own == ["a"]


# ------------------------------------------------------------ ENSO Reels Studio 에서 가져오기
def tree(folder):
    """파일마다 내용과 고친 때."""
    return {str(f.relative_to(folder)): (f.read_bytes(), f.stat().st_mtime_ns) for f in Path(folder).rglob("*") if f.is_file()}


@pytest.fixture
def old(home):
    """Studio 가 남긴 것: 녹화 여섯(하나는 저장되다 만 것)과 설정."""
    from enso_reels import studio
    root = Path(studio.root())
    for i in range(6):
        d = root / "recordings" / f"20270102_04000{i}_000"
        d.mkdir(parents=True)
        (d / "play.mkv").write_bytes(b"video %d" % i)
        if i != 4:
            Play(id=d.name, dir=str(d), duration=9, edit={"subtitles": [{"text": f"Day {i}"}]}).save()
    (root / "config").mkdir()
    (root / "config" / "settings.json").write_text(json.dumps({"layout": {"kind": "basic", "dim": 81, "accent": "#fe6c90"}, "keep": 3,
                                                               "out_dir": "elsewhere"}), encoding="utf-8")
    return root


@pytest.fixture
def kept(app, home):
    from enso_reels.store import Store

    def start():
        c = Controller(Settings.load(), OfflineSource(), Store(), OfflineSource())
        c.take_over()
        made.append(c)
        return c
    made = []
    yield start
    for c in made:
        c.shutdown()


def test_recordings_and_look_come_over_from_studio(app, home, old, kept):
    from enso_reels import paths
    before = tree(old)
    mine = Settings(layout={"kind": "fill", "dim": 70}, keep=4, out_dir="mine")
    mine.save()
    c = kept()
    assert c.settings.layout["accent"] == "#fe6c90" and (c.settings.keep, c.settings.out_dir) == (4, "mine")
    assert json.loads(Path(mine.path() + ".before-studio").read_text(encoding="utf-8"))["layout"] == mine.layout
    assert wait(app, lambda: len(c.settings.studio) > 1)
    plays = c.store.all()
    assert [p.id[-5] for p in plays] == ["5", "3", "2", "1"]                # 남겨 둘 수만큼, 다 저장된 것만
    assert Path(plays[0].video_path).read_bytes() == b"video 5" and Edit.of(plays[0]).subtitles[0].text == "Day 5"
    assert tree(old) == before                                              # 그쪽 것은 그대로
    assert not (Path(paths.recordings_dir()).parent / "incoming").exists()

    c.store.delete(plays[1].dir)                                            # 지운 것을 다시 가져오지 않는다
    c.settings.layout = {"dim": 10}
    c.settings.save()
    again = kept()
    assert wait(app, lambda: "20270102_040000_000" in again.settings.studio)    # 자리가 나서 다음 것
    assert [p.id[-5] for p in again.store.all()] == ["5", "2", "1", "0"] and again.settings.layout == {"dim": 10}


def test_look_used_here_later_is_kept(app, home, old, kept):
    from enso_reels.store import Store
    Settings(layout={"dim": 55}).save()
    folder = Path(Store().root) / "20270103_000000_000"
    folder.mkdir(parents=True)
    Play(id=folder.name, dir=str(folder), duration=9).save()
    c = kept()
    assert c.settings.layout == {"dim": 55} and not c.settings.studio
    assert wait(app, lambda: len(c.settings.studio) == 5)
    c.settings.keep = 3
    c.store.prune(3, (), c.settings.studio)                                 # 여기서 녹화한 것과 따로 센다
    assert [p.id[-5] for p in c.store.all()] == ["0", "5", "3", "2"] and c.store.all()[0].id == folder.name


def test_studio_copy_that_fails_leaves_nothing_behind(app, home, old, kept, monkeypatch):
    from enso_reels import controller, paths
    monkeypatch.setattr(controller, "MIN_FREE", 1 << 60)
    c = kept()
    assert wait(app, lambda: sum("못 가져옴" in x for x in c.log_lines) == 5)
    assert not c.store.all() and c.settings.studio == ["settings.json"]
    assert not (Path(paths.recordings_dir()).parent / "incoming").exists()


def test_nothing_to_take_over(app, home, kept):
    c = kept()
    app.processEvents()
    assert not c.settings.studio and not c.store.all() and not c.log_lines


def test_recording_can_be_deleted(app, home, old, kept, monkeypatch):
    from enso_reels import window
    c = kept()
    assert wait(app, lambda: len(c.store.all()) == 5 and len(c.settings.studio) == 6)
    asked, answer, changed = [], [False], []
    monkeypatch.setattr(window, "ask", lambda _w, text, *a: asked.append(text) or answer[0])
    c.plays_changed.connect(lambda: changed.append(1))
    p = c.store.all()[0]
    row = window.PlayRow(SimpleNamespace(ctl=c, open_editor=None), p)
    row._delete()
    answer[0] = True
    c.busy.add(p.dir)                       # 편집 창이 열려 있으면 안 지운다
    row._delete()
    assert Path(p.dir).is_dir() and len(asked) == 2 and not changed
    c.busy.clear()
    row._delete()
    assert not Path(p.dir).exists() and changed == [1] and len(c.store.all()) == 4
    row.deleteLater()
