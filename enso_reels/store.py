"""녹화 보관: 클리어한 판만, 최근 몇 개까지."""
from __future__ import annotations

import datetime as _dt
import os
import shutil
import time

from .paths import recordings_dir
from .play import FILE, Play


class Store:
    def __init__(self, root: str | None = None):
        self.root = root or recordings_dir()

    def new_folder(self) -> str:
        """이름 순서 = 녹화한 순서."""
        while True:
            path = os.path.join(self.root, f"{_dt.datetime.now():%Y%m%d_%H%M%S_%f}"[:-3])
            if not os.path.exists(path):
                os.makedirs(path)
                return path
            time.sleep(0.001)

    def _folders(self) -> list[str]:
        try:
            names = sorted(os.listdir(self.root), reverse=True)
        except OSError:
            return []
        return [os.path.join(self.root, n) for n in names if os.path.isdir(os.path.join(self.root, n))]

    def all(self) -> list[Play]:
        """최근 것부터."""
        out = []
        for f in self._folders():
            if os.path.isfile(os.path.join(f, FILE)):
                try:
                    out.append(Play.load(f))
                except (OSError, ValueError, TypeError):
                    continue
        return out

    @staticmethod
    def delete(folder: str) -> None:
        shutil.rmtree(folder, ignore_errors=True)

    def prune(self, keep: int, busy=(), copied=()) -> None:
        """keep 개만 남기고 오래된 것부터 지운다. busy = 지금 쓰는 중인 폴더.
        따로 녹화한 영상으로 만든 것(영상은 다른 곳에 있다)과 베껴 온 것(copied, 폴더 이름)은 따로 센다."""
        n = {"own": 0, "video": 0, "copied": 0}
        for p in self.all():
            kind = "video" if os.path.isabs(p.video) else "copied" if os.path.basename(p.dir) in copied else "own"
            n[kind] += 1
            if n[kind] > keep and p.dir not in busy:
                self.delete(p.dir)

    def clean(self, busy=()) -> None:
        """끝까지 저장되지 못한 녹화(프로그램이 중간에 꺼진 경우)를 지운다."""
        for f in self._folders():
            if f not in busy and not os.path.isfile(os.path.join(f, FILE)):
                self.delete(f)

    def free_bytes(self) -> int:
        os.makedirs(self.root, exist_ok=True)
        return shutil.disk_usage(self.root).free
