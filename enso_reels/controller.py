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

from . import audio, link, paths
from .lang import tr
from .layout import Layout
from .leveldata import intro_for, level_video
from .play import RESULT_SECONDS, Edit, Play
from .recorder import Method, Recorded, Recorder, Target, find_method, method_by_name
from .render import Cancelled, Job, Made
from .server import BridgeServer
from .settings import Settings
from .store import Store

MIN_FREE = 3 * 1000 ** 3        # 저장 공간이 이보다 적으면 녹화하지 않는다


@dataclass
class Take:
    """지금 하는(또는 방금 끝난) 한 판."""
    run: int
    chart: dict
    mods: dict
    folder: str = ""
    recorder: Recorder | None = None
    hits: list = field(default_factory=list)       # (게임 시각 초, 판정, 콤보, 최대, 정확도, DP)
    song: list = field(default_factory=list)       # (게임 시각 초, 곡 위치)
    pauses: list = field(default_factory=list)
    rate: float = 1.0
    clear: float | None = None
    result: dict = field(default_factory=dict)
    back: dict = field(default_factory=dict)       # 게임에 보이는 배경
    state: str = "rec"          # rec → saving → saved | failed
    error: str = ""
    want_make: bool = False
    black: bool = False         # 화면이 까맣게 녹화됐는지
    play: Play | None = None


def build_play(take: Take, rec: Recorded, to_local, handle: str) -> Play:
    """모은 기록을 녹화 영상 시간으로 옮긴다. to_local = 게임 시각 → perf_counter."""
    def at(u: float) -> float:
        return round(to_local(u) - rec.t0, 4)

    p = Play(id=os.path.basename(take.folder), created=_dt.datetime.now().isoformat(timespec="seconds"),
             chart=take.chart, mods=take.mods, width=rec.width, height=rec.height, duration=rec.duration,
             has_audio=rec.has_audio, heard=rec.has_audio, rate=take.rate, dir=take.folder)
    p.events = [[at(u), *c, combo, best, round(acc, 4), dp] for u, c, combo, best, acc, dp in take.hits]
    p.song = [[at(u), round(pos, 4)] for u, pos in take.song]
    p.pauses = [[at(a), at(b)] for a, b in take.pauses if b is not None]
    p.clear = at(take.clear) if take.clear is not None else None
    p.result = take.result
    bg = take.chart.get("bg") or ""
    if bg and os.path.isfile(bg):
        p.cover = "cover" + os.path.splitext(bg)[1].lower()
        shutil.copyfile(bg, os.path.join(take.folder, p.cover))
    p.movie, p.back = _keep_video(level_video(take.chart), take.folder), take.back
    p.intro = intro_for(take.chart, handle)
    p.save()
    if not p.has_audio:
        audio.add_level_song(p)
    return p


def _keep_video(video: str, folder: str) -> str:
    """맵을 지우거나 고쳐도 릴스를 만들 수 있게 배경 영상을 녹화와 같이 둔다. 파일 이름을 돌려준다."""
    if not video:
        return ""
    name = "movie" + os.path.splitext(video)[1].lower()
    path = os.path.join(folder, name)
    try:
        try:
            os.link(video, path)            # 같은 드라이브면 공간을 더 안 쓴다
        except OSError:
            shutil.copyfile(video, path)
    except OSError:
        return ""
    return name


