"""게임 연결 켜기/끄기.

게임 파일은 건드리지 않는다. enso.exe 옆에 override.cfg (Godot 이 읽는 추가 설정)를 두고, 거기서 사용자 폴더의
enso_reels_bridge.gd 를 불러오게 한다. override.cfg 를 지우면 원래대로 돌아간다.
게임 폴더가 Program Files 라서 override.cfg 를 쓸 때만 관리자 권한을 한 번 묻는다."""
from __future__ import annotations

import json
import os
import sys

from . import finder, paths
from .finder import EXE
from .lang import tr
from .server import PORT

OVERRIDE = "override.cfg"
SCRIPT = "enso_reels_bridge.gd"
CONFIG = "enso_reels.json"
STATE = "enso_reels_state.txt"          # 연결 스크립트가 어디까지 됐는지 적는 곳
KEY = "EnsoReels"
LINE = f'{KEY}="*user://{SCRIPT}"'


# ------------------------------------------------------------ override.cfg 글자
def add_line(text: str) -> str:
    """이미 있는 내용은 그대로 두고 우리 줄만 넣는다."""
    lines = [x for x in text.splitlines() if not x.strip().startswith(KEY + "=")]
    for i, x in enumerate(lines):
        if x.strip().lower() == "[autoload]":
            lines[i + 1:i + 1] = [LINE] if i + 1 < len(lines) and not lines[i + 1].strip() == "" else ["", LINE]
            break
    else:
        if not any(x.strip().startswith("config_version") for x in lines):
            lines[:0] = ["config_version=5", ""]
        lines += ([""] if lines and lines[-1].strip() else []) + ["[autoload]", "", LINE]
    out, prev = [], None
    for x in lines:                     # 빈 줄이 겹치지 않게
        if x.strip() or (prev is not None and prev.strip()):
            out.append(x)
        prev = x
    return "\n".join(out).strip("\n") + "\n"


def remove_line(text: str) -> str:
    """우리 줄을 뺀 내용. 우리가 만든 것밖에 없었으면 빈 글자 (파일을 지우면 됨)."""
    lines = [x for x in text.splitlines() if not x.strip().startswith(KEY + "=")]
    rest = [x for x in lines if x.strip() and x.strip().lower() != "[autoload]"
            and not x.strip().startswith("config_version")]
    return "\n".join(lines).strip("\n") + "\n" if rest else ""


# ------------------------------------------------------------ 게임 폴더
def find_game_dir(saved: str = "") -> str:
    return next((d for d in [saved, *finder.places()] if finder.game_exe(d)), "")


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


def is_linked(game_dir: str) -> bool:
    return any(x.strip() == LINE for x in _read(os.path.join(game_dir, OVERRIDE)).splitlines()) if game_dir else False


def ready_since(game_dir: str) -> float:
    """게임이 연결 스크립트를 읽을 수 있게 된 시각 (time.time). 줄이나 스크립트가 없으면 0. 이보다 먼저 켠 ENSO 는 껐다 켜야 한다."""
    if not is_linked(game_dir):
        return 0.0
    try:
        a, b = os.stat(os.path.join(game_dir, OVERRIDE)), os.stat(os.path.join(paths.game_user_dir(), SCRIPT))
    except OSError:
        return 0.0
    return max(a.st_mtime, getattr(b, "st_birthtime", b.st_mtime))      # 스크립트는 새 버전으로 바뀌어도 처음 생긴 때


def heard(pid: int) -> str:
    """그 ENSO 에 들어간 연결 스크립트가 적은 상태 (loaded, waiting, online). 스크립트가 안 돌고 있으면 빈 글자."""
    x = _read(os.path.join(paths.game_user_dir(), STATE)).split()
    return x[1] if len(x) >= 2 and x[0] == str(pid) else ""


def write_override(game_dir: str, on: bool) -> None:
    """게임 폴더의 override.cfg 를 고친다 (권한이 없으면 PermissionError)."""
    path = os.path.join(game_dir, OVERRIDE)
    old = _read(path)
    new = add_line(old) if on else remove_line(old)
    if new:
        if new != old:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(new)
    elif os.path.isfile(path):
        os.remove(path)


# ------------------------------------------------------------ 게임에 넣는 코드
def _own_command() -> str:
    """게임이 이 프로그램을 켤 때 쓸 실행 파일 (소스에서 돌릴 때는 안 켬)."""
    return sys.executable if getattr(sys, "frozen", False) else ""


def texts() -> dict:
    """게임 안에 보일 글 (프로그램이 꺼져 있을 때도 고른 언어로 나오게 설정에 같이 적는다)."""
    return {"make": tr("방금 플레이 릴스로 제작"), "work": tr("릴스 만드는 중…"), "off": tr("릴스 프로그램이 꺼져 있어요")}


