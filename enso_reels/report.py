"""안 될 때 보내 줄 기록 (늘 한국어). 창의 "기록 복사" 버튼이 클립보드에 넣는다."""
from __future__ import annotations

import os
import platform
import re
import time

from . import __version__, lang, link, paths
from .finder import Running
from .osu import OsuSource, base


def report(game_dir: str, game: Running | None, text: str, log: list[str], port: int, osu: OsuSource) -> str:
    """text = 창에 뜬 글. 사용자 이름이 든 경로는 ~ 로 바꾼다."""
    user, over = paths.game_user_dir(), os.path.join(game.folder if game else game_dir, link.OVERRIDE)
    godot = os.path.join(user, "logs", "godot.log")
    lines = [x.strip() for x in link._read(godot).splitlines() if x.strip()]
    bad = [x for x in lines if any(k in x for k in ("ERROR", "enso_reels", "autoload"))]
    files = [n for n in (link.SCRIPT, link.CONFIG, link.STATE) if os.path.isfile(os.path.join(user, n))]
    out = [f"ENSO 릴스 {__version__} / {platform.platform()} / {lang.now()} / {_clock(time.time())}",
           f"상태: {text} (통로 {port})",
           f"고른 폴더: {game_dir or '없음'}",
           f"켜진 ENSO: {game.exe} pid={game.pid}, {_clock(game.started)}에 켬, 스크립트: {link.heard(game.pid) or '안 돎'}"
           if game else "켜진 ENSO: 없음",
           f"override.cfg {_when(over)}: {' / '.join(link._read(over).split())}",
           "연결 파일: " + (", ".join(f"{n} {_when(os.path.join(user, n))}" for n in files) or "없음"),
           f"godot.log {_when(godot)}: {' / '.join([*lines[:1], *bad[:12]])}", *_osu(osu), "", *log[-40:]]
    text, home = "\n".join(out), os.path.expanduser("~")
    for h in (home.replace("\\", "\\\\"), home, home.replace("\\", "/")):
        text = re.sub(re.escape(h), "~", text, flags=re.I) if len(h) > 3 else text
    return text


def _osu(src: OsuSource) -> list[str]:
    game, tosu = src.game, src.tosu
    if game is None:
        return ["켜진 osu!: 없음"]
    state = "읽는 중" if tosu.live else "이 버전의 표가 없음" if tosu.missing else "아직 못 읽음"
    return [f"켜진 osu!: {game.exe} pid={game.pid}, {_clock(game.started)}에 켬, 창 {src.hello.get('win') or '못 찾음'}",
            f"osu! 기록: {src.log.path if src.log else '못 찾음'} (폴더 {base(game)})",
            f"tosu: {state}: {' / '.join(tosu.log[-12:])}"]


def _clock(t: float) -> str:
    return time.strftime("%m-%d %H:%M:%S", time.localtime(t))


def _when(path: str) -> str:
    try:
        return f"({_clock(os.stat(path).st_mtime)})"
    except OSError:
        return "(없음)"
