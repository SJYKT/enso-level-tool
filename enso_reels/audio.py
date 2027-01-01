"""릴스에 들어갈 소리: 녹음에서 남길 구간만 이어 붙이고, 크기 맞추기·페이드까지."""
from __future__ import annotations

import os
import re

import numpy as np

from enso_tool import media

from .play import ENSO, Edit, Play

RATE = 48000
JOIN = 0.012            # 자른 곳에서 '틱' 소리가 안 나게 겹치는 길이
TARGET_LUFS = -14.0     # 인스타그램에서 다른 릴스와 비슷하게 들리는 크기
PEAK = 0.89             # -1 dBFS


def decode(path: str, start: float = 0.0, length: float | None = None, rate: float = 1.0, pitch: bool = True) -> np.ndarray:
    """파일의 소리 → float32 스테레오 48kHz. rate 는 배속 플레이용 (pitch = 음 높이도 같이 바뀌는지. ENSO 는 늘 바뀐다)."""
    args = [media._bin("ffmpeg"), "-v", "error"]
    if start > 0:
        args += ["-ss", f"{start:.6f}"]
    args += ["-i", path, "-vn", "-map", "0:a:0"]
    if rate != 1:
        args += ["-af", f"aresample={RATE},asetrate={int(round(RATE * rate))},aresample={RATE}" if pitch else f"atempo={rate}"]
    if length is not None:
        args += ["-t", f"{length:.6f}"]
    r = media._run([*args, "-ac", "2", "-ar", str(RATE), "-f", "f32le", "-"])
    if r.returncode != 0:
        raise RuntimeError("소리를 읽지 못했어요: " + r.stderr.decode("utf-8", "replace")[-300:])
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()


def loudness(a: np.ndarray) -> float | None:
    """EBU R128 전체 크기 (LUFS). 무음이면 None."""
    if len(a) < RATE // 2:
        return None
    r = media._run([media._bin("ffmpeg"), "-hide_banner", "-nostats", "-f", "f32le", "-ar", str(RATE), "-ac", "2",
                    "-i", "-", "-af", "ebur128=framelog=quiet", "-f", "null", "-"], input=a.tobytes())
    m = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", r.stderr.decode("utf-8", "replace"))
    if not m or m[-1] == "-inf" or float(m[-1]) <= -69:
        return None
    return float(m[-1])


def source(play: Play) -> np.ndarray:
    """녹화 시간 0초부터의 소리 전체. 녹음이 없으면 레벨 음원을 곡이 시작한 자리에 놓는다."""
    n = int(round(play.duration * RATE))
    out = np.zeros((n, 2), np.float32)
    if play.has_audio:
        a = decode(play.video_path)
        out[:min(n, len(a))] = a[:n]
        return out
    song = play.chart.get("song") or ""
    at = play.song_start
    if at is None or not os.path.isfile(song):
        return out
    a = decode(song, rate=play.rate or 1.0, pitch=play.game == ENSO or bool(play.mods.get("pitch")))
    end = play.clear if play.clear is not None else play.duration
    for x, y, used in _flows(play, at, end):
        i, j = int(round(x * RATE)), int(round(y * RATE))
        k = int(round(used * RATE))
        m = max(0, min(j, n) - max(i, 0), 0)
        m = min(m, len(a) - k)
        if m > 0:
            out[max(i, 0):max(i, 0) + m] = a[k:k + m]
    return out


def _flows(play: Play, at: float, end: float) -> list[tuple[float, float, float]]:
    """곡이 안 끊기고 흐른 구간마다 (시작, 끝, 거기까지 흐른 곡). 녹화 시간(초)."""
    out, used = [], 0.0
    if play.game == ENSO:               # 일시정지마다 곡이 밀리므로 멈춘 곳에서 끊는다
        marks = [at] + [b for _, b in play.pauses if b > at]
        for x, y in zip(marks, [p for p, b in play.pauses if b > at] + [end]):
            out.append((x, y, used))
            used += y - x
        return out
    cuts = sorted([t for t, _ in play.song] + [p for p, _ in play.pauses] + [end])      # osu! 는 인트로를 건너뛸 수도 있다
    for t, pos in play.song:
        used = pos / (play.rate or 1.0)
        out.append((t - min(0.0, used), next((c for c in cuts if c > t), end), max(0.0, used)))
    return out


