import shutil
import subprocess

import pytest

from enso_tool import media, rate
from enso_tool.chart import EnsoChart
from enso_tool.level import Level, MediaFile

CHART = """[metadata]
name = t
source = s
mapper = me
song = ./audio.mp3
color_scheme = ["#FFFFFF", "#5BA5FF"]
preview_start = 1200
bpm = 120
beat0 = 600
overall_difficulty = 5
health_gain = 5
health_drain = 5
shape_accuracy = 5
time_accuracy = 5
bg = ./bg.png

[notes]
[[zig]]
@ 1200 0 0
@ 2400 1 0.5
! 0 1

[[solo_1]]
@ 3600

{deadzone_spawn}
#1200 a 0.1,0.1,0.2,0.2

{deadzone_trans}
#2400 a 0.5,0.5,0.2,0.2,linear,in,600

{deadzone_del}
#3600 a

{flickers}
#4800 f 3,1200

"""


def test_scale_chart_and_tail():
    c = rate.scale_chart(EnsoChart.parse(CHART), 1.2)
    assert [p.time for p in c.shapes[0].points] == [1000, 2000, None]
    assert c.shapes[1].points[0].time == 3000
    assert "#1000 a 0.1,0.1,0.2,0.2" in c.tail
    assert "#2000 a 0.5,0.5,0.2,0.2,linear,in,500" in c.tail
    assert "#3000 a" in c.tail
    assert "#4000 f 3,1000" in c.tail


def test_names():
    assert rate.rate_diff_name("sj's hyper", 1.2) == "sj's_hyper_1.2x"
    assert rate.is_rate_diff("sj's_hyper_1.2x") and not rate.is_rate_diff("hyper")
    assert media.atempo_chain(0.4).startswith("atempo=0.5,")


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")
def test_make_rate_versions_roundtrip(tmp_path):
    a, v = tmp_path / "a.mp3", tmp_path / "v.ogv"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=440:d=6", "-c:a", "libmp3lame",
                    str(a)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=160x120:r=30", "-t", "6",
                    "-c:v", "libtheora", str(v)], check=True)
    lv = Level(name="t", source="s", mapper="me", preview_start=1200, bpm=120, beat0=600,
               audio=MediaFile("audio.mp3", a.read_bytes()), bg=MediaFile("bg.png", b"png"),
               video=MediaFile("video.ogv", v.read_bytes()))
    lv.diffs["hyper"] = EnsoChart.parse(CHART)
    made = rate.make_rate_versions(lv, ["hyper"], [rate.RateJob(1.5, keep_pitch=False),
                                                   rate.RateJob(0.8, keep_pitch=True)])
    assert made == ["hyper_1.5x", "hyper_0.8x"]
    txt = lv.chart_text("hyper_1.5x")
    assert "song = ./audio_1.5x_nc.mp3" in txt and "video_bg = ./video_1.5x.mp4" in txt
    assert "bpm = 180" in txt and "beat0 = 400" in txt and "preview_start = 800" in txt
    assert "song = ./audio.mp3" in lv.chart_text("hyper")

    for name, mf in (("1.5", lv.diff_media["hyper_1.5x"]["song"]), ("0.8", lv.diff_media["hyper_0.8x"]["song"])):
        p = tmp_path / mf.name
        p.write_bytes(mf.data)
        assert abs(media.audio_duration_ms(str(p)) - 6000 / float(name)) < 120
    pv = tmp_path / "v15.mp4"
    pv.write_bytes(lv.diff_media["hyper_1.5x"]["video"].data)
    assert abs(media.probe(str(pv)).duration_ms - 4000) < 150

    again = Level.from_ensz(lv.to_ensz())
    assert again.audio.name == "audio.mp3"
    assert set(again.diff_media) == {"hyper_1.5x", "hyper_0.8x"}
    assert again.chart_text("hyper_0.8x") == lv.chart_text("hyper_0.8x")
    assert again.chart_text("hyper") == lv.chart_text("hyper")
    olz = again.to_olz()
    import io
    import zipfile
    names = zipfile.ZipFile(io.BytesIO(olz)).namelist()
    assert "audio_1.5x_nc.mp3" in names and "audio.mp3" in names
    assert not any(n.endswith((".mp4", ".ogv")) for n in names)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")
@pytest.mark.parametrize("fmt", ["mp4", "ogv"])
def test_rate_video_keeps_every_frame(tmp_path, fmt):
    v, o = tmp_path / "v.ogv", tmp_path / f"o.{fmt}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=160x120:r=30", "-t", "3",
                    "-c:v", "libtheora", str(v)], check=True)
    for r, fps in ((1.2, 36), (2.0, 60), (0.8, 24)):
        media.rate_video(str(v), str(o), r, fmt=fmt)
        out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_entries",
                              "stream=codec_name,r_frame_rate,nb_read_frames", "-of", "csv=p=0", str(o)],
                             capture_output=True, text=True, check=True).stdout.strip()
        assert out == f"{'h264' if fmt == 'mp4' else 'theora'},{fps}/1,90"


def test_video_found_when_base_chart_does_not_name_it():
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("L/hyper.enso", CHART)
        z.writestr("L/audio.mp3", b"a")
        z.writestr("L/bg.png", b"b")
        z.writestr("L/clip.ogv", b"v")
    lv = Level.from_ensz(buf.getvalue())
    assert lv.video and lv.video.name == "clip.ogv"
    assert "video_bg = ./clip.ogv" in lv.chart_text("hyper")


def test_mp4_video_kept_and_ensh_dropped():
    """ENSO 0.7.0: mp4 영상은 그대로. 에디터가 넣은 .ensh 는 읽기만 하고 내보낼 때 뺀다
    (게임이 가져올 때 라이브러리에 도형을 더하므로)."""
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("L/hyper.enso", CHART)
        z.writestr("L/audio.mp3", b"a")
        z.writestr("L/clip.mp4", b"v")
        z.writestr("L/shape_templates.ensh", b'{"version":1}')
    lv = Level.from_ensz(buf.getvalue())
    assert lv.video and lv.video.name == "clip.mp4"
    assert not [p for p in lv.problems() if "영상" in p]
    assert "video_bg = ./clip.mp4" in lv.chart_text("hyper")
    names = zipfile.ZipFile(io.BytesIO(lv.to_ensz())).namelist()
    assert [m.name for m in lv.extra_files] == ["shape_templates.ensh"]
    assert not any(n.endswith(".ensh") for n in names) and any(n.endswith("/clip.mp4") for n in names)
    olz = zipfile.ZipFile(io.BytesIO(lv.to_olz())).namelist()
    assert not any(n.endswith((".mp4", ".ensh")) for n in olz)
    from enso_tool.level import ENSZ_ALLOWED
    assert all(n.endswith("/") or n.lower().endswith(ENSZ_ALLOWED) for n in names)
