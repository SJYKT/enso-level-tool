"""릴스 화면 미리보기. 인포 창과 영상(osu! 배치에서는 덩어리와 PP 카운터)을 마우스로 옮기고 모서리를 끌어 크기를 바꾼다."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import backdrop, counter, osu_cards, panel, rear, subtitles
from .lang import tr
from .layout import BASIC, BOTH, CARDS, COVERED, FILL, GRID, H, MAX_PANEL, MIN_PANEL, MOVIE, PAGE, PHOTO, PLAY, W, Layout
from .play import FPS, Edit, Play, rec_to_out
from .rolling import Rolling

SNAP = 14               # 가운데·가장자리에 붙는 거리 (릴스 픽셀)
KEEP = 90               # 화면 밖으로 끌어도 이만큼은 남긴다
MIN_VIDEO, MAX_VIDEO = 480, 2200
MIN_TYPE, MAX_TYPE = 0.018, 0.12        # PP 카운터의 글자 크기 (영상 너비의 몇 배)


class Canvas(QWidget):
    edited = Signal()
    clicked = Signal()
    subtitle_selected = Signal(int)
    subtitle_changed = Signal(int)

    def __init__(self, play: Play, lay: Layout):
        super().__init__()
        self.play, self.lay = play, lay
        self.info = panel.Info.of(play, lay)
        edit = Edit.of(play)
        self.segments = edit.segments(play)
        self.subtitles = edit.subtitles
        self.tail_frame: int | None = None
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
        self._rolling = None                # (구간, 구르는 숫자)
        self._grab = None                   # 끄는 중: (무엇, 모서리, 시작점, 처음 값)
        self._moved = False
        self._over = None
        self._snapped = False
        self.setMouseTracking(True)
        self.setMinimumSize(225, 400)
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
        self._movie = None
        self._parts.clear()
        self.under = {PHOTO: QImage(back.photo)} if back and back.photo else {}
        self.update()

    def set_segments(self, segs) -> None:
        self.segments = segs
        self.update()

    def refresh(self) -> None:
        """배치·색·항목이 바뀌었을 때."""
        self.info = panel.Info.of(self.play, self.lay)
        self._rolling = None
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

    def _visible_subtitles(self):
        if self.subtitles:
            n = self.tail_frame if self.tail_frame is not None else subtitles.frame_at(self.segments, self.t)
            for i, q in enumerate(self.subtitles):
                if q.visible(n, FPS):
                    yield i, subtitles.sprite(q)

    def rects(self) -> list[tuple[str, QRectF]]:
        """마우스로 잡을 수 있는 것들 (위에 있는 것부터)."""
        out = [(f"sub{i}", QRectF(r)) for i, (r, _) in self._visible_subtitles()][::-1]
        if self.lay.kind == PAGE:
            if self._counts():
                out.append(("counter", counter.box(self.info, self.lay, self.play)))
            out.append(("stack", panel.stack_rect(self.info, self.lay, self.aspect)))
            return out
        out.append(("panel", panel.panel_rect(self.info, self.lay)))
        if self.lay.kind == BOTH and self.info.cards:
            out.append(("card", QRectF(*self.lay.card_rect(self.aspect))))
        if self.lay.kind != FILL:
            out.append(("video", QRectF(*self.lay.video_rect(self.aspect))))
        return out

    def _counts(self) -> bool:
        """osu! 배치의 PP 카운터가 보이는지."""
        return self.lay.kind == PAGE and self.info.stats and self.lay.shows("counter")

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
        gains = back.gains(lay.dim) if back is not None and lay.backdrop and back.since <= self.t < back.until else {}
        if not gains or min(w, h) < 2:
            return img, src
        w, h = round(w), round(h)
        region = (src.x() / img.width(), src.y() / img.height(), src.width() / img.width(), src.height() / img.height())
        add = 0
        for kind, gain in gains.items():
            if kind == MOVIE and not back.showing_movie(self.play, self.t):
                kind = PHOTO
            pic = self.under.get(kind)
            if pic is None or pic.isNull():
                return img, src
            key = (pic.cacheKey(), w, h, region)
            if self._parts.get(kind, (None,))[0] != key:
                self._parts[kind] = (key, back.picture(pic, kind, self.aspect, region, w, h))
            add = add + backdrop.light(self._parts[kind][1], gain)
        add = back.hide(add, region)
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
            pm = self._pic("cover", (s, self.info.accent.name(), self.info.pill.name()), W * s, H * s,
                           lambda q: q.drawImage(QRectF(0, 0, W * s, H * s), panel.cover_image(self.info, self.play)))
            p.drawPixmap(full, pm, QRectF(pm.rect()))
            if self.guides:
                self._grid(p, k)
            return
        if self._frame is not None:
            self.image, self._frame = self._frame.toImage(), None
        if self._movie is not None:
            self.under[MOVIE], self._movie = self._movie.toImage(), None
        img = self.image
        if lay.kind != FILL:
            r = QRectF(*lay.video_rect(self.aspect, self.info.cards))
            scene = (img, QRectF()) if img.isNull() else self._scene(r.width() * s, r.height() * s, QRectF(img.rect()))
            self._behind(p, s, scene[0])
            p.fillRect(r, QColor("black"))
            if not img.isNull():
                p.drawImage(r, *scene)
        else:
            p.fillRect(full, QColor("black"))
            if not img.isNull():
                p.drawImage(full, *self._scene(W * s, H * s, QRectF(*lay.fill_crop(img.width(), img.height()))))
        if lay.has_profile:
            self._cards(p, s)
        if lay.kind != PAGE:
            self._panel(p, s)
        if panel.stat_items(self.info, lay) or self._counts():
            self._numbers(p, s)
        for _, (rect, picture) in self._visible_subtitles():
            p.drawImage(rect, picture)
        if self.dark > 0:
            p.fillRect(full, QColor(0, 0, 0, int(255 * self.dark)))
        if self.guides:
            self._covered(p, k)
        self._handles(p, k)

    def _panel(self, p: QPainter, s: float) -> None:
        lay, r = self.lay, panel.panel_rect(self.info, self.lay)
        if not panel.apart(self.info, lay, self.aspect):
            panel.draw_panel_shadow(p, self.info, lay)
        key = (s, lay.spot[2], tuple(lay.hide), lay.panel_color, lay.panel_alpha, self.info.accent.name(),
               self.info.pill.name(), lay.kind)

        def draw(q):
            q.scale(s, s)
            q.translate(-r.x(), -r.y())
            panel.draw_panel(q, self.info, lay)
        pm = self._pic("panel", key, r.width() * s, r.height() * s, draw)
        p.drawPixmap(r, pm, QRectF(pm.rect()))

    def _cards(self, p: QPainter, s: float) -> None:
        """osu! 프로필과 비트맵."""
        info, lay = self.info, self.lay
        parts = lay.parts(self.aspect, info.cards) if lay.kind == PAGE else {"profile": lay.card_rect(self.aspect)}
        for name in info.cards:
            r = QRectF(*parts[name])

            def draw(q, name=name, r=r):
                q.scale(s, s)
                q.translate(-r.x(), -r.y())
                osu_cards.draw_card(q, name, info, lay, self.aspect)
            key = (s, r.width(), info.cards, osu_cards.joined(name, info, lay, self.aspect), repr(lay.fonts), repr(info.player if name == "profile" else info.page))
            pm = self._pic(name, key, r.width() * s, r.height() * s, draw)
            p.drawPixmap(r, pm, QRectF(pm.rect()))

    def _behind(self, p: QPainter, s: float, scene: QImage) -> None:
        """영상과 인포 창 뒤. scene = 지금 플레이 화면."""
        lay, info, full, w, h = self.lay, self.info, QRectF(0, 0, W, H), round(W * s), round(H * s)
        what, soft = rear.kind(lay, self.back), rear.sigma(lay.blur) * s
        img = {PLAY: scene, MOVIE: self.under.get(MOVIE)}.get(what)
        if what == MOVIE and not self.back.showing_movie(self.play, self.t):
            img = self.under.get(PHOTO, QImage())
        key = (s, what, lay.blur, lay.shadow, lay.panel_alpha, tuple(lay.hide), tuple(lay.video), tuple(lay.stack), tuple(lay.card), info.cards, lay.kind,
               tuple(lay.spot))

        def shade(q, k):                # 어둡기와 그림자
            q.scale(k, k)
            panel.draw_behind(q, info, lay, self.aspect, what)
        if img is None:                 # 사진, 또는 맵 영상의 첫 장면이 아직 안 나왔을 때
            accent = info.accent.name()
            photo = self._pic("photo", (s, lay.blur, accent), w, h,
                              lambda q: q.drawImage(0, 0, rear.photo(info.cover, info.accent, w, h, soft)))
            pm = self._pic("rear", (key, accent), w, h, lambda q: (q.drawPixmap(0, 0, photo), shade(q, s)))
            p.drawPixmap(full, pm, QRectF(pm.rect()))
        elif img.isNull():
            p.fillRect(full, QColor("black"))
        else:
            img = rear.blurred(img, w, h, soft, rear.gain(lay, self.back) if what == PLAY else 1.0, small=True)
            pm = self._pic("shade", key, img.width(), img.height(), lambda q: shade(q, img.width() / W))
            on = QPainter(img)
            on.drawPixmap(0, 0, pm)
            on.end()
            p.drawImage(full, img)

    def _numbers(self, p: QPainter, s: float) -> None:
        """구르는 숫자나 PP 카운터. 릴스에서 뺀 곳에서는 그때의 값 그대로."""
        segs = self.segments
        if not any(a <= self.t < b for a, b in segs):
            segs = [(self.t, self.t + 1)]
        if self._rolling is None or self._rolling[0] != segs:
            self._rolling = segs, (counter.Counter if self.lay.kind == PAGE else Rolling)(self.info, self.lay, self.play, segs)
        n = self._rolling[1]
        img = n.image(rec_to_out(segs, self.t))
        r = QRectF(n.x, n.y, img.width(), img.height())
        p.drawImage(r, img.scaled(max(1, round(r.width() * s)), max(1, round(r.height() * s)),
                                  Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation))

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
        p.drawText(QRectF(0, H - 34 / k, W, 30 / k), Qt.AlignmentFlag.AlignCenter, tr("인스타 화면에서 가려지는 곳"))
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
        if name.startswith("sub"):
            i = int(name[3:])
            first = self.subtitles[i]
            self._grab = (name, corner, pt, first)
            self.subtitle_selected.emit(i)
            return
        first = self.lay.focus if name == "focus" else list(self.lay.counter if name == "counter" else self._box(name))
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
        if name.startswith("sub"):
            i = int(name[3:])
            rect, _ = subtitles.sprite(first)
            if corner is None:
                x, y = rect.x() + rect.width() / 2 + d.x(), rect.y() + rect.height() / 2 + d.y()
                if abs(x - W / 2) < SNAP:
                    x, self._snapped = W / 2, True
                new = replace(first, x=round(min(W, max(0, x))), y=round(min(H, max(0, y))))
            else:
                dx = d.x() if corner in (1, 2) else -d.x()
                dy = d.y() if corner in (2, 3) else -d.y()
                scale = 1 + 2 * (dx * rect.width() + dy * rect.height()) / (rect.width()**2 + rect.height()**2)
                new = replace(first, size=min(200, max(20, round(first.size * scale))))
            self.subtitles[i] = new
            self.subtitle_changed.emit(i)
            self.update()
            return
        if name == "focus":
            x, _y, w, _h = self.lay.fill_crop(self.play.width, self.play.height)
            room = (self.play.width - w) * W / w if w else 0
            if room > 0:
                self.lay.focus = min(1.0, max(0.0, first - d.x() / room))
        elif name == "counter":
            self._count_moved(corner, first, d)
        elif corner is None:
            self._move(name, first, d)
        else:
            self._resize(name, corner, first, d)
        self.update()
        self.edited.emit()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        subtitle = self._grab and self._grab[0].startswith("sub")
        moved, self._grab, self._moved = self._moved, None, False
        self.update()
        if not moved and not subtitle and QRectF(0, 0, W, H).contains(self._to_reel(e.position())):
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
        if name == "stack":
            if not self.lay.stack:              # 가운데에 저절로 놓이던 것을 처음 잡았다
                r = panel.stack_rect(self.info, self.lay, self.aspect)
                self.lay.stack = [round(r.x()), round(r.y()), round(r.width())]
            return self.lay.stack
        if name == "card":
            if not self.lay.card:
                self.lay.card = list(self.lay.card_rect(self.aspect)[:3])
            return self.lay.card
        return self.lay.spot if name == "panel" else self.lay.video

    def _ratio(self, name: str) -> float:
        """높이 / 너비."""
        if name == "stack":
            r = panel.stack_rect(self.info, self.lay, self.aspect)
            return r.height() / r.width()
        if name == "card":
            return CARDS["profile"]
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
        if name != "panel" and abs(new - W) < SNAP * 2:
            new = W
        box = self._box(name)
        box[2] = new
        box[0] = x if corner in (1, 2) else round(x + w - new)
        box[1] = y if corner in (2, 3) else round(y + (w - new) * q)
        if name != "panel" and new == W and abs(box[0]) < SNAP * 2:
            box[0] = 0

    def _count_moved(self, corner: int | None, first: list, d: QPointF) -> None:
        """PP 카운터는 영상 안의 자리로 적어 둔다 (영상을 옮기거나 키우면 따라가게)."""
        _x, _y, vw, vh = self.lay.video_rect(self.aspect, self.info.cards)
        x, y, size = first
        if corner is None:
            self.lay.counter = [min(0.94, max(-0.02, x + d.x() / vw)), min(0.94, max(-0.02, y + d.y() / vh)), size]
            return
        self.lay.counter = list(first)
        r = counter.box(self.info, self.lay, self.play)
        dx, dy = d.x() if corner in (1, 2) else -d.x(), d.y() if corner in (2, 3) else -d.y()
        k = 1 + (dx * r.width() + dy * r.height()) / (r.width() ** 2 + r.height() ** 2)
        k = min(MAX_TYPE, max(MIN_TYPE, size * k)) / size
        self.lay.counter = [x + (r.width() * (1 - k) / vw if corner in (0, 3) else 0),
                            y + (r.height() * (1 - k) / vh if corner in (0, 1) else 0), size * k]
