"""시계 맞추기. 기준은 이 프로그램의 time.perf_counter() (Windows 에서는 QueryPerformanceCounter).

게임이 보낸 시각(엔진 시작부터 µs), ffmpeg 가 잰 시각(시스템 시계), WASAPI 시각(QPC)을 전부 여기로 옮긴다."""
from __future__ import annotations

import ctypes
import sys
import time


class ClockMap:
    """다른 쪽 시계 → perf_counter. 메시지는 늦게 도착할 수는 있어도 먼저 도착할 수는 없으니 가장 작은 차이가 맞다."""

    def __init__(self):
        self.offset: float | None = None

    def feed(self, remote: float, now: float | None = None) -> None:
        d = (time.perf_counter() if now is None else now) - remote
        if self.offset is None or d < self.offset:
            self.offset = d

    def local(self, remote: float) -> float:
        return remote + (self.offset or 0.0)


def _wall() -> float:
    if sys.platform == "win32":
        ft = ctypes.c_ulonglong()
        ctypes.windll.kernel32.GetSystemTimePreciseAsFileTime(ctypes.byref(ft))
        return ft.value / 1e7 - 11644473600.0
    return time.time()


def wall_to_perf() -> float:
    """시스템 시계(1970년부터 초) + 이 값 = perf_counter."""
    best = None
    for _ in range(20):
        a = time.perf_counter()
        w = _wall()
        b = time.perf_counter()
        if best is None or b - a < best[0]:
            best = (b - a, (a + b) / 2 - w)
    return best[1]


def qpc_to_perf() -> float:
    """QPC 초(WASAPI 의 100ns 단위 ÷ 1e7) + 이 값 = perf_counter. 보통 0."""
    if sys.platform != "win32":
        return 0.0
    k = ctypes.windll.kernel32
    f, c = ctypes.c_longlong(), ctypes.c_longlong()
    k.QueryPerformanceFrequency(ctypes.byref(f))
    best = None
    for _ in range(20):
        a = time.perf_counter()
        k.QueryPerformanceCounter(ctypes.byref(c))
        b = time.perf_counter()
        if best is None or b - a < best[0]:
            best = (b - a, (a + b) / 2 - c.value / f.value)
    return best[1]
