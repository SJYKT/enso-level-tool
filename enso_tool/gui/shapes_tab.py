"""5번 탭: 내 커스텀 도형. ENSO 0.7.0 도형 라이브러리 파일(.ensh)로 내보내기·가져오기."""
from __future__ import annotations

import datetime
import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from ..chart import EnsoChart
from ..level import Level
from ..settings import shapes_path
from ..shapes import (CustomShape, ShapeLibrary, from_ensh, game_library_dir, shapes_from_chart, sync_game_library,
                      tidy_shapes, to_ensh)
from .common import PAD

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
        self.editing: int | None = None          # 목록에서 고친 도형 번호 (None = 새 도형)
        self.points: list[list[float]] = []
        self.drag: int | None = None

        left = ttk.Frame(self, padding=PAD)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="내 도형", style="Title.TLabel").pack(anchor="w")
        cols = ("notes", "closed")
        self.tree = ttk.Treeview(left, columns=cols, show="tree headings", height=16, selectmode="browse")
        self.tree.heading("#0", text="이름")
        self.tree.heading("notes", text="노트")
        self.tree.heading("closed", text="닫힘")
        self.tree.column("#0", width=220)
        for c, w in (("notes", 50), ("closed", 50)):
            self.tree.column(c, width=w, anchor="center")
        self.tree.pack(fill="y", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.on_select())
        self.tree.bind("<Double-1>", lambda e: self.rename())

        b = ttk.Frame(left)
        b.pack(fill="x", pady=4)
        for i, (t, fn) in enumerate([
            ("이름 바꾸기", self.rename), ("삭제", self.delete), ("▲", lambda: self.move(-1)), ("▼", lambda: self.move(1)),
            ("ENSO 도형 파일로 내보내기 (.ensh)…", self.export_ensh), ("가져오기 (ensh / ensz / enso)…", self.import_from_file),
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

        gf = ttk.LabelFrame(right, text="게임 커스텀 도형", padding=PAD)
        gf.pack(fill="x", pady=(14, 0))
        ttk.Label(gf, text="게임 커스텀 도형은 내 도형과 똑같이 자동으로 맞춰요 (도구 켤 때, 내 도형 바꿀 때, "
                           "3번 탭에 파일 넣을 때, 2번 탭에서 레벨 열 때). 원래 파일은 게임 폴더 ENSO_FILES\\tool_backups에 "
                           "남아요. 에디터가 열려 있으면 에디터를 다시 열어야 보여요.",
                  style="Hint.TLabel", wraplength=500).pack(anchor="w")
        self.sync_lbl = ttk.Label(gf, text="", style="Hint.TLabel", wraplength=500)
        self.sync_lbl.pack(anchor="w", pady=(4, 0))
        ttk.Button(gf, text="지금 맞추기", command=self.sync_game).pack(anchor="w", pady=(4, 0))
        self.refresh_list()
        self.redraw()
        self.after(200, self.sync_game)

    # 목록 ----------------------------------------------------------------
    def refresh_list(self, select: int | None = None):
        self.tree.delete(*self.tree.get_children())
        for i, s in enumerate(self.lib.shapes):
            self.tree.insert("", "end", iid=str(i), text=s.name, values=(s.notes, "○" if s.closed else ""))
        if select is not None and 0 <= select < len(self.lib.shapes):
            self.tree.selection_set(str(select))
            self.tree.see(str(select))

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
        keep = self.lib.shapes[select].name if select is not None and 0 <= select < len(self.lib.shapes) else None
        edit = self.lib.shapes[self.editing].name if self.editing is not None and self.editing < len(self.lib.shapes) else None
        tidy = self.tidy()
        names = [x.name for x in self.lib.shapes]
        if tidy:
            select = names.index(keep) if keep in names else None
            self.editing = names.index(edit) if edit in names else None
        try:
            self.lib.save()
        except OSError as e:
            messagebox.showerror("저장 실패", str(e), parent=self)
        self.refresh_list(select)
        self.sync_game()

    def tidy(self) -> list[str]:
        """좌표가 같은 도형은 하나만, 첫 점과 끝점이 겹치는 열린 도형은 닫힌 도형으로."""
        self.lib.shapes, notes = tidy_shapes(self.lib.shapes)
        if notes:
            self.last_tidy = notes
        return notes

    def sync_game(self):
        """게임 커스텀 도형 라이브러리 = 내 도형 (바뀐 게 있을 때만 씀)."""
        if self.tidy():
            try:
                self.lib.save()
            except OSError:
                pass
            self.refresh_list()
            self.new_shape()
        r = sync_game_library(self.lib.shapes)
        now = datetime.datetime.now().strftime("%H:%M")
        if r.status == "written":
            txt = f"{now} 게임 커스텀 도형을 내 도형 {r.count}개로 맞췄어요." + (f" (게임에만 있던 {r.removed}개 지움)" if r.removed else "")
            style = "Ok.TLabel"
        elif r.status == "same":
            txt, style = f"{now} 게임 커스텀 도형이 내 도형 {r.count}개와 같아요.", "Ok.TLabel"
        elif r.status == "no_game":
            txt, style = "게임 데이터 폴더(%APPDATA%\\Godot\\app_userdata\\ENSO)를 못 찾았어요. 게임을 한 번 켜면 생겨요.", "Warn.TLabel"
        else:
            txt, style = f"게임 도형 파일을 못 썼어요: {r.error}", "Warn.TLabel"
        notes = getattr(self, "last_tidy", None)
        if notes:
            txt += "\n정리: " + ", ".join(notes[:6]) + (f" 외 {len(notes) - 6}개" if len(notes) > 6 else "")
            self.last_tidy = None
        self.sync_lbl.configure(text=txt, style=style)
        return r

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
        lib_dir = game_library_dir()
        p = filedialog.askopenfilename(
            parent=self, title="도형 가져오기", initialdir=lib_dir if os.path.isdir(lib_dir) else None,
            filetypes=[("ENSO 도형·레벨·채보", "*.ensh *.json *.ensz *.enso"), ("ENSO 도형 파일", "*.ensh"),
                       ("게임 도형 라이브러리", "shape_templates.json"), ("ENSO 레벨/채보", "*.ensz *.enso")]) or ""
        if not p:
            return
        low = p.lower()
        try:
            found: list[CustomShape] = []
            if low.endswith((".ensh", ".json")):
                with open(p, encoding="utf-8-sig") as f:
                    found = from_ensh(f.read())
            elif low.endswith(".ensz"):
                with open(p, "rb") as f:
                    lv = Level.from_ensz(f.read())
                for mf in lv.extra_files:            # 에디터가 넣은 도형 묶음 (.ensh)
                    found += from_ensh(mf.data.decode("utf-8-sig", "replace"))
                for name, c in lv.diffs.items():
                    for sh in shapes_from_chart(c):
                        sh.name = f"{name} {sh.name}"
                        found.append(sh)
            else:
                with open(p, encoding="utf-8-sig") as f:
                    found = shapes_from_chart(EnsoChart.parse(f.read()))
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("읽기 실패", str(e), parent=self)
            return
        have = {(sh.closed, tuple(map(tuple, sh.points))) for sh in self.lib.shapes}
        fresh, seen = [], set()
        for sh in found:
            key = (sh.closed, tuple(map(tuple, sh.points)))
            if key not in have and key not in seen:
                seen.add(key)
                fresh.append(sh)
        if not fresh:
            messagebox.showinfo("가져오기", "새로 가져올 도형이 없어요." if found else "이 파일에는 도형이 없어요.",
                                parent=self)
            return
        templates = low.endswith((".ensh", ".json"))
        dlg = ImportPicker(self, fresh, os.path.basename(p), checked=templates)
        self.wait_window(dlg)
        if not dlg.result:
            return
        for sh in dlg.result:
            sh.name = self.lib.unique_name(sh.name)
            self.lib.shapes.append(sh)
        self.persist(len(self.lib.shapes) - 1)
        skipped = len(found) - len(fresh)
        messagebox.showinfo("가져오기", f"{len(dlg.result)}개 가져왔어요." + (f" (이미 있는 모양 {skipped}개는 뺐어요)" if skipped else ""),
                            parent=self)

    def export_ensh(self):
        if not self.lib.shapes:
            messagebox.showinfo("내보내기", "내 도형이 없어요.", parent=self)
            return
        dlg = ImportPicker(self, self.lib.shapes, "내 도형", checked=True, title="ENSO 도형 파일로 내보내기",
                           prompt="내보낼 도형을 고르세요. 기본 도형 이름(Square, L 등)과 겹치면 이름 뒤에 (내 도형)을 붙여요.",
                           ok_text="내보내기")
        self.wait_window(dlg)
        if not dlg.result:
            return
        p = filedialog.asksaveasfilename(parent=self, title=".ensh 저장", defaultextension=".ensh",
                                         initialdir=self.app.settings.save_dir or None, initialfile="내 도형.ensh",
                                         filetypes=[("ENSO 도형 파일", "*.ensh")])
        if not p:
            return
        if not p.lower().endswith(".ensh"):
            p += ".ensh"
        try:
            with open(p, "w", encoding="utf-8") as f:
                f.write(to_ensh(dlg.result, mapper=self.app.settings.mapper))
        except OSError as e:
            messagebox.showerror("저장 실패", str(e), parent=self)
            return
        messagebox.showinfo("내보내기", f"{len(dlg.result)}개를 저장했어요.\n{p}", parent=self)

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

class ImportPicker(tk.Toplevel):
    def __init__(self, parent, shapes: list[CustomShape], src: str, *, checked: bool = False,
                 title: str = "도형 가져오기", prompt: str = "가져올 도형을 고르세요 (같은 모양은 하나만 보여요).",
                 ok_text: str = "가져오기"):
        super().__init__(parent)
        self.title(f"{title} - {src}")
        self.transient(parent.winfo_toplevel())
        self.result: list[CustomShape] | None = None
        ttk.Label(self, text=prompt, padding=PAD, wraplength=620).pack(anchor="w")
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
            v = tk.BooleanVar(value=checked)
            ttk.Checkbutton(f, text=f"{s.name[:16]}\n노트 {s.notes}{' · 닫힘' if s.closed else ''}",
                            variable=v).pack()
            self.vars.append((v, s))
        bf = ttk.Frame(self, padding=PAD)
        bf.pack(fill="x")
        ttk.Button(bf, text=ok_text, style="Accent.TButton", command=self.ok).pack(side="right")
        ttk.Button(bf, text="취소", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(bf, text="모두 선택", command=lambda: [v.set(True) for v, _ in self.vars]).pack(side="left")
        ttk.Button(bf, text="모두 해제", command=lambda: [v.set(False) for v, _ in self.vars]).pack(side="left", padx=4)
        self.grab_set()

    def ok(self):
        self.result = [s for v, s in self.vars if v.get()]
        self.destroy()
