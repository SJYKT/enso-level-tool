"""릴스 화면 미리보기. 인포 창과 영상을 마우스로 옮기고 모서리를 끌어 크기를 바꾼다."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import backdrop, panel
from .layout import BASIC, COVERED, FILL, GRID, H, MAX_PANEL, MIN_PANEL, W, Layout
from .play import Play

SNAP = 14               # 가운데·가장자리에 붙는 거리 (릴스 픽셀)
KEEP = 90               # 화면 밖으로 끌어도 이만큼은 남긴다
MIN_VIDEO, MAX_VIDEO = 480, 2200


class Canvas(QWidget):
    edited = Signal()
    clicked = Signal()

    def __init__(self, play: Play, lay: Layout):
        super().__init__()
        self.play, self.lay = play, lay
        self.info = panel.Info.of(play, lay)
        self.image = QImage()               # 지금 장면
        self.back: backdrop.Backdrop | None = None      # 뒤에 깔 배경
        self.under: dict[str, QImage] = {}              # 배경 그림: 사진, 영상의 지금 장면
        self.t = 0.0
        self.dark = 0.0
        self.guides = True
        self.cover = False
        self._frame = self._movie = None
        self._pics: dict[str, tuple] = {}   # 이름 → (열쇠, 그림)
        self._parts: dict[str, tuple] = {}  # 배경 그림에서 보이는 곳만 화면 크기로: 종류 → (열쇠, 그림)
        self._grab = None                   # 끄는 중: (무엇, 모서리, 시작점, 처음 값)
        self._moved = False
        self._over = None
        self._snapped = False
        self.setMouseTracking(True)
        self.setMinimumSize(270, 480)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self) -> QSize:
        return QSize(405, 720)

    # ------------------------------------------------------------ 바뀐 것 받기
    def set_frame(self, frame, t: float) -> None:
        self._frame, self.t = frame, t
        self.update()

    def set_movie(self, frame, _t: float) -> None:
        self._movie = frame
        self.update()

    def set_back(self, back: backdrop.Backdrop | None) -> None:
        self.back = back
        self.under = {backdrop.PHOTO: QImage(back.photo)} if back and back.photo else {}
        self.update()

    def refresh(self) -> None:
        """배치·색·항목이 바뀌었을 때."""
        self.info = panel.Info.of(self.play, self.lay)
        self.update()

    # ------------------------------------------------------------ 좌표
    def _fit(self) -> tuple[float, float, float]:
        k = min(self.width() / W, self.height() / H)
        return k, (self.width() - W * k) / 2, (self.height() - H * k) / 2

    def _to_reel(self, pos) -> QPointF:
        k, ox, oy = self._fit()
        return QPointF((pos.x() - ox) / k, (pos.y() - oy) / k)

    @property
    def aspect(self) -> float:
        return self.play.aspect

    def rects(self) -> list[tuple[str, QRectF]]:
        """마우스로 잡을 수 있는 것들 (위에 있는 것부터)."""
        out = [("panel", panel.panel_rect(self.info, self.lay))]
        if self.lay.kind == BASIC:
            out.append(("video", QRectF(*self.lay.video_rect(self.aspect))))
        return out

    def _hit(self, pt: QPointF):
        """(무엇, 모서리 번호 또는 None)."""
        k = self._fit()[0]
        near = 13 / k
        for name, r in self.rects():
            for i, c in enumerate((r.topLeft(), r.topRight(), r.bottomRight(), r.bottomLeft())):
                if abs(pt.x() - c.x()) < near and abs(pt.y() - c.y()) < near:
                    return name, i
        for name, r in self.rects():
            if r.contains(pt):
                return name, None
        if self.lay.kind == FILL and QRectF(0, 0, W, H).contains(pt):
            return "focus", None
        return None

    # ------------------------------------------------------------ 그리기
    def _pic(self, name: str, key, w: float, h: float, draw) -> QPixmap:
        """바뀔 때만 다시 그리는 그림 (화면 해상도로)."""
        old = self._pics.get(name)
        if old is not None and old[0] == key:
            return old[1]
        pm = QPixmap(max(1, round(w)), max(1, round(h)))
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                         | QPainter.RenderHint.SmoothPixmapTransform)
        draw(p)
        p.end()
        self._pics[name] = (key, pm)
        return pm

    def _scene(self, w: float, h: float, src: QRectF) -> tuple[QImage, QRectF]:
        """지금 장면(src 부분)을 화면에 w x h 로 그릴 그림. 배경을 깔 때는 그 크기로 미리 섞는다."""
        img, lay, back = self.image, self.lay, self.back
        if self._movie is not None:
            self.under[backdrop.MOVIE], self._movie = self._movie.toImage(), None
        if back is None or not lay.backdrop or self.t >= back.until or min(w, h) < 2:
            return img, src
        w, h = round(w), round(h)
        region = (src.x() / img.width(), src.y() / img.height(), src.width() / img.width(), src.height() / img.height())
        add = 0
        for kind, gain in back.gains(lay.dim).items():
            pic = self.under.get(kind)
            if pic is None or pic.isNull():
                return img, src
            key = (pic.cacheKey(), w, h, region)
            if self._parts.get(kind, (None,))[0] != key:
                self._parts[kind] = (key, backdrop.cut(pic, back.part(kind, pic.width(), pic.height(), self.aspect, region),
                                                       w, h))
            add = add + backdrop.light(self._parts[kind][1], gain)
        out = backdrop.cut(img, src, w, h)
        backdrop.mix(out, add, back.shown)
        return out, QRectF(0, 0, w, h)

    def paintEvent(self, _e) -> None:
        k, ox, oy = self._fit()
        s = k * self.devicePixelRatioF()
        full = QRectF(0, 0, W, H)
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                         | QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(ox, oy)
        p.scale(k, k)
        p.setClipRect(full)
        lay = self.lay
        if self.cover:
            pm = self._pic("cover", (s, lay.accent), W * s, H * s,
                           lambda q: q.drawImage(QRectF(0, 0, W * s, H * s), panel.cover_image(self.info, self.play)))
            p.drawPixmap(full, pm, QRectF(pm.rect()))
            if self.guides:
                self._grid(p, k)
            return
        if self._frame is not None:
            self.image, self._frame = self._frame.toImage(), None
        img = self.image
        if lay.kind == BASIC:
            bg = self._pic("bg", (s, self.info.accent.name()), W * s, H * s,
                           lambda q: q.drawImage(QRectF(0, 0, W * s, H * s), panel.background(self.info, lay)))
            p.drawPixmap(full, bg, QRectF(bg.rect()))
            r = QRectF(*lay.video_rect(self.aspect))
            p.fillRect(r, QColor("black"))
            if not img.isNull():
                p.drawImage(r, *self._scene(r.width() * s, r.height() * s, QRectF(img.rect())))
        else:
            p.fillRect(full, QColor("black"))
            if not img.isNull():
                p.drawImage(full, *self._scene(W * s, H * s, QRectF(*lay.fill_crop(img.width(), img.height()))))
        r = panel.panel_rect(self.info, lay)
        kind = lay.kind
        key = (s, lay.panel[kind][2], tuple(lay.hide), lay.panel_color, lay.panel_alpha, self.info.accent.name(), kind)

        def draw(q):
            q.scale(s, s)
            q.translate(-r.x(), -r.y())
            panel.draw_panel(q, self.info, lay)
        pm = self._pic("panel", key, r.width() * s, r.height() * s, draw)
        p.drawPixmap(r, pm, QRectF(pm.rect()))
        cleared = self.play.clear is not None and self.t >= self.play.clear
        panel.draw_stats(p, self.info, lay, self.play.stat_at(self.t), cleared)
        if self.dark > 0:
            p.fillRect(full, QColor(0, 0, 0, int(255 * self.dark)))
        if self.guides:
            self._covered(p, k)
        self._handles(p, k)

    def _covered(self, p: QPainter, k: float) -> None:
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        for r in COVERED:
            p.fillRect(QRectF(*r), QColor(255, 90, 110, 30))
        p.setPen(QPen(QColor(255, 120, 135, 190), 1.2 / k, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(0, 270), QPointF(W, 270))
        p.drawPolyline([QPointF(0, 1250), QPointF(850, 1250), QPointF(850, 1000), QPointF(W, 1000)])
        f = panel.font(12 / k, False)
        p.setFont(f)
        p.setPen(QColor(255, 190, 198, 235))
        p.drawText(QRectF(0, H - 34 / k, W, 30 / k), Qt.AlignmentFlag.AlignCenter, "인스타 화면에서 가려지는 곳")
        p.restore()

    def _grid(self, p: QPainter, k: float) -> None:
        """프로필 격자에 보이는 가운데 3:4."""
        g = QRectF(*GRID)
        p.fillRect(QRectF(0, 0, W, g.top()), QColor(0, 0, 0, 110))
        p.fillRect(QRectF(0, g.bottom(), W, H - g.bottom()), QColor(0, 0, 0, 110))
        p.setPen(QPen(QColor(255, 255, 255, 150), 1.2 / k, Qt.PenStyle.DashLine))
        p.drawLine(g.topLeft(), g.topRight())
        p.drawLine(g.bottomLeft(), g.bottomRight())

    def _handles(self, p: QPainter, k: float) -> None:
        name = self._grab[0] if self._grab else (self._over or [None])[0]
        for n, r in self.rects():
            if n != name:
                continue
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(122, 162, 255), 1.6 / k))
            p.drawRect(r)
            p.setBrush(QColor("white"))
            for c in (r.topLeft(), r.topRight(), r.bottomRight(), r.bottomLeft()):
                p.drawEllipse(c, 5 / k, 5 / k)
        if self._grab and self._snapped:
            p.setPen(QPen(QColor(255, 255, 255, 170), 1 / k, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(W / 2, 0), QPointF(W / 2, H))

    # ------------------------------------------------------------ 마우스
    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton or self.cover:
            return
        pt = self._to_reel(e.position())
        hit = self._hit(pt)
        self._moved = False
        if hit is None:
            return
        name, corner = hit
        first = {"panel": lambda: list(self.lay.panel[self.lay.kind]), "video": lambda: list(self.lay.video),
                 "focus": lambda: self.lay.focus}[name]()
        self._grab = (name, corner, pt, first)

    def mouseMoveEvent(self, e) -> None:
        pt = self._to_reel(e.position())
        if self._grab is None:
            hit = None if self.cover else self._hit(pt)
            if hit != self._over:
                self._over = hit
                self.setCursor(self._cursor(hit))
                self.update()
            return
        name, corner, start, first = self._grab
        d = pt - start
        if not self._moved and abs(d.x()) + abs(d.y()) < 5 / self._fit()[0]:
            return
        self._moved = True
        self._snapped = False
        if name == "focus":
            x, _y, w, _h = self.lay.fill_crop(self.play.width, self.play.height)
            room = (self.play.width - w) * W / w if w else 0
            if room > 0:
                self.lay.focus = min(1.0, max(0.0, first - d.x() / room))
        elif corner is None:
            self._move(name, first, d)
        else:
            self._resize(name, corner, first, d)
        self.update()
        self.edited.emit()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        moved, self._grab, self._moved = self._moved, None, False
        self.update()
        if not moved and QRectF(0, 0, W, H).contains(self._to_reel(e.position())):
            self.clicked.emit()

    def leaveEvent(self, _e) -> None:
        self._over = None
        self.update()

    @staticmethod
    def _cursor(hit) -> Qt.CursorShape:
        if hit is None:
            return Qt.CursorShape.ArrowCursor
        name, corner = hit
        if corner is not None:
            return Qt.CursorShape.SizeFDiagCursor if corner in (0, 2) else Qt.CursorShape.SizeBDiagCursor
        return Qt.CursorShape.SizeHorCursor if name == "focus" else Qt.CursorShape.SizeAllCursor

    def _box(self, name: str) -> list:
        return self.lay.panel[self.lay.kind] if name == "panel" else self.lay.video

    def _ratio(self, name: str) -> float:
        """높이 / 너비."""
        return panel.unit_height(self.info, self.lay) / panel.UNIT if name == "panel" else 1 / self.aspect

    def _move(self, name: str, first: list, d: QPointF) -> None:
        _x, _y, w = first
        h = w * self._ratio(name)
        x, y = first[0] + d.x(), first[1] + d.y()
        if abs(x + w / 2 - W / 2) < SNAP:
            x, self._snapped = (W - w) / 2, True
        box = self._box(name)
        box[0] = round(min(W - KEEP, max(KEEP - w, x)))
        box[1] = round(min(H - KEEP, max(KEEP - h, y)))

    def _resize(self, name: str, corner: int, first: list, d: QPointF) -> None:
        """맞은편 모서리는 그대로 두고 크기를 바꾼다."""
        x, y, w = first
        q = self._ratio(name)
        lo, hi = (MIN_PANEL, MAX_PANEL) if name == "panel" else (MIN_VIDEO, MAX_VIDEO)
        dx = d.x() if corner in (1, 2) else -d.x()
        dy = d.y() if corner in (2, 3) else -d.y()
        new = round(min(hi, max(lo, w + (dx if abs(dx) > abs(dy) / q else dy / q))))
        if name == "video" and abs(new - W) < SNAP * 2:
            new = W
        box = self._box(name)
        box[2] = new
        box[0] = x if corner in (1, 2) else round(x + w - new)
        box[1] = y if corner in (2, 3) else round(y + (w - new) * q)
        if name == "video" and new == W and abs(box[0]) < SNAP * 2:
            box[0] = 0
