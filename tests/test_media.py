import shutil
import subprocess

import pytest

from enso_tool import media

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")


def _ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def test_sync_detects_late_video(tmp_path):
    song = tmp_path / "song.wav"
    vid = tmp_path / "late.mp4"
    # 잡음 섞인 소리 (상관관계가 뚜렷하도록)
    _ff("-f", "lavfi", "-i", "anoisesrc=d=12:c=pink:a=0.3", str(song))
    _ff("-f", "lavfi", "-i", "color=c=black:s=320x240:r=30", "-itsoffset", "0.3", "-i", str(song),
        "-t", "10", "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(vid))
    r = media.measure_sync(str(vid), str(song))
    assert r.reliable
    assert abs(r.lag_ms - 300) <= 5


def test_convert_ogv_scales_down(tmp_path):
    src = tmp_path / "big.mp4"
    out = tmp_path / "out.ogv"
    _ff("-f", "lavfi", "-i", "testsrc=s=2560x1440:r=30", "-t", "1", "-c:v", "libx264", "-preset", "ultrafast", str(src))
    media.convert_ogv(str(src), str(out))
    p = media.probe(str(out))
    assert (p.width, p.height) == (1920, 1080)
    assert not p.has_audio
