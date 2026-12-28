"""임시: 고친 검사의 여유를 여러 CPU 에서 본다."""
import os, pathlib, sys, tempfile
sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))), os.path.dirname(os.path.abspath(__file__))]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
import test_reels as T
from enso_reels.render import Job
cpu = next(s for s in open("/proc/cpuinfo") if s.startswith("model name")).split(":")[1].strip()
lines = [cpu]
for ext, behind in (("mp4", T.MOVIE), ("ogv", T.PHOTO)):
    tmp = pathlib.Path(tempfile.mkdtemp())
    p = T.fake_play(str(tmp), 5.0, "320x180", dark=True)
    T.counting_movie(str(tmp / f"movie.{ext}"), 5.0)
    p.movie, p.back, p.rate = f"movie.{ext}", {"kind": "movie", "amount": 0.0}, 1.5
    p.song, p.pauses = [[0.6, 0.0], [2.2, 1.5]], [[1.6, 2.2]]
    e = T.Edit(start=0.2, end=5.0, cuts=[[2.895, 3.3]], fade_out=0, hold=0)
    segs = e.segments(p)
    until = round(T.rec_to_out(segs, p.clear) * 60)
    made = Job(p, T.Layout(rear=behind, blur=0, shadow=0), e, out_dir=str(tmp / "out")).run()
    f = T.luma(made.video, *T.Layout().video_rect(p.aspect))
    bars = (f[:until, 68:203].reshape(until, 135, 8, 135)[..., 34:101].mean(axis=(1, 3)) - 16) * 255 / 219
    clear = f[until:].reshape(-1, 76, 8, 135, 8).mean(axis=(2, 4)) - 126
    lines.append(f"{ext}: 막대 {np.abs(bars - np.where(bars > 38, 255 * 0.3, 0)).max():.2f} (<6) 노트 {f[:until, 277:331, 513:567].mean(axis=(1, 2)).min():.2f} (>233)"
                 f" 클리어 {np.abs(clear).max():.2f} (<2), 점 하나 {f[until:].min()}~{f[until:].max()}")
print("\n".join(lines))
print(f"::notice title={cpu[:50]}::" + "\n".join(lines).replace("%", "%25").replace("\n", "%0A"))
