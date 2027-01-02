"""인스타에 올릴 때 쓰는 토큰을 넣는 창. 토큰은 윈도우 자격 증명에만 두고, 화면·설정·기록에는 남기지 않는다."""
from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QVBoxLayout

from . import instagram
from .lang import tr
from .ui import button, label, say

MAKE = "https://developers.facebook.com/tools/explorer/"
EXTEND = "https://developers.facebook.com/tools/debug/accesstoken/"


def until_text(until: int, now: float | None = None) -> str:
    """토큰을 언제까지 쓸 수 있는지."""
    left = until - (time.time() if now is None else now)
    if until == 0:
        return tr("토큰은 기간이 없어요. 막히면 그때 새로 넣으세요.")
    if until < 0:
        return ""
    if left <= 0:
        return tr("토큰이 끝났어요. 새로 넣어 주세요.")
    if left < 2 * 86400:
        return tr("토큰이 {n}시간 뒤에 끝나요. 60일로 늘린 것을 넣으면 오래 써요.", n=max(1, round(left / 3600)))
    return tr("토큰은 {day}까지 쓸 수 있어요.", day=f"{datetime.fromtimestamp(until):%Y-%m-%d}")


class TokenDialog(QDialog):
    def __init__(self, ctl, name: str, parent=None):
        super().__init__(parent)
        self.ctl, self.name = ctl, name
        self.link: instagram.Link | None = None         # 저장한 것
        self.over = False
        self.setWindowTitle(tr("인스타 토큰"))
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        v.addWidget(label("Facebook 로그인으로 만든 토큰을 붙여 넣으세요. EAA로 시작해요.", wrap=True))
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.textChanged.connect(self._typed)
        v.addWidget(self.token)
        v.addWidget(label(tr("필요한 권한: ") + ", ".join((*instagram.NEEDS, "pages_show_list")), "muted", True))
        row = QHBoxLayout()
        row.addWidget(button("토큰 만드는 곳 열기", lambda: QDesktopServices.openUrl(QUrl(MAKE))))
        row.addWidget(button("60일로 늘리는 곳 열기", lambda: QDesktopServices.openUrl(QUrl(EXTEND))))
        row.addStretch(1)
        v.addLayout(row)
        self.state = label("", wrap=True)
        v.addWidget(self.state)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("취소", self.reject))
        self.ok = button("확인하고 저장", self._go, "primary")
        row.addWidget(self.ok)
        v.addLayout(row)
        self._typed()

    def _typed(self, *_a) -> None:
        self.ok.setEnabled(bool(self.token.text().strip()))

    def _go(self) -> None:
        token, name = self.token.text(), self.name
        self.ok.setEnabled(False)
        self.token.setEnabled(False)
        say(self.state, "확인하는 중…")

        self.ctl.aside(lambda: _try(lambda: instagram.connect(token, name)), self._checked)

    def done(self, r) -> None:
        self.over = True
        super().done(r)

    def _checked(self, got, _err) -> None:
        if self.over:                       # 확인하는 사이에 취소했다
            return
        link, why = got
        if link is not None:
            _, why = _try(lambda: instagram.keep(link))
        if not why:
            self.link = link
            self.accept()
            return
        self.token.setEnabled(True)
        self._typed()
        self.state.setText(tr(why))


def _try(work):
    """(결과, 안 되는 까닭). 예외를 밖으로 내보내지 않는다: 스택이 기록에 남는다."""
    try:
        return work(), ""
    except instagram.Refused as e:
        return None, e.args[0]
    except Exception as e:  # noqa: BLE001
        return None, f"{tr('저장하지 못했어요.')} ({type(e).__name__})"
