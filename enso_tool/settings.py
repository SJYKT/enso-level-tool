"""User settings (save folder, mapper name, ...)."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field

from .chart import DEFAULT_DIFF_VALUE, DIFF_KEYS


def _config_dir() -> str:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "ENSO Level Tool EN")


def config_dir() -> str:
    return _config_dir()


def default_save_dir() -> str:
    docs = os.path.join(os.path.expanduser("~"), "Documents")
    return os.path.join(docs if os.path.isdir(docs) else os.path.expanduser("~"), "ENSO Levels")


@dataclass
class Settings:
    save_dir: str = field(default_factory=default_save_dir)
    mapper: str = ""
    diff_values: dict = field(default_factory=lambda: {k: DEFAULT_DIFF_VALUE for k in DIFF_KEYS})
    max_height: int = 1080
    max_fps: int = 60
    open_folder: bool = True
    first_run: bool = True
    intro_handle: str = ""                # description text: Mapped By (@handle)
    spinner_flicks_per_sec: float = 2.0   # spinner -> flicker: flicks per second
    slider_mode: str = "head"             # default conversion (enso_tool.convert): head / points / long
    hold_mode: str = "head"
    spinner_mode: str = "flicker"         # flicker / note / skip
    merge_ms: int = 10

    @classmethod
    def load(cls) -> "Settings":
        path = os.path.join(_config_dir(), "settings.json")
        s = cls()
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for k, v in data.items():
                if hasattr(s, k):
                    setattr(s, k, v)
        except (OSError, ValueError):
            pass
        return s

    def save(self) -> None:
        d = _config_dir()
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "settings.json"), "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=2)
