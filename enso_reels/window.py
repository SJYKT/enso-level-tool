"""메인 창: 연결 상태, 최근에 클리어한 판, 릴스 만들기 버튼. 닫으면 작업 표시줄로 들어간다."""
from __future__ import annotations

import os
import re
import sys

from PySide6.QtCore import QDateTime, QLocale, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLineEdit, QMenu,
                               QProgressBar, QScrollArea, QSystemTrayIcon, QVBoxLayout, QWidget)

from . import APP_TITLE, __version__, connection, finder, lang, link, paths, startup
from .connection import FIND, LINK, RESTART
from .controller import Controller, open_path
from .lang import tr, tr_error
from .layout import Layout
from .play import OSU, Play
from .recorder import shows_border
from .report import report
from .ui import BackdropBox, Elided, RearBox, app_icon, ask, button, card, label, retranslate, say, tell, thumb

DATES = {"ko": "MM/dd HH:mm", "en": "MMM d HH:mm", "id": "d MMM HH:mm"}
DOT = {"on": "#5ad19a", "rec": "#ff4d5e", "off": "#6b7288", "wait": "#f2c04c", "error": "#ff7a6b"}


def _same(a: str, b: str) -> bool:
    return bool(a and b) and os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


class Dot(QWidget):
    def __init__(self):
        super().__init__()
        self.color = QColor(DOT["off"])
        self.setFixedSize(12, 12)

    def set(self, kind: str) -> None:
        self.color = QColor(DOT.get(kind, DOT["off"]))
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.color)
        p.drawEllipse(1, 1, 10, 10)


class GameLine(QHBoxLayout):
    """게임 하나의 상태: 점, 글, 막혔을 때 기록 복사."""

    def __init__(self, copy):
        super().__init__()
        self.dot, self.state = Dot(), label("", wrap=True)
        self.copy = button("기록 복사", lambda: (copy(), self.copy.setText(tr("복사됨"))))
        self.addWidget(self.dot)
        self.addWidget(self.state, 1)
        self.addWidget(self.copy)

    def say(self, kind: str, text: str, stuck: bool) -> None:
        if self.state.text() != text:
            self.copy.setText(tr("기록 복사"))
        self.dot.set(kind)
        self.state.setText(text)
        self.copy.setVisible(stuck)


