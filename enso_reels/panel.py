"""인포 창과 커버 그리기. 편집 창 미리보기와 만들어지는 영상이 같은 함수를 쓴다 (QPainter)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPainter, QPainterPath, QPen

from . import colors, osu_web, rear
from .layout import BASIC, BOTH, CARDS, PAGE, H, W, Layout
from .paths import data_file
from .play import OSU, Play

UNIT = 950.0            # 인포 창을 그리는 기준 너비 (실제 너비에 맞춰 통째로 늘리고 줄인다)
PAD = 28.0
ART = 190.0
STATS_H = 92.0
ROUND = 18.0            # osu! 배치의 덩어리 모서리 (꽉 찬 너비일 때)

_family = ""


def font_family() -> str:
    global _family
    if not _family:
        for f in ("PretendardJP-Bold.otf", "PretendardJP-Medium.otf"):
            i = QFontDatabase.addApplicationFont(data_file("fonts", f))
            if i >= 0 and not _family:
                _family = QFontDatabase.applicationFontFamilies(i)[0]
        _family = _family or "Malgun Gothic"
    return _family


def font(px: float, bold: bool = True, spacing: float = 0.0, tabular: bool = False) -> QFont:
    f = QFont([font_family(), "Malgun Gothic", "Yu Gothic UI", "Meiryo", "Noto Sans CJK KR", "Segoe UI Symbol"])
    f.setPixelSize(max(1, int(round(px))))
    f.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Medium)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    if tabular and hasattr(f, "setFeature"):
        f.setFeature(QFont.Tag("tnum"), 1)
    return f


# ------------------------------------------------------------ 내용
@dataclass
class Info:
    title: str = ""
    artist: str = ""
    mapper: str = ""
    bpm: str = ""
    diff: str = ""
    stars: str = ""
    accent: QColor = field(default_factory=lambda: QColor("#7aa2ff"))
    pill: QColor = field(default_factory=lambda: QColor("#7aa2ff"))         # 난이도 표시 바탕
    cover: QImage = field(default_factory=QImage)
    stats: bool = True
    points: str = "DP"
    cards: tuple = ()                   # osu! 배치에서 보일 카드
    player: dict = field(default_factory=dict)
    page: dict = field(default_factory=dict)
    folder: str = ""

    @classmethod
    def of(cls, play: Play, layout: Layout | None = None) -> "Info":
        c = play.chart
        bpm = float(c.get("bpm") or 0) * float(play.rate or 1)
        bpm = "%.2f" % (round(bpm) if play.game == OSU else bpm)            # osu! 는 BPM 을 정수로 보인다
        info = cls(title=play.title, artist=(c.get("source") or "").strip(), mapper=(c.get("mapper") or "").strip(),
                   bpm=bpm.rstrip("0").rstrip(".") if float(bpm) > 0 else "",
                   diff=play.diff_name + play.more, stars=play.stars_text, stats=play.has_stats, points=play.points)
        if play.cover and os.path.isfile(play.cover_path):
            info.cover = _picture(play.cover_path, os.path.getmtime(play.cover_path))
        info.accent = info.pill = accent_of(play, layout.accent if layout is not None else "")
        if layout is not None and layout.star_color and info.stars:
            info.pill = colors.star_color(float(c["stars"]), play.game == OSU)
        if layout is not None and layout.has_profile:
            info.player, info.page, info.folder = play.player, osu_web.card(play), play.dir
            names = CARDS if layout.kind == PAGE else ("profile",)
            info.cards = tuple(k for k in names if layout.shows(k) and (k != "profile" or play.player.get("name")))     # 누구인지 모르면 뺀다
        return info


@lru_cache(maxsize=8)
def _picture(path: str, _changed: float) -> QImage:
    return QImage(path)


@lru_cache(maxsize=8)
def _picture_colors(path: str, changed: float) -> list[str]:
    return colors.picture_colors(_picture(path, changed))


def accent_choices(play: Play) -> dict[str, str]:
    """이 맵에서 고를 수 있는 강조색: bg1 bg2 (배경에서 뽑은 색), note1 note2 … (노트 색) → 색."""
    path = play.cover_path
    back = _picture_colors(path, os.path.getmtime(path)) if path and os.path.isfile(path) else []
    notes = [colors.readable(QColor(c)).name() for c in colors.level_colors(play.chart.get("colors"))]
    return {f"{name}{i}": c for name, group in (("bg", back), ("note", notes)) for i, c in enumerate(dict.fromkeys(group), 1)}


def accent_of(play: Play, choice: str) -> QColor:
    """고른 강조색. 이 맵에 그 색이 없으면 (다른 맵에서 고른 다섯째 노트 색 등) 노트 색에서 알아서."""
    if choice.startswith("#") and QColor.isValidColorName(choice):
        return colors.readable(QColor(choice))
    notes = colors.level_colors(play.chart.get("colors"))
    if not choice and not notes and play.game == OSU:       # 색을 안 정한 맵이 많다
        choice = "bg1"
    found = accent_choices(play).get(choice) if choice else None
    return QColor(found) if found else colors.accent_for(notes)


# ------------------------------------------------------------ 글자
def fit(text: str, width: float, px: float, min_px: float, bold: bool = True) -> tuple[QFont, str]:
    """칸에 맞게 글자를 줄이고, 그래도 길면 … 로 자른다."""
    f = font(px, bold)
    w = QFontMetricsF(f).horizontalAdvance(text)
    if w > width:
        f = font(max(min_px, px * width / w * 0.995), bold)
        if QFontMetricsF(f).horizontalAdvance(text) > width:
            text = QFontMetricsF(f).elidedText(text, Qt.TextElideMode.ElideRight, width)
    return f, text


def wrap(text: str, width: float, px: float, min_px: float, lines: int = 2) -> tuple[QFont, list[str]]:
    """여러 줄로 나눈다. 넘치면 글자를 줄이고, 그래도 넘치면 마지막 줄을 자른다."""
    while True:
        f = font(px, True)
        m = QFontMetricsF(f)
        out, cur = [], ""
        for word in _words(text):
            if cur and m.horizontalAdvance((cur + word).rstrip()) > width:
                out.append(cur.rstrip())
                cur = word.lstrip()
            else:
                cur += word
        out.append(cur.rstrip())
        if (len(out) <= lines and all(m.horizontalAdvance(x) <= width for x in out)) or px <= min_px:
            break
        px = max(min_px, px * 0.94)
    if len(out) > lines:
        out = out[:lines - 1] + ["".join(x + " " for x in out[lines - 1:]).strip()]
    return f, [m.elidedText(x, Qt.TextElideMode.ElideRight, width) for x in out]


def _words(text: str) -> list[str]:
    """빈칸에서 나누고, 한자·가나는 글자마다 나눌 수 있게."""
    out, cur = [], ""
    for ch in text:
        cjk = "\u3040" <= ch <= "\u30ff" or "\u4e00" <= ch <= "\u9fff"
        if ch == " ":
            out.append(cur + " ")
            cur = ""
        elif cjk:
            if cur:
                out.append(cur)
            out.append(ch)
            cur = ""
        else:
            cur += ch
    return out + ([cur] if cur else [])


def _text(p: QPainter, f: QFont, x: float, top: float, height: float, text: str, color: QColor) -> None:
    m = QFontMetricsF(f)
    p.setFont(f)
    p.setPen(color)
    p.drawText(QPointF(x, top + (height + m.capHeight()) / 2), text)


def _white(a: float) -> QColor:
    return QColor(255, 255, 255, int(255 * a))


def draw_art(p: QPainter, r: QRectF, img: QImage, radius: float, accent: QColor) -> None:
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    p.save()
    p.setClipPath(path)
    if img.isNull():
        p.fillPath(path, QBrush(accent.darker(180)))
    else:
        s = min(img.width(), img.height())
        src = QRectF((img.width() - s) / 2, (img.height() - s) / 2, s, s)
        t = p.transform().m11() * r.width()
        if s > t * 1.6:         # 많이 줄일 때는 부드럽게 줄인 그림으로
            k = max(1, int(round(t)))
            img = img.copy(src.toRect()).scaled(k, k, Qt.AspectRatioMode.IgnoreAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation)
            src = QRectF(0, 0, k, k)
        p.drawImage(r, img, src)
    p.restore()


# ------------------------------------------------------------ 인포 창
STAT_COLS = {"dp": 0.85, "acc": 1.2, "combo": 1.0}         # 숫자 칸 너비 비율 (정확도가 가장 길다)


def stat_items(info: Info, layout: Layout) -> list[str]:
    return [k for k in STAT_COLS if layout.shows(k)] if info.stats and layout.kind != PAGE else []


def _rows(info: Info, layout: Layout) -> list[tuple[str, float]]:
    """커버 옆 글자 줄: (종류, 높이)."""
    rows = []
    if layout.shows("title"):
        rows.append(("title", 56.0))
    if layout.shows("artist") and info.artist:
        rows.append(("artist", 40.0))
    if (layout.shows("mapper") and info.mapper) or (layout.shows("bpm") and info.bpm):
        rows.append(("mapper", 38.0))
    if layout.shows("diff") and (info.diff or info.stars):
        rows.append(("diff", 52.0))
    return rows


def unit_height(info: Info, layout: Layout) -> float:
    """기준 너비일 때의 인포 창 높이."""
    top = max(ART if layout.shows("cover") else 0.0, sum(h for _, h in _rows(info, layout)))
    stats = STATS_H if stat_items(info, layout) else 0.0
    gap = 37.0 if top and stats else 0.0
    return PAD + top + gap + stats + (PAD if not stats else 18.0)


def scale(layout: Layout) -> float:
    return layout.spot[2] / UNIT


def panel_rect(info: Info, layout: Layout) -> QRectF:
    x, y, w = layout.spot
    return QRectF(x, y, w, unit_height(info, layout) * w / UNIT)


def apart(info: Info, layout: Layout, aspect: float) -> bool:
    """인포 창이 플레이 영상과 안 겹치는지. 겹치면 인포 창의 그림자가 영상 위로 진다. osu! 의 카드들은 늘 안 겹친다."""
    return layout.kind == PAGE or layout.kind in (BASIC, BOTH) and not panel_rect(info, layout).adjusted(-1, -1, 1, 1).intersects(
        QRectF(*layout.video_rect(aspect)))


def stack_rect(info: Info, layout: Layout, aspect: float) -> QRectF:
    """osu! 배치의 덩어리 전체."""
    parts = list(layout.parts(aspect, info.cards).values())
    return QRectF(*parts[0]).united(QRectF(*parts[-1]))


def _stats_rect(info: Info, layout: Layout) -> QRectF:
    return QRectF(PAD, unit_height(info, layout) - 18.0 - STATS_H, UNIT - PAD * 2, STATS_H)


def stats_box(info: Info, layout: Layout) -> tuple[int, int, int, int]:
    """움직이는 숫자가 놓이는 곳 (릴스 화면의 정수 좌표)."""
    r, s = panel_rect(info, layout), scale(layout)
    b = _stats_rect(info, layout)
    x, y = (int(v // 2) * 2 for v in (r.x() + b.x() * s, r.y() + b.y() * s))
    return x, y, int(b.width() * s) + 3, int(b.height() * s) + 3


def stat_columns(info: Info, layout: Layout) -> list[tuple[str, float, float]]:
    """숫자 칸: (항목, 왼쪽, 너비). 인포 창 안의 기준 크기 좌표."""
    items, b = stat_items(info, layout), _stats_rect(info, layout)
    out, x = [], b.x() + 4
    for k in items:
        w = b.width() * STAT_COLS[k] / sum(STAT_COLS[i] for i in items)
        out.append((k, x, min(w, b.right() - x)))
        x += w
    return out


def value_top(info: Info, layout: Layout) -> float:
    """숫자가 있는 줄의 위쪽 (기준 크기 좌표). 그 위는 항목 이름."""
    return _stats_rect(info, layout).y() + 28


def draw_behind(p: QPainter, info: Info, layout: Layout, aspect: float, what: str) -> None:
    """뒷배경(what) 바로 위: 어둡기와 그림자. 영상과 인포 창은 그다음에 올린다."""
    rear.draw_shade(p, rear.DARK[what])
    if layout.kind == PAGE:
        rear.draw_shadow(p, stack_rect(info, layout, aspect), ROUND * layout.parts(aspect)["video"][2] / W, layout.shadow / 100)
        return
    rear.draw_shadow(p, QRectF(*layout.video_rect(aspect)), 0, layout.shadow / 100)
    if layout.kind == BOTH and info.cards:
        r = QRectF(*layout.card_rect(aspect))
        rear.draw_shadow(p, r, ROUND * r.width() / W, layout.shadow / 100)
    if apart(info, layout, aspect):
        draw_panel_shadow(p, info, layout)


def draw_panel_shadow(p: QPainter, info: Info, layout: Layout) -> None:
    """인포 창의 그림자. 인포 창이 투명할수록 옅다."""
    rear.draw_shadow(p, panel_rect(info, layout), 34 * scale(layout), layout.shadow / 100 * min(1.0, layout.panel_alpha * 2))


def draw_panel(p: QPainter, info: Info, layout: Layout) -> None:
    """숫자를 뺀 인포 창."""
    r = panel_rect(info, layout)
    s = r.width() / UNIT
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                     | QPainter.RenderHint.SmoothPixmapTransform)
    p.translate(r.topLeft())
    p.scale(s, s)
    h = unit_height(info, layout)
    base = QColor(layout.panel_color)
    base.setAlphaF(min(1.0, max(0.0, layout.panel_alpha)))
    p.setPen(QPen(_white(0.16), 2))
    p.setBrush(base)
    p.drawRoundedRect(QRectF(1, 1, UNIT - 2, h - 2), 34, 34)
    x = PAD
    rows = _rows(info, layout)
    text_h = sum(v for _, v in rows)
    top_h = max(ART if layout.shows("cover") else 0.0, text_h)
    if layout.shows("cover"):
        draw_art(p, QRectF(PAD, PAD + (top_h - ART) / 2, ART, ART), info.cover, 20, info.accent)
        x += ART + PAD
    width = UNIT - PAD - x
    y = PAD + (top_h - text_h) / 2
    for kind, rh in rows:
        if kind == "title":
            f, t = fit(info.title, width, 46, 32)
            _text(p, f, x, y, rh, t, _white(1))
        elif kind == "artist":
            f, t = fit(info.artist, width, 31, 24, False)
            _text(p, f, x, y, rh, t, _white(0.84))
        elif kind == "mapper":
            bits = []
            if layout.shows("mapper") and info.mapper:
                bits.append(f"Mapped by {info.mapper}")
            if layout.shows("bpm") and info.bpm:
                bits.append(f"BPM {info.bpm}")
            f, t = fit("  ·  ".join(bits), width, 27, 21, False)
            _text(p, f, x, y, rh, t, _white(0.68))
        else:
            _pill(p, x, y + rh - 46, width, info, 46)
        y += rh
    if stat_items(info, layout) and top_h:
        ly = PAD + top_h + 21
        p.setPen(QPen(_white(0.13), 2))
        p.drawLine(QPointF(PAD, ly), QPointF(UNIT - PAD, ly))
    p.restore()


def _pill(p: QPainter, x: float, y: float, width: float, info: Info, h: float, center: bool = False) -> None:
    """난이도 이름 + 별 (강조색이나 난이도 색 바탕)."""
    star = f"★ {info.stars}" if info.stars else ""
    px = h * 0.6
    f, name = fit(info.diff, width - (QFontMetricsF(font(px)).horizontalAdvance(star) + h * 1.3), px, px * 0.7)
    text = "   ".join(v for v in (name, star) if v)
    w = QFontMetricsF(f).horizontalAdvance(text) + h * 0.8
    if center:
        x += (width - w) / 2
    ink = colors.ink_on(info.pill)
    p.setPen(QPen(_white(0.28), 2) if ink == _white(1) else Qt.PenStyle.NoPen)      # 어두운 난이도 색은 테두리로 보이게
    p.setBrush(info.pill)
    p.drawRoundedRect(QRectF(x, y, w, h), h * 0.32, h * 0.32)
    _text(p, f, x + h * 0.4, y, h, text, ink)


def draw_labels(p: QPainter, info: Info, layout: Layout, cleared: bool = False) -> None:
    """숫자 위의 항목 이름. 숫자는 rolling.py 가 그린다."""
    names = {"dp": info.points, "acc": "ACCURACY", "combo": "MAX COMBO" if cleared else "COMBO"}
    s = scale(layout)
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    p.translate(panel_rect(info, layout).topLeft())
    p.scale(s, s)
    for k, x, _w in stat_columns(info, layout):
        _text(p, font(21, False, 1.5), x, value_top(info, layout) - 28, 26, names[k], _white(0.62))
    p.restore()


# ------------------------------------------------------------ 커버
def transparent(w: int, h: int) -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    return img


def cover_image(info: Info, play: Play) -> QImage:
    """릴스 커버. 프로필 격자는 가운데 3:4 만 보여 줘서 글자는 전부 그 안에 둔다."""
    img = rear.photo(info.cover, info.accent, W, H, rear.sigma(50))
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                     | QPainter.RenderHint.SmoothPixmapTransform)
    rear.draw_shade(p, 0.4)
    art, x0, width = 700.0, 90.0, W - 180.0
    f, lines = wrap(info.title, width, 88, 50)
    lh = QFontMetricsF(f).height() * 1.02
    total = art + 56 + lh * len(lines) + (58 if info.artist else 0) + 30 + 84
    y = 960 - total / 2
    r = QRectF((W - art) / 2, y, art, art)
    for i in range(10):         # 부드러운 그림자
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 9))
        g = 4 + i * 5
        p.drawRoundedRect(r.adjusted(-g, -g + 14, g, g + 14), 44 + g, 44 + g)
    draw_art(p, r, info.cover, 44, info.accent)
    y += art + 56
    for t in lines:
        w = QFontMetricsF(f).horizontalAdvance(t)
        _text(p, f, (W - w) / 2, y, lh, t, _white(1))
        y += lh
    if info.artist:
        f2, t = fit(info.artist, width, 44, 30, False)
        _text(p, f2, (W - QFontMetricsF(f2).horizontalAdvance(t)) / 2, y, 58, t, _white(0.86))
        y += 58
    y += 30
    if info.diff or info.stars:
        _pill(p, x0, y, width, info, 84, center=True)
    p.end()
    return img
