"""Level info review / edit form (shared by tabs 1 and 2)."""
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
    "health_gain": "HP gain",
    "health_drain": "HP drain",
    "shape_accuracy": "Shape acc.",
    "time_accuracy": "Timing acc.",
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
        self.f_mapper = LabeledEntry(info, 2, "Mapper", hint="Must not contain 'enso'")
        self.f_preview = LabeledEntry(info, 3, "Preview start (ms)", width=12)
        self.f_bpm = LabeledEntry(info, 4, "BPM", width=12)
        self.f_beat0 = LabeledEntry(info, 5, "beat0 (ms)", width=12, hint="Position of the first beat")
        self.f_end = LabeledEntry(info, 6, "Song end (ms)", width=12, hint="The level ends at this time. Empty or 0 = end of the song")

        ttk.Label(info, text="Shape colors").grid(row=7, column=0, sticky="w", padx=PAD, pady=3)
        cf = ttk.Frame(info)
        cf.grid(row=7, column=1, columnspan=2, sticky="w", padx=PAD)
        self.color_row = ttk.Frame(cf)
        self.color_row.pack(side="left")
        self.color_btns = []
        ttk.Button(cf, text="+ Add color", command=self._add_color).pack(side="left", padx=(0, 2))
        ttk.Button(cf, text="− Remove last color", command=self._remove_color).pack(side="left", padx=(0, 6))
        ttk.Button(cf, text="Suggest from background", command=self._suggest_colors).pack(side="left")
        self.color_hint = ttk.Label(cf, text="", style="Warn.TLabel")
        self.color_hint.pack(side="left", padx=8)
        ttk.Label(info, text="Shapes are colored with these colors in turn (1 to 12 colors).", style="Hint.TLabel").grid(
            row=8, column=1, columnspan=2, sticky="w", padx=PAD)

        mf = ttk.LabelFrame(self, text="Files", padding=PAD)
        mf.grid(row=1, column=0, sticky="nwe", padx=PAD, pady=PAD)
        mf.columnconfigure(1, weight=1)
        self.l_audio = self._media_row(mf, 0, "Audio", [("Change", self._change_audio)] if allow_audio_change else [])
        self.l_bg = self._media_row(mf, 1, "Background", [("Change", self._change_bg), ("Remove", self._remove_bg)])
        self.l_video = self._media_row(mf, 2, "Video", [("Add / change", self._change_video), ("Remove", self._remove_video)])
        self.video_note = ttk.Label(mf, text="", style="Hint.TLabel")
        self.video_note.grid(row=3, column=1, columnspan=3, sticky="w", padx=PAD)

        df = ttk.LabelFrame(self, text="Difficulties", padding=PAD)
        df.grid(row=2, column=0, sticky="nsew", padx=PAD, pady=PAD)
        df.columnconfigure(0, weight=1)
        cols = ("game", "stars", "notes", "shapes", "solo") + tuple(DIFF_KEYS)
        self.tree = ttk.Treeview(df, columns=cols, height=5, selectmode="browse")
        self.tree.heading("#0", text="Name")
        self.tree.column("#0", width=110)
        self.tree.heading("game", text="Name in game")
        self.tree.column("game", width=120)
        self.tree.heading("stars", text="★")
        self.tree.column("stars", width=50, anchor="center")
        for c, t in (("notes", "Timings"), ("shapes", "Shapes"), ("solo", "No shape")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=66, anchor="center")
        for k in DIFF_KEYS:
            self.tree.heading(k, text=DIFF_LABELS[k])
            self.tree.column(k, width=82, anchor="center")
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._load_diff_editor())
        mv = ttk.Frame(df)
        mv.grid(row=0, column=1, sticky="ns", padx=(6, 0))
        ttk.Button(mv, text="▲ Up", command=lambda: self._move_diff(-1)).pack(fill="x")
        ttk.Button(mv, text="▼ Down", command=lambda: self._move_diff(+1)).pack(fill="x", pady=(4, 0))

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
        ttk.Label(df, text="Values are 0 to 10. The overall difficulty (★) is calculated on save the same way ENSO does. "
                           "The game lists difficulties in this order.",
                  style="Hint.TLabel", wraplength=780, justify="left").grid(row=3, column=0, sticky="w")
        self.order_hint = ttk.Label(df, text="", style="Warn.TLabel", wraplength=780, justify="left")
        self.order_hint.grid(row=4, column=0, sticky="w")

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
        self.f_end.set(level.extra_meta.get("end_song_position", ""))
        nc = level.needs_check
        self.f_source.mark("source" in nc)
        self.f_mapper.mark("mapper" in nc or "enso" in level.mapper.lower())
        self.f_preview.mark("preview_start" in nc)
        self.f_bpm.mark("bpm" in nc)
        self.f_beat0.mark("bpm" in nc)
        self.color_hint.configure(text="Please check (osu! does not have this)" if "colors" in nc else "")
        self.diff_hint.configure(text="Please check the difficulty values (osu! does not have these)" if "diff_values" in nc else "")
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
                return "None" + ("  (please check)" if check_key in lv.needs_check else "")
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
            messagebox.showerror("Input error", "Please enter numbers for the values.", parent=self)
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
        if messagebox.askyesno("Delete", f"Remove the '{sel[0]}' difficulty from this level?\nYour original file is not changed.", parent=self):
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
            messagebox.showinfo("Add color", f"Up to {MAX_COLORS} colors.", parent=self)
            return
        c = colorchooser.askcolor(self.level.colors[-1] if self.level.colors else "#FFFFFF", parent=self)[1]
        if c:
            self.level.colors.append(c.upper())
            self.level.needs_check.discard("colors")
            self.color_hint.configure(text="")
            self._refresh_colors()

    def _remove_color(self):
        if len(self.level.colors) <= 1:
            messagebox.showinfo("Remove color", "At least one color is needed.", parent=self)
            return
        self.level.colors.pop()
        self._refresh_colors()

    def _suggest_colors(self):
        if not self.level.bg:
            messagebox.showinfo("Suggest colors", "There is no background image.", parent=self)
            return
        self.level.colors = suggest_colors(self.level.bg.data, max(1, len(self.level.colors)))
        self._refresh_colors()

    # ------------------------------------------------------------------ 파일
    def _change_audio(self):
        if not messagebox.askyesno("Change audio", "Changing the audio may put the current timings and video out of sync.\nContinue?", parent=self):
            return
        p = ask_open(self, "Choose audio", [("Audio", "*.mp3 *.ogg *.wav *.opus")])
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
            end = int(float(self.f_end.get() or 0))
        except ValueError:
            messagebox.showerror("Input error", "Please enter numbers for preview, BPM, beat0 and song end.", parent=self)
            return False
        if end > 0:
            lv.extra_meta["end_song_position"] = str(end)
        else:
            lv.extra_meta.pop("end_song_position", None)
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
        on_done("Added the ogv as is. (Sync is only checked when you add an mp4)")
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
            note = f"Converted using the beatmap's video offset ({osu_offset_ms}ms)."
        elif sync is None:
            note = "The video has no sound, so sync could not be checked. Added it assuming the first frame is at 0s of the audio."
            if not messagebox.askokcancel("Sync not checked", note + "\nContinue?", parent=parent):
                return
        elif not sync.reliable:
            note = sync.describe()
            if not messagebox.askokcancel("Sync not checked", note + ".\nPlease make sure it is the video for this song. Add it as is?", parent=parent):
                return
        elif abs(sync.lag_ms) <= media.SYNC_FIX_THRESHOLD_MS:
            note = sync.describe()
        else:
            ans = messagebox.askyesnocancel(
                "Sync difference", f"{sync.describe()}.\n\nYes: fix it automatically (recommended)\nNo: add it as is", parent=parent)
            if ans is None:
                return
            if ans:
                shift = sync.lag_ms
                note = f"{sync.describe()} → fixed automatically."
            else:
                note = f"{sync.describe()} → added as is."
        big = pr.height > settings.max_height or pr.fps > settings.max_fps + 0.5
        if big:
            note += f" The original ({pr.width}x{pr.height}, {pr.fps:.0f}fps) was reduced to {settings.max_height}p/{settings.max_fps}fps or less."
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