class PlayRow(QWidget):
    """클리어한 판 하나."""

    def __init__(self, win: "MainWindow", play: Play):
        super().__init__()
        self.win, self.play = win, play
        box = card()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box)
        row = QHBoxLayout(box)
        row.setContentsMargins(12, 12, 12, 12)
        row.setSpacing(12)
        pic = label()
        pic.setPixmap(thumb(play.cover_path, 64, self.devicePixelRatioF()))
        pic.setFixedSize(64, 64)
        row.addWidget(pic)
        mid = QVBoxLayout()
        mid.setSpacing(3)
        mid.addWidget(Elided(play.title, bold=True))
        diff = play.diff_name + (play.more if play.game == OSU else "") + (f" ★{play.stars_text}" if play.stars_text else "")
        mid.addWidget(Elided(diff, muted=True))
        mid.addWidget(Elided(self._numbers(), muted=True))
        row.addLayout(mid, 1)
        side = QVBoxLayout()
        side.setSpacing(6)
        self.main = button("", lambda: self._do(), "primary")
        side.addWidget(self.main)
        low = QWidget()
        h = QHBoxLayout(low)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.edit = button("편집", lambda: win.open_editor(play))
        self.copy = button("글 복사", self._copy, tip="소개 글을 복사해요")
        room = self.edit.sizeHint().width() + h.spacing() + self.copy.sizeHint().width()
        low.setFixedSize(max(150, room), self.edit.sizeHint().height())
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(10)
        for w in (self.edit, self.copy, self.bar):
            h.addWidget(w, 1)
        side.addWidget(low)
        row.addLayout(side)
        self.refresh()

    def _numbers(self) -> str:
        p, r, bits = self.play, self.play.result, []
        if r:
            bits.append(f"{p.points} {r.get('dp', 0)}")
            bits.append(f"{float(r.get('acc') or 0):.2f}%")
            bits.append(f"{r.get('max', 0)}x")
        elif not p.has_stats:
            bits.append(tr("따로 녹화한 영상"))
        if not p.heard:
            bits.append(tr("히트 사운드 없음"))
        when = QDateTime.fromString(p.created, Qt.DateFormat.ISODate)
        bits.append(QLocale(lang.now()).toString(when, DATES[lang.now()]))
        return "  ·  ".join(bits)

    def refresh(self) -> None:
        ctl, play = self.win.ctl, self.play
        st = ctl.jobs.get(play.id)
        state = st["state"] if st else ""
        working = state in ("wait", "work")
        self.bar.setVisible(working)
        self.edit.setVisible(not working)
        self.copy.setVisible(not working)
        if working:
            self.bar.setValue(int(st["p"] * 100))
            text, self._do = "취소", lambda: ctl.cancel_make(play.id)
        elif state != "fail" and play.made and os.path.isdir(play.made):
            text, self._do = "폴더 열기", lambda: open_path(play.made)
        else:
            text, self._do = "다시 만들기" if state == "fail" else "릴스로 제작", lambda: ctl.make(play)
        self.main.setText(tr(text))
        self.main.setToolTip(tr_error(st["error"]) if state == "fail" else "")

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.play.caption)
        self.copy.setText(tr("복사됨"))
        QTimer.singleShot(1200, self, lambda: self.copy.setText(tr("글 복사")))

    def contextMenuEvent(self, e) -> None:
        m = QMenu(self)
        m.addAction(tr("릴스로 다시 제작"), lambda: self.win.ctl.make(self.play))
        m.addAction(tr("녹화 원본 폴더 열기"), lambda: open_path(self.play.dir))
        m.addSeparator()
        m.addAction(tr("녹화 지우기"), self._delete).setEnabled(not self.win.ctl.using(self.play))
        m.exec(e.globalPos())

    def _delete(self) -> None:
        if ask(self.win, tr("'{name}' 녹화를 지울까요? 만든 릴스는 남아요.", name=self.play.title), tr("삭제"), tr("취소")):
            self.win.ctl.delete(self.play)


