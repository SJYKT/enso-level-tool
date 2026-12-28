"""릴스 만들기: 녹화 + 인포 창 → 1080x1920 mp4, 커버, 소개 글."""
from __future__ import annotations

import datetime as _dt
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass

from PySide6.QtCore import QRect
from PySide6.QtGui import QImage, QPainter

from enso_tool import media

from . import audio, backdrop, panel
from .backdrop import Backdrop
from .layout import BASIC, H, W, Layout
from .paths import win_safe
from .play import FPS, Edit, Play, frame_counts, stat_changes, total
from .recorder import write_wav

MAX_BYTES = 300 * 1000 * 1000       # 릴스 업로드 한도 300MB
MAX_SECONDS = 15 * 60
VIDEO_NAME, COVER_NAME, INTRO_NAME = "릴스.mp4", "커버.jpg", "소개글.txt"
_LOW = 0x00004000 if sys.platform == "win32" else 0        # 다음 판을 하는 중일 수 있으니 우선순위를 낮게


class Cancelled(Exception):
    pass


@dataclass
class Made:
    folder: str
    video: str
    cover: str
    intro: str
    seconds: float
    note: str = ""          # 만들긴 했지만 빠진 것 (기록에 남긴다)


# ------------------------------------------------------------ 압축 방법
def _bitrate(seconds: float) -> int:
    """용량 한도를 넘지 않는 선에서 가장 좋은 비트레이트 (kbps)."""
    room = MAX_BYTES * 0.94 * 8 / max(1.0, seconds) / 1000 - 200
    return int(max(1500, min(16000, room)))


def encoders(seconds: float, prefer: str = "") -> list[tuple[str, list[str]]]:
    """(이름, ffmpeg 설정) 해 볼 순서. prefer = 녹화할 때 되던 방법 이름."""
    k = _bitrate(seconds)
    cap = ["-maxrate", f"{int(k * 1.25)}k", "-bufsize", f"{k * 2}k"]
    x264 = ("x264", ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-profile:v", "high", *cap])
    out = []
    if sys.platform == "win32":
        hw = {"nvenc": ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "19",
                        "-b:v", f"{k}k", *cap, "-spatial-aq", "1", "-profile:v", "high"],
              "amf": ["-c:v", "h264_amf", "-usage", "transcoding", "-quality", "quality", "-rc", "vbr_peak",
                      "-b:v", f"{k}k", *cap],
              "qsv": ["-c:v", "h264_qsv", "-preset", "medium", "-b:v", f"{k}k", *cap]}
        for name in hw:
            if name in prefer:
                out.append((name, hw[name]))
    return out + [x264]


# ------------------------------------------------------------ 그림
@dataclass
class _Images:
    bg: bool = False                # bg.png (기본 배치의 배경)
    panel: tuple | None = None      # panel.png 를 놓을 곳 x, y (배경에 이미 그렸으면 None)
    numbers: tuple | None = None    # numbers.ffconcat 을 놓을 곳 x, y


