"""게임에 넣기/빼기.

게임 파일은 건드리지 않는다. enso.exe 옆 override.cfg (Godot 이 읽는 추가 설정)에 한 줄을 넣어 사용자 폴더의 enso_multi.gd 를
불러오게 한다. 릴스 프로그램이 넣은 줄은 그대로 둔다. override.cfg 를 쓸 때만 관리자 권한을 한 번 묻는다."""
from __future__ import annotations

import json
import os
import shutil
import sys

from . import SERVER

EXE = "enso.exe"
OVERRIDE = "override.cfg"
SCRIPT = "enso_multi.gd"
CONFIG = "enso_multi.json"
CA = "enso_multi_ca.pem"
LEFT = ("enso_multi.log", "enso_multi_tmp")          # 게임 안에서 생기는 것
KEY = "EnsoMulti"
LINE = f'{KEY}="*user://{SCRIPT}"'


def game_user_dir() -> str:
    if sys.platform == "win32":
        return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Godot", "app_userdata", "ENSO")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "godot", "app_userdata", "ENSO")


def script_source() -> str:
    root = getattr(sys, "_MEIPASS", None)
    base = os.path.join(root, "enso_multi") if root else os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "bridge", SCRIPT)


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


def is_current() -> bool:
    """게임에 들어 있는 것이 이 프로그램과 같은 버전인지."""
    return _read(os.path.join(game_user_dir(), SCRIPT)) == _read(script_source())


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
def config() -> dict:
    try:
        cfg = json.loads(_read(os.path.join(game_user_dir(), CONFIG)))
    except ValueError:
        cfg = {}
    return cfg if isinstance(cfg, dict) else {}


def set_config(**new) -> None:
    text = json.dumps({**config(), **new}, ensure_ascii=False, indent=1) + "\n"
    with open(os.path.join(game_user_dir(), CONFIG), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def write_script(**new) -> None:
    """사용자 폴더에 스크립트와 설정을 둔다. 전에 적은 이름은 남긴다."""
    folder = game_user_dir()
    os.makedirs(folder, exist_ok=True)
    with open(script_source(), encoding="utf-8") as f:
        code = f.read()
    with open(os.path.join(folder, SCRIPT), "w", encoding="utf-8", newline="\n") as f:
        f.write(code)
    write_ca(folder)
    set_config(server=SERVER, **new)


def write_ca(folder: str) -> None:
    """믿을 수 있는 인증서 목록 (certifi). 윈도우 목록이 덜 채워진 PC 에서도 서버에 연결되게 같이 넣는다."""
    import certifi
    with open(os.path.join(folder, CA), "w", encoding="utf-8", newline="\n") as f:
        f.write(certifi.contents())


def remove_script() -> None:
    for name in (SCRIPT, CONFIG, CA, *LEFT):
        path = os.path.join(game_user_dir(), name)
        try:
            shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
        except OSError:
            pass


def set_link(game_dir: str, on: bool, **new) -> bool:
    """넣거나 뺀다. 권한이 필요하면 관리자 확인 창이 한 번 뜬다. 됐으면 True."""
    if on:
        write_script(**new)              # 줄보다 먼저: 줄만 있고 파일이 없으면 게임이 켜질 때 오류가 난다
    if is_linked(game_dir) != on:
        try:
            write_override(game_dir, on)
        except OSError:
            if sys.platform != "win32" or not _run_as_admin(game_dir, on):
                return False
    if is_linked(game_dir) != on:
        return False
    if not on:
        remove_script()
    return True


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
