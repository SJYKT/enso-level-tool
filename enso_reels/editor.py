"""편집 창: 길이 자르기, 배치·인포 창·색·소리 바꾸기, 실시간 미리보기."""
from __future__ import annotations

import copy
import math
import os
from dataclasses import replace
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QButtonGroup, QCheckBox, QColorDialog, QDoubleSpinBox,
                               QGridLayout, QHBoxLayout, QLineEdit, QPlainTextEdit, QProgressBar, QScrollArea,
                               QSpinBox, QStackedWidget, QTextEdit, QVBoxLayout, QWidget)

from . import APP_TITLE, backdrop, osu_web, panel
from .canvas import Canvas
from .controller import Controller, open_path
from .lang import tr, tr_error
from .layout import BIGGEST, FILL, FONTS, ITEMS, KINDS, OSU_KINDS, PAGE, PAGE_ITEMS, SMALLEST, H, Layout
from .play import FPS, OSU, Edit, Play, out_to_rec, total
from .player import Player
from .reel_controls import PostBox, SubtitleBox
from .reel_text import SAMPLE, Subtitle
from .render import MAX_SECONDS
from .timeline import Timeline, envelope
from .ui import BackdropBox, Elided, RearBox, Swatch, app_icon, ask, button, card, clock_text, label, say, slider, tell

STATS = ("dp", "acc", "combo")
ACROSS = 7              # 한 줄에 놓는 색 수


