"""전체 흐름: 게임 소식 → 자동 녹화 → 클리어하면 보관 → 버튼을 누르면 릴스 만들기."""
from __future__ import annotations

import datetime as _dt
import os
import shutil
import threading
import time
import traceback
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, QTimer, Signal

from enso_tool import media

from . import audio, finder, instagram, link, osu_web, paths, studio, tunnel
from .lang import tr
from .layout import PAGE, Layout
from .leveldata import intro_for, level_video, osu_intro
from .osu import OsuSource
from .osu_files import backgrounds
from .play import ENSO, OSU, OSU_RESULT_SECONDS, RESULT_SECONDS, Edit, Play
from .recorder import Method, Recorded, Recorder, Target, find_method, method_by_name
from .render import Cancelled, Job, Made
from .server import BridgeServer
from .settings import Settings
from .store import Store

MIN_FREE = 3 * 1000 ** 3        # 저장 공간이 이보다 적으면 녹화하지 않는다
NAMES = {ENSO: "ENSO", OSU: "osu!"}


@dataclass
class Take:
    """지금 하는(또는 방금 끝난) 한 판."""
    game: str
    run: int
    chart: dict
    mods: dict
    folder: str = ""
    recorder: Recorder | None = None
    hits: list = field(default_factory=list)       # (게임 시각 초, 판정, 콤보, 최대, 정확도, DP 또는 PP)
    song: list = field(default_factory=list)       # (게임 시각 초, 곡 위치)
    pauses: list = field(default_factory=list)
    rate: float = 1.0
    clear: float | None = None
    left: float | None = None                      # 결과 화면에서 나간 때 (osu!)
    result: dict = field(default_factory=dict)
    back: dict = field(default_factory=dict)       # 게임에 보이는 배경
    player: dict = field(default_factory=dict)     # 로그인한 계정 (osu!)
    state: str = "rec"          # rec → saving → saved | failed
    error: str = ""
    want_make: bool = False
    black: bool = False         # 화면이 까맣게 녹화됐는지
    play: Play | None = None


def build_play(take: Take, rec: Recorded, to_local, handle: str) -> Play:
    """모은 기록을 녹화 영상 시간으로 옮긴다. to_local = 게임 시각 → perf_counter."""
    def at(u: float) -> float:
        return round(to_local(u) - rec.t0, 4)

    p = Play(id=os.path.basename(take.folder), game=take.game, created=_dt.datetime.now().isoformat(timespec="seconds"),
             chart=take.chart, mods=take.mods, width=rec.width, height=rec.height, duration=rec.duration,
             has_audio=rec.has_audio, heard=rec.has_audio, rate=take.rate, dir=take.folder)
    p.events = [[at(u), *c, combo, best, round(acc, 4), dp] for u, c, combo, best, acc, dp in take.hits]
    p.song = [[at(u), round(pos, 4)] for u, pos in take.song]
    p.pauses = [[at(a), at(b)] for a, b in take.pauses if b is not None]
    p.clear = at(take.clear) if take.clear is not None else None
    if take.left is not None:                       # 넘어가는 화면이 릴스의 마지막 장면이 되지 않게
        p.duration = min(p.duration, at(take.left) - 0.1)
    p.result = take.result
    p.back = take.back
    p.player = take.player
    if p.game == OSU:
        bg, video = backgrounds(p.chart)
        if video:
            p.movie = _keep_video(video, take.folder, p.chart["video_name"])
    else:
        bg = take.chart.get("bg") or ""
        p.movie = _keep_video(level_video(take.chart), take.folder)
    if bg and os.path.isfile(bg):
        try:
            cover = "cover" + _picture_type(bg)
            shutil.copyfile(bg, os.path.join(take.folder, cover))
            p.cover = cover
        except OSError:
            if p.game != OSU:  # osu!에서 맵이 교체되더라도 녹화는 보관한다
                raise
    p.intro = intro_for(take.chart, handle) if p.game == ENSO else osu_intro(p)
    p.save()
    if not p.has_audio:
        audio.add_level_song(p)
    return p


