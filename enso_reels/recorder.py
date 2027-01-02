"""플레이 녹화: ENSO 창 화면(ffmpeg) + ENSO 소리(wasapi).

화면은 Windows.Graphics.Capture 로 창만 잡아서 그래픽카드 안에서 바로 압축한다. PC 마다 되는 방법이 달라서
처음에 하나씩 짧게 돌려 보고 되는 것을 기억한다. 시각은 전부 perf_counter 기준으로 맞춰 둔다."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
import wave
from dataclasses import dataclass

import numpy as np

from enso_tool import media

from .clock import wall_to_perf

FPS = 60
MAX_W, MAX_H = 1920, 1080
WIN = sys.platform == "win32"
_NO_WINDOW = 0x08000000 if WIN else 0
_ABOVE_NORMAL = 0x00008000 if WIN else 0
_STAMP = re.compile(r"^(?:\[Eval @ [^\]]+\]\s*)?(\d{14,}\.\d+)\s*$", re.M)      # 머리말은 ffmpeg 버전에 따라 없다
# 프레임마다 '받은 시각 − 프레임 시간'을 로그에 남긴다. 가장 작은 값이 영상 0초의 실제 시각
_CLOCK = "setpts='PTS+0*if(lt(N,240),print(RTCTIME-T*1000000))'"


@dataclass
class Target:
    """녹화할 창."""
    hwnd: int = 0
    pid: int = 0
    width: int = 1920            # 창 안쪽 크기
    height: int = 1080

    def out_size(self) -> tuple[int, int]:
        """영상 크기: 1080p 까지, 비율 그대로, 짝수."""
        k = min(1.0, MAX_W / max(1, self.width), MAX_H / max(1, self.height))
        return max(2, int(round(self.width * k / 2)) * 2), max(2, int(round(self.height * k / 2)) * 2)


@dataclass(frozen=True)
class Method:
    name: str
    capture: str            # wgc | dda | gdi | x11
    gpu: bool               # 화면을 그래픽카드 안에서 바로 압축하는지
    encoder: tuple


_ENC = {
    "nvenc": ("-c:v", "h264_nvenc", "-preset", "p4", "-tune", "hq", "-rc", "vbr", "-cq", "20", "-b:v", "0",
              "-maxrate", "45M", "-bufsize", "90M", "-spatial-aq", "1", "-bf", "0"),
    "amf": ("-c:v", "h264_amf", "-usage", "transcoding", "-quality", "balanced", "-rc", "cqp",
            "-qp_i", "19", "-qp_p", "21"),
    "qsv": ("-c:v", "h264_qsv", "-preset", "veryfast", "-global_quality", "21", "-bf", "0"),
    "mf": ("-c:v", "h264_mf", "-hw_encoding", "1", "-rate_control", "u_vbr", "-b:v", "28M"),
    "x264": ("-c:v", "libx264", "-preset", "ultrafast", "-crf", "17"),
}


def methods(screen: bool = False) -> list[Method]:
    """좋은 순서대로 해 볼 녹화 방법. wgc 는 창만, dda 는 화면에서 창 자리를 잘라서 녹화한다 (screen 이면 dda 먼저)."""
    if not WIN:
        return [Method("x11-x264", "x11", False, _ENC["x264"])]
    by = {c: [Method(f"{c}-{k}-gpu", c, True, _ENC[k]) for k in ("nvenc", "amf")]
          + [Method(f"{c}-{k}", c, False, _ENC[k]) for k in ("nvenc", "amf", "qsv", "mf", "x264")]
          for c in ("wgc", "dda")}
    order = by["dda"] + by["wgc"] if screen else by["wgc"] + by["dda"]
    return [*order, Method("gdi-x264", "gdi", False, _ENC["x264"])]


def method_by_name(name: str) -> Method | None:
    return next((m for m in methods() if m.name == name), None)


def shows_border() -> bool:
    """창만 녹화할 때 Windows 가 창 둘레에 노란 테두리를 그리는지 (Windows 10 에서는 못 끈다)."""
    return WIN and sys.getwindowsversion().build < 20348


def client_origin(hwnd: int) -> tuple[int, int]:
    import ctypes
    from ctypes import wintypes
    p = wintypes.POINT(0, 0)
    ctypes.windll.user32.ClientToScreen(wintypes.HWND(hwnd), ctypes.byref(p))
    return p.x, p.y


def _monitor_of(x: int, y: int) -> tuple[int, int, int]:
    """(번호, 왼쪽, 위) 그 점이 있는 모니터."""
    import ctypes
    from ctypes import wintypes
    found = []
    cb = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                            wintypes.LPARAM)

    def each(_m, _dc, r, _l):
        r = r.contents
        found.append((r.left, r.top, r.right, r.bottom))
        return 1
    ctypes.windll.user32.EnumDisplayMonitors(None, None, cb(each), 0)
    for i, (l, t, r, b) in enumerate(found):
        if l <= x < r and t <= y < b:
            return i, l, t
    return 0, 0, 0


def capture_args(m: Method, t: Target) -> list[str]:
    """ffmpeg 의 입력과 필터."""
    w, h = t.out_size()
    to_yuv = f"scale={w}:{h}:out_color_matrix=bt709:out_range=tv,format=nv12"
    if m.capture == "wgc":
        src = (f"gfxcapture=hwnd={t.hwnd}:max_framerate={FPS}:capture_cursor=1:width={w}:height={h}"
               ":resize_mode=scale_aspect:scale_mode=bicubic")
        tail = "" if m.gpu else f",hwdownload,format=bgra,{to_yuv}"
        return ["-filter_complex", f"{src},{_CLOCK},fps={FPS}{tail}"]
    if m.capture == "dda":
        x, y = client_origin(t.hwnd)
        i, l, top = _monitor_of(x + 1, y + 1)
        src = (f"ddagrab=output_idx={i}:framerate={FPS}:draw_mouse=1:offset_x={max(0, x - l)}"
               f":offset_y={max(0, y - top)}:video_size={t.width // 2 * 2}x{t.height // 2 * 2}")
        tail = "" if m.gpu else f",hwdownload,format=bgra,{to_yuv}"
        return ["-filter_complex", f"{src},{_CLOCK},fps={FPS}{tail}"]
    if m.capture == "gdi":
        x, y = client_origin(t.hwnd)
        return ["-f", "gdigrab", "-framerate", str(FPS), "-draw_mouse", "1", "-offset_x", str(x), "-offset_y", str(y),
                "-video_size", f"{t.width // 2 * 2}x{t.height // 2 * 2}", "-i", "desktop",
                "-vf", f"{_CLOCK},fps={FPS},{to_yuv}"]
    return ["-f", "x11grab", "-framerate", str(FPS), "-draw_mouse", "1",
            "-video_size", f"{t.width}x{t.height}", "-i", os.environ.get("ENSO_REELS_X11", ":0"),
            "-vf", f"{_CLOCK},fps={FPS},{to_yuv}"]


def _encode_args(m: Method) -> list[str]:
    tags = [] if m.gpu else ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                             "-color_range", "tv"]
    return [*m.encoder, "-g", str(FPS), *tags]


class VideoRecorder:
    def __init__(self, target: Target, path: str, method: Method):
        self.target, self.path, self.method = target, path, method
        self.stamps: list[float] = []
        self.log: list[str] = []
        self._p: subprocess.Popen | None = None
        self._reader: threading.Thread | None = None

    def start(self) -> None:
        args = [media._bin("ffmpeg"), "-hide_banner", "-loglevel", "info", "-nostats", "-y",
                *capture_args(self.method, self.target), *_encode_args(self.method), "-f", "matroska", self.path]
        self._p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   creationflags=_NO_WINDOW | _ABOVE_NORMAL)
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        for raw in self._p.stderr:
            line = raw.decode("utf-8", "replace").rstrip()
            m = _STAMP.match(line)
            if m:
                self.stamps.append(float(m.group(1)) / 1e6)
            elif line:
                self.log.append(line)
                del self.log[:-80]

    @property
    def running(self) -> bool:
        return self._p is not None and self._p.poll() is None

    def stop(self, timeout: float = 60.0) -> bool:
        """녹화를 끝내고 파일을 닫는다. 잘 끝났으면 True. 느린 PC 는 밀린 압축을 마저 하느라 오래 걸린다 (여기서 끊으면 판이 통째로 없어진다)."""
        if self._p is None:
            return False
        try:
            self._p.stdin.write(b"q\n")
            self._p.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            self._p.wait(timeout)
        except subprocess.TimeoutExpired:
            self._p.kill()
            self._p.wait()
        self._reader.join(3)
        return self._p.returncode == 0 and os.path.isfile(self.path) and os.path.getsize(self.path) > 0

    def kill(self) -> None:
        if self._p is not None and self._p.poll() is None:
            self._p.kill()
            self._p.wait()

    def t0(self) -> float | None:
        """영상 0초의 perf_counter 시각."""
        return min(self.stamps) + wall_to_perf() if self.stamps else None


def probe_method(target: Target, m: Method, seconds: float = 0.6) -> tuple[bool, str]:
    """그 방법으로 정말 녹화가 되는지 짧게 돌려 본다."""
    if m.capture == "dda" and m.gpu and (t := target.out_size()) != (target.width // 2 * 2, target.height // 2 * 2):
        return False, f"{t[0]}x{t[1]} 로 줄여야 해서 건너뜀"
    args = [media._bin("ffmpeg"), "-hide_banner", "-loglevel", "info", "-nostats",
            *capture_args(m, target), "-t", str(seconds), *_encode_args(m), "-f", "null", "-"]
    try:
        r = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=12, creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return False, "시간 초과"
    err = r.stderr.decode("utf-8", "replace")
    n = len(_STAMP.findall(err))
    if r.returncode == 0 and n > 0:
        return True, f"{n} frames"
    return False, " / ".join(reasons(err)[-4:])[-500:]


_NOISE = re.compile(r"^(frame=|Conversion failed|Stream mapping|Press \[q\]|Input #|Output #|  )|Nothing was written"
                    r"|Terminating thread|^\[out#")


def reasons(log: str) -> list[str]:
    """ffmpeg 기록에서 왜 안 됐는지 알 수 있는 줄만."""
    lines = [x.rstrip() for x in log.splitlines()]
    return [re.sub(r" @ [0-9a-fx]+\]", "]", x) for x in lines if x and not _STAMP.match(x) and not _NOISE.search(x)]


def find_method(target: Target, first: str = "", log=None, screen: bool = False) -> Method | None:
    """이 PC 에서 되는 가장 좋은 방법."""
    order = sorted(methods(screen), key=lambda m: m.name != first)
    for m in order:
        ok, why = probe_method(target, m)
        if log:
            log(f"녹화 방법 {m.name}: {'됨' if ok else '안 됨'} ({why})")
        if ok:
            return m
    return None


# ------------------------------------------------------------ 소리
class PulseRecorder:
    """Linux 검사용: PulseAudio 모니터에서 받는다."""

    def __init__(self, pid: int):
        self.packets, self.error, self.started = [], "", threading.Event()
        self._p = None
        self._thread = threading.Thread(target=self._main, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _main(self) -> None:
        dev = os.environ.get("ENSO_REELS_PULSE", "@DEFAULT_MONITOR@")
        try:
            self._p = subprocess.Popen(["parec", "--format=float32le", "--rate=48000", "--channels=2",
                                        "--latency-msec=20", "-d", dev], stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL)
        except OSError as e:
            self.error = str(e)
            return
        self.started.set()
        while True:
            b = self._p.stdout.read(960 * 8)
            if not b:
                break
            a = np.frombuffer(b[:len(b) // 8 * 8], np.float32).reshape(-1, 2)
            self.packets.append((time.perf_counter() - len(a) / 48000, a))

    def stop(self) -> None:
        if self._p:
            self._p.terminate()
        self._thread.join(3)


def audio_source(pid: int):
    if WIN:
        from .wasapi import LoopbackRecorder
        return LoopbackRecorder(pid)
    return PulseRecorder(pid)


def write_wav(path: str, a: np.ndarray, rate: int = 48000) -> None:
    pcm = np.clip(np.rint(a * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(a.shape[1])
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())


# ------------------------------------------------------------ 둘을 같이
@dataclass
class Recorded:
    path: str
    t0: float               # 영상 0초의 perf_counter 시각
    duration: float
    width: int
    height: int
    has_audio: bool
    audio_error: str = ""
    black: bool = False     # 화면이 통째로 까맣게 찍혔다


class RecordError(RuntimeError):
    pass


class Recorder:
    def __init__(self, target: Target, folder: str, method: Method):
        self.folder, self.target = folder, target
        self.video = VideoRecorder(target, os.path.join(folder, "video.mkv"), method)
        self.audio = audio_source(target.pid)
        self.began = 0.0

    def start(self) -> None:
        self.began = time.perf_counter()
        self.audio.start()
        self.video.start()

    @property
    def running(self) -> bool:
        return self.video.running

    def cancel(self) -> None:
        self.audio.stop()           # 소리부터: 다시 하기면 새 판의 녹음이 이게 꺼지기를 기다린다
        self.video.kill()

    def finish(self) -> Recorded:
        """녹화를 끝내고 소리를 영상 시간에 맞춰 합친다 (play.mkv)."""
        from .play import VIDEO
        from .wasapi import join_packets
        ok = self.video.stop()
        self.audio.stop()
        t0 = self.video.t0()
        if not ok or t0 is None:
            raise RecordError("화면 녹화가 안 됐어요: " + " / ".join(reasons("\n".join(self.video.log))[-3:])[-300:])
        src, out = self.video.path, os.path.join(self.folder, VIDEO)
        pr = media.probe(src)
        dur = pr.duration_ms / 1000
        a = join_packets(self.audio.packets, t0, dur)
        has_audio = bool(len(a)) and float(np.abs(a).max()) > 1e-4
        args = [media._bin("ffmpeg"), "-hide_banner", "-v", "error", "-y", "-i", src]
        wav = os.path.join(self.folder, "audio.wav")
        if has_audio:
            write_wav(wav, a)
            args += ["-i", wav, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "flac"]
        r = media._run([*args, "-c:v", "copy", out])
        if r.returncode != 0:
            raise RecordError("녹화 파일을 정리하지 못했어요: " + r.stderr.decode("utf-8", "replace")[-300:])
        for f in (src, wav):
            if os.path.isfile(f):
                os.remove(f)
        return Recorded(out, t0, dur, pr.width, pr.height, has_audio, self.audio.error, is_black(out, dur))


def is_black(path: str, seconds: float) -> bool:
    """군데군데 봐서 전부 까만지 (전체 화면 방식에 따라 창 녹화가 까맣게 되는 PC 가 있다)."""
    for k in (0.5, 0.8, 0.3, 0.65):
        r = media._run([media._bin("ffmpeg"), "-v", "error", "-ss", f"{seconds * k:.2f}", "-i", path, "-frames:v", "1",
                        "-vf", "scale=64:36:flags=area,format=gray", "-f", "rawvideo", "-"])
        a = np.frombuffer(r.stdout, np.uint8)
        if not len(a) or a.max() > 8:
            return False
    return True
