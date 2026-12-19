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


def test_convert_video_mp4_for_enso(tmp_path):
    """ENSO 0.7.0 mp4: H.264 yuv420p, 소리 없음, 짝수 크기, B 프레임 없음 (첫 프레임 0초)."""
    src = tmp_path / "odd.mkv"
    out = tmp_path / "out.mp4"
    _ff("-f", "lavfi", "-i", "testsrc=s=321x241:r=30", "-f", "lavfi", "-i", "sine=d=2", "-t", "2",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv444p", "-c:a", "aac", "-shortest", str(src))
    media.convert_video(str(src), str(out), fmt="mp4")
    info = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                           "stream=codec_name,pix_fmt,width,height,has_b_frames", "-of", "csv=p=0", str(out)],
                          capture_output=True, text=True, check=True).stdout.strip()
    assert info == "h264,320,240,0,yuv420p"
    first = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time",
                            "-read_intervals", "%+#1", "-of", "csv=p=0", str(out)],
                           capture_output=True, text=True, check=True).stdout.split()[0]
    assert float(first) == 0.0
    p = media.probe(str(out))
    assert p.has_video and not p.has_audio
    assert media.video_ext("mp4") == ".mp4" and media.video_ext("ogv") == ".ogv" and media.video_ext("x") == ".mp4"


def test_convert_video_shift_keeps_length(tmp_path):
    src = tmp_path / "v.mp4"
    out = tmp_path / "o.mp4"
    _ff("-f", "lavfi", "-i", "testsrc=s=160x120:r=30", "-t", "2", "-c:v", "libx264", "-preset", "ultrafast", str(src))
    media.convert_video(str(src), str(out), fmt="mp4", shift_ms=-500)
    assert abs(media.probe(str(out)).duration_ms - 2500) <= 60
    media.convert_video(str(src), str(out), fmt="mp4", shift_ms=500)
    assert abs(media.probe(str(out)).duration_ms - 1500) <= 60
