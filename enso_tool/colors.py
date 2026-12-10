"""배경 이미지에서 대표색 추천 (기본 2개)."""
from __future__ import annotations

import colorsys
import io

from PIL import Image


def suggest_colors(image_bytes: bytes, n: int = 2) -> list[str]:
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    img.thumbnail((96, 96))
    q = img.quantize(colors=max(8, n * 3), method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    counts = sorted(q.getcolors(), reverse=True)
    cands = []
    total = sum(c for c, _ in counts) or 1
    for count, idx in counts:
        r, g, b = pal[idx * 3: idx * 3 + 3]
        h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        score = (count / total) * (0.25 + s) * (0.3 + (1 - abs(l - 0.6)))
        cands.append((score, h, l, s))
    cands.sort(reverse=True)
    picked = []
    for score, h, l, s in cands:
        if all(min(abs(h - ph), 1 - abs(h - ph)) > 0.08 or abs(l - pl) > 0.25 for _, ph, pl, _ in picked):
            picked.append((score, h, l, s))
        if len(picked) == n:
            break
    for c in cands:     # 서로 다른 색이 모자라면 남은 후보로
        if len(picked) >= n:
            break
        if c not in picked:
            picked.append(c)
    while len(picked) < n:
        picked.append(cands[0] if cands else (0, 0.95, 0.85, 0.9))
    out = []
    for _, h, l, s in picked:
        # 게임 화면에서 잘 보이도록 밝고 부드러운 톤으로
        l = min(0.86, max(0.68, l))
        s = min(0.9, max(0.45, s))
        r, g, b = colorsys.hls_to_rgb(h, l, s)
        out.append("#%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255)))
    return out
