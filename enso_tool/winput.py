"""ENSO 편집기 창에 키/마우스 입력을 보내 커스텀 도형을 대신 찍는다 (Windows 전용).

흐름 (ENSO mapping.gd 기준):
  D 키 -> 선택한 노트로 Custom 도형 창 열림 (인스펙터 도형이 Custom일 때)
  닫힌 도형이면 '닫힘' 체크 -> 캔버스에 점을 순서대로 클릭 -> 확인
위치는 '위치 맞추기'에서 ENSO 창 안쪽(클라이언트 영역) 비율로 저장한다.
"""
from __future__ import annotations

import os
import sys
import time

from .shapes import CustomShape

IS_WIN = sys.platform == "win32"
TARGETS = [
    ("canvas_tl", "Top-left corner of the drawing area in the custom shape window"),
    ("canvas_br", "Bottom-right corner of the drawing area"),
    ("closed", "'Closed' checkbox"),
    ("confirm", "Confirm button"),
]
VK_F8 = 0x77
VK_ESCAPE = 0x1B

if IS_WIN:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32")
    kernel32 = ctypes.WinDLL("kernel32")

    ULONG_PTR = ctypes.c_size_t

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
    MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
    KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x0002, 0x0008
    GWL_EXSTYLE = -20
    WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TOPMOST = 0x08000000, 0x00000080, 0x00000008

    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    user32.GetWindowLongW.restype = wintypes.LONG
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetDC.restype = wintypes.HDC
    gdi32.GetPixel.argtypes = (wintypes.HDC, ctypes.c_int, ctypes.c_int)
    gdi32.GetPixel.restype = wintypes.DWORD
    user32.ReleaseDC.argtypes = (wintypes.HWND, wintypes.HDC)
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


class InputError(Exception):
    pass


def set_dpi_aware() -> None:
    """화면 배율(125% 등)에서도 좌표가 실제 픽셀과 맞도록."""
    if not IS_WIN:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:  # noqa: BLE001
        try:
            user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


def make_overlay_window(tk_toplevel) -> None:
    """오버레이를 눌러도 ENSO에서 포커스를 뺏지 않게 (WS_EX_NOACTIVATE)."""
    if not IS_WIN:
        return
    try:
        hwnd = user32.GetAncestor(tk_toplevel.winfo_id(), 2)  # GA_ROOT
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST)
    except Exception:  # noqa: BLE001
        pass


def _process_name(hwnd) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def _title(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def find_enso_window():
    if not IS_WIN:
        raise InputError("This feature only works on Windows.")
    found = []
    own = os.getpid()

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == own:
            return True
        title = _title(hwnd)
        name = _process_name(hwnd)
        if name == "enso.exe" or title.strip() == "ENSO":
            r = wintypes.RECT()
            user32.GetClientRect(hwnd, ctypes.byref(r))
            if r.right > 200 and r.bottom > 200:
                found.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    if not found:
        raise InputError("Could not find the ENSO window. Start ENSO and open the level editor.")
    return found[0]


def client_rect(hwnd) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, r.right, r.bottom


def cursor_pos() -> tuple[int, int]:
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def key_down(vk: int) -> bool:
    return IS_WIN and bool(user32.GetAsyncKeyState(vk) & 0x8000)


def pixel(x: int, y: int) -> int | None:
    dc = user32.GetDC(None)
    try:
        c = gdi32.GetPixel(dc, int(x), int(y))
    finally:
        user32.ReleaseDC(None, dc)
    return None if c == 0xFFFFFFFF else int(c)


def color_close(a: int | None, b: int | None, tol: int = 40) -> bool:
    if a is None or b is None:
        return True   # 읽을 수 없으면 검사 생략
    return all(abs(((a >> s) & 255) - ((b >> s) & 255)) <= tol for s in (0, 8, 16))


def _send(*inputs) -> None:
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def press_key(vk: int, delay: float) -> None:
    scan = user32.MapVirtualKeyW(vk, 0)
    down = INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(0, scan, KEYEVENTF_SCANCODE, 0, 0))
    up = INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(0, scan, KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP, 0, 0))
    _send(down)
    time.sleep(delay)
    _send(up)


