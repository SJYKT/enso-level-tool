"""임시: 클리어 화면의 회색이 어느 단계에서, 어떤 CPU 에서 달라지는지 본다."""
import glob, os, pathlib, subprocess, sys, tempfile
sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))), os.path.dirname(os.path.abspath(__file__))]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
import test_reels as T
from enso_reels import render
FF = T.media._bin("ffmpeg")
lines = []


def say(*a):
    lines.append(" ".join(str(x) for x in a))
    print(lines[-1], flush=True)


def counts(a):
    v, n = np.unique(a, return_counts=True)
    return " ".join(f"{x}:{100 * c / a.size:.1f}%" for x, c in zip(v.tolist(), n.tolist()))


def yplane(path, w, h, box, skip):
    x, y, bw, bh = box
    r = subprocess.run([FF, "-v", "error", "-i", path, "-vf", f"extractplanes=y,crop={bw}:{bh}:{x}:{y}", "-f", "rawvideo", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, bh, bw)[skip:]


cpu = [s.split(":")[1].strip() for s in open("/proc/cpuinfo") if s.startswith("model name")]
flags = next(s for s in open("/proc/cpuinfo") if s.startswith("flags")).split()
say("CPU", cpu[0], "x", len(cpu), " ".join(f for f in ("avx2", "avx512f", "avx512_vbmi2", "avx512_vnni") if f in flags))
say(subprocess.run([FF, "-version"], capture_output=True, text=True).stdout.splitlines()[0][:60])
for size in ("320x180", "1920x1080"):
    r = subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", f"color=c=0x808080:s={size}:r=1,format=yuv420p,lutyuv=y=126:u=128:v=128,trim=end_frame=1",
                        "-vf", "scale=1080:608:flags=bicubic:out_color_matrix=bt709:out_range=tv,format=yuv420p", "-f", "rawvideo", "-"], capture_output=True)
    say("고른 회색 126", size, "→", counts(np.frombuffer(r.stdout, np.uint8)[:1080 * 608]))

plain = render.encoders
for ext, behind in (("mp4", T.MOVIE), ("ogv", T.PHOTO)):
    tmp = pathlib.Path(tempfile.mkdtemp())
    p = T.fake_play(str(tmp), 5.0, "320x180", dark=True)
    T.counting_movie(str(tmp / f"movie.{ext}"), 5.0)
    p.movie, p.back, p.rate = f"movie.{ext}", {"kind": "movie", "amount": 0.0}, 1.5
    p.song, p.pauses = [[0.6, 0.0], [2.2, 1.5]], [[1.6, 2.2]]
    e = T.Edit(start=0.2, end=5.0, cuts=[[2.895, 3.3]], fade_out=0, hold=0)
    segs = e.segments(p)
    until = round(T.rec_to_out(segs, p.clear) * 60)
    say("==", ext, "녹화", counts(yplane(p.video_path, 320, 180, (0, 0, 320, 180), int((p.clear + .2) * 60))))
    x, y, w, h = T.Layout().video_rect(p.aspect)
    for name, enc in (("필터만", lambda s, prefer="": [("x264", ["-c:v", "libx264", "-preset", "ultrafast", "-qp", "0"])]), ("압축까지", plain)):
        render.encoders = enc
        made = render.Job(p, T.Layout(rear=behind, blur=0, shadow=0), e, out_dir=str(tmp / name)).run()
        a = yplane(made.video, 1080, 1920, (x, y, w, h), until)
        say(name, "Y", counts(a), "| 줄마다", a[len(a) // 2].mean(axis=1)[::76].round(1).tolist(), "| 장마다", a.mean(axis=(1, 2))[::12].round(2).tolist())
        r = T.media._run([FF, "-v", "error", "-i", made.video, "-vf",
                          f"crop={w}:{h}:{x}:{y},scale=160:90:flags=area,format=gray,scale=out_range=pc", "-f", "rawvideo", "-"])
        f = np.frombuffer(r.stdout, np.uint8).reshape(-1, 90, 160)[until:].astype(int)
        say("   재면", counts(f), "가장 큰 차이", int(np.abs(f - 128).max()))
text = "\n".join(lines).replace("%", "%25").replace("\n", "%0A")
print(f"::notice title={cpu[0][:50]}::{text}")