class Controller(QObject):
    plays_changed = Signal()
    status_changed = Signal()
    make_changed = Signal(str)                  # 만드는 중인 녹화 id
    notify = Signal(str, str)                   # 제목, 내용 (작업 표시줄 알림)
    _posted = Signal(object)                    # 다른 스레드 → 화면 스레드

    def __init__(self, settings: Settings, server: BridgeServer, store: Store, parent=None):
        super().__init__(parent)
        self.settings, self.server, self.store = settings, server, store
        self.take: Take | None = None
        self.method: Method | None = None
        self.method_error = ""
        self.jobs: dict[str, dict] = {}         # id → {"p", "state", "error", "folder"}
        self._queue: list[tuple[Play, Layout, Edit | None]] = []
        self._job: Job | None = None
        self._finding = False
        self.busy: set[str] = set()             # 편집 창이 열어 둔 녹화 폴더
        self.log_lines: list[str] = []
        self._posted.connect(lambda fn: fn())
        server.message.connect(self._on_message)
        server.online.connect(self._on_online)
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

    def _thread(self, work, done) -> None:
        """work 를 다른 스레드에서 하고 결과(또는 오류)를 화면 스레드의 done 에 넘긴다."""
        def run():
            try:
                res, err = work(), None
            except Exception as e:  # noqa: BLE001
                res, err = None, e
                self.log("".join(traceback.format_exception(e))[-1500:])
            try:
                self._posted.emit(lambda: done(res, err))
            except RuntimeError:            # 그새 프로그램을 껐다
                pass
        threading.Thread(target=run, daemon=True).start()

    def apply_config(self) -> None:
        self.server.set_config(dp=self.settings.show_dp, texts=link.texts())

    @property
    def recording(self) -> bool:
        return self.take is not None and self.take.state == "rec" and self.take.recorder is not None

    @property
    def seconds(self) -> float:
        return time.perf_counter() - self.take.recorder.began if self.recording else 0.0

    def status(self) -> tuple[str, str]:
        """(종류, 창에 보일 글)."""
        if not self.server.connected:
            return "off", tr("ENSO 를 켜면 자동으로 연결돼요")
        if self.recording:
            s = int(self.seconds)
            return "rec", tr("녹화 중 {t}", t=f"{s // 60}:{s % 60:02d}")
        if self._finding:
            return "wait", tr("이 PC 에 맞는 녹화 방법을 찾는 중이에요")
        if self.method is None and self.method_error:
            return "error", tr(self.method_error)
        if self.take is not None and self.take.state == "saving":
            return "wait", tr("녹화를 저장하는 중이에요")
        return "on", tr("ENSO 연결됨. 플레이하면 자동으로 녹화해요")

    def _tick(self) -> None:
        if self.recording:
            self.status_changed.emit()

    # ------------------------------------------------------------ 녹화 방법 찾기
    def _target(self, d: dict | None = None) -> Target:
        h = {**self.server.hello, **(d or {})}
        w = h.get("win") or [1920, 1080, 0]
        return Target(int(h.get("hwnd") or 0), int(h.get("pid") or 0), int(w[0]), int(w[1]))

    def find_again(self) -> None:
        """녹화 방법을 처음부터 다시 찾는다 (ENSO 가 꺼져 있으면 다음에 켤 때)."""
        self.settings.encoder = {}
        self.settings.save()
        self.method, self.method_error = None, ""
        if self.server.connected and not self.recording:
            self._find(self._target(), skip_cache=True)

    def _find(self, target: Target, skip_cache: bool = False, then=None) -> None:
        if self._finding:
            return
        known = self.settings.encoder.get("name", "")
        if known and not skip_cache and method_by_name(known):
            self.method = method_by_name(known)
            if then:
                then()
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
            if m and then:
                then()
        screen = self.settings.screen_capture
        self._thread(lambda: find_method(target, known, self.log, screen), done)

    # ------------------------------------------------------------ 게임 소식
    def _on_online(self, on: bool) -> None:
        self.log("ENSO 연결됨" if on else "ENSO 연결 끊김")
        if not on and self.take is not None and self.take.state == "rec":
            if self.take.clear is not None:
                self._save()
            else:
                self._drop()
        self.status_changed.emit()

    def _on_message(self, d: dict) -> None:
        fn = getattr(self, "_on_" + str(d.get("e")), None)
        if fn is not None:
            fn(d)

    @staticmethod
    def _u(d: dict) -> float:
        return float(d.get("u", 0)) / 1e6

    def _on_hello(self, d: dict) -> None:
        self.log(f"게임 {d.get('game')} pid={d.get('pid')} 창={d.get('win')}")
        exe = d.get("exe") or ""
        if exe and os.path.isfile(exe) and os.path.dirname(exe) != self.settings.game_dir:
            self.settings.game_dir = os.path.dirname(exe)
            self.settings.save()
        self._find(self._target())

    def _on_start(self, d: dict) -> None:
        self._drop()
        self.take = Take(int(d.get("run", 0)), d.get("chart") or {}, d.get("mods") or {})
        self.take.rate = float(self.take.mods.get("speed") or 1.0)
        if self.store.free_bytes() < MIN_FREE:
            self.take.state, self.take.error = "failed", "저장 공간이 부족해요"
            self.log("저장 공간 부족으로 녹화 안 함")
        elif self.method is not None:
            self._record(d)
        else:                   # 아직 찾는 중이면 찾는 대로 시작
            take = self.take
            self._find(self._target(d), then=lambda: self.take is take and take.recorder is None and self._record(d))
        self.status_changed.emit()

    def _record(self, d: dict) -> None:
        take = self.take
        if take is None or self.method is None:
            return
        take.folder = take.folder or self.store.new_folder()
        take.recorder = Recorder(self._target(d), take.folder, self.method)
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
        self._find(self._target(d), skip_cache=True,
                   then=lambda: self.take is take and take.state == "rec" and self._record(d))

    def _on_song(self, d: dict) -> None:
        if self.take is not None and self.take.state == "rec" and self.take.clear is None:
            self.take.song.append((self._u(d), float(d.get("pos", 0))))
            self.take.rate = float(d.get("rate") or self.take.rate)
            self.take.back = d.get("back") or self.take.back

    def _on_hit(self, d: dict) -> None:
        if self.take is not None and self.take.state == "rec":
            c = [int(x) for x in (d.get("c") or [0] * 5)]
            self.take.hits.append((self._u(d), c, int(d.get("combo", 0)), int(d.get("max", 0)),
                                   float(d.get("acc", 0)), int(d.get("dp", 0))))

    def _on_pause(self, d: dict) -> None:
        if self.take is not None:
            self.take.pauses.append([self._u(d), None])

    def _on_resume(self, d: dict) -> None:
        if self.take is not None and self.take.pauses and self.take.pauses[-1][1] is None:
            self.take.pauses[-1][1] = self._u(d)

    def _on_end(self, d: dict) -> None:
        self.log(f"판 끝 ({d.get('why')}) → 녹화 지움")
        self._drop()
        self.status_changed.emit()

    def _on_clear(self, d: dict) -> None:
        take = self.take
        if take is None:
            return
        take.clear = self._u(d)
        take.result = {k: d.get(k) for k in ("c", "acc", "score", "dp", "max")}
        self.log(f"클리어: DP {d.get('dp')} (실시간 마지막 {d.get('live')})")
        if take.state == "failed":
            self._tell_game("fail", take.error or "녹화하지 못했어요")
            return
        QTimer.singleShot(int(RESULT_SECONDS * 1000) + 60, lambda: self.take is take and self._save())

    def _on_leave(self, d: dict) -> None:
        if self.take is not None and self.take.clear is not None:
            self._save()

    def _on_make(self, d: dict) -> None:
        take = self.take
        if take is None or take.clear is None:
            return
        if take.state == "saved" and take.play is not None:
            self.make(take.play)
        elif take.state == "failed":
            self._tell_game("fail", take.error or "녹화하지 못했어요")
        else:
            take.want_make = True
            self._tell_game("work", "릴스 만드는 중…")

    def _on_open(self, d: dict) -> None:
        play = self.take.play if self.take is not None else None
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
            self._thread(work, lambda r, e: None)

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
        clock = self.server.clock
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
                self.store.prune(self.settings.keep, self._in_use() | {take.folder})
                if take.want_make:
                    self.make(play)
            take.recorder = None
            self.plays_changed.emit()
            self.status_changed.emit()
        self._thread(work, done)

    def _was_silent(self, take: Take) -> None:
        """게임 소리를 못 녹음한 판이라고 알린다 (맵 음원만 들어가서 히트 사운드가 없다)."""
        self.notify.emit("ENSO 소리가 녹음되지 않았어요", "맵 음원만 넣었어요. 히트 사운드가 필요하면 다시 쳐 주세요.")
        if take is self.take and not take.want_make:
            self._tell_game("silent", "릴스로 제작 (히트 사운드 없음)", "make")

    def _was_black(self) -> None:
        """창 녹화가 까맣게 나오는 PC 면 다음 판부터 화면에서 잘라 녹화한다."""
        self.log("화면이 까맣게 녹화됨")
        self.notify.emit("화면이 까맣게 녹화됐어요", "다음 판부터 다른 방법으로 녹화해요. 또 그러면 게임을 창 모드로 바꿔 주세요.")
        if not self.settings.screen_capture:
            self.settings.screen_capture = True
            self.find_again()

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
        if cur and cur["state"] in ("wait", "work"):
            return
        self.jobs[play.id] = {"p": 0.0, "state": "wait", "error": "", "folder": ""}
        self._queue.append((play, layout or Layout.from_dict(self.settings.layout), edit))
        self._make_state(play)
        self._next()

    def cancel_make(self, play_id: str) -> None:
        self._queue = [q for q in self._queue if q[0].id != play_id]
        if self._job is not None and self._job.play.id == play_id:
            self._job.cancel()
        elif play_id in self.jobs:
            self.jobs.pop(play_id)
            self.make_changed.emit(play_id)

    def _next(self) -> None:
        if self._job is not None or not self._queue:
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
                    play.save()
                self.log(f"릴스 완성 {made.seconds:.0f}초짜리, {time.perf_counter() - began:.0f}초 걸림: {made.folder}")
                if made.note:
                    self.log(made.note)
                if self.settings.open_folder:
                    open_path(made.folder)
                self.plays_changed.emit()
            self._make_state(play)
            self._next()
        self._thread(job.run, done)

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
        elif st["state"] == "done":
            self._tell_game("done", "릴스 완성 · 폴더 열기", "open")
        elif st["state"] == "fail":
            self._tell_game("fail", "만들지 못했어요 · 다시 하기", "make")
        else:
            self._tell_game("work", "릴스 만드는 중… {n}%", n=int(st["p"] * 100))

    def _tell_game(self, state: str, text: str, action: str = "", **kw) -> None:
        self.server.send({"e": "make", "state": state, "text": tr(text, **kw), "action": action})

    # ------------------------------------------------------------ 끝내기
    def shutdown(self) -> None:
        if self._job is not None:
            self._job.cancel()
        take, self.take = self.take, None
        if take is not None and take.recorder is not None and take.state == "rec":
            take.recorder.cancel()
            self.store.delete(take.folder)


def open_path(path: str) -> None:
    import subprocess
    import sys
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606
    elif shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
