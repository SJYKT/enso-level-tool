"""ffmpeg 로 하는 일: 음원 추출, 영상(mp4/ogv) 변환, 싱크 검사, 길이 확인."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass

import numpy as np

MAX_HEIGHT = 1080
MAX_WIDTH = 1920
MAX_FPS = 60
SYNC_RATE = 8000           # 싱크 검사용 샘플레이트
SYNC_SECONDS = 90          # 앞부분 몇 초로 검사할지
SYNC_MAX_LAG = 5.0         # 찾을 최대 어긋남 (초)
SYNC_FIX_THRESHOLD_MS = 10
VIDEO_FORMATS = ("mp4", "ogv")

# ENSO 0.7.0 은 mp4 를 Windows Media Foundation 으로 재생한다 → H.264 8bit 4:2:0 이 가장 안전.
# B 프레임을 빼면 첫 프레임 시각이 0 이라 (편집 목록 없이) 음원과 싱크가 어긋날 일이 없다.
_CODEC_ARGS = {
    "mp4": ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high", "-bf", "0",
            "-movflags", "+faststart"],
    "ogv": ["-c:v", "libtheora", "-q:v", "8"],
}


def video_ext(fmt: str) -> str:
    return "." + (fmt if fmt in VIDEO_FORMATS else "mp4")


def _codec_args(fmt: str) -> list[str]:
    return list(_CODEC_ARGS.get(fmt, _CODEC_ARGS["mp4"]))

_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _bin(name: str) -> str:
    """exe 옆이나 PyInstaller 묶음 안의 ffmpeg 를 우선 사용."""
    exe = name + (".exe" if sys.platform == "win32" else "")
    for base in (getattr(sys, "_MEIPASS", None), os.path.dirname(sys.executable),
                 os.path.dirname(os.path.abspath(__file__))):
        if base:
            for p in (os.path.join(base, exe), os.path.join(base, "ffmpeg", exe)):
                if os.path.isfile(p):
                    return p
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f"{name} 를 찾지 못했어요. 프로그램 폴더에 {exe} 가 있어야 해요.")
    return found


def _run(args: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, creationflags=_NO_WINDOW, **kw)


@dataclass
class Probe:
    duration_ms: int
    has_audio: bool
    has_video: bool
    width: int = 0
    height: int = 0
    fps: float = 0.0


def probe(path: str) -> Probe:
    """ffmpeg -i 출력으로 길이/트랙 정보를 읽는다 (ffprobe 없이)."""
    r = _run([_bin("ffmpeg"), "-hide_banner", "-i", path])
    err = r.stderr.decode("utf-8", "replace")
    if "Invalid data" in err or "No such file" in err:
        raise RuntimeError("파일을 읽지 못했어요: " + err[-300:])
    p = Probe(0, False, False)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if m:
        p.duration_ms = int((int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) * 1000)
    for line in err.splitlines():
        if "Stream #" not in line:
            continue
        if "Audio:" in line:
            p.has_audio = True
        elif "Video:" in line and "attached pic" not in line and not p.has_video:
            p.has_video = True
            sm = re.search(r",\s*(\d{2,5})x(\d{2,5})", line)
            if sm:
                p.width, p.height = int(sm.group(1)), int(sm.group(2))
            fm = re.search(r"([\d.]+)\s*fps", line) or re.search(r"([\d.]+)\s*tbr", line)
            if fm:
                p.fps = float(fm.group(1))
    return p


def extract_mp3(src: str, dst: str) -> None:
    r = _run([_bin("ffmpeg"), "-y", "-v", "error", "-i", src, "-vn", "-map", "0:a:0",
              "-c:a", "libmp3lame", "-b:a", "320k", dst])
    if r.returncode != 0:
        raise RuntimeError("음원 추출 실패: " + r.stderr.decode("utf-8", "replace")[-400:])


def to_mp3(mf):
    """MediaFile 음원 → mp3 MediaFile (이미 mp3면 그대로)."""
    import tempfile
    from .level import MediaFile
    if mf is None or mf.name.lower().endswith(".mp3"):
        return mf
    stem = os.path.splitext(mf.name)[0] or "audio"
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "in" + os.path.splitext(mf.name)[1])
        dst = os.path.join(d, "out.mp3")
        with open(src, "wb") as f:
            f.write(mf.data)
        extract_mp3(src, dst)
        with open(dst, "rb") as f:
            return MediaFile(stem + ".mp3", f.read())


def _decode_mono(path: str, seconds: float = SYNC_SECONDS) -> np.ndarray:
    r = _run([_bin("ffmpeg"), "-v", "error", "-i", path, "-vn", "-map", "0:a:0",
              "-af", "aresample=async=1:first_pts=0", "-ac", "1", "-ar", str(SYNC_RATE), "-t", str(seconds), "-f", "f32le", "-"])
    if r.returncode != 0:
        raise RuntimeError("소리를 읽지 못했어요: " + r.stderr.decode("utf-8", "replace")[-300:])
    return np.frombuffer(r.stdout, dtype=np.float32).astype(np.float64)


@dataclass
class SyncResult:
    lag_ms: int          # + : 영상 속 소리가 mp3 보다 늦음 (영상 앞을 잘라야 함)
    confidence: float    # 0~1, 0.5 이상이면 믿을 만함

    @property
    def reliable(self) -> bool:
        return self.confidence >= 0.5

    def describe(self) -> str:
        if not self.reliable:
            return "영상의 소리가 레벨 음원과 달라서 싱크를 확인하지 못했어요"
        if abs(self.lag_ms) <= SYNC_FIX_THRESHOLD_MS:
            return f"싱크가 맞아요 (차이 {self.lag_ms:+d}ms)"
        return f"영상이 {abs(self.lag_ms)}ms {'늦어요' if self.lag_ms > 0 else '빨라요'}"


def measure_sync(video: str, audio: str) -> SyncResult:
    a = _decode_mono(audio)
    v = _decode_mono(video, SYNC_SECONDS + SYNC_MAX_LAG)
    return _xcorr(a, v)


def _xcorr(a: np.ndarray, v: np.ndarray) -> SyncResult:
    if len(a) < SYNC_RATE or len(v) < SYNC_RATE:
        return SyncResult(0, 0.0)
    a = a - a.mean()
    v = v - v.mean()
    n = 1
    while n < len(a) + len(v):
        n *= 2
    fa = np.fft.rfft(a, n)
    fv = np.fft.rfft(v, n)
    cc = np.fft.irfft(fv * np.conj(fa), n)
    max_lag = int(SYNC_MAX_LAG * SYNC_RATE)
    cand = np.concatenate([cc[:max_lag + 1], cc[-max_lag:]])
    lags = np.concatenate([np.arange(0, max_lag + 1), np.arange(-max_lag, 0)])
    i = int(np.argmax(cand))
    lag = int(lags[i])
    # 겹치는 구간의 정규화 상관값
    if lag >= 0:
        x, y = a, v[lag:]
    else:
        x, y = a[-lag:], v
    m = min(len(x), len(y))
    x, y = x[:m], y[:m]
    denom = float(np.sqrt(np.dot(x, x) * np.dot(y, y))) or 1.0
    conf = float(np.dot(x, y) / denom)
    return SyncResult(int(round(lag * 1000 / SYNC_RATE)), max(0.0, conf))


def convert_video(src: str, dst: str, *, fmt: str = "mp4", shift_ms: int = 0, max_height: int = MAX_HEIGHT,
                  max_fps: int = MAX_FPS, progress=None, duration_ms: int | None = None) -> None:
    """영상을 ENSO 용 mp4(H.264) 또는 ogv(Theora)로 (소리 없음).
    shift_ms>0 이면 앞을 잘라내고, <0 이면 검은 화면을 덧붙인다."""
    pr = probe(src)
    filters = []
    if shift_ms > 0:
        filters.append(f"trim=start={shift_ms / 1000:.3f},setpts=PTS-STARTPTS")
    elif shift_ms < 0:
        filters.append(f"tpad=start_duration={-shift_ms / 1000:.3f}:start_mode=add:color=black")
    max_width = int(round(max_height * 16 / 9))
    if pr.width > max_width or pr.height > max_height:
        if pr.width >= pr.height:
            filters.append(f"scale={max_width}:{max_height}:force_original_aspect_ratio=decrease:force_divisible_by=2")
        else:
            filters.append(f"scale={max_height}:{max_width}:force_original_aspect_ratio=decrease:force_divisible_by=2")
    elif fmt != "ogv":
        filters.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")     # H.264 4:2:0 은 짝수 크기만
    if pr.fps > max_fps + 0.5:
        filters.append(f"fps={max_fps}")
    filters.append("format=yuv420p")
    args = [_bin("ffmpeg"), "-y", "-v", "error", "-i", src, "-map", "0:v:0", "-an", "-sn",
            "-vf", ",".join(filters), *_codec_args(fmt), "-fps_mode", "cfr",
            "-progress", "pipe:1", "-nostats", dst]
    total = (duration_ms or pr.duration_ms) or 1
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_NO_WINDOW)
    for raw in proc.stdout:
        line = raw.decode("utf-8", "replace").strip()
        m = re.match(r"out_time_us=(\d+)", line) or re.match(r"out_time_ms=(\d+)", line)
        if m and progress:
            progress(min(1.0, int(m.group(1)) / 1000 / total))
    err = proc.stderr.read().decode("utf-8", "replace")
    if proc.wait() != 0:
        raise RuntimeError("영상 변환 실패: " + err[-400:])
    if progress:
        progress(1.0)


def audio_duration_ms(path: str) -> int:
    try:
        return probe(path).duration_ms
    except Exception:
        return 0


def audio_duration_ms_bytes(mf) -> int:
    """MediaFile(음원 바이트)의 길이."""
    import tempfile
    if not mf:
        return 0
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "a" + os.path.splitext(mf.name)[1])
        with open(p, "wb") as f:
            f.write(mf.data)
        return audio_duration_ms(p)


def audio_sample_rate(path: str) -> int:
    r = _run([_bin("ffmpeg"), "-hide_banner", "-i", path])
    m = re.search(r"Audio:.*?(\d{4,6}) Hz", r.stderr.decode("utf-8", "replace"))
    return int(m.group(1)) if m else 44100


def atempo_chain(rate: float) -> str:
    """atempo 한 번에 0.5~2.0 만 확실하므로 나눠서 건다."""
    parts, r = [], rate
    while r > 2.0:
        parts.append("atempo=2.0")
        r /= 2.0
    while r < 0.5:
        parts.append("atempo=0.5")
        r /= 0.5
    parts.append(f"atempo={r:.6f}")
    return ",".join(parts)


def rate_audio(src: str, dst: str, rate: float, keep_pitch: bool) -> None:
    """배속 음원. keep_pitch=True 는 osu! DT/HT 방식, False 는 나이트코어/데이코어(음 높이도 바뀜)."""
    if keep_pitch:
        af = atempo_chain(rate)
    else:
        sr = audio_sample_rate(src)
        af = f"asetrate={round(sr * rate)},aresample={sr}"
    r = _run([_bin("ffmpeg"), "-y", "-v", "error", "-i", src, "-vn", "-map", "0:a:0", "-af", af,
              "-c:a", "libmp3lame", "-b:a", "320k", dst])
    if r.returncode != 0:
        raise RuntimeError("음원 배속 변환 실패: " + r.stderr.decode("utf-8", "replace")[-400:])


def convert_ogv(src: str, dst: str, **kw) -> None:
    convert_video(src, dst, fmt="ogv", **kw)


def rate_video(src: str, dst: str, rate: float, *, fmt: str = "mp4", max_fps: int = MAX_FPS, progress=None) -> None:
    """영상을 배속. 0초 시작은 그대로라 음원과 싱크가 유지된다."""
    pr = probe(src)
    # setpts 만으로는 출력 프레임레이트가 원본 값으로 남아 프레임이 버려진다 -> fps 를 명시
    out_fps = min(float(max_fps), round((pr.fps or 30) * rate, 3))
    filters = ["settb=AVTB", f"setpts=PTS/{rate:.6f}", f"fps={out_fps:g}"]
    if fmt != "ogv":
        filters.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")
    filters.append("format=yuv420p")
    args = [_bin("ffmpeg"), "-y", "-v", "error", "-i", src, "-map", "0:v:0", "-an", "-sn",
            "-vf", ",".join(filters), "-r", f"{out_fps:g}", "-fps_mode", "cfr",
            *_codec_args(fmt),
            "-progress", "pipe:1", "-nostats", dst]
    total = (pr.duration_ms / rate) or 1
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_NO_WINDOW)
    for raw in proc.stdout:
        m = re.match(r"out_time_us=(\d+)", raw.decode("utf-8", "replace").strip())
        if m and progress:
            progress(min(1.0, int(m.group(1)) / 1000 / total))
    err = proc.stderr.read().decode("utf-8", "replace")
    if proc.wait() != 0:
        raise RuntimeError("영상 배속 변환 실패: " + err[-400:])
