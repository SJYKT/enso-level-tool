"""인포 창·배경·커버 그리기. 편집 창 미리보기와 만들어지는 영상이 같은 함수를 쓴다 (QPainter)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen)

from .layout import BASIC, H, W, Layout
from .paths import data_file
from .play import Play, Stat

UNIT = 950.0            # 인포 창을 그리는 기준 너비 (실제 너비에 맞춰 통째로 늘리고 줄인다)
PAD = 28.0
ART = 190.0
STATS_H = 92.0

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
def level_colors(raw) -> list[str]:
    """.enso 의 color_scheme 글자 → 색 목록."""
    if isinstance(raw, (list, tuple)):
        parts = [str(x) for x in raw]
    else:
        try:
            parts = [str(x) for x in json.loads(raw)]
        except (TypeError, ValueError):
            parts = str(raw or "").strip("[] ").replace('"', "").replace("'", "").split(",")
    return [p.strip() for p in parts if QColor.isValidColorName(p.strip())]


def readable(c: QColor) -> QColor:
    """어두운 인포 창 위에서도 보이게 밝힌 색."""
    out = QColor(c)
    for _ in range(12):
        if 0.2126 * out.redF() + 0.7152 * out.greenF() + 0.0722 * out.blueF() >= 0.52:
            break
        out = QColor.fromRgbF(*(v + (1 - v) * 0.16 for v in (out.redF(), out.greenF(), out.blueF())))
    return out


def accent_for(colors: list[str]) -> QColor:
    """레벨 색 가운데 가장 또렷한 색 (전부 흰색·회색이면 기본 파랑)."""
    best = max((QColor(c) for c in colors), key=lambda c: c.hsvSaturationF() * (0.4 + c.valueF()), default=QColor())
    if not best.isValid() or best.hsvSaturationF() < 0.12:
        best = QColor("#7aa2ff")
    return readable(best)


@dataclass
class Info:
    title: str = ""
    artist: str = ""
    mapper: str = ""
    bpm: str = ""
    diff: str = ""
    stars: str = ""
    accent: QColor = field(default_factory=lambda: QColor("#7aa2ff"))
    cover: QImage = field(default_factory=QImage)
    stats: bool = True

    @classmethod
    def of(cls, play: Play, layout: Layout | None = None) -> "Info":
        c = play.chart
        bpm = float(c.get("bpm") or 0)
        rate = float(play.rate or 1)
        if rate != 1:
            bpm *= rate
        info = cls(title=play.title, artist=(c.get("source") or "").strip(), mapper=(c.get("mapper") or "").strip(),
                   bpm=("%.2f" % bpm).rstrip("0").rstrip(".") if bpm > 0 else "",
                   diff=play.diff_name, stars=play.stars_text, stats=play.has_stats,
                   accent=accent_for(level_colors(c.get("colors"))))
        if rate != 1:
            info.diff += f" {rate:g}x"
        if layout is not None and layout.accent and QColor.isValidColorName(layout.accent):
            info.accent = readable(QColor(layout.accent))
        if play.cover and os.path.isfile(play.cover_path):
            info.cover = QImage(play.cover_path)
        return info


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
    return [k for k in STAT_COLS if layout.shows(k)] if info.stats else []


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


def panel_rect(info: Info, layout: Layout) -> QRectF:
    x, y, w = layout.panel[layout.kind]
    return QRectF(x, y, w, unit_height(info, layout) * w / UNIT)


def _stats_rect(info: Info, layout: Layout) -> QRectF:
    return QRectF(PAD, unit_height(info, layout) - 18.0 - STATS_H, UNIT - PAD * 2, STATS_H)


def stats_box(info: Info, layout: Layout) -> tuple[int, int, int, int]:
    """움직이는 숫자가 놓이는 곳 (릴스 화면의 정수 좌표)."""
    r, s = panel_rect(info, layout), layout.panel[layout.kind][2] / UNIT
    b = _stats_rect(info, layout)
    x, y = int(r.x() + b.x() * s), int(r.y() + b.y() * s)
    return x, y, int(b.width() * s) + 2, int(b.height() * s) + 2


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
    """난이도 이름 + 별 (레벨 색 바탕)."""
    star = f"★ {info.stars}" if info.stars else ""
    px = h * 0.6
    f, name = fit(info.diff, width - (QFontMetricsF(font(px)).horizontalAdvance(star) + h * 1.3), px, px * 0.7)
    text = "   ".join(v for v in (name, star) if v)
    w = QFontMetricsF(f).horizontalAdvance(text) + h * 0.8
    if center:
        x += (width - w) / 2
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(info.accent)
    p.drawRoundedRect(QRectF(x, y, w, h), h * 0.32, h * 0.32)
    _text(p, f, x + h * 0.4, y, h, text, QColor("#0b0d16"))


def draw_stats(p: QPainter, info: Info, layout: Layout, stat: Stat, cleared: bool = False) -> None:
    """DP · 정확도 · 콤보. 인포 창 위에 겹쳐 그린다."""
    items = stat_items(info, layout)
    if not items:
        return
    r = panel_rect(info, layout)
    s = r.width() / UNIT
    b = _stats_rect(info, layout)
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    p.translate(r.topLeft())
    p.scale(s, s)
    text = {"dp": ("DP", f"{stat.dp}"), "acc": ("ACCURACY", f"{stat.acc:.2f}%"),
            "combo": ("MAX COMBO" if cleared else "COMBO", f"{stat.combo}x")}
    x = b.x() + 4
    for k in items:
        col = b.width() * STAT_COLS[k] / sum(STAT_COLS[i] for i in items)
        label, value = text[k]
        _text(p, font(21, False, 1.5), x, b.y(), 26, label, _white(0.62))
        f = font(58, True, tabular=True)
        w = QFontMetricsF(f).horizontalAdvance(value)
        if w > col - 16:
            f = font(58 * (col - 16) / w, True, tabular=True)
        _text(p, f, x, b.y() + 28, 62, value, info.accent if k == "dp" else _white(1))
        x += col
    p.restore()


# ------------------------------------------------------------ 배경, 커버
def blurred(cover: QImage, accent: QColor, w: int = W, h: int = H, dark: float = 0.46) -> QImage:
    """흐린 커버 배경."""
    out = QImage(w, h, QImage.Format.Format_RGB32)
    p = QPainter(out)
    if cover.isNull():
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0, accent.darker(260))
        g.setColorAt(1, QColor("#0b0d16"))
        p.fillRect(0, 0, w, h, g)
    else:
        img = _blur_image(cover, w, h)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRectF(0, 0, w, h), img)
        p.fillRect(0, 0, w, h, QColor(8, 10, 18, int(255 * dark)))
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0, QColor(8, 10, 18, 70))
        g.setColorAt(0.35, QColor(8, 10, 18, 0))
        g.setColorAt(0.65, QColor(8, 10, 18, 0))
        g.setColorAt(1, QColor(8, 10, 18, 120))
        p.fillRect(0, 0, w, h, g)
    p.end()
    return out


def _blur_image(cover: QImage, w: int, h: int) -> QImage:
    """작게 줄여서 흐린 뒤 키운다 (빠르고 매끄럽다)."""
    from PIL import Image, ImageFilter
    k = 4
    sw, sh = w // k, h // k
    img = cover.scaled(sw, sh, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                       Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_RGB888)
    x, y = (img.width() - sw) // 2, (img.height() - sh) // 2
    img = img.copy(x, y, sw, sh)
    pil = Image.frombytes("RGB", (sw, sh), bytes(img.constBits()), "raw", "RGB", img.bytesPerLine())
    pil = pil.filter(ImageFilter.GaussianBlur(13)).resize((w, h), Image.Resampling.BICUBIC)
    data = pil.tobytes()
    return QImage(data, w, h, w * 3, QImage.Format.Format_RGB888).copy()


def background(info: Info, layout: Layout) -> QImage:
    """기본 배치에서 영상 뒤에 깔리는 그림. 인포 창이 영상과 안 겹쳐도 인포 창은 따로 올린다."""
    return blurred(info.cover, info.accent)


def transparent(w: int, h: int) -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    return img


def cover_image(info: Info, play: Play) -> QImage:
    """릴스 커버. 프로필 격자는 가운데 3:4 만 보여 줘서 글자는 전부 그 안에 둔다."""
    img = blurred(info.cover, info.accent, dark=0.4)
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                     | QPainter.RenderHint.SmoothPixmapTransform)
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


def compose_still(info: Info, layout: Layout, frame: QImage, stat: Stat, cleared: bool = False) -> QImage:
    """한 장면을 그대로 그린다 (미리보기 그림, 검사용)."""
    out = background(info, layout) if layout.kind == BASIC else QImage(W, H, QImage.Format.Format_RGB32)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if layout.kind == BASIC:
        x, y, w, h = layout.video_rect(frame.width() / max(1, frame.height()))
        p.drawImage(QRectF(x, y, w, h), frame)
    else:
        x, y, w, h = layout.fill_crop(frame.width(), frame.height())
        p.drawImage(QRectF(0, 0, W, H), frame, QRectF(x, y, w, h))
    draw_panel(p, info, layout)
    draw_stats(p, info, layout, stat, cleared)
    p.end()
    return out
