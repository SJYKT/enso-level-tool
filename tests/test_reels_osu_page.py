"""osu! 릴스의 프로필 배치: 카드, PP 카운터, 계정과 맵의 정보, 단어마다 칠한 글자, 편집 창. 값은 다 지어낸 것이다."""
import copy
import html
import io
import json
import os
import urllib.error
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QTextCursor

from enso_reels import backdrop, counter, editor, lang, osu_cards, osu_web, panel, subtitles
from enso_reels.canvas import Canvas
from enso_reels.controller import Controller
from enso_reels.layout import BASIC, BOTH, FILL, PAGE, PHOTO, H, Layout, W
from enso_reels.osu_data import Run, chart
from enso_reels.play import ENSO, OSU, Edit, Play
from enso_reels.player import Player
from enso_reels.reel_controls import Words
from enso_reels.reel_text import SAMPLE, Subtitle, later
from enso_reels.render import Job, grab_frame
from enso_reels.rolling import Count
from enso_reels.selftest import fake_play, lavfi
from enso_reels.settings import Settings
from test_reels import app, cut_off, home, rig, styled, wait  # noqa: F401
from test_reels_osu import PLAYS
from test_reels_subtitles import OfflineSource

NAME = "Made Up Name"
USER = {
    "id": 77, "username": NAME, "country_code": "KR", "country": {"code": "KR", "name": "South Korea"}, "profile_hue": 200,
    "is_supporter": True, "avatar_url": "https://a.ppy.sh/77?1.png", "cover_url": "https://assets.ppy.sh/user-profile-covers/77/x.png",
    "follower_count": 12, "mapping_follower_count": 3, "user_achievements": [{"achievement_id": 1}] * 33,
    "rank_history": {"mode": "osu", "data": [90000 - i * 300 for i in range(90)]},
    "daily_challenge_user_stats": {"playcount": 41}, "matchmaking_stats": [
        {"rank": 900, "rating": 1400, "is_rating_provisional": False, "pool": {"active": True}},
        {"rank": 5, "rating": 2400, "pool": {"active": False}}],
    "statistics": {"global_rank": 63300, "global_rank_percent": 0.02, "country_rank": 1234, "pp": 5432.1, "ranked_score": 9876543210,
                   "hit_accuracy": 98.123, "play_count": 23456, "total_score": 87654321098, "total_hits": 4567890, "maximum_combo": 2345,
                   "replays_watched_by_others": 6, "play_time": 1234567, "level": {"current": 99, "progress": 57},
                   "grade_counts": {"ssh": 1, "ss": 20, "sh": 3, "s": 400, "a": 555}}}
SET = {
    "id": 321, "creator": "Mapper Name", "user_id": 5, "user": {"username": "Mapper Name", "avatar_url": "/images/mapper.png"},
    "play_count": 1234567, "favourite_count": 890, "status": "ranked", "ranked": 1, "submitted_date": "2020-01-02T03:04:05Z",
    "ranked_date": "2020-03-04T05:06:07Z", "last_updated": "2020-02-02T00:00:00Z", "video": True, "storyboard": False,
    "ratings": [0, 1, 0, 2, 0, 3, 5, 8, 20, 30, 90], "rating": 9.1, "is_scoreable": True,
    "beatmaps": [{"id": 11, "mode": "osu", "version": "Easy", "difficulty_rating": 1.5, "status": "ranked"},
                 {"id": 12, "mode": "osu", "version": "hard", "difficulty_rating": 5.678, "status": "ranked", "cs": 4, "drain": 5.5,
                  "accuracy": 8.5, "ar": 9.3, "count_circles": 321, "count_sliders": 123, "total_length": 90, "bpm": 190,
                  "owners": [{"id": 6, "username": "Guest Mapper"}]},
                 {"id": 13, "mode": "mania", "version": "hard", "difficulty_rating": 3.3, "status": "ranked"}]}


def profile_page(**kw) -> str:
    data = html.escape(json.dumps({"extras": {}, "user": {**USER, **kw}, "current_mode": "osu"}, ensure_ascii=False))
    return ('<div class="js-react" data-react="nav" data-initial-data="{&quot;x&quot;:1}"></div>'
            f'<div class="js-react" data-react="profile-page" data-initial-data="{data}"></div>')


def map_page(**kw) -> str:
    return f'<script id="json-beatmapset" type="application/json">\n{json.dumps({**SET, **kw})}\n</script>'


def picture(color="#4060ff", size=(64, 64)) -> bytes:
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def site(monkeypatch):
    """osu! 누리집 대신: 부탁받은 주소를 적어 두고 시험용 페이지를 준다. down = 못 여는 주소."""
    s = SimpleNamespace(asked=[], down=set(), user={})

    def get(url):
        s.asked.append(url)
        path = url.removeprefix(osu_web.SITE)
        if path in s.down:
            raise urllib.error.HTTPError(url, 404, "없음", {}, None)
        if path.startswith("/users/"):
            return profile_page(**s.user).encode()
        return map_page().encode() if path.startswith("/beatmapsets/") else picture()
    monkeypatch.setattr(osu_web, "get", get)
    monkeypatch.setattr(osu_web, "_failed", {})
    return s


