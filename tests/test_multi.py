import json
import os
import re

from enso_multi import __version__, app, link

REELS = 'config_version=5\n\n[autoload]\n\nEnsoReels="*user://enso_reels_bridge.gd"\n'


def test_override_keeps_other_lines():
    both = link.add_line(REELS)
    assert "EnsoReels=" in both and link.LINE in both
    assert link.add_line(both) == both
    assert link.remove_line(both).split() == REELS.split()
    assert link.remove_line(link.add_line("")) == ""


def test_install_and_remove(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "u"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "u"))
    game = tmp_path / "ENSO"
    game.mkdir()
    (game / link.OVERRIDE).write_text(REELS, encoding="utf-8")
    os.makedirs(link.game_user_dir())
    cfg = os.path.join(link.game_user_dir(), link.CONFIG)
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump({"name": "상준", "server": "old"}, f)
    assert link.set_link(str(game), True, lang="en") and link.is_linked(str(game))
    with open(cfg, encoding="utf-8") as f:
        assert json.load(f) == {"name": "상준", "server": link.SERVER, "lang": "en"}
    script = os.path.join(link.game_user_dir(), link.SCRIPT)
    assert link.is_current()
    with open(script, "a", encoding="utf-8") as f:              # 옛 버전이 들어 있으면 알아챈다
        f.write("# old\n")
    assert not link.is_current()
    link.write_script()
    assert link.is_current()
    with open(os.path.join(link.game_user_dir(), link.CA), encoding="utf-8") as f:
        assert f.read().count("BEGIN CERTIFICATE") > 50
    os.makedirs(os.path.join(link.game_user_dir(), "enso_multi_tmp", "x"))
    assert link.set_link(str(game), False)
    assert (game / link.OVERRIDE).read_text(encoding="utf-8").split() == REELS.split()
    assert os.listdir(link.game_user_dir()) == []


def test_versions_match():
    with open(link.script_source(), encoding="utf-8") as f:
        assert re.search(r'const VERSION := "(.+)"', f.read())[1] == __version__


HANGUL = re.compile("[가-힣]")
STRING = r'"((?:[^"\\]|\\.)*)"'


def marks(text):
    return re.findall(r"%[-.\d]*[a-z%]", text)


def test_every_text_has_english():
    with open(link.script_source(), encoding="utf-8") as f:
        code, table = f.read().split("const EN := {")
    english = dict(re.findall(rf"^\t{STRING}: {STRING},$", table, re.M))
    used = re.findall(rf"_t\({STRING}\)", code)
    assert set(used) == set(english)
    left = re.sub(rf"_t\({STRING}\)", "", "\n".join(re.sub(r"(^|\s)#.*", "", x) for x in code.splitlines()))
    assert [x for x in re.findall(STRING, left) if HANGUL.search(x)] == ["맑은 고딕", "한국어"]        # 글꼴 이름, 말 고르는 버튼
    for ko, en in [*english.items(), *app.EN.items()]:
        assert not HANGUL.search(en) and marks(ko) == marks(en), ko
    with open(app.__file__, encoding="utf-8") as f:
        code = f.read().split("\n}\n", 1)[1]
    assert set(re.findall(r"\bt\([\'\"](.+?)[\'\"]\)", code)) == set(app.EN)
