"""따로 만들어 쓰던 'ENSO Reels Studio' 에서 릴스 모양과 녹화한 판을 가져온다. 그쪽 파일은 읽기만 하고 그대로 둔다."""
from __future__ import annotations

import json
import os
import shutil

from .paths import recordings_dir
from .play import FILE
from .settings import Settings
from .store import Store

LOOK = "settings.json"


def root() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(recordings_dir())), "ENSO Reels Studio")


def look(settings: Settings, store: Store) -> dict:
    """거기서 마지막에 쓰던 모양. 이미 가져왔거나, 그 뒤에 여기서 편집한 판이 있으면 빈 것."""
    path = os.path.join(root(), "config", LOOK)
    try:
        when = os.path.getmtime(path)
        if LOOK in settings.studio or any(os.path.getmtime(os.path.join(p.dir, FILE)) > when for p in store.all()):
            return {}
        with open(path, encoding="utf-8") as f:
            found = json.load(f)["layout"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    return found if isinstance(found, dict) else {}


def waiting(settings: Settings, store: Store) -> list[str]:
    """아직 안 가져온 녹화, 최근 것부터. 여기서 녹화한 것과 따로 Settings.keep 개까지 둔다."""
    ours, taken = {os.path.basename(p.dir) for p in store.all()}, set(settings.studio)
    new = {os.path.basename(p.dir) for p in Store(os.path.join(root(), "recordings")).all()} - ours - taken
    return sorted(new, reverse=True)[:max(0, settings.keep - len(ours & taken))]


def copy(name: str, store: Store, spare: int) -> None:
    """다른 곳에 다 베낀 다음에 한 번에 옮긴다: 반쯤 베낀 것이 목록에 보이지 않게. spare = 남겨 둘 저장 공간."""
    src, half = os.path.join(root(), "recordings", name), os.path.join(os.path.dirname(store.root), "incoming")
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, files in os.walk(src) for f in files)
    if store.free_bytes() < size + spare:
        raise OSError("저장 공간이 모자람")
    shutil.rmtree(half, ignore_errors=True)         # 지난번에 베끼다 만 것
    try:
        shutil.copytree(src, half)
        os.rename(half, os.path.join(store.root, name))
    finally:
        shutil.rmtree(half, ignore_errors=True)
