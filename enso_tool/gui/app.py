"""메인 창: 탭 4개."""
from __future__ import annotations

import os
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .. import __version__, media
from ..chart import DIFF_KEYS, sanitize_difficulty_filename
from ..insert import NEW, SKIP, Row, apply as insert_apply, audio_matches, default_rows, preview as insert_preview
from ..level import Level, MediaFile
from ..osu import OPTIONS as OSU_OPTIONS, find_file, load_osu_source
from ..settings import Settings
from .common import PAD, Task, ask_open, open_folder, setup_style
from .level_form import DIFF_LABELS, LevelForm, add_video
from .auto_tab import AutoTab
from .rate_tab import RateTab
from .shapes_tab import ShapesTab

OSU_TYPES = [("osu! 비트맵", "*.olz *.osz *.osu")]
ENSZ_TYPES = [("ENSO 레벨", "*.ensz")]


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"ENSO 레벨 도구 {__version__}")
        self.geometry("1060x880")
        self.minsize(860, 620)
        setup_style(self)
        self.settings = Settings.load()
        OSU_OPTIONS["slider_ends"] = bool(self.settings.osu_slider_ends)
        OSU_OPTIONS["small_slider"] = float(self.settings.small_slider_ratio or 0)
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=PAD, pady=PAD)
        self.nb = nb
        self.tab_new = NewLevelTab(nb, self)
        self.tab_edit = EditLevelTab(nb, self)
        self.tab_oneshot = OneShotTab(nb, self)
        self.tab_insert = InsertTab(nb, self)
        self.tab_shapes = ShapesTab(nb, self)
        self.tab_rate = RateTab(nb, self)
        self.tab_auto = AutoTab(nb, self)
        self.tab_settings = SettingsTab(nb, self)
        nb.add(self.tab_new, text=" 1. 새 레벨 ")
        nb.add(self.tab_edit, text=" 2. 레벨 수정 ")
        nb.add(self.tab_oneshot, text=" 3. 한 번에 만들기 ")
        nb.add(self.tab_insert, text=" 4. 채보 넣기 ")
        nb.add(self.tab_shapes, text=" 5. 도형 ")
        nb.add(self.tab_rate, text=" 6. 배속 ")
        nb.add(self.tab_auto, text=" 7. 자동 도형 ")
        nb.add(self.tab_settings, text=" 8. 설정 ")
        if self.settings.first_run:
            nb.select(self.tab_settings)
            self.after(300, lambda: messagebox.showinfo(
                "처음 실행", "저장 위치와 내 제작자 이름을 먼저 확인하고 '설정 저장'을 눌러 주세요.", parent=self))

    def sync_game_shapes(self) -> None:
        """게임 커스텀 도형 = 5번 탭 내 도형 (바뀐 게 있을 때만 씀)."""
        try:
            self.tab_shapes.sync_game()
        except Exception:  # noqa: BLE001  (게임 파일 문제로 다른 작업을 막지 않게)
            pass

    def export(self, level: Level, parent) -> None:
        if not self.settings.save_dir:
            messagebox.showerror("저장 위치", "설정 탭에서 저장 위치를 정해 주세요.", parent=parent)
            return

        def work(task):
            os.makedirs(self.settings.save_dir, exist_ok=True)
            return level.export_folder(self.settings.save_dir)

        def done(path):
            msg = f"저장했어요:\n{path}\n\n.ensz는 ENSO 레벨 에디터에서, .olz는 osu!에서 열면 돼요."
            if any(c.solo_count for c in level.diffs.values()):
                msg += "\n\n도형이 없는 타이밍이 있어서, 게임에서 플레이하려면 ENSO 레벨 에디터에서 도형을 지정해 내보내야 해요."
            messagebox.showinfo("출력 완료", msg, parent=parent)
            if self.settings.open_folder:
                open_folder(path)
        Task(parent, "출력하는 중", work, done)


