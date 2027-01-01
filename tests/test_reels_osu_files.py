"""실제 osu! 데이터 없이 파일과 맵 세트의 연결을 확인한다."""
import struct

import pytest

from enso_reels.osu_files import backgrounds


def index(hashes, sets):
    """시험에 필요한 열만 가진 Realm 배열. 두 세트가 같은 영상 이름을 쓴다."""
    data = bytearray(24)

    def node(flags, count, raw):
        data.extend(bytes(-len(data) % 8))
        ref = len(data)
        data.extend(b"AAAA" + bytes([flags]) + count.to_bytes(3, "big") + raw)
        return ref

    def numbers(*values, flags=0):
        return node(7 | flags, len(values), struct.pack(f"<{len(values)}q", *values))

    def short(*values):
        return node(8 | 6, len(values), b"".join(v.ljust(31, b"\0") + bytes([31 - len(v)]) for v in values))

    def strings(*values):
        raw = bytearray()
        ends = []
        for x in values:
            raw.extend(x + b"\0")
            ends.append(len(raw))
        return numbers(numbers(*ends), node(16, len(raw), raw), 0, flags=64)

    def table(names, root):
        spec = numbers(0, short(*names), 0, 0, 0, numbers(*range(len(names))))
        return numbers(spec, 0, root)

    # 열 단위의 배열과 두 잎으로 나뉜 파일 테이블. 파일 키는 0, 1, 20, 21이다.
    leaf1 = numbers(5, strings(*hashes[:2]))
    leaf2 = numbers(5, strings(*hashes[2:]))
    files = table([b"Hash"], numbers(numbers(0, 20), 3, 9, leaf1, leaf2, flags=192))
    usages = table([b"Filename", b"File"], numbers(numbers(4, 9, 11, 12),
                   short(b"other.osu", b"Video.MP4", b"map.osu", b"video.mp4"), numbers(1, 2, 21, 22)))
    maps = table([b"Files"], numbers(1 + 2 * len(sets), numbers(*(numbers(*s) for s in sets))))
    root = numbers(short(b"class_File", b"class_RealmNamedFileUsage", b"class_BeatmapSet"), numbers(files, usages, maps))
    data[:24] = struct.pack("<QQ4sBBBB", 0, root, b"T-DB", 0, 24, 0, 1)
    return data


def test_lazer_uses_only_the_matching_set_and_never_writes(tmp_path):
    hashes = [x * 64 for x in (b"a", b"b", b"c", b"d")]
    paths = []
    for h in hashes:
        key = h.decode()
        path = tmp_path / "files" / key[:1] / key[:2] / key
        path.parent.mkdir(parents=True)
        path.write_bytes(h)
        paths.append(path)
    chart = {"osu_file": str(paths[2]), "video_name": "VIDEO.mp4"}
    db = tmp_path / "client.realm"
    db.write_bytes(index(hashes, [[4, 9], [11, 12]]))
    before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in tmp_path.rglob("*") if p.is_file()}
    assert backgrounds(chart) == ("", str(paths[3]))
    assert {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in tmp_path.rglob("*") if p.is_file()} == before
    for sets in ([[4, 9], [11]], [[4, 9, 11], [11, 12]]):
        db.write_bytes(index(hashes, sets))
        assert backgrounds(chart) == ("", "")           # 없음 또는 서로 다른 두 후보
    for data in (b"", b"invalid", index(hashes, [[11, 12]])[:-4]):
        db.write_bytes(data)
        assert backgrounds(chart) == ("", "")


@pytest.mark.parametrize("bad", ["../x.mp4", "..\\x.mp4", "/x.mp4", "C:/x.mp4", "//host/test.mp4", "x.mp4:ads", "evil.exe"])
def test_video_does_not_escape_map(tmp_path, bad):
    (tmp_path / "x.mp4").write_bytes(b"data")
    folder = tmp_path / "map"
    folder.mkdir()
    (folder / "evil.exe").write_bytes(b"data")
    assert backgrounds({"osu_file": str(folder / "m.osu"), "video_name": bad}) == ("", "")
