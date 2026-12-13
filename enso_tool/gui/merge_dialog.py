"""Tab 2: add difficulties from another level (merge) / split difficulties."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import messagebox, ttk

from .. import merge
from ..chart import sanitize_difficulty_filename
from ..level import Level
from ..rate import is_rate_diff
from .common import PAD, Task, ask_open_many, open_folder

ENSZ_TYPES = [("ENSO level", "*.ensz")]
SAME, OWN = "same", "own"


def start_merge(tab, form, on_merged) -> None:
    """합칠 ensz 고르기 → 음원 비교 → 고르기 창."""
    base: Level = form.level
    paths = ask_open_many(tab, "Choose .ensz files to merge (you can pick several)", ENSZ_TYPES)
    if not paths:
        return

    def work(task):
        out = []
        for i, p in enumerate(paths):
            task.progress(None, f"Reading {os.path.basename(p)}… ({i + 1}/{len(paths)})")
            with open(p, "rb") as f:
                lv = Level.from_ensz(f.read())
            task.progress(None, f"Comparing the audio of {os.path.basename(p)}…")
            out.append((p, lv, merge.check_audio(base, lv)))
        return out

    def done(items):
        dlg = MergeDialog(tab, base, items)
        tab.wait_window(dlg)
        if dlg.result:
            on_merged(dlg.result)
    Task(tab, "Adding difficulties", work, done)


class MergeDialog(tk.Toplevel):
    def __init__(self, parent, base: Level, items):
        super().__init__(parent)
        self.title("Add difficulties from another level")
        self.transient(parent.winfo_toplevel())
        self.base, self.items = base, items
        self.result = None
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Choose the difficulties to add and name them.", style="Title.TLabel").pack(anchor="w")
        ttk.Label(f, text=f"Level info such as the title comes from the level you opened ({base.name}). For the same song the audio does too; "
                          "for a cover or another song, only that difficulty keeps its own audio, video and BPM. Added difficulties go to the bottom of the list.", style="Hint.TLabel", wraplength=640).pack(anchor="w", pady=(0, 8))
        self.rows = []          # (item_index, orig_name, BooleanVar, StringVar)
        self.modes: list[tk.StringVar] = []
        taken: set[str] = set()
        for idx, (path, lv, chk) in enumerate(items):
            box = ttk.LabelFrame(f, text=os.path.basename(path), padding=PAD)
            box.pack(fill="x", pady=4)
            ttk.Label(box, text=chk.describe(), style="Ok.TLabel" if chk.reliable else "Warn.TLabel").grid(
                row=0, column=0, columnspan=4, sticky="w")
            mode = tk.StringVar(value=SAME if chk.reliable else OWN)
            self.modes.append(mode)
            mf = ttk.Frame(box)
            mf.grid(row=1, column=0, columnspan=4, sticky="w", pady=(2, 2))
            ttk.Radiobutton(mf, text="Same song: line up with this level's audio", value=SAME, variable=mode).pack(side="left")
            own = f"audio {lv.audio.name if lv.audio else 'none'}, video {lv.video.name if lv.video else 'none'}, BPM {lv.bpm:g}"
            ttk.Radiobutton(mf, text=f"Another song or cover: keep its own audio and video ({own})", value=OWN,
                            variable=mode).pack(side="left", padx=(12, 0))
            extra = []
            if lv.mapper.strip() and lv.mapper.strip() != base.mapper.strip():
                extra.append(f"mapper {lv.mapper} (the merged level uses {base.mapper or 'empty'})")
            if lv.name.strip() != base.name.strip():
                extra.append(f"title {lv.name}")
            if extra:
                ttk.Label(box, text=" · ".join(extra), style="Hint.TLabel").grid(row=2, column=0, columnspan=4, sticky="w")
            for c, t in enumerate(("Add", "Difficulty", "Notes", "Name in merged level")):
                ttk.Label(box, text=t).grid(row=3, column=c, sticky="w", padx=4)
            names = merge.suggest_names(base, lv, taken)
            for r, (n, c) in enumerate(lv.diffs.items()):
                v = tk.BooleanVar(value=True)
                s = tk.StringVar(value=names[n])
                taken.add(names[n])
                note = ("  (rate)" if is_rate_diff(n) else "") + ("  (own audio)" if n in lv.diff_media else "")
                ttk.Checkbutton(box, variable=v).grid(row=4 + r, column=0)
                ttk.Label(box, text=n + note).grid(row=4 + r, column=1, sticky="w", padx=4)
                ttk.Label(box, text=str(len(c.all_times))).grid(row=4 + r, column=2, padx=4)
                ttk.Entry(box, textvariable=s, width=24).grid(row=4 + r, column=3, padx=4, pady=1)
                self.rows.append((idx, n, v, s))
        bf = ttk.Frame(f)
        bf.pack(fill="x", pady=(10, 0))
        ttk.Button(bf, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(bf, text="Add", style="Accent.TButton", command=self.ok).pack(side="right", padx=6)
        self.grab_set()

    def ok(self):
        chosen = [(i, n, sanitize_difficulty_filename(s.get()).lstrip("_") or "difficulty")
                  for i, n, v, s in self.rows if v.get()]
        if not chosen:
            messagebox.showinfo("Add difficulties", "No difficulties are selected.", parent=self)
            return
        new = [x[2] for x in chosen]
        dup = sorted({x for x in new if new.count(x) > 1} | {x for x in new if x in self.base.diffs})
        if dup:
            messagebox.showerror("Duplicate names", "These names already exist or are the same: " + ", ".join(dup), parent=self)
            return
        files = sorted({i for i, _, _ in chosen})
        bad = [os.path.basename(self.items[i][0]) for i in files
               if not self.items[i][2].reliable and self.modes[i].get() == SAME]
        if bad and not messagebox.askyesno(
                "Different audio", "The audio of these files does not match this level's audio:\n" + "\n".join(bad)
                + "\n\nFor a cover or another song, choose 'Another song or cover'. Merge with this level's audio anyway?", parent=self):
            return
        added = []
        for i in files:
            path, lv, chk = self.items[i]
            picks = [merge.Pick(n, nn) for j, n, nn in chosen if j == i]
            res = merge.merge_into(self.base, lv, picks, chk, keep_own_media=self.modes[i].get() == OWN)
            added += res.added
        self.result = added
        self.destroy()


def start_split(tab, form, app) -> None:
    level: Level = form.level
    if not form.collect():
        return
    if not app.settings.save_dir:
        messagebox.showerror("Save folder", "Please choose a save folder in the Settings tab.", parent=tab)
        return
    dlg = SplitDialog(tab, level)
    tab.wait_window(dlg)
    if not dlg.result:
        return
    names = dlg.result

    def work(task):
        os.makedirs(app.settings.save_dir, exist_ok=True)
        return merge.export_split(level, app.settings.save_dir, names)

    def done(path):
        messagebox.showinfo("Split done", f"Saved {len(names)} difficulties as separate levels:\n{path}\n\n"
                            "After editing them you can merge them back with 'Add difficulties from another level'.\n"
                            "They all have the same title, so importing them into the game one by one overwrites each other. Edit them in the editor.", parent=tab)
        if app.settings.open_folder:
            open_folder(path)
    Task(tab, "Splitting", work, done)


class SplitDialog(tk.Toplevel):
    def __init__(self, parent, level: Level):
        super().__init__(parent)
        self.title("Split difficulties")
        self.transient(parent.winfo_toplevel())
        self.result = None
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Choose the difficulties to save separately.", style="Title.TLabel").pack(anchor="w")
        ttk.Label(f, text="Each difficulty becomes 'Title [difficulty].ensz' in one folder. This level is not changed.",
                  style="Hint.TLabel", wraplength=460).pack(anchor="w", pady=(0, 8))
        self.vars = []
        for n, c in level.diffs.items():
            v = tk.BooleanVar(value=True)
            ttk.Checkbutton(f, text=f"{n}  ({len(c.all_times)} notes)", variable=v).pack(anchor="w")
            self.vars.append((n, v))
        bf = ttk.Frame(f)
        bf.pack(fill="x", pady=(10, 0))
        ttk.Button(bf, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(bf, text="Split", style="Accent.TButton", command=self.ok).pack(side="right", padx=6)
        self.grab_set()

    def ok(self):
        names = [n for n, v in self.vars if v.get()]
        if not names:
            messagebox.showinfo("Split", "No difficulties are selected.", parent=self)
            return
        self.result = names
        self.destroy()