def _read(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def _scrollable(parent):
    canvas = tk.Canvas(parent, highlightthickness=0)
    sb = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
    inner = ttk.Frame(canvas)
    inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    win = canvas.create_window((0, 0), window=inner, anchor="nw")
    canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
    canvas.configure(yscrollcommand=sb.set)
    canvas.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")

    def wheel(e):
        canvas.yview_scroll(int(-e.delta / 120) if e.delta else (1 if e.num == 5 else -1), "units")
    canvas.bind_all("<MouseWheel>", wheel)
    return inner


# ====================================================================== 탭 1
class NewLevelTab(ttk.Frame):
    def __init__(self, nb, app: App):
        super().__init__(nb)
        self.app = app
        top = ttk.Frame(self, padding=PAD)
        top.pack(fill="x")
        ttk.Label(top, text="무엇으로 시작할까요?", style="Title.TLabel").pack(anchor="w")
        bf = ttk.Frame(top)
        bf.pack(anchor="w", pady=6)
        ttk.Button(bf, text="osu! 비트맵 (.olz / .osz)", command=self.from_osu).pack(side="left", padx=(0, 6))
        ttk.Button(bf, text="mp4 영상", command=self.from_mp4).pack(side="left", padx=6)
        ttk.Button(bf, text="음원 파일", command=self.from_audio).pack(side="left", padx=6)
        self.src_label = ttk.Label(top, text="", style="Hint.TLabel")
        self.src_label.pack(anchor="w")
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.form = LevelForm(_scrollable(body), app, allow_audio_change=True)
        self.form.pack(fill="both", expand=True)
        self.form_visible = False
        bottom = ttk.Frame(self, padding=PAD)
        bottom.pack(fill="x")
        self.out_btn = ttk.Button(bottom, text="출력", style="Accent.TButton", command=self.output, state="disabled")
        self.out_btn.pack(side="right")
        ttk.Label(bottom, text="출력하면 저장 위치에 '제목_날짜_시간' 폴더가 생기고 .ensz, .olz, 음원이 들어가요.",
                  style="Hint.TLabel").pack(side="left")

    def _show(self, level: Level, src: str):
        self.form.load(level)
        self.src_label.configure(text=src)
        self.out_btn.configure(state="normal")

    def from_osu(self):
        p = ask_open(self, "osu! 비트맵 선택", OSU_TYPES)
        if not p:
            return
        try:
            maps, files = load_osu_source(p)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("읽기 실패", str(e), parent=self)
            return
        if not files:
            messagebox.showerror("읽기 실패", "음원과 사진이 필요해서 .osu 하나가 아닌 .olz/.osz 파일을 골라 주세요.", parent=self)
            return
        dlg = DiffPicker(self, maps)
        self.wait_window(dlg)
        if dlg.result is None:
            return
        selected = dlg.result

        def work(task):
            ref = (selected[0][0] if selected else maps[0])
            ak = find_file(files, ref.audio_filename)
            dur = media.audio_duration_ms_bytes(MediaFile(ref.audio_filename, files[ak])) if ak else 0
            return Level.from_osu(selected, files, mapper=self.app.settings.mapper, all_maps=maps,
                                  default_values=self.app.settings.diff_values, audio_duration_ms=dur,
                                  flicks_per_sec=self.app.settings.spinner_flicks_per_sec)

        def done(level: Level):
            if level.bg and "colors" in level.needs_check:
                from ..colors import suggest_colors
                level.colors = suggest_colors(level.bg.data)
            self._show(level, f"시작 파일: {os.path.basename(p)}")
            vid = (selected[0][0] if selected else maps[0]).video
            if vid:
                vk = find_file(files, vid[0])
                if vk and messagebox.askyesno("영상", f"비트맵에 영상({vid[0]})이 있어요. {self.app.settings.video_format}로 바꿔서 넣을까요?", parent=self):
                    tmp = os.path.join(tempfile.mkdtemp(), os.path.basename(vk))
                    with open(tmp, "wb") as f:
                        f.write(files[vk])
                    add_video(self, level, tmp, self.app.settings, on_done=self.form._video_added, osu_offset_ms=vid[1])
        Task(self, "비트맵 읽는 중", work, done)

    def from_mp4(self):
        p = ask_open(self, "mp4 영상 선택", [("영상", "*.mp4 *.mov *.mkv *.webm *.avi")])
        if not p:
            return
        st = self.app.settings
        title = os.path.splitext(os.path.basename(p))[0]

        def work(task):
            pr = media.probe(p)
            if not pr.has_audio:
                raise RuntimeError("이 영상에는 소리가 없어요. 음원 파일로 시작해 주세요.")
            with tempfile.TemporaryDirectory() as d:
                task.progress(None, "소리를 mp3로 뽑는 중…")
                mp3 = os.path.join(d, "audio.mp3")
                media.extract_mp3(p, mp3)
                audio = MediaFile(sanitize_audio_name(title) + ".mp3", _read(mp3))
                video = None
                if pr.has_video:
                    ext = media.video_ext(st.video_format)
                    out = os.path.join(d, "video" + ext)
                    media.convert_video(p, out, fmt=st.video_format, max_height=st.max_height, max_fps=st.max_fps,
                                        progress=lambda f: task.progress(f, f"영상 변환 {f * 100:.0f}%"))
                    video = MediaFile(sanitize_audio_name(title) + ext, _read(out))
            return Level.from_audio(audio, title=title, mapper=st.mapper, default_values=st.diff_values,
                                    video=video, audio_duration_ms=pr.duration_ms)
        Task(self, "mp4 처리 중", work, lambda lv: self._show(lv, f"시작 파일: {os.path.basename(p)} (소리 → mp3, 화면 → {st.video_format})"),
             determinate=True)

    def from_audio(self):
        p = ask_open(self, "음원 선택", [("음원", "*.mp3 *.ogg *.wav *.opus")])
        if not p:
            return
        st = self.app.settings
        audio = MediaFile(os.path.basename(p), _read(p))
        lv = Level.from_audio(audio, title=os.path.splitext(os.path.basename(p))[0], mapper=st.mapper,
                              default_values=st.diff_values, audio_duration_ms=media.audio_duration_ms(p))
        self._show(lv, f"시작 파일: {os.path.basename(p)}")

    def output(self):
        if self.form.collect():
            self.app.export(self.form.level, self)


def sanitize_audio_name(s: str) -> str:
    out = "".join("_" if c in '\\/:*?"<>|' else c for c in s).strip()
    return out[:60] or "audio"


class DiffPicker(tk.Toplevel):
    """osu! 비트맵에서 ENSO로 가져올 난이도 고르기 + 이름 정하기."""

    def __init__(self, parent, maps, long_mode: bool = False):
        super().__init__(parent)
        self.title("가져올 난이도 고르기")
        self.transient(parent.winfo_toplevel())
        self.result = None
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="ENSO로 가져올 난이도만 체크하고 이름을 정해 주세요.", style="Title.TLabel").grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Label(f, text="체크한 난이도의 노트(mania는 1번 칸, 스탠다드/태고는 서클·슬라이더 시작)가 도형 없는 타이밍으로 들어가요. 하나도 안 고르면 빈 난이도가 하나 생겨요.",
                  style="Hint.TLabel").grid(row=1, column=0, columnspan=4, sticky="w", pady=(0, 8))
        for c, t in enumerate(("가져오기", "osu! 난이도", "타이밍 노트", "ENSO 난이도 이름")):
            ttk.Label(f, text=t).grid(row=2, column=c, sticky="w", padx=4)
        self.rows = []
        for i, m in enumerate(maps):
            v = tk.BooleanVar(value=False)
            n = tk.StringVar(value=sanitize_difficulty_filename(m.version))
            ttk.Checkbutton(f, variable=v).grid(row=3 + i, column=0)
            mode = "" if m.mode == 3 else f"  ({m.mode_name})"
            ttk.Label(f, text=f"{m.version}{mode}  [{m.metadata.get('Creator', '')}]").grid(row=3 + i, column=1, sticky="w", padx=4)
            if long_mode and m.mode != 3:
                circ, sl, merged = m.std_objects()
                txt = f"{len(circ) + sum(len(x) for x in sl)} (롱노트 {len(sl)}개)"
            else:
                times, merged = m.timing_info(OSU_OPTIONS["slider_ends"])
                txt = str(len(times))
            ttk.Label(f, text=txt + (f" (겹친 {merged}개 합침)" if merged else "")).grid(
                row=3 + i, column=2, padx=4)
            ttk.Entry(f, textvariable=n, width=22).grid(row=3 + i, column=3, padx=4, pady=2)
            self.rows.append((m, v, n))
        bf = ttk.Frame(f)
        bf.grid(row=4 + len(maps), column=0, columnspan=4, sticky="e", pady=(10, 0))
        ttk.Button(bf, text="취소", command=self.destroy).pack(side="right")
        ttk.Button(bf, text="다음", style="Accent.TButton", command=self.ok).pack(side="right", padx=6)
        self.grab_set()

    def ok(self):
        sel = [(m, sanitize_difficulty_filename(n.get())) for m, v, n in self.rows if v.get()]
        names = [n for _, n in sel]
        if len(set(names)) != len(names):
            messagebox.showerror("이름 중복", "난이도 이름이 겹쳐요. 다르게 정해 주세요.", parent=self)
            return
        self.result = sel
        self.destroy()


