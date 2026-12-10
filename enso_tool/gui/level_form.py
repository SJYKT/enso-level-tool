"""레벨 정보 확인/수정 화면 (탭 1, 탭 2 공용)."""
from __future__ import annotations

import os
import tempfile
import tkinter as tk
from tkinter import colorchooser, messagebox, simpledialog, ttk

from .. import media
from ..chart import DIFF_KEYS, fmt_number
from ..colors import suggest_colors
from ..level import AUDIO_EXT, IMAGE_EXT, Level, MediaFile
from .common import PAD, YELLOW, LabeledEntry, Task, ask_open

DIFF_LABELS = {
    "health_gain": "HP gain",
    "health_drain": "HP drain",
    "shape_accuracy": "Shape accuracy",
    "time_accuracy": "Timing accuracy",
}


class LevelForm(ttk.Frame):
    def __init__(self, parent, app, *, allow_audio_change: bool):
        super().__init__(parent)
        self.app = app
        self.level: Level | None = None
        self.allow_audio_change = allow_audio_change
        self.columnconfigure(0, weight=1)

        info = ttk.LabelFrame(self, text="Level info", padding=PAD)
        info.grid(row=0, column=0, sticky="nwe", padx=PAD, pady=PAD)
        info.columnconfigure(1, weight=1)
        self.f_name = LabeledEntry(info, 0, "Title")
        self.f_source = LabeledEntry(info, 1, "Source (artist)")
        self.f_mapper = LabeledEntry(info, 2, "Mapper", hint="must not contain 'enso'")
        self.f_preview = LabeledEntry(info, 3, "Preview start (ms)", width=12)
        self.f_bpm = LabeledEntry(info, 4, "BPM", width=12)
        self.f_beat0 = LabeledEntry(info, 5, "beat0 (ms)", width=12, hint="first beat position")

        ttk.Label(info, text="2 colors").grid(row=6, column=0, sticky="w", padx=PAD, pady=3)
        cf = ttk.Frame(info)
        cf.grid(row=6, column=1, columnspan=2, sticky="w", padx=PAD)
        self.color_btns = []
        for i in range(2):
            b = tk.Button(cf, width=10, relief="solid", bd=1, command=lambda i=i: self._pick_color(i))
            b.pack(side="left", padx=(0, 6))
            self.color_btns.append(b)
        ttk.Button(cf, text="Suggest from background", command=self._suggest_colors).pack(side="left")
        self.color_hint = ttk.Label(cf, text="", style="Warn.TLabel")
        self.color_hint.pack(side="left", padx=8)

        mf = ttk.LabelFrame(self, text="Files", padding=PAD)
        mf.grid(row=1, column=0, sticky="nwe", padx=PAD, pady=PAD)
        mf.columnconfigure(1, weight=1)
        self.l_audio = self._media_row(mf, 0, "Audio", [("Change", self._change_audio)] if allow_audio_change else [])
        self.l_bg = self._media_row(mf, 1, "Background image", [("Change", self._change_bg), ("Remove", self._remove_bg)])
        self.l_video = self._media_row(mf, 2, "Video", [("Add / change", self._change_video), ("Remove", self._remove_video)])
        self.video_note = ttk.Label(mf, text="", style="Hint.TLabel")
        self.video_note.grid(row=3, column=1, columnspan=3, sticky="w", padx=PAD)

        df = ttk.LabelFrame(self, text="Difficulties", padding=PAD)
        df.grid(row=2, column=0, sticky="nsew", padx=PAD, pady=PAD)
        df.columnconfigure(0, weight=1)
        cols = ("notes", "shapes", "solo") + tuple(DIFF_KEYS)
        self.tree = ttk.Treeview(df, columns=cols, height=5, selectmode="browse")
        self.tree.heading("#0", text="Name")
        self.tree.column("#0", width=160)
        for c, t in (("notes", "Timings"), ("shapes", "Shapes"), ("solo", "No shape")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=70, anchor="center")
        for k in DIFF_KEYS:
            self.tree.heading(k, text=DIFF_LABELS[k])
            self.tree.column(k, width=105, anchor="center")
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._load_diff_editor())

        ed = ttk.Frame(df)
        ed.grid(row=1, column=0, sticky="we", pady=(6, 0))
        ttk.Label(ed, text="Name").pack(side="left")
        self.d_name = tk.StringVar()
        ttk.Entry(ed, textvariable=self.d_name, width=16).pack(side="left", padx=(4, 10))
        self.d_vals = {}
        for k in DIFF_KEYS:
            ttk.Label(ed, text=DIFF_LABELS[k]).pack(side="left")
            v = tk.StringVar()
            ttk.Spinbox(ed, from_=0, to=10, increment=0.5, textvariable=v, width=5).pack(side="left", padx=(2, 8))
            self.d_vals[k] = v
        ttk.Button(ed, text="Apply", command=self._apply_diff).pack(side="left", padx=4)
        ttk.Button(ed, text="Delete", command=self._delete_diff).pack(side="left")
        self.diff_hint = ttk.Label(df, text="", style="Warn.TLabel")
        self.diff_hint.grid(row=2, column=0, sticky="w")
        ttk.Label(df, text="Values are 0–10. The overall difficulty is calculated automatically on export, the same way ENSO does.",
                  style="Hint.TLabel").grid(row=3, column=0, sticky="w")

    # ------------------------------------------------------------------ 표시
    def _media_row(self, parent, row, label, buttons):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=PAD, pady=3)
        lab = ttk.Label(parent, text="None")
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
        nc = level.needs_check
        self.f_source.mark("source" in nc)
        self.f_mapper.mark("mapper" in nc or "enso" in level.mapper.lower())
        self.f_preview.mark("preview_start" in nc)
        self.f_bpm.mark("bpm" in nc)
        self.f_beat0.mark("bpm" in nc)
        self.color_hint.configure(text="Please check (osu! has no such field)" if "colors" in nc else "")
        self.diff_hint.configure(text="Please check the difficulty values (osu! has no such field)" if "diff_values" in nc else "")
        self._refresh_colors()
        self._refresh_media()
        self._refresh_diffs()

    def _refresh_colors(self):
        for b, c in zip(self.color_btns, self.level.colors):
            b.configure(text=c, bg=c, activebackground=c)

    def _refresh_media(self):
        lv = self.level

        def desc(mf, check_key):
            if not mf:
                return "None" + ("  (please check)" if check_key in lv.needs_check else "")
            return f"{mf.name}  ({len(mf.data) / 1048576:.1f}MB)"
        self.l_audio.configure(text=desc(lv.audio, "audio"))
        self.l_bg.configure(text=desc(lv.bg, "bg"), background=YELLOW if (not lv.bg and "bg" in lv.needs_check) else "")
        self.l_video.configure(text=desc(lv.video, "video"))

    def _refresh_diffs(self):
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for name, c in self.level.diffs.items():
            vals = (len(c.all_times), len(c.real_shapes), c.solo_count) + tuple(c.get(k) or "5" for k in DIFF_KEYS)
            self.tree.insert("", "end", iid=name, text=name, values=vals)
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])
        elif self.level.diffs:
            self.tree.selection_set(next(iter(self.level.diffs)))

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
            messagebox.showerror("Input error", "Values must be numbers.", parent=self)
            return
        if any(not 0 <= v <= 10 for v in vals.values()):
            messagebox.showerror("Input error", "Values must be between 0 and 10.", parent=self)
            return
        try:
            name = self.level.rename_diff(name, self.d_name.get())
        except ValueError as e:
            messagebox.showerror("Name error", str(e), parent=self)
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
            messagebox.showinfo("Delete", "A level needs at least one difficulty.", parent=self)
            return
        if messagebox.askyesno("Delete", f"Remove difficulty '{sel[0]}' from this level?\nThe original file is not changed.", parent=self):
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

    def _suggest_colors(self):
        if not self.level.bg:
            messagebox.showinfo("Suggest colors", "There is no background image.", parent=self)
            return
        self.level.colors = suggest_colors(self.level.bg.data)
        self._refresh_colors()

    # ------------------------------------------------------------------ 파일
    def _change_audio(self):
        if not messagebox.askyesno("Change audio", "Changing the audio may put the current chart timings and video out of sync.\nContinue?", parent=self):
            return
        p = ask_open(self, "Choose an audio file", [("Audio", "*.mp3 *.ogg *.wav *.opus")])
        if p:
            with open(p, "rb") as f:
                self.level.audio = MediaFile(os.path.basename(p), f.read())
            self._refresh_media()

    def _change_bg(self):
        p = ask_open(self, "Choose a background image", [("Image", "*.png *.jpg *.jpeg *.webp")])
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
            messagebox.showinfo("Video", "The level needs audio first.", parent=self)
            return
        p = ask_open(self, "Choose a video", [("Video", "*.mp4 *.mov *.mkv *.webm *.avi *.ogv"), ("All files", "*.*")])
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
        except ValueError:
            messagebox.showerror("Input error", "Preview start, BPM and beat0 must be numbers.", parent=self)
            return False
        lv.name, lv.source, lv.mapper = self.f_name.get(), self.f_source.get(), self.f_mapper.get()
        lv.preview_start, lv.bpm, lv.beat0 = preview, bpm, beat0
        probs = lv.problems()
        if probs:
            messagebox.showerror("Please check", "\n".join(probs), parent=self)
            return False
        return True


