"""파일을 두는 곳."""
from __future__ import annotations

import os
import sys

# Set only by the separate launcher, before settings or recordings are opened.
integrated_root = ""
edition = "Integrated"


def _base(env: str, fallback: str) -> str:
    return os.environ.get(env) or os.path.expanduser(fallback)


def config_dir() -> str:
    if integrated_root:
        return os.path.join(integrated_root, "config")
    if sys.platform == "win32":
        return os.path.join(_base("APPDATA", "~"), "ENSO Reels")
    return os.path.join(_base("XDG_CONFIG_HOME", "~/.config"), "ENSO Reels")


def recordings_dir() -> str:
    """최근에 클리어한 판의 녹화 (자동으로 지워지는 곳)."""
    if integrated_root:
        return os.path.join(integrated_root, "recordings")
    if sys.platform == "win32":
        return os.path.join(_base("LOCALAPPDATA", "~"), "ENSO Reels", "recordings")
    return os.path.join(_base("XDG_CACHE_HOME", "~/.cache"), "ENSO Reels", "recordings")


def tosu_dir() -> str:
    """tosu 를 옮겨 두고 켜는 곳 (설정, 받은 표, 기록이 여기 생긴다)."""
    return os.path.join(os.path.dirname(recordings_dir()), "tosu")


def osu_dir() -> str:
    """osu! lazer 가 파일을 두는 곳 (설정에서 옮기지 않았으면)."""
    if sys.platform == "win32":
        return os.path.join(_base("APPDATA", "~"), "osu")
    return os.path.join(_base("XDG_DATA_HOME", "~/.local/share"), "osu")


def default_out_dir() -> str:
    if integrated_root:
        return os.path.join(integrated_root, "Exports")
    videos = os.path.join(os.path.expanduser("~"), "Videos")
    return os.path.join(videos if os.path.isdir(videos) else os.path.expanduser("~"), "ENSO 릴스")


def game_user_dir() -> str:
    """ENSO 가 레벨·설정을 두는 곳. 게임에 넣는 연결 파일(.gd)도 여기 둔다 (관리자 권한 필요 없음)."""
    if sys.platform == "win32":
        return os.path.join(_base("APPDATA", "~"), "Godot", "app_userdata", "ENSO")
    return os.path.join(_base("XDG_DATA_HOME", "~/.local/share"), "godot", "app_userdata", "ENSO")


def data_file(*parts: str) -> str:
    """프로그램에 같이 들어 있는 파일 (PyInstaller 묶음 포함)."""
    root = getattr(sys, "_MEIPASS", None)
    base = os.path.join(root, "enso_reels") if root else os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, *parts)


def win_safe(name: str) -> str:
    out = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c for c in name).strip().rstrip(". ")
    return out[:80].rstrip(". ") or "ENSO"