# ====================================================================== 탭 3 한 번에 만들기
class OneShotTab(ttk.Frame):
    """osu! 스탠다드 비트맵 → 레벨 정보 확인 → 난이도별 자동 도형 → 출력까지 한 탭에서."""

    def __init__(self, nb, app: App):
        super().__init__(nb)
        self.app = app
        top = ttk.Frame(self, padding=PAD)
        top.pack(fill="x")
        ttk.Label(top, text="osu! 비트맵으로 도형까지 한 번에", style="Title.TLabel").pack(anchor="w")
        ttk.Label(top, text="서클은 노트, 슬라이더는 롱노트(시작·틱·왕복점·끝이 노트, 선을 왔다 갔다)가 돼요. "
                            "① 레벨 정보를 확인하고 ② 도형에서 난이도마다 자동 배치 → 저장 → 출력하세요.",
                  style="Hint.TLabel", wraplength=900).pack(anchor="w")
        r = ttk.Frame(top)
        r.pack(anchor="w", pady=4)
        ttk.Button(r, text="osu! 비트맵 (.olz / .osz)", command=self.open).pack(side="left")
        self.src = ttk.Label(r, text="", style="Hint.TLabel")
        self.src.pack(side="left", padx=8)
        self.sub = ttk.Notebook(self)
        self.sub.pack(fill="both", expand=True, padx=PAD, pady=(0, PAD))
        info = ttk.Frame(self.sub)
        self.form = LevelForm(_scrollable(info), app, allow_audio_change=True)
        self.form.pack(fill="both", expand=True)
        self.auto = AutoTab(self.sub, app, embedded=True, before_output=self.before_output)
        self.sub.add(info, text=" ① 레벨 정보 ")
        self.sub.add(self.auto, text=" ② 도형 ")
        self.sub.bind("<<NotebookTabChanged>>", lambda e: self.auto.sync_from_level())
        self.level: Level | None = None

    def before_output(self) -> bool:
        if not self.form.collect():
            self.sub.select(0)
            return False
        left = [n for n, c in self.level.diffs.items() if c.solo_count and n not in self.auto.saved]
        if left and not messagebox.askokcancel(
                "출력", "도형을 안 넣은 난이도가 있어요: " + ", ".join(left)
                + "\n그 난이도는 게임에서 가져오기가 안 돼요. 그래도 출력할까요?", parent=self):
            return False
        return True

    def open(self):
        if self.level is not None and (self.auto.saved or self.auto.groups) and not messagebox.askyesno(
                "새 비트맵", "지금 만들던 레벨을 버리고 새로 열까요?", parent=self):
            return
        p = ask_open(self, "osu! 비트맵 선택", OSU_TYPES)
        if not p:
            return
        try:
            maps, files = load_osu_source(p)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("읽기 실패", str(e), parent=self)
            return
        if not files:
            messagebox.showerror("읽기 실패", "음원과 사진이 필요해서 .olz/.osz 파일을 골라 주세요.", parent=self)
            return
        self.app.sync_game_shapes()
        dlg = DiffPicker(self, maps, long_mode=True)
        self.wait_window(dlg)
        if not dlg.result:
            return
        selected = dlg.result

        def work(task):
            ref = selected[0][0]
            ak = find_file(files, ref.audio_filename)
            dur = media.audio_duration_ms_bytes(MediaFile(ref.audio_filename, files[ak])) if ak else 0
            return Level.from_osu(selected, files, mapper=self.app.settings.mapper, all_maps=maps,
                                  default_values=self.app.settings.diff_values, audio_duration_ms=dur,
                                  long_notes=True, flicks_per_sec=self.app.settings.spinner_flicks_per_sec)

        def done(level: Level):
            if level.bg and "colors" in level.needs_check:
                from ..colors import suggest_colors
                level.colors = suggest_colors(level.bg.data)
            self.level = level
            self.form.load(level)
            self.auto.load_level(level, os.path.basename(p))
            self.src.configure(text=f"시작 파일: {os.path.basename(p)}")
            self.sub.select(0)
            vid = selected[0][0].video
            if vid:
                vk = find_file(files, vid[0])
                if vk and messagebox.askyesno("영상", f"비트맵에 영상({vid[0]})이 있어요. {self.app.settings.video_format}로 바꿔서 넣을까요?", parent=self):
                    tmp = os.path.join(tempfile.mkdtemp(), os.path.basename(vk))
                    with open(tmp, "wb") as f:
                        f.write(files[vk])
                    add_video(self, level, tmp, self.app.settings, on_done=self.form._video_added, osu_offset_ms=vid[1])
        Task(self, "비트맵 읽는 중", work, done)


