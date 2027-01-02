"""osu! lazer의 맵 배경 찾기. 녹화를 저장하는 작업에서만 실행한다.

일반 폴더는 .osu 옆의 상대 경로, lazer 저장소는 client.realm의
BeatmapSet.Files → RealmNamedFileUsage → File.Hash를 따른다.
게임의 DB는 읽기만 하며 갱신 중이거나 모르는 형식이면 확인된 파일만 쓴다.
"""
from __future__ import annotations

import os
import re
import struct
import time
from pathlib import Path

VIDEO_EXTS = {".mp4", ".m4v", ".avi", ".flv", ".mov", ".webm", ".mkv", ".mpg", ".mpeg", ".wmv", ".ogv"}
PHOTO_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def _name(name: str) -> str:
    return name.replace("\\", "/").casefold()


def _inside(folder: Path, name: str) -> str:
    path = (folder / name).resolve()
    return str(path) if path.is_relative_to(folder) and path.is_file() else ""


def _relative(name: str, extensions: set[str]) -> str:
    name = name.replace("\\", "/")
    if (name.startswith("/") or ":" in name or "\0" in name or ".." in name.split("/")
            or Path(name).suffix.lower() not in extensions):
        return ""
    return name.removeprefix("./")


def backgrounds(chart: dict) -> tuple[str, str]:
    """(사진, 영상). tosu가 확인한 사진을 우선하고, 나머지는 같은 세트에서만 찾는다."""
    photo = chart.get("bg") or ""
    if photo and not os.path.isfile(photo):
        photo = ""
    image = "" if photo else _relative(chart.get("photo_name", ""), PHOTO_EXTS)
    movie = _relative(chart.get("video_name", ""), VIDEO_EXTS)
    if not chart.get("osu_file") or not (image or movie):
        return photo, ""
    try:
        beatmap = Path(chart["osu_file"]).resolve()
        key = beatmap.name
        if not re.fullmatch("[0-9a-f]{64}", key):
            return photo or _inside(beatmap.parent, image), _inside(beatmap.parent, movie)
        root = beatmap.parents[2]
        if beatmap.relative_to(root).parts != (key[0], key[:2], key):
            return photo, ""
        with (root.parent / "client.realm").open("rb") as f:
            before = os.fstat(f.fileno())
            db = _Index(f)
            files = db.files(key.encode(), {_name(n) for n in (image, movie) if n})
            f.seek(0, os.SEEK_END)  # 버퍼에 남은 첫 머리가 아닌 현재 커밋을 다시 확인
            f.seek(0)
            after = os.fstat(f.fileno())
            if (f.read(24) != db.header or after.st_mtime_ns != before.st_mtime_ns
                    or after.st_size != before.st_size):
                return photo, ""

        def find(name):
            h = files.get(_name(name), b"").decode("ascii")
            return _inside(root, f"{h[0]}/{h[:2]}/{h}") if re.fullmatch("[0-9a-f]{64}", h) else ""

        return photo or find(image), find(movie)
    except (OSError, ValueError, KeyError, IndexError, struct.error, RuntimeError, OverflowError):
        return photo, ""