class Editor(QWidget):
    closed = Signal()

    def __init__(self, ctl: Controller, play: Play):
        super().__init__()
        self.ctl, self.play = ctl, play
        self.lay = ctl.settings.look(play.game)
        self.edit = Edit.of(play, ctl.settings.texts(play))
        self._loading = self._closed = False
        ctl.busy.add(play.dir)
        self.setObjectName("root")
        self.setWindowIcon(app_icon())
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        self.player = Player(play.video_path, self)
        self.movie: Player | None = None            # 뒤에 깔 맵 영상
        self.canvas = Canvas(play, self.lay)
        self.canvas.subtitles = self.edit.subtitles
        self.line = Timeline(play, self.edit)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(16)
        top.addWidget(self.canvas, 1)
        top.addWidget(self._side())
        v.addLayout(top, 1)
        v.addLayout(self._tools())
        v.addWidget(self.line)
        self._size_to_screen()
        self._keys()

        self.player.frame.connect(self.canvas.set_frame)
        self.player.moved.connect(self._on_moved)
        self.player.playing_changed.connect(self._playing_changed)
        self.player.failed.connect(lambda m: ctl.log(f"미리보기: {m}"))
        self.canvas.clicked.connect(self.player.toggle)
        self.canvas.edited.connect(self._look_changed)
        self.canvas.subtitle_selected.connect(self._select_subtitle)
        self.canvas.subtitle_changed.connect(self.subs.select)
        self.subs.changed.connect(self.canvas.update)
        self.post.changed.connect(lambda: self._make_state(self.play.id))
        self.line.seek.connect(self._scrub)
        self.line.changed.connect(self._cut_changed)
        self.line.selection_changed.connect(self._selection)
        ctl.make_changed.connect(self._make_state)
        ctl.page_changed.connect(self._page_changed)
        ctl.aside(lambda: envelope(play.video_path if play.has_audio else play.chart.get("song") or ""),
                    self._got_wave)
        ctl.aside(lambda: backdrop.look(play), self._got_back)
        self._texts = list(self.edit.subtitles)
        self.refresh_texts()
        self._look_changed()
        self._fill_page()
        self.player.seek(self.edit.start)

    # ------------------------------------------------------------ 화면 만들기
    def _side(self) -> QWidget:
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(9)

        v.addWidget(label("배치", "h2"))
        row = QGridLayout()
        self.kinds = QButtonGroup(self)
        names = OSU_KINDS if self.play.game == OSU else KINDS
        across = 2 if len(names) > 3 else 3
        for i, (k, name) in enumerate(names.items()):
            b = button(name)
            b.setCheckable(True)
            b.setChecked(k == self.lay.kind)
            b.kind = k
            self.kinds.addButton(b)
            row.addWidget(b, i // across, i % across)
        self.kinds.buttonClicked.connect(self._set_kind)
        v.addLayout(row)

        self.items: dict[str, QCheckBox] = {}
        self.fonts: dict[str, tuple] = {}
        self.of_page, self.of_panel = [], []            # osu! 프로필 배치에서만, 인포 창이 있는 배치에서만 보이는 칸들
        if self.play.game == OSU:
            part = self._part(v, self.of_page)
            part.addWidget(label("osu! 아이디", "h2"))
            row = QHBoxLayout()
            self.user = QLineEdit()
            self.user.returnPressed.connect(self._fetch)
            self.fetch_btn = button("새로 받기", self._fetch, tip="프로필과 비트맵 정보를 osu! 사이트에서 다시 받아요")
            row.addWidget(self.user, 1)
            row.addWidget(self.fetch_btn)
            part.addLayout(row)
            self.page_state = label("", "muted", True)
            part.addWidget(self.page_state)
            part.addWidget(label("보일 것", "h2"))
            part.addLayout(self._checks([x for x in PAGE_ITEMS if self.play.has_stats or x[0] != "counter"]))
            part.addWidget(label("프로필 글자 크기", "h2"))
            part.addLayout(self._fonts())
        part = self._part(v, self.of_panel)
        part.addWidget(label("인포 창에 보일 것", "h2"))
        part.addLayout(self._checks([x for x in ITEMS if self.play.has_stats or x[0] not in STATS]))

        self.back, self.rear = BackdropBox(self.lay), RearBox(self.lay)
        for name, part in (("플레이 배경", self.back), ("뒷배경", self.rear)):
            head = label(name, "h2")
            v.addWidget(head)
            v.addWidget(part)
            part.changed.connect(self._look_changed)
            if part is self.back and self.play.game == OSU:
                part.setEnabled(False)           # 배경과 dim을 확인한 뒤에 켠다

        part = self._part(v, self.of_panel)
        part.addWidget(label("강조색", "h2"))
        part.addLayout(self._accents())
        self.star = say(QCheckBox(), "난이도 표시는 난이도 색으로")
        self.star.setChecked(self.lay.star_color)
        self.star.toggled.connect(self._look_changed)
        part.addWidget(self.star)

        part.addWidget(label("인포 창 바탕", "h2"))
        row = QHBoxLayout()
        self.panel_btn = button(" 색", self._pick_panel)
        row.addWidget(self.panel_btn)
        row.addWidget(label("진하기", "muted"))
        self.alpha = slider(0, 100, int(self.lay.panel_alpha * 100), self._look_changed)
        row.addWidget(self.alpha, 1)
        part.addLayout(row)

        v.addWidget(label("소리와 페이드", "h2"))
        row = QHBoxLayout()
        row.addWidget(label("크기", "muted"))
        self.volume = slider(0, 150, int(self.lay.volume * 100), self._look_changed)
        row.addWidget(self.volume, 1)
        self.volume_text = label("", "muted")
        self.volume_text.setFixedWidth(42)
        row.addWidget(self.volume_text)
        v.addLayout(row)
        row = QHBoxLayout()
        self.fade_in, self.fade_out = self._seconds(self.lay.fade_in), self._seconds(self.lay.fade_out)
        for text, w in (("처음", self.fade_in), ("끝", self.fade_out)):
            row.addWidget(label(text, "muted"))
            row.addWidget(w, 1)
        v.addLayout(row)

        v.addWidget(label("보기", "h2"))
        self.guides = say(QCheckBox(), "인스타에서 가려지는 곳")
        self.guides.setChecked(True)
        self.guides.toggled.connect(self._view)
        v.addWidget(self.guides)
        self.cover = say(QCheckBox(), "커버 (줄 안쪽이 프로필에 보이는 곳)")
        self.cover.toggled.connect(self._view)
        v.addWidget(self.cover)
        v.addWidget(button("처음 모양으로", self._reset_look, "flat"), 0, Qt.AlignmentFlag.AlignLeft)
        v.addStretch(1)

        self.subs = SubtitleBox(self.edit, self.player.output_time, self._seek_subtitle,
                                self._sample if self.play.game == OSU else None, self.ctl.settings, self.play.id)
        self.subs.guides.setChecked(self.guides.isChecked())
        self.subs.guides.toggled.connect(self.guides.setChecked)
        self.guides.toggled.connect(self.subs.guides.setChecked)
        self.post = PostBox(self.edit, self.play.intro, self.ctl)
        side = QWidget()
        side.setFixedWidth(326)
        out = QVBoxLayout(side)
        out.setContentsMargins(0, 0, 0, 0)
        out.setSpacing(10)
        self.tabs, self.pages = QButtonGroup(self), QStackedWidget()
        tabs = QHBoxLayout()
        for i, (title, content) in enumerate((("디자인", box), ("자막", self.subs), ("게시", self.post))):
            tab = button(title)
            tab.setCheckable(True)
            self.tabs.addButton(tab, i)
            tab.setChecked(i == 0)
            tabs.addWidget(tab, 1)
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            area.setWidget(content)
            self.pages.addWidget(area)
        self.tabs.idClicked.connect(self._tab)
        out.addLayout(tabs)
        out.addWidget(self.pages, 1)
        out.addWidget(self._maker())
        return side

    @staticmethod
    def _part(v: QVBoxLayout, group: list) -> QVBoxLayout:
        """배치에 따라 숨기는 칸."""
        box = QWidget()
        inner = QVBoxLayout(box)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(v.spacing())
        v.addWidget(box)
        group.append(box)
        return inner

    def _fonts(self) -> QGridLayout:
        """프로필의 글자마다 크기."""
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(5)
        self.fonts = {}
        for i, (k, name) in enumerate(FONTS):
            bar, text = slider(SMALLEST, BIGGEST, self.lay.fonts.get(k, 100), self._look_changed), label("", "muted")
            text.setFixedWidth(42)
            self.fonts[k] = bar, text
            for at, w in enumerate((label(name, "muted"), bar, text)):
                grid.addWidget(w, i, at)
        grid.setColumnStretch(1, 1)
        return grid

    def _checks(self, items) -> QGridLayout:
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)
        for i, (k, name) in enumerate(items):
            c = say(QCheckBox(), self.play.points if k == "dp" else name)
            c.setChecked(self.lay.shows(k))
            c.toggled.connect(lambda on, k=k: self._show_item(k, on))
            self.items[k] = c
            grid.addWidget(c, i // 2, i % 2)
        return grid

    def _tab(self, index):
        self.tabs.button(index).setChecked(True)
        self.pages.setCurrentIndex(index)
        if index == 1:
            self.cover.setChecked(False)

    def _select_subtitle(self, index):
        self.player.pause()
        self._tab(1)
        self.subs.select(index)

    def _accents(self) -> QGridLayout:
        """강조색: 직접 고르기, 그 아래 맵 배경에서 뽑은 색과 맵 노트 색."""
        grid = QGridLayout()
        grid.setHorizontalSpacing(2)
        grid.setVerticalSpacing(4)
        self.accent_btn = button(" 직접 고르기", self._pick_accent)
        self.auto_btn = button("자동", lambda: self._use_accent(""), "flat", "맵 노트 색 가운데 가장 또렷한 색")
        row = QHBoxLayout()
        row.addWidget(self.accent_btn, 1)
        row.addWidget(self.auto_btn)
        grid.addLayout(row, 0, 0, 1, ACROSS + 2)
        self.swatches: dict[str, Swatch] = {}
        at = 1
        for name, key in (("맵 배경", "bg"), ("맵 노트", "note")):
            found = [(k, c) for k, c in panel.accent_choices(self.play).items() if k.startswith(key)]
            if found:
                grid.addWidget(label(name, "muted"), at, 0)
            for i, (k, c) in enumerate(found):
                self.swatches[k] = Swatch(c, lambda k=k: self._use_accent(k))
                grid.addWidget(self.swatches[k], at + i // ACROSS, 1 + i % ACROSS)
            at += -(-len(found) // ACROSS)
        grid.setColumnMinimumWidth(0, 62)
        grid.setColumnStretch(ACROSS + 1, 1)
        return grid

    def _maker(self) -> QWidget:
        box = card()
        v = QVBoxLayout(box)
        v.setContentsMargins(12, 11, 12, 12)
        v.setSpacing(8)
        self.length = label("")
        v.addWidget(self.length)
        self.pub_status = label("", "muted", True)
        v.addWidget(self.pub_status)
        self.make_btn = button("", self._make, "primary")
        v.addWidget(self.make_btn)
        self.post_btn = button("만든 릴스 인스타에 올리기", self._post_made, tip="다시 만들지 않고, 만들어 둔 영상을 그대로 올려요")
        v.addWidget(self.post_btn)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        v.addWidget(self.bar)
        self.after = QWidget()
        row = QHBoxLayout(self.after)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(button("폴더 열기", lambda: open_path(self.play.made)), 1)
        row.addWidget(button("글 복사", lambda: QGuiApplication.clipboard().setText(self.edit.post.caption or self.play.intro)), 1)
        v.addWidget(self.after)
        return box

    def _tools(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        self.play_btn = button("▶", self.player.toggle)
        self.play_btn.setFixedWidth(52)
        row.addWidget(self.play_btn)
        self.clock = label("")
        self.clock.setFixedWidth(118)
        row.addWidget(self.clock)
        self.cut_btn = button("고른 곳 빼기", self.line.cut_selection, tip="막대를 끌어서 고른 곳을 빼요 (Delete)")
        self.keep_btn = button("고른 곳만 남기기", self.line.keep_selection)
        row.addWidget(self.cut_btn)
        row.addWidget(self.keep_btn)
        self.hint = Elided(muted=True, px=14, right=True)
        row.addWidget(self.hint, 1)
        self.high_len = QSpinBox()
        self.high_len.setRange(5, 180)
        self.high_len.setValue(30)
        say(self.high_len, "초", "setSuffix")
        row.addWidget(self.high_len)
        row.addWidget(button("하이라이트만", self._highlight, tip="레벨의 미리듣기 위치부터 이 길이만큼만 남겨요"))
        row.addWidget(button("곡 전체로", self._whole))
        return row

    def _seconds(self, value: float) -> QDoubleSpinBox:
        w = QDoubleSpinBox()
        w.setRange(0, 5)
        w.setSingleStep(0.1)
        w.setDecimals(1)
        say(w, "초", "setSuffix")
        w.setMinimumWidth(92)               # 스스로 잡는 너비는 넉넉해서, 긴 말에서는 둘이 한 줄에 안 들어간다
        w.setValue(value)
        w.valueChanged.connect(lambda _v: self._look_changed())
        return w

    def _size_to_screen(self) -> None:
        g = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        h = min(int(g.height() * 0.9), 1010)
        self.resize(min(int(g.width() * 0.95), max(880, int((h - 170) * 9 / 16) + 312 + 220)), h)

    def _keys(self) -> None:
        self.shortcuts = []

        def key(seq, fn):
            self.shortcuts.append(QShortcut(QKeySequence(seq), self, fn))
        key(Qt.Key.Key_Space, self.player.toggle)
        key(Qt.Key.Key_Left, lambda: self._nudge(-1))
        key(Qt.Key.Key_Right, lambda: self._nudge(1))
        key("Shift+Left", lambda: self._nudge(-1 / 60))
        key("Shift+Right", lambda: self._nudge(1 / 60))
        key(Qt.Key.Key_Delete, self.line.cut_selection)
        key(Qt.Key.Key_Escape, lambda: self.line.set_selection(None))
        QApplication.instance().focusChanged.connect(self._focus_changed)

    def _focus_changed(self, _previous, current):
        typing = isinstance(current, (QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox)) and self.isAncestorOf(current)
        for shortcut in self.shortcuts:
            shortcut.setEnabled(not typing)

    def refresh_texts(self) -> None:
        """그때그때 달라지는 글 (언어를 바꿨을 때도)."""
        self.setWindowTitle(f"{self.play.title} - {tr(APP_TITLE)}")
        self._cut_changed()
        self._selection()
        self.post.refresh_texts()
        self._make_state(self.play.id)

    # ------------------------------------------------------------ 재생
    def _segments(self):
        return self.edit.segments(self.play)

    def _nudge(self, d: float) -> None:
        self._scrub(min(self.play.duration, max(0.0, self.player.t + d)))

    def _scrub(self, t: float) -> None:
        self.player.pause()
        self.player.seek(t)

    def _seek_subtitle(self, seconds):
        self.player.pause()
        # 두 프레임 사이로 정한 시작 시각은 실제로 자막이 보이는 첫 장으로 올린다.
        self.player.seek_output(math.ceil(seconds * FPS - 1e-7) / FPS)

    def _playing_changed(self, on: bool) -> None:
        self.play_btn.setText("❚❚" if on else "▶")
        # 일시정지하면 moved가 더 오지 않으므로 맵 영상도 여기에서 멈춘다.
        self._follow(self.player.t)

    def _on_moved(self, t: float) -> None:
        self.line.set_time(t, follow=self.player.playing)
        segs = self.player.segments
        pos, length = self.player.output_time(), total(segs) + self.edit.hold
        self.clock.setText(f"{clock_text(pos)} / {clock_text(length)}")
        self._follow(t)
        dark = self.player.fade_at(t, video=True)
        tail = min(round(pos * FPS), round(length * FPS) - 1) if self.player.held is not None else None
        if dark != self.canvas.dark or self.canvas.tail_frame != tail:
            self.canvas.tail_frame = tail
            self.canvas.dark = dark
            self.canvas.update()

    def _got_back(self, back, err) -> None:
        if back is None or self._closed:
            return
        self.canvas.set_back(back)
        if self.play.game == OSU:
            self.back.setEnabled(back.fits)
        if back.movie:
            self.movie = Player(back.movie, self, sound=False, rate=self.play.rate)
            self.movie.set_segments([(0.0, back.length)])
            self.movie.frame.connect(self.canvas.set_movie)
            self.movie.failed.connect(lambda m: self.ctl.log(f"미리보기 배경: {m}"))
            self._follow(self.player.t)

    def _follow(self, t: float) -> None:
        """맵 영상을 녹화의 t 초에 나오던 곳에 맞춘다."""
        if self.movie is None:
            return
        m = self.movie
        pos = backdrop.movie_position(self.play, t)
        end = max(0.0, self.canvas.back.length - (0.001 if self.play.game == OSU else 0.1))
        want, run = min(max(0.0, pos), end), self.player.playing and self.player.held is None and 0 <= pos < end
        if not m.playing and want >= self.canvas.back.length - 0.05:
            run = False     # Player.play()가 끝에서 처음으로 돌리는 구간은 직접 옮긴다
        if run and m.playing:
            if abs(m.t - want) > (0.06 if self.play.game == OSU else 0.15) and not m.seeking:
                m.seek(min(end, want + m.lag * self.play.rate))     # 옮기는 동안 플레이가 앞서 가는 만큼 더
        elif abs(m.t - want) > 0.001:
            m.seek(want)
        if run != m.playing:
            m.toggle()

    # ------------------------------------------------------------ 길이
    def _cut_changed(self) -> None:
        self.edit.fit_hold(self.play)
        segs = self._segments()
        self.player.set_segments(segs, self.edit.hold)
        self.canvas.set_segments(segs)
        n = total(segs) + self.edit.hold
        self.subs.check(n)
        self.post.check(n)
        text = tr("릴스 길이 {t}", t=clock_text(n))
        if n > MAX_SECONDS:
            text += tr("  (15분까지만 올릴 수 있어요)")
        self.length.setText(text)
        self._on_moved(self.player.t)
        self.line.update()

    def _selection(self) -> None:
        s = self.line.selection
        self.cut_btn.setEnabled(s is not None)
        self.keep_btn.setEnabled(s is not None)
        self.hint.set(tr("고른 길이 {n}초", n=f"{s[1] - s[0]:.1f}") if s else tr("막대를 끌면 구간을 고를 수 있어요"))

    def _highlight(self) -> None:
        n = self.high_len.value()
        lo, hi = self.play.auto_range()
        a = self.play.song_to_t(float(self.play.chart.get("preview") or 0))
        a = min(max(lo, a if a is not None else lo), hi)
        whole = Edit(start=a, end=hi).segments(self.play)
        if total(whole) < n:                    # 뒤에 남은 곡이 모자라면 그만큼 앞에서 시작
            before = Edit(start=lo, end=hi).segments(self.play)
            a = out_to_rec(before, max(0.0, total(before) - n))
            whole = Edit(start=a, end=hi).segments(self.play)
        self.edit.start, self.edit.cuts = a, []
        self.edit.end = out_to_rec(whole, n) if total(whole) > n else hi
        self._after_range()

    def _whole(self) -> None:
        e = Edit.auto(self.play)
        self.edit.start, self.edit.end, self.edit.cuts = e.start, e.end, []
        self._after_range()

    def _after_range(self) -> None:
        self.line.set_selection(None)
        self.line.show_all()
        self._cut_changed()
        self._scrub(self.edit.start)

    def _got_wave(self, wave, err) -> None:
        if not self._closed and err is None and wave is not None:
            self.line.wave = wave
            self.line.update()

    # ------------------------------------------------------------ 모양
    def _set_kind(self, b) -> None:
        self.lay.kind = b.kind
        self.cover.setChecked(False)
        self._look_changed()
        self._fill_page()

    def _show_item(self, k: str, on: bool) -> None:
        self.lay.hide = [x for x in self.lay.hide if x != k] + ([] if on else [k])
        self._look_changed()

    def _pick_accent(self) -> None:
        c = QColorDialog.getColor(self.canvas.info.accent, self, tr("강조색"))
        if c.isValid():
            self._use_accent(c.name())

    def _use_accent(self, choice: str) -> None:
        self.lay.accent = choice
        self._look_changed()

    def _pick_panel(self) -> None:
        c = QColorDialog.getColor(QColor(self.lay.panel_color), self, tr("인포 창 색"))
        if c.isValid():
            self.lay.panel_color = c.name()
            self._look_changed()

    def _look_changed(self) -> None:
        if self._loading:
            return
        lay = self.lay
        self.back.store(lay)
        self.rear.store(lay)
        self.rear.seen(lay.kind != FILL)
        for w in self.of_page:
            w.setVisible(lay.has_profile)
        for k in ("map", "counter"):
            if k in self.items:
                self.items[k].setVisible(lay.kind == PAGE)
        for k, (bar, text) in self.fonts.items():
            text.setText(f"{bar.value()}%")
        lay.fonts = {k: bar.value() for k, (bar, _) in self.fonts.items() if bar.value() != 100}
        for w in self.of_panel:
            w.setVisible(lay.kind != PAGE)
        lay.star_color = self.star.isChecked()
        lay.panel_alpha = self.alpha.value() / 100
        lay.volume = self.edit.volume = self.player.volume = self.volume.value() / 100
        lay.fade_in = self.edit.fade_in = self.player.fade_in = round(self.fade_in.value(), 2)
        lay.fade_out = self.edit.fade_out = self.player.fade_out = round(self.fade_out.value(), 2)
        self.canvas.dark = self.player.fade_at(self.player.t, video=True)
        self.volume_text.setText(f"{self.volume.value()}%")
        self.canvas.refresh()
        self.accent_btn.setIcon(_swatch(self.canvas.info.accent))
        self.panel_btn.setIcon(_swatch(QColor(lay.panel_color)))
        self.auto_btn.setVisible(bool(lay.accent))
        used = self.canvas.info.accent.name()
        now = lay.accent or next((k for k, w in self.swatches.items() if k.startswith("note") and w.color.name() == used), "")
        for k, w in self.swatches.items():
            w.setChecked(k == now)

    def _reset_look(self) -> None:
        """배치·색·항목·소리를 처음 상태로 (자른 구간은 그대로)."""
        kind = self.lay.kind
        new = Layout(kind=kind)
        self.lay.__dict__.update(new.__dict__)
        self._loading = True
        for k, c in self.items.items():
            c.setChecked(True)
        self.back.load(new)
        self.rear.load(new)
        for bar, _ in self.fonts.values():
            bar.setValue(100)
        self.star.setChecked(new.star_color)
        self.alpha.setValue(int(new.panel_alpha * 100))
        self.volume.setValue(int(new.volume * 100))
        self.fade_in.setValue(new.fade_in)
        self.fade_out.setValue(new.fade_out)
        self._loading = False
        self.lay.hide = []
        self._look_changed()

    # ------------------------------------------------------------ osu! 프로필과 비트맵
    def _fill_page(self) -> None:
        """아직 안 받은 것이 있으면 받는다."""
        if self.lay.has_profile:
            self._name_player()
            if any(osu_web.missing(self.play)):
                self._get_page()

    def _fetch(self) -> None:
        """적은 아이디의 프로필과 이 맵의 정보를 새로 받는다."""
        name = self.user.text().strip().removeprefix("@")
        known = (u for u in (self.play.player, self.ctl.settings.osu_user) if u.get("id") and u.get("name", "").lower() == name.lower())
        if name and self.fetch_btn.isEnabled():
            self._get_page({k: v for k, v in next(known, {"name": name}).items() if k in ("id", "name")})

    def _get_page(self, user: dict | None = None) -> None:
        self.fetch_btn.setEnabled(False)
        self._say_page("osu! 사이트에서 받는 중이에요")
        self.ctl.complete(self.play, user, self._got_page)

    def _got_page(self, errors: list[str]) -> None:
        if not self._closed:
            self.fetch_btn.setEnabled(True)
            self._name_player()
            if errors:
                self._say_page("osu! 사이트에서 못 받았어요. 아이디와 인터넷을 확인해 주세요.")

    def _say_page(self, text: str) -> None:
        self.page_state.setText(tr(text))
        self.page_state.setVisible(bool(text))

    def _name_player(self) -> None:
        name = self.play.player.get("name") or ""
        if not self.user.hasFocus():
            self.user.setText(name or self.ctl.settings.osu_user.get("name", ""))
        self._say_page("" if name else "osu! 아이디를 적고 새로 받기를 누르면 프로필이 나와요")

    def _page_changed(self, play_id: str) -> None:
        if play_id == self.play.id and not self._closed:
            osu_web.adopt(self.play)
            self.canvas.refresh()

    def _sample(self) -> Subtitle:
        """본보기 글: 영상 바로 아래에, 비트맵 카드 위로 겹치게."""
        if self.lay.kind != PAGE:
            return SAMPLE
        _x, y, _w, h = self.lay.video_rect(self.play.aspect, self.canvas.info.cards)
        return replace(SAMPLE, y=min(H, max(0, y + h + 96)))

    def _view(self) -> None:
        self.canvas.guides, self.canvas.cover = self.guides.isChecked(), self.cover.isChecked()
        self.canvas.update()

    # ------------------------------------------------------------ 만들기
    def _remember(self) -> None:
        s, texts = self.ctl.settings, self.edit.subtitles
        s.keep_look(self.play.game, self.lay)
        if texts != self._texts and (self.subs.stopped or any(q.keep and q.text.strip() for q in texts)):
            s.keep_texts(self.play, texts)
            self._texts = list(texts)
        self.post.remember()
        s.save()
        self.play.edit = self.edit.saved(self.play)
        self.play.save()

    def _make(self) -> None:
        st = self.ctl.jobs.get(self.play.id)
        if st and st["state"] in ("wait", "work", "publishing"):
            self.ctl.cancel_make(self.play.id)
            return
        self.player.pause()
        n = total(self._segments()) + self.edit.hold
        if not self.subs.check(n):
            self._tab(1)
            self.pages.currentWidget().ensureWidgetVisible(self.subs.warning)
            return
        if not self.post.check(n):
            self._show_post_warning()
            return
        self.ctl.settings.used_template(self.edit.template, self.edit.subtitles, self.play.id)
        self._remember()
        snapshot = copy.deepcopy(self.edit)
        snapshot.publish_to = self.post.account() if self.post.send.isChecked() else ""
        self.post.send.setChecked(False)
        self.ctl.make(self.play, snapshot, copy.deepcopy(self.lay))

    def _show_post_warning(self) -> None:
        self._tab(2)
        self.pages.currentWidget().ensureWidgetVisible(self.post.warning)

    def _post_made(self) -> None:
        """만들어 둔 영상을 그대로 올린다. 되돌릴 수 없으니 누를 때마다 물어본다."""
        if not self.post.check(MAX_SECONDS, sending=True):
            self._show_post_warning()
            return
        when = datetime.fromtimestamp(os.path.getmtime(self.play.made))
        if not ask(self, tr("{time}에 만든 영상을 @{name} 계정에 올릴까요?\n그 뒤에 고친 것은 안 들어가요.",
                            time=f"{when:%m-%d %H:%M}", name=self.post.account()), tr("올리기"), tr("취소")):
            return
        self._remember()
        snapshot = copy.deepcopy(self.edit)
        snapshot.publish_to = self.post.account()
        if not self.ctl.post_made(self.play, snapshot):
            tell(self, tr("만든 영상이 폴더에 없어요. 다시 제작해 주세요."), False)

    def _make_state(self, play_id: str) -> None:
        if play_id != self.play.id:
            return
        st = self.ctl.jobs.get(play_id)
        state = st["state"] if st else ""
        working = state in ("wait", "work")
        self.post.check(total(self._segments()) + self.edit.hold)
        self.post.setEnabled(not working and state != "publishing")
        message = (st or {}).get("publication", "")
        self.pub_status.setVisible(bool(message))
        detail = (st or {}).get("publication_detail", "")
        self.pub_status.setText(tr(message) + ("\n" + detail if detail else ""))
        self.bar.setVisible(working)
        made = not working and os.path.isdir(self.play.made)
        self.after.setVisible(made)
        self.post_btn.setVisible(made)
        self.post_btn.setEnabled(state != "publishing")
        if working:
            self.bar.setValue(int(st["p"] * 100))
            self.make_btn.setText(tr("만드는 중… {n}%  (누르면 취소)", n=int(st["p"] * 100)))
        elif state == "publishing":
            self.make_btn.setText(tr("게시 중단 요청"))
        elif self.post.send.isChecked():
            self.make_btn.setText(tr("릴스 제작 후 Instagram에 게시"))
        else:
            self.make_btn.setText(tr({"done": "다시 제작", "fail": "다시 만들기"}.get(state, "릴스로 제작")))
        self.make_btn.setToolTip(tr_error(st["error"]) if state == "fail" else "")

    def closeEvent(self, e) -> None:
        self._closed = True
        self.player.close()
        if self.movie is not None:
            self.movie.close()
        self._remember()
        self.ctl.busy.discard(self.play.dir)
        self.ctl.make_changed.disconnect(self._make_state)
        self.ctl.page_changed.disconnect(self._page_changed)
        self.closed.emit()
        super().closeEvent(e)


def _swatch(c: QColor) -> QPixmap:
    pm = QPixmap(18, 18)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QColor(255, 255, 255, 90))
    p.setBrush(c)
    p.drawRoundedRect(1, 1, 16, 16, 5, 5)
    p.end()
    return pm
