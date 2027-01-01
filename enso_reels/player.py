"""편집 창의 재생: 녹화에서 남길 구간만 이어서 소리와 함께 보여 준다. 뒤에 깔 맵 영상도 이걸로 (소리 없이) 튼다."""
from __future__ import annotations

import bisect
import time

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink

from .play import FPS, out_to_rec, rec_to_out, total

SEEK_GAP = 0.045            # 막대를 끌 때 이보다 자주는 옮기지 않는다


class Player(QObject):
    frame = Signal(object, float)       # QVideoFrame, 그 장면의 녹화 시간
    moved = Signal(float)               # 지금 위치 (녹화 시간)
    playing_changed = Signal(bool)
    failed = Signal(str)

    def __init__(self, path: str, parent=None, sound: bool = True, rate: float = 1.0):
        super().__init__(parent)
        self.segments: list[tuple[float, float]] = []
        self.volume, self.fade_in, self.fade_out = 1.0, 0.0, 0.0
        self.t = 0.0
        self.playing = False
        self.hold = 0.0
        self.held: float | None = None     # 결과 화면의 마지막 프레임에서 흐른 릴스 시간
        self._hold_start = 0.0
        self._want: float | None = None         # 옮겨 달라고 한 곳 (아직 안 보냄)
        self._sent = 0.0
        self.lag = 0.0                          # 옮기는 데 걸린 시간
        self._jump: float | None = None         # 이 위치로 옮기는 중 (그 전 장면은 버린다)
        self._from = 0.0                        # 마지막으로 옮긴 곳
        self._ready = False
        self._out = QAudioOutput(self) if sound else None
        self._sink = QVideoSink(self)
        self._p = QMediaPlayer(self)
        self._p.setAudioOutput(self._out)
        self._p.setPlaybackRate(rate)
        self._p.setVideoSink(self._sink)
        self._sink.videoFrameChanged.connect(self._on_frame)
        self._p.errorOccurred.connect(lambda _e, text: self.failed.emit(text))
        self._p.mediaStatusChanged.connect(self._on_status)
        self._timer = QTimer(self)
        self._timer.setInterval(15)
        self._timer.timeout.connect(self._tick)
        self._p.setSource(QUrl.fromLocalFile(path))

    def close(self) -> None:
        self._timer.stop()
        self._p.stop()
        self._p.setSource(QUrl())

    # ------------------------------------------------------------
    def set_segments(self, segments, hold=0.0) -> None:
        if self.held is not None and (segments != self.segments or hold != self.hold):
            self.pause()
            self.held = None
        self.segments = list(segments)
        self.hold = hold

    def output_time(self) -> float:
        return total(self.segments) + self.held if self.held is not None else rec_to_out(self.segments, self.t)

    def seek_output(self, seconds: float) -> None:
        tail = seconds - total(self.segments)
        if self.segments and self.hold > 0 and tail >= 0:
            self._p.pause()
            start, end = self.segments[-1]
            self.seek(max(start, end - 1 / FPS))
            self.held = min(self.hold, tail)
            self._hold_start = time.perf_counter() - self.held
            self.moved.emit(self.t)
        else:
            self.seek(out_to_rec(self.segments, seconds))

    def seek(self, t: float) -> None:
        self.held = None
        self.t = max(0.0, t)
        self._want = self.t
        self.moved.emit(self.t)
        self._send()
        if self._want is not None and not self._timer.isActive():
            self._timer.start()

    @property
    def seeking(self) -> bool:
        return self._want is not None or self._jump is not None

    def _on_status(self, st) -> None:
        if st == QMediaPlayer.MediaStatus.LoadedMedia and not self._ready:
            self._ready = True
            self._p.pause()             # 멈춘 채로 첫 장면을 보여 준다
            self._timer.start()

    def _send(self) -> None:
        if not self._ready or self._want is None or time.perf_counter() - self._sent < SEEK_GAP:
            return
        self._jump = self._from = self._want
        self._p.setPosition(int(round(self._want * 1000)))
        self._want = None
        self._sent = time.perf_counter()

    def play(self) -> None:
        if not self.segments:
            return
        if self.held is not None and self.held < self.hold:
            self._hold_start = time.perf_counter() - self.held
        elif self.t >= self.segments[-1][1] - 0.05:
            self.seek(self.segments[0][0])
        else:
            self._skip(self.t)
        self.playing = True
        if self.held is None:
            self._p.play()
        self._timer.start()
        self.playing_changed.emit(True)

    def pause(self) -> None:
        if self.playing:
            self.playing = False
            self._p.pause()
            self.playing_changed.emit(False)

    def toggle(self) -> None:
        self.pause() if self.playing else self.play()

    def _skip(self, t: float) -> bool:
        """빼기로 한 곳이면 다음 남는 구간으로 간다."""
        i = bisect.bisect_right([a for a, _ in self.segments], t) - 1
        if i >= 0 and t < self.segments[i][1]:
            return False
        if i + 1 < len(self.segments):
            self.seek(self.segments[i + 1][0])
            return True
        return False

    # ------------------------------------------------------------
    def _on_frame(self, f) -> None:
        if not f.isValid():
            return
        t = f.startTime() / 1e6
        if self._jump is not None:
            if abs(t - self._jump) > 0.5 and time.perf_counter() - self._sent < 1.0:
                return
            self._jump = None
            self.lag = time.perf_counter() - self._sent
        self.frame.emit(f, t)

    def _tick(self) -> None:
        self._send()
        if not self.playing:
            if self._want is None:
                self._timer.stop()
            return
        if self.held is not None:
            self.held = min(self.hold, time.perf_counter() - self._hold_start)
            self.moved.emit(self.t)
            if self.held >= self.hold:
                self.pause()
            return
        if self._want is None and self._jump is None:
            t = self._p.position() / 1000
            # 옮긴 곳보다 조금 앞을 알려 줄 때가 있다 (1000분의 1초로 반올림, 그 장면이 시작한 때). 그대로 믿으면
            # 구간의 처음이 아직 빼는 곳으로 보여서 처음으로 끝없이 되돌아간다.
            self.t = self._from if self._from - 0.5 < t < self._from else t
        at_end = self._p.playbackState() == QMediaPlayer.PlaybackState.StoppedState
        if self.segments and self._jump is None:
            if self.hold and (self.t >= self.segments[-1][1] or at_end):
                self.seek_output(total(self.segments))
                return
            if self.t >= self.segments[-1][1]:
                self.pause()
                self.seek(self.segments[-1][1])
                return
            self._skip(self.t)
        if at_end:              # 영상 끝까지 갔다
            self.playing = False
            self._p.pause()
            self.playing_changed.emit(False)
            return
        if self._out is not None:
            self._out.setVolume(max(0.0, min(1.0, self.volume * (1 - self.fade_at(self.t)))))
        self.moved.emit(self.t)

    def fade_at(self, t: float, video=False) -> float:
        """그 순간 화면을 얼마나 어둡게 할지 (0 = 그대로, 1 = 검정)."""
        if not self.segments:
            return 0.0
        o, length = rec_to_out(self.segments, t), total(self.segments)
        if video:              # 영상은 마지막 정지 구간까지, 소리는 정지 직전까지 흐려진다
            if self.held is not None:
                o = length + self.held
            length += self.hold
        a = 1 - o / self.fade_in if self.fade_in > 0 and o < self.fade_in else 0.0
        left = length - o
        fade_out = min(length, self.fade_out)
        b = 1 - left / fade_out if fade_out > 0 and left < fade_out else 0.0
        return max(0.0, min(1.0, max(a, b)))
