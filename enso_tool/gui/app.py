"""Main window: 4 tabs (New level, Edit level, Rate, Settings)."""
from __future__ import annotations

import os
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .. import __version__, convert, media
from ..chart import DIFF_KEYS, sanitize_difficulty_filename
from ..level import Level, MediaFile
from ..osu import find_file, load_osu_source
from ..settings import Settings
from .common import PAD, Task, ask_open, open_folder, setup_style
from .level_form import DIFF_LABELS, LevelForm, add_video
from .rate_tab import RateTab

OSU_TYPES = [("osu! beatmap", "*.olz *.osz *.osu")]
ENSZ_TYPES = [("ENSO level", "*.ensz")]

SLIDER_CHOICES = [(convert.HEAD, "Start only"),
                  (convert.POINTS, "Start, ticks, repeats and end as separate notes"),
                  (convert.LONG, "One long note (line back and forth)")]
HOLD_CHOICES = [(convert.HEAD, "Head only"),
                (convert.POINTS, "Head and tail as separate notes"),
                (convert.LONG, "One long note (head to tail)")]
SPINNER_CHOICES = [(convert.FLICKER, "Flicker"), (convert.NOTE, "One note at the start"), (convert.SKIP, "Leave out")]
# what the mode calls its sliders / spinners
SLIDER_NAME = {0: "Sliders", 1: "Drumrolls", 2: "Juice streams"}
SPINNER_NAME = {0: "Spinners", 1: "Swells (denden)", 2: "Banana showers"}
MODE_NAME = {0: "standard", 1: "taiko", 2: "catch", 3: "mania"}


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"ENSO Level Tool {__version__}")
        self.geometry("1000x820")
        self.minsize(860, 620)
        setup_style(self)
        self.settings = Settings.load()
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=PAD, pady=PAD)
        self.nb = nb
        self.tab_new = NewLevelTab(nb, self)
        self.tab_edit = EditLevelTab(nb, self)
        self.tab_rate = RateTab(nb, self)
        self.tab_settings = SettingsTab(nb, self)
        nb.add(self.tab_new, text="  1. New level  ")
        nb.add(self.tab_edit, text="  2. Edit level  ")
        nb.add(self.tab_rate, text="  3. Rate  ")
        nb.add(self.tab_settings, text="  4. Settings  ")
        if self.settings.first_run:
            nb.select(self.tab_settings)
            self.after(300, lambda: messagebox.showinfo(
                "First run", "Please check the save folder and your mapper name first, then press 'Save settings'.",
                parent=self))

    def default_options(self) -> convert.ConvertOptions:
        s = self.settings
        return convert.ConvertOptions(hold=s.hold_mode, slider=s.slider_mode, spinner=s.spinner_mode,
                                      merge_ms=s.merge_ms, flicks_per_sec=s.spinner_flicks_per_sec)

    def export(self, level: Level, parent) -> None:
        if not self.settings.save_dir:
            messagebox.showerror("Save folder", "Please choose a save folder in the Settings tab.", parent=parent)
            return

        def work(task):
            os.makedirs(self.settings.save_dir, exist_ok=True)
            return level.export_folder(self.settings.save_dir)

        def done(path):
            msg = f"Saved:\n{path}\n\nOpen the .ensz in the ENSO level editor."
            if any(c.solo_count for c in level.diffs.values()):
                msg += ("\n\nSome timings have no shape yet. To play it in the game, give them shapes "
                        "in the ENSO level editor and export from there.")
            messagebox.showinfo("Export done", msg, parent=parent)
            if self.settings.open_folder:
                open_folder(path)
        Task(parent, "Exporting", work, done)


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