def click(x: int, y: int, delay: float) -> None:
    user32.SetCursorPos(int(x), int(y))
    time.sleep(delay)
    _send(INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTDOWN, 0, 0)))
    time.sleep(delay)
    _send(INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTUP, 0, 0)))
    time.sleep(delay)


def focus(hwnd) -> None:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    if user32.GetForegroundWindow() != hwnd:
        # Alt 키를 한 번 눌러야 다른 프로그램 창을 앞으로 가져올 수 있다
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.15)


# 좌표 계산 (플랫폼 무관, 테스트 가능) ---------------------------------------

def to_screen(frac: list[float], rect: tuple[int, int, int, int]) -> tuple[int, int]:
    x, y, w, h = rect
    return round(x + frac[0] * w), round(y + frac[1] * h)


def canvas_clicks(shape: CustomShape, calib: dict, rect) -> list[tuple[int, int]]:
    x0, y0 = to_screen(calib["canvas_tl"], rect)
    x1, y1 = to_screen(calib["canvas_br"], rect)
    out = []
    for px, py in shape.click_points():
        cx = min(max(round(x0 + px * (x1 - x0)), x0 + 1), x1 - 1)
        cy = min(max(round(y0 + py * (y1 - y0)), y0 + 1), y1 - 1)
        out.append((cx, cy))
    return out


def check_calibration(calib: dict) -> str:
    for key, label in TARGETS:
        if key not in calib:
            return f"Please calibrate first. ({label} missing)"
    tl, br = calib["canvas_tl"], calib["canvas_br"]
    if br[0] - tl[0] < 0.02 or br[1] - tl[1] < 0.02:
        return "The drawing area corners look wrong. Please calibrate again."
    return ""


def panel_probe_points(calib: dict, rect) -> list[tuple[int, int]]:
    """커스텀 창이 열렸는지 확인할 화면 점 (확인 버튼, 그리기 칸 안쪽 모서리)."""
    x0, y0 = to_screen(calib["canvas_tl"], rect)
    return [to_screen(calib["confirm"], rect), (x0 + 3, y0 + 3)]


# 실행 -------------------------------------------------------------------

def apply_shape(shape: CustomShape, calib: dict, delay_ms: int = 45) -> str:
    """도형을 ENSO에 찍는다. 성공 메시지를 돌려주고, 실패하면 InputError."""
    probs = [p for p in shape.problems() if "too close" not in p]
    if probs:
        raise InputError(probs[0])
    msg = check_calibration(calib)
    if msg:
        raise InputError(msg)
    hwnd = find_enso_window()
    rect = client_rect(hwnd)
    d = max(0.015, delay_ms / 1000)
    saved = cursor_pos()
    try:
        focus(hwnd)
        press_key(0x44, d)  # D
        time.sleep(max(0.25, d * 5))
        colors = calib.get("colors") or {}
        probes = panel_probe_points(calib, rect)
        expect = [colors.get("confirm"), colors.get("canvas")]
        if not all(color_close(pixel(*p), e) for p, e in zip(probes, expect)):
            raise InputError(
                "The ENSO custom shape window did not open.\n"
                "Please check that:\n· notes are selected\n· the inspector shape is Custom\n· the ENSO window size is the same as when you calibrated")
        if shape.closed:
            click(*to_screen(calib["closed"], rect), d)
        for p in canvas_clicks(shape, calib, rect):
            click(*p, d)
        time.sleep(d)
        click(*to_screen(calib["confirm"], rect), d)
        time.sleep(max(0.2, d * 4))
        still_open = expect[0] is not None and color_close(pixel(*probes[0]), expect[0], 12) and \
            color_close(pixel(*probes[1]), expect[1], 12)
        if still_open:
            raise InputError(
                f"ENSO did not accept the shape. This shape needs {shape.notes} notes.\n"
                "Check how many notes are selected, cancel the custom window in ENSO (Esc) and try again.")
    finally:
        user32.SetCursorPos(*saved)
    return f"Added '{shape.name}' ({shape.notes} notes)."
