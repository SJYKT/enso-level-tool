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
from ..osu import TIMING_COLUMN, find_file, load_osu_source
from ..settings import Settings
from .common import PAD, Task, ask_open, open_folder, setup_style
from .level_form import DIFF_LABELS, LevelForm, add_video
from .rate_tab import RateTab
from .shapes_tab import ShapesTab

OSU_TYPES = [("osu! beatmap", "*.olz *.osz *.osu")]
ENSZ_TYPES = [("ENSO level", "*.ensz")]


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"ENSO Level Tool {__version__}")
        self.geometry("980x760")
        self.minsize(860, 620)
        setup_style(self)
        self.settings = Settings.load()
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=PAD, pady=PAD)
        self.nb = nb
        self.tab_new = NewLevelTab(nb, self)
        self.tab_edit = EditLevelTab(nb, self)
        self.tab_insert = InsertTab(nb, self)
        self.tab_shapes = ShapesTab(nb, self)
        self.tab_rate = RateTab(nb, self)
        self.tab_settings = SettingsTab(nb, self)
        nb.add(self.tab_new, text="  1. New level  ")
        nb.add(self.tab_edit, text="  2. Edit level  ")
        nb.add(self.tab_insert, text="  3. Insert chart  ")
        nb.add(self.tab_shapes, text="  4. Shapes  ")
        nb.add(self.tab_rate, text="  5. Rate  ")
        nb.add(self.tab_settings, text="  6. Settings  ")
        if self.settings.first_run:
            nb.select(self.tab_settings)
            self.after(300, lambda: messagebox.showinfo(
                "First run", "Please check the save folder and your mapper name first, then press 'Save settings'.", parent=self))

    def export(self, level: Level, parent) -> None:
        if not self.settings.save_dir:
            messagebox.showerror("Save folder", "Please choose a save folder in the Settings tab.", parent=parent)
            return

        def work(task):
            os.makedirs(self.settings.save_dir, exist_ok=True)
            return level.export_folder(self.settings.save_dir)

        def done(path):
            msg = f"Saved:\n{path}\n\nOpen the .ensz in the ENSO level editor and the .olz in osu!."
            if any(c.solo_count for c in level.diffs.values()):
                msg += "\n\nSome timings have no shape yet. To play it in the game, assign shapes in the ENSO level editor and export."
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


# ====================================================================== 탭 1
class NewLevelTab(ttk.Frame):
    def __init__(self, nb, app: App):
        super().__init__(nb)
        self.app = app
        top = ttk.Frame(self, padding=PAD)
        top.pack(fill="x")
        ttk.Label(top, text="What do you want to start from?", style="Title.TLabel").pack(anchor="w")
        bf = ttk.Frame(top)
        bf.pack(anchor="w", pady=6)
        ttk.Button(bf, text="osu! beatmap (.olz / .osz)", command=self.from_osu).pack(side="left", padx=(0, 6))
        ttk.Button(bf, text="mp4 video", command=self.from_mp4).pack(side="left", padx=6)
        ttk.Button(bf, text="Audio file", command=self.from_audio).pack(side="left", padx=6)
        self.src_label = ttk.Label(top, text="", style="Hint.TLabel")
        self.src_label.pack(anchor="w")
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.form = LevelForm(_scrollable(body), app, allow_audio_change=True)
        self.form.pack(fill="both", expand=True)
        self.form_visible = False
        bottom = ttk.Frame(self, padding=PAD)
        bottom.pack(fill="x")
        self.out_btn = ttk.Button(bottom, text="Export", style="Accent.TButton", command=self.output, state="disabled")
        self.out_btn.pack(side="right")
        ttk.Label(bottom, text="Export creates a 'Title_date_time' folder in the save folder with the .ensz, .olz and audio.",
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
            messagebox.showerror("Could not read", "The audio and image are needed, so please pick an .olz/.osz file instead of a single .osu.", parent=self)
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
                                  default_values=self.app.settings.diff_values, audio_duration_ms=dur)

        def done(level: Level):
            if level.bg and "colors" in level.needs_check:
                from ..colors import suggest_colors
                level.colors = suggest_colors(level.bg.data)
            self._show(level, f"Source file: {os.path.basename(p)}")
            vid = (selected[0][0] if selected else maps[0]).video
            if vid:
                vk = find_file(files, vid[0])
                if vk and messagebox.askyesno("Video", f"The beatmap has a video ({vid[0]}). Convert it to ogv and add it?", parent=self):
                    tmp = os.path.join(tempfile.mkdtemp(), os.path.basename(vk))
                    with open(tmp, "wb") as f:
                        f.write(files[vk])
                    add_video(self, level, tmp, self.app.settings, on_done=self.form._video_added, osu_offset_ms=vid[1])
        Task(self, "Reading beatmap", work, done)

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
        Task(self, "Processing mp4", work, lambda lv: self._show(lv, f"Source file: {os.path.basename(p)} (sound → mp3, picture → ogv)"),
             determinate=True)

    def from_audio(self):
        p = ask_open(self, "Choose an audio file", [("Audio", "*.mp3 *.ogg *.wav *.opus")])
        if not p:
            return
        st = self.app.settings
        audio = MediaFile(os.path.basename(p), _read(p))
        lv = Level.from_audio(audio, title=os.path.splitext(os.path.basename(p))[0], mapper=st.mapper,
                              default_values=st.diff_values, audio_duration_ms=media.audio_duration_ms(p))
        self._show(lv, f"Source file: {os.path.basename(p)}")

    def output(self):
        if self.form.collect():
            self.app.export(self.form.level, self)


