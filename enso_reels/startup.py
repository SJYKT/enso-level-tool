"""윈도우를 켜면 이 프로그램도 같이 켜기. ENSO 는 켜질 때 이 프로그램을 켜 주지만 osu! 에는 그런 길이 없다."""
from __future__ import annotations

import sys

KEY, NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "ENSO Reels"


def apply(on: bool) -> None:
    """윈도우의 시작 프로그램 목록을 설정에 맞춘다 (소스에서 돌릴 때는 안 건드림). 켤 때마다 불러서, 폴더를 옮겼으면 지금 자리로 고친다."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    import winreg
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as k:
            if on:
                winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, f'"{sys.executable}" --tray')
            else:
                winreg.DeleteValue(k, NAME)
    except OSError:                 # 원래 없었거나, 회사 PC 처럼 막아 둔 곳
        pass