# ====================================================================== tab 1
class NewLevelTab(ttk.Frame):
    def __init__(self, nb, app: App):
        super().__init__(nb)
        self.app = app
        top = ttk.Frame(self, padding=PAD)
        top.pack(fill="x")
        ttk.Label(top, text="What do you want to start from?", style="Title.TLabel").pack(anchor="w")
        bf = ttk.Frame(top)
        bf.pack(anchor="w", pady=6)
        ttk.Button(bf, text="osu! beatmap (.osz / .olz)", command=self.from_osu).pack(side="left", padx=(0, 6))
        ttk.Button(bf, text="mp4 video", command=self.from_mp4).pack(side="left", padx=6)
        ttk.Button(bf, text="Audio file", command=self.from_audio).pack(side="left", padx=6)
        ttk.Label(top, text="osu! beatmaps of any mode work: standard, taiko, catch and mania.",
                  style="Hint.TLabel").pack(anchor="w")
        self.src_label = ttk.Label(top, text="", style="Hint.TLabel")
        self.src_label.pack(anchor="w")
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.form = LevelForm(_scrollable(body), app, allow_audio_change=True)
        self.form.pack(fill="both", expand=True)
        bottom = ttk.Frame(self, padding=PAD)
        bottom.pack(fill="x")
        self.out_btn = ttk.Button(bottom, text="Export", style="Accent.TButton", command=self.output, state="disabled")
        self.out_btn.pack(side="right")
        ttk.Label(bottom, text="Export creates a 'Title_date_time' folder in the save folder with the .ensz and the audio.",
                  style="Hint.TLabel").pack(side="left")

    def _show(self, level: Level, src: str):
        self.form.load(level)
        self.src_label.configure(text=src)
        self.out_btn.configure(state="normal")

    def from_osu(self):
        p = ask_open(self, "Choose an osu! beatmap", OSU_TYPES)
        if not p:
            return
        try:
            maps, files = load_osu_source(p)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Could not read", str(e), parent=self)
            return
        if not files:
            messagebox.showerror("Could not read", "The audio and background are needed, so please choose an "
                                 ".osz/.olz file instead of a single .osu.", parent=self)
            return
        if not maps:
            messagebox.showerror("Could not read", "No difficulties (.osu) were found in this file.", parent=self)
            return
        dlg = DiffPicker(self, maps, self.app)
        self.wait_window(dlg)
        if dlg.result is None:
            return
        selected = dlg.result

        def work(task):
            ref = (selected[0][0] if selected else maps[0])
            ak = find_file(files, ref.audio_filename)
            dur = media.audio_duration_ms_bytes(MediaFile(ref.audio_filename, files[ak])) if ak else 0
            return Level.from_osu(selected, files, mapper=self.app.settings.mapper, all_maps=maps,
                                  default_values=self.app.settings.diff_values, audio_duration_ms=dur)

        def done(level: Level):
            if level.bg and "colors" in level.needs_check:
                from ..colors import suggest_colors
                level.colors = suggest_colors(level.bg.data)
            self._show(level, f"Source: {os.path.basename(p)}")
            vid = (selected[0][0] if selected else maps[0]).video
            if vid:
                vk = find_file(files, vid[0])
                if vk and messagebox.askyesno("Video", f"The beatmap has a video ({vid[0]}). Convert it to ogv and add it?",
                                              parent=self):
                    tmp = os.path.join(tempfile.mkdtemp(), os.path.basename(vk))
                    with open(tmp, "wb") as f:
                        f.write(files[vk])
                    add_video(self, level, tmp, self.app.settings, on_done=self.form._video_added, osu_offset_ms=vid[1])
        Task(self, "Reading the beatmap", work, done)

    def from_mp4(self):
        p = ask_open(self, "Choose an mp4 video", [("Video", "*.mp4 *.mov *.mkv *.webm *.avi")])
        if not p:
            return
        st = self.app.settings
        title = os.path.splitext(os.path.basename(p))[0]

        def work(task):
            pr = media.probe(p)
            if not pr.has_audio:
                raise RuntimeError("This video has no sound. Please start from an audio file.")
            with tempfile.TemporaryDirectory() as d:
                task.progress(None, "Extracting the sound to mp3…")
                mp3 = os.path.join(d, "audio.mp3")
                media.extract_mp3(p, mp3)
                audio = MediaFile(sanitize_audio_name(title) + ".mp3", _read(mp3))
                video = None
                if pr.has_video:
                    out = os.path.join(d, "video.ogv")
                    media.convert_ogv(p, out, max_height=st.max_height, max_fps=st.max_fps,
                                      progress=lambda f: task.progress(f, f"Converting video {f * 100:.0f}%"))
                    video = MediaFile(sanitize_audio_name(title) + ".ogv", _read(out))
            return Level.from_audio(audio, title=title, mapper=st.mapper, default_values=st.diff_values,
                                    video=video, audio_duration_ms=pr.duration_ms)
        Task(self, "Processing the mp4", work,
             lambda lv: self._show(lv, f"Source: {os.path.basename(p)} (sound → mp3, picture → ogv)"),
             determinate=True)

    def from_audio(self):
        p = ask_open(self, "Choose an audio file", [("Audio", "*.mp3 *.ogg *.wav *.opus")])
        if not p:
            return
        st = self.app.settings
        audio = MediaFile(os.path.basename(p), _read(p))
        lv = Level.from_audio(audio, title=os.path.splitext(os.path.basename(p))[0], mapper=st.mapper,
                              default_values=st.diff_values, audio_duration_ms=media.audio_duration_ms(p))
        self._show(lv, f"Source: {os.path.basename(p)}")

    def output(self):
        if self.form.collect():
            self.app.export(self.form.level, self)