def recording(folder, size="640x360", seconds=3.0, **kw) -> Play:
    """시험용 osu! 녹화. 누구의 어느 맵인지까지는 안다."""
    os.makedirs(folder, exist_ok=True)
    p = fake_play(str(folder), seconds, size, dark=True)
    p.game, p.back, p.cover = OSU, {"kind": "photo", "amount": 0.0}, "cover.png"
    p.created = "2027-01-02T00:00:00"
    p.chart.update(mode=0, id=12, set=321, stats={"cs": 4.0, "ar": 9.3, "od": 8.5, "hp": 5.5, "circles": 321, "sliders": 123})
    p.player = {"id": 77, "name": NAME}
    p.events = [[0.8 + i * 0.25, i + 1, i // 2, i // 4, int(i > 6), 0, i + 1, i + 1, 99.0, (i + 1) * 9] for i in range(8)]
    img = QImage(640, 360, QImage.Format.Format_RGB32)
    img.fill(QColor("#c0c0c0"))
    assert img.save(p.cover_path)
    p.__dict__.update(kw)
    p.save()
    return p


def rgb(img: QImage) -> np.ndarray:
    return backdrop.pixels(img.convertToFormat(QImage.Format.Format_RGB32))[..., 2::-1].astype(int)


# ------------------------------------------------------------ 배치
def test_three_parts_make_one_piece():
    lay = Layout(kind=PAGE)
    parts = lay.parts(16 / 9)
    assert list(parts) == ["profile", "video", "map"]
    top = y = parts["profile"][1]
    for x, at, w, h in parts.values():
        assert (x, at, w) == (0, y, W) and h % 2 == 0
        y += h
    assert abs(top - (H - y)) <= 2                          # 위와 아래에 같은 만큼 남는다
    assert lay.video_rect(16 / 9) == parts["video"]
    assert list(lay.parts(16 / 9, ("map",))) == ["video", "map"]
    lay.stack = [101, 200, 801]
    assert {(v[0], v[2]) for v in lay.parts(4 / 3).values()} == {(100, 800)}
    for bad in ({"stack": [1, 2]}, {"stack": ["a", 2, 3]}, {"counter": []}, {"counter": [float("nan"), 0, 0]}, {"kind": "x"}):
        got = Layout.from_dict(bad)
        assert (got.kind, got.stack, got.counter) == (BASIC, [], Layout().counter)


def test_each_game_has_its_own_kind(home):
    s = Settings()
    assert s.look(OSU).kind == PAGE and s.look(ENSO).kind == BASIC
    lay = s.look(OSU)
    lay.kind, lay.dim = FILL, 40
    s.keep_look(OSU, lay)
    s.save()
    s = Settings.load()
    assert (s.look(OSU).kind, s.look(ENSO).kind, s.look(ENSO).dim) == (FILL, BASIC, 40)
    lay = s.look(ENSO)
    lay.kind = FILL
    s.keep_look(ENSO, lay)
    s.osu_kind = "없는 것"
    assert s.look(OSU).kind == PAGE and s.look(ENSO).kind == FILL
    s.layout["kind"] = PAGE                                 # 잘못 적혀 있어도 ENSO 에는 프로필이 안 나온다
    assert s.look(ENSO).kind == BASIC


# ------------------------------------------------------------ PP 카운터
def test_pp_counts_like_the_game():
    c = Count([0.0, 1.0, 1.25], [0, 100, 50])
    assert c.at(-1) == c.at(0.99) == c.at(1.0) == 0
    assert c.at(1.2) == pytest.approx(100 * (1 - 0.6 ** 2))             # 끝으로 갈수록 천천히
    assert c.at(1.5) == pytest.approx(50 + 25 * 0.25)                   # 다 세기 전에 또 바뀌면 보이던 75 에서 이어서 센다
    assert c.at(1.75) == c.at(9) == 50


def test_counter_on_the_play(app, tmp_path):
    p = Play(game=OSU, dir=str(tmp_path), width=1920, height=1080, duration=9, clear=6.0, song=[[0, 0]],
             chart={"title": "곡"}, result={"c": [5, 4, 3, 2], "dp": 1234, "max": 9, "acc": 88.0})
    p.events = [[1.0, 1, 0, 0, 0, 0, 1, 1, 100.0, 7], [3.0, 5, 4, 3, 2, 0, 0, 9, 88.0, 1230]]
    lay = Layout(kind=PAGE)
    info = panel.Info.of(p, lay)
    c = counter.Counter(info, lay, p, [(0.0, 8.0)])
    assert c.rgba and not c.x % 2 and not c.y % 2 and not c.size[0] % 2 and not c.size[1] % 2

    def seen(t):
        a = c.draw(t)[..., 3].copy()
        return c.last[:2], a
    assert seen(0.5)[0] == ("0", (0, 0, 0)) and seen(1.6)[0] == ("7", (0, 0, 0)) and seen(3.6)[0] == ("1230", (4, 3, 2))
    assert 7 < int(seen(3.1)[0][0]) < 1230
    assert seen(5.9)[1].max() > 200 and 0 < seen(6.15)[1].max() < 200 and not seen(6.5)[1].any()    # 결과 화면에는 PP 가 따로 있다
    r, a = counter.box(info, lay, p), seen(3.6)[1]
    x, y, w, h = lay.video_rect(p.aspect, info.cards)
    assert x < r.left() and r.right() < x + w / 3 and y < r.top() and r.bottom() < y + h / 2
    rows, cols = np.where(a > 150)
    assert rows.min() + c.y > r.top() - 3 and rows.max() + c.y < r.bottom() + 12 and cols.min() + c.x > r.left() - 3
    assert cols.max() + c.x < r.right() + 3
    # 자리마다 너비가 같아서 수가 바뀌어도 pp 가 떨리지 않는다
    assert {counter._cell(40)} == {c2.cell for c2 in [counter._Type(40, 4)]}


# ------------------------------------------------------------ 누리집
def test_only_ppy_addresses_are_opened():
    for url in ("https://osu.ppy.sh/users/1/osu", "https://a.ppy.sh/1", "https://ppy.sh/"):
        assert osu_web._ours(url)
    for url in ("http://osu.ppy.sh/users/1", "https://evilppy.sh/", "https://osu.ppy.sh.example.com/", "file:///etc/hosts", "https:///x"):
        assert not osu_web._ours(url)
        with pytest.raises(OSError):
            osu_web.get(url)


def test_profile_page_is_read():
    u = osu_web.read_profile(profile_page())
    assert (u["id"], u["name"], u["country"], u["country_name"], u["hue"], u["supporter"]) == (77, NAME, "KR", "South Korea", 200, True)
    assert (u["rank"], u["country_rank"], u["pp"], u["score"], u["acc"], u["plays"]) == (63300, 1234, 5432.1, 9876543210, 98.123, 23456)
    assert (u["total"], u["hits"], u["combo"], u["replays"], u["seconds"], u["level"], u["progress"]) == (
        87654321098, 4567890, 2345, 6, 1234567, 99, 57)
    assert u["grades"] == [1, 20, 3, 400, 555] and u["medals"] == 33 and len(u["history"]) == 90 and u["daily"] == 41
    assert u["ranked_play"] == {"rank": 900, "rating": 1400, "provisional": False}      # 지금 열려 있는 것만
    bare = osu_web.read_profile(profile_page(statistics=None, rank_history=None, matchmaking_stats=None, cover_url=None,
                                             daily_challenge_user_stats=None, profile_hue=None, country=None))
    assert "rank" not in bare and "hue" not in bare and bare["history"] == [] and bare["ranked_play"] == {}
    for page in ("", "<html>점검 중</html>", '<div data-initial-data="{&quot;user&quot;:3">'):
        with pytest.raises(ValueError):
            osu_web.read_profile(page)


def test_map_page_is_read():
    m = osu_web.read_map(map_page(), 12, "osu", "hard")
    assert (m["set"], m["id"], m["creator"], m["owners"], m["plays"], m["likes"]) == (321, 12, "Mapper Name", ["Guest Mapper"], 1234567, 890)
    assert (m["stars"], m["cs"], m["hp"], m["od"], m["ar"], m["circles"], m["sliders"], m["length"]) == (5.678, 4, 5.5, 8.5, 9.3, 321, 123, 90)
    assert m["ranked"].startswith("2020-03-04") and "updated" not in m and m["ratings"] == [1, 0, 2, 0, 3, 5, 8, 20, 30, 90]
    assert [d["id"] for d in m["diffs"]] == [11, 12]                                    # 같은 모드만
    assert osu_web.read_map(map_page(), 999, "osu", "hard")["id"] == 12                 # 고친 맵이면 이름으로
    m = osu_web.read_map(map_page(ranked=-2, status="graveyard", is_scoreable=False), 13, "mania")
    assert m["updated"].startswith("2020-02-02") and "ranked" not in m and m["ratings"] == [] and m["stars"] == 3.3
    with pytest.raises(ValueError):
        osu_web.read_map("<html></html>", 1, "osu")


def test_page_is_fetched_once_and_kept_with_the_recording(site, tmp_path):
    p = recording(tmp_path / "a")
    other = Play.load(p.dir)
    assert osu_web.missing(p) == (True, True)
    assert osu_web.complete(p) == []
    assert sorted(site.asked) == sorted(["https://osu.ppy.sh/users/77/osu", "https://osu.ppy.sh/beatmapsets/321", USER["avatar_url"],
                                         USER["cover_url"], "https://osu.ppy.sh/images/mapper.png"])
    assert p.player["from"] == "web" and p.player["rank"] == 63300 and p.page["likes"] == 890
    for name in (p.player["avatar"], p.player["cover"], p.page["avatar"]):
        assert not QImage(p.path(name)).isNull()
    assert Play.load(p.dir).player == p.player and osu_web.missing(p) == (False, False)
    site.asked.clear()
    assert osu_web.complete(p) == [] == osu_web.complete(other)
    assert not site.asked and other.player == p.player and other.page == p.page         # 다른 창이 받아 둔 것을 쓴다
    site.user = {"id": 78, "username": "Other Name"}
    assert osu_web.complete(other, {"name": "Other Name"}, again=True) == []
    assert "https://osu.ppy.sh/users/%40Other%20Name/osu" in site.asked or "https://osu.ppy.sh/users/@Other%20Name/osu" in site.asked
    osu_web.adopt(p)
    assert p.player["name"] == "Other Name"


def test_page_failures_are_told_and_not_repeated_at_once(site, tmp_path, monkeypatch):
    p = recording(tmp_path / "a")
    site.down = {"/users/77/osu"}
    assert osu_web.complete(p) == ["/users/77/osu → 404"]
    assert p.page["likes"] == 890 and p.player == {"id": 77, "name": NAME}              # 받은 것만 적는다
    assert Play.load(p.dir).page["likes"] == 890
    site.asked.clear()
    assert osu_web.complete(p) == ["/users/77/osu → 404"] and not site.asked            # 곧바로 다시 두드리지 않고, 까닭은 그대로 알린다
    site.down.clear()
    monkeypatch.setattr(osu_web, "AGAIN", 0)
    assert osu_web.complete(p) == [] and p.player["rank"] == 63300
    guest = recording(tmp_path / "b", player={})
    guest.chart.pop("set")
    site.asked.clear()
    assert osu_web.complete(guest) == [] and not site.asked                             # 로그인 안 함, 누리집에 없는 맵
    assert osu_web.complete(guest, {"id": 77, "name": NAME}) == [] and guest.player["rank"] == 63300
    enso = recording(tmp_path / "c", game=ENSO)
    site.asked.clear()
    assert osu_web.complete(enso) == [] and not site.asked


def test_account_from_tosu():
    d = copy.deepcopy(PLAYS["hddt"]["last"])
    d["profile"] = {"id": 77, "name": NAME, "level": 99.57, "accuracy": 98.1, "pp": 5432, "playCount": 23456, "globalRank": 63300,
                    "rankedScore": 9876543210, "countryCode": {"name": "KR", "number": 1}}
    d["beatmap"] |= {"id": 12, "set": 321, "status": {"name": "ranked", "number": 4}}
    run = Run()
    run.add(1, d)
    got = run.finish({}, False)
    assert got["player"] == {"id": 77, "name": NAME, "country": "KR", "country_name": "South Korea", "rank": 63300, "pp": 5432, "acc": 98.1,
                             "plays": 23456, "score": 9876543210, "level": 99, "progress": 57}
    c, s = got["chart"], d["beatmap"]["stats"]
    assert (c["id"], c["set"], c["stats"]["status"]) == (12, 321, "ranked")
    assert (c["stats"]["ar"], c["stats"]["cs"], c["stats"]["circles"]) == (s["ar"]["converted"], s["cs"]["converted"], s["objects"]["circles"])
    for guest in (None, {}, {"id": 0, "name": "Guest"}, {"id": -1, "name": "x"}, {"id": 3, "name": ""}):
        assert osu_web.of_tosu(guest) == {}
    for k, v in (("id", -1), ("set", 0)):                   # 누리집에 없는 맵
        d["beatmap"][k] = v
    bare = chart(d, 1.0, False, {})
    assert "id" not in bare and "set" not in bare


def test_card_shows_the_values_of_this_play(site, tmp_path):
    p = recording(tmp_path)
    c = osu_web.card(p)
    assert (c["title"], c["diff"], c["creator"], c["cs"], c["stars"], c["bpm"]) == (p.title, p.diff_name, "mapper", 4.0, 7.25, 174)
    osu_web.complete(p)
    c = osu_web.card(p)
    assert (c["creator"], c["stars"], c["length"], c["plays"], c["mods"]) == ("Mapper Name", 5.67, 90, 1234567, "")
    p.mods, p.rate = {"name": "HDDT", "speed": 1.5}, 1.5
    p.chart["stats"] = {"cs": 4.0, "ar": 10.3, "od": 9.8, "hp": 5.5}
    c = osu_web.card(p)                                     # 모드를 켜면 게임에서 본 값
    assert (c["ar"], c["od"], c["stars"], c["length"], c["bpm"], c["mods"]) == (10.3, 9.8, 7.25, 60, 262, "+HDDT")


# ------------------------------------------------------------ 카드 그림
def card(p, name, lay=None):
    lay = lay or Layout(kind=PAGE)
    info = panel.Info.of(p, lay)
    x, y, w, h = lay.parts(p.aspect, info.cards)[name]
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(0)
    q = QPainter(img)
    q.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    q.translate(-x, -y)
    osu_cards.draw_card(q, name, info, lay, p.aspect)
    q.end()
    return rgb(img)


def test_cards_draw_with_anything_known_or_not(app, site, tmp_path):
    p = recording(tmp_path)
    osu_web.complete(p)
    full = {n: card(p, n) for n in ("profile", "map")}
    assert all(a.std() > 15 for a in full.values()), {n: a.std() for n, a in full.items()}
    for key in p.player.keys() - {"name"}:                  # 어느 것을 몰라도 그려진다
        old = p.player.pop(key)
        assert card(p, "profile").shape == full["profile"].shape, key
        p.player[key] = old
    for key in list(p.page):
        old = p.page.pop(key)
        assert card(p, "map").shape == full["map"].shape, key
        p.page[key] = old
    p.player, p.page, p.cover = {"name": NAME}, {}, ""
    p.chart = {"title": "곡"}
    assert card(p, "profile").std() > 3 and card(p, "map").std() > 3
    p.player = {**osu_web.read_profile(profile_page(username="가나다 漢字 " * 9)), "pp": 99999999, "score": 10 ** 18}
    p.chart.update(title="아주 긴 제목 " * 20, source="x" * 200, diff="y" * 200)
    for mode in range(4):
        p.chart["mode"] = mode
        assert card(p, "profile").std() > 15 and card(p, "map").std() > 3


def test_no_profile_card_without_an_account(app, tmp_path):
    p, lay = recording(tmp_path, player={}), Layout(kind=PAGE)
    assert panel.Info.of(p, lay).cards == ("map",)
    p.player = {"name": NAME}
    assert panel.Info.of(p, lay).cards == ("profile", "map")
    lay.hide = ["map"]
    assert panel.Info.of(p, lay).cards == ("profile",)


def test_reel_and_preview_look_the_same(app, site, tmp_path):
    p = recording(tmp_path)
    osu_web.complete(p)
    lay = Layout(kind=PAGE, rear=PHOTO)
    e = Edit(start=0.6, end=2.9, fade_out=0, hold=0, subtitles=[
        Subtitle("Day 7 of 시험\n끝!", y=1380, size=76, outline=0, marks=((0, 5, "#00ff00"),))])
    made = Job(p, lay, e, out_dir=str(tmp_path / "out")).run()
    assert not made.note
    cv = Canvas(p, lay)
    cv.resize(540, 960)
    cv.guides = False
    cv.subtitles = e.subtitles
    cv.set_segments(e.segments(p))
    cv.set_back(backdrop.look(p))
    info = panel.Info.of(p, lay)
    for t in (0.7, 1.6, 2.6):
        cv.image, cv.t = grab_frame(p, t), t
        shown = rgb(cv.grab().toImage())
        out = grab_frame(Play(video=made.video), t - e.start)
        small = rgb(out.scaledToWidth(540, Qt.TransformationMode.SmoothTransformation))
        assert np.abs(shown - small).mean() < 4, t
        full = rgb(out)
        for name in ("profile", "map"):
            x, y, w, h = lay.parts(p.aspect, info.cards)[name]
            a, b = full[y:y + h, x:x + w], card(p, name)
            if name == "map":                               # 글자가 겹친 윗부분은 빼고
                a, b = a[230:], b[230:]
            assert np.abs(a - b)[40:-40, 40:-40].mean() < 5, (name, t)
        green = (full[..., 1] > 170) & (full[..., 0] < 110) & (full[..., 2] < 110)
        rows, cols = np.where(green[1300:1460])
        assert len(rows) > 300 and cols.max() < 540         # "Day 7" 만 칠해졌다
        r = counter.box(info, lay, p)
        white = (full.min(axis=2) > 225)[int(r.top()):int(r.bottom()), int(r.left()):int(r.right())].sum()
        assert white > 300 if t < 2 else white < 20


def test_only_osu_reels_ask_for_the_page(rig, app, home, monkeypatch):
    c, _g, _root = rig
    asked, looks = [], []
    monkeypatch.setattr(osu_web, "complete", lambda play, user=None, again=False: asked.append((play.game, user)) or [])

    def fake(play, layout, edit, **kw):
        looks.append((play.game, layout.kind, [q.text for q in edit.subtitles]))
        return SimpleNamespace(run=lambda: SimpleNamespace(folder=str(home), seconds=1, note="", encoder=""), play=play, cancel=lambda: None)
    monkeypatch.setattr("enso_reels.controller.Job", fake)
    c.settings.osu_user = {"id": 77, "name": NAME}
    c.settings.osu_texts = [{"date": "2027-01-01", "text": "Day 61 of osu!", "keep": True}]
    for i, game in enumerate((ENSO, OSU)):
        p = recording(home / f"p{i}", game=game, id=f"p{i}")
        c.make(p)
        assert wait(app, lambda: c.jobs[p.id]["state"] in ("done", "fail")), c.jobs
    assert looks == [(ENSO, BASIC, []), (OSU, PAGE, ["Day 62 of osu!"])]
    assert asked == [(OSU, {"id": 77, "name": NAME})]


# ------------------------------------------------------------ 글자
def test_day_number_goes_up_with_its_color():
    q = Subtitle("Day 9 of playing OSU!", marks=((0, 5, "#111111"), (17, 21, "#222222")))
    n = later(q, 1)
    assert n.text == "Day 10 of playing OSU!" and n.marks == ((0, 6, "#111111"), (18, 22, "#222222"))
    for old, new in (("day 62", "day 65"), ("Hari ke-62 main", "Hari ke-65 main"), ("62일차 기록", "65일차 기록"), ("62일째", "65일째"),
                     ("DAY #62", "DAY #65"), ("Today 62", "Today 62"), ("4 digit", "4 digit"), ("", "")):
        assert later(Subtitle(old), 3).text == new
    assert later(Subtitle("Day 2"), -9).text == "Day 1"


def test_marks_are_saved_and_checked(tmp_path):
    p = Play(dir=str(tmp_path), duration=5)
    e = Edit.of(p)
    e.subtitles = [Subtitle("가나다 abc", marks=((0, 2, "#7be9ff"), (4, 7, "#ff8fd0")), keep=True)]
    p.edit = json.loads(json.dumps(e.saved(p)))
    assert Edit.of(p).subtitles == e.subtitles
    for bad in ([[2, 1, "#ffffff"]], [[0, 2, "red"]], [[0, 2]], [["0", 2, "#ffffff"]], "x", [[9, 12, "#ffffff"]], [[True, 2, "#ffffff"]]):
        assert Subtitle.load({"text": "가나다", "marks": bad}).marks == ()
    assert Subtitle.load({"text": "가나다", "marks": [[1, 99, "#ffffff"], [0, 1, "#ffffff"]]}).marks == ((1, 3, "#ffffff"),)


def test_only_marked_words_change_color(app):
    rect, img = subtitles.sprite(Subtitle("MMMM MMMM", size=80, outline=0, shadow=False, marks=((5, 9, "#ff0000"),)))
    a = backdrop.pixels(img.convertToFormat(QImage.Format.Format_RGBA8888))
    solid = a[..., 3] > 250
    left, right = solid[:, :img.width() // 2], solid[:, img.width() // 2:]
    assert left.sum() > 500 and right.sum() > 500
    assert (a[:, :img.width() // 2][left][:, 1] > 240).all() and (a[:, img.width() // 2:][right][:, 1] < 15).all()


def test_color_follows_the_letters_while_typing(app):
    w = Words()
    text, marks = "🎵 Day 1\nOSU!", ((2, 7, "#7be9ff"), (8, 12, "#ff8fd0"))
    w.show_text(text, marks)
    assert w.read() == (text, marks)
    c = w.textCursor()
    c.setPosition(0)
    c.insertText("ab")
    assert w.read() == ("ab" + text, ((4, 9, "#7be9ff"), (10, 14, "#ff8fd0")))
    c.setPosition(12)                                        # 이모지는 Qt 에서 두 글자라서 하나씩 밀린다
    c.setPosition(13, QTextCursor.MoveMode.KeepAnchor)
    w.setTextCursor(c)
    assert w.part() and c.selectedText() == "S"
    w.paint("#ffe063")
    assert w.read()[1] == ((4, 9, "#7be9ff"), (10, 11, "#ff8fd0"), (11, 12, "#ffe063"), (12, 14, "#ff8fd0"))
    w.show_text("새 글", ())
    assert w.read() == ("새 글", ())


def test_texts_of_the_last_reel_come_along(home):
    s = Settings()
    first = Play(game=OSU, created="2027-01-02T09:00:00", duration=5)
    s.keep_texts(first, [SAMPLE, Subtitle("이번만"), Subtitle("  ", keep=True)])
    s.save()
    s = Settings.load()
    assert [q.text.split("\n")[0] for q in s.texts(first)] == ["Day 1 of playing OSU! till"]
    later_play = Play(game=OSU, created="2027-01-05T23:00:00", duration=5)
    assert s.texts(later_play)[0].text.startswith("Day 4 of") and s.texts(Play(game=ENSO, created="2027-01-05", duration=5)) == []
    e = Edit.of(later_play, s.texts(later_play))
    assert e.given and e.subtitles[0].marks[1:] == SAMPLE.marks[1:]
    e.subtitles = []
    later_play.edit = e.saved(later_play)                   # 이 릴스에서는 지웠다
    assert Edit.of(later_play, s.texts(later_play)).subtitles == []
    s.osu_texts[0]["date"] = "?"
    assert s.texts(later_play)[0].text.startswith("Day 1 of")


# ------------------------------------------------------------ 편집 창
@pytest.fixture
def ctl(app, home, site, monkeypatch):
    monkeypatch.setattr(editor, "Player", lambda path, parent, sound=True, rate=1: Player(path, parent, sound=False, rate=rate))
    c = Controller(Settings(out_dir=str(home / "out"), open_folder=False), OfflineSource(), None, OfflineSource())
    yield c
    c.shutdown()


def test_editor_shows_the_page_only_for_osu(ctl, app, tmp_path):
    enso = editor.Editor(ctl, recording(tmp_path / "e", game=ENSO))
    assert [b.kind for b in enso.kinds.buttons()] == [BASIC, FILL] and not enso.of_page and enso.lay.kind == BASIC
    enso.close()
    ed = editor.Editor(ctl, recording(tmp_path / "o"))
    try:
        ed.show()
        assert [b.kind for b in ed.kinds.buttons()] == [PAGE, BOTH, BASIC, FILL] and ed.lay.kind == PAGE
        assert wait(app, lambda: ed.play.page.get("likes") == 890 and ed.fetch_btn.isEnabled())
        assert ed.user.text() == NAME and ed.canvas.info.cards == ("profile", "map") and not ed.page_state.isVisible()
        assert all(w.isVisible() for w in ed.of_page) and not any(w.isVisible() for w in ed.of_panel)
        ed.items["map"].setChecked(False)
        assert ed.canvas.info.cards == ("profile",)
        ed.kinds.buttons()[1].click()                           # 인포 창과 프로필을 같이
        assert ed.lay.kind == BOTH and ed.canvas.info.cards == ("profile",) and panel.stat_items(ed.canvas.info, ed.lay)
        assert all(w.isVisible() for w in ed.of_page + ed.of_panel) and not ed.items["map"].isVisible()
        x, y, w, h = ed.lay.video_rect(ed.play.aspect)
        assert ed.lay.card_rect(ed.play.aspect)[:3] == (x, y + h, w) and [n for n, _ in ed.canvas.rects()] == ["panel", "card", "video"]
        before = ed.canvas.grab().toImage()
        ed.fonts["name"][0].setValue(150)
        assert ed.lay.fonts == {"name": 150} and ed.canvas.grab().toImage() != before
        ed.kinds.buttons()[2].click()
        assert ed.lay.kind == BASIC and not any(w.isVisible() for w in ed.of_page) and all(w.isVisible() for w in ed.of_panel)
    finally:
        ed.close()
    s = Settings.load()
    assert s.look(OSU).kind == BASIC and s.look(ENSO).kind == BASIC and s.osu_user == {"id": 77, "name": NAME}


def test_account_can_be_typed(ctl, site, app, tmp_path):
    site.down = {"/users/@Typo/osu"}
    ctl.settings.osu_user = {"name": "Typo"}
    p = recording(tmp_path, player={})
    osu_web.complete(p, ctl.settings.osu_user)                      # 방금 못 받은 녹화를 편집 창으로 열었다
    ed = editor.Editor(ctl, p)
    assert wait(app, lambda: ed.fetch_btn.isEnabled()) and "못 받았어요" in ed.page_state.text()
    ed.close()
    ctl.settings.osu_user = {}
    ed = editor.Editor(ctl, p)
    try:
        ed.show()
        assert wait(app, lambda: ed.fetch_btn.isEnabled() and ed.play.page)
        assert ed.canvas.info.cards == ("map",) and ed.page_state.text()
        ed.user.setText(" @Typo ")
        ed.fetch_btn.click()
        assert not ed.fetch_btn.isEnabled()
        assert wait(app, lambda: ed.fetch_btn.isEnabled())
        assert "못 받았어요" in ed.page_state.text() and not ed.play.player.get("name")
        ed.user.setText(NAME)
        ed.fetch_btn.click()
        assert wait(app, lambda: ed.play.player.get("rank") == 63300 and ed.fetch_btn.isEnabled())
        assert ed.canvas.info.cards == ("profile", "map") and ed.page_state.isHidden() and ctl.settings.osu_user["id"] == 77
    finally:
        ed.close()


def test_sample_text_is_kept_for_the_next_reel(ctl, app, tmp_path):
    ed = editor.Editor(ctl, recording(tmp_path / "1"))
    ed.subs._sample()
    assert ed.subs.text.textCursor().selectedText() == "1"          # 바로 날수를 적을 수 있다
    ed.subs.text.textCursor().insertText("62")
    q = ed.edit.subtitles[0]
    assert q.text.startswith("Day 62 of") and q.keep and q.marks[0] == (0, 6, "#7be9ff")
    x, y, w, h = ed.lay.video_rect(ed.play.aspect, ed.canvas.info.cards)
    assert q.y == y + h + 96
    c = ed.subs.text.textCursor()
    c.setPosition(7)
    c.setPosition(9, QTextCursor.MoveMode.KeepAnchor)
    ed.subs.text.setTextCursor(c)
    ed.subs._ink("#ffe063")
    assert (7, 9, "#ffe063") in ed.edit.subtitles[0].marks and ed.edit.subtitles[0].color == "#ffffff"
    c.clearSelection()
    ed.subs.text.setTextCursor(c)
    ed.subs._ink("#9dff8f")
    assert ed.edit.subtitles[0].color == "#9dff8f" and len(ed.edit.subtitles[0].marks) == 4
    ed.close()
    nxt = editor.Editor(ctl, recording(tmp_path / "2", created="2027-01-04T01:00:00"))
    assert nxt.edit.subtitles[0].text.startswith("Day 64 of") and nxt.subs.text.toPlainText().startswith("Day 64 of")
    nxt.subs._delete()                                              # 이 릴스에서만 뺀다
    nxt.close()
    assert Edit.of(Play.load(str(tmp_path / "2")), ctl.settings.texts(nxt.play)).subtitles == []
    last = editor.Editor(ctl, recording(tmp_path / "3", created="2027-01-05T01:00:00"))
    assert last.edit.subtitles[0].text.startswith("Day 65 of")
    last.subs.keep.setChecked(False)                                # 이제 그만
    last.close()
    assert ctl.settings.osu_texts == [] and Settings.load().osu_texts == []
    enso = editor.Editor(ctl, recording(tmp_path / "4", game=ENSO))
    assert not enso.subs.keep.isVisibleTo(enso) and not any(q.text for q in enso.edit.subtitles)
    enso.close()


@pytest.mark.parametrize("code", ["ko", "en", "id"])
def test_osu_editor_texts_fit(ctl, styled, app, tmp_path, code):
    lang.use(code)
    ed = editor.Editor(ctl, recording(tmp_path))
    try:
        ed.show()
        ed.resize(980, 780)
        assert wait(app, lambda: ed.fetch_btn.isEnabled())
        for b in ed.kinds.buttons():
            b.click()
            for i in range(3):
                ed._tab(i)
                app.processEvents()
                assert wait(app, lambda: not cut_off(ed), 1), (b.kind, i, cut_off(ed))
    finally:
        ed.close()


def test_group_and_counter_move_with_the_mouse(app, site, tmp_path):
    p = recording(tmp_path)
    osu_web.complete(p)
    lay = Layout(kind=PAGE)
    cv = Canvas(p, lay)
    cv.resize(540, 960)
    cv.set_segments([(0.5, 2.0)])
    cv.t = 1.0
    k, ox, oy = cv._fit()

    def drag(a, b):
        def event(pt):
            return SimpleNamespace(position=lambda: QPointF(pt.x() * k + ox, pt.y() * k + oy), button=lambda: Qt.MouseButton.LeftButton)
        cv.mousePressEvent(event(a))
        cv.mouseMoveEvent(event((a + b) / 2))
        cv.mouseMoveEvent(event(b))
        cv.mouseReleaseEvent(event(b))
    box = dict(cv.rects())
    assert list(box) == ["counter", "stack"] and box["stack"].width() == W
    before, mid = box["counter"], QPointF(700, lay.parts(p.aspect)["map"][1] + 200)
    drag(before.center(), before.center() + QPointF(200, 60))
    now = dict(cv.rects())["counter"]
    assert now.topLeft().x() == pytest.approx(before.x() + 200, abs=2) and now.y() == pytest.approx(before.y() + 60, abs=2)
    assert now.width() == pytest.approx(before.width(), abs=1) and not lay.stack
    drag(now.bottomRight(), now.bottomRight() + QPointF(60, 30))
    big = dict(cv.rects())["counter"]
    assert big.width() > now.width() * 1.15 and big.topLeft().x() == pytest.approx(now.x(), abs=2)
    drag(big.topLeft(), big.topLeft() - QPointF(40, 20))
    huge = dict(cv.rects())["counter"]
    assert huge.width() > big.width() and huge.bottomRight().x() == pytest.approx(big.right(), abs=4)
    share = (huge.x() - box["stack"].x()) / box["stack"].width()
    drag(mid, mid + QPointF(0, 120))                                # 덩어리를 옮기면 카운터도 따라간다
    moved = dict(cv.rects())
    assert moved["stack"].y() == pytest.approx(box["stack"].y() + 120, abs=2) and moved["counter"].y() == pytest.approx(huge.y() + 120, abs=3)
    drag(moved["stack"].bottomRight(), moved["stack"].bottomRight() - QPointF(300, 0))
    small = dict(cv.rects())
    assert small["stack"].width() == pytest.approx(W - 300, abs=3) and small["stack"].topLeft() == moved["stack"].topLeft()
    assert (small["counter"].x() - small["stack"].x()) / small["stack"].width() == pytest.approx(share, abs=0.01)
    assert Layout.from_dict(json.loads(json.dumps(lay.to_dict()))) == lay
    lay.hide = ["counter"]
    cv.refresh()
    assert [n for n, _ in cv.rects()] == ["stack"]


# ------------------------------------------------------------ 가려지는 길
def lit_recording(folder, lights=True, **kw) -> Play:
    """매니아처럼 가운데 길이 배경을 가리고, 마지막 노트 뒤에는 게임이 배경을 0.3 만큼 밝히는 녹화."""
    p = recording(folder, seconds=4.0, **kw)
    p.chart.update(mode=3, keys=4)
    p.events = [[0.6 + i * 0.1, i + 1, 0, 0, 0, 0, i + 1, i + 1, 100.0, i] for i in range(12)]
    p.clear, p.duration = 3.0, 4.0
    grey = round(0xc0 * 0.3)
    lit = f"drawbox=c=0x{grey:02x}{grey:02x}{grey:02x}:t=fill:enable='between(t,2.1,3)'," if lights else ""
    lavfi(p.video_path, 4, f"color=black:s=640x360:r=60,format=rgb24,{lit}drawbox=x=220:y=0:w=200:h=360:c=black:t=fill,"
          "drawbox=x=300:y='mod(t*400,360)':w=40:h=12:c=white:t=fill,drawbox=c=gray:t=fill:enable='gte(t,3)'",
          "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12",
          "-pix_fmt", "yuv420p", "-c:a", "flac")
    return p


def test_lanes_that_hide_the_background_are_measured(app, tmp_path):
    p = lit_recording(tmp_path / "a", player={})
    back = backdrop.look(p)
    assert back.fits and back.lane is None and back.open.shape == (360, 640)
    assert back.open[:, 20:210].min() > 0.9 and back.open[:, 430:620].min() > 0.9 and back.open[:, 232:408].max() < 0.1
    for lay in (Layout(kind=PAGE, hide=["map", "counter"]), Layout(kind=FILL, focus=0.3)):
        e = Edit(start=1.0, end=1.6, fade_out=0, hold=0)
        made = Job(p, lay, e, out_dir=str(tmp_path / "out")).run()
        assert not made.note
        cv = Canvas(p, lay)
        cv.resize(540, 960)
        cv.guides = False
        cv.set_segments(e.segments(p))
        cv.set_back(back)
        cv.image, cv.t = grab_frame(p, 1.3), 1.3
        shown, out = rgb(cv.grab().toImage()), rgb(grab_frame(Play(video=made.video), 0.3).scaledToWidth(
            540, Qt.TransformationMode.SmoothTransformation))
        assert np.abs(shown - out).mean() < 4, lay.kind
        if lay.kind == PAGE:
            y = 480
            assert abs(out[y, 60].mean() - 58) < 6 and out[y, 200].mean() < 6 and out[y, 340].mean() < 6     # 바깥만 밝다
    dark = lit_recording(tmp_path / "b", lights=False, player={})   # 배경을 밝히지 않게 해 둔 사람: 예전 방식으로
    back = backdrop.look(dark)
    assert back.open is None and back.lane is not None and back.fits


def test_background_rules_of_the_game(tmp_path, app):
    p = recording(tmp_path)
    assert backdrop.look(p).fits
    for name in ("FL", "HDFL", "BL"):
        p.mods = {"name": name}
        assert not backdrop.look(p).fits                            # 게임도 배경을 안 보인다
    p.mods = {"name": "HDHR"}
    assert backdrop.look(p).fits
    p.movie = "movie.mp4"
    lavfi(p.path(p.movie), 1, "color=c=gray:s=640x360:r=30", "-c:v", "libx264")
    assert list(backdrop.look(p).gains(70)) == ["movie"]
    p.back["movie"] = False                                         # osu! 에서 영상을 꺼 둔 사람
    assert list(backdrop.look(p).gains(70)) == [PHOTO]
    sharp = QImage(640, 360, QImage.Format.Format_RGB32)
    sharp.fill(0)
    q = QPainter(sharp)
    q.fillRect(0, 0, 320, 360, QColor("white"))
    q.end()
    back = backdrop.look(p)
    assert np.ptp(rgb(back.picture(sharp, PHOTO, 16 / 9, backdrop.WHOLE, 640, 360))[180, 310:330].mean(axis=1)) > 200
    p.back["blur"] = 1.0
    back = backdrop.look(p)
    assert np.ptp(rgb(back.picture(sharp, PHOTO, 16 / 9, backdrop.WHOLE, 640, 360))[180, 310:330].mean(axis=1)) < 110
    d = copy.deepcopy(PLAYS["hddt"]["last"])
    d["settings"]["background"] = {"dim": 100, "blur": 40, "video": False, "storyboard": False}
    run = Run()
    run.add(1, d)
    assert run.finish({}, False)["back"] == {"kind": "photo", "amount": 0.0, "movie": False, "blur": 0.4}
