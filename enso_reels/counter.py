"""osu! 배치에서 플레이 위에 얹는 PP 카운터와 그 아래의 100·50·놓친 수. 릴스와 편집 창 미리보기가 같은 그림을 쓴다."""
from __future__ import annotations

import bisect
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter

from . import osu_cards, panel
from .layout import Layout
from .panel import Info
from .play import Play, rec_to_out, stat_changes
from .rolling import Count, _alpha

SMALL = 0.58            # 아랫줄 글자 크기 (PP 의 몇 배)
GONE = 0.3              # 결과 화면이 뜨면 이만큼(초) 동안 사라진다 (거기에는 PP 가 따로 나온다)
SHADE = 0.8             # 글자 둘레 그림자의 진하기
WEIGHT = 700


def _size(layout: Layout, width: float) -> float:
    return max(8.0, layout.counter[2] * width)


def _places(play: Play) -> int:
    return max(3, len(str(max((int(e[9]) for e in play.events), default=0))), len(str(int(play.result.get("dp", 0) or 0))))


def box(info: Info, layout: Layout, play: Play) -> QRectF:
    """카운터가 놓이는 곳 (릴스 화면). 그림자가 번지는 자리는 빼고."""
    x, y, w, h = layout.video_rect(play.aspect, info.cards)
    px = _size(layout, w)
    wide = _cell(px) * _places(play) + QFontMetricsF(osu_cards.font(px, WEIGHT)).horizontalAdvance("pp")
    return QRectF(x + layout.counter[0] * w, y + layout.counter[1] * h, wide, px * (0.78 + 0.5 + SMALL * 0.78))


def _cell(px: float) -> float:
    m = QFontMetricsF(osu_cards.font(px, WEIGHT))
    return max(m.horizontalAdvance(c) for c in "0123456789") * 0.9          # 4 만 유난히 넓다


class Counter:
    """릴스 한 편의 카운터. x, y 는 릴스 화면에서 놓을 곳, draw(t) 는 릴스 시간 t 의 그림 (높이, 너비, RGBA)."""
    rgba = True

    def __init__(self, info: Info, layout: Layout, play: Play, segs):
        r = box(info, layout, play)
        px = _size(layout, layout.video_rect(play.aspect, info.cards)[2])
        self.pad = math.ceil(px * 0.3)
        self.x, self.y = (int((v - self.pad) // 2) * 2 for v in (r.x(), r.y()))
        self.w, self.h = (math.ceil((v + 2 * self.pad) / 2) * 2 for v in (r.width(), r.height()))
        self.wide = r.width()
        changes = stat_changes(play, segs)
        self.times = [t for t, _ in changes]
        self.stats = [s for _, s in changes]
        self.count = Count(self.times, [s.dp for s in self.stats])
        cleared = play.clear is not None and segs and play.clear < segs[-1][1]
        self.clear = rec_to_out(segs, play.clear) if cleared else math.inf
        self.big = _Type(px, self.pad)
        self.small = _Type(px * SMALL, self.pad)
        self.lines = self.pad + px * 0.78, self.pad + px * (0.78 + 0.5 + SMALL * 0.78)
        self.out = np.zeros((self.h, self.w, 4), np.uint8)
        self.last = None

    @property
    def size(self) -> tuple[int, int]:
        return self.w, self.h

    def draw(self, t: float) -> np.ndarray:
        """릴스 시간 t 의 그림. 다음에 부를 때까지만 쓴다."""
        i = max(0, bisect.bisect_right(self.times, t + 1e-6) - 1)
        seen = min(1.0, max(0.0, 1 - (t - self.clear) / GONE))
        key = str(round(self.count.at(t))), self.stats[i].counts[1:4], round(seen, 3)
        if key == self.last:
            return self.out
        self.last = key
        ink, shade = np.zeros((self.h, self.w), np.float32), np.zeros((self.h, self.w), np.float32)
        x = self.pad
        for c in key[0]:
            x += self.big.put(ink, shade, c, x, self.lines[0])
        self.big.put(ink, shade, "pp", x, self.lines[0])
        for n, at in zip(key[1], (0, 0.5, 1)):
            text = str(n)
            wide = len(text) * self.small.cell
            x = self.pad + (self.wide - wide) * at
            for c in text:
                x += self.small.put(ink, shade, c, x, self.lines[1])
        a = ink + np.minimum(1, shade) * SHADE * (1 - ink)
        self.out[..., :3] = (255 * ink / np.maximum(a, 1e-6) + 0.5)[..., None]
        self.out[..., 3] = a * seen * 255 + 0.5
        return self.out

    def image(self, t: float) -> QImage:
        px = self.draw(t)
        return QImage(px.data, self.w, self.h, self.w * 4, QImage.Format.Format_RGBA8888).copy()


class _Type:
    """한 크기의 글자들: 글자와 그 둘레 그림자를 미리 그려 둔다. 숫자는 너비가 다 같다."""

    def __init__(self, px: float, pad: int):
        from PIL import Image, ImageFilter
        self.pad, self.cell, font = pad, _cell(px), osu_cards.font(px, WEIGHT)
        m = QFontMetricsF(font)
        self.up = math.ceil(px) + pad
        self.glyphs = {}
        for text in (*"0123456789", "pp"):
            own = m.horizontalAdvance(text)
            wide = self.cell if len(text) == 1 else own
            img = panel.transparent(math.ceil(wide) + 2 * pad, self.up + math.ceil(px * 0.3) + pad)
            p = QPainter(img)
            p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
            p.setFont(font)
            p.setPen(QColor("white"))
            p.drawText(QPointF(pad + (wide - own) / 2, self.up), text)
            p.end()
            ink = _alpha(img).copy()
            soft = np.asarray(Image.fromarray(ink).filter(ImageFilter.GaussianBlur(max(1.2, px * 0.075))), np.float32) / 255
            self.glyphs[text] = ink.astype(np.float32) / 255, np.minimum(1, soft * 1.7), wide

    def put(self, ink: np.ndarray, shade: np.ndarray, text: str, x: float, y: float) -> float:
        """글자를 x 에서 y 줄에 세우고 너비를 돌려준다."""
        glyph, soft, wide = self.glyphs[text]
        left, top = round(x) - self.pad, round(y) - self.up
        y0, x0 = max(0, -top), max(0, -left)
        h, w = min(glyph.shape[0], ink.shape[0] - top) - y0, min(glyph.shape[1], ink.shape[1] - left) - x0
        if h > 0 and w > 0:
            at = slice(top + y0, top + y0 + h), slice(left + x0, left + x0 + w)
            part = slice(y0, y0 + h), slice(x0, x0 + w)
            np.maximum(ink[at], glyph[part], out=ink[at])
            shade[at] += soft[part]
        return wide
