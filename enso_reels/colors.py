"""강조색과 난이도 색: 레벨의 노트 색, 배경 사진에서 뽑은 색, 게임이 별 수에 쓰는 색."""
from __future__ import annotations

import json

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage

DARK_INK, LIGHT_INK = "#0b0d16", "#ffffff"
# ENSO 가 난이도(별 수)에 쓰는 색: difficulty_data.gd 의 COLOR_STOPS 그대로 (9 부터는 검정). osu! 와 같은데 마지막만 다르다
STARS = [(0.0, (0.666667, 0.666667, 0.666667)), (0.1, (0.258824, 0.564706, 0.984314)), (1.25, (0.309804, 0.752941, 1.0)),
         (2.0, (0.309804, 1.0, 0.835294)), (2.5, (0.486275, 1.0, 0.309804)), (3.3, (0.964706, 0.941176, 0.360784)),
         (4.2, (1.0, 0.501961, 0.407843)), (4.9, (1.0, 0.305882, 0.435294)), (5.8, (0.776471, 0.270588, 0.721569)),
         (6.7, (0.396078, 0.388235, 0.870588)), (7.7, (0.094118, 0.082353, 0.556863)), (9.0, (0.094, 0.082, 0.259))]


def star_color(stars: float, osu: bool = False) -> QColor:
    """게임의 난이도 목록에서 그 별 수가 보이는 색."""
    if stars >= 9:
        return QColor("black")
    stops = [*STARS[:-1], (9.0, (0.0, 0.0, 0.0))] if osu else STARS
    at = [r for r, _ in stops]
    return QColor.fromRgbF(*(float(np.interp(stars, at, [c[i] for _, c in stops])) for i in range(3)))


def level_colors(raw) -> list[str]:
    """.enso 의 color_scheme 글자 → 색 목록 (같은 색은 한 번만)."""
    if isinstance(raw, (list, tuple)):
        parts = [str(x) for x in raw]
    else:
        try:
            parts = [str(x) for x in json.loads(raw)]
        except (TypeError, ValueError):
            parts = str(raw or "").strip("[] ").replace('"', "").replace("'", "").split(",")
    return list(dict.fromkeys(QColor(p.strip()).name() for p in parts if QColor.isValidColorName(p.strip())))


def _light(c: QColor) -> float:
    return 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()


def readable(c: QColor) -> QColor:
    """어두운 인포 창 위에서도 보이게 밝힌 색."""
    out = QColor(c)
    for _ in range(12):
        if _light(out) >= 0.52:
            break
        out = QColor.fromRgbF(*(v + (1 - v) * 0.16 for v in (out.redF(), out.greenF(), out.blueF())))
    return out


def ink_on(c: QColor) -> QColor:
    """그 색 바탕에서 잘 읽히는 글자색."""
    lin = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (c.redF(), c.greenF(), c.blueF())]
    return QColor(DARK_INK if 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2] > 0.18 else LIGHT_INK)


def accent_for(colors: list[str]) -> QColor:
    """레벨 색 가운데 가장 또렷한 색 (전부 흰색·회색이면 기본 파랑)."""
    best = max((QColor(c) for c in colors), key=lambda c: c.hsvSaturationF() * (0.4 + c.valueF()), default=QColor())
    if not best.isValid() or best.hsvSaturationF() < 0.12:
        best = QColor("#7aa2ff")
    return readable(best)


def picture_colors(img: QImage) -> list[str]:
    """배경 사진에서 강조색으로 쓸 만한 색 2개: 넓게 쓰였거나 또렷하면서, 서로 다른 것."""
    if img.isNull():
        return []
    small = img.scaled(72, 72, Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_RGB32)
    lab = _oklab(np.frombuffer(small.constBits(), np.uint8).reshape(-1, 4)[:, 2::-1] / 255.0)
    vivid = np.hypot(lab[:, 1], lab[:, 2])
    mid = [lab[np.abs(lab - lab.mean(axis=0)).sum(axis=1).argmin()]]
    for _ in range(11):                             # 서로 먼 색부터 골라 비슷한 색끼리 모은다
        mid.append(lab[np.min([((lab - m) ** 2).sum(axis=1) for m in mid], axis=0).argmax()])
    mid = np.array(mid)
    for _ in range(12):
        near = ((lab[:, None] - mid[None]) ** 2).sum(axis=2).argmin(axis=1)
        mid = np.array([lab[near == i].mean(axis=0) if (near == i).any() else m for i, m in enumerate(mid)])
    found = []
    for i in range(len(mid)):
        group = near == i
        if group.mean() > 0.004:                    # 묶음에서 또렷한 쪽 절반의 색
            c = lab[group & (vivid >= np.median(vivid[group]))].mean(axis=0)
            c, score = _bright(c), group.mean() ** 0.45 * (np.hypot(c[1], c[2]) + 0.015) * np.clip((c[0] - 0.12) * 4, 0.05, 1)
            found.append((score, c))
    first = max(found, key=lambda x: x[0])[1]
    second = max(found, key=lambda x: x[0] * min(1, np.linalg.norm(x[1] - first) / 0.16) ** 2)[1]
    return list(dict.fromkeys(readable(_qcolor(c)).name() for c in (first, second)))


def _bright(lab: np.ndarray) -> np.ndarray:
    """어두운 인포 창 위에서 강조색으로 쓸 만큼 밝고 또렷하게. 회색은 회색 그대로."""
    c = float(np.hypot(lab[1], lab[2]))
    k = min(0.19, max(0.08, c * 1.15)) / c if c > 0.025 else 1.0
    out = np.array([min(0.95, max(0.72, lab[0])), lab[1] * k, lab[2] * k])
    while k > 0.05 and not (-1e-3 <= _rgb(out)).all() & (_rgb(out) <= 1.001).all():      # 화면에 없는 색이면 조금씩 옅게
        k *= 0.95
        out[1:] = lab[1] * k, lab[2] * k
    return out


TO_LMS = np.array([[0.4122214708, 0.2119034982, 0.0883024619], [0.5363325363, 0.6806995451, 0.2817188376],
                   [0.0514459929, 0.1073969566, 0.6299787005]])
TO_LAB = np.array([[0.2104542553, 1.9779984951, 0.0259040371], [0.7936177850, -2.4285922050, 0.7827717662],
                   [-0.0040720468, 0.4505937099, -0.8086757660]])


def _oklab(rgb: np.ndarray) -> np.ndarray:
    """색(0~1) → 눈으로 느끼는 차이와 비슷하게 잴 수 있는 좌표 OKLab (밝기, 색 둘)."""
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return np.cbrt(lin @ TO_LMS) @ TO_LAB


def _rgb(lab: np.ndarray) -> np.ndarray:
    lin = (lab @ np.linalg.inv(TO_LAB)) ** 3 @ np.linalg.inv(TO_LMS)
    return np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.maximum(lin, 0) ** (1 / 2.4) - 0.055)


def _qcolor(lab: np.ndarray) -> QColor:
    return QColor.fromRgbF(*(float(v) for v in np.clip(_rgb(lab), 0, 1)))