class _Index:
    """Realm Core의 정수·문자열·링크 목록 열만 읽는다. 잠금 파일이나 DB 복사본을 만들지 않는다."""

    def __init__(self, f):
        self.f = f
        self.deadline = time.monotonic() + 4
        self.header = f.read(24)
        if self.header[16:20] != b"T-DB":
            raise ValueError
        root, = struct.unpack_from("<Q", self.header, (self.header[23] & 1) * 8)
        group = self.ints(root)
        self.tables = dict(zip(self.strings(group[0]), self.ints(group[1]), strict=True))

    def node(self, ref):
        # 배열 머리 8바이트 뒤에 폭이 같은 원소들이 이어진다.
        if ref < 24 or ref % 8 or time.monotonic() > self.deadline:
            raise ValueError
        self.f.seek(ref + 4)
        header = self.f.read(4)
        if len(header) != 4:
            raise ValueError
        flags, count = header[0], int.from_bytes(header[1:], "big")
        width = (1 << (flags & 7)) >> 1
        kind = (flags >> 3) & 3
        length = ((width * count + 7) // 8, width * count, count)[kind]
        if length > 8_388_608 or (kind != 2 and count > 65_536):
            raise ValueError
        raw = self.f.read(length)
        if len(raw) != length:
            raise ValueError
        return flags, count, width, raw

    def ints(self, ref):
        flags, n, bits, raw = self.node(ref)
        if flags & 24:
            raise ValueError
        if bits >= 8:
            return struct.unpack(f"<{n}" + {8: "b", 16: "h", 32: "i", 64: "q"}[bits], raw)
        if bits == 0:
            return (0,) * n
        return tuple((raw[i // 8] >> (i % 8)) & ((1 << bits) - 1) for i in range(0, n * bits, bits))

    def strings(self, ref):
        flags, n, size, raw = self.node(ref)
        if flags & 64:
            refs = self.ints(ref)
            if flags & 32:      # 각 문자열이 별도 배열
                return [self.node(r)[3].rstrip(b"\0") if r else b"" for r in refs]
            ends = self.ints(refs[0])
            data = self.node(refs[1])[3]
            return [data[a:b].rstrip(b"\0") for a, b in zip((0, *ends), ends)]
        if flags & 24 != 8:     # 사전 압축 등은 추측하지 않는다
            raise ValueError
        if not size:
            return [b""] * n
        # 마지막 한 바이트는 문자열 다음의 빈 공간 크기다. size이면 null이다.
        return [raw[i:i + max(0, size - 1 - raw[i + size - 1])] for i in range(0, len(raw), size)]

    def clusters(self, ref, offset=0, depth=0):
        if depth > 8:
            raise ValueError
        node = self.ints(ref)
        self.f.seek(ref + 4)
        if self.f.read(1)[0] & 128:       # 내부 노드의 키는 상위 노드를 기준으로 한다
            shift = 8 * (node[1] >> 1)
            if not 0 < shift <= 64:
                raise ValueError
            offsets = self.ints(node[0]) if node[0] else None
            for i, child in enumerate(node[3:]):
                delta = offsets[i] if offsets else i << shift
                yield from self.clusters(child, offset + delta, depth + 1)
        else:
            keys = range(node[0] >> 1) if node[0] & 1 else self.ints(node[0])
            if len(keys) > 65536:
                raise ValueError
            yield (offset + k for k in keys), node

    def rows(self, table, *columns, only=None):
        top = self.ints(self.tables[b"class_" + table])
        spec = self.ints(top[0])
        names, ids = self.strings(spec[1]), self.ints(spec[5])
        indexes = [1 + (ids[names.index(c)] & 0xffff) for c in columns]
        for keys, node in self.clusters(top[2]):
            wanted = [(i, k) for i, k in enumerate(keys) if only is None or k in only]
            if not wanted:
                continue
            values = [(self.strings if c in (b"Filename", b"Hash") else self.ints)(node[j])
                      for c, j in zip(columns, indexes)]
            for i, k in wanted:
                yield (k, *(v[i] for v in values))

    def links(self, ref, depth=0):
        if depth > 8:
            raise ValueError
        items = self.ints(ref)
        self.f.seek(ref + 4)
        if self.f.read(1)[0] & 128:
            for child in items[1:-1]:
                yield from self.links(child, depth + 1)
        else:
            yield from items

    def files(self, beatmap: bytes, names: set[str]) -> dict[str, bytes]:
        # 단일 링크의 0은 null이라 키에 1을 더해 저장한다. 목록에는 키가 그대로 들어 있다.
        maps = {k for k, h in self.rows(b"File", b"Hash") if h == beatmap}
        if not maps:
            return {}
        usages = {k for k, f in self.rows(b"RealmNamedFileUsage", b"File") if f - 1 in maps}
        if not usages:
            return {}
        members = set()
        for _, ref in self.rows(b"BeatmapSet", b"Files"):
            if not ref:
                continue
            files = set(self.links(ref))
            if not files.isdisjoint(usages):
                members.update(files)
        if not members:
            return {}
        candidates = {name: set() for name in names}
        for _, f, filename in self.rows(b"RealmNamedFileUsage", b"File", b"Filename", only=members):
            name = _name(filename.decode("utf-8"))
            if name in candidates:
                candidates[name].add(f - 1)
        unique = {name: next(iter(ids)) for name, ids in candidates.items() if len(ids) == 1}
        hashes = dict(self.rows(b"File", b"Hash", only=set(unique.values()))) if unique else {}
        return {name: hashes[k] for name, k in unique.items() if k in hashes}