# ====================================================================== 탭 2
class EditLevelTab(ttk.Frame):
    def __init__(self, nb, app: App):
        super().__init__(nb)
        self.app = app
        top = ttk.Frame(self, padding=PAD)
        top.pack(fill="x")
        ttk.Label(top, text="기존 레벨 고치기", style="Title.TLabel").pack(anchor="w")
        bf = ttk.Frame(top)
        bf.pack(anchor="w", pady=6)
        ttk.Button(bf, text=".ensz 열기", command=self.open_ensz).pack(side="left")
        self.olz_btn = ttk.Button(bf, text="같은 폴더의 .olz도 열기 (선택)", command=self.open_olz, state="disabled")
        self.olz_btn.pack(side="left", padx=6)
        self.merge_btn = ttk.Button(bf, text="다른 레벨에서 난이도 가져오기…", command=self.merge, state="disabled")
        self.merge_btn.pack(side="left", padx=6)
        self.split_btn = ttk.Button(bf, text="난이도 나누기…", command=self.split, state="disabled")
        self.split_btn.pack(side="left")
        self.aep_btn = ttk.Button(bf, text="aep 넣기 (데드존)…", command=self.add_aep, state="disabled")
        self.aep_btn.pack(side="left", padx=6)
        self.ensz_path = None
        self.src_label = ttk.Label(top, text="채보(타이밍과 도형)는 여기서 바뀌지 않아요. .olz를 같이 열면 osu!의 타이밍 포인트(BPM 변화 등)가 출력 .olz에 유지돼요.",
                                   style="Hint.TLabel", wraplength=900)
        self.src_label.pack(anchor="w")
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.form = LevelForm(_scrollable(body), app, allow_audio_change=True)
        self.form.pack(fill="both", expand=True)
        bottom = ttk.Frame(self, padding=PAD)
        bottom.pack(fill="x")
        self.out_btn = ttk.Button(bottom, text="출력", style="Accent.TButton", command=self.output, state="disabled")
        self.out_btn.pack(side="right")
        self.intro_btn = ttk.Button(bottom, text="소개 글", command=self.show_intro, state="disabled")
        self.intro_btn.pack(side="right", padx=6)

    def show_intro(self):
        if getattr(self.form, "level", None) is None or not self.form.collect():
            return
        from .intro_dialog import IntroDialog
        IntroDialog(self, self.app, self.form.level)

    def open_ensz(self):
        p = ask_open(self, ".ensz 선택", ENSZ_TYPES)
        if not p:
            return
        try:
            lv = Level.from_ensz(_read(p))
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("읽기 실패", str(e), parent=self)
            return
        self.form.load(lv)
        self.ensz_path = p
        self.app.sync_game_shapes()
        self.aep_btn.configure(state="normal")
        self.src_label.configure(text=f"연 파일: {os.path.basename(p)}")
        self.out_btn.configure(state="normal")
        self.olz_btn.configure(state="normal")
        self.intro_btn.configure(state="normal")
        self.merge_btn.configure(state="normal")
        self.split_btn.configure(state="normal")

    def merge(self):
        from .merge_dialog import start_merge

        def merged(added):
            self.form._refresh_diffs()
            self.form.tree.selection_set(added[-1])
            self.form.tree.see(added[-1])
            messagebox.showinfo("가져오기", f"난이도 {len(added)}개를 붙였어요: {', '.join(added)}\n"
                                "게임 목록에서는 별 낮은 순으로 나와요.", parent=self)
        start_merge(self, self.form, merged)

    def add_aep(self):
        from .aep_dialog import start_aep

        def done(res):
            comp, names, n = res
            self.form._refresh_diffs()
            messagebox.showinfo("aep 넣기", f"'{comp}' 데드존 {n}개를 {', '.join(names)}에 넣었어요. 출력하면 저장돼요.",
                                parent=self)
        start_aep(self, self.form, self.ensz_path, done)

    def split(self):
        from .merge_dialog import start_split
        start_split(self, self.form, self.app)

    def open_olz(self):
        p = ask_open(self, ".olz 선택", OSU_TYPES)
        if not p:
            return
        try:
            maps, _ = load_osu_source(p)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("읽기 실패", str(e), parent=self)
            return
        lv = self.form.level
        n = 0
        for m in maps:
            name = sanitize_difficulty_filename(m.version)
            if name in lv.diffs:
                lv.osu_templates[name] = m
                n += 1
        messagebox.showinfo(".olz", f"{n}개 난이도의 osu! 설정을 유지할게요. (채보는 .ensz 기준)", parent=self)

    def output(self):
        if self.form.collect():
            self.app.export(self.form.level, self)


