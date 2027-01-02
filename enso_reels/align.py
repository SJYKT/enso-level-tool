"""따로 녹화한 영상에서 곡이 어디서 시작하는지 찾는다 (영상 소리와 레벨 음원을 맞춰 봄)."""
from __future__ import annotations

import numpy as np

from enso_tool import media

RATE = 4000
PIECE = 8.0             # 이만큼씩 잘라서 찾아 본다 (초)
GOOD = 0.25             # 이보다 비슷하면 찾은 것으로 본다


def _mono(path: str) -> np.ndarray:
    r = media._run([media._bin("ffmpeg"), "-v", "error", "-i", path, "-vn", "-map", "0:a:0", "-ac", "1",
                    "-ar", str(RATE), "-f", "s16le", "-"])
    if r.returncode != 0:
        raise RuntimeError("소리를 읽지 못했어요: " + r.stderr.decode("utf-8", "replace")[-200:])
    return np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768


class _Video:
    """영상 소리에서 음원 조각과 가장 비슷한 곳 찾기."""

    def __init__(self, a: np.ndarray, piece_len: int):
        self.n, self.m = len(a), piece_len
        self.size = 1 << (self.n + self.m - 1).bit_length()
        self.fft = np.fft.rfft(a, self.size)
        power = np.concatenate([[0.0], np.cumsum(a.astype(np.float64) ** 2)])
        self.power = power[self.m:] - power[:self.n - self.m + 1]

    def match(self, piece: np.ndarray) -> tuple[int, float]:
        """(위치, 비슷한 정도 -1~1)."""
        corr = np.fft.irfft(self.fft * np.conj(np.fft.rfft(piece, self.size)), self.size)[:len(self.power)]
        score = corr / np.sqrt(np.maximum(self.power * float((piece ** 2).sum()), 1e-3))
        i = int(np.argmax(score))
        return i, float(score[i])


def find_song(video_path: str, song_path: str) -> tuple[float, float] | None:
    """(곡이 시작하는 영상 시간, 비슷한 정도). 못 찾으면 None. 곡 앞부분이 영상에 없으면 음수일 수 있다."""
    video, song = _mono(video_path), _mono(song_path)
    if len(song) < RATE * 2 or len(video) < RATE * 2:
        return None
    n = min(int(PIECE * RATE), len(song), len(video))
    v = _Video(video, n)
    last = len(song) - n
    starts = sorted({min(last, int(x * RATE)) for x in (0, 3, 8)} | {int(last * k / 10) for k in range(1, 11)})
    best = None
    for i in starts:
        piece = song[i:i + n]
        if float(np.sqrt((piece ** 2).mean())) < 0.003:      # 거의 무음인 조각은 아무 데나 맞는다
            continue
        at, score = v.match(piece)
        if best is None or score > best[1]:
            best = ((at - i) / RATE, score)
    return best if best and best[1] >= GOOD else None
