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
from dataclasses import dataclass, field, replace
from functools import partial

from PySide6.QtCore import QRect, QRectF
from PySide6.QtGui import QImage, QPainter

from enso_tool import media

from . import audio, backdrop, osu_cards, panel, rear, subtitles
from .backdrop import Backdrop
from .counter import Counter
from .lang import tr
from .layout import BOTH, FILL, MOVIE, PAGE, PHOTO, PLAY, H, W, Layout
from .paths import win_safe
from .play import FPS, Edit, Play, frame_counts, total
from .recorder import write_wav
from .rolling import Rolling

MAX_BYTES = 300 * 1000 * 1000       # 릴스 업로드 한도 300MB
MAX_SECONDS = 15 * 60
VIDEO_NAME, COVER_NAME, INTRO_NAME = "릴스.mp4", "커버.jpg", "소개글.txt"          # 고른 언어로 바꿔서 쓴다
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
    rear: str                       # 뒷배경: PHOTO 면 bg.png, MOVIE PLAY 면 움직이는 화면, "" 면 없음 (꽉 채우기)
    over: list = field(default_factory=list)        # 영상 위에 얹을 그림 (파일, x, y). 인포 창이나 카드를 bg.png 에 이미 그렸으면 없다
    numbers: Rolling | Counter | None = None


def _write_images(tmp: str, play: Play, layout: Layout, segs, back: Backdrop | None) -> _Images:
    """배경과 인포 창(또는 osu! 카드) 그림을 만들고, 움직이는 숫자를 준비한다."""
    info = panel.Info.of(play, layout)
    out = _Images(rear.kind(layout, back))
    if layout.kind == PAGE:
        parts = layout.parts(play.aspect, info.cards)
        pieces = [(QRectF(*parts[k]), False, partial(osu_cards.draw_card, name=k, info=info, layout=layout, aspect=play.aspect))
                  for k in info.cards]
    else:
        pieces = [(panel.panel_rect(info, layout), not panel.apart(info, layout, play.aspect), partial(panel.draw_panel, info=info, layout=layout))]
        if layout.kind == BOTH and info.cards:      # 인포 창과 겹치면 그 아래로
            pieces.insert(0, (QRectF(*layout.card_rect(play.aspect)), False,
                              partial(osu_cards.draw_card, name="profile", info=info, layout=layout, aspect=play.aspect)))
    video = QRectF(*layout.video_rect(play.aspect, info.cards)).adjusted(1, 1, -1, -1)
    apart = layout.kind != FILL and not any(box.intersects(video) for box, _, _ in pieces)
    if out.rear == PHOTO:
        bg = rear.photo(info.cover, info.accent, W, H, rear.sigma(layout.blur))
        p = QPainter(bg)
        panel.draw_behind(p, info, layout, play.aspect, PHOTO)
        if apart:                   # 영상과 안 겹치면 배경에 미리 그려 두는 게 훨씬 빠르다
            for _, _, draw in pieces:
                draw(p)
        p.end()
        bg.save(os.path.join(tmp, "bg.png"))
    for i, (box, shaded, draw) in enumerate(pieces if out.rear != PHOTO or not apart else []):
        if shaded:                  # 그림자까지
            box = box.adjusted(*(rear.SPREAD * 3 * k for k in (-1, -1, 1, 1)))
        spot = box.toAlignedRect().adjusted(-1, -1, 1, 1)
        spot = spot.adjusted(-(spot.x() % 2), -(spot.y() % 2), 0, 0) & QRect(0, 0, W, H)
        if not spot.isEmpty():
            img = panel.transparent(spot.width(), spot.height())
            p = QPainter(img)
            p.translate(-spot.x(), -spot.y())
            if shaded:
                panel.draw_panel_shadow(p, info, layout)
            draw(p)
            p.end()
            path = os.path.join(tmp, f"over{i}.png")
            img.save(path)
            out.over.append((path, spot.x(), spot.y()))
    if panel.stat_items(info, layout):
        out.numbers = Rolling(info, layout, play, segs)
        out.numbers.color.save(os.path.join(tmp, "numbers.png"))
    elif layout.kind == PAGE and info.stats and layout.shows("counter"):
        out.numbers = Counter(info, layout, play, segs)
    return out


class _Graph:
    """ffmpeg 에 줄 입력과 필터를 차례로 모은다."""

    def __init__(self):
        self.args: list[str] = []
        self.filters: list[str] = []
        self._inputs: dict[tuple, int] = {}

    def input(self, *args: str) -> int:
        """입력 하나 (마지막 값이 파일). 번호를 돌려준다. 똑같은 입력은 한 번만 읽는다."""
        if args not in self._inputs:
            self._inputs[args] = len(self._inputs)
            self.args += [*args[:-1], "-i", args[-1]]
        return self._inputs[args]

    def add(self, line: str) -> None:
        self.filters.append(line)

    def script(self) -> str:
        text = ";".join(self.filters)
        for k in range(len(self._inputs)):          # 여러 곳에서 쓰는 입력은 나눠 준다
            pad, n = f"[{k}:v]", text.count(f"[{k}:v]")
            if n > 1:
                for i in range(n):
                    text = text.replace(pad, f"[i{k}_{i}]", 1)
                text = f"{pad}split={n}" + "".join(f"[i{k}_{i}]" for i in range(n)) + ";" + text
        return text


