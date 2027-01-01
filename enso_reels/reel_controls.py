"""편집기에서 영상에 새길 자막과 게시글을 따로 입력한다."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QInputDialog,
                               QLineEdit, QPlainTextEdit, QSizePolicy, QSpinBox, QTextEdit, QVBoxLayout, QWidget)

from .insta_dialog import TokenDialog, until_text
from .lang import tr
from .layout import H, W
from .play import FPS
from .reel_text import DAYS, MAX_TAGS, Post, Subtitle, account_name, from_template
from .settings import Settings
from .tags import GROUPS, TagGroup
from .subtitles import sprite
from .ui import Swatch, ask, button, clock_text, label, say

PALETTE = ("#ffffff", "#7be9ff", "#ff8fd0", "#ffe063", "#9dff8f", "#ff8a7a", "#c3a6ff")


def _box(parent):
    box = QVBoxLayout(parent)
    box.setContentsMargins(0, 0, 6, 0)
    box.setSpacing(9)
    return box


def _number(low, high):
    spin = QSpinBox()
    spin.setRange(low, high)
    return spin


class Words(QTextEdit):
    """글을 적고, 고른 글자에 색을 칠하는 칸. 색은 문서가 들고 있어서 고쳐 적어도 그 글자를 따라간다."""

    def __init__(self):
        super().__init__()
        self.setAcceptRichText(False)

    def show_text(self, text: str, marks: tuple) -> None:
        if (text, marks) == self.read():
            return
        self.setPlainText(text)
        c = QTextCursor(self.document())
        c.select(QTextCursor.SelectionType.Document)
        c.setCharFormat(QTextCharFormat())          # 새 글이 앞 글의 색을 물려받지 않게
        for a, b, color in marks:
            c.setPosition(_units(text[:a]))
            c.setPosition(_units(text[:b]), QTextCursor.MoveMode.KeepAnchor)
            self._paint(c, color)
        self.document().clearUndoRedoStacks()

    def read(self) -> tuple[str, tuple]:
        """(글, 칠한 글자들)."""
        text, marks, at, block = self.toPlainText(), [], 0, self.document().begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                piece = it.fragment()
                n, f = len(piece.text()), piece.charFormat()
                if f.hasProperty(QTextFormat.Property.ForegroundBrush):
                    color = f.foreground().color().name()
                    if marks and marks[-1][1:] == (at, color):
                        marks[-1] = (marks[-1][0], at + n, color)
                    else:
                        marks.append((at, at + n, color))
                at += n
                it += 1
            at, block = at + 1, block.next()
        return text, tuple(marks)

    def part(self) -> bool:
        """글의 한 부분만 골랐는지."""
        c = self.textCursor()
        return c.hasSelection() and len(c.selectedText()) < len(self.toPlainText())

    def paint(self, color: str) -> None:
        """고른 글자에 색을 칠한다. "" 이면 지운다."""
        self._paint(self.textCursor(), color)

    @staticmethod
    def _paint(c: QTextCursor, color: str) -> None:
        f = QTextCharFormat()
        if color:
            f.setForeground(QColor(color))
        c.setCharFormat(f)


def _units(text: str) -> int:
    """Qt 가 세는 글자 수 (이모지는 둘)."""
    return len(text.encode("utf-16-le")) // 2


class SubtitleBox(QWidget):
    changed = Signal()

    def __init__(self, edit, now, seek, sample=None, settings: Settings | None = None, play: str = ""):
        """sample = osu! 릴스에서 본보기 글을 만들어 주는 것. play = 지금 편집하는 판."""
        super().__init__()
        self.edit, self.cues = edit, edit.subtitles
        cues = self.cues
        self.now, self.seek, self.sample = now, seek, sample
        self.settings, self.play = settings or Settings(), play
        self.stopped = False            # 다음 릴스에도 넣던 글을 그만 넣기로 했는지
        self.loading = True
        if not cues:
            cues.append(Subtitle())
        box = _box(self)
        box.addWidget(label("자막 템플릿", "h2"))
        row = QHBoxLayout()
        self.saved = say(QComboBox(), "저장한 템플릿이 없어요", "setPlaceholderText")
        self.saved.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        row.addWidget(self.saved, 1)
        self.load_btn = button("불러오기", self._load)
        row.addWidget(self.load_btn)
        box.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(button("지금 자막을 템플릿으로 저장", self._save), 1)
        self.drop_btn = button("삭제", self._drop)
        row.addWidget(self.drop_btn)
        box.addLayout(row)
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
        self.late = label("", "", True)
        self.late.setStyleSheet("color: #ffb86b")
        self.late_btn = button("처음부터 끝까지 보이기", self._whole)
        box.addWidget(self.late)
        box.addWidget(self.late_btn)
        self.text = say(Words(), "자막을 입력하세요. Enter로 줄을 바꿔요.", "setPlaceholderText")
        self.text.setFixedHeight(100)
        box.addWidget(self.text)
        row = QHBoxLayout()
        row.setSpacing(2)
        for color in PALETTE:
            row.addWidget(Swatch(color, lambda color=color: self._ink(color)))
        row.addStretch(1)
        box.addLayout(row)
        box.addWidget(label("글자를 끌어서 고르고 색을 누르면 그 글자만 바뀌어요.", "muted", True))
        if sample is not None:
            box.addWidget(button("Day 1 넣기", self._sample, tip="Day 1 of playing OSU! … 글을 넣어요"))
        self.keep = say(QCheckBox(), "다음 osu! 릴스에도 넣기 (Day 수는 날마다 +1)")
        self.keep.setVisible(sample is not None)
        box.addWidget(self.keep)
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
        self._templates(edit.template)
        self.pick.currentIndexChanged.connect(self.select)
        self.text.textChanged.connect(self._store)
        self.shadow.toggled.connect(self._store)
        self.keep.toggled.connect(self._keep)
        self.emphasis.toggled.connect(self._emphasis)
        for field in (self.x, self.y, self.size, self.outline, self.start, self.end):
            field.valueChanged.connect(self._store)
        self.select(0)

    # ------------------------------------------------ 템플릿
    def _templates(self, chosen: str = "") -> None:
        """저장해 둔 것들을 보여 준다. 최근에 쓴 것이 맨 위."""
        names = [t["name"] for t in self.settings.templates]
        self.saved.clear()
        self.saved.addItems(names)
        self.saved.setCurrentIndex(names.index(chosen) if chosen in names else 0 if names else -1)
        for w in (self.saved, self.load_btn, self.drop_btn):
            w.setEnabled(bool(names))

    def showEvent(self, e) -> None:  # noqa: N802
        self._templates(self.saved.currentText())       # 그새 다른 편집 창에서 저장한 것
        super().showEvent(e)

    def _unsaved(self) -> bool:
        """지금 적은 자막이 어느 템플릿에도 없는 것인지. 날수만 다르면 같은 것으로 본다."""
        def plain(texts):
            return [DAYS.sub("", x).split() for x in texts if x.strip()]
        now = plain(q.text for q in self.cues)
        return bool(now) and all(now != plain(Subtitle.load(d).text for d in t["cues"]) for t in self.settings.templates)

    def _load(self):
        t = self.settings.template(self.saved.currentText())
        if t is None or self._unsaved() and not ask(self, tr("지금 적은 자막을 지우고 불러올까요?"), tr("불러오기"), tr("취소")):
            return
        self.cues[:] = from_template(t, self.play) or [Subtitle()]
        self.edit.template = t["name"]
        self.pick.blockSignals(True)
        self.pick.clear()
        self.pick.addItems([self._name(i) for i in range(len(self.cues))])
        self.pick.blockSignals(False)
        i = next((i for i, q in enumerate(self.cues) if DAYS.search(q.text)), 0)
        self.select(i)
        self.changed.emit()
        self._to_day()

    def _to_day(self):
        """바로 날수를 고쳐 적게 그 숫자를 골라 둔다."""
        self.text.setFocus()
        text = self.text.toPlainText()
        m, c = DAYS.search(text), self.text.textCursor()
        if m:
            a, b = m.span(1 if m[1] else 2)
            c.setPosition(_units(text[:a]))
            c.setPosition(_units(text[:b]), QTextCursor.MoveMode.KeepAnchor)
        self.text.setTextCursor(c)

    def _save(self):
        texts = [q.text for q in self.cues if q.text.strip()]
        if not texts:
            self.warning.setText(tr("자막을 먼저 적어 주세요."))
            self.text.setFocus()
            return
        name = self.edit.template or " ".join(DAYS.sub("", texts[0]).split())[:24] or texts[0][:24]
        name, ok = QInputDialog.getText(self, tr("자막 템플릿"), tr("템플릿 이름 (같은 이름이 있으면 바뀌어요)"), text=name)
        if ok and name.strip():
            self.edit.template = name.strip()
            self.settings.keep_template(self.edit.template, self.cues, self.play)
            self.settings.save()
            self._templates(self.edit.template)

    def _drop(self):
        name = self.saved.currentText()
        if name and ask(self, tr("'{name}' 템플릿을 지울까요?", name=name), tr("삭제"), tr("취소")):
            self.settings.drop_template(name)
            self.settings.save()
            self._templates()

    # ------------------------------------------------ 자막
    def _name(self, i):
        title = self.cues[i].text.strip().split("\n")[0]
        return f"{i + 1:02d}   {title[:18]}"

    def _add(self):
        base = self.cues[self.pick.currentIndex()]
        y = base.y
        if base.text.strip():           # 겹치지 않게 바로 아래에, 자리가 없으면 위에
            box, _ = sprite(base)
            y = box.bottom() + base.size
            if y + base.size > H:
                y = max(base.size, box.top() - base.size)
        # 멈춰 둔 곳이 아니라 처음부터 끝까지 나온다. 시간은 아래 '표시 시작' 에서 바꾼다.
        self._put(replace(base, text="", marks=(), keep=False, y=y, start=0, end=0))
        self.text.setFocus()

    def _late(self) -> list[int]:
        """중간부터 끝까지 나오는 자막들. 0.7.1 까지는 '추가' 가 멈춰 둔 곳을 시작으로 적었다."""
        return [i for i, q in enumerate(self.cues) if q.text.strip() and q.start > 0 and not q.end]

    def _whole(self):
        """그 자막들을 처음부터 보이게 한다. 불러온 템플릿에도 적어서 다음 릴스에서 또 그러지 않게."""
        texts = [DAYS.sub("", self.cues[i].text) for i in self._late()]
        for i in self._late():
            self.cues[i] = replace(self.cues[i], start=0)
        t = self.settings.template(self.edit.template)
        for d in t["cues"] if t else ():
            if not d.get("end") and DAYS.sub("", str(d.get("text"))) in texts:
                d["start"] = 0
        if t:
            self.settings.save()
        self.select(self.pick.currentIndex())
        self.changed.emit()

    def _put(self, q):
        self.cues.append(q)
        self.pick.addItem(self._name(len(self.cues) - 1))
        self.select(len(self.cues) - 1)

    def _sample(self):
        """본보기 글을 넣는다. 지금 칸이 비어 있으면 거기에."""
        i, q = self.pick.currentIndex(), self.sample()
        if self.cues[i].text.strip():
            self._put(q)
        else:
            self.cues[i] = q
            self.select(i)
            self.pick.setItemText(i, self._name(i))
        self.changed.emit()
        self._to_day()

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
        self.text.show_text(q.text, q.marks)
        self.keep.setChecked(q.keep)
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

    def _keep(self, on):
        if not self.loading:
            self.stopped |= not on
            self._store()

    def _color(self, field):
        i = self.pick.currentIndex()
        q = self.cues[i]
        color = QColorDialog.getColor(QColor(getattr(q, field)), self, getattr(self, field).text())
        if color.isValid():
            if field == "color":
                self._ink(color.name())
                return
            self.cues[i] = replace(q, **{field: color.name()})
            self.select(i)
            self.changed.emit()

    def _ink(self, color):
        """고른 글자만, 안 골랐으면 따로 칠하지 않은 글자를 다 이 색으로."""
        i = self.pick.currentIndex()
        q = self.cues[i]
        if self.text.part():
            self.text.paint("" if color == q.color else color)      # 바뀌었다는 소식으로 _store 가 적는다
            return
        self.cues[i] = replace(q, color=color, marks=() if self.text.textCursor().hasSelection() else q.marks)
        self.select(i)
        self.changed.emit()

    def _store(self):
        if self.loading:
            return
        i = self.pick.currentIndex()
        text, marks = self.text.read()
        self.cues[i] = replace(self.cues[i], text=text, marks=marks, keep=self.keep.isChecked(), x=self.x.value(),
                               y=self.y.value(), size=self.size.value(), outline=self.outline.value(),
                               shadow=self.shadow.isChecked(), start=self.start.value(), end=self.end.value())
        self.pick.setItemText(i, self._name(i))
        self.check(self.duration)
        self.changed.emit()

    def check(self, duration):
        self.duration = duration
        late = self._late()
        self.late.setVisible(bool(late))
        self.late_btn.setVisible(bool(late))
        if late:
            self.late.setText(tr("자막 {i}은(는) {time}부터 나와요.", i=late[0] + 1, time=clock_text(self.cues[late[0]].start)))
        for i, q in enumerate(self.cues):
            a, b = q.frames(FPS)
            if q.text.strip() and ((b is not None and b <= a) or a >= round(duration * FPS)):
                self.warning.setText(tr("자막 {i}의 시작과 종료를 릴스 길이에 맞게 확인해 주세요.", i=i + 1))
                return False
        self.warning.clear()
        return True


class PostBox(QWidget):
    changed = Signal()

    def __init__(self, edit, intro, ctl=None):
        super().__init__()
        self.edit, self.ctl = edit, ctl
        self.settings: Settings = ctl.settings if ctl is not None else Settings()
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
        row = QHBoxLayout()
        row.addWidget(label("해시태그 고르기", "muted"), 1)
        self.tag_count = label("", "muted")
        row.addWidget(self.tag_count)
        box.addLayout(row)
        self.groups: dict[str, TagGroup] = {}
        for title in GROUPS:
            group = self.groups[title] = TagGroup(title, [x for x in self.settings.tags.get(title) or [] if isinstance(x, str)])
            group.picked.connect(self._toggle_tag)
            group.changed.connect(self._own_tags)
            box.addWidget(group)
        box.addWidget(button("소개 글 불러오기", lambda: self.description.appendPlainText(intro), "flat"))
        self.count = label("", "muted")
        box.addWidget(self.count)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFixedHeight(100)
        box.addWidget(self.preview)
        box.addWidget(label("Instagram 자동 게시", "h2"))
        self.target = say(QLineEdit("@" + self.settings.insta if self.settings.insta else ""), "게시할 계정 @아이디", "setPlaceholderText")
        self.target.setMaxLength(31)
        row = QHBoxLayout()
        row.addWidget(self.target, 1)
        row.addWidget(button("토큰 넣기", self._token))
        box.addLayout(row)
        self.token_state = label("", "muted", True)
        box.addWidget(self.token_state)
        self.send = say(QCheckBox(), "이번 제작 후 바로 게시")
        box.addWidget(self.send)
        self.link = say(say(QCheckBox(), "막히면 임시 주소로 다시 올리기"),
                        "인스타가 영상을 바로 못 받으면, 게시가 끝날 때까지만 그 영상 하나를 임시 주소(Cloudflare)로 열어서 받아 가게 해요",
                        "setToolTip")
        self.link.setChecked(self.settings.insta_link)
        box.addWidget(self.link)
        self.warning = label("", "muted", True)
        box.addWidget(self.warning)
        box.addStretch(1)
        self.target.textChanged.connect(lambda: self.changed.emit())
        self.send.toggled.connect(lambda: self.changed.emit())
        self._token_state()
        self._store()

    # ------------------------------------------------ 해시태그
    def _toggle_tag(self, name):
        """묶음에서 누른 태그를 글에 넣거나 뺀다."""
        key, names = name.casefold(), self.edit.post.tag_names
        if key in {t.casefold() for t in names}:
            # Match whole tags, so removing #teto leaves #kasaneteto and #tetoris intact.
            self.tags.setText(" ".join("#" + t for t in names if t.casefold() != key))
        elif self.edit.post.hashtags >= MAX_TAGS:
            self._marks(full=True)
        else:
            self.tags.setText((self.tags.text().rstrip() + " #" + name).lstrip())

    def _marks(self, full=False):
        """고른 태그를 켜진 모양으로 보여 주고 몇 개인지 적는다."""
        n, names = self.edit.post.hashtags, {t.casefold() for t in self.edit.post.tag_names}
        for group in self.groups.values():
            group.show_picked(names)
        self.tag_count.setText(tr("5개까지만 돼요") if full else f"{n} / {MAX_TAGS}")
        self.tag_count.setStyleSheet("color: #ff8a7a" if full or n > MAX_TAGS else "")

    def _own_tags(self):
        self.settings.tags = {title: g.own for title, g in self.groups.items() if g.own}
        self.settings.save()
        self._marks()

    def _store(self):
        self.edit.post = Post(self.title.text(), self.description.toPlainText(), self.tags.text())
        self._marks()
        self.preview.setPlainText(self.edit.post.caption)
        self.count.setText(f"{len(self.edit.post.caption):,} / 2,200")
        self.changed.emit()

    def refresh_texts(self):
        """언어를 바꿨을 때."""
        self._marks()
        self._token_state()

    # ------------------------------------------------ 올리기
    def _token(self):
        d = TokenDialog(self.ctl, account_name(self.target.text()), self)
        d.exec()
        if d.link is not None:
            self.settings.insta, self.settings.insta_until = d.link.name, d.link.until
            self.settings.save()
            self.target.setText("@" + d.link.name)
            self._token_state()
        d.deleteLater()

    def _token_state(self):
        text = until_text(self.settings.insta_until)
        self.token_state.setText(text)
        self.token_state.setVisible(bool(text))

    def account(self):
        return account_name(self.target.text())

    def remember(self):
        """다음에 또 안 적게 아이디를 적어 둔다. 바로 게시는 그때마다 다시 켠다."""
        self.settings.insta = self.account() or self.settings.insta
        self.settings.insta_link = self.link.isChecked()

    def check(self, seconds, sending=None):
        """올릴 수 있는지. sending = 올리려는지 (None 이면 '바로 게시'를 켰는지)."""
        sending, error = self.send.isChecked() if sending is None else sending, self.edit.post.error()
        if sending and not error:
            if not self.account():
                error = "게시할 Instagram 아이디를 확인해 주세요."
            elif not 3 <= seconds <= 900:
                error = "게시할 영상은 3초 이상, 15분 이하여야 해요."
        self.warning.setText(tr(error))
        return not sending or not error
