"""레벨 정보 확인/수정 화면 (탭 1, 탭 2 공용)."""
from __future__ import annotations

import os
import tempfile
import tkinter as tk
from tkinter import colorchooser, messagebox, simpledialog, ttk

from .. import media
from ..chart import DIFF_KEYS, fmt_number, format_overall, godot_capitalize
from ..colors import suggest_colors
from ..level import AUDIO_EXT, IMAGE_EXT, MAX_COLORS, Level, MediaFile
from .common import PAD, YELLOW, LabeledEntry, Task, ask_open

DIFF_LABELS = {
    "health_gain": "체력 회복",
    "health_drain": "체력 감소",
    "shape_accuracy": "도형 정확도",
    "time_accuracy": "타이밍 정확도",
}


class LevelForm(ttk.Frame):
    def __init__(self, parent, app, *, allow_audio_change: bool):
        super().__init__(parent)
        self.app = app
        self.level: Level | None = None
        self.allow_audio_change = allow_audio_change
        self.columnconfigure(0, weight=1)

        info = ttk.LabelFrame(self, text="공통 정보", padding=PAD)
        info.grid(row=0, column=0, sticky="nwe", padx=PAD, pady=PAD)
        info.columnconfigure(1, weight=1)
        self.f_name = LabeledEntry(info, 0, "제목")
        self.f_source = LabeledEntry(info, 1, "출처 (원곡자)")
        self.f_mapper = LabeledEntry(info, 2, "제작자", hint="'enso'가 들어가면 안 돼요")
        self.f_preview = LabeledEntry(info, 3, "미리듣기 시작 (ms)", width=12)
        self.f_bpm = LabeledEntry(info, 4, "BPM", width=12)
        self.f_beat0 = LabeledEntry(info, 5, "beat0 (ms)", width=12, hint="첫 박자 위치")
        self.f_end = LabeledEntry(info, 6, "곡 끝 (ms)", width=12, hint="이 시간에 레벨이 끝나요. 비우거나 0 = 곡 끝까지")

        ttk.Label(info, text="도형 색").grid(row=7, column=0, sticky="w", padx=PAD, pady=3)
        cf = ttk.Frame(info)
        cf.grid(row=7, column=1, columnspan=2, sticky="w", padx=PAD)
        self.color_row = ttk.Frame(cf)
        self.color_row.pack(side="left")
        self.color_btns = []
        ttk.Button(cf, text="+ 색 추가", command=self._add_color).pack(side="left", padx=(0, 2))
        ttk.Button(cf, text="− 마지막 색 빼기", command=self._remove_color).pack(side="left", padx=(0, 6))
        ttk.Button(cf, text="배경에서 추천", command=self._suggest_colors).pack(side="left")
        self.color_hint = ttk.Label(cf, text="", style="Warn.TLabel")
        self.color_hint.pack(side="left", padx=8)
        ttk.Label(info, text="도형마다 이 색이 차례로 돌아가며 칠해져요 (1개~12개).", style="Hint.TLabel").grid(
            row=8, column=1, columnspan=2, sticky="w", padx=PAD)

        mf = ttk.LabelFrame(self, text="파일", padding=PAD)
        mf.grid(row=1, column=0, sticky="nwe", padx=PAD, pady=PAD)
        mf.columnconfigure(1, weight=1)
        self.l_audio = self._media_row(mf, 0, "음원", [("바꾸기", self._change_audio)] if allow_audio_change else [])
        self.l_bg = self._media_row(mf, 1, "배경 사진", [("바꾸기", self._change_bg), ("빼기", self._remove_bg)])
        self.l_video = self._media_row(mf, 2, "영상", [("넣기 / 바꾸기", self._change_video), ("빼기", self._remove_video)])
        self.video_note = ttk.Label(mf, text="", style="Hint.TLabel")
        self.video_note.grid(row=3, column=1, columnspan=3, sticky="w", padx=PAD)

        df = ttk.LabelFrame(self, text="난이도", padding=PAD)
        df.grid(row=2, column=0, sticky="nsew", padx=PAD, pady=PAD)
        df.columnconfigure(0, weight=1)
        cols = ("game", "stars", "notes", "shapes", "solo") + tuple(DIFF_KEYS)
        self.tree = ttk.Treeview(df, columns=cols, height=5, selectmode="browse")
        self.tree.heading("#0", text="이름")
        self.tree.column("#0", width=140)
        self.tree.heading("game", text="게임에 보이는 이름")
        self.tree.column("game", width=140)
        self.tree.heading("stars", text="난이도 ★")
        self.tree.column("stars", width=70, anchor="center")
        for c, t in (("notes", "타이밍"), ("shapes", "도형"), ("solo", "도형 없음")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=70, anchor="center")
        for k in DIFF_KEYS:
            self.tree.heading(k, text=DIFF_LABELS[k])
            self.tree.column(k, width=90, anchor="center")
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._load_diff_editor())
        mv = ttk.Frame(df)
        mv.grid(row=0, column=1, sticky="ns", padx=(6, 0))
        ttk.Button(mv, text="▲ 위로", command=lambda: self._move_diff(-1)).pack(fill="x")
        ttk.Button(mv, text="▼ 아래로", command=lambda: self._move_diff(+1)).pack(fill="x", pady=(4, 0))

        ed = ttk.Frame(df)
        ed.grid(row=1, column=0, sticky="we", pady=(6, 0))
        ttk.Label(ed, text="이름").pack(side="left")
        self.d_name = tk.StringVar()
        ttk.Entry(ed, textvariable=self.d_name, width=16).pack(side="left", padx=(4, 10))
        self.d_vals = {}
        for k in DIFF_KEYS:
            ttk.Label(ed, text=DIFF_LABELS[k]).pack(side="left")
            v = tk.StringVar()
            ttk.Spinbox(ed, from_=0, to=10, increment=0.5, textvariable=v, width=5).pack(side="left", padx=(2, 8))
            self.d_vals[k] = v
        ttk.Button(ed, text="적용", command=self._apply_diff).pack(side="left", padx=4)
        ttk.Button(ed, text="삭제", command=self._delete_diff).pack(side="left")
        self.diff_hint = ttk.Label(df, text="", style="Warn.TLabel")
        self.diff_hint.grid(row=2, column=0, sticky="w")
        ttk.Label(df, text="수치는 0~10이에요. 전체 난이도(★)는 저장할 때 ENSO와 같은 방식으로 자동 계산돼요. "
                           "게임 목록에도 위 순서대로 나와요.",
                  style="Hint.TLabel").grid(row=3, column=0, sticky="w")
        self.order_hint = ttk.Label(df, text="", style="Warn.TLabel")
        self.order_hint.grid(row=4, column=0, sticky="w")

    # ------------------------------------------------------------------ 표시
    def _media_row(self, parent, row, label, buttons):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=PAD, pady=3)
        lab = ttk.Label(parent, text="없음")
        lab.grid(row=row, column=1, sticky="w", padx=PAD)
        bf = ttk.Frame(parent)
        bf.grid(row=row, column=2, sticky="e")
        for text, cmd in buttons:
            ttk.Button(bf, text=text, command=cmd).pack(side="left", padx=2)
        return lab

    def load(self, level: Level) -> None:
        self.level = level
        self.f_name.set(level.name)
        self.f_source.set(level.source)
        self.f_mapper.set(level.mapper)
        self.f_preview.set(level.preview_start)
        self.f_bpm.set(fmt_number(round(level.bpm, 3)))
        self.f_beat0.set(level.beat0)
        self.f_end.set(level.extra_meta.get("end_song_position", ""))
        nc = level.needs_check
        self.f_source.mark("source" in nc)
        self.f_mapper.mark("mapper" in nc or "enso" in level.mapper.lower())
        self.f_preview.mark("preview_start" in nc)
        self.f_bpm.mark("bpm" in nc)
        self.f_beat0.mark("bpm" in nc)
        self.color_hint.configure(text="확인해 주세요 (osu!에는 없는 항목)" if "colors" in nc else "")
        self.diff_hint.configure(text="난이도 수치를 확인해 주세요 (osu!에는 없는 항목)" if "diff_values" in nc else "")
        self._refresh_colors()
        self._refresh_media()
        self._refresh_diffs()

    def _refresh_colors(self):
        for b in self.color_btns:
            b.destroy()
        self.color_btns = []
        for i, c in enumerate(self.level.colors):
            b = tk.Button(self.color_row, width=9, relief="solid", bd=1, text=c, bg=c, activebackground=c,
                          command=lambda i=i: self._pick_color(i))
            b.pack(side="left", padx=(0, 4))
            self.color_btns.append(b)

    def _refresh_media(self):
        lv = self.level

        def desc(mf, check_key):
            if not mf:
                return "없음" + ("  (확인해 주세요)" if check_key in lv.needs_check else "")
            return f"{mf.name}  ({len(mf.data) / 1048576:.1f}MB)"
        self.l_audio.configure(text=desc(lv.audio, "audio"))
        self.l_bg.configure(text=desc(lv.bg, "bg"), background=YELLOW if (not lv.bg and "bg" in lv.needs_check) else "")
        self.l_video.configure(text=desc(lv.video, "video"))

    def _refresh_diffs(self):
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for name, c in self.level.diffs.items():
            vals = (godot_capitalize(name), format_overall(c.overall_difficulty()), len(c.all_times),
                    len(c.real_shapes), c.solo_count) + tuple(c.get(k) or "5" for k in DIFF_KEYS)
            self.tree.insert("", "end", iid=name, text=name, values=vals)
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])
        elif self.level.diffs:
            self.tree.selection_set(next(iter(self.level.diffs)))
        self.order_hint.configure(text=self.level.order_problem())

    def _move_diff(self, delta: int):
        sel = self.tree.selection()
        if not sel or self.level is None:
            return
        self.level.move_diff(sel[0], delta)
        self._refresh_diffs()
        self.tree.selection_set(sel[0])
        self.tree.see(sel[0])

    def _load_diff_editor(self):
        sel = self.tree.selection()
        if not sel:
            return
        c = self.level.diffs[sel[0]]
        self.d_name.set(sel[0])
        for k in DIFF_KEYS:
            self.d_vals[k].set(c.get(k) or "5")

    def _apply_diff(self):
        sel = self.tree.selection()
        if not sel:
            return
        name = sel[0]
        try:
            vals = {k: float(self.d_vals[k].get()) for k in DIFF_KEYS}
        except ValueError:
            messagebox.showerror("입력 오류", "수치는 숫자로 적어 주세요.", parent=self)
            return
        if any(not 0 <= v <= 10 for v in vals.values()):
            messagebox.showerror("입력 오류", "수치는 0~10 사이여야 해요.", parent=self)
            return
        try:
            name = self.level.rename_diff(name, self.d_name.get())
        except ValueError as e:
            messagebox.showerror("이름 오류", str(e), parent=self)
            return
        for k, v in vals.items():
            self.level.diffs[name].set(k, fmt_number(v))
        self.level.needs_check.discard("diff_values")
        self.diff_hint.configure(text="")
        self._refresh_diffs()
        self.tree.selection_set(name)

    def _delete_diff(self):
        sel = self.tree.selection()
        if not sel:
            return
        if len(self.level.diffs) <= 1:
            messagebox.showinfo("삭제", "난이도는 하나 이상 있어야 해요.", parent=self)
            return
        if messagebox.askyesno("삭제", f"'{sel[0]}' 난이도를 이 레벨에서 뺄까요?\n원본 파일은 그대로 남아요.", parent=self):
            del self.level.diffs[sel[0]]
            self.level.osu_templates.pop(sel[0], None)
            self._refresh_diffs()

    # ------------------------------------------------------------------ 색
    def _pick_color(self, i):
        c = colorchooser.askcolor(self.level.colors[i], parent=self)[1]
        if c:
            self.level.colors[i] = c.upper()
            self.level.needs_check.discard("colors")
            self.color_hint.configure(text="")
            self._refresh_colors()

    def _add_color(self):
        if len(self.level.colors) >= MAX_COLORS:
            messagebox.showinfo("색 추가", f"색은 {MAX_COLORS}개까지예요.", parent=self)
            return
        c = colorchooser.askcolor(self.level.colors[-1] if self.level.colors else "#FFFFFF", parent=self)[1]
        if c:
            self.level.colors.append(c.upper())
            self.level.needs_check.discard("colors")
            self.color_hint.configure(text="")
            self._refresh_colors()

    def _remove_color(self):
        if len(self.level.colors) <= 1:
            messagebox.showinfo("색 빼기", "색은 하나 이상 있어야 해요.", parent=self)
            return
        self.level.colors.pop()
        self._refresh_colors()

    def _suggest_colors(self):
        if not self.level.bg:
            messagebox.showinfo("색 추천", "배경 사진이 없어요.", parent=self)
            return
        self.level.colors = suggest_colors(self.level.bg.data, max(1, len(self.level.colors)))
        self._refresh_colors()

    # ------------------------------------------------------------------ 파일
    def _change_audio(self):
        if not messagebox.askyesno("음원 바꾸기", "음원을 바꾸면 지금 채보의 타이밍과 영상이 어긋날 수 있어요.\n계속할까요?", parent=self):
            return
        p = ask_open(self, "음원 선택", [("음원", "*.mp3 *.ogg *.wav *.opus")])
        if p:
            with open(p, "rb") as f:
                self.level.audio = MediaFile(os.path.basename(p), f.read())
            self._refresh_media()

    def _change_bg(self):
        p = ask_open(self, "배경 사진 선택", [("이미지", "*.png *.jpg *.jpeg *.webp")])
        if p:
            with open(p, "rb") as f:
                self.level.bg = MediaFile(os.path.basename(p), f.read())
            self.level.needs_check.discard("bg")
            self._refresh_media()

    def _remove_bg(self):
        self.level.bg = None
        self._refresh_media()

    def _remove_video(self):
        self.level.video = None
        self.video_note.configure(text="")
        self._refresh_media()

    def _change_video(self):
        if not self.level.audio:
            messagebox.showinfo("영상", "먼저 음원이 있어야 해요.", parent=self)
            return
        p = ask_open(self, "영상 선택", [("영상", "*.mp4 *.mov *.mkv *.webm *.avi *.ogv"), ("모든 파일", "*.*")])
        if p:
            add_video(self, self.level, p, self.app.settings, on_done=self._video_added)

    def _video_added(self, note: str):
        self.video_note.configure(text=note)
        self._refresh_media()

    # ------------------------------------------------------------------ 저장 전
    def collect(self) -> bool:
        """화면 값을 레벨에 반영. 문제가 있으면 False."""
        lv = self.level
        try:
            preview = int(float(self.f_preview.get() or 0))
            bpm = float(self.f_bpm.get())
            beat0 = int(float(self.f_beat0.get() or 0))
            end = int(float(self.f_end.get() or 0))
        except ValueError:
            messagebox.showerror("입력 오류", "미리듣기, BPM, beat0, 곡 끝은 숫자로 적어 주세요.", parent=self)
            return False
        if end > 0:
            lv.extra_meta["end_song_position"] = str(end)
        else:
            lv.extra_meta.pop("end_song_position", None)
        lv.name, lv.source, lv.mapper = self.f_name.get(), self.f_source.get(), self.f_mapper.get()
        lv.preview_start, lv.bpm, lv.beat0 = preview, bpm, beat0
        probs = lv.problems()
        if probs:
            messagebox.showerror("확인해 주세요", "\n".join(probs), parent=self)
            return False
        return True


