"""osu! 누리집의 프로필·비트맵 페이지처럼 생긴 카드 둘. 편집 창 미리보기와 만들어지는 영상이 같은 함수를 쓴다 (QPainter).

player 와 page 는 osu_web 이 모아 둔 값이고, 모르는 값은 비어 있다. 그런 칸은 그리지 않는다."""
from __future__ import annotations

import math
import os
import zipfile
from datetime import date
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen)

from . import colors, panel
from .layout import FONTS, PAGE, W, Layout
from .paths import data_file

UNIT = 984.0                            # 카드를 그리는 기준 너비 (누리집의 화소. 실제 너비에 맞춰 통째로 늘린다)
STRIP, DETAIL, STATS, BAR = 52.0, 85.0, 203.0, 60.0     # 프로필 카드: 커버, 이름, 순위와 기록, 맨 아래 줄
PROFILE_H, MAP_H = STRIP + DETAIL + STATS + BAR, 370.0
LEFT, RIGHT = 42.0, 942.0
THICK = 0.03                            # 프로필 글자를 이만큼 (글자 크기의 몇 배) 더 두껍게
CAP = 0.7                               # 큰 글자의 높이 / 글자 크기
PINK, BLUE = 333, 200                   # 누리집이 프로필·비트맵 페이지에 쓰는 색
YELLOW, LIGHT_YELLOW = "#ffcc22", "#ffdd55"

TIERS = {"iron": ("#bab3ab", "#bab3ab"), "bronze": ("#b88f7a", "#855c47"), "silver": ("#e0e0eb", "#a3a3c2"),
         "gold": ("#f0e4a8", "#e0c952"), "platinum": ("#a8f0ef", "#52e0df"), "rhodium": ("#d9f8d3", "#a0cf96"),
         "radiant": ("#97dcff", "#ed82ff"), "lustrous": ("#ffe600", "#ed82ff")}
GRADES = (("SS", "#de31ae", "#eaf4ff"), ("SS", "#de31ae", "#ffdf66"), ("S", "#02b5c3", "#eaf4ff"),
          ("S", "#02b5c3", "#ffdf66"), ("A", "#88da20", "#285c0b"))
STATUS = {"ranked": "RANKED", "approved": "APPROVED", "loved": "LOVED", "qualified": "QUALIFIED", "pending": "PENDING",
          "wip": "WIP", "graveyard": "GRAVEYARD"}


# ------------------------------------------------------------ 글꼴과 색
@lru_cache(maxsize=1)
def _family() -> str:
    """누리집 글꼴과 닮은 둥근 글꼴. 한글·한자·가나는 인포 창의 글꼴로 이어진다."""
    for w in ("Light", "Regular", "Medium", "Bold"):
        QFontDatabase.addApplicationFont(data_file("fonts", f"Quicksand-{w}.ttf"))
    return "Quicksand"


def font(px: float, weight: int = 500) -> QFont:
    f = QFont([_family(), panel.font_family(), "Malgun Gothic", "Yu Gothic UI", "Meiryo", "Noto Sans CJK KR", "Segoe UI Symbol"])
    f.setPixelSize(max(1, round(px)))
    f.setWeight(QFont.Weight(weight))
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def _width(text: str, px: float, weight: int = 500) -> float:
    return QFontMetricsF(font(px, weight)).horizontalAdvance(text)


@lru_cache(maxsize=1)
def _flags() -> dict[str, bytes]:
    with zipfile.ZipFile(data_file("fonts", "flags.zip")) as z:
        return {n: z.read(n) for n in z.namelist() if n.endswith(".png")}


@lru_cache(maxsize=4)
def flag(country: str) -> QImage:
    """나라의 깃발 (두 글자 나라 이름). 모르는 나라면 빈 그림."""
    img = QImage()
    if len(country) == 2 and country.isascii() and country.isalpha():
        name = "-".join(f"{0x1f1e6 + ord(c) - 65:x}" for c in country.upper()) + ".png"
        img.loadFromData(_flags().get(name, b""))
    return img


@lru_cache(maxsize=12)
def _load(path: str, _changed: float) -> QImage:
    return QImage(path)


def picture(path: str) -> QImage:
    return _load(path, os.path.getmtime(path)) if path and os.path.isfile(path) else QImage()