def sanitize_audio_name(s: str) -> str:
    out = "".join("_" if c in '\\/:*?"<>|' else c for c in s).strip()
    return out[:60] or "audio"


class DiffPicker(tk.Toplevel):
    """osu! 비트맵에서 ENSO로 가져올 난이도 고르기 + 이름 정하기."""

    def __init__(self, parent, maps):
        super().__init__(parent)
        self.title("Choose difficulties to import")
        self.transient(parent.winfo_toplevel())
        self.result = None
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Tick the difficulties to import into ENSO and name them.", style="Title.TLabel").grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Label(f, text="Column 1 notes of each ticked difficulty become timings without shapes. If you tick none, one empty difficulty is created.",
                  style="Hint.TLabel").grid(row=1, column=0, columnspan=4, sticky="w", pady=(0, 8))
        for c, t in enumerate(("Import", "osu! difficulty", "Column 1 notes", "ENSO difficulty name")):
            ttk.Label(f, text=t).grid(row=2, column=c, sticky="w", padx=4)
        self.rows = []
        for i, m in enumerate(maps):
            v = tk.BooleanVar(value=False)
            n = tk.StringVar(value=sanitize_difficulty_filename(m.version))
            ttk.Checkbutton(f, variable=v).grid(row=3 + i, column=0)
            warn = "" if m.mode == 3 else "  (not mania)"
            ttk.Label(f, text=f"{m.version}{warn}  [{m.metadata.get('Creator', '')}]").grid(row=3 + i, column=1, sticky="w", padx=4)
            ttk.Label(f, text=str(len(m.column_times(TIMING_COLUMN)))).grid(row=3 + i, column=2, padx=4)
            ttk.Entry(f, textvariable=n, width=22).grid(row=3 + i, column=3, padx=4, pady=2)
            self.rows.append((m, v, n))
        bf = ttk.Frame(f)
        bf.grid(row=4 + len(maps), column=0, columnspan=4, sticky="e", pady=(10, 0))
        ttk.Button(bf, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(bf, text="Next", style="Accent.TButton", command=self.ok).pack(side="right", padx=6)
        self.grab_set()

    def ok(self):
        sel = [(m, sanitize_difficulty_filename(n.get())) for m, v, n in self.rows if v.get()]
        names = [n for _, n in sel]
        if len(set(names)) != len(names):
            messagebox.showerror("Duplicate name", "Two difficulties have the same name. Please make them different.", parent=self)
            return
        self.result = sel
        self.destroy()


# ====================================================================== 탭 2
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
        self.olz_btn = ttk.Button(bf, text="Also open the .olz from the same folder (optional)", command=self.open_olz, state="disabled")
        self.olz_btn.pack(side="left", padx=6)
        self.src_label = ttk.Label(top, text="Charts (timings and shapes) are not changed here. If you also open the .olz, its osu! timing points (BPM changes etc.) are kept in the exported .olz.",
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
        self.src_label.configure(text=f"Opened: {os.path.basename(p)}")
        self.out_btn.configure(state="normal")
        self.olz_btn.configure(state="normal")

    def open_olz(self):
        p = ask_open(self, "Choose an .olz", OSU_TYPES)
        if not p:
            return
        try:
            maps, _ = load_osu_source(p)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Could not read", str(e), parent=self)
            return
        lv = self.form.level
        n = 0
        for m in maps:
            name = sanitize_difficulty_filename(m.version)
            if name in lv.diffs:
                lv.osu_templates[name] = m
                n += 1
        messagebox.showinfo(".olz", f"The osu! settings of {n} difficulties will be kept. (Charts come from the .ensz)", parent=self)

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
        ttk.Label(f, text="Insert a chart edited in osu! into a level", style="Title.TLabel").pack(anchor="w")
        pf = ttk.Frame(f)
        pf.pack(fill="x", pady=6)
        ttk.Button(pf, text="1) Choose .ensz", command=self.pick_ensz).grid(row=0, column=0, sticky="w")
        self.ensz_label = ttk.Label(pf, text="", style="Hint.TLabel")
        self.ensz_label.grid(row=0, column=1, sticky="w", padx=8)
        ttk.Button(pf, text="2) Choose .olz", command=self.pick_olz).grid(row=1, column=0, sticky="w", pady=4)
        self.olz_label = ttk.Label(pf, text="", style="Hint.TLabel")
        self.olz_label.grid(row=1, column=1, sticky="w", padx=8)
        self.audio_label = ttk.Label(f, text="", style="Warn.TLabel")
        self.audio_label.pack(anchor="w")

        self.grid_frame = ttk.LabelFrame(f, text="Match difficulties", padding=PAD)
        self.grid_frame.pack(fill="x", pady=6)
        ttk.Label(self.grid_frame, text="After you choose both files, each osu! difficulty is listed here.", style="Hint.TLabel").grid(row=0, column=0)
        self.row_widgets = []

        rf = ttk.LabelFrame(f, text="Preview", padding=PAD)
        rf.pack(fill="both", expand=True)
        self.report = tk.Text(rf, height=10, wrap="word", relief="flat")
        self.report.pack(fill="both", expand=True)
        self.report.configure(state="disabled")
        bf = ttk.Frame(f)
        bf.pack(fill="x", pady=(6, 0))
        self.out_btn = ttk.Button(bf, text="Export", style="Accent.TButton", command=self.output, state="disabled")
        self.out_btn.pack(side="right")
        self.prev_btn = ttk.Button(bf, text="Preview", command=self.do_preview, state="disabled")
        self.prev_btn.pack(side="right", padx=6)
        ttk.Label(bf, text="Shapes whose timings barely moved are kept. Changed shapes become timings without shapes.",
                  style="Hint.TLabel").pack(side="left")
        self.ensz_path = self.olz_path = ""

    def pick_ensz(self):
        p = ask_open(self, "Choose an .ensz", ENSZ_TYPES)
        if p:
            try:
                self.level = Level.from_ensz(_read(p))
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Could not read", str(e), parent=self)
                return
            self.ensz_path = p
            names = ", ".join(self.level.diffs)
            self.ensz_label.configure(text=f"{os.path.basename(p)}  (difficulties: {names})")
            self._rebuild()

    def pick_olz(self):
        p = ask_open(self, "Choose an .olz", OSU_TYPES)
        if p:
            try:
                self.maps, self.files = load_osu_source(p)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Could not read", str(e), parent=self)
                return
            self.olz_path = p
            self.olz_label.configure(text=f"{os.path.basename(p)}  ({len(self.maps)} osu! difficulties)")
            self._rebuild()

    def _rebuild(self):
        for w in self.grid_frame.winfo_children():
            w.destroy()
        self.row_widgets = []
        if not (self.level and self.maps):
            return
        same = audio_matches(self.level, self.files, self.maps)
        self.audio_label.configure(
            text="" if same in (True, None) else "Warning: the .olz audio differs from the .ensz audio. It may be a different song or the audio was replaced. Timings may be off.")
        for c, t in enumerate(("osu! difficulty", "Column 1 notes", "ENSO difficulty name", "Insert into", "Redo all shapes")):
            ttk.Label(self.grid_frame, text=t).grid(row=0, column=c, sticky="w", padx=4)
        options = [f"Existing: {n}" for n in self.level.diffs] + ["New difficulty", "Skip"]
        for i, r in enumerate(default_rows(self.level, self.maps)):
            name = tk.StringVar(value=r.name)
            target = tk.StringVar(value=f"Existing: {r.target}" if r.target != NEW else "New difficulty")
            fresh = tk.BooleanVar(value=False)
            ttk.Label(self.grid_frame, text=r.osu.version).grid(row=i + 1, column=0, sticky="w", padx=4)
            ttk.Label(self.grid_frame, text=str(len(r.osu.column_times()))).grid(row=i + 1, column=1, padx=4)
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
            tgt = SKIP if t == "Skip" else NEW if t == "New difficulty" else t.split(": ", 1)[1]
            rows.append(Row(osu, sanitize_difficulty_filename(name.get()), tgt, fresh.get()))
        return rows

    def do_preview(self):
        rows = self._rows()
        reps = insert_preview(self.level, rows, self.app.settings.tolerance_ms)
        lines = []
        for r in rows:
            if r.target == SKIP:
                lines.append(f"• {r.osu.version}: skipped")
                continue
            rep = reps[r.name]
            where = "new difficulty" if r.target == NEW else f"existing '{r.target}'"
            lines.append(f"• {r.osu.version} → {r.name} ({where}): {rep.summary()}")
            if rep.many_changes and not r.fresh:
                lines.append("    Many changes. Only shapes that still fit are kept. To redo every shape, tick 'Redo all shapes'.")
        untouched = [n for n in self.level.diffs if n not in {r.target for r in rows}]
        if untouched:
            lines.append(f"• ENSO difficulties left as they are: {', '.join(untouched)}")
        self.report.configure(state="normal")
        self.report.delete("1.0", "end")
        self.report.insert("1.0", "\n".join(lines))
        self.report.configure(state="disabled")

    def output(self):
        rows = self._rows()
        if all(r.target == SKIP for r in rows):
            messagebox.showinfo("Insert chart", "There is no difficulty to insert.", parent=self)
            return
        try:
            insert_apply(self.level, rows, self.app.settings.tolerance_ms, self.app.settings.diff_values)
        except ValueError as e:
            messagebox.showerror("Please check", str(e), parent=self)
            return
        level = self.level
        self.app.export(level, self)
        # 같은 레벨을 두 번 넣지 않도록 다시 고르게 한다
        self.level = None
        self.ensz_label.configure(text="(After exporting, choose the .ensz in the new folder again)")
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
        ttk.Label(f, text="Shape keep tolerance (ms)").grid(row=r, column=0, sticky="w", pady=4)
        self.tol = tk.StringVar(value=str(s.tolerance_ms))
        ttk.Spinbox(f, from_=5, to=300, increment=5, textvariable=self.tol, width=6).grid(row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Label(f, text="Max video size").grid(row=r, column=0, sticky="w", pady=4)
        self.maxh = tk.StringVar(value=str(s.max_height))
        ttk.Combobox(f, textvariable=self.maxh, values=["720", "1080", "1440", "2160"], width=6, state="readonly").grid(row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Label(f, text="Max video fps").grid(row=r, column=0, sticky="w", pady=4)
        self.maxfps = tk.StringVar(value=str(s.max_fps))
        ttk.Combobox(f, textvariable=self.maxfps, values=["30", "60", "120"], width=6, state="readonly").grid(row=r, column=1, sticky="w", padx=6)
        r += 1
        ttk.Label(f, text="ENSO plays video on the CPU. Above 1080p it may stutter or drift out of sync on slower PCs.",
                  style="Hint.TLabel", wraplength=560, justify="left").grid(row=r, column=1, sticky="w", padx=6)
        r += 1
        self.open_folder = tk.BooleanVar(value=s.open_folder)
        ttk.Checkbutton(f, text="Open the folder after export", variable=self.open_folder).grid(row=r, column=1, sticky="w", padx=6, pady=4)
        r += 1
        ttk.Button(f, text="Save settings", style="Accent.TButton", command=self.save).grid(row=r, column=1, sticky="w", padx=6, pady=12)

    def browse(self):
        d = filedialog.askdirectory(parent=self, initialdir=self.save_dir.get() or None)
        if d:
            self.save_dir.set(d)

    def save(self):
        s = self.app.settings
        try:
            vals = {k: float(v.get()) for k, v in self.vals.items()}
            tol = int(self.tol.get())
        except ValueError:
            messagebox.showerror("Input error", "Please check the numbers.", parent=self)
            return
        if "enso" in self.mapper.get().lower():
            messagebox.showerror("Mapper name", "The game rejects names that contain 'enso'.", parent=self)
            return
        s.save_dir = self.save_dir.get().strip()
        s.mapper = self.mapper.get().strip()
        s.diff_values = vals
        s.tolerance_ms = tol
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


def main():
    from .. import winput
    winput.set_dpi_aware()
    App().mainloop()
