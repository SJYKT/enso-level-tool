"""인포 창의 DP · 정확도 · 콤보: 값이 바뀌면 자리마다 슬롯머신처럼 굴러가다 걸린다. 올라가면 위에서, 내려가면 아래에서 나온다.

릴스와 편집 창 미리보기가 같은 그림을 쓴다. 아무 시간이나 바로 그릴 수 있게, 굴러간 만큼을 '값이 바뀐 것마다 용수철 하나'의 합으로 센다.
osu! 의 PP 만은 굴러가지 않고 게임의 카운터처럼 새 값까지 센다. 거의 모든 노트에서 바뀌어서, 굴리면 잠시도 안 멈추고 읽을 수가 없다."""
from __future__ import annotations

import bisect
import math

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter

from . import panel
from .layout import Layout
from .panel import Info
from .play import FPS, OSU, Play, Stat, rec_to_out, stat_changes

SPEED = 14.0, 34.0                  # 굴러가는 빠르기: 느긋할 때, 바로 또 바뀔 때
BOUNCE = 0.06                       # 걸릴 때 이만큼(숫자 한 칸 = 1) 지나쳤다 돌아온다
LEFT_FIRST = 0.13                   # 왼쪽 자리일수록 이만큼씩 빨리 걸린다
SETTLE = 0.7                        # 바뀌고 이만큼(초) 지나면 다 멈춰 있다
SHUTTER = 0.5                       # 빨리 구를 때 번지는 정도 (한 장 시간 가운데 찍히는 만큼)
ROW, PITCH, FADE = 62.0, 56.0, 9.0  # 보이는 창 높이, 위아래 숫자 간격, 창 가장자리가 흐려지는 폭 (인포 창 기준 크기)
COUNT = 0.5                         # osu! 의 PP 가 새 값까지 세는 시간 (초)
TOP = 13                            # 숫자 띠의 맨 위 숫자 (…, 13, 12, … 0, -1, … 의 1의 자리)
CELLS = 18


def _value(k: str, s: Stat) -> int:
    return s.dp if k == "dp" else s.combo if k == "combo" else int(f"{s.acc:.2f}".replace(".", ""))


class Count:
    """게임의 PP 카운터: 바뀔 때마다 그때 보이던 수에서 새 값으로 COUNT 초 동안, 끝으로 갈수록 천천히 세어 간다."""

    def __init__(self, times: list[float], values: list[int]):
        self.times, self.values, self.starts = times, values, list(values[:1])
        for i in range(1, len(values)):
            self.starts.append(self._at(times[i], i - 1))

    def _at(self, t: float, i: int) -> float:
        left = 1 - min(1.0, max(0.0, (t - self.times[i]) / COUNT))
        return self.values[i] + (self.starts[i] - self.values[i]) * left * left

    def at(self, t: float) -> float:
        return self._at(t, max(0, bisect.bisect_right(self.times, t) - 1))


