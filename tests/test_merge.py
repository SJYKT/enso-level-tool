import io
import os
import shutil
import subprocess
import zipfile

import pytest

from enso_tool import merge
from enso_tool.level import Level, MediaFile
from tests.test_core import make_level


def _clone(lv: Level) -> Level:
    return Level.from_ensz(lv.to_ensz())


def test_merge_same_audio_renames_and_keeps_times():
    base = make_level()
    other = _clone(base)
    other.rename_diff("insane", "hard")
    other.add_empty_diff("insane")
    names = merge.suggest_names(base, other)
    assert names == {"hard": "hard", "insane": "insane_2"}
    chk = merge.check_audio(base, other)
    assert chk.same_file and chk.offset_ms == 0
    res = merge.merge_into(base, other, [merge.Pick(n, nn) for n, nn in names.items()], chk)
    assert res.added == ["hard", "insane_2"]
    assert list(base.diffs) == ["insane", "hard", "insane_2"]
    assert base.diffs["hard"].all_times == base.diffs["insane"].all_times
    # ensz 에는 음원 하나, 난이도 3개
    with zipfile.ZipFile(io.BytesIO(base.to_ensz())) as z:
        names = z.namelist()
    assert sum(n.endswith(".enso") for n in names) == 3
    assert sum(n.endswith(".mp3") for n in names) == 1


def test_merge_rejects_existing_name():
    base = make_level()
    other = _clone(base)
    with pytest.raises(ValueError):
        merge.merge_into(base, other, [merge.Pick("insane", "insane")], merge.AudioCheck(True))


def test_shift_moves_notes_and_tail():
    base = make_level()
    other = _clone(base)
    merge.merge_into(base, other, [merge.Pick("insane", "moved")], merge.AudioCheck(False, -200, 0.9))
    assert base.diffs["moved"].all_times == [t - 200 for t in base.diffs["insane"].all_times]
    assert "#1000 " in base.diffs["moved"].tail
    assert "#1200 " in base.diffs["insane"].tail


def test_merge_rate_diff_brings_own_song():
    base = make_level()
    other = _clone(base)
    other.audio = MediaFile("song.mp3", b"ID3other")      # 같은 이름, 다른 내용
    other.diffs["insane_1.2x"] = other.diffs["insane"].copy()
    other.diff_media["insane_1.2x"] = {"song": MediaFile("song.mp3", b"ID3rate"), "video": None, "meta": {"bpm": "144"}}
    res = merge.merge_into(base, other, [merge.Pick("insane_1.2x", "x_1.2x")], merge.AudioCheck(False, 500, 0.9))
    assert res.renamed_media == ["song_2.mp3"]
    # 자기 음원이 있는 난이도는 옮기지 않는다
    assert base.diffs["x_1.2x"].all_times == base.diffs["insane"].all_times
    again = Level.from_ensz(base.to_ensz())
    assert again.audio.data == b"ID3fake"
    assert again.diff_media["x_1.2x"]["song"].data == b"ID3rate"


def test_split_and_merge_back(tmp_path):
    base = make_level()
    base.add_empty_diff("easy")
    base.diffs["easy"] = base.diffs["insane"].copy()
    path = merge.export_split(base, str(tmp_path))
    files = sorted(os.listdir(path))
    assert files == ["Test Song [easy].ensz", "Test Song [easy].olz", "Test Song [insane].ensz",
                     "Test Song [insane].olz", "Test Song.mp3"]
    parts = [Level.from_ensz(open(os.path.join(path, f), "rb").read()) for f in files if f.endswith(".ensz")]
    assert [list(p.diffs) for p in parts] == [["easy"], ["insane"]]
    joined, rest = parts[1], parts[0]
    chk = merge.check_audio(joined, rest)
    assert chk.same_file
    merge.merge_into(joined, rest, [merge.Pick("easy", "easy")], chk)
    assert list(joined.diffs) == ["insane", "easy"]


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")
def test_check_audio_finds_offset(tmp_path):
    def ff(*a):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)
    src = tmp_path / "a.wav"
    ff("-f", "lavfi", "-i", "anoisesrc=d=12:c=pink:a=0.3", str(src))
    a = tmp_path / "a.mp3"
    b = tmp_path / "b.mp3"
    ff("-i", str(src), "-b:a", "192k", str(a))
    # b = 같은 소리가 250ms 늦게 시작 (앞에 무음)
    ff("-i", str(src), "-af", "adelay=250", "-b:a", "128k", str(b))
    base = make_level()
    base.audio = MediaFile("a.mp3", a.read_bytes())
    other = _clone(make_level())
    other.audio = MediaFile("b.mp3", b.read_bytes())
    chk = merge.check_audio(base, other)
    assert chk.reliable and not chk.same_file
    assert abs(chk.offset_ms + 250) <= 8
    noise = tmp_path / "n.mp3"
    ff("-f", "lavfi", "-i", "anoisesrc=d=12:c=white:a=0.3:seed=7", str(noise))
    other.audio = MediaFile("n.mp3", noise.read_bytes())
    assert not merge.check_audio(base, other).reliable