# ====================================================================== 탭 3
class InsertTab(ttk.Frame):
    def __init__(self, nb, app: App):
        super().__init__(nb)
        self.app = app
        self.level: Level | None = None
        self.maps = []
        self.files = {}
        f = ttk.Frame(self, padding=PAD)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="osu!에서 편집한 채보를 레벨에 넣기", style="Title.TLabel").pack(anchor="w")
        pf = ttk.Frame(f)
        pf.pack(fill="x", pady=6)
        ttk.Button(pf, text="1) .ensz 고르기", command=self.pick_ensz).grid(row=0, column=0, sticky="w")
        self.ensz_label = ttk.Label(pf, text="", style="Hint.TLabel")
        self.ensz_label.grid(row=0, column=1, sticky="w", padx=8)
        ttk.Button(pf, text="2) .olz 고르기", command=self.pick_olz).grid(row=1, column=0, sticky="w", pady=4)
        self.olz_label = ttk.Label(pf, text="", style="Hint.TLabel")
        self.olz_label.grid(row=1, column=1, sticky="w", padx=8)
        self.audio_label = ttk.Label(f, text="", style="Warn.TLabel")
        self.audio_label.pack(anchor="w")

        self.grid_frame = ttk.LabelFrame(f, text="난이도 짝짓기", padding=PAD)
        self.grid_frame.pack(fill="x", pady=6)
        ttk.Label(self.grid_frame, text="파일 두 개를 고르면 여기에 osu! 난이도가 한 줄씩 나와요.", style="Hint.TLabel").grid(row=0, column=0)
        self.row_widgets = []

        rf = ttk.LabelFrame(f, text="미리보기", padding=PAD)
        rf.pack(fill="both", expand=True)
        self.report = tk.Text(rf, height=10, wrap="word", relief="flat")
        self.report.pack(fill="both", expand=True)
        self.report.configure(state="disabled")
        bf = ttk.Frame(f)
        bf.pack(fill="x", pady=(6, 0))
        self.out_btn = ttk.Button(bf, text="출력", style="Accent.TButton", command=self.output, state="disabled")
        self.out_btn.pack(side="right")
        self.prev_btn = ttk.Button(bf, text="미리보기", command=self.do_preview, state="disabled")
        self.prev_btn.pack(side="right", padx=6)
        ttk.Label(bf, text="타이밍이 조금만 바뀐 도형은 유지되고, 바뀐 도형만 풀려서 '도형 없는 타이밍'이 돼요.",
                  style="Hint.TLabel").pack(side="left")
        self.ensz_path = self.olz_path = ""

    def pick_ensz(self):
        p = ask_open(self, ".ensz 선택", ENSZ_TYPES)
        if p:
            try:
                self.level = Level.from_ensz(_read(p))
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("읽기 실패", str(e), parent=self)
                return
            self.ensz_path = p
            names = ", ".join(self.level.diffs)
            self.ensz_label.configure(text=f"{os.path.basename(p)}  (난이도: {names})")
            self._rebuild()

    def pick_olz(self):
        p = ask_open(self, ".olz 선택", OSU_TYPES)
        if p:
            try:
                self.maps, self.files = load_osu_source(p)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("읽기 실패", str(e), parent=self)
                return
            self.olz_path = p
            self.olz_label.configure(text=f"{os.path.basename(p)}  (osu! 난이도 {len(self.maps)}개)")
            self._rebuild()

    def _rebuild(self):
        for w in self.grid_frame.winfo_children():
            w.destroy()
        self.row_widgets = []
        if not (self.level and self.maps):
            return
        same = audio_matches(self.level, self.files, self.maps)
        self.audio_label.configure(
            text="" if same in (True, None) else "주의: .olz의 음원이 .ensz의 음원과 달라요. 다른 곡이거나 음원이 바뀐 것 같아요. 타이밍이 어긋날 수 있어요.")
        for c, t in enumerate(("osu! 난이도", "1번 칸 노트", "ENSO 난이도 이름", "넣을 곳", "도형 전부 새로")):
            ttk.Label(self.grid_frame, text=t).grid(row=0, column=c, sticky="w", padx=4)
        options = [f"기존: {n}" for n in self.level.diffs] + ["새 난이도", "넣지 않음"]
        for i, r in enumerate(default_rows(self.level, self.maps)):
            name = tk.StringVar(value=r.name)
            target = tk.StringVar(value=f"기존: {r.target}" if r.target != NEW else "새 난이도")
            fresh = tk.BooleanVar(value=False)
            ttk.Label(self.grid_frame, text=r.osu.version).grid(row=i + 1, column=0, sticky="w", padx=4)
            ttk.Label(self.grid_frame, text=str(len(r.osu.timing_times()))).grid(row=i + 1, column=1, padx=4)
            ttk.Entry(self.grid_frame, textvariable=name, width=20).grid(row=i + 1, column=2, padx=4, pady=2)
            ttk.Combobox(self.grid_frame, textvariable=target, values=options, state="readonly", width=22).grid(row=i + 1, column=3, padx=4)
            ttk.Checkbutton(self.grid_frame, variable=fresh).grid(row=i + 1, column=4)
            self.row_widgets.append((r.osu, name, target, fresh))
        self.prev_btn.configure(state="normal")
        self.out_btn.configure(state="normal")
        self.do_preview()

    def _rows(self) -> list[Row]:
        rows = []
        for osu, name, target, fresh in self.row_widgets:
            t = target.get()
            tgt = SKIP if t == "넣지 않음" else NEW if t == "새 난이도" else t.split(": ", 1)[1]
            rows.append(Row(osu, sanitize_difficulty_filename(name.get()), tgt, fresh.get()))
        return rows

    def do_preview(self):
        rows = self._rows()
        reps = insert_preview(self.level, rows, self.app.settings.tolerance_ms)
        lines = []
        for r in rows:
            if r.target == SKIP:
                lines.append(f"• {r.osu.version}: 넣지 않음")
                continue
            rep = reps[r.name]
            where = "새 난이도" if r.target == NEW else f"기존 '{r.target}'"
            lines.append(f"• {r.osu.version} → {r.name} ({where}): {rep.summary()}")
            if rep.many_changes and not r.fresh:
                lines.append("    많이 바뀌었어요. 남길 수 있는 도형만 남겨요. 전부 새로 하려면 '도형 전부 새로'를 체크하세요.")
        untouched = [n for n in self.level.diffs if n not in {r.target for r in rows}]
        if untouched:
            lines.append(f"• 그대로 두는 ENSO 난이도: {', '.join(untouched)}")
        self.report.configure(state="normal")
        self.report.delete("1.0", "end")
        self.report.insert("1.0", "\n".join(lines))
        self.report.configure(state="disabled")

    def output(self):
        rows = self._rows()
        if all(r.target == SKIP for r in rows):
            messagebox.showinfo("채보 넣기", "넣을 난이도가 없어요.", parent=self)
            return
        try:
            insert_apply(self.level, rows, self.app.settings.tolerance_ms, self.app.settings.diff_values,
                         self.app.settings.spinner_flicks_per_sec)
        except ValueError as e:
            messagebox.showerror("확인해 주세요", str(e), parent=self)
            return
        level = self.level
        self.app.export(level, self)
        # 같은 레벨을 두 번 넣지 않도록 다시 고르게 한다
        self.level = None
        self.ensz_label.configure(text="(출력 후에는 새로 만든 폴더의 .ensz를 다시 골라 주세요)")
        self._rebuild()
        self.prev_btn.configure(state="disabled")
        self.out_btn.configure(state="disabled")


