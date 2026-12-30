"""게임 연결 켜기/끄기.

게임 파일은 건드리지 않는다. enso.exe 옆에 override.cfg (Godot 이 읽는 추가 설정)를 두고, 거기서 사용자 폴더의
enso_reels_bridge.gd 를 불러오게 한다. override.cfg 를 지우면 원래대로 돌아간다.
게임 폴더가 Program Files 라서 override.cfg 를 쓸 때만 관리자 권한을 한 번 묻는다."""
from __future__ import annotations

import json
import os
import sys

from . import paths
from .lang import tr
from .server import PORT

EXE = "enso.exe"
OVERRIDE = "override.cfg"
SCRIPT = "enso_reels_bridge.gd"
CONFIG = "enso_reels.json"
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
    for d in [saved, *_candidates()]:
        if d and os.path.isfile(os.path.join(d, EXE)):
            return d
    return ""


def _candidates() -> list[str]:
    out = []
    for env in ("ProgramFiles(x86)", "ProgramFiles", "ProgramW6432", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            out += [os.path.join(base, "ENSO"), os.path.join(base, "Programs", "ENSO")]
    return out


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


def is_linked(game_dir: str) -> bool:
    return any(x.strip() == LINE for x in _read(os.path.join(game_dir, OVERRIDE)).splitlines()) if game_dir else False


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


def write_script(start_with_game: bool = True, show_dp: bool = True, port: int = PORT) -> bool:
    """사용자 폴더의 .gd 와 설정을 이 프로그램 것과 똑같이 맞춘다. 게임을 한 번도 안 켰으면(폴더가 없으면) False."""
    folder = paths.game_user_dir()
    if not os.path.isdir(os.path.dirname(folder)):
        return False
    os.makedirs(folder, exist_ok=True)
    with open(paths.data_file("bridge", SCRIPT), encoding="utf-8") as f:
        code = f.read()
    _write_if_new(os.path.join(folder, SCRIPT), code)
    cfg = {"port": port, "exe": _own_command().replace("\\", "/"), "autostart": bool(start_with_game),
           "dp": bool(show_dp), "texts": texts()}
    _write_if_new(os.path.join(folder, CONFIG), json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")
    return True


def _write_if_new(path: str, text: str) -> None:
    if _read(path) == text:
        return
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def remove_script() -> None:
    for name in (SCRIPT, CONFIG, "enso_reels_cover.png"):
        try:
            os.remove(os.path.join(paths.game_user_dir(), name))
        except OSError:
            pass


# ------------------------------------------------------------ 켜기/끄기
def set_link(game_dir: str, on: bool) -> bool:
    """연결을 켜거나 끈다. 권한이 필요하면 관리자 확인 창이 한 번 뜬다. 됐으면 True."""
    try:
        write_override(game_dir, on)
    except OSError:
        if sys.platform != "win32" or not _run_as_admin(game_dir, on):
            return False
    if not on:
        remove_script()
    return is_linked(game_dir) == on


def admin_main(argv: list[str]) -> int:
    """관리자 권한으로 다시 켜졌을 때: --link-on / --link-off 폴더."""
    for flag, on in (("--link-on", True), ("--link-off", False)):
        if flag in argv:
            game_dir = argv[argv.index(flag) + 1]
            if not os.path.isfile(os.path.join(game_dir, EXE)):
                return 2
            try:
                write_override(game_dir, on)
            except OSError:
                return 3
            return 0
    return 1


def _run_as_admin(game_dir: str, on: bool) -> bool:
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
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(i)) or not i.hProcess:
        return False
    k = ctypes.windll.kernel32
    k.WaitForSingleObject(w.HANDLE(i.hProcess), 60000)
    code = w.DWORD(1)
    k.GetExitCodeProcess(w.HANDLE(i.hProcess), ctypes.byref(code))
    k.CloseHandle(w.HANDLE(i.hProcess))
    return code.value == 0
