"""다른 프로그램으로 녹화한 영상 + 레벨 파일로 릴스 만들기 (판정 기록이 없어서 DP 는 안 나온다)."""
from __future__ import annotations

import datetime as _dt
import os

from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QHBoxLayout, QLineEdit, QVBoxLayout

from enso_tool import media

from .align import find_song
from .controller import Controller
from .lang import tr, tr_error
from .leveldata import chart_info, open_ensz
from .play import Play
from .ui import button, label, tell


def play_from_video(video: str, level, diff: str, folder: str, handle: str) -> Play:
    """영상과 레벨 난이도 → 편집할 수 있는 한 판."""
    from enso_tool.intro import make_intro
    pr = media.probe(video)
    if not pr.has_video or not pr.duration_ms:
        raise RuntimeError("영상 파일이 아니에요.")
    chart = chart_info(level, diff, folder)
    p = Play(id=os.path.basename(folder), created=_dt.datetime.now().isoformat(timespec="seconds"), chart=chart,
             video=os.path.abspath(video), width=pr.width, height=pr.height, duration=pr.duration_ms / 1000,
             has_audio=pr.has_audio, dir=folder)
    if chart.get("bg"):
        p.cover = os.path.basename(chart["bg"])
    if chart.get("video"):
        p.movie = os.path.basename(chart["video"])
    if pr.has_audio and chart.get("song"):
        found = find_song(video, chart["song"])
        if found:
            p.song = [[round(found[0], 4), 0.0]]
    p.intro = make_intro(level, handle, int(chart["length"] * 1000) or None)
    p.save()
    return p


class ImportDialog(QDialog):
    def __init__(self, ctl: Controller, parent=None):
        super().__init__(parent)
        self.ctl, self.level, self.play = ctl, None, None
        self.setWindowTitle(tr("다른 녹화 영상으로 만들기"))
        self.setMinimumWidth(480)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        self.video = self._file(v, "녹화 영상", self._pick_video)
        self.ensz = self._file(v, "레벨 파일 (ensz)", self._pick_level)
        v.addWidget(label("플레이한 난이도", "muted"))
        self.diff = QComboBox()
        v.addWidget(self.diff)
        v.addWidget(label("판정 기록이 없는 영상이라 DP·정확도·콤보는 안 나와요.", "muted", True))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("취소", self.reject))
        self.ok = button("편집 창 열기", self._go, "primary")
        row.addWidget(self.ok)
        v.addLayout(row)
        self._check()

    def _file(self, v, text: str, pick) -> QLineEdit:
        v.addWidget(label(text, "muted"))
        row = QHBoxLayout()
        e = QLineEdit()
        e.setReadOnly(True)
        row.addWidget(e, 1)
        row.addWidget(button("고르기", pick))
        v.addLayout(row)
        return e

    def _check(self) -> None:
        self.ok.setEnabled(bool(self.video.text()) and self.level is not None and self.diff.count() > 0)

    def _pick_video(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, tr("녹화 영상"), os.path.dirname(self.video.text()),
                                           f"{tr('영상')} (*.mp4 *.mkv *.mov *.webm *.avi *.flv *.ts)")
        if f:
            self.video.setText(os.path.normpath(f))
            self._check()

    def _pick_level(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, tr("레벨 파일"), os.path.dirname(self.ensz.text()),
                                           f"{tr('ENSO 레벨')} (*.ensz)")
        if f:
            self.load_level(f)

    def load_level(self, path: str) -> None:
        from enso_tool.chart import format_overall, godot_capitalize
        try:
            level = open_ensz(path)
        except Exception as e:  # noqa: BLE001
            tell(self, f"{tr('레벨 파일을 읽지 못했어요.')}\n{tr_error(e)}", False)
            return
        self.level = level
        self.ensz.setText(os.path.normpath(path))
        self.diff.clear()
        for name in level.game_order():
            self.diff.addItem(f"{godot_capitalize(level.file_stems()[name])}  ★{format_overall(level.stars(name))}", name)
        self.diff.setCurrentIndex(self.diff.count() - 1)
        self._check()

    def _go(self) -> None:
        self.ok.setEnabled(False)
        self.ok.setText(tr("준비하는 중…"))
        folder = self.ctl.store.new_folder()
        video, level, diff, handle = self.video.text(), self.level, self.diff.currentData(), \
            self.ctl.settings.intro_handle()

        def done(play, err):
            if err is not None:
                self.ctl.store.delete(folder)
                self.ok.setText(tr("편집 창 열기"))
                self._check()
                tell(self, f"{tr('불러오지 못했어요.')}\n{tr_error(err)}", False)
                return
            self.play = play
            self.ctl.plays_changed.emit()
            self.accept()
        self.ctl._thread(lambda: play_from_video(video, level, diff, folder, handle), done)
