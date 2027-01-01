"""영상과 인포 창(또는 osu! 카드) 뒤에 깔리는 화면: 사진·맵 영상·방금 플레이한 영상을 화면 가득 키워 흐리고, 어둡게 한 다음 그림자를 넣는다."""
from __future__ import annotations

import os
from functools import lru_cache

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter

from .backdrop import Backdrop, cut, movie
from .layout import FILL, MOVIE, PHOTO, PLAY, H, W, Layout

DARK = {PHOTO: 0.46, MOVIE: 0.46, PLAY: 0.0}        # 인포 창과 영상이 도드라지게 이만큼 어둡게 (플레이 영상은 gain)
SPREAD, GROW = 30.0, 12.0                           # 그림자가 번지는 폭, 번지기 전에 더 큰 만큼 (릴스 화소)
SHADE = "shade.png"


def kind(layout: Layout, back: Backdrop | None) -> str:
    """실제로 깔 것 ("" = 뒤가 안 보이는 배치). 맵 영상이 없으면 사진."""
    if layout.kind == FILL:
        return ""
    return PHOTO if layout.rear == MOVIE and not (back and back.movie) else layout.rear


def gain(layout: Layout, back: Backdrop | None) -> float:
    """플레이 영상을 뒤에 깔 때의 밝기: 맵 배경이 어둡게 보이는 판은 밝히고, 환하게 보이는 판은 어둡게."""
    if back is None:
        return 1.0
    seen = back.shown + (sum(back.gains(layout.dim).values()) if layout.backdrop else 0)
    return min(1.5, 0.45 / max(0.01, seen))


def sigma(blur: int) -> float:
    """흐림 % → 흐리는 폭 (릴스 화소). 조금만 흐릴 때도 고르기 쉽게 제곱으로."""
    return 208 * (blur / 100) ** 2


def _shrink(s: float) -> int:
    """많이 흐릴 때는 이만큼 줄여서 흐려도 똑같아 보이고 훨씬 빠르다."""
    return next(k for k, most in ((1, 4), (2, 10), (4, 60), (8, 1e9)) if s < most)


def _middle(width: float, height: float) -> QRectF:
    """릴스 화면을 꽉 채울 때 보이는 가운데 부분."""
    w, h = min(width, height * W / H), min(height, width * H / W)
    return QRectF((width - w) / 2, (height - h) / 2, w, h)


# ------------------------------------------------------------ 그림
def blurred(img: QImage, w: int, h: int, s: float, bright: float = 1.0, small: bool = False) -> QImage:
    """그림을 w x h 에 꽉 채워서 s 화소만큼 흐린다. small = 줄여서 흐린 그대로 (그릴 때 키운다)."""
    from PIL import Image, ImageFilter
    k = _shrink(s)
    img = cut(img, _middle(img.width(), img.height()), max(2, round(w / k)), max(2, round(h / k)))
    pic = Image.frombuffer("RGBX", (img.width(), img.height()), img.constBits(), "raw", "RGBX", img.bytesPerLine(), 1)
    if bright != 1:
        pic = pic.point([min(255, round(v * bright)) for v in range(256)] * 4)
    if s >= 0.3:
        pic = pic.filter(ImageFilter.GaussianBlur(s / k))
    if not small:
        pic = pic.resize((w, h), Image.Resampling.BICUBIC)
    return QImage(pic.tobytes(), pic.width, pic.height, pic.width * 4, QImage.Format.Format_RGB32).copy()


def photo(cover: QImage, accent: QColor, w: int, h: int, s: float) -> QImage:
    """흐린 배경 사진. 사진이 없는 맵은 강조색에서 검정으로."""
    if not cover.isNull():
        return blurred(cover, w, h, s)
    out = QImage(w, h, QImage.Format.Format_RGB32)
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, accent.darker(140))
    g.setColorAt(1, QColor(14, 17, 28))
    p = QPainter(out)
    p.fillRect(0, 0, w, h, g)
    p.end()
    return out