class MainWindow(QWidget):
    def __init__(self, ctl: Controller):
        super().__init__()
        self.ctl = ctl
        self.rows: dict[str, PlayRow] = {}
        self.editors: list = []
        self._quitting = False
        self._told = False
        self.game: finder.Running | None = None     # 켜져 있는데 아직 연결이 안 된 ENSO
        self._todo = ""                            # 연결 버튼이 할 일
        self._restarting, self._warned = False, 0
        self.setObjectName("root")
        if paths.integrated_root:
            self.setWindowTitle(f"ENSO Reels {paths.edition}")
        else:
            say(self, APP_TITLE, "setWindowTitle")
        self.setWindowIcon(app_icon())
        self.resize(600, 640)
        self.setMinimumSize(460, 380)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(label(APP_TITLE, "h1"))
        if paths.integrated_root:
            top.addWidget(label(paths.edition, "muted"))
        top.addStretch(1)
        top.addWidget(button("설정", self.open_settings))
        v.addLayout(top)

        box = card()
        games = QVBoxLayout(box)
        games.setContentsMargins(14, 12, 12, 12)
        games.setSpacing(10)
        self.enso = GameLine(self.copy_report)
        self.connect_btn = button("", self._do, "primary")
        self.enso.addWidget(self.connect_btn)
        games.addLayout(self.enso)
        self.osu = GameLine(self.copy_report)
        games.addLayout(self.osu)
        v.addWidget(box)

        v.addWidget(label("최근에 클리어한 판", "h2"))
        self.empty = label("맵을 하나 클리어하면 여기에 떠요. 최근 5판까지 남겨 둬요.", "muted", True)
        v.addWidget(self.empty)
        self.list = QVBoxLayout()
        self.list.setSpacing(8)
        self.list.setContentsMargins(0, 0, 4, 0)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(self.list)
        lay.addStretch(1)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(inner)
        v.addWidget(area, 1)
        foot = QHBoxLayout()
        foot.addWidget(button("다른 녹화 영상으로 만들기…", self.import_video, "flat"))
        foot.addStretch(1)
        v.addLayout(foot)

        self.tray, self._in_tray = QSystemTrayIcon(app_icon(), self), None
        menu = QMenu()
        say(menu.addAction("", self.show_front), "열기")
        menu.addSeparator()
        say(menu.addAction("", self.quit), "종료")
        self._menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: r != QSystemTrayIcon.ActivationReason.Context and self.show_front())
        self.tray.show()

        ctl.plays_changed.connect(self.reload)
        ctl.page_changed.connect(lambda _id: self.reload())         # 새로 적힌 것을 읽어 온다
        ctl.status_changed.connect(self.refresh_status)
        ctl.make_changed.connect(lambda i: i in self.rows and self.rows[i].refresh())
        ctl.notify.connect(lambda a, b: self.tray.showMessage(tr(a), tr_error(b), app_icon()))
        ctl.server.show_requested.connect(self.show_front)
        ctl.server.quit_requested.connect(self.quit)
        self._look = QTimer(self)           # 연결되기 전에는 ENSO 가 켜졌는지, 어디서 막혔는지 계속 본다
        self._look.setInterval(1500)
        self._look.timeout.connect(self.refresh_status)
        self._look.start()
        self.reload()
        self.refresh_status()

    # ------------------------------------------------------------ 보여 주기
    def reload(self) -> None:
        while self.list.count():
            w = self.list.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self.rows = {}
        for p in self.ctl.store.all():
            r = PlayRow(self, p)
            self.rows[p.id] = r
            self.list.addWidget(r)
        self.empty.setVisible(not self.rows)

    def refresh_status(self) -> None:
        on = self.ctl.server.connected
        if on or self._restarting:
            self.game = None
            kind, text = self.ctl.status() if on else ("wait", tr("ENSO 를 다시 켜는 중이에요"))
            st = connection.State(kind, text, stuck=on and bool(self.ctl.method_error))
        else:
            if not self.ctl.recording:          # osu! 를 치는 동안은 ENSO 를 찾지 않는다 (PC 를 덜 쓰게)
                self.game = finder.running()
            if self.game is not None:
                self._use(self.game.folder)
            st = connection.look(self.ctl.settings.game_dir, self.game, self.ctl.server.waited)
            kind, text = st.kind, tr(st.text)
        self._todo = "" if paths.integrated_root else st.do
        if paths.integrated_root and st.do == LINK:
            text = tr("기존 ENSO Reels에서 게임 연결을 먼저 설정해 주세요.")
        self.connect_btn.setVisible(bool(self._todo))
        if self._todo:
            self.connect_btn.setText(tr(connection.BUTTONS[st.do]))
        self.enso.say(kind, text, st.stuck)
        osu = self.ctl.status(OSU)
        self.osu.say(*osu, osu[0] == "error")
        rec = "rec" in (kind, osu[0])
        tip = f"{self.windowTitle()}\n" + re.sub(r" \d+:\d\d$", "", text if on or osu[0] == "off" else osu[1])
        if (rec, tip) != self._in_tray:     # 작업 표시줄이 바쁘면 여기서 기다리게 되니까 바뀐 때만 (녹화한 시간은 안 보인다)
            self._in_tray = rec, tip
            self.tray.setIcon(app_icon(rec))
            self.tray.setToolTip(tip)
        self._warn(st)

    def _warn(self, st: connection.State) -> None:
        """창이 안 보일 때 ENSO 를 켰는데 연결이 안 되면 한 번 알려 준다 (사람이 끊은 것은 빼고)."""
        if self.game is None or st.kind != "error" or self.isVisible() or not self.ctl.settings.linked \
                or self._warned == self.game.pid:
            return
        self._warned = self.game.pid
        self.tray.showMessage(tr(APP_TITLE), tr(st.text), app_icon())

    def _use(self, folder: str) -> None:
        s = self.ctl.settings
        if not _same(folder, s.game_dir):
            s.game_dir = os.path.normpath(folder)
            s.save()

    def copy_report(self) -> None:
        text = f"{self.enso.state.text()} / {self.osu.state.text()}"
        QGuiApplication.clipboard().setText(report(self.ctl.settings.game_dir, finder.running(), text, self.ctl.log_lines,
                                                   self.ctl.server.port, self.ctl.osu))

    def change_language(self) -> None:
        """열려 있는 창의 글을 고른 언어로 바꾼다."""
        QApplication.setApplicationDisplayName(tr(APP_TITLE))
        retranslate()
        self.reload()
        self.refresh_status()
        for w in self.editors:
            w.refresh_texts()

    def show_front(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # ------------------------------------------------------------ 연결
    def _do(self) -> None:
        {FIND: self.pick_and_connect, LINK: self.connect_game, RESTART: self.restart_game}.get(self._todo, lambda: None)()

    def choose_game_dir(self) -> str:
        """고른 곳이나 그 근처에서 찾은 ENSO 폴더. 안 골랐거나 없으면 빈 글자."""
        d = QFileDialog.getExistingDirectory(self, tr("ENSO 가 깔린 폴더 (enso.exe 가 있는 곳)"),
                                             self.ctl.settings.game_dir
                                             or os.environ.get("SystemDrive", "") + os.sep)
        if not d:
            return ""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            found = finder.look_around(os.path.normpath(d))
        finally:
            QApplication.restoreOverrideCursor()
        if not found:
            tell(self, tr("그 폴더에서 ENSO 를 못 찾았어요. ENSO 를 켜 두면 알아서 찾아요."), False)
        return found

    def pick_and_connect(self) -> None:
        folder = self.choose_game_dir()
        if folder:
            self.connect_game(folder)

    def connect_game(self, folder: str = "") -> None:
        s = self.ctl.settings
        folder = folder or s.game_dir or self.choose_game_dir()
        if not folder:
            return
        self._use(folder)
        why = link.connect(s)
        self.ctl.log(f"연결하기: {folder} → {why or '됨'}")
        if not why:
            s.linked = True
            s.save()
        self.refresh_status()
        if why:
            tell(self, f"{tr('연결하지 못했어요.')} {tr(why)}", False)
        elif self.game is None or not _same(self.game.folder, folder):
            tell(self, tr("연결했어요. 이제 ENSO 를 켜면 돼요."))
        elif ask(self, tr("연결했어요. ENSO 를 껐다 켜야 해요. 지금 다시 켤까요?"), tr("다시 켜기"), tr("나중에")):
            self.restart_game()

    def restart_game(self) -> None:
        """켜져 있는 ENSO 를 닫고 같은 것을 다시 켠다."""
        game = finder.running()
        if game is None:
            self.refresh_status()
            return
        self._restarting = True
        self.refresh_status()

        def work() -> bool:
            if not finder.close(game):
                return False
            finder.start(game.exe)
            return True

        def done(ok, err) -> None:
            self._restarting = False
            self.ctl.log(f"ENSO 다시 켜기: {'됨' if ok else err or '안 꺼짐'}")
            self.refresh_status()
            if not ok:
                tell(self, tr("ENSO 가 안 꺼져요. ENSO 를 직접 끈 다음 다시 켜 주세요."), False)
        self.ctl.aside(work, done)

    def disconnect_game(self) -> None:
        s = self.ctl.settings
        why = link.set_link(s.game_dir, False)
        self.ctl.log(f"연결 끊기: {s.game_dir} → {why or '됨'}")
        if not why:
            s.linked = False
            s.save()
        self.refresh_status()
        if why:
            tell(self, f"{tr('연결을 끊지 못했어요.')} {tr(why)}", False)
        else:
            tell(self, tr("연결을 끊었어요. 게임은 원래대로예요."))

    # ------------------------------------------------------------ 창 열기
    def open_editor(self, play: Play) -> None:
        for w in self.editors:
            if w.play.id == play.id:
                w.showNormal()
                w.raise_()
                w.activateWindow()
                return
        from .editor import Editor
        w = Editor(self.ctl, play)
        self.editors.append(w)
        w.closed.connect(lambda: w in self.editors and self.editors.remove(w))
        w.show()

    def import_video(self) -> None:
        from .import_dialog import ImportDialog
        d = ImportDialog(self.ctl, self)
        if d.exec() == QDialog.DialogCode.Accepted and d.play is not None:
            self.open_editor(d.play)
        d.deleteLater()

    def open_settings(self) -> None:
        d = SettingsDialog(self)
        d.exec()
        d.deleteLater()

    # ------------------------------------------------------------ 닫기
    def closeEvent(self, e: QCloseEvent) -> None:
        if self._quitting or not self.tray.isVisible() or not QSystemTrayIcon.isSystemTrayAvailable():
            e.accept()
            if not self._quitting:
                self.quit()
            return
        e.ignore()
        self.hide()
        if not self._told:
            self._told = True
            self.tray.showMessage(tr(APP_TITLE), tr("작업 표시줄에서 계속 켜져 있어요. 끄려면 아이콘 오른쪽 클릭 > 종료"),
                                  app_icon())

    def quit(self) -> None:
        self._quitting = True
        self._look.stop()
        for w in list(self.editors):
            w.close()
        self.tray.hide()
        self.ctl.shutdown()
        QApplication.quit()


class SettingsDialog(QDialog):
    def __init__(self, win: MainWindow):
        super().__init__(win)
        self.win, self.s = win, win.ctl.settings
        self.setWindowTitle(tr("설정"))
        whole = QVBoxLayout(self)
        whole.setContentsMargins(20, 18, 20, 18)
        whole.setSpacing(14)
        two = QHBoxLayout()
        two.setSpacing(28)
        whole.addLayout(two)
        v, look = QVBoxLayout(), QVBoxLayout()          # 왼쪽: 프로그램, 오른쪽: 릴스 모양
        for col in (v, look):
            col.setSpacing(11)
            box = QWidget()
            box.setFixedWidth(400)
            box.setLayout(col)
            col.setContentsMargins(0, 0, 0, 0)
            two.addWidget(box)
        row = QHBoxLayout()
        row.addWidget(label("언어 (Language)", "muted"))
        self.lang = QComboBox()
        for code, name in lang.LANGS.items():
            self.lang.addItem(name, code)
        self.lang.setCurrentIndex(self.lang.findData(lang.now()))
        row.addWidget(self.lang, 1)
        v.addLayout(row)
        self.dp = self._check(v, "게임 화면에 실시간 DP 보이기", self.s.show_dp)
        self.auto = self._check(v, "ENSO 를 켜면 이 프로그램도 같이 켜기", self.s.start_with_game)
        self.boot = self._check(v, "윈도우를 켜면 이 프로그램도 같이 켜기", self.s.start_with_windows)
        if paths.integrated_root:
            self.auto.hide()
            self.boot.hide()
        self.folder = self._check(v, "릴스를 다 만들면 폴더 열기", self.s.open_folder)
        self.level = self._check(v, "소리 크기를 다른 릴스와 비슷하게 맞추기", self.s.level_sound)
        self.screen_cap = self._check(v, "녹화할 때 창 둘레에 노란 테두리 안 보이게", self.s.screen_capture)
        self.screen_cap.setToolTip(tr("대신 창 위에 뜬 알림도 같이 찍혀요"))
        self.screen_cap.setVisible(shows_border() or self.s.screen_capture)
        lay = Layout.from_dict(self.s.layout)
        self.back, self.rear = BackdropBox(lay), RearBox(lay)
        for name, box in (("릴스의 플레이 배경", self.back), ("릴스의 뒷배경", self.rear)):
            look.addWidget(label(name, "h2"))
            look.addWidget(box)
        look.addWidget(label("릴스의 인포 창", "h2"))
        self.star = self._check(look, "난이도 표시는 난이도 색으로", lay.star_color)
        look.addStretch(1)
        v.addWidget(label("저장 위치", "muted"))
        row = QHBoxLayout()
        self.out = QLineEdit(self.s.out_dir)
        row.addWidget(self.out, 1)
        row.addWidget(button("바꾸기", self._pick_out))
        v.addLayout(row)
        v.addWidget(label("소개 글에 넣을 아이디 (비우면 레벨 도구에 저장한 것)", "muted"))
        self.handle = QLineEdit(self.s.handle)
        self.handle.setPlaceholderText(self.s.intro_handle() or tr("@아이디"))
        v.addWidget(self.handle)
        v.addWidget(label("게임 연결", "muted"))
        row = QHBoxLayout()
        self.where = label("", wrap=True)
        row.addWidget(self.where, 1)
        self.link_btn = button("", self._toggle_link)
        if paths.integrated_root:
            self.link_btn.hide()
        else:
            row.addWidget(self.link_btn)
            row.addWidget(button("폴더 바꾸기", self._pick_game))
        v.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(button("녹화 방법 다시 찾기", self._find, "flat"))
        row.addWidget(button("기록 보기", self._log, "flat"))
        row.addStretch(1)
        v.addLayout(row)
        v.addStretch(1)
        row = QHBoxLayout()
        row.addWidget(label(f"v{__version__}", "muted"))
        row.addStretch(1)
        row.addWidget(button("취소", self.reject))
        row.addWidget(button("저장", self.accept, "primary"))
        whole.addLayout(row)
        self._show_link()

    @staticmethod
    def _check(v, text: str, on: bool) -> QCheckBox:
        c = say(QCheckBox(), text)
        c.setChecked(on)
        v.addWidget(c)
        return c

    def _show_link(self) -> None:
        on = link.is_linked(self.s.game_dir)
        self.where.setText(f"{tr('연결됨' if on else '연결 안 됨')}\n{self.s.game_dir}" if self.s.game_dir
                           else tr("ENSO 폴더를 아직 못 찾았어요"))
        self.link_btn.setText(tr("연결 끊기" if on else "연결하기"))

    def _toggle_link(self) -> None:
        if link.is_linked(self.s.game_dir):
            self.win.disconnect_game()
        else:
            self.win.connect_game()
        self._show_link()

    def _pick_game(self) -> None:
        self.win.pick_and_connect()
        self._show_link()

    def _pick_out(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("릴스를 저장할 폴더"), self.out.text())
        if d:
            self.out.setText(os.path.normpath(d))

    def _find(self) -> None:
        self.win.ctl.find_again()
        tell(self, tr("게임이 켜져 있으면 지금, 아니면 다음에 켤 때 다시 찾아요."))

    def _log(self) -> None:
        path = os.path.join(paths.config_dir(), "log.txt")
        if os.path.isfile(path):
            open_path(path)

    def accept(self) -> None:
        s = self.s
        s.lang, before = self.lang.currentData(), lang.now()
        lang.use(s.lang)
        s.show_dp, s.start_with_game, s.start_with_windows = (x.isChecked() for x in (self.dp, self.auto, self.boot))
        s.open_folder, s.level_sound = self.folder.isChecked(), self.level.isChecked()
        s.out_dir = self.out.text().strip() or paths.default_out_dir()
        s.handle = self.handle.text().strip()
        lay = Layout.from_dict(s.layout)
        self.back.store(lay)
        self.rear.store(lay)
        lay.star_color = self.star.isChecked()
        s.layout = lay.to_dict()
        for w in self.win.editors:          # 열려 있는 편집 창에도 바로
            w.back.load(lay)
            w.rear.load(lay)
            w.star.setChecked(lay.star_color)
        other = s.screen_capture != self.screen_cap.isChecked()
        s.screen_capture = self.screen_cap.isChecked()
        s.save()
        if other:
            self.win.ctl.find_again()
        self.win.ctl.apply_config()
        if not paths.integrated_root:
            link.refresh(s)
            startup.apply(s.start_with_windows)
        super().accept()
        if s.lang != before:
            self.win.change_language()


def error_box(text: str) -> None:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, tr(APP_TITLE), 0x10)
    else:
        print(text, file=sys.stderr)