def add_level_song(play: Play) -> bool:
    """녹음이 안 됐을 때: 레벨 음원을 곡이 나온 자리에 맞춰 녹화 파일에 넣는다."""
    from .recorder import write_wav
    a = source(play)
    if not len(a) or float(np.abs(a).max()) < 1e-4:
        return False
    wav, tmp = os.path.join(play.dir, "song.wav"), play.video_path + ".tmp.mkv"
    write_wav(wav, a)
    r = media._run([media._bin("ffmpeg"), "-v", "error", "-y", "-i", play.video_path, "-i", wav, "-map", "0:v:0",
                    "-map", "1:a:0", "-c:v", "copy", "-c:a", "flac", tmp])
    os.remove(wav)
    if r.returncode != 0:
        return False
    os.replace(tmp, play.video_path)
    play.has_audio = True
    play.save()
    return True


def build(play: Play, edit: Edit, segments, *, level: bool = True, src: np.ndarray | None = None) -> np.ndarray:
    """릴스 길이(남는 구간 + 마지막 화면)에 딱 맞는 소리."""
    a = source(play) if src is None else src
    parts = []
    n_join = int(JOIN * RATE)
    total = 0
    at = 0.0
    for x, y in segments:
        i = int(round(x * RATE))
        # 길이는 영상과 똑같이 누적 시간으로 맞춘다
        m = int(round((at + y - x) * RATE)) - total
        at += y - x
        seg = np.zeros((m, 2), np.float32)
        s = a[max(0, i):max(0, i + m)]
        off = max(0, -i)
        seg[off:off + len(s)] = s[:m - off]
        if parts and n_join and m > n_join:          # 앞 구간 끝과 짧게 겹쳐 잇기
            ramp = np.linspace(0, 1, n_join, dtype=np.float32)[:, None]
            seg[:n_join] *= ramp
            k = min(n_join, len(parts[-1]))
            parts[-1][-k:] *= ramp[::-1][-k:]
        parts.append(seg)
        total += m
    out = np.concatenate(parts) if parts else np.zeros((0, 2), np.float32)
    hold = int(round((at + edit.hold) * RATE)) - total
    if hold > 0:
        out = np.concatenate([out, np.zeros((hold, 2), np.float32)])
    if not len(out):
        return out
    gain = 1.0
    if level:
        now = loudness(out)
        if now is not None:
            gain = 10 ** (min(24.0, TARGET_LUFS - now) / 20)
    gain *= max(0.0, edit.volume)
    top = float(np.abs(out).max())
    if top * gain > PEAK:
        out = _limit(out * gain)
    else:
        out *= gain
    _fade(out, max(JOIN, edit.fade_in), max(JOIN, edit.fade_out), hold)      # 페이드가 없어도 '틱' 소리는 안 나게
    return out


def _limit(a: np.ndarray) -> np.ndarray:
    """순간적으로 큰 곳만 눌러서 PEAK 을 안 넘게 한다 (5ms 칸마다 필요한 만큼, 앞뒤로 부드럽게)."""
    block = RATE // 200
    n = -(-len(a) // block)
    pad = np.zeros((n * block, 2), np.float32)
    pad[:len(a)] = a
    peak = np.abs(pad).reshape(n, -1).max(axis=1)
    g = np.minimum(1.0, PEAK / np.maximum(peak, 1e-9))
    wide = np.pad(g, 12, mode="edge")
    low = np.min(np.lib.stride_tricks.sliding_window_view(wide, 13), axis=1)      # 앞뒤 60ms 안에서 가장 작은 값
    kernel = np.hanning(15)[1:-1]
    smooth = np.convolve(low, kernel / kernel.sum(), mode="valid")[:n]            # 부드럽게 해도 원래 필요한 값보다 크지 않다
    x = (np.arange(len(a)) + 0.5) / block - 0.5
    out = a * np.interp(x, np.arange(n), smooth).astype(np.float32)[:, None]
    return np.clip(out, -PEAK, PEAK, out=out)


def _fade(a: np.ndarray, fade_in: float, fade_out: float, silent_tail: int = 0) -> None:
    n = min(len(a), int(fade_in * RATE))
    if n > 1:
        a[:n] *= np.linspace(0, 1, n, dtype=np.float32)[:, None]
    end = len(a) - max(0, silent_tail)
    n = min(end, int(fade_out * RATE))
    if n > 1:
        a[end - n:end] *= np.linspace(1, 0, n, dtype=np.float32)[:, None]