def write_script(start_with_game: bool = True, show_dp: bool = True, port: int = PORT) -> None:
    """사용자 폴더의 .gd 와 설정을 이 프로그램 것과 똑같이 맞춘다. 게임을 한 번도 안 켜서 폴더가 없으면 만든다 (게임이 그대로 쓴다)."""
    folder = paths.game_user_dir()
    os.makedirs(folder, exist_ok=True)
    with open(paths.data_file("bridge", SCRIPT), encoding="utf-8") as f:
        code = f.read()
    _write_if_new(os.path.join(folder, SCRIPT), code)
    cfg = {"port": port, "exe": _own_command().replace("\\", "/"), "autostart": bool(start_with_game),
           "dp": bool(show_dp), "texts": texts()}
    _write_if_new(os.path.join(folder, CONFIG), json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")


def _write_if_new(path: str, text: str) -> None:
    if _read(path) == text:
        return
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def remove_script() -> None:
    for name in (SCRIPT, CONFIG, STATE, "enso_reels_cover.png"):
        try:
            os.remove(os.path.join(paths.game_user_dir(), name))
        except OSError:
            pass


# ------------------------------------------------------------ 켜기/끄기
REFUSED = "관리자 확인 창에서 '예'를 눌러야 해요."
BLOCKED = "ENSO 폴더에 파일을 쓸 수 없어요. 백신에서 ENSO Reels 를 허용한 다음 다시 눌러 주세요."
_CANCELLED = 1223               # 관리자 확인 창에서 '아니요'


def set_link(game_dir: str, on: bool) -> str:
    """연결을 켜거나 끈다. 권한이 필요하면 관리자 확인 창이 한 번 뜬다. 됐으면 빈 글자, 안 됐으면 이유."""
    code = 0
    try:
        write_override(game_dir, on)
    except OSError:
        code = _run_as_admin(game_dir, on) if sys.platform == "win32" else 3
    if is_linked(game_dir) != on:
        return REFUSED if code == _CANCELLED else BLOCKED
    if not on:
        remove_script()
    return ""


def connect(game_dir: str, start_with_game: bool = True, show_dp: bool = True) -> str:
    """처음 연결. 스크립트를 먼저 두고 override.cfg 에 줄을 넣는다. 됐으면 빈 글자, 안 됐으면 이유."""
    try:
        write_script(start_with_game, show_dp)
    except OSError:
        return BLOCKED
    return set_link(game_dir, True)


def refresh(game_dir: str, start_with_game: bool, show_dp: bool) -> bool:
    """연결돼 있으면 게임에 넣는 코드와 설정을 이 프로그램에 맞춘다. 연결돼 있는지를 돌려준다."""
    if not is_linked(game_dir):
        return False
    try:
        write_script(start_with_game, show_dp)
    except OSError:
        pass                    # 못 바꾸면 전에 넣은 것으로 돈다
    return True


def admin_main(argv: list[str]) -> int:
    """관리자 권한으로 다시 켜졌을 때: --link-on / --link-off 폴더."""
    for flag, on in (("--link-on", True), ("--link-off", False)):
        if flag in argv:
            game_dir = argv[argv.index(flag) + 1]
            if not finder.game_exe(game_dir):
                return 2
            try:
                write_override(game_dir, on)
            except OSError:
                return 3
            return 0
    return 1


def _run_as_admin(game_dir: str, on: bool) -> int:
    """관리자로 다시 켜서 admin_main 을 돌린다. 그 결과(0 = 됨)나, 켜지도 못했으면 윈도우 오류 번호."""
    import ctypes
    import subprocess
    from ctypes import wintypes as w

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", w.DWORD), ("fMask", w.ULONG), ("hwnd", w.HWND), ("lpVerb", w.LPCWSTR),
                    ("lpFile", w.LPCWSTR), ("lpParameters", w.LPCWSTR), ("lpDirectory", w.LPCWSTR),
                    ("nShow", ctypes.c_int), ("hInstApp", w.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", w.LPCWSTR), ("hkeyClass", w.HKEY), ("dwHotKey", w.DWORD), ("hIcon", w.HANDLE),
                    ("hProcess", w.HANDLE)]
    args = ["--link-on" if on else "--link-off", game_dir]
    if not getattr(sys, "frozen", False):
        args[:0] = [os.path.abspath(sys.argv[0])]
    i = Info(cbSize=ctypes.sizeof(Info), fMask=0x40, lpVerb="runas", lpFile=sys.executable,     # 끝날 때까지 기다리려고
             lpParameters=subprocess.list2cmdline(args), nShow=0)
    if not ctypes.WinDLL("shell32", use_last_error=True).ShellExecuteExW(ctypes.byref(i)) or not i.hProcess:
        return ctypes.get_last_error() or 1
    k = ctypes.windll.kernel32
    k.WaitForSingleObject(w.HANDLE(i.hProcess), 60000)
    code = w.DWORD(1)
    k.GetExitCodeProcess(w.HANDLE(i.hProcess), ctypes.byref(code))
    k.CloseHandle(w.HANDLE(i.hProcess))
    return code.value
