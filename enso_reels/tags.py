"""해시태그 묶음. 이름을 누르면 펼쳐지고, 태그를 눌러 넣고 뺀다. 묶음마다 직접 더할 수도 있다."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtWidgets import QInputDialog, QLayout, QMenu, QPushButton, QVBoxLayout, QWidget

from .lang import tr
from .reel_text import tag_list
from .ui import button

GROUPS = {                      # 이름 → 태그
    "보컬로이드": ("vocaloid", "hatsunemiku", "miku", "kasaneteto", "teto", "tetoris", "kagaminerin", "kagaminelen",
              "megurineluka", "gumi", "kafu", "zundamon", "utau", "synthv", "ボカロ", "初音ミク", "重音テト"),
    "리듬게임": ("rhythmgame", "osu", "osugame", "osulazer", "osumania", "pjsk", "projectsekai", "maimai", "chunithm",
             "beatsaber", "geometrydash", "音ゲー", "プロセカ", "리듬게임"),
    "게임": ("indiegame", "gaming", "gamer", "gameplay", "pcgaming", "videogames", "newgame", "indiedev"),
    "그림": ("drawing", "art", "illustration", "digitalart", "sketch", "fanart", "animeart"),
    "음악·애니": ("anime", "jpop", "animesong", "japanesemusic", "music", "otaku", "edm", "hardcore"),
    "릴스": ("reels", "fyp", "viral", "explore", "trending", "foryou", "challenge", "grind"),
    "내 태그": (),
}


class Flow(QLayout):
    """왼쪽부터 놓다가 자리가 모자라면 다음 줄로."""

    def __init__(self, parent=None, gap: int = 5):
        super().__init__(parent)
        self.gap, self._items = gap, []
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i: int):  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i: int):  # noqa: N802
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._place(QRect(0, 0, width, 0), False)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for item in self._items:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        return size

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._place(rect, True)

    def _place(self, rect: QRect, move: bool) -> int:
        x, y, line = rect.x(), rect.y(), 0
        for item in self._items:
            if item.isEmpty():                  # 숨긴 것
                continue
            size = item.sizeHint()
            if x > rect.x() and x + size.width() > rect.right() + 1:
                x, y, line = rect.x(), y + line + self.gap, 0
            if move:
                item.setGeometry(QRect(QPoint(x, y), size))
            x, line = x + size.width() + self.gap, max(line, size.height())
        return y + line - rect.y()


class Chip(QPushButton):
    """누르면 켜지고 꺼지는 태그."""
    picked = Signal(str)
    dropped = Signal(object)

    def __init__(self, name: str, own: bool):
        super().__init__("#" + name)
        self.name, self.own = name, own
        self.setCheckable(True)
        self.setStyleSheet("QPushButton { padding: 4px 8px; }")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._clicked)

    def _clicked(self) -> None:
        self.picked.emit(self.name)

    def contextMenuEvent(self, e) -> None:  # noqa: N802
        if not self.own:
            return
        menu = QMenu(self)
        out = menu.addAction(tr("목록에서 빼기"))
        if menu.exec(e.globalPos()) == out:
            self.dropped.emit(self)
        menu.deleteLater()


class TagGroup(QWidget):
    """묶음 하나."""
    picked = Signal(str)            # 누른 태그
    changed = Signal()              # 직접 더하거나 뺌

    def __init__(self, title: str, own: list[str]):
        super().__init__()
        self.title = title
        self.chips: dict[str, Chip] = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(5)
        self.head = button("", self.toggle)
        self.head.setStyleSheet("QPushButton { text-align: left; padding: 6px 10px; }")
        v.addWidget(self.head)
        self.body = QWidget()
        self.flow = Flow(self.body)
        self.more = button("+", self._ask, tip="이 묶음에 태그 더하기")
        self.more.setStyleSheet("QPushButton { padding: 4px 10px; }")
        for name in GROUPS[title]:
            self._chip(name, False)
        for name in own:
            self._chip(name, True)
        self.flow.addWidget(self.more)
        v.addWidget(self.body)
        self.body.hide()
        self.show_picked(set())

    @property
    def own(self) -> list[str]:
        return [c.name for c in self.chips.values() if c.own]

    def _chip(self, name: str, own: bool) -> None:
        key = name.casefold()
        if key in self.chips:
            return
        chip = self.chips[key] = Chip(name, own)
        chip.picked.connect(self.picked)
        chip.dropped.connect(self._drop)
        self.flow.addWidget(chip)

    def toggle(self) -> None:
        self.open(self.body.isHidden())

    def open(self, on: bool) -> None:
        self.body.setVisible(on)
        self._title()

    def show_picked(self, names: set[str]) -> None:
        """지금 글에 들어 있는 태그를 켜진 모양으로. names 는 casefold 한 이름."""
        for key, chip in self.chips.items():
            chip.setChecked(key in names)
        self.n = sum(key in names for key in self.chips)
        self._title()

    def _title(self) -> None:
        arrow = "▶" if self.body.isHidden() else "▼"
        self.head.setText(f"{arrow}  {tr(self.title)}" + (f"   {self.n}" if self.n else ""))

    def _ask(self) -> None:
        text, ok = QInputDialog.getText(self, tr(self.title), tr("더할 해시태그"))
        if ok:
            self.add(tag_list(text))

    def add(self, names: list[str]) -> None:
        new = [x for x in names if x.casefold() not in self.chips]
        if not new:
            return
        self.flow.takeAt(self.flow.count() - 1)         # + 는 늘 맨 끝에
        for name in new:
            self._chip(name, True)
        self.flow.addWidget(self.more)
        self.changed.emit()

    def _drop(self, chip: Chip) -> None:
        """지우지 않고 숨긴다: 눌린 단추를 그 신호 안에서 지우면 안 된다."""
        self.chips.pop(chip.name.casefold())
        chip.hide()
        self.flow.invalidate()
        self.changed.emit()
