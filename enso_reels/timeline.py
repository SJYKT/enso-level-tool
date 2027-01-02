"""편집 창 아래의 시간 막대: 파형, 처음·끝 손잡이, 빼는 곳, 재생 위치."""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .play import LATENCY, Edit, Play
from .ui import ACCENT, clock_text

RULER = 20
GRIP = 9                # 손잡이 너비
MIN_KEEP = 0.5          # 처음과 끝 사이 최소 길이 (초)
WAVE_RATE = 200         # 파형: 1초에 점 200개


def envelope(path: str) -> np.ndarray:
    """소리 파일 → 1초에 200개짜리 크기 (0~1)."""
    from enso_tool import media
    r = media._run([media._bin("ffmpeg"), "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "8000",
                    "-f", "s16le", "-"])
    a = np.abs(np.frombuffer(r.stdout, np.int16).astype(np.float32)) / 32768
    n = 8000 // WAVE_RATE
    a = a[:len(a) // n * n].reshape(-1, n).max(axis=1) if len(a) >= n else np.zeros(1, np.float32)
    top = float(np.percentile(a, 99.5)) or 1.0
    return np.minimum(1.0, a / max(top, 1e-3))


class Timeline(QWidget):
    seek = Signal(float)
    changed = Signal()
    selection_changed = Signal()

    def __init__(self, play: Play, edit: Edit):
        super().__init__()
        self.play, self.edit = play, edit
        self.wave: np.ndarray | None = None
        self.t = 0.0
        self.selection: tuple[float, float] | None = None
        self.view = (0.0, max(1.0, play.duration))      # 지금 보이는 시간 범위
        self._grab = None
        self._press: QPointF | None = None
        self.setMouseTracking(True)
        self.setMinimumHeight(RULER + 74)
        self.setMaximumHeight(RULER + 74)

    def sizeHint(self) -> QSize:
        return QSize(800, RULER + 74)

    # ------------------------------------------------------------ 시간 ↔ 화면
    def x(self, t: float) -> float:
        a, b = self.view
        return GRIP + (t - a) / (b - a) * (self.width() - 2 * GRIP)

    def time(self, x: float) -> float:
        a, b = self.view
        return min(self.play.duration, max(0.0, a + (x - GRIP) / max(1, self.width() - 2 * GRIP) * (b - a)))

    def set_time(self, t: float, follow: bool = False) -> None:
        self.t = t
        a, b = self.view
        if follow and not a <= t <= b:
            self._set_view(t, t + (b - a))
        self.update()

    def _set_view(self, a: float, b: float) -> None:
        full = max(1.0, self.play.duration)
        w = min(full, max(2.0, b - a))
        a = min(full - w, max(0.0, a))
        self.view = (a, a + w)
        self.update()

    def show_all(self) -> None:
        self._set_view(0.0, self.play.duration)

    # ------------------------------------------------------------ 구간 바꾸기
    def set_selection(self, sel) -> None:
        self.selection = sel
        self.selection_changed.emit()
        self.update()

    def cut_selection(self) -> None:
        if self.selection:
            self.edit.cuts = merge([*self.edit.cuts, list(self.selection)])
            self.set_selection(None)
            self.changed.emit()

    def keep_selection(self) -> None:
        if self.selection and self.selection[1] - self.selection[0] >= MIN_KEEP:
            self.edit.start, self.edit.end = self.selection
            self.set_selection(None)
            self.changed.emit()

    def restore_at(self, t: float) -> bool:
        """그 자리의 빼기를 되돌린다."""
        left = [c for c in self.edit.cuts if not c[0] <= t <= c[1]]
        if len(left) == len(self.edit.cuts):
            return False
        self.edit.cuts = left
        self.changed.emit()
        self.update()
        return True

    # ------------------------------------------------------------ 그리기
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        body = QRectF(0, RULER, w, h - RULER)
        path = QPainterPath()
        path.addRoundedRect(body, 9, 9)
        p.fillPath(path, QColor("#171a24"))
        p.save()
        p.setClipPath(path)
        a, b = self.x(self.edit.start), self.x(self.edit.end)
        p.fillRect(QRectF(a, RULER, b - a, h - RULER), QColor(122, 162, 255, 38))
        self._draw_wave(p, a, b)
        for x0, x1 in ((0, a), (b, w)):
            p.fillRect(QRectF(x0, RULER, max(0, x1 - x0), h - RULER), QColor(15, 17, 24, 175))
        for c0, c1 in self.edit.cuts:
            r = QRectF(self.x(c0), RULER, self.x(c1) - self.x(c0), h - RULER)
            p.fillRect(r, QColor(15, 17, 24, 205))
            p.fillRect(r, QColor(255, 90, 110, 40))
            p.setPen(QPen(QColor(255, 122, 138), 1.4))
            p.drawLine(r.topLeft(), r.bottomLeft())
            p.drawLine(r.topRight(), r.bottomRight())
        for c0, c1 in self.play.pauses:         # 일시정지한 동안은 항상 빠진다
            p.fillRect(QRectF(self.x(c0 + LATENCY), RULER, self.x(c1) - self.x(c0), h - RULER), QColor(15, 17, 24, 225))
        if self.selection:
            r = QRectF(self.x(self.selection[0]), RULER, self.x(self.selection[1]) - self.x(self.selection[0]),
                       h - RULER)
            p.fillRect(r, QColor(255, 255, 255, 52))
            p.setPen(QPen(QColor(255, 255, 255, 200), 1.2))
            p.drawRect(r)
        p.restore()
        self._draw_ruler(p)
        p.setPen(Qt.PenStyle.NoPen)
        for x, left in ((a, True), (b, False)):
            r = QRectF(x - GRIP if left else x, RULER, GRIP, h - RULER)
            p.setBrush(QColor(ACCENT))
            p.drawRoundedRect(r, 4, 4)
            p.setBrush(QColor("#0b0d16"))
            p.drawRoundedRect(QRectF(r.center().x() - 1, r.center().y() - 9, 2, 18), 1, 1)
        x = self.x(self.t)
        p.setPen(QPen(QColor("white"), 2))
        p.drawLine(QPointF(x, RULER - 4), QPointF(x, h))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        p.drawPolygon(QPolygonF([QPointF(x - 5, RULER - 10), QPointF(x + 5, RULER - 10), QPointF(x, RULER - 3)]))

    def _draw_wave(self, p: QPainter, a: float, b: float) -> None:
        if self.wave is None:
            return
        mid, half = RULER + (self.height() - RULER) / 2, (self.height() - RULER) / 2 - 8
        n = self.width() // 2
        edges = np.array([self.time(i * 2) for i in range(n + 1)]) * WAVE_RATE
        tops = [QPointF(0, mid)]
        for i in range(n):
            j = int(edges[i])
            k = max(j + 1, int(edges[i + 1]))
            v = float(self.wave[j:k].max()) if j < len(self.wave) else 0.0
            tops.append(QPointF(i * 2, mid - max(0.6, v * half)))
        low = [QPointF(q.x(), 2 * mid - q.y()) for q in reversed(tops)]
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(140, 172, 255, 205))
        p.drawPolygon(QPolygonF(tops + low))

    def _draw_ruler(self, p: QPainter) -> None:
        a, b = self.view
        step = next((s for s in (0.5, 1, 2, 5, 10, 15, 30, 60, 120) if (b - a) / s <= self.width() / 62), 300)
        f = self.font()
        f.setPixelSize(11)
        p.setFont(f)
        for i in range(math.ceil(a / step), int(b / step) + 1):
            t = i * step
            x = self.x(t)
            p.setPen(QColor("#6b7288"))
            p.drawLine(QPointF(x, RULER - 5), QPointF(x, RULER - 1))
            text = clock_text(t) if step >= 1 else f"{clock_text(int(t))}{'.5' if t % 1 else ''}"
            left = min(self.width() - 60, max(0, x - 30))
            side = Qt.AlignmentFlag.AlignLeft if left > x - 30 else Qt.AlignmentFlag.AlignRight if left < x - 30 \
                else Qt.AlignmentFlag.AlignHCenter
            p.drawText(QRectF(left, 0, 60, RULER - 5), side | Qt.AlignmentFlag.AlignVCenter, text)
        if self.play.clear is not None:
            x = self.x(self.play.clear)
            p.setPen(QPen(QColor("#5ad19a"), 1.5))
            p.drawLine(QPointF(x, RULER), QPointF(x, self.height()))

    # ------------------------------------------------------------ 마우스
    def _hit(self, x: float):
        a, b = self.x(self.edit.start), self.x(self.edit.end)
        if a - GRIP - 3 <= x <= a + 4:
            return "start"
        if b - 4 <= x <= b + GRIP + 3:
            return "end"
        if self.selection:
            for i in (0, 1):
                if abs(x - self.x(self.selection[i])) <= 5:
                    return "sel", i
        for n, c in enumerate(self.edit.cuts):
            for i in (0, 1):
                if abs(x - self.x(c[i])) <= 5:
                    return "cut", n, i
        return None

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        self._press = e.position()
        self._grab = self._hit(e.position().x()) if e.position().y() >= RULER else "ruler"
        if self._grab == "ruler":
            self.seek.emit(self.time(e.position().x()))

    def mouseMoveEvent(self, e) -> None:
        x = e.position().x()
        if self._press is None:
            hit = self._hit(x) if e.position().y() >= RULER else None
            self.setCursor(Qt.CursorShape.SizeHorCursor if hit else Qt.CursorShape.ArrowCursor)
            return
        t, g, ed = self.time(x), self._grab, self.edit
        if g == "ruler":
            self.seek.emit(t)
        elif g == "start":
            ed.start = min(t, ed.end - MIN_KEEP)
            self.seek.emit(ed.start)
            self.changed.emit()
        elif g == "end":
            ed.end = max(t, ed.start + MIN_KEEP)
            self.seek.emit(ed.end)
            self.changed.emit()
        elif isinstance(g, tuple) and g[0] == "sel":
            other = self.selection[1 - g[1]]
            self._grab = ("sel", 1 if t >= other else 0)
            self.set_selection((min(t, other), max(t, other)))
        elif isinstance(g, tuple):
            c = ed.cuts[g[1]]
            c[g[2]] = min(t, c[1] - 0.05) if g[2] == 0 else max(t, c[0] + 0.05)
            self.seek.emit(c[g[2]])
            self.changed.emit()
        elif abs(x - self._press.x()) > 4:
            u = self.time(self._press.x())
            self.set_selection((min(t, u), max(t, u)))
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        still = abs(e.position().x() - self._press.x()) <= 4
        if self._grab is None and still:            # 그냥 누르면 재생 위치 옮기기
            self.set_selection(None)
            self.seek.emit(self.time(e.position().x()))
        if isinstance(self._grab, tuple) and self._grab[0] == "cut":
            self.edit.cuts = merge(self.edit.cuts)
            self.changed.emit()
        self._press = self._grab = None
        self.update()

    def mouseDoubleClickEvent(self, e) -> None:
        if e.position().y() >= RULER:
            self.restore_at(self.time(e.position().x()))

    def wheelEvent(self, e) -> None:
        """돌리면 커서 자리를 중심으로 확대, Shift 와 함께 돌리면 옆으로."""
        a, b = self.view
        step = (e.angleDelta().y() or e.angleDelta().x()) / 120
        if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            d = -step * (b - a) * 0.12
            self._set_view(a + d, b + d)
        else:
            c = self.time(e.position().x())
            k = 0.8 ** step
            self._set_view(c - (c - a) * k, c + (b - c) * k)
        e.accept()


def merge(cuts) -> list[list[float]]:
    """겹치거나 붙은 구간은 하나로."""
    out: list[list[float]] = []
    for a, b in sorted([min(c), max(c)] for c in cuts):
        if out and a <= out[-1][1] + 0.02:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out