class _Page:
    """누리집 한 쪽의 색과 글자."""

    def __init__(self, p: QPainter, hue: float, thick: float = 0.0):
        self.p, self.hue, self.thick = p, (hue % 360) / 360, thick
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                         | QPainter.RenderHint.SmoothPixmapTransform)

    def hsl(self, s: float, light: float, a: float = 1.0) -> QColor:
        return QColor.fromHslF(self.hue, s / 100, light / 100, a)

    def box(self, x: float, y: float, w: float, h: float, color, r: float = 0.0) -> None:
        self.p.setPen(Qt.PenStyle.NoPen)
        self.p.setBrush(color)
        self.p.drawRoundedRect(QRectF(x, y, w, h), r, r)

    def text(self, x: float, y: float, text: str, px: float, weight: int = 500, color=None, *, align: float = 0.0,
             room: float = 0.0, least: float = 0.72, shadow: bool = False, tier: str = "") -> float:
        """y 는 글자가 서는 줄. align = x 가 글자의 어디인지 (0 왼쪽, 0.5 가운데, 1 오른쪽). room 을 넘으면 줄인다. 너비를 돌려준다."""
        f, color = font(px, weight), color or self.hsl(40, 100)
        w = QFontMetricsF(f).horizontalAdvance(text)
        if room and w > room:
            f = font(max(px * least, px * room / w), weight)
            f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 100)
            text = QFontMetricsF(f).elidedText(text, Qt.TextElideMode.ElideRight, room + 0.5)
            w = QFontMetricsF(f).horizontalAdvance(text)
        x -= w * align
        if shadow or tier or self.thick:
            path = QPainterPath()
            path.addText(QPointF(x, y), f, text)
            if shadow:                  # 사진 위에서도 읽히게
                for width, a in ((4.0, 26), (2.4, 40), (1.2, 60)):
                    self.p.strokePath(path.translated(0, 1), QPen(QColor(0, 0, 0, a), width, Qt.PenStyle.SolidLine,
                                                                  Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            if tier:
                g = QLinearGradient(0, y - px * 0.72, 0, y)
                for at, c in enumerate(TIERS[tier]):
                    g.setColorAt(at, QColor(c))
                color = QBrush(g)
            self.p.fillPath(path, color)
            if self.thick:
                self.p.strokePath(path, QPen(QBrush(color), f.pixelSize() * self.thick, Qt.PenStyle.SolidLine,
                                             Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        else:
            self.p.setFont(f)
            self.p.setPen(color)
            self.p.drawText(QPointF(x, y), text)
        return w


def _cover(p: QPainter, r: QRectF, img: QImage, at: float = 0.5) -> None:
    """그림을 칸에 꽉 채운다. at = 위아래로 넘칠 때 보일 곳 (0 위 ~ 1 아래)."""
    k = max(r.width() / img.width(), r.height() / img.height())
    w, h = r.width() / k, r.height() / k
    src = QRectF((img.width() - w) / 2, (img.height() - h) * at, w, h)
    t = p.transform().m11() * k
    if t < 0.6:                 # 많이 줄일 때는 부드럽게 줄인 그림으로
        out = max(1, round(r.width() * p.transform().m11())), max(1, round(r.height() * p.transform().m11()))
        img = img.copy(src.toAlignedRect()).scaled(*out, Qt.AspectRatioMode.IgnoreAspectRatio,
                                                   Qt.TransformationMode.SmoothTransformation)
        src = QRectF(img.rect())
    p.drawImage(r, img, src)


def _avatar(c: _Page, r: QRectF, img: QImage, radius: float) -> None:
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    p = c.p
    p.save()
    p.setClipPath(path, Qt.ClipOperation.IntersectClip)
    p.fillRect(r, c.hsl(20, 30))
    if img.isNull():
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c.hsl(20, 60))
        p.drawEllipse(r.center() - QPointF(0, r.height() * 0.1), r.width() * 0.19, r.width() * 0.19)
        p.drawEllipse(QPointF(r.center().x(), r.bottom()), r.width() * 0.34, r.height() * 0.3)
    else:
        _cover(p, r, img)
    p.restore()


def joined(name: str, info: panel.Info, layout: Layout, aspect: float) -> tuple[bool, bool]:
    """(위에, 아래에) 다른 것이 붙어 있는지. 붙은 쪽은 모서리가 둥글지 않다."""
    if layout.kind == PAGE:
        names = list(layout.parts(aspect, info.cards))
        return name != names[0], name != names[-1]
    (vx, vy, vw, vh), (x, y, w, _h) = layout.video_rect(aspect), layout.card_rect(aspect)
    return (vx, vy + vh, vw) == (x, y, w), False


def draw_card(p: QPainter, name: str, info: panel.Info, layout: Layout, aspect: float) -> None:
    """카드 하나를 릴스 화면의 제자리에. 덩어리의 바깥쪽 모서리만 둥글다."""
    x, y, w, h = layout.parts(aspect, info.cards)[name] if layout.kind == PAGE else layout.card_rect(aspect)
    above, below = joined(name, info, layout, aspect)
    r, high = panel.ROUND * UNIT / W, {"profile": PROFILE_H, "map": MAP_H}[name]
    shape = QPainterPath()
    shape.setFillRule(Qt.FillRule.WindingFill)
    shape.addRoundedRect(QRectF(0, 0, UNIT, high), r, r)
    if above:
        shape.addRect(QRectF(0, 0, UNIT, r))
    if below:
        shape.addRect(QRectF(0, high - r, UNIT, r))
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(x, y)
    p.scale(w / UNIT, h / high)
    p.setClipPath(shape.simplified(), Qt.ClipOperation.IntersectClip)
    if name == "profile":
        draw_profile(p, info.player, info.folder, layout.fonts)
    else:
        draw_map(p, info.page, info.cover, info.folder)
    p.restore()


# ------------------------------------------------------------ 작은 그림
def _stroke(p: QPainter, color, width: float) -> None:
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))


def _heart(x: float, y: float, s: float) -> QPainterPath:
    path = QPainterPath(QPointF(x, y + s * 0.46))
    path.cubicTo(x - s * 0.9, y - s * 0.1, x - s * 0.42, y - s * 0.68, x, y - s * 0.2)
    path.cubicTo(x + s * 0.42, y - s * 0.68, x + s * 0.9, y - s * 0.1, x, y + s * 0.46)
    return path


def _triangle(x: float, y: float, s: float) -> QPainterPath:
    path = QPainterPath(QPointF(x - s * 0.36, y - s * 0.46))
    path.lineTo(x + s * 0.5, y)
    path.lineTo(x - s * 0.36, y + s * 0.46)
    path.closeSubpath()
    return path


def _icon(p: QPainter, name: str, x: float, y: float, s: float, color) -> None:
    """한 가지 색의 작은 그림. x, y 는 가운데, s 는 크기."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    if name == "person":
        p.drawEllipse(QPointF(x, y - s * 0.24), s * 0.24, s * 0.24)
        path = QPainterPath(QPointF(x - s * 0.44, y + s * 0.5))
        path.cubicTo(x - s * 0.44, y - s * 0.06, x + s * 0.44, y - s * 0.06, x + s * 0.44, y + s * 0.5)
        p.fillPath(path, color)
    elif name == "bell":
        path = QPainterPath(QPointF(x - s * 0.44, y + s * 0.28))
        path.cubicTo(x - s * 0.2, y + s * 0.05, x - s * 0.42, y - s * 0.46, x, y - s * 0.46)
        path.cubicTo(x + s * 0.42, y - s * 0.46, x + s * 0.2, y + s * 0.05, x + s * 0.44, y + s * 0.28)
        path.closeSubpath()
        p.fillPath(path, color)
        p.drawEllipse(QPointF(x, y + s * 0.38), s * 0.12, s * 0.1)
    elif name == "mail":
        r = QRectF(x - s * 0.5, y - s * 0.37, s, s * 0.74)
        path = QPainterPath()
        path.addRoundedRect(r, s * 0.08, s * 0.08)
        flap = QPainterPath(r.topLeft() + QPointF(-1, s * 0.1))
        flap.lineTo(x, y + s * 0.14)
        flap.lineTo(r.right() + 1, r.top() + s * 0.1)
        flap.lineTo(r.right() + 1, r.top() + s * 0.2)
        flap.lineTo(x, y + s * 0.25)
        flap.lineTo(r.left() - 1, r.top() + s * 0.2)
        p.fillPath(path.subtracted(flap), color)
    elif name == "heart":
        p.fillPath(_heart(x, y, s), color)
    elif name == "heart-line":
        _stroke(p, color, s * 0.12)
        p.drawPath(_heart(x, y, s * 0.94))
    elif name == "play":
        p.fillPath(_triangle(x, y, s), color)
    elif name == "play-circle":
        path = QPainterPath()
        path.addEllipse(QPointF(x, y), s * 0.5, s * 0.5)
        p.fillPath(path.subtracted(_triangle(x, y, s * 0.5)), color)
    elif name == "download":
        p.drawRect(QRectF(x - s * 0.12, y - s * 0.5, s * 0.24, s * 0.42))
        path = QPainterPath(QPointF(x - s * 0.36, y - s * 0.1))
        path.lineTo(x + s * 0.36, y - s * 0.1)
        path.lineTo(x, y + s * 0.27)
        p.fillPath(path, color)
        tray = QPainterPath(QPointF(x - s * 0.5, y + s * 0.18))
        for dx, dy in ((-0.26, 0.18), (-0.1, 0.34), (0.1, 0.34), (0.26, 0.18), (0.5, 0.18), (0.5, 0.5), (-0.5, 0.5)):
            tray.lineTo(x + s * dx, y + s * dy)
        p.fillPath(tray, color)
    elif name == "up":
        _stroke(p, color, s * 0.2)
        p.drawPolyline([QPointF(x - s * 0.42, y + s * 0.2), QPointF(x, y - s * 0.22), QPointF(x + s * 0.42, y + s * 0.2)])
    elif name == "video":
        path = QPainterPath()
        path.addRoundedRect(QRectF(x - s * 0.5, y - s * 0.4, s, s * 0.8), s * 0.1, s * 0.1)
        holes = QPainterPath()
        for i in range(3):
            for side in (-0.42, 0.28):
                holes.addRect(QRectF(x + s * side, y + s * (-0.3 + 0.23 * i), s * 0.14, s * 0.14))
        p.fillPath(path.subtracted(holes), color)
    elif name == "picture":
        path = QPainterPath()
        path.addRoundedRect(QRectF(x - s * 0.5, y - s * 0.4, s, s * 0.8), s * 0.1, s * 0.1)
        hill = QPainterPath(QPointF(x - s * 0.38, y + s * 0.28))
        for dx, dy in ((-0.16, 0.0), (0.0, 0.14), (0.18, -0.12), (0.4, 0.28)):
            hill.lineTo(x + s * dx, y + s * dy)
        hill.addEllipse(QPointF(x - s * 0.24, y - s * 0.18), s * 0.1, s * 0.1)
        p.fillPath(path.subtracted(hill), color)


def _basic_icon(p: QPainter, name: str, x: float, y: float, s: float) -> None:
    """길이·BPM·서클·슬라이더 그림: 보라 바탕에 노란 선."""
    p.save()
    p.translate(x, y)
    p.rotate(45)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#441188"))
    p.drawRoundedRect(QRectF(-s * 0.37, -s * 0.37, s * 0.74, s * 0.74), s * 0.2, s * 0.2)
    p.rotate(-45)
    ink = QColor(LIGHT_YELLOW)
    if name == "bpm":
        _stroke(p, ink, s * 0.07)
        p.drawPolygon([QPointF(-s * 0.1, -s * 0.24), QPointF(s * 0.1, -s * 0.24), QPointF(s * 0.2, s * 0.22),
                       QPointF(-s * 0.2, s * 0.22)])
        p.drawLine(QPointF(0, s * 0.12), QPointF(s * 0.2, -s * 0.16))
    else:
        _stroke(p, ink, s * 0.07)
        p.drawEllipse(QPointF(0, 0), s * 0.27, s * 0.27)
        if name == "length":
            p.drawPolyline([QPointF(0, -s * 0.15), QPointF(0, 0), QPointF(s * 0.1, s * 0.07)])
        elif name == "sliders":
            p.drawLine(QPointF(-s * 0.1, 0), QPointF(s * 0.1, 0))
        else:
            p.drawEllipse(QPointF(0, 0), s * 0.13, s * 0.13)
    p.restore()


def _mode_icon(p: QPainter, mode: str, x: float, y: float, s: float, color) -> None:
    """난이도 하나: 그 난이도의 색으로 그린 게임 모드."""
    _stroke(p, color, s * 0.1)
    p.drawEllipse(QPointF(x, y), s * 0.43, s * 0.43)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    if mode == "taiko":
        path = QPainterPath()
        path.addEllipse(QPointF(x, y), s * 0.27, s * 0.27)
        bar = QPainterPath()
        bar.addRect(QRectF(x - s * 0.035, y - s * 0.3, s * 0.07, s * 0.6))
        p.fillPath(path.subtracted(bar), color)
    elif mode == "fruits":
        for dx, dy in ((-0.1, -0.14), (-0.1, 0.14), (0.15, 0.0)):
            p.drawEllipse(QPointF(x + s * dx, y + s * dy), s * 0.09, s * 0.09)
    elif mode == "mania":
        for dx, h in ((-0.16, 0.13), (0.0, 0.23), (0.16, 0.13)):
            p.drawRoundedRect(QRectF(x + s * (dx - 0.045), y - s * h, s * 0.09, s * h * 2), s * 0.045, s * 0.045)
    else:
        p.drawEllipse(QPointF(x, y), s * 0.27, s * 0.27)


def _grade(p: QPainter, i: int, x: float, y: float) -> None:
    """등급 표시 (44 x 22, 가운데가 x, y)."""
    name, back, ink = GRADES[i]
    r = QRectF(x - 22, y - 11, 44, 22)
    shape = QPainterPath()
    shape.addRoundedRect(r, 11, 11)
    p.save()
    p.setClipPath(shape, Qt.ClipOperation.IntersectClip)
    p.fillRect(r, QColor(back))
    for dx, size, a in ((-14, 15, 34), (3, 21, 26), (15, 12, 40)):         # 바탕의 옅은 세모
        t = QPainterPath(QPointF(x + dx, y - size * 0.45))
        t.lineTo(x + dx + size * 0.6, y + size * 0.55)
        t.lineTo(x + dx - size * 0.6, y + size * 0.55)
        p.fillPath(t, QColor(255, 255, 255, a))
    f = font(18, 700)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.4)
    path = QPainterPath()
    path.addText(QPointF(), f, name)
    b = path.boundingRect()
    path.translate(x - b.center().x(), y - b.center().y())
    p.strokePath(path.translated(0, 1), QPen(QColor(0, 0, 0, 40), 1.6))
    p.fillPath(path, QColor(ink))
    p.strokePath(path, QPen(QColor(ink), 0.9))
    p.restore()


def _hexagon(x: float, y: float, r: float) -> QPainterPath:
    """모서리가 둥근 육각형."""
    pts = [QPointF(x + r * math.sin(math.radians(60 * i)), y - r * math.cos(math.radians(60 * i))) for i in range(6)]
    path = QPainterPath()
    for i, a in enumerate(pts):
        before, after = pts[i - 1], pts[(i + 1) % 6]
        start, end = a + (before - a) * 0.24, a + (after - a) * 0.24
        path.lineTo(start) if i else path.moveTo(start)
        path.quadTo(a, end)
    path.closeSubpath()
    return path


# ------------------------------------------------------------ 값
def number(x) -> str:
    return f"{int(x):,}"


def short(x: float, digits: int = 1) -> str:
    """9.20 → 9.2, 4.0 → 4"""
    return f"{x:.{digits}f}".rstrip("0").rstrip(".") if digits else f"{x:.0f}"


def clock(sec: float) -> str:
    s = max(0, int(sec))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def day(text: str) -> str:
    """2016-02-22T… → 22 Feb 2016"""
    try:
        d = date.fromisoformat(str(text)[:10])
    except ValueError:
        return ""
    return f"{d.day} {('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')[d.month - 1]} {d.year}"


def rank_tier(rank: int, percent: float | None) -> str:
    """세계 순위의 색 (누리집과 같은 경계)."""
    if rank <= 100:
        return "lustrous"
    steps = ((0.0005, "radiant"), (0.0015, "rhodium"), (0.005, "platinum"), (0.015, "gold"), (0.05, "silver"),
             (0.15, "bronze"), (0.5, "iron"))
    return next((t for top, t in steps if percent is not None and 0 < percent < top), "")


def level_tier(level: int) -> str:
    steps = ((110, "lustrous"), (105, "radiant"), (100, "rhodium"), (80, "platinum"), (60, "gold"), (40, "silver"), (20, "bronze"))
    return next((t for low, t in steps if level >= low), "iron")


def match_tier(rating: float) -> str:
    steps = ("bronze", "silver", "gold", "platinum", "rhodium", "radiant")
    return "lustrous" if rating >= 2400 else steps[int((max(600, rating) - 600) // 300)]


def daily_tier(plays: int) -> str:
    steps = ((360, "lustrous"), (240, "radiant"), (120, "rhodium"), (60, "platinum"), (30, "gold"), (10, "silver"), (5, "bronze"))
    return next((t for low, t in steps if plays // 3 >= low), "iron")


# ------------------------------------------------------------ 프로필
def draw_profile(p: QPainter, player: dict, folder: str = "", fonts: dict | None = None) -> None:
    """프로필 카드 (UNIT x PROFILE_H). fonts = 글자 크기 % (layout.FONTS)."""
    c = _Page(p, player["hue"] if player.get("hue") is not None else PINK, THICK)
    z = {k: (fonts or {}).get(k, 100) / 100 for k, _ in FONTS}
    top, stats, bar = STRIP, STRIP + DETAIL, STRIP + DETAIL + STATS
    cover = picture(os.path.join(folder, player["cover"])) if player.get("cover") else QImage()
    strip = QRectF(0, 0, UNIT, STRIP + 1)
    if cover.isNull():
        g = QLinearGradient(0, 0, UNIT, 0)
        for at, (s, light) in enumerate(((45, 34), (35, 52))):
            g.setColorAt(at, c.hsl(s, light))
        p.fillRect(strip, g)
    else:
        p.save()
        p.setClipRect(strip, Qt.ClipOperation.IntersectClip)
        _cover(p, QRectF(0, STRIP - 250, UNIT, 251), cover)
        p.restore()
    c.box(0, top, UNIT, DETAIL + 1, c.hsl(10, 25))
    c.box(0, stats, UNIT, STATS + 1, c.hsl(10, 15))
    c.box(0, bar, UNIT, BAR, c.hsl(10, 25))
    g = QLinearGradient(0, stats, 0, stats + 4)
    g.setColorAt(0, QColor(0, 0, 0, 70))
    g.setColorAt(1, QColor(0, 0, 0, 0))
    p.fillRect(QRectF(0, stats, UNIT, 4), g)

    _avatar(c, QRectF(LEFT, top - 45, 120, 120), picture(os.path.join(folder, player["avatar"])) if player.get("avatar")
            else QImage(), 40)
    w = c.text(182, top + 37, player.get("name") or "Guest", 24 * z["name"], 500, room=640, shadow=True)
    if player.get("supporter"):
        c.box(182 + w + 9, top + 19.5, 32, 17, QColor("#ff66ab"), 8.5)
        _icon(p, "heart", 182 + w + 25, top + 28, 10, QColor("white"))
    x, img = 182.0, flag(player.get("country") or "")
    if not img.isNull():
        p.drawImage(QRectF(x, top + 44, 28, 28), img, QRectF(img.rect()))
        x += 33
    if player.get("country_name") or player.get("country"):
        c.text(x, top + 58 + 14 * z["country"] * CAP / 2, player.get("country_name") or player["country"], 14 * z["country"], 500, room=600, shadow=True)
    c.box(957 - 14.5, top + 27.5, 29, 29, c.hsl(10, 20), 14.5)
    _icon(p, "up", 957, top + 42, 9, c.hsl(40, 100))

    _ranks(c, player, stats, z["rank"], z["daily"])
    _history(p, [int(r) for r in player.get("history") or []], QRectF(LEFT, stats + 72, 590, 64))
    x, k = LEFT, z["totals"]
    for label, value, step in (("Medals", player.get("medals"), 90), ("pp", player.get("pp"), 91),
                               ("Total Play Time", player.get("seconds"), 160)):
        if value is not None:
            text = number(round(value)) if label != "Total Play Time" else \
                f"{int(value) // 86400}d {int(value) // 3600 % 24}h {int(value) // 60 % 60}m"
            y = stats + 181 + max(0.0, k - 1) * 18
            w = c.text(x, y, text, 16 * k, 400, c.hsl(40, 90), room=390 - x)
            w = max(w, c.text(x, y - 7.8 - 16 * k * CAP, label, 12 * k, 500, room=390 - x))
            x += max(step, w + 12)
    for i, n in enumerate(player.get("grades") or []):
        at = 632 - 22 - 48 * (len(GRADES) - 1 - i)
        _grade(p, i, at, stats + 160)
        c.text(at, stats + 174.6 + 12 * z["grades"] * CAP, number(n), 12 * z["grades"], 700, align=0.5, room=47)

    c.box(648, stats + 10, 2, STATS - 20, c.hsl(10, 10))
    c.box(664, stats + 9.5, 278, 184, c.hsl(10, 20), 6)
    plays = player.get("plays")
    hits = player.get("hits")
    rows = [("Ranked Score", player.get("score"), number), ("Hit Accuracy", player.get("acc"), lambda v: f"{v:.2f}%"),
            ("Play Count", plays, number), ("Total Score", player.get("total"), number), ("Total Hits", hits, number),
            ("Hits Per Play", hits // plays if hits and plays else None, number), ("Maximum Combo", player.get("combo"), number),
            ("Replays Watched by Others", player.get("replays"), number)]
    rows = [(k, show(v)) for k, v, show in rows if v is not None]
    px = 12 * z["table"]
    if px > 12.5:               # 가장 긴 이름 하나 때문에 다 작아지지 않게
        rows = [(k.removesuffix(" by Others"), v) for k, v in rows]
    wide = [max((_width(t, px, weight) for t in col), default=0.0) for col, weight in zip(list(zip(*rows)) or ((), ()), (500, 700))]
    k = min(1.0, 248 / max(1.0, sum(wide)))         # 칸에 들어가는 데까지만 커진다
    px, right = px * k, min(850.0, 934 - wide[1] * k)
    y = stats + 101.5 - 18.95 * (len(rows) - 1) / 2 + 0.1 + px * CAP / 2
    for k, v in rows:
        c.text(676, y, k, px, 500, room=right - 676 - 4)
        c.text(right, y, v, px, 700, c.hsl(40, 90), room=938 - right)
        y += 18.95

    x, px = LEFT, 14 * z["follow"]
    for icon, n in (("person", player.get("followers")), ("bell", player.get("mapping")), ("mail", None)):
        if icon != "mail" and n is None:
            continue
        text = "" if n is None else number(n)
        w = 79.0 if icon == "mail" else 78.0 + max(0.0, _width(text, px, 700))
        c.box(x, bar + 10, w, 40, c.hsl(10, 10), 20)
        _icon(p, icon, x + (w / 2 if icon == "mail" else 35), bar + 30, 14, c.hsl(40, 100))
        if text:
            c.text(x + 60, bar + 30.1 + px * CAP / 2, text, px, 700)
        x += w + 10
    if player.get("level") is not None:
        _level(c, int(player["level"]), float(player.get("progress") or 0), bar, z["level"])


def _ranks(c: _Page, player: dict, y: float, k: float, k2: float) -> None:
    """맨 위 줄: 세계·나라 순위, Ranked Play, Daily Challenge."""
    x = LEFT
    rank, home = player.get("rank"), player.get("country_rank")
    small, big = 12 * k, 30 * k
    low = y + 51.5 + max(0.0, k - 1) * 18           # 숫자가 서는 줄, 그 위에 이름
    high = low - 9 - big * CAP
    c.text(x, high, "Global Ranking", small, 500)
    w = c.text(x, low, f"#{number(rank)}" if rank else "-", big, 400, c.hsl(40, 90),
               tier=rank_tier(rank, player.get("percent")) if rank else "")
    x += max(w, _width("Global Ranking", small)) + 22
    if home:
        c.text(x, high, "Country Ranking", small, 500)
        w = c.text(x, low, f"#{number(home)}", big, 400, c.hsl(40, 90))
        x += max(w, _width("Country Ranking", small)) + 22
    right = 632.0
    daily, ranked = player.get("daily"), player.get("ranked_play")
    boxes = []
    if daily:
        boxes.append((("Daily", "Challenge"), f"{number(daily)}d", daily_tier(daily)))
    if ranked:
        sure = ranked.get("rank") and not ranked.get("provisional")
        boxes.append((("Ranked Play",), f"#{number(ranked['rank'])}" if sure else "-", match_tier(ranked.get("rating") or 0) if sure else ""))
    sizes = [(_width(value, 14, 500) + 22, max(_width(t, 12) for t in lines)) for lines, value, _ in boxes]
    need = sum(inner + text + 17 for inner, text in sizes) + 20 * max(0, len(boxes) - 1)
    k2 = min(k2, max(min(k2, 0.8), (right - x) / need)) if need else k2         # 모자라면 조금 줄여 본다
    p, top = c.p, y + 10.5
    p.save()
    p.translate(right, top)
    p.scale(k2, k2)
    p.translate(-right, -top)
    x = right - (right - x) / k2
    for (lines, value, tier), (inner, text) in zip(boxes, sizes):
        w = text + 15 + inner + 2
        if right - w < x:           # 그래도 모자라면 뺀다
            break
        c.box(right - w, y + 10.5, w, 36, c.hsl(10, 20), 5)
        c.box(right - inner - 1.5, y + 12, inner, 33, c.hsl(10, 10), 5)
        for i, t in enumerate(lines):
            c.text(right - w + 7, y + (33 if len(lines) == 1 else 25.5 + 14.5 * i), t, 12, 500)
        c.text(right - inner / 2 - 1.5, y + 33.5, value, 14, 500, c.hsl(40, 90), align=0.5, tier=tier)
        right -= w + 20
    p.restore()


def _history(p: QPainter, ranks: list[int], r: QRectF) -> None:
    """석 달 동안의 세계 순위. 위로 갈수록 높은 순위."""
    first = next((i for i, v in enumerate(ranks) if v > 0), len(ranks))
    pts = [(i, math.log(v)) for i, v in enumerate(ranks) if v > 0]
    if len(pts) < 2:
        return
    low, high = min(v for _, v in pts), max(v for _, v in pts)
    span = max(high - low, 1e-9)
    path = QPainterPath()
    for i, v in pts:
        q = QPointF(r.x() + r.width() * (i - first) / (len(ranks) - 1 - first), r.y() + r.height() * ((v - low) / span if high > low else 0.5))
        path.lineTo(q) if path.elementCount() else path.moveTo(q)
    _stroke(p, QColor(YELLOW), 2)
    p.drawPath(path)


def _level(c: _Page, level: int, progress: float, y: float, k: float = 1.0) -> None:
    """레벨 막대와 육각형."""
    p = c.p
    c.box(682, y + 27.5, 200, 6, c.hsl(10, 10), 3)
    if progress > 0:
        c.box(682, y + 27.5, max(6.0, 2.0 * min(100.0, progress)), 6, c.hsl(100, 70), 3)
    c.text(882, y + 38.1 + 12 * k * CAP, f"{int(progress)}%", 12 * k, 700, align=1)
    g = QLinearGradient(0, y + 5, 0, y + 55)
    for at, col in enumerate(TIERS[level_tier(level)]):
        g.setColorAt(at, QColor(col))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QBrush(g), 2.6))
    p.drawPath(_hexagon(917, y + 30, 23.6))
    px = 20 * k if level < 1000 else 16 * k
    px *= min(1.0, 37 / _width(str(level), px))
    c.text(917, y + 30 + px * CAP / 2, str(level), px, 500, align=0.5)


# ------------------------------------------------------------ 비트맵
def draw_map(p: QPainter, page: dict, photo: QImage, folder: str = "") -> None:
    """비트맵 카드 (UNIT x MAP_H). photo = 맵의 배경 사진."""
    c = _Page(p, BLUE)
    full = QRectF(0, 0, UNIT, MAP_H)
    c.box(0, 0, UNIT, MAP_H, c.hsl(10, 15))
    if not photo.isNull():
        _cover(p, full, photo)
        p.fillRect(full, c.hsl(10, 15, 0.6))
    left, width = 32.0, 625.0
    _picker(c, page, left - 7, 20, width + 14)
    y = 84.0
    more = f"  {page['mods']}" if page.get("mods") else ""
    by = [str(x) for x in page.get("owners") or []]
    extra = _width("mapped by " + ", ".join(by), 11, 700) + 6 if by else 0
    w = c.text(left, y, page.get("diff") or "", 17, 700, room=max(200.0, width - extra - _width(more, 17, 700)), shadow=True)
    if more:
        w += c.text(left + w, y, more, 17, 700, QColor(LIGHT_YELLOW), shadow=True)
    if by:
        x = left + w + 6
        x += c.text(x, y, "mapped by ", 11, 700, shadow=True)
        c.text(x, y, ", ".join(by), 11, 700, c.hsl(40, 80), room=max(40.0, left + width - x), shadow=True)
    x = left
    for icon, n in (("play-circle", page.get("plays")), ("heart", page.get("likes"))):
        if n is not None:
            _icon(p, icon, x + 6, 100, 12, QColor("white"))
            x += 15 + c.text(x + 15, 104.5, number(n), 12, 500, shadow=True) + 14
    c.text(left, 181, page.get("title") or "", 30, 700, room=width, least=0.6, shadow=True)
    c.text(left, 209, page.get("artist") or "", 20, 500, room=width, shadow=True)
    _mapper(c, page, folder, left, 238, width)
    _buttons(c, page, left, 299)
    _map_stats(c, page, 677, 275)


def _picker(c: _Page, page: dict, x: float, y: float, room: float) -> None:
    """맨 위의 난이도 줄. 많으면 작게, 그래도 넘치면 친 난이도 둘레만."""
    diffs = [d for d in page.get("diffs") or [] if d.get("stars") is not None]
    if not diffs:
        diffs = [{"stars": page.get("stars") or 0, "mode": page.get("mode"), "id": page.get("id")}]
    cell = min(38.0, max(25.0, room / len(diffs)))
    now = next((i for i, d in enumerate(diffs) if d.get("id") == page.get("id")), 0)
    most = int(room // cell)
    if len(diffs) > most:
        a = min(max(0, now - most // 2), len(diffs) - most)
        diffs, now = diffs[a:a + most], now - a
    p = c.p
    c.box(x, y, cell * len(diffs), 38, c.hsl(10, 25, 0.7), 8)
    for i, d in enumerate(diffs):
        cx, cy = x + cell * (i + 0.5), y + 19
        if i == now:
            p.setPen(QPen(c.hsl(40, 90), 2))
            p.setBrush(c.hsl(10, 10, 0.5))
            p.drawRoundedRect(QRectF(cx - cell / 2 + 2, y + 2, cell - 4, 34), 8, 8)
        color = colors.star_color(float(d["stars"]), True)
        if color.lightness() < 40:      # 아주 어려운 난이도의 검정은 어두운 바탕에서 안 보인다
            color = QColor("#8f86d8")
        color.setAlphaF(1.0 if i == now else 0.7)
        _mode_icon(p, d.get("mode") or page.get("mode") or "osu", cx, cy, cell * 24 / 38, color)


def _mapper(c: _Page, page: dict, folder: str, x: float, y: float, width: float) -> None:
    img = picture(os.path.join(folder, page["avatar"])) if page.get("avatar") else QImage()
    if page.get("avatar") or page.get("set"):
        _avatar(c, QRectF(x, y, 50, 50), img, 4)
        x, width = x + 55, width - 55
    lines = [("mapped by ", page.get("creator") or "")] if page.get("creator") else []
    lines += [(k + " ", day(page[key])) for k, key in (("submitted", "submitted"), (page.get("status") or "", "ranked"),
                                                       ("last updated", "updated")) if page.get(key) and day(page[key])][:2]
    at = y + 10.5
    for i, (k, v) in enumerate(lines):
        w = c.text(x, at, k, 11, 500, shadow=True)
        c.text(x + w, at, v, 11, 700, room=max(60.0, width - w), shadow=True)
        at += 18.5 if i == 0 else 14


def _buttons(c: _Page, page: dict, x: float, y: float) -> None:
    """누르는 것은 아니지만 누리집에 있는 단추들."""
    p = c.p
    if not page.get("set"):
        return
    back, ink = c.hsl(50, 45), c.hsl(40, 100)
    c.box(x, y, 45, 45, back, 4)
    _icon(p, "heart-line", x + 22.5, y + 22.5, 18, ink)
    x += 50
    names = [("Download", "with Video"), ("Download", "without Video")] if page.get("video") else [("Download", "")]
    for a, b in (*names, ("osu!direct", "")):
        c.box(x, y, 120, 45, back, 4)
        c.text(x + 10, y + (20 if b else 27), a, 12, 700, ink)
        if b:
            c.text(x + 10, y + 33.5, b, 10, 700, ink)
        _icon(p, "download", x + 98, y + 22.5, 19, ink)
        x += 125


def _map_stats(c: _Page, page: dict, x: float, w: float) -> None:
    """오른쪽: 상태, 길이·BPM·노트 수, 난이도 값, 평점."""
    p, ink = c.p, c.hsl(40, 100)
    status = STATUS.get(page.get("status") or "")
    right = x + w
    if status:
        wide = _width(status, 14, 700) + 70
        right -= wide
        c.box(right, 20, wide, 38, c.hsl(10, 20, 0.7), 19)
        c.text(right + wide / 2, 44, status, 14, 700, align=0.5)
    for icon, on in (("picture", page.get("storyboard")), ("video", page.get("video"))):
        if on:
            right -= 48
            c.box(right, 20, 38, 38, c.hsl(10, 20, 0.7), 19)
            _icon(p, icon, right + 19, 39, 15, ink)
    ratings = [int(v) for v in page.get("ratings") or []]
    bars = _bars(page)
    high = 20.0 * len(bars) + 15
    y = MAP_H - (106 if sum(ratings) else 26) - (high + 1) - 45 - 38
    back = c.hsl(10, 20, 0.8)
    c.box(x, y, w, 38, back)
    _icon(p, "play", x + w / 2 + 1, y + 19, 17, ink)
    y += 39
    c.box(x, y, w, 44, back)
    basic = [(k, show(page[key])) for k, key, show in (("length", "length", clock), ("bpm", "bpm", lambda v: short(v, 2)),
                                                       ("circles", "circles", number), ("sliders", "sliders", number))
             if page.get(key) is not None]
    wide = [27 + _width(v, 12, 700) for _, v in basic]
    gap = (w - 30 - sum(wide)) / max(1, len(basic) - 1)
    at = x + 15
    for (k, v), n in zip(basic, wide):
        _basic_icon(p, k, at + 12, y + 22, 24)
        c.text(at + 27, y + 26.5, v, 12, 700, QColor(LIGHT_YELLOW))
        at += n + gap
    y += 45
    c.box(x, y, w, high, back)
    for i, (k, v, color) in enumerate(bars):
        line = y + 7.5 + 20 * i
        c.text(x + 15, line + 14.3, k, 12, 500)
        c.box(x + 111, line + 7.5, 117, 5, c.hsl(10, 10))
        c.box(x + 111, line + 7.5, 117 * min(1.0, max(0.0, v / 10)), 5, color)
        c.text(x + 249, line + 14.3, short(v, 2 if k == "Star Rating" else 1), 12, 500, align=0.5)
    y += high + 1
    if not sum(ratings):
        return
    c.box(x, y, w, MAP_H - y, back)
    bad, good = sum(ratings[:5]), sum(ratings[5:])
    rating = page.get("rating")
    c.text(x + w / 2, y + 20.5, "User Rating" + (f" ({rating:.2f})" if rating else ""), 12, 500, align=0.5)
    c.box(x + 15, y + 29, w - 30, 5, QColor("#88b300"))
    c.box(x + 15, y + 29, (w - 30) * bad / (bad + good), 5, QColor("#eeaa00"))
    c.text(x + 15, y + 47, number(bad), 12, 500)
    c.text(x + w - 15, y + 47, number(good), 12, 500, align=1)
    c.text(x + w / 2, y + 71, "Rating Spread", 12, 500, align=0.5)
    step = (w - 30) / len(ratings)
    for i, n in enumerate(ratings):
        h = 25 * n / max(ratings)
        c.box(x + 15 + step * i, MAP_H - h, step + (0.5 if i < len(ratings) - 1 else 0), h, QColor("#44aadd"))


def _bars(page: dict) -> list[tuple[str, float, QColor]]:
    white, mode = QColor("white"), page.get("mode") or "osu"
    keys = {"taiko": ("hp", "od"), "mania": ("keys", "hp", "od")}.get(mode, ("cs", "hp", "od", "ar"))
    names = {"cs": "Circle Size", "keys": "Key Count", "hp": "HP Drain", "od": "Accuracy", "ar": "Approach Rate"}
    out = [(names[k], float(page[k]), white) for k in keys if page.get(k) is not None]
    return out + ([("Star Rating", float(page["stars"]), QColor(YELLOW))] if page.get("stars") else [])
