import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from enso_multi import __version__, app, build_linux, link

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
        json.dump({"name": "이름", "server": "old"}, f)
    assert link.set_link(str(game), True, lang="en") and link.is_linked(str(game))
    with open(cfg, encoding="utf-8") as f:
        assert json.load(f) == {"name": "이름", "server": link.SERVER, "lang": "en"}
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


def test_linux_installer(tmp_path, monkeypatch):
    # 윈도우에서는 Git에 있는 sh로 같은 설치 파일을 시험한다.
    sh = Path(shutil.which("git")).parents[1] / "bin/sh.exe" if os.name == "nt" else "sh"
    game = tmp_path / "ENSO game"
    installer = game / "ENSO-Multi-Linux.sh"
    build_linux.build(installer)
    assert b"\r" not in installer.read_bytes()
    data = tmp_path / "my data"
    monkeypatch.setenv("XDG_DATA_HOME", data.as_posix())
    user = data / "godot/app_userdata/ENSO"
    override = game / link.OVERRIDE

    def run(*args):
        return subprocess.run([sh, installer.relative_to(tmp_path).as_posix(), *args], cwd=tmp_path, timeout=20)

    assert run().returncode != 0 and not override.exists() and not data.exists()
    (game / "enso.0.7.1.x86_64").touch()
    assert run().returncode == 0
    assert link.is_linked(str(game))
    assert (user / link.SCRIPT).read_text(encoding="utf-8") == Path(link.script_source()).read_text(encoding="utf-8")
    assert (user / link.CA).read_bytes().count(b"BEGIN CERTIFICATE") > 50
    cfg = user / link.CONFIG
    assert json.loads(cfg.read_bytes()) == {"server": link.SERVER}

    cfg.write_bytes(b'{"name":"test","lang":"en"}')
    history = user / "enso_multi_history" / "1.json"
    history.parent.mkdir()
    history.write_bytes(b'{"games":[]}')
    other = REELS + '\n[application]\nEnsoMulti="keep"\n'
    override.write_text(other, encoding="utf-8")
    assert run(game.name).returncode == 0
    assert run().returncode == 0
    assert override.read_text(encoding="utf-8").count(link.LINE) == 1
    assert run("--remove").returncode == 0
    assert override.read_text(encoding="utf-8") == other
    assert cfg.read_bytes() == b'{"name":"test","lang":"en"}'
    assert history.read_bytes() == b'{"games":[]}'


def test_versions_match():
    with open(link.script_source(), encoding="utf-8") as f:
        assert re.search(r'const VERSION := "(.+)"', f.read())[1] == __version__


def test_documents_are_current():
    """STATUS.md 와 DESIGN.md 는 다음에 일하는 AI 가 믿고 시작하는 글이라, 코드와 달라지면 여기서 걸린다."""
    def read(*path):
        with open(os.path.join(os.path.dirname(app.__file__), *path), encoding="utf-8") as f:
            return f.read()
    status, design, server = read("STATUS.md"), read("DESIGN.md"), read("server", "src", "index.js")
    assert re.search(r"^\| 프로그램 \| (\S+) ", status, re.M)[1] == re.search(r"^- (\S+) ", status.split("## 버전마다 한 일")[1], re.M)[1] == __version__
    assert re.search(r"^\| 서버 코드 \| (\S+) ", status, re.M)[1] == re.search(r'const VERSION = "(.+)"', server)[1]
    messages = {a or b for a, b in re.findall(r'case "(\w+)":|\bt: "(\w+)"', server)}
    situations = set(re.findall(r"^func (\w+)_host\(", read("..", "tests", "fake_multi", "driver.gd"), re.M))
    assert len(messages) > 10 and len(situations) > 5
    assert [x for x in messages | situations if f"`{x}`" not in design] == []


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
