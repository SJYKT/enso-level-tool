"""편집기에서 영상에 새길 자막과 게시글을 따로 입력한다."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout,
                               QLineEdit, QPlainTextEdit, QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from .lang import tr
from .layout import H, W
from .play import FPS
from .reel_text import Post, Subtitle, account_name
from .ui import button, label, say


def _box(parent):
    box = QVBoxLayout(parent)
    box.setContentsMargins(0, 0, 6, 0)
    box.setSpacing(9)
    return box


def _number(low, high):
    spin = QSpinBox()
    spin.setRange(low, high)
    return spin


class SubtitleBox(QWidget):
    changed = Signal()

    def __init__(self, cues: list[Subtitle], now, seek):
        super().__init__()
        self.cues = cues
        self.now, self.seek = now, seek
        self.loading = True
        if not cues:
            cues.append(Subtitle())
        box = _box(self)
        box.addWidget(label("영상 자막", "h2"))
        row = QHBoxLayout()
        self.pick = QComboBox()
        self.pick.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        for i in range(len(cues)):
            self.pick.addItem(self._name(i))
        row.addWidget(self.pick, 1)
        row.addWidget(button("추가", self._add))
        row.addWidget(button("삭제", self._delete))
        box.addLayout(row)
        self.text = say(QPlainTextEdit(), "자막을 입력하세요. Enter로 줄을 바꿔요.", "setPlaceholderText")
        self.text.setFixedHeight(100)
        box.addWidget(self.text)
        box.addWidget(label("화면에서 글자를 끌어 옮기고 모서리로 크기를 바꿔요.", "muted", True))
        self.guides = say(QCheckBox(), "인스타에서 가려지는 곳")
        box.addWidget(self.guides)

        grid = QGridLayout()
        self.size, self.outline = _number(20, 200), _number(0, 24)
        self.x, self.y = _number(0, W), _number(0, H)
        self.color = button("글자색", lambda: self._color("color"))
        self.edge = button("외곽선 색", lambda: self._color("edge"))
        for col, (title, field, ink, coord) in enumerate((
                ("글자 크기", self.size, self.color, self.x), ("외곽선 두께", self.outline, self.edge, self.y))):
            grid.addWidget(label(title, "muted"), 0, col)
            grid.addWidget(field, 1, col)
            grid.addWidget(ink, 2, col)
            grid.addWidget(label(("X", "Y")[col], "muted"), 3, col)
            grid.addWidget(coord, 4, col)
            grid.setColumnStretch(col, 1)
        box.addLayout(grid)
        row = QHBoxLayout()
        self.emphasis = say(QCheckBox(), "마지막 줄 강조")
        self.accent = button("강조색", lambda: self._color("accent"))
        row.addWidget(self.emphasis, 1)
        row.addWidget(self.accent)
        box.addLayout(row)
        self.shadow = say(QCheckBox(), "그림자")
        box.addWidget(self.shadow)
        box.addWidget(label("표시 시간 · 릴스 기준 초", "h2"))
        grid = QGridLayout()
        self.start, self.end = QDoubleSpinBox(), QDoubleSpinBox()
        for col, (title, spin) in enumerate((("표시 시작", self.start), ("표시 종료", self.end))):
            spin.setDecimals(3)
            spin.setRange(0, 900)
            spin.setSingleStep(0.1)
            grid.addWidget(label(title, "muted"), 0, col)
            grid.addWidget(spin, 1, col)
            grid.addWidget(button("현재 시각", lambda s=spin: s.setValue(self.now())), 2, col)
            grid.setColumnStretch(col, 1)
        say(self.end, "끝까지", "setSpecialValueText")
        box.addLayout(grid)
        box.addWidget(button("자막 시작으로 이동", lambda: self.seek(self.start.value()), "flat"))
        self.warning = label("", "muted", True)
        box.addWidget(self.warning)
        box.addStretch(1)

        self.duration = 0
        self.pick.currentIndexChanged.connect(self.select)
        self.text.textChanged.connect(self._store)
        self.shadow.toggled.connect(self._store)
        self.emphasis.toggled.connect(self._emphasis)
        for field in (self.x, self.y, self.size, self.outline, self.start, self.end):
            field.valueChanged.connect(self._store)
        self.select(0)

    def _name(self, i):
        title = self.cues[i].text.strip().split("\n")[0]
        return f"{i + 1:02d}   {title[:18]}"

    def _add(self):
        base = self.cues[self.pick.currentIndex()]
        self.cues.append(replace(base, text="", start=round(self.now(), 3), end=0))
        self.pick.addItem(self._name(len(self.cues) - 1))
        self.select(len(self.cues) - 1)
        self.text.setFocus()

    def _delete(self):
        i = self.pick.currentIndex()
        if len(self.cues) == 1:
            self.cues[0] = Subtitle()
        else:
            self.cues.pop(i)
            self.pick.blockSignals(True)
            self.pick.removeItem(i)
            self.pick.blockSignals(False)
        for j in range(len(self.cues)):
            self.pick.setItemText(j, self._name(j))
        self.select(min(i, len(self.cues) - 1))
        self.changed.emit()

    def select(self, i):
        self.loading = True
        self.pick.blockSignals(True)
        self.pick.setCurrentIndex(i)
        self.pick.blockSignals(False)
        q = self.cues[i]
        if self.text.toPlainText() != q.text:
            self.text.setPlainText(q.text)
        for field in ("size", "x", "y", "outline", "start", "end"):
            getattr(self, field).setValue(getattr(q, field))
        self.shadow.setChecked(q.shadow)
        self.emphasis.setChecked(bool(q.accent))
        self.accent.setEnabled(bool(q.accent))
        for field in ("color", "edge", "accent"):
            color = QColor(getattr(q, field) or "#ffe063")
            ink = "#0b0d16" if color.lightness() > 140 else "#ffffff"
            getattr(self, field).setStyleSheet(f"background:{color.name()}; color:{ink}; border:1px solid #66708a")
        self.loading = False
        self.check(self.duration)

    def _emphasis(self, on):
        if not self.loading:
            i = self.pick.currentIndex()
            self.cues[i] = replace(self.cues[i], accent="#ffe063" if on else "")
            self.select(i)
            self.changed.emit()

    def _color(self, field):
        i = self.pick.currentIndex()
        q = self.cues[i]
        color = QColorDialog.getColor(QColor(getattr(q, field)), self, getattr(self, field).text())
        if color.isValid():
            self.cues[i] = replace(q, **{field: color.name()})
            self.select(i)
            self.changed.emit()

    def _store(self):
        if self.loading:
            return
        i = self.pick.currentIndex()
        self.cues[i] = replace(self.cues[i], text=self.text.toPlainText(), x=self.x.value(), y=self.y.value(),
                               size=self.size.value(), outline=self.outline.value(), shadow=self.shadow.isChecked(),
                               start=self.start.value(), end=self.end.value())
        self.pick.setItemText(i, self._name(i))
        self.check(self.duration)
        self.changed.emit()

    def check(self, duration):
        self.duration = duration
        for i, q in enumerate(self.cues):
            a, b = q.frames(FPS)
            if q.text.strip() and ((b is not None and b <= a) or a >= round(duration * FPS)):
                self.warning.setText(tr("자막 {i}의 시작과 종료를 릴스 길이에 맞게 확인해 주세요.", i=i + 1))
                return False
        self.warning.clear()
        return True


class PostBox(QWidget):
    changed = Signal()
    PRESETS = ("osu", "rhythmgame", "drawing", "indiegame", "vocaloid", "teto", "tetoris", "kasaneteto")

    def __init__(self, edit, intro):
        super().__init__()
        self.edit = edit
        box = _box(self)
        box.addWidget(label("Instagram 게시글", "h2"))
        box.addWidget(label("제목은 게시글 첫 줄에 들어가요.", "muted", True))
        self.title = say(QLineEdit(edit.post.title), "릴스 제목", "setPlaceholderText")
        self.description = say(QPlainTextEdit(), "설명", "setPlaceholderText")
        self.description.setFixedHeight(112)
        self.description.setPlainText(edit.post.description)
        self.tags = say(QLineEdit(edit.post.tags), "해시태그 · 공백 또는 쉼표로 구분", "setPlaceholderText")
        for field in (self.title, self.description, self.tags):
            box.addWidget(field)
            field.textChanged.connect(self._store)
        box.addWidget(label("자주 쓰는 해시태그", "muted"))
        grid = QGridLayout()
        grid.setSpacing(5)
        self.tag_buttons = {}
        for index, name in enumerate(self.PRESETS):
            chip = button("#" + name, lambda tag=name: self._toggle_tag(tag))
            chip.setCheckable(True)
            chip.setStyleSheet("QPushButton { padding: 4px 6px; }")
            grid.addWidget(chip, index // 2, index % 2)
            self.tag_buttons[name] = chip
        box.addLayout(grid)
        box.addWidget(button("소개 글 불러오기", lambda: self.description.appendPlainText(intro), "flat"))
        self.count = label("", "muted")
        box.addWidget(self.count)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFixedHeight(100)
        box.addWidget(self.preview)
        box.addWidget(label("Instagram 자동 게시", "h2"))
        box.addWidget(label("Windows 자격 증명 관리자에 ENSO Reels/Instagram을 먼저 등록하세요.", "muted", True))
        self.target = say(QLineEdit(), "게시할 계정 @아이디", "setPlaceholderText")
        self.target.setMaxLength(31)
        box.addWidget(self.target)
        self.send = say(QCheckBox(), "이번 제작 후 바로 게시")
        box.addWidget(self.send)
        self.warning = label("", "muted", True)
        box.addWidget(self.warning)
        box.addStretch(1)
        self.target.textChanged.connect(lambda: self.changed.emit())
        self.send.toggled.connect(lambda: self.changed.emit())
        self._store()

    def _toggle_tag(self, name):
        if self.tag_buttons[name].isChecked():
            self.tags.setText((self.tags.text().rstrip() + " #" + name).lstrip())
        else:
            # Match whole tags, so removing #teto leaves #kasaneteto and #tetoris intact.
            self.tags.setText(" ".join("#" + t for t in self.edit.post.tag_names if t.casefold() != name))

    def _store(self):
        self.edit.post = Post(self.title.text(), self.description.toPlainText(), self.tags.text())
        selected = {t.casefold() for t in self.edit.post.tag_names}
        for name, chip in self.tag_buttons.items():
            chip.setChecked(name in selected)
        self.preview.setPlainText(self.edit.post.caption)
        self.count.setText(f"{len(self.edit.post.caption):,} / 2,200")
        self.changed.emit()

    def account(self):
        return account_name(self.target.text()) if self.send.isChecked() else ""

    def check(self, seconds):
        error = self.edit.post.error()
        if self.send.isChecked() and not error:
            if not self.account():
                error = "게시할 Instagram 아이디를 확인해 주세요."
            elif not 3 <= seconds <= 900:
                error = "게시할 영상은 3초 이상, 15분 이하여야 해요."
        self.warning.setText(tr(error))
        return not self.send.isChecked() or not error