def sanitize_audio_name(s: str) -> str:
    out = "".join("_" if c in '\\/:*?"<>|' else c for c in s).strip()
    return out[:60] or "audio"


def describe(m, opt: convert.ConvertOptions) -> str:
    """Short text of the conversion choices for one difficulty."""
    if m.mode == 3:
        cols = "all columns" if opt.columns is None else \
            ("columns " + ", ".join(str(c + 1) for c in sorted(opt.columns)) if opt.columns else "no columns")
        hold = {convert.HEAD: "holds: head", convert.POINTS: "holds: head + tail", convert.LONG: "holds: long note"}[opt.hold]
        return f"{cols}; {hold}"
    sl = {convert.HEAD: "start", convert.POINTS: "all points", convert.LONG: "long note"}[opt.slider]
    sp = {convert.FLICKER: "flicker", convert.NOTE: "note", convert.SKIP: "skip"}[opt.spinner]
    return f"{SLIDER_NAME.get(m.mode, 'Sliders').lower()}: {sl}; {SPINNER_NAME.get(m.mode, 'Spinners').split()[0].lower()}: {sp}"


class DiffPicker(tk.Toplevel):
    """Choose the osu! difficulties to bring into ENSO, how their notes convert, and their names."""

    def __init__(self, parent, maps, app: App):
        super().__init__(parent)
        self.title("Choose difficulties")
        self.transient(parent.winfo_toplevel())
        self.app = app
        self.result = None
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Tick the difficulties to bring into ENSO, set how notes convert, and name them.",
                  style="Title.TLabel").grid(row=0, column=0, columnspan=6, sticky="w")
        ttk.Label(f, text="Notes become ENSO timings without shapes (long notes and flickers are made for you). "
                          "Press 'Notes…' to change how a difficulty converts. If you tick none, one empty difficulty is made.",
                  style="Hint.TLabel", wraplength=860).grid(row=1, column=0, columnspan=6, sticky="w", pady=(0, 8))
        for c, t in enumerate(("Use", "osu! difficulty", "Mode", "ENSO notes", "", "ENSO difficulty name")):
            ttk.Label(f, text=t).grid(row=2, column=c, sticky="w", padx=4)
        self.rows = []
        for i, m in enumerate(maps):
            r = 3 + i
            v = tk.BooleanVar(value=False)
            n = tk.StringVar(value=sanitize_difficulty_filename(m.version))
            opt = app.default_options()
            ttk.Checkbutton(f, variable=v).grid(row=r, column=0)
            ttk.Label(f, text=f"{m.version}  [{m.metadata.get('Creator', '')}]").grid(row=r, column=1, sticky="w", padx=4)
            mode = MODE_NAME.get(m.mode, "?") + (f" {m.keys}K" if m.mode == 3 else "")
            ttk.Label(f, text=mode).grid(row=r, column=2, sticky="w", padx=4)
            info = ttk.Label(f, text="", style="Hint.TLabel")
            info.grid(row=r, column=3, sticky="w", padx=4)
            row = {"map": m, "use": v, "name": n, "opt": opt, "info": info}
            ttk.Button(f, text="Notes…", command=lambda row=row: self.edit(row)).grid(row=r, column=4, padx=4)
            ttk.Entry(f, textvariable=n, width=22).grid(row=r, column=5, padx=4, pady=2)
            self.rows.append(row)
            self._update(row)
        bf = ttk.Frame(f)
        bf.grid(row=4 + len(maps), column=0, columnspan=6, sticky="e", pady=(10, 0))
        ttk.Button(bf, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(bf, text="Next", style="Accent.TButton", command=self.ok).pack(side="right", padx=6)
        self.grab_set()

    def _update(self, row):
        res = convert.convert(row["map"], row["opt"])
        row["info"].configure(text=f"{res.summary()}\n{describe(row['map'], row['opt'])}")

    def edit(self, row):
        same = [r for r in self.rows if r["map"].mode == row["map"].mode
                and (row["map"].mode != 3 or r["map"].keys == row["map"].keys)]
        dlg = NoteOptions(self, row["map"], row["opt"], len(same) > 1)
        self.wait_window(dlg)
        if dlg.result is None:
            return
        opt, to_all = dlg.result
        for r in (same if to_all else [row]):
            r["opt"] = convert.ConvertOptions(**vars(opt))
            self._update(r)

    def ok(self):
        sel = [(r["map"], sanitize_difficulty_filename(r["name"].get()), r["opt"]) for r in self.rows if r["use"].get()]
        names = [n for _, n, _ in sel]
        if len(set(names)) != len(names):
            messagebox.showerror("Duplicate name", "Two difficulties have the same name. Please make them different.",
                                 parent=self)
            return
        self.result = sel
        self.destroy()


class NoteOptions(tk.Toplevel):
    """How one osu! difficulty's notes become ENSO notes. Shows the note count live."""

    def __init__(self, parent, m, opt: convert.ConvertOptions, can_apply_all: bool):
        super().__init__(parent)
        self.title(f"Notes: {m.version}")
        self.transient(parent)
        self.m = m
        self.result = None
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        mode = MODE_NAME.get(m.mode, "?")
        ttk.Label(f, text=f"{m.version}  ({mode}{f' {m.keys}K' if m.mode == 3 else ''})",
                  style="Title.TLabel").pack(anchor="w")
        self.cols: list[tk.BooleanVar] = []
        self.hold = tk.StringVar(value=opt.hold)
        self.slider = tk.StringVar(value=opt.slider)
        self.spinner = tk.StringVar(value=opt.spinner)
        if m.mode == 3:
            cf = ttk.LabelFrame(f, text="Columns to use (1 = leftmost)", padding=PAD)
            cf.pack(fill="x", pady=(8, 0))
            for k in range(m.keys):
                v = tk.BooleanVar(value=opt.columns is None or k in opt.columns)
                n = sum(1 for h in m.hit_objects if h.column(m.keys) == k)
                ttk.Checkbutton(cf, text=f"{k + 1} ({n})", variable=v, command=self.refresh).grid(
                    row=k // 7, column=k % 7, sticky="w", padx=(0, 10))
                self.cols.append(v)
            bf = ttk.Frame(cf)
            bf.grid(row=99, column=0, columnspan=7, sticky="w", pady=(4, 0))
            ttk.Button(bf, text="All", command=lambda: self._set_cols(True)).pack(side="left")
            ttk.Button(bf, text="None", command=lambda: self._set_cols(False)).pack(side="left", padx=6)
            ttk.Label(cf, text="Notes from different columns at the same time become one ENSO note.",
                      style="Hint.TLabel").grid(row=100, column=0, columnspan=7, sticky="w")
            self._radios(f, "Hold notes", self.hold, HOLD_CHOICES)
        else:
            self._radios(f, SLIDER_NAME.get(m.mode, "Sliders"), self.slider, SLIDER_CHOICES)
            self._radios(f, SPINNER_NAME.get(m.mode, "Spinners"), self.spinner, SPINNER_CHOICES)
        mf = ttk.Frame(f)
        mf.pack(fill="x", pady=(8, 0))
        ttk.Label(mf, text="Merge notes closer than (ms)").pack(side="left")
        self.merge = tk.StringVar(value=str(opt.merge_ms))
        sb = ttk.Spinbox(mf, from_=0, to=200, increment=5, textvariable=self.merge, width=6, command=self.refresh)
        sb.pack(side="left", padx=6)
        sb.bind("<KeyRelease>", lambda e: self.refresh())
        self.flicks = opt.flicks_per_sec
        self.count = ttk.Label(f, text="", style="Ok.TLabel")
        self.count.pack(anchor="w", pady=(10, 0))
        self.all = tk.BooleanVar(value=False)
        if can_apply_all:
            same = f"{mode} {m.keys}K" if m.mode == 3 else mode
            ttk.Checkbutton(f, text=f"Use these settings for every {same} difficulty in this beatmap",
                            variable=self.all).pack(anchor="w", pady=(6, 0))
        bf = ttk.Frame(f)
        bf.pack(fill="x", pady=(10, 0))
        ttk.Button(bf, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(bf, text="OK", style="Accent.TButton", command=self.ok).pack(side="right", padx=6)
        self.refresh()
        self.grab_set()

    def _radios(self, parent, title, var, choices):
        lf = ttk.LabelFrame(parent, text=title, padding=PAD)
        lf.pack(fill="x", pady=(8, 0))
        for val, label in choices:
            ttk.Radiobutton(lf, text=label, value=val, variable=var, command=self.refresh).pack(anchor="w")

    def _set_cols(self, on: bool):
        for v in self.cols:
            v.set(on)
        self.refresh()

    def options(self) -> convert.ConvertOptions | None:
        try:
            merge = max(0, int(float(self.merge.get())))
        except ValueError:
            return None
        cols = None
        if self.cols:
            picked = [k for k, v in enumerate(self.cols) if v.get()]
            cols = None if len(picked) == len(self.cols) else picked
        return convert.ConvertOptions(columns=cols, hold=self.hold.get(), slider=self.slider.get(),
                                      spinner=self.spinner.get(), merge_ms=merge, flicks_per_sec=self.flicks)

    def refresh(self):
        opt = self.options()
        if opt is None:
            self.count.configure(text="Please enter a number of ms.", style="Warn.TLabel")
            return
        self.count.configure(text="Result: " + convert.convert(self.m, opt).summary(), style="Ok.TLabel")

    def ok(self):
        opt = self.options()
        if opt is None:
            messagebox.showerror("Input error", "Please check the ms value.", parent=self)
            return
        self.result = (opt, self.all.get())
        self.destroy()


# ====================================================================== tab 2
class EditLevelTab(ttk.Frame):
    def __init__(self, nb, app: App):
        super().__init__(nb)
        self.app = app
        top = ttk.Frame(self, padding=PAD)
        top.pack(fill="x")
        ttk.Label(top, text="Edit an existing level", style="Title.TLabel").pack(anchor="w")
        bf = ttk.Frame(top)
        bf.pack(anchor="w", pady=6)
        ttk.Button(bf, text="Open .ensz", command=self.open_ensz).pack(side="left")
        self.merge_btn = ttk.Button(bf, text="Add difficulties from another level…", command=self.merge, state="disabled")
        self.merge_btn.pack(side="left", padx=6)
        self.split_btn = ttk.Button(bf, text="Split difficulties…", command=self.split, state="disabled")
        self.split_btn.pack(side="left")
        self.src_label = ttk.Label(top, text="Charts (timings and shapes) are not changed here.",
                                   style="Hint.TLabel", wraplength=900)
        self.src_label.pack(anchor="w")
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.form = LevelForm(_scrollable(body), app, allow_audio_change=True)
        self.form.pack(fill="both", expand=True)
        bottom = ttk.Frame(self, padding=PAD)
        bottom.pack(fill="x")
        self.out_btn = ttk.Button(bottom, text="Export", style="Accent.TButton", command=self.output, state="disabled")
        self.out_btn.pack(side="right")
        self.intro_btn = ttk.Button(bottom, text="Description text", command=self.show_intro, state="disabled")
        self.intro_btn.pack(side="right", padx=6)

    def show_intro(self):
        if getattr(self.form, "level", None) is None or not self.form.collect():
            return
        from .intro_dialog import IntroDialog
        IntroDialog(self, self.app, self.form.level)

    def open_ensz(self):
        p = ask_open(self, "Choose an .ensz", ENSZ_TYPES)
        if not p:
            return
        try:
            lv = Level.from_ensz(_read(p))
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Could not read", str(e), parent=self)
            return
        self.form.load(lv)
        self.src_label.configure(text=f"Opened: {os.path.basename(p)}  (charts are not changed here)")
        for b in (self.out_btn, self.intro_btn, self.merge_btn, self.split_btn):
            b.configure(state="normal")

    def merge(self):
        from .merge_dialog import start_merge

        def merged(added):
            self.form._refresh_diffs()
            self.form.tree.selection_set(added[-1])
            self.form.tree.see(added[-1])
            messagebox.showinfo("Add difficulties", f"Added {len(added)} difficulties: {', '.join(added)}\n"
                                "Set the order with ▲▼ and export.", parent=self)
        start_merge(self, self.form, merged)

    def split(self):
        from .merge_dialog import start_split
        start_split(self, self.form, self.app)

    def output(self):
        if self.form.collect():
            self.app.export(self.form.level, self)


# ====================================================================== tab 4
class SettingsTab(ttk.Frame):
    def __init__(self, nb, app: App):
        super().__init__(nb)
        self.app = app
        s = app.settings
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        f.columnconfigure(1, weight=1)
        r = 0
        ttk.Label(f, text="Save folder").grid(row=r, column=0, sticky="w", pady=4)
        self.save_dir = tk.StringVar(value=s.save_dir)
        ttk.Entry(f, textvariable=self.save_dir).grid(row=r, column=1, sticky="we", padx=6)
        ttk.Button(f, text="Browse", command=self.browse).grid(row=r, column=2)
        r += 1
        ttk.Label(f, text="My mapper name").grid(row=r, column=0, sticky="w", pady=4)
        self.mapper = tk.StringVar(value=s.mapper)
        ttk.Entry(f, textvariable=self.mapper, width=24).grid(row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Label(f, text="Default values for new difficulties").grid(row=r, column=0, sticky="nw", pady=4)
        vf = ttk.Frame(f)
        vf.grid(row=r, column=1, sticky="w", padx=6)
        self.vals = {}
        for i, k in enumerate(DIFF_KEYS):
            ttk.Label(vf, text=DIFF_LABELS[k]).grid(row=i // 2, column=(i % 2) * 2, sticky="w", pady=1)
            v = tk.StringVar(value=str(s.diff_values.get(k, 5.0)))
            ttk.Spinbox(vf, from_=0, to=10, increment=0.5, textvariable=v, width=5).grid(
                row=i // 2, column=(i % 2) * 2 + 1, sticky="w", padx=(4, 16), pady=1)
            self.vals[k] = v
        r += 1
        ttk.Label(f, text="Max video size").grid(row=r, column=0, sticky="w", pady=4)
        self.maxh = tk.StringVar(value=str(s.max_height))
        ttk.Combobox(f, textvariable=self.maxh, values=["720", "1080", "1440", "2160"], width=6, state="readonly").grid(
            row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Label(f, text="Max video fps").grid(row=r, column=0, sticky="w", pady=4)
        self.maxfps = tk.StringVar(value=str(s.max_fps))
        ttk.Combobox(f, textvariable=self.maxfps, values=["30", "60", "120"], width=6, state="readonly").grid(
            row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Label(f, text="ENSO plays video on the CPU. Above 1080p it may stutter or drift out of sync on slower PCs.",
                  style="Hint.TLabel", wraplength=560, justify="left").grid(row=r, column=1, sticky="w", padx=6)
        r += 1
        self.open_folder = tk.BooleanVar(value=s.open_folder)
        ttk.Checkbutton(f, text="Open the folder after export", variable=self.open_folder).grid(
            row=r, column=1, sticky="w", padx=6, pady=4)
        r += 1
        ttk.Separator(f).grid(row=r, column=0, columnspan=3, sticky="we", pady=8)
        r += 1
        ttk.Label(f, text="Default note conversion for osu! beatmaps (you can change it per difficulty)",
                  style="Title.TLabel").grid(row=r, column=0, columnspan=3, sticky="w")
        r += 1
        self.slider = self._combo(f, r, "Sliders, drumrolls, juice streams", SLIDER_CHOICES, s.slider_mode)
        r += 1
        self.hold = self._combo(f, r, "mania hold notes", HOLD_CHOICES, s.hold_mode)
        r += 1
        self.spinner = self._combo(f, r, "Spinners, swells, banana showers", SPINNER_CHOICES, s.spinner_mode)
        r += 1
        ttk.Label(f, text="Flicks per second (spinner → flicker)").grid(row=r, column=0, sticky="w", pady=4)
        self.flick_rate = tk.StringVar(value=f"{s.spinner_flicks_per_sec:g}")
        ttk.Spinbox(f, from_=0.5, to=12, increment=0.5, textvariable=self.flick_rate, width=6).grid(
            row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Label(f, text="Merge notes closer than (ms)").grid(row=r, column=0, sticky="w", pady=4)
        self.merge = tk.StringVar(value=str(s.merge_ms))
        ttk.Spinbox(f, from_=0, to=200, increment=5, textvariable=self.merge, width=6).grid(
            row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Button(f, text="Save settings", style="Accent.TButton", command=self.save).grid(
            row=r, column=1, sticky="w", padx=6, pady=12)

    @staticmethod
    def _combo(f, r, label, choices, value):
        ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", pady=4)
        labels = [lab for _, lab in choices]
        cur = next((lab for v, lab in choices if v == value), labels[0])
        var = tk.StringVar(value=cur)
        ttk.Combobox(f, textvariable=var, values=labels, width=48, state="readonly").grid(row=r, column=1, sticky="w", padx=6)
        return var, choices

    @staticmethod
    def _value(pair):
        var, choices = pair
        return next(v for v, lab in choices if lab == var.get())

    def browse(self):
        d = filedialog.askdirectory(parent=self, initialdir=self.save_dir.get() or None)
        if d:
            self.save_dir.set(d)

    def save(self):
        s = self.app.settings
        try:
            vals = {k: float(v.get()) for k, v in self.vals.items()}
            flick_rate = float(self.flick_rate.get())
            merge = int(float(self.merge.get()))
        except ValueError:
            messagebox.showerror("Input error", "Please check the numbers.", parent=self)
            return
        if "enso" in self.mapper.get().lower():
            messagebox.showerror("Mapper name", "The game rejects names that contain 'enso'.", parent=self)
            return
        s.save_dir = self.save_dir.get().strip()
        s.mapper = self.mapper.get().strip()
        s.diff_values = vals
        s.spinner_flicks_per_sec = max(0.1, flick_rate)
        s.merge_ms = max(0, merge)
        s.slider_mode = self._value(self.slider)
        s.hold_mode = self._value(self.hold)
        s.spinner_mode = self._value(self.spinner)
        s.max_height = int(self.maxh.get())
        s.max_fps = int(self.maxfps.get())
        s.open_folder = self.open_folder.get()
        s.first_run = False
        try:
            s.save()
        except OSError as e:
            messagebox.showerror("Save failed", str(e), parent=self)
            return
        messagebox.showinfo("Settings", "Saved.", parent=self)


def _dpi_aware() -> None:
    """Sharp text on scaled Windows displays (125% etc.)."""
    if sys.platform != "win32":
        return
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


def main():
    _dpi_aware()
    App().mainloop()