def _write_images(tmp: str, play: Play, layout: Layout, segs, edit: Edit) -> _Images:
    """배경·인포 창 그림과, 숫자가 바뀌는 그림 목록을 만든다."""
    info = panel.Info.of(play, layout)
    out = _Images()
    box = panel.panel_rect(info, layout).toAlignedRect().adjusted(-1, -1, 1, 1) & QRect(0, 0, W, H)
    apart = False
    if layout.kind == BASIC:
        out.bg = True
        bg = panel.background(info, layout)
        apart = not box.intersects(QRect(*layout.video_rect(play.aspect)))
        if apart:                   # 영상과 안 겹치면 배경에 미리 그려 두는 게 훨씬 빠르다
            p = QPainter(bg)
            panel.draw_panel(p, info, layout)
            p.end()
        bg.save(os.path.join(tmp, "bg.png"))
    if not apart and not box.isEmpty():
        img = panel.transparent(box.width(), box.height())
        p = QPainter(img)
        p.translate(-box.x(), -box.y())
        panel.draw_panel(p, info, layout)
        p.end()
        img.save(os.path.join(tmp, "panel.png"))
        out.panel = (box.x(), box.y())
    if not panel.stat_items(info, layout):
        return out
    x, y, w, h = panel.stats_box(info, layout)
    lines = ["ffconcat version 1.0"]
    changes = stat_changes(play, segs, edit.hold)
    clear_at = None
    if play.clear is not None and any(a <= play.clear < b for a, b in segs):
        from .play import rec_to_out
        clear_at = rec_to_out(segs, play.clear)
    seen: dict = {}
    for at, dur, stat in changes:
        cleared = clear_at is not None and at >= clear_at - 1e-6
        key = (stat.dp, f"{stat.acc:.2f}", stat.combo, cleared)
        name = seen.get(key)
        if name is None:
            name = seen[key] = f"n{len(seen):05d}.png"
            img = panel.transparent(w, h)
            q = QPainter(img)
            q.translate(-x, -y)
            panel.draw_stats(q, info, layout, stat, cleared)
            q.end()
            img.save(os.path.join(tmp, name), "PNG", 90)
        lines += [f"file {name}", "option framerate 1000", f"duration {max(dur, 0.001):.6f}"]
    if changes:             # 마지막 그림은 한 번 더 적어야 길이가 지켜진다
        lines += [f"file {name}", "option framerate 1000"]
    with open(os.path.join(tmp, "numbers.ffconcat"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    if changes:
        out.numbers = (x, y)
    return out


class _Graph:
    """ffmpeg 에 줄 입력과 필터를 차례로 모은다."""

    def __init__(self):
        self.args: list[str] = []
        self.filters: list[str] = []
        self.count = 0

    def input(self, *args: str) -> int:
        """입력 하나 (마지막 값이 파일). 번호를 돌려준다."""
        self.args += [*args[:-1], "-i", args[-1]]
        self.count += 1
        return self.count - 1

    def add(self, line: str) -> None:
        self.filters.append(line)


def _command(play: Play, layout: Layout, edit: Edit, segs, tmp: str, images: _Images, wav: str, out: str,
             enc: list[str], back: Backdrop | None = None) -> list[str]:
    length = total(segs) + edit.hold
    counts = frame_counts(segs)
    g = _Graph()
    for (a, b), n in zip(segs, counts):
        k = g.input("-ss", f"{a:.6f}", "-t", f"{b - a + 0.2:.6f}", play.video_path)
        g.add(f"[{k}:v]setpts=PTS-STARTPTS,fps={FPS},trim=end_frame={n},setpts=PTS-STARTPTS[s{k}]")
    joined = "[s0]" if len(segs) == 1 else "".join(f"[s{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=0,"
    yuv = "out_color_matrix=bt709:out_range=tv,format="
    if layout.kind == BASIC:
        x, y, w, h = layout.video_rect(play.aspect)
        region, big = backdrop.WHOLE, ""
        g.add(f"{joined}scale={w}:{h}:flags=bicubic:{yuv}yuv420p,setsar=1[rec]")
    else:                           # 배경은 키우기 전에 깔아야 빠르다
        x, y, w, h = layout.fill_crop(play.width, play.height)
        region, big = (x / play.width, y / play.height, w / play.width, h / play.height), f"scale={W}:{H}:flags=bicubic,"
        g.add(f"{joined}crop={w}:{h}:{x}:{y},scale={yuv}yuv420p,setsar=1[rec]")
    last = "rec"
    if back is not None:
        last = backdrop.lay(g, back, play, layout.dim, segs, counts, last, (w, h), region, tmp)
    g.add(f"[{last}]{big}setsar=1,tpad=stop_mode=clone:stop_duration={edit.hold + 0.5:.3f}[play]")
    last = "play"

    def over(k: int, spot, more: str = "") -> None:
        nonlocal last
        g.add(f"[{k}:v]scale={yuv}yuva420p[p{k}]")
        g.add(f"[{last}][p{k}]overlay={spot[0]}:{spot[1]}{more}[v{k}]")
        last = f"v{k}"
    if images.bg:
        k = g.input(os.path.join(tmp, "bg.png"))
        g.add(f"[{k}:v]scale={yuv}yuv420p,setsar=1,loop=-1:1:0,fps={FPS}[bg]")
        g.add(f"[bg][{last}]overlay={x}:{y}:eof_action=repeat[v{k}]")
        last = f"v{k}"
    if images.panel:
        over(g.input(os.path.join(tmp, "panel.png")), images.panel)
    if images.numbers:
        over(g.input("-f", "concat", "-safe", "0", os.path.join(tmp, "numbers.ffconcat")), images.numbers,
             ":eof_action=repeat")
    sound = g.input(wav)
    fades = ""
    if edit.fade_in > 0:
        fades += f",fade=t=in:st=0:d={edit.fade_in:.3f}"
    if edit.fade_out > 0:
        d = min(edit.fade_out, length)
        fades += f",fade=t=out:st={length - d:.3f}:d={d:.3f}"
    g.add(f"[{last}]trim=duration={length:.6f}{fades},format=yuv420p[v]")
    return [media._bin("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-progress", "pipe:1", "-nostats",
            *g.args, "-filter_complex", ";".join(g.filters), "-map", "[v]", "-map", f"{sound}:a",
            *enc, "-g", str(FPS * 2), "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{length:.6f}",
            "-movflags", "+faststart", out]


class Job:
    """릴스 하나 만들기. run() 은 아무 스레드에서나 부를 수 있다."""

    def __init__(self, play: Play, layout: Layout, edit: Edit | None = None, *, out_dir: str, level: bool = True,
                 prefer: str = "", progress=None):
        self.play, self.layout = play, layout
        self.edit = edit or Edit.of(play, volume=layout.volume, fade_in=layout.fade_in, fade_out=layout.fade_out)
        self.out_dir, self.level, self.prefer = out_dir, level, prefer
        self.progress = progress or (lambda x: None)
        self._cancel = threading.Event()
        self._p: subprocess.Popen | None = None

    def cancel(self) -> None:
        self._cancel.set()
        if self._p is not None and self._p.poll() is None:
            self._p.kill()

    def _step(self, x: float) -> None:
        if self._cancel.is_set():
            raise Cancelled()
        self.progress(max(0.0, min(1.0, x)))

    def run(self) -> Made:
        play, edit = self.play, self.edit
        segs = edit.segments(play)
        length = total(segs) + edit.hold
        if not segs or length < 0.5:
            raise RuntimeError("남은 구간이 없어요. 시작과 끝을 다시 골라 주세요.")
        if length > MAX_SECONDS:
            raise RuntimeError("릴스는 15분까지만 올릴 수 있어요. 구간을 줄여 주세요.")
        self._step(0.0)
        tmp = tempfile.mkdtemp(prefix="enso_reels_")
        try:
            wav = os.path.join(tmp, "a.wav")
            write_wav(wav, audio.build(play, edit, segs, level=self.level))
            self._step(0.04)
            images = _write_images(tmp, play, self.layout, segs, edit)
            back, note = self._backdrop()
            self._step(0.08)
            done = os.path.join(tmp, "out.mp4")
            tries = [(b, *e) for b in ([back, None] if back else [None]) for e in encoders(length, self.prefer)]
            errs = []
            for b, name, enc in tries:      # 배경 때문에 안 되면 배경 없이라도 만든다
                code, err = self._encode(_command(play, self.layout, edit, segs, tmp, images, wav, done, enc, b), length)
                if code == 0 and os.path.isfile(done) and os.path.getsize(done) <= MAX_BYTES:
                    break
                errs.append(f"{name}: {err[-300:] or '용량 초과'}")
            else:
                raise RuntimeError("영상을 만들지 못했어요. " + " / ".join(errs))
            if back and b is None:
                note = "배경을 깔지 못함: " + " / ".join(errs)
            info = panel.Info.of(play, self.layout)
            cover = panel.cover_image(info, play)
            folder = self._folder()
            video = os.path.join(folder, VIDEO_NAME)
            shutil.move(done, video)
            cover_path = os.path.join(folder, COVER_NAME)
            cover.save(cover_path, "JPG", 94)
            intro = os.path.join(folder, INTRO_NAME)
            with open(intro, "w", encoding="utf-8") as f:
                f.write(play.intro + "\n")
            self._step(1.0)
            return Made(folder, video, cover_path, intro, length, note)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _backdrop(self) -> tuple[Backdrop | None, str]:
        if not self.layout.backdrop:
            return None, ""
        try:
            return backdrop.look(self.play), ""
        except Exception as e:  # noqa: BLE001  (배경 때문에 릴스까지 못 만들면 안 됨)
            return None, f"배경을 못 읽음: {e}"

    def _encode(self, args: list[str], length: float) -> tuple[int, str]:
        self._p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   creationflags=media._NO_WINDOW | _LOW)
        err: list[bytes] = []
        t = threading.Thread(target=lambda: err.append(self._p.stderr.read()), daemon=True)
        t.start()
        for raw in self._p.stdout:
            m = re.match(rb"out_time_us=(\d+)", raw)
            if m:
                self.progress(0.08 + 0.9 * min(1.0, int(m.group(1)) / 1e6 / length))
        self._p.wait()
        t.join(3)
        if self._cancel.is_set():
            raise Cancelled()
        return self._p.returncode, (err[0] if err else b"").decode("utf-8", "replace").strip()

    def _folder(self) -> str:
        diff = self.play.diff_name
        base = win_safe(f"{self.play.title}{f' [{diff}]' if diff else ''} {_dt.datetime.now():%Y-%m-%d_%H%M}")
        path, i = os.path.join(self.out_dir, base), 2
        while os.path.exists(path):
            path, i = os.path.join(self.out_dir, f"{base}_{i}"), i + 1
        os.makedirs(path)
        return path


def grab_frame(play: Play, t: float) -> QImage:
    """녹화의 한 장면 (편집 창 첫 화면, 검사용)."""
    r = media._run([media._bin("ffmpeg"), "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", play.video_path,
                    "-frames:v", "1", "-f", "image2pipe", "-c:v", "bmp", "-"])
    img = QImage()
    img.loadFromData(r.stdout)
    return img if not img.isNull() else QImage(QRect(0, 0, 16, 9).size(), QImage.Format.Format_RGB32)
