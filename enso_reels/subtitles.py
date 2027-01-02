"""미리보기와 FFmpeg가 같은 크기로 그린 반투명 글상자를 사용한다."""
from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QTextLayout, QTextOption

from . import panel
from .layout import H, W
from .play import FPS, frame_counts
from .reel_text import Subtitle


def frame_at(segs, t: float) -> int:
    """구간마다 FFmpeg의 실제 시작 장수에 맞춘다. 잘린 곳은 다음 시작 장을 보여 준다."""
    before = 0
    for (a, b), count in zip(segs, frame_counts(segs)):
        if t < b:
            return before + min(max(0, count - 1), max(0, round((t - a) * FPS)))
        before += count
    return before


def _lines(text, font, width):
    """보이는 줄마다 text 의 몇 번째 글자부터 어디까지인지."""
    option, at = QTextOption(), 0
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    for paragraph in text.split("\n"):
        if not paragraph:
            yield at, at
            at += 1
            continue
        # Qt에서 글자 위치는 UTF-16 단위다. 이모지 다음 줄의 첫 글자도 보존한다.
        raw = paragraph.encode("utf-16-le")
        layout = QTextLayout(paragraph, font)
        layout.setTextOption(option)
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(width)
            a = line.textStart() * 2
            first = at + len(raw[:a].decode("utf-16-le"))
            yield first, first + len(raw[a:a + line.textLength() * 2].decode("utf-16-le"))
        layout.endLayout()
        at += len(paragraph) + 1


def _inks(text: str, marks: tuple) -> tuple[str, list[str]]:
    """글자마다 따로 칠한 색 (없으면 ""). 탭은 빈칸 네 개로 바꾼다."""
    inks = [""] * len(text)
    for a, b, color in marks:
        inks[a:b] = [color] * (min(b, len(text)) - a)
    wide = [4 if c == "\t" else 1 for c in text]
    return text.replace("\t", "    "), [ink for ink, n in zip(inks, wide) for _ in range(n)]


def _runs(inks: list[str]):
    """같은 색으로 이어진 곳마다 (부터, 까지, 색)."""
    a = 0
    for i in range(1, len(inks) + 1):
        if i == len(inks) or inks[i] != inks[a]:
            yield a, i, inks[a]
            a = i


@lru_cache(maxsize=12)
def _image(text: str, size: int, color: str, outline: int, edge: str, shadow: bool, accent: str, marks: tuple) -> QImage:
    font = panel.font(size)
    metrics, (text, inks) = QFontMetricsF(font), _inks(text, marks)
    offset = max(3, round(size * 0.08)) if shadow else 0
    pad = outline + offset + 4
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)
    fills: list[tuple[int, str, QPainterPath]] = []         # 줄 번호, 따로 칠한 색, 글자
    last = 0
    for i, (a, b) in enumerate(_lines(text, font, W - 2 * (pad + 26))):
        line, row, runs = text[a:b], QPainterPath(), []
        for x, y, ink in _runs(inks[a:b]) if line else ():
            run = QPainterPath()
            run.addText(QPointF(metrics.horizontalAdvance(line[:x]), 0), font, line[x:y])
            row.addPath(run)
            runs.append((ink, run))
        shift = -row.boundingRect().center().x(), i * size * 1.22
        path.addPath(row.translated(*shift))
        fills += [(i, ink, run.translated(*shift)) for ink, run in runs]
        if line.strip():
            last = i
    rect = path.boundingRect()
    scale = min(1.0, (W - 2 * pad) / max(1, rect.width()), (H - 2 * pad) / max(1, rect.height()))
    w, h = (math.ceil(v * scale / 2) * 2 + 2 * pad for v in (rect.width(), rect.height()))
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(pad, pad)
        p.scale(scale, scale)
        p.translate(-rect.topLeft())

        def stroke(ink):
            if outline:
                p.strokePath(path, QPen(ink, outline * 2, Qt.PenStyle.SolidLine,
                                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if shadow:
            p.save()
            p.translate(offset * 0.7, offset)
            black = QColor(0, 0, 0, 170)
            stroke(black)
            p.fillPath(path, black)
            p.restore()
        stroke(QColor(edge))
        for i, ink, run in fills:
            p.fillPath(run, QColor(ink or (accent if last and i == last else "") or color))
    finally:
        p.end()
    return img


def sprite(q: Subtitle) -> tuple[QRect, QImage]:
    """화면 안에 머물고 색 채널과 어긋나지 않게 짝수 화소로 정렬한다."""
    img = _image(q.text, q.size, q.color, q.outline, q.edge, q.shadow, q.accent, q.marks)
    x = min(W - img.width(), max(0, (q.x - img.width() // 2) // 2 * 2))
    y = min(H - img.height(), max(0, (q.y - img.height() // 2) // 2 * 2))
    return QRect(x, y, img.width(), img.height()), img