def _picture_type(path: str) -> str:
    """사진의 확장자. osu! lazer 의 파일은 이름이 해시라서 확장자가 없다."""
    if ext := os.path.splitext(path)[1].lower():
        return ext
    with open(path, "rb") as f:
        return ".png" if f.read(4) == b"\x89PNG" else ".jpg"


def _keep_video(video: str, folder: str, osu_name: str = "") -> str:
    """맵을 지우거나 고쳐도 릴스를 만들 수 있게 배경 영상을 녹화와 같이 둔다. 파일 이름을 돌려준다."""
    if not video:
        return ""
    name = "movie" + os.path.splitext(osu_name or video)[1].lower()
    path = os.path.join(folder, name)
    try:
        if not osu_name:                    # osu!의 해시 저장소에는 하드 링크도 만들지 않는다
            try:
                os.link(video, path)
                return name
            except OSError:
                pass
        shutil.copyfile(video, path)
    except OSError:
        return ""
    return name


class Controller(QObject):
    plays_changed = Signal()
    status_changed = Signal()
    make_changed = Signal(str)                  # 만드는 중인 녹화 id
    page_changed = Signal(str)                  # osu! 프로필이나 비트맵 정보를 받은 녹화 id
    notify = Signal(str, str)                   # 제목, 내용 (작업 표시줄 알림)
    _posted = Signal(object)                    # 다른 스레드 → 화면 스레드

    def __init__(self, settings: Settings, server: BridgeServer, store: Store, osu: OsuSource, parent=None):
        super().__init__(parent)
        self.settings, self.server, self.store, self.osu = settings, server, store, osu
        self.sources = {ENSO: server, OSU: osu}
        self.take: Take | None = None
        self.method: Method | None = None
        self.method_error = ""
        self.jobs: dict[str, dict] = {}         # id → {"p", "state", "error", "folder"}
        self._queue: list[tuple[Play, Layout, Edit | None]] = []
        self._job: Job | None = None
        self._publishing: dict[str, threading.Event] = {}
        self._closing = False
        self._finding, self._then = False, None
        self.busy: set[str] = set()             # 편집 창이 열어 둔 녹화 폴더
        self.log_lines: list[str] = []
        self._posted.connect(lambda fn: fn())
        for game, src in self.sources.items():
            src.message.connect(lambda d, game=game: self._on_message(game, d))
            src.online.connect(lambda on, game=game: self._on_online(game, on))
        osu.changed.connect(self.status_changed)
        if osu.popup is not None:
            osu.popup.not_yet = self._copying_screen
        self.apply_config()
        self._watch = QTimer(self)
        self._watch.setInterval(1000)
        self._watch.timeout.connect(self._tick)
        self._watch.start()

    # ------------------------------------------------------------ 도움
    def log(self, text: str) -> None:
        line = f"{_dt.datetime.now():%m-%d %H:%M:%S} {text}"
        self.log_lines.append(line)
        del self.log_lines[:-300]
        try:
            os.makedirs(paths.config_dir(), exist_ok=True)
            path = os.path.join(paths.config_dir(), "log.txt")
            if os.path.isfile(path) and os.path.getsize(path) > 1_000_000:
                os.replace(path, path + ".old")
            with open(path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    def aside(self, work, done) -> None:
        """work 를 다른 스레드에서 하고 결과(또는 오류)를 화면 스레드의 done 에 넘긴다."""
        def run():
            try:
                res, err = work(), None
            except Cancelled as e:
                res, err = None, e
            except Exception as e:  # noqa: BLE001
                res, err = None, e
                self.log("".join(traceback.format_exception(e))[-1500:])
            try:
                self._posted.emit(lambda: done(res, err))
            except RuntimeError:            # 그새 프로그램을 껐다
                pass
        threading.Thread(target=run, daemon=True).start()

    def take_over(self) -> None:
        """ENSO Reels Studio 에서 쓰던 모양과 녹화한 판을 한 번 베껴 온다. 쓰던 설정은 옆에 하나 남겨 둔다."""
        look = studio.look(self.settings, self.store)
        if look:
            if os.path.isfile(self.settings.path()):
                shutil.copyfile(self.settings.path(), self.settings.path() + ".before-studio")
            self.settings.layout = look
            self.settings.studio.append(studio.LOOK)
            self.settings.save()
            self.log("ENSO Reels Studio 에서 쓰던 모양을 가져옴")

        def work():
            taken = []
            for name in studio.waiting(self.settings, self.store):
                try:
                    studio.copy(name, self.store, MIN_FREE)
                    taken.append(name)
                except OSError as e:
                    self.log(f"ENSO Reels Studio 의 녹화를 못 가져옴: {name}: {e}")
            return taken

        def done(taken, _err):
            if taken:
                self.settings.studio += taken
                self.settings.save()
                self.log(f"ENSO Reels Studio 에서 녹화 {len(taken)}개를 가져옴")
                self.plays_changed.emit()
        self.aside(work, done)

    def apply_config(self) -> None:
        for src in self.sources.values():
            src.set_config(dp=self.settings.show_dp, texts=link.texts())

    @property
    def recording(self) -> bool:
        return self.take is not None and self.take.state == "rec" and self.take.recorder is not None

    @property
    def seconds(self) -> float:
        return time.perf_counter() - self.take.recorder.began if self.recording else 0.0

    def status(self, game: str = ENSO) -> tuple[str, str]:
        """(종류, 창에 보일 글)."""
        mine = self.take is not None and self.take.game == game
        if not self.sources[game].connected:
            if game == ENSO:
                return "off", tr("ENSO 를 켜면 자동으로 연결돼요")
            if self.osu.game is None:
                return "off", tr("osu! lazer 를 켜면 자동으로 녹화해요")
            if self.osu.waited < (20 if self.osu.log is None else 120) or self.osu.ready:       # 창을 내려 두었으면 올릴 때까지
                return "wait", tr("osu! 와 연결하는 중이에요")
            return "error", tr("osu! 와 연결하지 못했어요. 기록을 복사해서 보내 주세요.")
        if mine and self.recording:
            s = int(self.seconds)
            return "rec", tr("녹화 중 {t}", t=f"{s // 60}:{s % 60:02d}")
        if self._finding:
            return "wait", tr("이 PC 에 맞는 녹화 방법을 찾는 중이에요")
        if self.method is None and self.method_error:
            return "error", tr(self.method_error)
        if mine and self.take.state == "saving":
            return "wait", tr("녹화를 저장하는 중이에요")
        if game == ENSO:
            return "on", tr("ENSO 연결됨. 플레이하면 자동으로 녹화해요")
        if self.osu.tosu.missing:
            return "on", tr("osu! 연결됨. 이 버전은 아직 PP 를 못 읽어서 녹화만 해요")
        if self.osu.tosu.stuck:
            return "error", tr("osu! 를 녹화할 수는 있는데 PP 를 못 읽어요. 기록을 복사해서 보내 주세요.")
        return "on", tr("osu! 연결됨. 플레이하면 자동으로 녹화해요")

    def _tick(self) -> None:
        if self.recording:
            self.status_changed.emit()

    # ------------------------------------------------------------ 녹화 방법 찾기
    def _copying_screen(self) -> bool:
        """gdigrab 은 화면을 그대로 베껴서, 녹화에서 빼 둔 작은 창도 검은 상자로 찍힌다. 그때는 녹화가 끝난 다음에 보인다."""
        return (self.take is not None and self.take.recorder is not None and self.take.state != "failed"
                and self.method is not None and self.method.capture == "gdi")

    def _target(self, game: str, d: dict | None = None) -> Target:
        h = {**self.sources[game].hello, **(d or {})}
        w = h.get("win") or [1920, 1080, 0]
        return Target(int(h.get("hwnd") or 0), int(h.get("pid") or 0), int(w[0]), int(w[1]))

    def find_again(self) -> None:
        """녹화 방법을 처음부터 다시 찾는다 (게임이 꺼져 있으면 다음에 켤 때)."""
        self.settings.encoder = {}
        self.settings.save()
        self.method, self.method_error = None, ""
        on = [game for game, src in self.sources.items() if src.connected]
        if on and not self.recording:
            self._find(self._target(on[-1]), skip_cache=True)

    def _find(self, target: Target, skip_cache: bool = False, then=None) -> None:
        """찾으면 then 을 부른다. 벌써 찾는 중이면 그것이 끝날 때 부른다 (마지막에 부탁한 것만)."""
        self._then = then or self._then
        if self._finding:
            return
        known = self.settings.encoder.get("name", "")
        if known and not skip_cache and method_by_name(known):
            self.method = method_by_name(known)
            self._found()
            return
        self._finding = True
        self.status_changed.emit()

        def done(m, err):
            self._finding = False
            self.method = m
            self.method_error = "" if m else "이 PC 에서 화면 녹화가 안 돼요 (설정 > 기록 보기)"
            if m:
                self.settings.encoder = {"name": m.name}
                self.settings.save()
            self.status_changed.emit()
            self._found()
        screen = self.settings.screen_capture
        self.aside(lambda: find_method(target, known, self.log, screen), done)

    def _found(self) -> None:
        then, self._then = self._then, None
        if then is not None and self.method is not None:
            then()

    # ------------------------------------------------------------ 게임 소식
    def _on_online(self, game: str, on: bool) -> None:
        self.log(f"{NAMES[game]} 연결됨" if on else f"{NAMES[game]} 연결 끊김")
        if not on and self.take is not None and self.take.game == game and self.take.state == "rec":
            if self.take.clear is not None:
                self._save()
            else:
                self._drop()
        self.status_changed.emit()

    def _on_message(self, game: str, d: dict) -> None:
        """hello 와 start 말고는 지금 하는(또는 방금 끝난) 판의 게임에서 온 것만 듣는다."""
        e = str(d.get("e"))
        if e in ("hello", "start"):
            getattr(self, "_on_" + e)(game, d)
        elif self.take is not None and self.take.game == game and (fn := getattr(self, "_on_" + e, None)):
            fn(d)

    @staticmethod
    def _u(d: dict) -> float:
        return float(d.get("u", 0)) / 1e6

    def _on_hello(self, game: str, d: dict) -> None:
        self.log(f"게임 {d.get('game')} pid={d.get('pid')} 창={d.get('win')}")
        exe = d.get("exe") or ""
        if game == ENSO and os.path.isfile(exe) and os.path.dirname(exe) != self.settings.game_dir:
            self.settings.game_dir = os.path.dirname(exe)
            self.settings.save()
        self._find(self._target(game))

    def _on_start(self, game: str, d: dict) -> None:
        self._drop()
        self.take = Take(game, int(d.get("run", 0)), d.get("chart") or {}, d.get("mods") or {})
        self.take.rate = float(self.take.mods.get("speed") or 1.0)
        if self.store.free_bytes() < MIN_FREE:
            self.take.state, self.take.error = "failed", "저장 공간이 부족해요"
            self.log("저장 공간 부족으로 녹화 안 함")
        elif self.method is not None:
            self._record(d)
        else:                   # 아직 찾는 중이면 찾는 대로 시작
            take = self.take
            self._find(self._target(game, d), then=lambda: self.take is take and take.recorder is None
                       and take.state == "rec" and take.clear is None and self._record(d))
        self.status_changed.emit()

    def _record(self, d: dict) -> None:
        take = self.take
        if take is None or self.method is None:
            return
        take.folder = take.folder or self.store.new_folder()
        take.recorder = Recorder(self._target(take.game, d), take.folder, self.method)
        try:
            take.recorder.start()
        except Exception as e:  # noqa: BLE001
            take.state, take.error = "failed", "녹화를 시작하지 못했어요"
            self.log(f"녹화 시작 실패: {e}")
            return
        self.log(f"녹화 시작 ({self.method.name}): {take.chart.get('title')} [{take.chart.get('diff')}]")
        QTimer.singleShot(1500, lambda: self._check(take, d))

    def _check(self, take: Take, d: dict) -> None:
        """시작하자마자 꺼졌으면 (그래픽 드라이버가 바뀐 경우 등) 되는 방법을 다시 찾아서 이어서 녹화."""
        if take is not self.take or take.state != "rec" or take.recorder is None or take.recorder.running:
            return
        self.log("녹화가 바로 꺼짐: " + " / ".join(take.recorder.video.log[-4:]))
        take.recorder.cancel()
        take.recorder = None
        self.method = None
        self._find(self._target(take.game, d), skip_cache=True,
                   then=lambda: self.take is take and take.state == "rec" and self._record(d))

    def _on_song(self, d: dict) -> None:
        if self.take.state == "rec" and self.take.clear is None:
            self.take.song.append((self._u(d), float(d.get("pos", 0))))
            self.take.rate = float(d.get("rate") or self.take.rate)
            self.take.back = d.get("back") or self.take.back

    def _on_hit(self, d: dict) -> None:
        if self.take.state == "rec":
            c = [int(x) for x in (d.get("c") or [0] * 5)]
            self.take.hits.append((self._u(d), c, int(d.get("combo", 0)), int(d.get("max", 0)),
                                   float(d.get("acc", 0)), int(d.get("dp", 0))))

    def _on_pause(self, d: dict) -> None:
        self.take.pauses.append([self._u(d), None])

    def _on_resume(self, d: dict) -> None:
        if self.take.pauses and self.take.pauses[-1][1] is None:
            self.take.pauses[-1][1] = self._u(d)

    def _on_end(self, d: dict) -> None:
        self.log(f"판 끝 ({d.get('why')}) → 녹화 지움")
        self._drop()
        self.status_changed.emit()

    def _on_clear(self, d: dict) -> None:
        take = self.take
        take.clear = self._u(d)
        take.result = {k: d[k] for k in ("c", "acc", "score", "dp", "max") if k in d}
        if take.game == OSU:            # 판이 끝나야 아는 것이 있어서 한꺼번에 온다
            take.chart, take.mods, take.back, take.hits, take.song, take.pauses = (
                d[k] for k in ("chart", "mods", "back", "hits", "song", "pauses"))
            take.rate = take.mods["speed"]
            take.player = d.get("player") or {}
            self.log(f"클리어: PP {d.get('dp')}, 판정 {len(take.hits)}번, 구간 {len(take.song)}개")
        else:
            self.log(f"클리어: DP {d.get('dp')} (실시간 마지막 {d.get('live')})")
        if take.state == "failed":
            self._tell_game("fail", take.error or "녹화하지 못했어요")
            return
        seconds = RESULT_SECONDS if take.game == ENSO else OSU_RESULT_SECONDS
        QTimer.singleShot(int(seconds * 1000) + 60, lambda: self.take is take and self._save())

    def _on_leave(self, d: dict) -> None:
        if self.take.clear is not None:
            if self.take.game == OSU and self.take.state == "rec":
                self.take.left = self._u(d)
            self._save()

    def _on_make(self, d: dict) -> None:
        take = self.take
        if take.clear is None:
            return
        if take.state == "saved" and take.play is not None:
            self.make(take.play)
        elif take.state == "failed":
            self._tell_game("fail", take.error or "녹화하지 못했어요")
        else:
            take.want_make = True
            self._tell_game("work", "릴스 만드는 중…")

    def _on_open(self, d: dict) -> None:
        play = self.take.play
        if play is not None and play.made:
            open_path(play.made)

    # ------------------------------------------------------------ 녹화 끝내기
    def _drop(self) -> None:
        """클리어하지 못한 녹화는 지운다. 클리어했으면 저장한다."""
        take, self.take = self.take, None
        if take is None:
            return
        if take.clear is not None and take.state == "rec" and take.recorder is not None:
            self._save(take)
        elif take.state in ("rec", "failed"):
            rec, folder = take.recorder, take.folder

            def work():
                if rec is not None:
                    rec.cancel()
                if folder:
                    self.store.delete(folder)
            take.state = "failed"
            self.aside(work, lambda r, e: None)

    def _save(self, take: Take | None = None) -> None:
        take = take or self.take
        if take is None or take.state != "rec":
            return
        if take.recorder is None:
            take.state, take.error = "failed", "녹화하지 못했어요"
            self._tell_game("fail", take.error)
            return
        take.state = "saving"
        self.status_changed.emit()
        clock = self.sources[take.game].clock
        handle = self.settings.intro_handle()

        def work():
            rec = take.recorder.finish()
            take.black = rec.black
            return build_play(take, rec, clock.local, handle)

        def done(play, err):
            if err is not None:
                take.state, take.error = "failed", "녹화 파일을 저장하지 못했어요"
                self.log(f"저장 실패: {err}")
                self.store.delete(take.folder)
                if take is self.take:
                    self._tell_game("fail", take.error)
            else:
                take.state, take.play = "saved", play
                why = take.recorder.audio.error
                if why:
                    self.log(f"소리 녹음: {why}" + (" (다시 열어서 녹음함)" if play.heard else ""))
                if not play.heard:
                    self.log("녹음된 소리가 없어서 레벨 음원을 넣음" if play.has_audio else "소리 없이 저장됨")
                self.log(f"저장: {play.title} {play.duration:.1f}초 {play.width}x{play.height}")
                if why and not play.heard:
                    self._was_silent(take)
                if take.black:
                    self._was_black()
                self.store.prune(self.settings.keep, self._in_use() | {take.folder}, self.settings.studio)
                if play.game == OSU:
                    self.complete(play)
                if take.want_make:
                    self.make(play)
            take.recorder = None
            self.plays_changed.emit()
            self.status_changed.emit()
        self.aside(work, done)

    def _was_silent(self, take: Take) -> None:
        """게임 소리를 못 녹음한 판이라고 알린다 (맵 음원만 들어가서 히트 사운드가 없다)."""
        self.notify.emit("ENSO 소리가 녹음되지 않았어요" if take.game == ENSO else "osu! 소리가 녹음되지 않았어요",
                         "맵 음원만 넣었어요. 히트 사운드가 필요하면 다시 쳐 주세요.")
        if take is self.take and not take.want_make:
            self._tell_game("silent", "릴스로 제작 (히트 사운드 없음)", "make")

    def _was_black(self) -> None:
        """창 녹화가 까맣게 나오는 PC 면 다음 판부터 화면에서 잘라 녹화한다."""
        self.log("화면이 까맣게 녹화됨")
        self.notify.emit("화면이 까맣게 녹화됐어요", "다음 판부터 다른 방법으로 녹화해요. 또 그러면 게임을 창 모드로 바꿔 주세요.")
        if not self.settings.screen_capture:
            self.settings.screen_capture = True
            self.find_again()

    def delete(self, play: Play) -> None:
        """녹화를 지운다. 만든 릴스는 다른 폴더에 있어서 남는다."""
        if not self.using(play):
            self.store.delete(play.dir)
            self.plays_changed.emit()

    def using(self, play: Play) -> bool:
        """편집하거나 만들거나 올리는 중인지."""
        return play.dir in self._in_use() or play.id in self._publishing

    def _in_use(self) -> set[str]:
        out = set(self.busy) | {p.dir for p, _, _ in self._queue}
        if self._job is not None:
            out.add(self._job.play.dir)
        if self.take is not None and self.take.folder:
            out.add(self.take.folder)
        return out

    # ------------------------------------------------------------ 릴스 만들기
    def make(self, play: Play, edit: Edit | None = None, layout: Layout | None = None) -> None:
        cur = self.jobs.get(play.id)
        if self._closing or cur and cur["state"] in ("wait", "work", "publishing"):
            return
        self.jobs[play.id] = {"p": 0.0, "state": "wait", "error": "", "folder": ""}
        self._queue.append((play, layout or self.settings.look(play.game), edit))
        self._make_state(play)
        self._next()

    def cancel_make(self, play_id: str) -> None:
        if play_id in self._publishing:
            self._publishing[play_id].set()
            return
        self._queue = [q for q in self._queue if q[0].id != play_id]
        if self._job is not None and self._job.play.id == play_id:
            self.jobs[play_id]["cancelled"] = True
            self._job.cancel()
        elif play_id in self.jobs:
            self.jobs.pop(play_id)
            self.make_changed.emit(play_id)

    def _next(self) -> None:
        if self._closing or self._job is not None or not self._queue:
            return
        play, layout, edit = self._queue.pop(0)
        st = self.jobs[play.id]
        st["state"] = "work"
        last = [-1]

        def progress(x: float) -> None:
            n = int(x * 100)
            if n != last[0]:
                last[0] = n
                self._posted.emit(lambda: self._progress(play, x))

        edit = edit or Edit.of(play, self.settings.texts(play), volume=layout.volume, fade_in=layout.fade_in, fade_out=layout.fade_out)
        job = self._job = Job(play, layout, edit, out_dir=self.settings.out_dir, level=self.settings.level_sound,
                              prefer=self.settings.encoder.get("name", ""), progress=progress)
        self._make_state(play)
        began = time.perf_counter()

        def done(made: Made | None, err):
            self._job = None
            if isinstance(err, Cancelled):
                self.jobs.pop(play.id, None)
            elif err is not None:
                st.update(state="fail", error=str(err))
                self.log(f"릴스 실패: {err}")
                self.notify.emit("릴스를 만들지 못했어요", str(err)[:200])
            else:
                st.update(state="done", p=1.0, folder=made.folder)
                play.made = made.folder
                if os.path.isdir(play.dir):
                    osu_web.adopt(play)         # 만드는 동안 받은 것을 지우지 않게
                    play.save()
                self.log(f"릴스 완성 {made.seconds:.0f}초짜리, {time.perf_counter() - began:.0f}초 걸림: {made.folder}")
                if made.note:
                    self.log(made.note)
                if edit and edit.publish_to and not self._closing and not st.get("cancelled"):
                    self._publish(play, st, made, edit)
                if self.settings.open_folder and not self._osu_in_front():
                    open_path(made.folder)
                self.plays_changed.emit()
            self._make_state(play)
            self._next()

        def work():
            if layout.kind == PAGE:             # 방금 친 판이면 아직 받는 중일 수 있다
                self._note_page(osu_web.complete(play, self.settings.osu_user))
            return job.run()
        self.aside(work, done)

    # ------------------------------------------------------------ osu! 누리집
    def complete(self, play: Play, user: dict | None = None, done=None) -> None:
        """osu! 프로필과 비트맵 정보를 받아 둔다. user 를 주면 그 계정으로 처음부터 다시."""
        def work():
            return osu_web.complete(play, user or self.settings.osu_user, again=bool(user))

        def then(errors, err):
            self._note_page(errors or ([str(err)] if err else []))
            who = {k: play.player[k] for k in ("id", "name") if k in play.player}
            if who and not err and who != self.settings.osu_user:
                self.settings.osu_user = who
                self.settings.save()
            self.page_changed.emit(play.id)
            if done is not None:
                done(errors or ([str(err)] if err else []))
        self.aside(work, then)

    def _note_page(self, errors: list[str]) -> None:
        for e in errors:
            self.log(f"osu! 누리집에서 못 받음: {e}")

    def post_made(self, play: Play, edit: Edit) -> bool:
        """만들어 둔 릴스를 다시 만들지 않고 그대로 올린다. 영상이 없으면 False."""
        st = self.jobs.get(play.id)
        videos = [f for f in os.listdir(play.made) if f.endswith(".mp4")] if os.path.isdir(play.made) else []
        if self._closing or not videos or st and st["state"] in ("wait", "work", "publishing"):
            return False
        video = os.path.join(play.made, videos[0])
        st = self.jobs[play.id] = {"p": 1.0, "state": "done", "error": "", "folder": play.made}
        self._publish(play, st, Made(play.made, video, "", "", media.probe(video).duration_ms / 1000), edit)
        self._make_state(play)
        return True

    def _publish(self, play, st, made, edit):
        """제작이 끝난 바로 그 MP4만 전송한다. 게시 실패와 로컬 제작 성공은 별개다."""
        stop = self._publishing[play.id] = threading.Event()
        st.update(state="publishing", publication="Instagram에 게시하는 중…", publication_detail="")
        diagnostic = instagram.Diagnostic()
        last = [""]

        def say(text: str, **kw) -> None:       # 작업 스레드에서 불린다
            text = tr(text, **kw)
            if text != last[0]:
                last[0] = text
                self._posted.emit(lambda: show(text))

        def show(text: str) -> None:
            if st["state"] == "publishing":
                st["publication"] = text
                self._make_state(play)

        def work():
            try:
                return instagram.publish(made, edit.post, edit.publish_to, stop, diagnostic=diagnostic, say=say,
                                         share=tunnel.share if self.settings.insta_link else None)
            except Exception:  # noqa: BLE001      aside는 예외를 통째로 기록한다. 게시 작업에서는 항상 고정된 문구만 돌려준다.
                return instagram.UNKNOWN if diagnostic.attempted else instagram.FAILED

        def done(message, error):
            message = message or instagram.UNKNOWN
            self._publishing.pop(play.id, None)
            st.update(state="done", publication=message)
            if message not in (instagram.SUCCESS, instagram.CANCELLED) and diagnostic.last is not None:
                st["publication_detail"] = diagnostic.text()
            for line in (*diagnostic.trail, message):       # 토큰, 주소, 계정은 들어 있지 않다
                self.log(f"인스타: {line}")
            self._make_state(play)
            self.notify.emit("Instagram 자동 게시", message)
        self.aside(work, done)

    def _osu_in_front(self) -> bool:
        """전체 화면 osu! 는 다른 창이 앞으로 나오면 내려가 버린다. 그동안은 결과 화면의 작은 창에서 연다."""
        return self.osu.game is not None and finder.front() == self.osu.game.pid

    def _progress(self, play: Play, x: float) -> None:
        st = self.jobs.get(play.id)
        if st and st["state"] == "work":
            st["p"] = x
            self._make_state(play)

    def _make_state(self, play: Play) -> None:
        """만드는 상태를 창과 게임 화면 버튼에 알린다."""
        self.make_changed.emit(play.id)
        if self.take is None or self.take.play is None or self.take.play.id != play.id:
            return
        st = self.jobs.get(play.id)
        if st is None:
            self._tell_game("", "")
        elif st["state"] in ("done", "publishing"):
            self._tell_game("done", "릴스 완성 · 폴더 열기", "open")
        elif st["state"] == "fail":
            self._tell_game("fail", "만들지 못했어요 · 다시 하기", "make")
        else:
            self._tell_game("work", "릴스 만드는 중… {n}%", n=int(st["p"] * 100))

    def _tell_game(self, state: str, text: str, action: str = "", **kw) -> None:
        self.sources[self.take.game].send({"e": "make", "state": state, "text": tr(text, **kw), "action": action})

    # ------------------------------------------------------------ 끝내기
    def shutdown(self) -> None:
        self._closing = True
        for stop in self._publishing.values():
            stop.set()
        if self._job is not None:
            self._job.cancel()
        take, self.take = self.take, None
        if take is not None and take.recorder is not None and take.state == "rec":
            take.recorder.cancel()
            self.store.delete(take.folder)
        self.osu.close()


def open_path(path: str) -> None:
    import subprocess
    import sys
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606
    elif shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