# ====================================================================== 탭 4
class SettingsTab(ttk.Frame):
    def __init__(self, nb, app: App):
        super().__init__(nb)
        self.app = app
        s = app.settings
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        f.columnconfigure(1, weight=1)
        r = 0
        ttk.Label(f, text="저장 위치").grid(row=r, column=0, sticky="w", pady=4)
        self.save_dir = tk.StringVar(value=s.save_dir)
        ttk.Entry(f, textvariable=self.save_dir).grid(row=r, column=1, sticky="we", padx=6)
        ttk.Button(f, text="찾아보기", command=self.browse).grid(row=r, column=2)
        r += 1
        ttk.Label(f, text="내 제작자 이름").grid(row=r, column=0, sticky="w", pady=4)
        self.mapper = tk.StringVar(value=s.mapper)
        ttk.Entry(f, textvariable=self.mapper, width=24).grid(row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Label(f, text="새 난이도 기본 수치").grid(row=r, column=0, sticky="nw", pady=4)
        vf = ttk.Frame(f)
        vf.grid(row=r, column=1, sticky="w", padx=6)
        self.vals = {}
        for k in DIFF_KEYS:
            ttk.Label(vf, text=DIFF_LABELS[k]).pack(side="left")
            v = tk.StringVar(value=str(s.diff_values.get(k, 5.0)))
            ttk.Spinbox(vf, from_=0, to=10, increment=0.5, textvariable=v, width=5).pack(side="left", padx=(2, 10))
            self.vals[k] = v
        r += 1
        ttk.Label(f, text="도형 유지 허용 범위 (ms)").grid(row=r, column=0, sticky="w", pady=4)
        self.tol = tk.StringVar(value=str(s.tolerance_ms))
        ttk.Spinbox(f, from_=5, to=300, increment=5, textvariable=self.tol, width=6).grid(row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Label(f, text="영상 최대 크기").grid(row=r, column=0, sticky="w", pady=4)
        self.maxh = tk.StringVar(value=str(s.max_height))
        ttk.Combobox(f, textvariable=self.maxh, values=["720", "1080", "1440", "2160"], width=6, state="readonly").grid(row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Label(f, text="영상 최대 fps").grid(row=r, column=0, sticky="w", pady=4)
        self.maxfps = tk.StringVar(value=str(s.max_fps))
        ttk.Combobox(f, textvariable=self.maxfps, values=["30", "60", "120"], width=6, state="readonly").grid(row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Label(f, text="영상 형식").grid(row=r, column=0, sticky="w", pady=4)
        self.vfmt = tk.StringVar(value=s.video_format if s.video_format in media.VIDEO_FORMATS else "mp4")
        ttk.Combobox(f, textvariable=self.vfmt, values=list(media.VIDEO_FORMATS), width=6, state="readonly").grid(
            row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Label(f, text="mp4(H.264)는 ENSO 0.7.0부터 돼요. 더 작고 선명해요. 1080p보다 크면 느린 PC에서 끊길 수 있어요.",
                  style="Hint.TLabel").grid(row=r, column=1, sticky="w", padx=6)
        r += 1
        self.open_folder = tk.BooleanVar(value=s.open_folder)
        ttk.Checkbutton(f, text="출력 후 폴더 열기", variable=self.open_folder).grid(row=r, column=1, sticky="w", padx=6, pady=4)
        r += 1
        self.slider_ends = tk.BooleanVar(value=s.osu_slider_ends)
        ttk.Checkbutton(f, text="osu! 스탠다드 맵 (1·4번 탭): 슬라이더 틱·왕복점·끝도 노트로 넣기", variable=self.slider_ends).grid(
            row=r, column=1, sticky="w", padx=6, pady=4)
        r += 1
        ttk.Label(f, text="작은 슬라이더 (원 반지름 ×)").grid(row=r, column=0, sticky="w", pady=4)
        self.small_ratio = tk.StringVar(value=f"{s.small_slider_ratio:g}")
        ttk.Spinbox(f, from_=0, to=3, increment=0.1, textvariable=self.small_ratio, width=6).grid(
            row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Label(f, text="osu! 스탠다드: 길이가 노트 원 반지름 × 이 값 이하인 슬라이더는 왕복이면 앞+끝, 한 번이면 앞만 넣어요. 0 = 끔",
                  style="Hint.TLabel").grid(row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Label(f, text="스피너 → 플리커 (초당 플릭)").grid(row=r, column=0, sticky="w", pady=4)
        self.flick_rate = tk.StringVar(value=f"{s.spinner_flicks_per_sec:g}")
        ttk.Spinbox(f, from_=0.5, to=12, increment=0.5, textvariable=self.flick_rate, width=6).grid(
            row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Button(f, text="설정 저장", style="Accent.TButton", command=self.save).grid(row=r, column=1, sticky="w", padx=6, pady=12)

    def browse(self):
        d = filedialog.askdirectory(parent=self, initialdir=self.save_dir.get() or None)
        if d:
            self.save_dir.set(d)

    def save(self):
        s = self.app.settings
        try:
            vals = {k: float(v.get()) for k, v in self.vals.items()}
            tol = int(self.tol.get())
            flick_rate = float(self.flick_rate.get())
            small_ratio = float(self.small_ratio.get())
        except ValueError:
            messagebox.showerror("입력 오류", "숫자를 확인해 주세요.", parent=self)
            return
        if "enso" in self.mapper.get().lower():
            messagebox.showerror("제작자 이름", "'enso'가 들어간 이름은 게임이 거부해요.", parent=self)
            return
        s.save_dir = self.save_dir.get().strip()
        s.mapper = self.mapper.get().strip()
        s.diff_values = vals
        s.tolerance_ms = tol
        s.spinner_flicks_per_sec = max(0.1, flick_rate)
        s.max_height = int(self.maxh.get())
        s.max_fps = int(self.maxfps.get())
        s.video_format = self.vfmt.get()
        s.open_folder = self.open_folder.get()
        s.osu_slider_ends = self.slider_ends.get()
        OSU_OPTIONS["slider_ends"] = s.osu_slider_ends
        s.small_slider_ratio = min(3.0, max(0.0, small_ratio))
        OSU_OPTIONS["small_slider"] = s.small_slider_ratio
        s.first_run = False
        try:
            s.save()
        except OSError as e:
            messagebox.showerror("저장 실패", str(e), parent=self)
            return
        messagebox.showinfo("설정", "저장했어요.", parent=self)


def main():
    from .common import set_dpi_aware
    set_dpi_aware()
    App().mainloop()
