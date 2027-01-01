"""창들이 같이 쓰는 모양."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTranslator, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QApplication, QButtonGroup, QCheckBox, QFrame, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton, QSizePolicy, QSlider, QVBoxLayout, QWidget)

from . import APP_TITLE
from .lang import TEXTS, tr, tr_qt
from .layout import MOVIE, REARS, Layout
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
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{ background: #171a24; border: 1px solid #373d54;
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
QSlider::sub-page:horizontal:disabled {{ background: #3a4260; }}
QSlider::handle:horizontal:disabled {{ background: #6b7288; }}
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
    app.installTranslator(_QtTexts(app))


# ------------------------------------------------------------ 글
class _QtTexts(QTranslator):
    """Qt 가 스스로 넣는 글(색 고르는 창의 버튼 등)도 고른 언어로."""

    def isEmpty(self) -> bool:
        return False

    def translate(self, _context, text, _hint=None, _n=-1):
        return tr_qt(text)


def say(w, text: str, to: str = "setText"):
    """w 에 글을 지금 언어로 넣는다. 원래 글을 적어 두어서 언어를 바꾸면 retranslate 가 다시 넣는다."""
    if text in TEXTS:
        w.setProperty("say:" + to, text)
    getattr(w, to)(tr(text))
    return w


def retranslate() -> None:
    """열려 있는 창의 글을 지금 언어로 바꾼다. 그때그때 달라지는 글은 창이 스스로 다시 넣는다."""
    for w in QApplication.allWidgets():
        for x in (w, *w.actions()):
            for name in x.dynamicPropertyNames():
                to = name.data().decode()
                if to.startswith("say:"):
                    getattr(x, to[4:])(tr(x.property(to)))


def tell(parent, text: str, ok: bool = True) -> None:
    """알림 창."""
    (QMessageBox.information if ok else QMessageBox.warning)(parent, tr(APP_TITLE), text)


def ask(parent, text: str, yes: str, no: str) -> bool:
    """둘 중 하나를 고르는 창. yes 를 눌렀으면 True."""
    box = QMessageBox(QMessageBox.Icon.Question, tr(APP_TITLE), text, parent=parent)
    ok = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
    box.addButton(no, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(ok)
    box.exec()
    chosen = box.clickedButton() is ok
    box.deleteLater()
    return chosen


# ------------------------------------------------------------ 부품
def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    w = say(QLabel(), text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def button(text: str, on=None, name: str = "", tip: str = "") -> QPushButton:
    b = say(QPushButton(), text)
    if name:
        b.setObjectName(name)
    if tip:
        say(b, tip, "setToolTip")
    if on is not None:
        b.clicked.connect(lambda *_: on())
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class Elided(QWidget):
    """칸보다 길면 … 로 줄이는 한 줄 글자."""

    def __init__(self, text: str = "", bold: bool = False, muted: bool = False, px: int = 0, right: bool = False):
        super().__init__()
        self.muted = muted
        self.side = Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft
        f = self.font()
        f.setPixelSize(px or (15 if bold else 13))
        f.setBold(bold)
        self.setFont(f)
        self.setFixedHeight(20 if bold else 18)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.set(text)

    def set(self, text: str) -> None:
        self.text = text
        self.setToolTip(text)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setPen(QColor(MUTED if self.muted else TEXT))
        t = self.fontMetrics().elidedText(self.text, Qt.TextElideMode.ElideRight, self.width())
        p.drawText(self.rect(), int(self.side | Qt.AlignmentFlag.AlignVCenter), t)


def slider(lo: int, hi: int, value: int, on) -> QSlider:
    s = QSlider(Qt.Orientation.Horizontal)
    s.setRange(lo, hi)
    s.setValue(value)
    s.valueChanged.connect(lambda _v: on())
    return s


class _Box(QWidget):
    """설정 창과 편집 창이 같이 쓰는 고르는 칸들. load 로 보여 주고 store 로 적는다."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.rows = QVBoxLayout(self)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(9)

    def percent(self, name: str) -> QSlider:
        row, text = QHBoxLayout(), label("", "muted")
        s = slider(0, 100, 0, lambda: (text.setText(f"{s.value()}%"), self.changed.emit()))
        text.setFixedWidth(42)
        head = label(name, "muted")
        head.setFixedWidth(78)
        for w, stretch in ((head, 0), (s, 1), (text, 0)):
            row.addWidget(w, stretch)
        self.rows.addLayout(row)
        return s


class BackdropBox(_Box):
    """플레이 뒤에 맵 영상·사진을 깔지와 그 어둡기."""

    def __init__(self, lay: Layout):
        super().__init__()
        self.on = say(QCheckBox(), "플레이 뒤에 맵 영상 깔기 (없으면 사진)")
        self.rows.addWidget(self.on)
        self.dim = self.percent("어둡기 (dim)")
        self.on.toggled.connect(self._toggled)
        self.load(lay)

    def _toggled(self, on: bool) -> None:
        self.dim.setEnabled(on)
        self.changed.emit()

    def load(self, lay: Layout) -> None:
        self.on.setChecked(lay.backdrop)
        self.dim.setEnabled(lay.backdrop)
        self.dim.setValue(lay.dim)

    def store(self, lay: Layout) -> None:
        lay.backdrop, lay.dim = self.on.isChecked(), self.dim.value()


class RearBox(_Box):
    """영상과 인포 창 뒤에 무엇을 얼마나 흐리게 깔지, 그림자는 얼마나 넣을지."""

    def __init__(self, lay: Layout):
        super().__init__()
        row, self.kinds = QHBoxLayout(), QButtonGroup(self)
        for k, name in REARS.items():
            b = button(name, tip="영상이 없는 맵은 사진으로 깔아요" if k == MOVIE else "")
            b.setCheckable(True)
            b.kind = k
            self.kinds.addButton(b)
            row.addWidget(b, 1)
        self.kinds.buttonClicked.connect(lambda _b: self.changed.emit())
        self.rows.addLayout(row)
        self.blur, self.shadow = self.percent("흐림"), self.percent("그림자")
        self.load(lay)

    def load(self, lay: Layout) -> None:
        for b in self.kinds.buttons():
            b.setChecked(b.kind == lay.rear)
        self.blur.setValue(lay.blur)
        self.shadow.setValue(lay.shadow)

    def store(self, lay: Layout) -> None:
        lay.rear, lay.blur, lay.shadow = self.kinds.checkedButton().kind, self.blur.value(), self.shadow.value()

    def seen(self, on: bool) -> None:
        """뒤가 안 보이는 배치에서는 그림자만 고를 수 있다."""
        for w in (*self.kinds.buttons(), self.blur):
            w.setEnabled(on)


class Swatch(QAbstractButton):
    """누르면 고르는 색. 지금 쓰는 색에는 고리를 두른다."""

    def __init__(self, color: str, on):
        super().__init__()
        self.color = QColor(color)
        self.setCheckable(True)
        self.setFixedSize(28, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda *_: on())

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.color)
        p.drawEllipse(QRectF(5, 5, 18, 18))
        if self.isChecked() or self.underMouse():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 235 if self.isChecked() else 90), 2))
            p.drawEllipse(QRectF(2, 2, 24, 24))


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