class Rolling:
    """릴스 한 편의 숫자 줄. x, y 는 릴스 화면에서 놓을 곳, color 는 색, draw(t) 는 릴스 시간 t 의 진하기."""
    rgba = False

    def __init__(self, info: Info, layout: Layout, play: Play, segs):
        self.x, self.y, w, h = panel.stats_box(info, layout)
        changes = stat_changes(play, segs)
        cleared = play.clear is not None and segs and play.clear < segs[-1][1]
        self.clear = rec_to_out(segs, play.clear) - 1e-6 if cleared else math.inf
        self.times = [t for t, _ in changes]
        self.fields: list[_Field] = []
        self.count = None
        turns, shown, speed = [], [], []
        for k, x, width in panel.stat_columns(info, layout):
            values = np.array([_value(k, s) for _, s in changes])
            f = _Field(k, info, layout, x, width, values, sum(len(t) for t in turns))
            if k == "dp" and play.game == OSU:
                self.count = f, Count(self.times, [int(v) for v in values])
            digits = values // 10 ** np.arange(f.places)[:, None]           # 자리마다 (1의 자리부터)
            step = np.diff(digits % 10, axis=1)
            up = np.diff(values) > 0
            turns.append(np.cumsum(np.hstack([digits[:, :1] % 10, np.where(up, step % 10, -(-step % 10))]), axis=1))
            shown.append((digits > 0) | (np.arange(f.places)[:, None] <= f.point))
            speed.append(self._speed(values) * (1 + LEFT_FIRST * np.arange(f.places)[:, None]))
            self.fields.append(f)
        self.turns = np.vstack(turns).T.astype(float)       # (바뀐 차례, 칸) → 띠의 몇 번째 숫자인지
        self.shown = np.vstack(shown).T.astype(float)       # (바뀐 차례, 칸) → 보이는 자리인지
        self.speed = np.vstack(speed).T                     # (바뀐 차례, 칸) → 굴러가는 빠르기
        self.labels = [self._labels(info, layout, w, h, done) for done in (False, True)]
        self.color = QImage(w, h, QImage.Format.Format_ARGB32)
        self.color.fill(QColor("white"))
        p = QPainter(self.color)
        for f in self.fields:
            p.fillRect(f.left - self.x, f.top - self.y, f.right - f.left, f.height, f.color)
        p.end()
        self.alpha = np.zeros((h, w), np.uint8)
        self.last = None

    @property
    def size(self) -> tuple[int, int]:
        return self.color.width(), self.color.height()

    def _speed(self, values: np.ndarray) -> np.ndarray:
        """값이 바뀐 차례마다: 다음에 또 바뀌기 전에 걸리게."""
        out, soon = np.zeros(len(values)), math.inf
        for i in range(len(values) - 1, -1, -1):
            out[i] = min(SPEED[1], max(SPEED[0], 2.7 / max(0.01, soon - self.times[i])))
            if i and values[i] != values[i - 1]:
                soon = self.times[i]
        return out

    def _labels(self, info: Info, layout: Layout, w: int, h: int, cleared: bool) -> np.ndarray:
        """항목 이름의 진하기."""
        img = panel.transparent(w, h)
        p = QPainter(img)
        p.translate(-self.x, -self.y)
        panel.draw_labels(p, info, layout, cleared)
        p.end()
        return _alpha(img).copy()

    def state(self, t: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """칸마다 (띠의 위치, 1초에 도는 숫자 수, 보이는 정도)."""
        end = bisect.bisect_right(self.times, t + 1e-6)
        first = max(1, bisect.bisect_right(self.times, t - SETTLE))
        end = max(end, 1)
        at, see = self.turns[first - 1].copy(), self.shown[first - 1].copy()
        move = np.zeros_like(at)
        for i in range(first, end):
            ago = (t - self.times[i]) * self.speed[i]
            go, fast = _spring(ago, self.turns[i] - self.turns[i - 1])
            at += go
            move += fast * self.speed[i]
            see += (self.shown[i] - self.shown[i - 1]) * (1 - (1 + 1.4 * ago) * np.exp(-1.4 * ago))
        if self.count:
            f, count = self.count
            n, places = slice(f.first, f.first + f.places), 10 ** np.arange(f.places)
            value = round(count.at(t))
            at[n], move[n], see[n] = value // places % 10, 0, (value >= places) | (places == 1)
        return at, move, np.clip(see, 0, 1)

    def image(self, t: float) -> QImage:
        """색까지 입힌 그림 (편집 창 미리보기)."""
        out = self.color.copy()
        _alpha(out)[:] = self.draw(t)
        return out

    def draw(self, t: float) -> np.ndarray:
        """릴스 시간 t 의 진하기 (높이, 너비). 다음에 부를 때까지만 쓴다."""
        cleared = bool(t >= self.clear)
        end = bisect.bisect_right(self.times, t + 1e-6)
        still = end <= 1 or t - self.times[end - 1] > SETTLE
        key = (cleared, -end if still else t)
        if key == self.last:
            return self.alpha
        self.last = key
        self.alpha[:] = self.labels[cleared]
        at, move, see = self.state(t)
        for f in self.fields:
            n = slice(f.first, f.first + f.places)
            line = f.line(at[n], move[n], see[n])
            y, x = f.top - self.y, f.left - self.x
            self.alpha[y:y + f.height, x:x + line.shape[1]] = np.minimum(255, line + 0.5)
        return self.alpha


def _alpha(img: QImage) -> np.ndarray:
    """네 바이트 그림의 진하기 (높이, 너비). 고치면 그림도 바뀐다."""
    return np.frombuffer(img.bits(), np.uint8).reshape(img.height(), img.width(), 4)[..., 3]


def _spring(t: np.ndarray, step: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """t (시간 × 빠르기) 전에 step 만큼 옮겨진 용수철: (간 거리, 빠르기). 많이 돌 때도 튀는 폭은 같다."""
    tight = np.log(np.maximum(1, np.abs(step)) / BOUNCE)
    k = tight / np.hypot(math.pi, tight)            # 잦아드는 빠르기
    d = np.sqrt(1 - k ** 2)                         # 흔들리는 빠르기
    e = step * np.exp(-k * t)
    return step - e * (np.cos(d * t) + k / d * np.sin(d * t)), e / d * np.sin(d * t)


class _Field:
    """숫자 하나 (예: 98.76%). 자리마다 세로로 긴 숫자 띠가 창 뒤에서 움직인다."""

    def __init__(self, k: str, info: Info, layout: Layout, x: float, width: float, values: np.ndarray, first: int):
        s = panel.scale(layout)
        r = panel.panel_rect(info, layout)
        self.first, self.point = first, 2 if k == "acc" else 0
        self.places = max(self.point + 1, len(str(int(values.max()))))
        self.color = info.accent if k == "dp" else QColor("white")
        tail = {"acc": "%", "combo": "x"}.get(k, "")
        font = panel.font(58, True, tabular=True)
        room = width - 16
        need = QFontMetricsF(font).horizontalAdvance("0" * self.places + "." * bool(self.point) + tail)
        if need > room:
            font = panel.font(58 * room / need, True, tabular=True)
        self.left, self.right = round(r.x() + x * s), int(r.x() + (x + width) * s)
        self.top = round(r.y() + panel.value_top(info, layout) * s)
        self.pitch = round(PITCH * s)
        self.height = round(ROW * s)
        self.height += (self.height + self.pitch) % 2       # 멈춰 있을 때 정수 화소에 맞게
        cells = [_glyph(font, str((TOP - i) % 10), s, self.pitch, "0") for i in range(CELLS)]
        strip = np.vstack(cells)
        self.sums = np.vstack([np.zeros((1, strip.shape[1]), np.float32), np.cumsum(strip, axis=0, dtype=np.float32)])
        self.dot = _glyph(font, ".", s, self.height) if self.point else None
        self.tail = _glyph(font, tail, s, self.height) if tail else None
        y = np.arange(self.height) + 0.5
        self.mask = _smooth(np.minimum(y, self.height - y) / (FADE * s))[:, None].astype(np.float32)

    def line(self, at: np.ndarray, move: np.ndarray, see: np.ndarray) -> np.ndarray:
        """자리마다의 상태 → 진하기 (높이, 너비)."""
        cell = self.sums.shape[1]
        out = np.zeros((self.height, self.right - self.left), np.float32)
        x = 0.0
        for i in range(self.places - 1, -1, -1):
            if see[i] > 0.002:              # 생기거나 없어지는 자리는 옆 숫자가 밀려나고 덮는 만큼만 보인다
                wide = cell * see[i]
                _put(out, self._window(at[i], move[i])[:, :math.ceil(wide)] * see[i], x)
                x += wide
            if i == self.point and self.dot is not None:
                _put(out, self.dot, x)
                x += self.dot.shape[1]
        if self.tail is not None:
            _put(out, self.tail, x)
        return out

    def _window(self, at: float, move: float) -> np.ndarray:
        """띠에서 at 번째 숫자가 가운데 온 창. 빨리 돌면 세로로 번진다."""
        mid = (TOP - at % 10 + 0.5) * self.pitch - self.height / 2 + 0.5
        half = max(1.0, min(4.0, abs(move) / FPS * SHUTTER) * self.pitch) / 2
        return (self._sum(mid + half) - self._sum(mid - half)) / (2 * half) * self.mask

    def _sum(self, y: float) -> np.ndarray:
        i = math.floor(y)
        f = y - i
        a = self.sums[i:i + self.height]
        return a if f < 1e-3 else a * (1 - f) + self.sums[i + 1:i + 1 + self.height] * f


def _glyph(font: QFont, text: str, s: float, height: int, size: str = "") -> np.ndarray:
    """글자 하나를 height 가운데에 그린 진하기 (0~255). size = 너비를 이 글자에 맞춘다."""
    m = QFontMetricsF(font)
    img = panel.transparent(max(1, math.ceil(m.horizontalAdvance(size or text) * s)), height)
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    p.scale(s, s)
    p.setFont(font)
    p.setPen(QColor("white"))
    p.drawText(QPointF(0, (height / s + m.capHeight()) / 2), text)
    p.end()
    return _alpha(img).astype(np.float32)


def _put(out: np.ndarray, glyph: np.ndarray, x: float) -> None:
    """glyph 를 가로로 x 에 (소수 자리까지) 얹는다."""
    i, w = int(x), out.shape[1]
    f = x - i
    for at, k in ((i, 1 - f), (i + 1, f)):
        n = min(glyph.shape[1], w - at)
        if k > 1e-3 and n > 0:
            out[:, at:at + n] += glyph[:, :n] * k


def _smooth(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)