def add_video(parent, level: Level, path: str, settings, on_done, osu_offset_ms: int | None = None) -> None:
    """영상을 검사·변환해서 level.video 에 넣는다."""
    name = os.path.splitext(os.path.basename(path))[0] + ".ogv"
    if path.lower().endswith(".ogv") and osu_offset_ms is None:
        with open(path, "rb") as f:
            level.video = MediaFile(name, f.read())
        on_done("ogv 파일이라 그대로 넣었어요. (싱크 검사는 mp4를 넣을 때만 해요)")
        return

    def check(task: Task):
        pr = media.probe(path)
        if not pr.has_video:
            raise RuntimeError("영상 트랙이 없는 파일이에요.")
        sync = None
        if osu_offset_ms is None and pr.has_audio:
            task.progress(None, "레벨 음원과 소리를 비교하는 중…")
            with tempfile.TemporaryDirectory() as d:
                ap = os.path.join(d, "level" + os.path.splitext(level.audio.name)[1])
                with open(ap, "wb") as f:
                    f.write(level.audio.data)
                sync = media.measure_sync(path, ap)
        return pr, sync

    def checked(res):
        pr, sync = res
        shift = 0
        if osu_offset_ms is not None:
            shift = -osu_offset_ms
            note = f"osu! 비트맵의 영상 오프셋({osu_offset_ms}ms)에 맞춰 변환했어요."
        elif sync is None:
            note = "영상에 소리가 없어서 싱크를 확인하지 못했어요. 영상 첫 프레임이 음원 0초라고 보고 넣었어요."
            if not messagebox.askokcancel("싱크 확인 불가", note + "\n계속할까요?", parent=parent):
                return
        elif not sync.reliable:
            note = sync.describe()
            if not messagebox.askokcancel("싱크 확인 불가", note + ".\n다른 곡의 영상이 아닌지 확인해 주세요. 그대로 넣을까요?", parent=parent):
                return
        elif abs(sync.lag_ms) <= media.SYNC_FIX_THRESHOLD_MS:
            note = sync.describe()
        else:
            ans = messagebox.askyesnocancel(
                "싱크 차이", f"{sync.describe()}.\n\n예: 자동으로 맞춰서 넣기 (추천)\n아니요: 그대로 넣기", parent=parent)
            if ans is None:
                return
            if ans:
                shift = sync.lag_ms
                note = f"{sync.describe()} → 자동으로 맞췄어요."
            else:
                note = f"{sync.describe()} → 그대로 넣었어요."
        big = pr.height > settings.max_height or pr.fps > settings.max_fps + 0.5
        if big:
            note += f" 원본({pr.width}x{pr.height}, {pr.fps:.0f}fps)이 커서 {settings.max_height}p/{settings.max_fps}fps 이하로 줄였어요."
        audio_len = media.audio_duration_ms_bytes(level.audio)
        vid_len = pr.duration_ms - shift
        if audio_len and vid_len < audio_len - 1000:
            note += f" 영상이 음원보다 {(audio_len - vid_len) / 1000:.1f}초 짧아요."

        def convert(task: Task):
            with tempfile.TemporaryDirectory() as d:
                out = os.path.join(d, "video.ogv")
                media.convert_ogv(path, out, shift_ms=shift, max_height=settings.max_height,
                                  max_fps=settings.max_fps, progress=lambda f: task.progress(f, f"{f * 100:.0f}%"))
                with open(out, "rb") as f:
                    return f.read()

        def converted(data):
            level.video = MediaFile(name, data)
            level.needs_check.discard("video")
            on_done(note)
        Task(parent, "영상을 ogv로 바꾸는 중", convert, converted, determinate=True)

    Task(parent, "영상 확인 중", check, checked)


def ask_name(parent, title, prompt, initial="") -> str | None:
    return simpledialog.askstring(title, prompt, initialvalue=initial, parent=parent)


__all__ = ["LevelForm", "add_video", "ask_name", "AUDIO_EXT", "IMAGE_EXT"]
