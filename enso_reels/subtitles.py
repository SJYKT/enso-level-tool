"""미리보기와 FFmpeg가 같은 크기로 그린 반투명 글상자를 사용한다."""
from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QTextLayout, QTextOption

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
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    for paragraph in text.expandtabs(4).split("\n"):
        if not paragraph:
            yield ""
            continue
        # Qt에서 글자 위치는 UTF-16 단위다. 이모지 다음 줄의 첫 글자도 보존한다.
        raw = paragraph.encode("utf-16-le")
        layout = QTextLayout(paragraph, font)
        layout.setTextOption(option)
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(width)
            a = line.textStart() * 2
            yield raw[a:a + line.textLength() * 2].decode("utf-16-le")
        layout.endLayout()


@lru_cache(maxsize=12)
def _image(text: str, size: int, color: str, outline: int, edge: str, shadow: bool, accent: str) -> QImage:
    font = panel.font(size)
    offset = max(3, round(size * 0.08)) if shadow else 0
    pad = outline + offset + 4
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)
    last = None
    for i, line in enumerate(_lines(text, font, W - 2 * (pad + 26))):
        row = QPainterPath()
        row.addText(QPointF(), font, line)
        row = row.translated(-row.boundingRect().center().x(), i * size * 1.22)
        if i and line.strip():
            last = row
        path.addPath(row)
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
        p.fillPath(path, QColor(color))
        if accent and last is not None:
            p.fillPath(last, QColor(accent))
    finally:
        p.end()
    return img


def sprite(q: Subtitle) -> tuple[QRect, QImage]:
    """화면 안에 머물고 색 채널과 어긋나지 않게 짝수 화소로 정렬한다."""
    img = _image(q.text, q.size, q.color, q.outline, q.edge, q.shadow, q.accent)
    x = min(W - img.width(), max(0, (q.x - img.width() // 2) // 2 * 2))
    y = min(H - img.height(), max(0, (q.y - img.height() // 2) // 2 * 2))
    return QRect(x, y, img.width(), img.height()), img