def _command(play: Play, layout: Layout, edit: Edit, segs, tmp: str, images: _Images, wav: str, out: str,
             enc: list[str], back: Backdrop | None = None) -> list[str]:
    length = total(segs) + edit.hold
    counts = frame_counts(segs)
    g = _Graph()
    for (a, b), n in zip(segs, counts):
        k = g.input("-ss", f"{a:.6f}", "-t", f"{b - a + 0.2:.6f}", play.video_path)
        g.add(f"[{k}:v]setpts=PTS-STARTPTS,fps={FPS},trim=end_frame={n},setpts=PTS-STARTPTS[s{k}]")
    joined = "".join(f"[s{i}]" for i in range(len(segs))) + backdrop.join(len(segs))
    yuv = "out_color_matrix=bt709:out_range=tv,format="
    info = panel.Info.of(play, layout)
    if layout.kind != FILL:
        x, y, w, h = layout.video_rect(play.aspect, info.cards)
        region, big = backdrop.WHOLE, ""
        g.add(f"{joined},scale={w}:{h}:flags=bicubic:{yuv}yuv420p,setsar=1[rec]")
    else:                           # 배경은 키우기 전에 깔아야 빠르다
        x, y, w, h = layout.fill_crop(play.width, play.height)
        region, big = (x / play.width, y / play.height, w / play.width, h / play.height), f"scale={W}:{H}:flags=bicubic,"
        g.add(f"{joined},crop={w}:{h}:{x}:{y},scale={yuv}yuv420p,setsar=1[rec]")
    last = "rec"
    if back is not None and layout.backdrop:
        last = backdrop.lay(g, back, play, layout.dim, segs, counts, last, (w, h), region, tmp)
    # 겹치는 필터 뒤에서 늘리면 마지막 장의 시각이 한 번 더 나와서 뒤가 한 장씩 밀린다. 장 번호로 다시 매긴다.
    longer = f"tpad=stop_mode=clone:stop_duration={edit.hold + 0.5:.3f},settb=1/{FPS},setpts=N"
    if images.rear == PLAY:
        g.add(f"[{last}]split[{last}a][{last}b]")
        last += "a"
    if images.rear in (MOVIE, PLAY):
        rear.lay(g, images.rear, layout, lambda p: panel.draw_behind(p, info, layout, play.aspect, images.rear), tmp,
                 back, play, segs, counts, last[:-1] + "b", (w, h), "rear0")
        g.add(f"[rear0]{longer}[rear]")
    elif images.rear == PHOTO:
        k = g.input(os.path.join(tmp, "bg.png"))
        g.add(f"[{k}:v]scale={yuv}yuv420p,setsar=1,loop=-1:1:0,fps={FPS}[rear]")
    g.add(f"[{last}]{big}setsar=1,{longer}[play]")
    last = "play"
    if images.rear:
        g.add(f"[rear][play]overlay={x}:{y}:eof_action=repeat[both]")
        last = "both"
    for i, (path, px, py) in enumerate(images.over):
        k = g.input(path)
        g.add(f"[{k}:v]scale={yuv}yuva420p[pic{i}];[{last}][pic{i}]overlay={px}:{py}[over{i}]")
        last = f"over{i}"
    if images.numbers:              # 장면마다 그려서 넣어 준다 (_feed). 인포 창의 숫자는 진하기만
        n = images.numbers
        a = g.input("-f", "rawvideo", "-pixel_format", "rgba" if n.rgba else "gray", "-video_size", "{}x{}".format(*n.size),
                    "-framerate", str(FPS), "pipe:0")
        if n.rgba:
            g.add(f"[{a}:v]scale={yuv}yuva420p,setsar=1[num]")
        else:
            k = g.input(os.path.join(tmp, "numbers.png"))
            g.add(f"[{k}:v]scale={yuv}yuva420p,setsar=1,loop=-1:1:0,fps={FPS}[color];[{a}:v]setsar=1[ink];"
                  "[color][ink]alphamerge[num]")
        g.add(f"[{last}][num]overlay={n.x}:{n.y}:eof_action=repeat[numbered]")
        last = "numbered"
    # 사용자 글은 PNG 안에만 넣는다. 필터 문법으로 해석하지 않는다.
    for i, q in enumerate(edit.subtitles):
        if not q.text.strip() or q.start >= length:
            continue
        first, stop = q.frames(FPS)
        if stop is not None and stop <= first:
            raise RuntimeError("자막 종료를 시작보다 늦게 설정해 주세요.")
        rect, img = subtitles.sprite(q)
        path = os.path.join(tmp, f"sub{i}.png")
        if not img.save(path):
            raise RuntimeError("자막을 그리지 못했어요.")
        k = g.input(path)
        when = f"gte(n,{first})" + (f"*lt(n,{stop})" if stop is not None else "")
        g.add(f"[{k}:v]scale={yuv}yuva420p,setsar=1[sub{i}];"
              f"[{last}][sub{i}]overlay={rect.x()}:{rect.y()}:eof_action=repeat:enable='{when}'[text{i}]")
        last = f"text{i}"
    sound = g.input(wav)
    fades = ""
    if edit.fade_in > 0:
        fades += f",fade=t=in:st=0:d={edit.fade_in:.3f}"
    if edit.fade_out > 0:
        d = min(edit.fade_out, length)
        fades += f",fade=t=out:st={length - d:.3f}:d={d:.3f}"
    g.add(f"[{last}]trim=duration={length:.6f}{fades},format=yuv420p[v]")
    return [media._bin("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-progress", "pipe:1", "-nostats",
            *g.args, "-filter_complex", g.script(), "-map", "[v]", "-map", f"{sound}:a",
            *enc, "-g", str(FPS * 2), "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
            "-c:a", "aac", "-b:a", "128k" if edit.publish_to else "192k", "-ar", "48000", "-t", f"{length:.6f}",
            # 편집 목록 없이 AAC 준비 패킷을 넣으면 첫 영상 프레임이 1024/48000초 길어진다.
            # 음수 시각의 준비 패킷만 버리고 실제 음성 패킷은 그대로 둔다.
            *(["-bf", "0", "-flags:v", "+cgop", "-use_editlist", "0",
               "-bsf:a", "noise=amount=0:drop='lt(pts,0)'"] if edit.publish_to else []),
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
            back, note = self._backdrop()
            self._step(0.08)
            done = os.path.join(tmp, "out.mp4")
            looks = [(self.layout, back)]
            plain = replace(self.layout, backdrop=False, rear=PHOTO)
            if plain != self.layout:                        # 배경 때문에 안 되면 사진만 깔고라도 만든다
                looks.append((plain, None))
            errs = []
            for look, b in looks:
                images = _write_images(tmp, play, look, segs, b)
                for name, enc in encoders(length, "" if edit.publish_to else self.prefer):
                    code, err = self._encode(_command(play, look, edit, segs, tmp, images, wav, done, enc, b), length,
                                             images.numbers)
                    if code == 0 and os.path.isfile(done) and os.path.getsize(done) <= MAX_BYTES:
                        break
                    errs.append(f"{name}: {err[-300:] or '> 300 MB'}")
                else:
                    continue
                break
            else:
                raise RuntimeError("영상을 만들지 못했어요. " + " / ".join(errs))
            if look is not self.layout:
                note = "배경을 깔지 못함: " + " / ".join(errs)
            info = panel.Info.of(play, self.layout)
            cover = panel.cover_image(info, play)
            folder = self._folder()
            video = os.path.join(folder, tr(VIDEO_NAME))
            shutil.move(done, video)
            cover_path = os.path.join(folder, tr(COVER_NAME))
            cover.save(cover_path, "JPG", 94)
            intro = os.path.join(folder, tr(INTRO_NAME))
            with open(intro, "w", encoding="utf-8") as f:
                f.write((edit.post.caption or play.intro) + "\n")
            self._step(1.0)
            return Made(folder, video, cover_path, intro, length, note)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _backdrop(self) -> tuple[Backdrop | None, str]:
        if not self.layout.backdrop and (self.layout.kind == FILL or self.layout.rear == PHOTO):
            return None, ""                 # 볼 일이 없다
        try:
            return backdrop.look(self.play), ""
        except Exception as e:  # noqa: BLE001  (배경 때문에 릴스까지 못 만들면 안 됨)
            return None, f"배경을 못 읽음: {e}"

    def _encode(self, args: list[str], length: float, numbers: Rolling | Counter | None = None) -> tuple[int, str]:
        self._p = subprocess.Popen(args, stdin=subprocess.PIPE if numbers else subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=media._NO_WINDOW | _LOW)
        err: list[bytes] = []
        t = threading.Thread(target=lambda: err.append(self._p.stderr.read()), daemon=True)
        t.start()
        if numbers:
            threading.Thread(target=_feed, args=(self._p.stdin, numbers, round(length * FPS) + 1), daemon=True).start()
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


def _feed(pipe, numbers: Rolling | Counter, frames: int) -> None:
    """구르는 숫자를 릴스 한 장마다 하나씩 ffmpeg 에 넣는다."""
    try:
        with pipe:
            for i in range(frames):
                pipe.write(numbers.draw(i / FPS))
    except (OSError, ValueError):       # 취소했거나 ffmpeg 가 먼저 끝났다
        pass


def grab_frame(play: Play, t: float) -> QImage:
    """녹화의 한 장면 (편집 창 첫 화면, 검사용)."""
    r = media._run([media._bin("ffmpeg"), "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", play.video_path,
                    "-frames:v", "1", "-f", "image2pipe", "-c:v", "bmp", "-"])
    img = QImage()
    img.loadFromData(r.stdout)
    return img if not img.isNull() else QImage(QRect(0, 0, 16, 9).size(), QImage.Format.Format_RGB32)
