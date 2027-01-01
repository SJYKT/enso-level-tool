"""켜져 있는 프로그램(ENSO, osu! lazer)과 ENSO 가 있는 곳 찾기: 지금 켜져 있는 것, 설치 기록, 자주 쓰는 폴더.

켜져 있는 ENSO 를 가장 믿는다. ENSO 는 한 PC 에서 하나만 켜지려고 127.0.0.1:47813 을 열어 두니까, 그 통로를 연 프로그램이 ENSO 다
(실행 파일 이름이나 폴더가 달라도 된다)."""
from __future__ import annotations

import os
import re
import sys
import time
from dataclasses import dataclass

EXE = "enso.exe"
OSU, OSU_DLL = "osu!.exe", "osu.Game.dll"       # 예전 osu!(stable)도 osu!.exe 지만 옆에 이 dll 이 없다
ENSO_PORT = 47813
_NOT_GAME = ("enso reels", "enso-reels", "enso multi", "enso-multi", "enso level", "enso-level", "enso.console")
_INSTALLER = ("setup", "install")
SKIP = {"windows", "$recycle.bin", "system volume information", "programdata", "node_modules", "windowsapps", "appdata"}


@dataclass(frozen=True)
class Running:
    """켜져 있는 프로그램."""
    pid: int
    exe: str                # 전체 경로
    started: float          # 켠 시각 (time.time)

    @property
    def folder(self) -> str:
        return os.path.dirname(self.exe)


def is_game_name(name: str) -> bool:
    n = name.lower()
    return (n.startswith("enso") and n.endswith(".exe") and not n.startswith(_NOT_GAME)
            and not any(x in n for x in _INSTALLER))


def game_exe(folder: str) -> str:
    """폴더 바로 안에 있는 ENSO 실행 파일. 없으면 빈 글자."""
    if not folder:
        return ""
    path = os.path.join(folder, EXE)
    if os.path.isfile(path):
        return path
    try:
        names = [x for x in sorted(os.listdir(folder)) if is_game_name(x)]
    except OSError:
        return ""
    return next((p for p in (os.path.join(folder, x) for x in names) if os.path.isfile(p)), "")


def look_around(folder: str, depth: int = 3, seconds: float = 4.0) -> str:
    """고른 폴더나 그 안쪽, 바로 위에서 ENSO 가 있는 폴더 (드라이브를 통째로 고르거나 한 칸 잘못 골라도 되게)."""
    if game_exe(folder):
        return folder
    end = time.monotonic() + seconds
    level = [folder]
    for _ in range(depth):
        below = []
        for d in level:
            if time.monotonic() > end:
                return ""
            try:
                with os.scandir(d) as it:
                    below += [e.path for e in it if e.name.lower() not in SKIP and e.is_dir(follow_symlinks=False)]
            except OSError:
                continue
        for d in sorted(below, key=lambda p: "enso" not in os.path.basename(p).lower()):
            if os.path.isfile(os.path.join(d, EXE)):
                return d
        level = below
    up = os.path.dirname(folder)
    return up if up != folder and game_exe(up) else ""