def add_video(parent, level: Level, path: str, settings, on_done, osu_offset_ms: int | None = None) -> None:
    """영상을 검사·변환해서 level.video 에 넣는다."""
    name = os.path.splitext(os.path.basename(path))[0] + ".ogv"
    if path.lower().endswith(".ogv") and osu_offset_ms is None:
        with open(path, "rb") as f:
            level.video = MediaFile(name, f.read())
        on_done("Added the .ogv file as it is. (Sync is only checked when you add an mp4)")
        return

    def check(task: Task):
        pr = media.probe(path)
        if not pr.has_video:
            raise RuntimeError("This file has no video track.")
        sync = None
        if osu_offset_ms is None and pr.has_audio:
            task.progress(None, "Comparing the sound with the level audio…")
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
            note = f"Converted using the osu! beatmap's video offset ({osu_offset_ms}ms)."
        elif sync is None:
            note = "The video has no sound, so sync could not be checked. It was added assuming its first frame matches 0:00 of the audio."
            if not messagebox.askokcancel("Sync not checked", note + "\nContinue?", parent=parent):
                return
        elif not sync.reliable:
            note = sync.describe()
            if not messagebox.askokcancel("Sync not checked", note + ".\nMake sure it is not a video of a different song. Add it as it is?", parent=parent):
                return
        elif abs(sync.lag_ms) <= media.SYNC_FIX_THRESHOLD_MS:
            note = sync.describe()
        else:
            ans = messagebox.askyesnocancel(
                "Sync offset", f"{sync.describe()}.\n\nYes: fix it automatically (recommended)\nNo: add it as it is", parent=parent)
            if ans is None:
                return
            if ans:
                shift = sync.lag_ms
                note = f"{sync.describe()} → fixed automatically."
            else:
                note = f"{sync.describe()} → added as it is."
        big = pr.height > settings.max_height or pr.fps > settings.max_fps + 0.5
        if big:
            note += f" The original ({pr.width}x{pr.height}, {pr.fps:.0f}fps) was too large, so it was reduced to {settings.max_height}p/{settings.max_fps}fps or less."
        audio_len = media.audio_duration_ms_bytes(level.audio)
        vid_len = pr.duration_ms - shift
        if audio_len and vid_len < audio_len - 1000:
            note += f" The video is {(audio_len - vid_len) / 1000:.1f}s shorter than the audio."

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
        Task(parent, "Converting the video to ogv", convert, converted, determinate=True)

    Task(parent, "Checking the video", check, checked)


def ask_name(parent, title, prompt, initial="") -> str | None:
    return simpledialog.askstring(title, prompt, initialvalue=initial, parent=parent)


__all__ = ["LevelForm", "add_video", "ask_name", "AUDIO_EXT", "IMAGE_EXT"]
