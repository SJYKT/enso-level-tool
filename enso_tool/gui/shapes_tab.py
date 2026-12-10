"""5번 탭: 내 커스텀 도형 + ENSO 위에 뜨는 오버레이."""
from __future__ import annotations

import os
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from .. import winput
from ..chart import EnsoChart
from ..level import Level
from ..settings import shapes_path
from ..shapes import CustomShape, ShapeLibrary, shapes_from_chart
from .common import PAD, ask_open

GRID = 8
EP = 24   # 편집 캔버스 여백 (점 번호가 잘리지 않게)
BG = "#1E1E24"
LINE = "#5BA5FF"
PT = "#FFD93B"
LAST = "#33CCFF"


def draw_shape(cv: tk.Canvas, shape: CustomShape, size: int, pad: int = 4, numbers=False, r=3) -> None:
    """작은 미리보기/큰 편집 캔버스 공용 그리기."""
    s = size - 2 * pad
    pts = [(pad + x * s, pad + y * s) for x, y in shape.points]
    if len(pts) >= 2:
        flat = [c for p in pts for c in p]
        if shape.closed and len(pts) >= 3:
            flat += list(pts[0])
        cv.create_line(*flat, fill=LINE, width=2 if r < 5 else 3)
    for i, (x, y) in enumerate(pts):
        col = LAST if (i == len(pts) - 1 and not shape.closed) else PT
        cv.create_oval(x - r, y - r, x + r, y + r, fill=col, outline="")
        if numbers:
            cv.create_text(x + r + 6, y + r + 4, text=str(i + 1), fill="white", font=("TkDefaultFont", 10, "bold"))