def places() -> list[str]:
    """ENSO 가 깔려 있을 만한 폴더 (설치 기록에 적힌 곳부터)."""
    out = _registered() if sys.platform == "win32" else []
    for env in ("ProgramFiles(x86)", "ProgramFiles", "ProgramW6432", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            out += [os.path.join(base, "ENSO"), os.path.join(base, "Programs", "ENSO")]
    for drive in _drives():
        out += [os.path.join(drive, *x, "ENSO") for x in ((), ("Program Files (x86)",), ("Program Files",), ("Games",))]
    seen: set[str] = set()
    return [p for p in out if not (os.path.normcase(p) in seen or seen.add(os.path.normcase(p)))]


def exe_in(command: str) -> str:
    """레지스트리에 적힌 명령에서 실행 파일 경로만. 예: "D:\\ENSO\\enso.exe" "%1" """
    m = re.match(r'\s*"([^"]+)"|\s*(.+?\.exe)\b', command, re.I)
    return (m.group(1) or m.group(2)) if m else ""


if sys.platform == "win32":
    import ctypes
    import winreg
    from ctypes import wintypes as w

    _k = ctypes.WinDLL("kernel32", use_last_error=True)
    _u = ctypes.WinDLL("user32")
    _ip = ctypes.WinDLL("iphlpapi")
    _k.OpenProcess.restype = w.HANDLE
    _k.OpenProcess.argtypes = (w.DWORD, w.BOOL, w.DWORD)
    _k.CloseHandle.argtypes = (w.HANDLE,)
    _k.QueryFullProcessImageNameW.argtypes = (w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))
    _k.GetProcessTimes.argtypes = (w.HANDLE, *[ctypes.POINTER(w.FILETIME)] * 4)
    _k.CreateToolhelp32Snapshot.restype = w.HANDLE
    _k.CreateToolhelp32Snapshot.argtypes = (w.DWORD, w.DWORD)
    _k.WaitForSingleObject.argtypes = (w.HANDLE, w.DWORD)
    _k.TerminateProcess.argtypes = (w.HANDLE, w.UINT)
    _each = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    _u.EnumWindows.argtypes = (_each, w.LPARAM)
    _u.GetForegroundWindow.restype = w.HWND
    _u.GetWindowThreadProcessId.argtypes = (w.HWND, ctypes.POINTER(w.DWORD))
    _u.GetClientRect.argtypes = (w.HWND, ctypes.POINTER(w.RECT))
    _u.PostMessageW.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    _u.IsWindowVisible.argtypes = _u.IsIconic.argtypes = (w.HWND,)
    _LIMITED, _SYNC, _TERMINATE = 0x1000, 0x100000, 1

    class _Entry(ctypes.Structure):
        _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                    ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", w.LONG), ("dwFlags", w.DWORD),
                    ("szExeFile", w.WCHAR * 260)]

    _k.Process32FirstW.argtypes = _k.Process32NextW.argtypes = (w.HANDLE, ctypes.POINTER(_Entry))

    class _Row(ctypes.Structure):           # MIB_TCPROW_OWNER_PID
        _fields_ = [(x, w.DWORD) for x in ("state", "addr", "port", "far", "far_port", "pid")]

    def listener(port: int) -> int:
        """이 통로를 열어 둔 프로그램의 번호. 없으면 0."""
        size = w.DWORD(0)
        for _ in range(4):                  # 재는 사이에 표가 커질 수 있다
            buf = ctypes.create_string_buffer(max(size.value, 4))
            r = _ip.GetExtendedTcpTable(buf, ctypes.byref(size), False, 2, 3, 0)    # AF_INET, 듣는 것만
            if r == 0:
                n = w.DWORD.from_buffer(buf).value
                rows = (_Row * n).from_buffer(buf, 4)
                want = int.from_bytes(port.to_bytes(2, "big"), "little")
                return next((x.pid for x in rows if x.port & 0xFFFF == want), 0)
            if r != 122:                    # ERROR_INSUFFICIENT_BUFFER
                return 0
        return 0

    def _processes() -> list[tuple[int, int, str]]:
        """켜져 있는 모든 프로그램의 (번호, 켠 프로그램의 번호, 파일 이름)."""
        snap = _k.CreateToolhelp32Snapshot(2, 0)
        if snap in (None, w.HANDLE(-1).value):
            return []
        out, e = [], _Entry(dwSize=ctypes.sizeof(_Entry))
        ok = _k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out.append((e.th32ProcessID, e.th32ParentProcessID, e.szExeFile))
            ok = _k.Process32NextW(snap, ctypes.byref(e))
        _k.CloseHandle(snap)
        return out

    def _about(pid: int) -> Running | None:
        h = _k.OpenProcess(_LIMITED, False, pid)
        if not h:
            return None
        try:
            name, n = ctypes.create_unicode_buffer(32768), w.DWORD(32768)
            t = [w.FILETIME() for _ in range(4)]
            if not _k.QueryFullProcessImageNameW(h, 0, name, ctypes.byref(n)):
                return None
            _k.GetProcessTimes(h, *[ctypes.byref(x) for x in t])
            at = ((t[0].dwHighDateTime << 32) | t[0].dwLowDateTime) / 1e7 - 11644473600
            return Running(pid, name.value, at)
        finally:
            _k.CloseHandle(h)

    def running() -> Running | None:
        """켜져 있는 ENSO."""
        for pid in (listener(ENSO_PORT), *(p for p, _up, name in _processes() if is_game_name(name))):
            r = _about(pid) if pid and pid != os.getpid() else None
            if r is not None and r.exe.lower().endswith(".exe"):
                return r
        return None

    def osu() -> Running | None:
        """켜져 있는 osu! lazer."""
        for pid, _up, name in _processes():
            r = _about(pid) if name.lower() == OSU else None
            if r is not None and os.path.isfile(os.path.join(r.folder, OSU_DLL)):
                return r
        return None

    def _windows(pid: int) -> list[int]:
        """그 프로그램의 보이는 창."""
        out = []

        def each(hwnd, _):
            if _u.IsWindowVisible(hwnd) and _pid_of(hwnd) == pid:
                out.append(hwnd)
            return True
        _u.EnumWindows(_each(each), 0)
        return out

    def _pid_of(hwnd: int) -> int:
        pid = w.DWORD()
        _u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def window(pid: int) -> tuple[int, int, int] | None:
        """그 프로그램의 가장 큰 창 (번호, 안쪽 너비, 높이). 없거나 내려 두었으면 None."""
        best = None
        for hwnd in _windows(pid):
            r = w.RECT()
            if not _u.IsIconic(hwnd) and _u.GetClientRect(hwnd, ctypes.byref(r)) and r.right * r.bottom > 0 \
                    and (best is None or r.right * r.bottom > best[1] * best[2]):
                best = hwnd, r.right, r.bottom
        return best

    def front() -> int:
        """맨 앞에 있는 창의 프로그램 번호."""
        return _pid_of(_u.GetForegroundWindow())

    def owner(port: int) -> Running | None:
        """이 통로를 연 다른 프로그램. 권한이 없어서 자세히 못 보면 파일 이름만 안다."""
        pid = listener(port)
        if not pid or pid == os.getpid():
            return None
        return _about(pid) or next((Running(pid, name, 0.0) for p, _up, name in _processes() if p == pid), None)

    def has_child(r: Running, name: str) -> bool:
        return any(up == r.pid and x.lower() == name for _p, up, x in _processes())

    def _value(root, key: str, name: str = "") -> str:
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(root, key, 0, winreg.KEY_READ | view) as k:
                    v = winreg.QueryValueEx(k, name)[0]
                    if isinstance(v, str) and v.strip():
                        return os.path.expandvars(v.strip())
            except OSError:
                continue
        return ""

    def _registered() -> list[str]:
        """설치 프로그램이 적어 둔 곳과 .ensz 를 여는 프로그램이 있는 곳."""
        out = []
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            un = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ENSO"
            out += [_value(root, un, "InstallLocation").strip('"'), _value(root, r"Software\ENSO")]
            out += [os.path.dirname(exe_in(_value(root, un, x))) for x in ("UninstallString", "DisplayIcon")]
        for ext in (".ensz", ".enso"):
            kind = _value(winreg.HKEY_CLASSES_ROOT, ext)
            for x in (kind, ext):
                cmd = _value(winreg.HKEY_CLASSES_ROOT, x + r"\shell\open\command") if x else ""
                out.append(os.path.dirname(exe_in(cmd)))
        return [os.path.normpath(x) for x in out if x and os.path.isabs(x)]

    def _drives() -> list[str]:
        bits = _k.GetLogicalDrives()
        names = [f"{chr(65 + i)}:\\" for i in range(26) if bits >> i & 1]
        return [d for d in names if _k.GetDriveTypeW(d) == 3]           # 고정 드라이브만 (USB, 네트워크는 느릴 수 있다)

    def close(r: Running, seconds: float = 8.0) -> bool:
        """창을 닫는다 (X 를 누른 것과 같음). 꺼졌으면 True."""
        for hwnd in _windows(r.pid):
            _u.PostMessageW(hwnd, 0x10, 0, 0)                           # WM_CLOSE
        return ended(r, seconds)

    def ended(r: Running, seconds: float, kill: bool = False) -> bool:
        """꺼질 때까지 기다린다. kill 이면 강제로 끈다."""
        h = _k.OpenProcess(_SYNC | (_TERMINATE if kill else 0), False, r.pid)
        if not h:
            return all(p != r.pid for p, _up, _name in _processes())
        try:
            if kill:
                _k.TerminateProcess(h, 0)
            return _k.WaitForSingleObject(h, int(seconds * 1000)) == 0
        finally:
            _k.CloseHandle(h)

    def start(exe: str) -> None:
        """탐색기에서 더블클릭한 것처럼 켜고 켜질 때까지 기다린다 (이 프로그램의 권한이나 설정이 ENSO 로 넘어가지 않게).
        탐색기가 안 켜 주는 PC 면 직접 켠다."""
        import subprocess
        for go in (lambda: subprocess.Popen(["explorer.exe", exe]), lambda: os.startfile(exe, cwd=os.path.dirname(exe))):
            try:
                go()
            except OSError:
                continue
            end = time.monotonic() + 10
            while time.monotonic() < end:
                if running() is not None:
                    return
                time.sleep(0.2)
else:                                       # 검사용
    def running() -> Running | None:
        return None

    def osu() -> Running | None:
        return None

    def window(pid: int) -> tuple[int, int, int] | None:
        return None

    def front() -> int:
        return 0

    def owner(port: int) -> Running | None:
        return None

    def has_child(r: Running, name: str) -> bool:
        return False

    def _drives() -> list[str]:
        return []

    def close(r: Running, seconds: float = 8.0) -> bool:
        return False

    def ended(r: Running, seconds: float, kill: bool = False) -> bool:
        return False

    def start(exe: str) -> None:
        pass
