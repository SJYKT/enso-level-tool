"""Tab 3: add rate versions (1.2x, 0.8x, ...) of difficulties inside a level."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import messagebox, ttk

from .. import rate
from ..level import Level
from .common import PAD, Task, ask_open, open_folder

KEEP = "Keep pitch (DT/HT)"
SHIFT = "Change pitch too (nightcore/daycore)"


class RateRow:
    def __init__(self, parent, r: float, row: int, on_remove=None):
        self.rate = r
        self.on = tk.BooleanVar(value=False)
        self.pitch = tk.StringVar(value=SHIFT if r > 1 else KEEP)
        self.widgets = [
            ttk.Checkbutton(parent, text=rate.label(r), variable=self.on, width=8),
            ttk.Combobox(parent, textvariable=self.pitch, values=[KEEP, SHIFT], state="readonly", width=34),
        ]
        self.widgets[0].grid(row=row, column=0, sticky="w", padx=PAD, pady=1)
        self.widgets[1].grid(row=row, column=1, sticky="w", padx=PAD, pady=1)
        if on_remove:
            b = ttk.Button(parent, text="Remove", width=7, command=lambda: on_remove(self))
            b.grid(row=row, column=2, sticky="w")
            self.widgets.append(b)

    def destroy(self):
        for w in self.widgets:
            w.destroy()


class RateTab(ttk.Frame):
    def __init__(self, nb, app):
        super().__init__(nb)
        self.app = app
        self.level: Level | None = None
        self.path = ""
        top = ttk.Frame(self, padding=PAD)
        top.pack(fill="x")
        ttk.Label(top, text="Make rate versions", style="Title.TLabel").pack(anchor="w")
        ttk.Label(top, text="Adds faster or slower difficulties inside the same level, like DT/HT in osu!. "
                            "Audio, video, notes, dead zones and flickers all change together.",
                  style="Hint.TLabel", wraplength=900).pack(anchor="w")
        bf = ttk.Frame(top)
        bf.pack(anchor="w", pady=6)
        ttk.Button(bf, text="Open level (.ensz)", command=self.open).pack(side="left")
        self.src = ttk.Label(bf, text="", style="Hint.TLabel")
        self.src.pack(side="left", padx=8)
        vf = ttk.Frame(top)
        vf.pack(anchor="w")
        self.video_btn = ttk.Button(vf, text="Add/change video (mp4/ogv)", command=self.pick_video, state="disabled")
        self.video_btn.pack(side="left")
        self.video_lbl = ttk.Label(vf, text="")
        self.video_lbl.pack(side="left", padx=8)

        body = ttk.Frame(self, padding=PAD)
        body.pack(fill="both", expand=True)
        left = ttk.LabelFrame(body, text="Make from which difficulties", padding=PAD)
        left.pack(side="left", fill="y")
        self.base_box = ttk.Frame(left)
        self.base_box.pack(anchor="w")
        self.base_vars: dict[str, tk.BooleanVar] = {}
        self.existing = ttk.Label(left, text="", style="Hint.TLabel", wraplength=260, justify="left")
        self.existing.pack(anchor="w", pady=(8, 0))

        right = ttk.LabelFrame(body, text="Rate and pitch", padding=PAD)
        right.pack(side="left", fill="both", expand=True, padx=(PAD, 0))
        self.rate_box = ttk.Frame(right)
        self.rate_box.pack(anchor="w")
        self.rows: list[RateRow] = []
        for r in rate.PRESETS:
            self.rows.append(RateRow(self.rate_box, r, len(self.rows)))
        add = ttk.Frame(right)
        add.pack(anchor="w", pady=6)
        ttk.Label(add, text="Custom:").pack(side="left")
        self.custom = tk.StringVar(value="1.25")
        ttk.Entry(add, textvariable=self.custom, width=7).pack(side="left", padx=4)
        ttk.Label(add, text="x").pack(side="left")
        ttk.Button(add, text="Add", command=self.add_custom).pack(side="left", padx=6)
        ttk.Label(right, text=f"{rate.MIN_RATE}x to {rate.MAX_RATE}x. Above 1 is faster, below 1 is slower. "
                              "Difficulty names become 'name_1.2x'.", style="Hint.TLabel").pack(anchor="w")
        self.drop_old = tk.BooleanVar(value=False)
        ttk.Checkbutton(right, text="Delete existing rate difficulties that are not ticked here", variable=self.drop_old).pack(anchor="w",
                                                                                                pady=(10, 0))

        bottom = ttk.Frame(self, padding=PAD)
        bottom.pack(fill="x", side="bottom")
        self.out_btn = ttk.Button(bottom, text="Export", style="Accent.TButton", command=self.output, state="disabled")
        self.out_btn.pack(side="right")
        ttk.Label(bottom, wraplength=760, style="Warn.TLabel", justify="left", text=(
            "⚠ The ENSO level editor puts the same audio in every difficulty when it exports. If you exported an ensz with rate "
            "difficulties from the editor again, open that ensz here and export again. Rate difficulties are rebuilt from the base ones."
        )).pack(side="left")

    def open(self):
        p = ask_open(self, "Choose a level", [("ENSO level", "*.ensz")])
        if not p:
            return
        try:
            with open(p, "rb") as f:
                lv = Level.from_ensz(f.read())
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Could not read", str(e), parent=self)
            return
        if lv.audio is None:
            messagebox.showerror("Could not read", "No audio was found in this level.", parent=self)
            return
        self.level, self.path = lv, p
        self.src.configure(text=f"{os.path.basename(p)} · audio {lv.audio.name}")
        self.video_btn.configure(state="normal")
        self.show_video()
        for w in self.base_box.winfo_children():
            w.destroy()
        self.base_vars = {}
        for n in rate.base_diffs(lv):
            v = tk.BooleanVar(value=True)
            dm = lv.diff_media.get(n) or {}
            own = f"\n   own audio: {dm['song'].name}" if dm.get("song") and lv.audio and dm["song"].name != lv.audio.name else ""
            ttk.Checkbutton(self.base_box, text=f"{n}  ({lv.diffs[n].note_count} notes){own}", variable=v).pack(anchor="w")
            self.base_vars[n] = v
        old = [n for n in lv.diffs if rate.is_rate_diff(n)]
        self.existing.configure(text=("Existing rate difficulties: " + ", ".join(old) + "\nOnes with the same name are remade.")
                                if old else "")
        self.out_btn.configure(state="normal")

    def show_video(self):
        lv = self.level
        if lv is None:
            self.video_lbl.configure(text="")
        elif lv.video:
            self.video_lbl.configure(text=f"Video: {lv.video.name} ({len(lv.video.data) / 1e6:.1f}MB) → converted for every rate difficulty "
                                          "(cover difficulties with their own audio and video use those)", style="Ok.TLabel")
        else:
            self.video_lbl.configure(text="This level has no background video. To add one, use the button on the left.",
                                     style="Warn.TLabel")

    def pick_video(self):
        if self.level is None:
            return
        from .level_form import add_video
        p = ask_open(self, "Background video", [("Video", "*.mp4 *.mov *.mkv *.webm *.ogv"), ("All files", "*.*")])
        if not p:
            return
        add_video(self, self.level, p, self.app.settings,
                  lambda note: (self.show_video(), messagebox.showinfo("Video", note, parent=self)))

    def add_custom(self):
        try:
            r = round(float(self.custom.get().strip().rstrip("xX")), 3)
        except ValueError:
            messagebox.showerror("Rate", "Please enter a number, for example 1.25", parent=self)
            return
        if not (rate.MIN_RATE <= r <= rate.MAX_RATE) or r == 1:
            messagebox.showerror("Rate", f"It must be between {rate.MIN_RATE} and {rate.MAX_RATE} and not 1.", parent=self)
            return
        for row in self.rows:
            if abs(row.rate - r) < 1e-9:
                row.on.set(True)
                return
        row = RateRow(self.rate_box, r, len(self.rows) + 100, on_remove=self.remove_row)
        row.on.set(True)
        self.rows.append(row)

    def remove_row(self, row: RateRow):
        row.destroy()
        self.rows.remove(row)

    def output(self):
        lv = self.level
        if lv is None:
            return
        bases = [n for n, v in self.base_vars.items() if v.get()]
        jobs = [rate.RateJob(r.rate, r.pitch.get() == KEEP) for r in self.rows if r.on.get()]
        if not bases:
            messagebox.showerror("Rate", "Please choose at least one difficulty.", parent=self)
            return
        if not jobs:
            messagebox.showerror("Rate", "Please tick at least one rate.", parent=self)
            return
        if not self.app.settings.save_dir:
            messagebox.showerror("Save folder", "Please choose a save folder in the Settings tab.", parent=self)
            return
        if self.drop_old.get():
            for n in [n for n in lv.diffs if rate.is_rate_diff(n)]:
                del lv.diffs[n]
                lv.diff_media.pop(n, None)
        settings = self.app.settings

        def work(task):
            made = rate.make_rate_versions(lv, bases, jobs, max_fps=settings.max_fps,
                                           progress=lambda f, m=None: task.progress(f * 0.95, m))
            task.progress(0.97, "Exporting")
            os.makedirs(settings.save_dir, exist_ok=True)
            return made, lv.export_folder(settings.save_dir)

        def done(res):
            made, path = res
            vid = "The background video was converted for each rate too." if lv.video else "There is no background video."
            messagebox.showinfo("Export done", f"Added {len(made)} rate difficulties. {vid}\n" + ", ".join(made) +
                                f"\n\nSaved:\n{path}\n\nAdd the .ensz to the game with Import on the main screen.", parent=self)
            if settings.open_folder:
                open_folder(path)
            self.level = None
            self.out_btn.configure(state="disabled")
            self.src.configure(text="Exported. To make more, open the level again.")
            self.video_btn.configure(state="disabled")
            self.show_video()
        Task(self, "Making rate versions", work, done, determinate=True)