def draw_shade(p: QPainter, dark: float) -> None:
    """화면 전체를 어둡게. 인스타 글자가 얹히는 위아래는 조금 더."""
    full = QRectF(0, 0, W, H)
    p.fillRect(full, QColor(8, 10, 18, int(255 * dark)))
    g = QLinearGradient(0, 0, 0, H)
    for at, a in ((0, 70), (0.35, 0), (0.65, 0), (1, 120)):
        g.setColorAt(at, QColor(8, 10, 18, a))
    p.fillRect(full, g)


def draw_shadow(p: QPainter, box: QRectF, radius: float, strength: float) -> None:
    """box 둘레로 고르게 번지는 그림자. 화면 끝까지 닿은 쪽은 그림자도 끝까지."""
    far = SPREAD * 3
    x0, y0, x1, y1 = box.getCoords()
    x0, y0 = x0 if x0 > 1 else -far, y0 if y0 > 1 else -far
    x1, y1 = x1 if x1 < W - 1 else W + far, y1 if y1 < H - 1 else H + far
    if strength > 0.004 and x1 > x0 and y1 > y0:
        img = _shadow(round(x1 - x0), round(y1 - y0), round(radius))
        p.save()
        p.setOpacity(p.opacity() * min(1.0, strength))
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRectF(x0 - far, y0 - far, x1 - x0 + 2 * far, y1 - y0 + 2 * far), img)
        p.restore()


@lru_cache(maxsize=16)
def _shadow(w: int, h: int, radius: int) -> QImage:
    """가운데가 까맣고 밖으로 옅어지는 그림 (1/6 크기, 사방에 SPREAD x 3 만큼 여유)."""
    from PIL import Image, ImageFilter
    k, far = 6, SPREAD * 3
    size = (max(2, round((v + 2 * far) / k)) for v in (w, h))
    img = QImage(*size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(img.width() / (w + 2 * far), img.height() / (h + 2 * far))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("black"))
    p.drawRoundedRect(QRectF(far, far, w, h).adjusted(-GROW, -GROW, GROW, GROW), radius + GROW, radius + GROW)
    p.end()
    px = np.frombuffer(img.bits(), np.uint8).reshape(img.height(), img.width(), 4)
    px[..., 3] = np.asarray(Image.fromarray(px[..., 3].copy()).filter(ImageFilter.GaussianBlur(SPREAD / k)))
    return img


# ------------------------------------------------------------ 릴스 (ffmpeg)
def lay(g, what: str, layout: Layout, draw_over, tmp: str, back: Backdrop | None, play, segs, counts,
        scene: str, size: tuple[int, int], out: str) -> None:
    """움직이는 뒷배경 [out]. what = 맵 영상 또는 플레이 영상([scene], size 크기). draw_over(그리개) = 그 위의 어둡기와 그림자."""
    s = sigma(layout.blur)
    k = _shrink(s)
    w, h = round(W / k / 2) * 2, round(H / k / 2) * 2
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.scale(w / W, h / H)
    draw_over(p)
    p.end()
    path = os.path.join(tmp, SHADE)
    img.save(path)
    soft = ""
    if s >= 0.3:                # 색은 반 크기라서 반만큼 흐린다
        soft = f",gblur=sigma={s / k:.3f}:steps=2:planes=1,gblur=sigma={s / k / 2:.3f}:steps=2:planes=6"
    if what == MOVIE:
        movie(g, back, play, segs, counts, _middle(*back.size), (w, h), "ra", soft)
    else:
        r, b = _middle(*size), gain(layout, back)
        g.add(f"[{scene}]crop={r.width():.0f}:{r.height():.0f}:{r.x():.0f}:{r.y():.0f},scale={w}:{h}:flags=bilinear,"
              f"lutyuv=y='min(235,(val-16)*{b:.4f}+16.5)':u='(val-128)*{b:.4f}+128.5':v='(val-128)*{b:.4f}+128.5'{soft}[ra]")
    n = g.input(path)
    g.add(f"[{n}:v]scale=out_color_matrix=bt709:out_range=tv,format=yuva420p[rb]")
    g.add(f"[ra][rb]overlay,scale={W}:{H}:flags=bicubic,setsar=1[{out}]")