class ShapesTab(ttk.Frame):
    def __init__(self, nb, app):
        super().__init__(nb)
        self.app = app
        self.lib = ShapeLibrary.load(shapes_path())
        from ..automap import preset_shapes, PRESETS
        st = app.settings
        if st.presets_added and not st.presets_seeded:      # v0.6 에 넣은 것들
            st.presets_seeded = ["TriInv", "M", "Star5", "ZigZag5", "Star6", "Hexagon"]
        todo = [s for s, (key, *_r) in zip(preset_shapes(), PRESETS) if key not in st.presets_seeded]
        if todo:        # 추천 도형(▽, M, 별, 지그재그5, 육각별, 육각형, S)을 내 도형에 한 번씩
            have = {(s.closed, tuple(map(tuple, s.points))) for s in self.lib.shapes}
            for s in todo:
                if (s.closed, tuple(map(tuple, s.points))) not in have:
                    s.name = self.lib.unique_name(s.name)
                    self.lib.shapes.append(s)
            try:
                self.lib.save()
                st.presets_added = True
                st.presets_seeded = [key for key, *_r in PRESETS]
                st.save()
            except OSError:
                pass
        self.overlay: Overlay | None = None
        self.editing: int | None = None          # 목록에서 고친 도형 번호 (None = 새 도형)
        self.points: list[list[float]] = []
        self.drag: int | None = None

        left = ttk.Frame(self, padding=PAD)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="내 도형", style="Title.TLabel").pack(anchor="w")
        cols = ("notes", "closed", "overlay")
        self.tree = ttk.Treeview(left, columns=cols, show="tree headings", height=16, selectmode="browse")
        self.tree.heading("#0", text="이름")
        self.tree.heading("notes", text="노트")
        self.tree.heading("closed", text="닫힘")
        self.tree.heading("overlay", text="오버레이")
        self.tree.column("#0", width=180)
        for c, w in (("notes", 50), ("closed", 50), ("overlay", 70)):
            self.tree.column(c, width=w, anchor="center")
        self.tree.pack(fill="y", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.on_select())
        self.tree.bind("<Double-1>", lambda e: self.rename())

        b = ttk.Frame(left)
        b.pack(fill="x", pady=4)
        for i, (t, fn) in enumerate([
            ("이름 바꾸기", self.rename), ("삭제", self.delete), ("▲", lambda: self.move(-1)), ("▼", lambda: self.move(1)),
            ("오버레이 표시 켜기/끄기", self.toggle_overlay_flag), ("ensz/enso에서 가져오기", self.import_from_file),
        ]):
            ttk.Button(b, text=t, command=fn).grid(row=i // 4 if i < 4 else i - 3, column=i % 4 if i < 4 else 0,
                                                   columnspan=1 if i < 4 else 4, sticky="we", padx=1, pady=1)
        tf = ttk.Frame(left)
        tf.pack(fill="x", pady=(2, 0))
        ttk.Label(tf, text="변형본 만들기:").pack(side="left")
        for t, fn in (("좌우", "flipped_x"), ("상하", "flipped_y"), ("90°", "rotated"), ("역순", "reversed")):
            ttk.Button(tf, text=t, width=5, command=lambda fn=fn: self.variant(fn)).pack(side="left", padx=1)

        right = ttk.Frame(self, padding=PAD)
        right.pack(side="left", fill="both", expand=True)
        self.title_lbl = ttk.Label(right, text="새 도형 그리기", style="Title.TLabel")
        self.title_lbl.pack(anchor="w")
        ttk.Label(right, text="왼쪽 클릭: 점 추가 · 점 끌기: 옮기기 · 오른쪽 클릭: 마지막 점 지우기. "
                              "점 순서 = ENSO에서 노트를 치는 순서예요.", style="Hint.TLabel", wraplength=520).pack(anchor="w")
        self.size = 360
        self.cv = tk.Canvas(right, width=self.size, height=self.size, bg=BG, highlightthickness=1,
                            highlightbackground="#888")
        self.cv.pack(anchor="w", pady=6)
        self.cv.bind("<Button-1>", self.on_press)
        self.cv.bind("<B1-Motion>", self.on_drag)
        self.cv.bind("<ButtonRelease-1>", lambda e: setattr(self, "drag", None))
        self.cv.bind("<Button-3>", lambda e: self.undo())
        opt = ttk.Frame(right)
        opt.pack(anchor="w")
        self.closed = tk.BooleanVar(value=False)
        self.snap = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt, text="닫힌 도형 (끝점이 첫 점으로 돌아옴)", variable=self.closed,
                        command=self.redraw).pack(side="left")
        ttk.Checkbutton(opt, text=f"격자에 맞추기 ({GRID}칸)", variable=self.snap).pack(side="left", padx=10)
        self.info = ttk.Label(right, text="", style="Hint.TLabel", wraplength=520)
        self.info.pack(anchor="w", pady=4)
        eb = ttk.Frame(right)
        eb.pack(anchor="w")
        ttk.Button(eb, text="저장", style="Accent.TButton", command=self.save_current).pack(side="left")
        ttk.Button(eb, text="새로 저장 (복사본)", command=lambda: self.save_current(as_new=True)).pack(side="left", padx=4)
        ttk.Button(eb, text="모두 지우기", command=self.clear).pack(side="left", padx=4)
        ttk.Button(eb, text="새 도형", command=self.new_shape).pack(side="left", padx=4)

        ov = ttk.LabelFrame(right, text="ENSO 오버레이", padding=PAD)
        ov.pack(fill="x", pady=(14, 0))
        self.ov_btn = ttk.Button(ov, text="오버레이 ON", style="Accent.TButton", command=self.toggle_overlay)
        self.ov_btn.pack(side="left")
        ttk.Button(ov, text="위치 맞추기", command=self.calibrate).pack(side="left", padx=6)
        self.calib_lbl = ttk.Label(ov, text="", style="Hint.TLabel")
        self.calib_lbl.pack(side="left", padx=6)
        ttk.Label(right, text="쓰는 법: ENSO 에디터에서 인스펙터 도형을 Custom으로 맞추고 → 노트를 선택하고 → "
                              "오버레이에서 도형을 누르면 돼요. 버튼의 '노트 N'이 선택할 노트 수예요.",
                  style="Hint.TLabel", wraplength=520).pack(anchor="w", pady=(6, 0))
        rf = ttk.LabelFrame(right, text="도형 복구", padding=PAD)
        rf.pack(fill="x", pady=(14, 0))
        ttk.Button(rf, text="도형 복구…", command=self.open_restore).pack(side="left")
        ttk.Label(rf, text="ENSO 에디터에서 열었다가 기본 도형으로 바뀐 커스텀 도형을 되돌려요.",
                  style="Hint.TLabel", wraplength=380).pack(side="left", padx=8)
        self.refresh_list()
        self.refresh_calib()
        self.redraw()

    # 목록 ----------------------------------------------------------------
    def refresh_list(self, select: int | None = None):
        self.tree.delete(*self.tree.get_children())
        for i, s in enumerate(self.lib.shapes):
            self.tree.insert("", "end", iid=str(i), text=s.name,
                             values=(s.notes, "○" if s.closed else "", "표시" if s.overlay else ""))
        if select is not None and 0 <= select < len(self.lib.shapes):
            self.tree.selection_set(str(select))
            self.tree.see(str(select))
        if self.overlay:
            self.overlay.rebuild()

    def selected(self) -> int | None:
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def on_select(self):
        i = self.selected()
        if i is None:
            return
        s = self.lib.shapes[i]
        self.editing = i
        self.points = [list(p) for p in s.points]
        self.closed.set(s.closed)
        self.title_lbl.configure(text=f"고치는 중: {s.name}")
        self.redraw()

    def persist(self, select=None):
        try:
            self.lib.save()
        except OSError as e:
            messagebox.showerror("저장 실패", str(e), parent=self)
        self.refresh_list(select)

    def rename(self):
        i = self.selected()
        if i is None:
            return
        s = self.lib.shapes[i]
        name = simpledialog.askstring("이름 바꾸기", "도형 이름:", initialvalue=s.name, parent=self)
        if name and name.strip():
            s.name = name.strip()
            self.persist(i)
            self.title_lbl.configure(text=f"고치는 중: {s.name}")

    def delete(self):
        i = self.selected()
        if i is None:
            return
        if not messagebox.askyesno("삭제", f"'{self.lib.shapes[i].name}' 도형을 지울까요?", parent=self):
            return
        del self.lib.shapes[i]
        self.new_shape()
        self.persist()

    def move(self, d):
        i = self.selected()
        if i is None or not (0 <= i + d < len(self.lib.shapes)):
            return
        sh = self.lib.shapes
        sh[i], sh[i + d] = sh[i + d], sh[i]
        self.editing = i + d
        self.persist(i + d)

    def toggle_overlay_flag(self):
        i = self.selected()
        if i is None:
            return
        self.lib.shapes[i].overlay = not self.lib.shapes[i].overlay
        self.persist(i)

    def variant(self, fn):
        i = self.selected()
        if i is None:
            messagebox.showinfo("변형본", "왼쪽 목록에서 도형을 먼저 골라 주세요.", parent=self)
            return
        v = getattr(self.lib.shapes[i], fn)()
        v.name = self.lib.unique_name(v.name)
        self.lib.shapes.insert(i + 1, v)
        self.persist(i + 1)
        self.on_select()

    def import_from_file(self):
        p = ask_open(self, "도형을 가져올 채보", [("ENSO 레벨/채보", "*.ensz *.enso")])
        if not p:
            return
        try:
            found: list[CustomShape] = []
            if p.lower().endswith(".ensz"):
                with open(p, "rb") as f:
                    lv = Level.from_ensz(f.read())
                for name, c in lv.diffs.items():
                    for s in shapes_from_chart(c):
                        s.name = f"{name} {s.name}"
                        found.append(s)
            else:
                with open(p, encoding="utf-8-sig") as f:
                    found = shapes_from_chart(EnsoChart.parse(f.read()))
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("읽기 실패", str(e), parent=self)
            return
        if not found:
            messagebox.showinfo("가져오기", "이 파일에는 그려 둔 도형이 없어요.", parent=self)
            return
        dlg = ImportPicker(self, found, os.path.basename(p))
        self.wait_window(dlg)
        if not dlg.result:
            return
        for s in dlg.result:
            s.name = self.lib.unique_name(s.name)
            s.overlay = False
            self.lib.shapes.append(s)
        self.persist(len(self.lib.shapes) - 1)
        messagebox.showinfo("가져오기", f"{len(dlg.result)}개를 가져왔어요. 이름을 바꾸고 '오버레이 표시'를 켜서 쓰세요.",
                            parent=self)

    # 편집 캔버스 ----------------------------------------------------------
    def _norm(self, e) -> list[float]:
        pad = EP
        s = self.size - 2 * pad
        x = min(1.0, max(0.0, (e.x - pad) / s))
        y = min(1.0, max(0.0, (e.y - pad) / s))
        if self.snap.get():
            x, y = round(x * GRID) / GRID, round(y * GRID) / GRID
        return [round(x, 4), round(y, 4)]

    def _hit(self, e) -> int | None:
        pad = EP
        s = self.size - 2 * pad
        for i, (x, y) in enumerate(self.points):
            if abs(pad + x * s - e.x) < 9 and abs(pad + y * s - e.y) < 9:
                return i
        return None

    def on_press(self, e):
        h = self._hit(e)
        if h is not None:
            self.drag = h
            return
        self.points.append(self._norm(e))
        self.drag = len(self.points) - 1
        self.redraw()

    def on_drag(self, e):
        if self.drag is not None and self.drag < len(self.points):
            self.points[self.drag] = self._norm(e)
            self.redraw()

    def undo(self):
        if self.points:
            self.points.pop()
            self.redraw()

    def clear(self):
        self.points = []
        self.redraw()

    def new_shape(self):
        self.editing = None
        self.points = []
        self.closed.set(False)
        self.tree.selection_remove(self.tree.selection())
        self.title_lbl.configure(text="새 도형 그리기")
        self.redraw()

    def current(self) -> CustomShape:
        return CustomShape("", [list(p) for p in self.points], self.closed.get())

    def redraw(self):
        cv = self.cv
        cv.delete("all")
        pad = EP
        s = self.size - 2 * pad
        for k in range(GRID + 1):
            c = pad + k * s / GRID
            col = "#3A3A44" if k not in (0, GRID // 2, GRID) else "#55555F"
            cv.create_line(pad, c, pad + s, c, fill=col)
            cv.create_line(c, pad, c, pad + s, fill=col)
        sh = self.current()
        draw_shape(cv, sh, self.size, pad=pad, numbers=True, r=7)
        if not sh.points:
            self.info.configure(text="점을 찍어 주세요.", style="Hint.TLabel")
            return
        probs = sh.problems()
        txt = f"점 {len(sh.points)}개 → ENSO에서 노트 {sh.notes}개를 선택해서 쓰는 도형이에요."
        if not sh.closed:
            txt += " (마지막 파란 점은 노트가 아닌 끝점)"
        if probs:
            txt += "\n⚠ " + "\n⚠ ".join(probs)
        self.info.configure(text=txt, style="Warn.TLabel" if probs else "Ok.TLabel")

    def save_current(self, as_new=False):
        sh = self.current()
        hard = [p for p in sh.problems() if "가까워요" not in p]
        if hard:
            messagebox.showerror("저장할 수 없어요", hard[0], parent=self)
            return
        if self.editing is None or as_new:
            base = self.lib.shapes[self.editing].name if self.editing is not None else f"도형 {len(self.lib.shapes) + 1}"
            name = simpledialog.askstring("저장", "도형 이름:", initialvalue=self.lib.unique_name(base), parent=self)
            if not name or not name.strip():
                return
            sh.name = self.lib.unique_name(name.strip())
            self.lib.shapes.append(sh)
            self.editing = len(self.lib.shapes) - 1
        else:
            old = self.lib.shapes[self.editing]
            old.points, old.closed = sh.points, sh.closed
        self.persist(self.editing)
        self.title_lbl.configure(text=f"고치는 중: {self.lib.shapes[self.editing].name}")

    # 오버레이 -------------------------------------------------------------
    def refresh_calib(self):
        msg = winput.check_calibration(self.app.settings.calibration)
        self.calib_lbl.configure(text="위치 맞추기 완료" if not msg else "위치 맞추기가 필요해요",
                                 style="Ok.TLabel" if not msg else "Warn.TLabel")

    def open_restore(self):
        from .restore_dialog import RestoreDialog
        RestoreDialog(self, self.app)

    def toggle_overlay(self):
        if self.overlay:
            self.overlay.close()
            return
        if not winput.IS_WIN:
            messagebox.showinfo("오버레이", "오버레이는 Windows에서만 동작해요.", parent=self)
        self.overlay = Overlay(self)
        self.ov_btn.configure(text="오버레이 OFF")

    def overlay_closed(self):
        self.overlay = None
        self.ov_btn.configure(text="오버레이 ON")

    def calibrate(self):
        dlg = Calibrator(self)
        self.wait_window(dlg)
        self.refresh_calib()


class ImportPicker(tk.Toplevel):
    def __init__(self, parent, shapes: list[CustomShape], src: str):
        super().__init__(parent)
        self.title(f"도형 가져오기 - {src}")
        self.transient(parent.winfo_toplevel())
        self.result: list[CustomShape] | None = None
        ttk.Label(self, text="가져올 도형을 고르세요 (같은 모양은 하나만 보여요).", padding=PAD).pack(anchor="w")
        outer = ttk.Frame(self)
        outer.pack(fill="both", expand=True)
        cv = tk.Canvas(outer, width=640, height=420, highlightthickness=0)
        sb = ttk.Scrollbar(outer, orient="vertical", command=cv.yview)
        inner = ttk.Frame(cv)
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.create_window((0, 0), window=inner, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.vars = []
        for i, s in enumerate(shapes):
            f = ttk.Frame(inner, padding=4)
            f.grid(row=i // 4, column=i % 4, sticky="n")
            c = tk.Canvas(f, width=110, height=110, bg=BG, highlightthickness=0)
            c.pack()
            draw_shape(c, s, 110, pad=8)
            v = tk.BooleanVar(value=False)
            ttk.Checkbutton(f, text=f"{s.name[:16]}\n노트 {s.notes}{' · 닫힘' if s.closed else ''}",
                            variable=v).pack()
            self.vars.append((v, s))
        bf = ttk.Frame(self, padding=PAD)
        bf.pack(fill="x")
        ttk.Button(bf, text="가져오기", style="Accent.TButton", command=self.ok).pack(side="right")
        ttk.Button(bf, text="취소", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(bf, text="모두 선택", command=lambda: [v.set(True) for v, _ in self.vars]).pack(side="left")
        self.grab_set()

    def ok(self):
        self.result = [s for v, s in self.vars if v.get()]
        self.destroy()


class Calibrator(tk.Toplevel):
    """마우스를 올리고 F8을 눌러 위치를 하나씩 저장한다."""

    def __init__(self, tab: ShapesTab):
        super().__init__(tab)
        self.tab = tab
        self.title("위치 맞추기")
        self.attributes("-topmost", True)
        self.resizable(False, False)
        self.step = -1
        self.data: dict = {}
        self.was_down = False
        ttk.Label(self, padding=12, wraplength=440, justify="left", text=(
            "1. ENSO 레벨 에디터에서 인스펙터 도형을 Custom으로 맞춰요.\n"
            "2. 노트 3개를 선택하고 D 키를 눌러 커스텀 도형 창을 열어요. (점은 찍지 마세요)\n"
            "3. 아래 '시작'을 누르고, 안내하는 곳에 마우스를 올린 채 F8을 눌러요. 4번 반복해요.\n"
            "ENSO 창 크기를 바꾸면 다시 맞춰 주세요.")).pack(anchor="w")
        self.lbl = ttk.Label(self, text="", style="Title.TLabel", padding=(12, 0, 12, 8), wraplength=440)
        self.lbl.pack(anchor="w")
        bf = ttk.Frame(self, padding=8)
        bf.pack(fill="x")
        self.start_btn = ttk.Button(bf, text="시작", style="Accent.TButton", command=self.start)
        self.start_btn.pack(side="right")
        ttk.Button(bf, text="닫기", command=self.destroy).pack(side="right", padx=4)

    def start(self):
        try:
            self.hwnd = winput.find_enso_window()
        except winput.InputError as e:
            messagebox.showerror("ENSO 창", str(e), parent=self)
            return
        self.start_btn.configure(state="disabled")
        self.step = 0
        self.show_step()
        self.poll()

    def show_step(self):
        key, label = winput.TARGETS[self.step]
        self.lbl.configure(text=f"{self.step + 1}/4  {label}에 마우스를 올리고 F8")

    def poll(self):
        if not self.winfo_exists() or self.step < 0:
            return
        if winput.key_down(winput.VK_ESCAPE):
            self.destroy()
            return
        down = winput.key_down(winput.VK_F8)
        if down and not self.was_down:
            x, y, w, h = winput.client_rect(self.hwnd)
            cx, cy = winput.cursor_pos()
            key, _ = winput.TARGETS[self.step]
            self.data[key] = [round((cx - x) / w, 5), round((cy - y) / h, 5)]
            self.step += 1
            if self.step >= len(winput.TARGETS):
                self.finish()
                return
            self.show_step()
        self.was_down = down
        self.after(30, self.poll)

    def finish(self):
        msg = winput.check_calibration(self.data)
        if msg:
            messagebox.showerror("위치 맞추기", msg, parent=self)
            self.destroy()
            return
        rect = winput.client_rect(self.hwnd)
        saved = winput.cursor_pos()
        winput.user32.SetCursorPos(rect[0] + 2, rect[1] + 2)   # 버튼 강조색이 섞이지 않게 마우스를 치운다
        self.after(250, lambda: self._capture(rect, saved))

    def _capture(self, rect, saved):
        probes = winput.panel_probe_points(self.data, rect)
        self.data["colors"] = {"confirm": winput.pixel(*probes[0]), "canvas": winput.pixel(*probes[1])}
        winput.user32.SetCursorPos(*saved)
        self.tab.app.settings.calibration = self.data
        self.tab.app.settings.save()
        messagebox.showinfo("위치 맞추기", "저장했어요. ENSO 커스텀 도형 창은 Esc로 닫아 주세요.", parent=self)
        self.destroy()


class Overlay(tk.Toplevel):
    COLS = 3

    def __init__(self, tab: ShapesTab):
        super().__init__(tab)
        self.tab = tab
        self.title("ENSO 도형")
        self.attributes("-topmost", True)
        try:
            self.attributes("-toolwindow", True)
        except tk.TclError:
            pass
        geo = tab.app.settings.overlay_geometry
        self.geometry(geo or "360x420+60+60")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.busy = False
        self.status = ttk.Label(self, text="", wraplength=330, style="Hint.TLabel", padding=(6, 2))
        self.status.pack(side="bottom", fill="x")
        ttk.Label(self, text="⚠ 에디터에서 내보낸 뒤, 게임 '가져오기'로 다시 넣어야 목록에 반영돼요.",
                  wraplength=330, style="Warn.TLabel", padding=(6, 2)).pack(side="bottom", fill="x")
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True)
        self.rebuild()
        self.after(200, lambda: winput.make_overlay_window(self))
        self.bind("<Configure>", lambda e: self._remember())

    def _remember(self):
        if self.winfo_exists():
            self.tab.app.settings.overlay_geometry = self.geometry()

    def rebuild(self):
        for w in self.body.winfo_children():
            w.destroy()
        shapes = [s for s in self.tab.lib.shapes if s.overlay]
        if not shapes:
            ttk.Label(self.body, text="도형 탭에서 도형을 만들고 '오버레이 표시'를 켜 주세요.",
                      wraplength=300, padding=10).pack()
            return
        for i, s in enumerate(shapes):
            f = tk.Frame(self.body, bg="#2A2A33", cursor="hand2", bd=0)
            f.grid(row=i // self.COLS, column=i % self.COLS, padx=2, pady=2, sticky="nsew")
            c = tk.Canvas(f, width=96, height=72, bg=BG, highlightthickness=0, cursor="hand2")
            c.pack()
            draw_shape(c, CustomShape(s.name, s.points, s.closed), 72, pad=8)
            c.move("all", 12, 0)
            lb = tk.Label(f, text=f"{s.name[:12]}\n노트 {s.notes}", bg="#2A2A33", fg="white",
                          font=("TkDefaultFont", 9), cursor="hand2")
            lb.pack(fill="x")
            for w in (f, c, lb):
                w.bind("<Button-1>", lambda e, s=s: self.use(s))
        for k in range(self.COLS):
            self.body.columnconfigure(k, weight=1)

    def use(self, shape: CustomShape):
        if self.busy:
            return
        self.busy = True
        self.status.configure(text=f"'{shape.name}' 넣는 중…", style="Hint.TLabel")
        settings = self.tab.app.settings
        res: dict = {}

        def run():
            try:
                res["ok"] = winput.apply_shape(shape, settings.calibration, settings.click_delay_ms)
            except winput.InputError as e:
                res["err"] = str(e)
            except Exception as e:  # noqa: BLE001
                res["err"] = f"알 수 없는 오류: {e!r}"

        th = threading.Thread(target=run, daemon=True)
        th.start()

        def wait():
            if th.is_alive():
                self.after(50, wait)
                return
            self.busy = False
            if "err" in res:
                self.status.configure(text=res["err"], style="Warn.TLabel")
            else:
                self.status.configure(text=res["ok"], style="Ok.TLabel")
        wait()

    def close(self):
        self._remember()
        try:
            self.tab.app.settings.save()
        except OSError:
            pass
        self.destroy()
        self.tab.overlay_closed()
