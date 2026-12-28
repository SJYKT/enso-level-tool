"""창들이 같이 쓰는 모양."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout,
                               QWidget)

from .panel import draw_art, font_family

BG, CARD, LINE, TEXT, MUTED, ACCENT = "#12141c", "#1b1e2a", "#2b3042", "#e9ebf3", "#9aa1b6", "#7aa2ff"

QSS = f"""
* {{ color: {TEXT}; }}
QWidget#root, QDialog {{ background: {BG}; }}
QFrame#card {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 12px; }}
QLabel {{ background: transparent; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#h1 {{ font-size: 21px; font-weight: 700; }}
QLabel#h2 {{ font-size: 15px; font-weight: 700; }}
QPushButton {{ background: #2a2f42; border: 1px solid #373d54; border-radius: 8px; padding: 7px 14px; }}
QPushButton:hover {{ background: #343a51; }}
QPushButton:pressed {{ background: #242838; }}
QPushButton:disabled {{ color: #6b7288; background: #20232f; border-color: #2a2e3d; }}
QPushButton:checked {{ background: #33447a; border-color: {ACCENT}; }}
QPushButton#primary {{ background: {ACCENT}; border: none; color: #0b0d16; font-weight: 700; padding: 8px 16px; }}
QPushButton#primary:hover {{ background: #93b4ff; }}
QPushButton#primary:disabled {{ background: #3a4260; color: #9aa1b6; }}
QPushButton#flat {{ background: transparent; border: none; color: {MUTED}; padding: 4px 8px; }}
QPushButton#flat:hover {{ color: {TEXT}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #394058; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QProgressBar {{ background: #242838; border: none; border-radius: 5px; height: 10px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 5px; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit {{ background: #171a24; border: 1px solid #373d54;
  border-radius: 7px; padding: 6px 8px; selection-background-color: #45609f; }}
QComboBox QAbstractItemView {{ background: #171a24; border: 1px solid #373d54; selection-background-color: #33447a; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 17px; height: 17px; border-radius: 5px; border: 1px solid #4a5270; background: #171a24; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url(PIC_check); }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 20px; border: none; background: transparent; }}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; margin: 3px 3px 0 0; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; margin: 0 3px 3px 0; }}
QAbstractSpinBox::up-arrow {{ image: url(PIC_up); width: 9px; height: 9px; }}
QAbstractSpinBox::down-arrow, QComboBox::down-arrow {{ image: url(PIC_down); width: 9px; height: 9px; }}
QSlider::groove:horizontal {{ background: #2a2f42; height: 5px; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; width: 15px; height: 15px; margin: -5px 0; border-radius: 7px; }}
QMenu {{ background: {CARD}; border: 1px solid {LINE}; padding: 5px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 5px; }}
QMenu::item:selected {{ background: #33447a; }}
QToolTip {{ background: {CARD}; color: {TEXT}; border: 1px solid {LINE}; padding: 4px; }}
"""


def apply_style(app: QApplication) -> None:
    import os
    import tempfile
    app.setStyle("Fusion")
    f = QFont([font_family(), "Malgun Gothic"])
    f.setPixelSize(14)
    app.setFont(f)
    qss = QSS
    for name, color, pts in (("check", "#0b0d16", [(8, 18), (15, 25), (27, 10)]),
                             ("up", MUTED, [(6, 23), (17, 11), (28, 23)]),
                             ("down", MUTED, [(6, 11), (17, 23), (28, 11)])):
        img = QImage(34, 34, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(color), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPolyline([QPointF(*q) for q in pts])
        p.end()
        path = os.path.join(tempfile.gettempdir(), f"enso_reels_{name}.png")     # QSS 는 파일로 된 그림만 받는다
        img.save(path)
        qss = qss.replace(f"PIC_{name}", path.replace("\\", "/"))
    app.setStyleSheet(qss)


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def button(text: str, on=None, name: str = "", tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    if tip:
        b.setToolTip(tip)
    if on is not None:
        b.clicked.connect(lambda *_: on())
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def slider(lo: int, hi: int, value: int, on) -> QSlider:
    s = QSlider(Qt.Orientation.Horizontal)
    s.setRange(lo, hi)
    s.setValue(value)
    s.valueChanged.connect(lambda _v: on())
    return s


class BackdropBox(QWidget):
    """맵 영상·사진을 깔지와 그 어둡기 (설정 창과 편집 창이 같이 쓴다)."""
    changed = Signal()

    def __init__(self, on: bool, dim: int):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(9)
        self.on = QCheckBox("플레이 뒤에 맵 영상 깔기 (없으면 사진)")
        self.on.setChecked(on)
        self.on.toggled.connect(self._show)
        v.addWidget(self.on)
        row = QHBoxLayout()
        row.addWidget(label("어둡기 (dim)", "muted"))
        self.dim = slider(0, 100, dim, self._show)
        row.addWidget(self.dim, 1)
        self.text = label("", "muted")
        self.text.setFixedWidth(42)
        row.addWidget(self.text)
        v.addLayout(row)
        self._show()

    def _show(self, *_a) -> None:
        self.dim.setEnabled(self.on.isChecked())
        self.text.setText(f"{self.dim.value()}%")
        self.changed.emit()

    def set(self, on: bool, dim: int) -> None:
        self.on.setChecked(on)
        self.dim.setValue(dim)


def card() -> QFrame:
    f = QFrame()
    f.setObjectName("card")
    return f


def thumb(path: str, size: int, ratio: float = 1.0) -> QPixmap:
    """둥근 모서리 커버 그림."""
    n = int(size * ratio)
    img = QImage(n, n, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    draw_art(p, QRectF(0, 0, n, n), QImage(path) if path else QImage(), n * 0.14, QColor(ACCENT))
    p.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(ratio)
    return pm


def app_icon(recording: bool = False) -> QIcon:
    """원(ENSO) 안에 재생 표시. 녹화 중이면 빨간 점."""
    icon = QIcon()
    for n in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(QSize(n, n))
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#141826"))
        p.drawRoundedRect(QRectF(0, 0, n, n), n * 0.24, n * 0.24)
        p.setPen(QPen(QColor(ACCENT), max(1.5, n * 0.09), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        m = n * 0.19
        p.drawArc(QRectF(m, m, n - 2 * m, n - 2 * m), 60 * 16, 320 * 16)
        path = QPainterPath(QPointF(n * 0.43, n * 0.36))
        path.lineTo(n * 0.43, n * 0.64)
        path.lineTo(n * 0.66, n * 0.5)
        path.closeSubpath()
        p.fillPath(path, QColor("white"))
        if recording:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#ff4d5e"))
            p.drawEllipse(QRectF(n * 0.6, n * 0.6, n * 0.38, n * 0.38))
        p.end()
        icon.addPixmap(pm)
    return icon


def clock_text(sec: float) -> str:
    s = max(0, int(round(sec)))
    return f"{s // 60}:{s % 60:02d}"
