"""6번 탭: 도형 자동 배치."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import messagebox, ttk

from .. import automap as A
from ..level import Level
from .common import PAD, Task, ask_open, open_folder
from .shapes_tab import BG, draw_shape


def _fmt(ms: int) -> str:
    return f"{ms // 60000}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"


class AutoTab(ttk.Frame):
    def __init__(self, nb, app):
        super().__init__(nb)
        self.app = app
        self.level: Level | None = None
        self.groups: list[A.Group] = []
        self.cands: list[A.Cand] = []
        self.disabled: set[str] = set()
        self.seed = 1

        top = ttk.Frame(self, padding=PAD)
        top.pack(fill="x")
        ttk.Label(top, text="도형 자동 배치", style="Title.TLabel").pack(anchor="w")
        ttk.Label(top, text="도형이 없는 노트(solo)만 채워요. 이미 그린 도형은 그대로 두고, 그 흐름에 이어지게 골라요.",
                  style="Hint.TLabel").pack(anchor="w")
        r1 = ttk.Frame(top)
        r1.pack(anchor="w", pady=4)
        ttk.Button(r1, text="레벨 열기 (.ensz)", command=self.open).pack(side="left")
        ttk.Label(r1, text="  난이도").pack(side="left")
        self.diff = tk.StringVar()
        self.diff_cb = ttk.Combobox(r1, textvariable=self.diff, state="readonly", width=24)
        self.diff_cb.pack(side="left", padx=4)
        self.src = ttk.Label(r1, text="", style="Hint.TLabel")
        self.src.pack(side="left", padx=6)

        r2 = ttk.Frame(top)
        r2.pack(anchor="w", pady=2)
        ttk.Label(r2, text="편하게").pack(side="left")
        self.level_v = tk.DoubleVar(value=0.45)
        ttk.Scale(r2, from_=0, to=1, variable=self.level_v, length=160).pack(side="left", padx=4)
        ttk.Label(r2, text="빡세게").pack(side="left")
        ttk.Label(r2, text="     반복 적게").pack(side="left")
        self.rep_v = tk.DoubleVar(value=0.3)
        ttk.Scale(r2, from_=0, to=1, variable=self.rep_v, length=120).pack(side="left", padx=4)
        ttk.Label(r2, text="반복 괜찮음").pack(side="left")
        r3 = ttk.Frame(top)
        r3.pack(anchor="w", pady=2)
        self.use_var = tk.BooleanVar(value=True)
        self.use_mine = tk.BooleanVar(value=True)
        ttk.Checkbutton(r3, text="기본 도형의 뒤집기/회전/역방향도 쓰기", variable=self.use_var,
                        command=self.rebuild_cands).pack(side="left")
        ttk.Checkbutton(r3, text="4번 탭의 내 도형도 쓰기", variable=self.use_mine,
                        command=self.rebuild_cands).pack(side="left", padx=10)
        ttk.Button(r3, text="쓸 도형 고르기…", command=self.pick_cands).pack(side="left")
        self.run_btn = ttk.Button(r3, text="자동 배치", style="Accent.TButton", command=self.run, state="disabled")
        self.run_btn.pack(side="left", padx=14)

        mid = ttk.Frame(self, padding=PAD)
        mid.pack(fill="both", expand=True)
        cols = ("time", "notes", "gaps", "shape", "why", "lock")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", selectmode="extended")
        for c, t, w in (("time", "시간", 90), ("notes", "노트", 45), ("gaps", "간격(ms)", 120),
                        ("shape", "도형", 160), ("why", "이유", 300), ("lock", "고정", 45)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w" if c in ("shape", "why", "gaps") else "center")
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.tag_configure("fixed", foreground="#888888")
        self.tree.tag_configure("none", foreground="#B45309")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.preview())
        self.tree.bind("<Double-1>", lambda e: self.change_shape())
        side = ttk.Frame(mid, padding=(PAD, 0))
        side.pack(side="left", fill="y")
        self.cv = tk.Canvas(side, width=170, height=170, bg=BG, highlightthickness=0)
        self.cv.pack()
        self.pv_lbl = ttk.Label(side, text="", wraplength=200, style="Hint.TLabel")
        self.pv_lbl.pack(anchor="w", pady=4)
        for t, fn in (("전체 다시 뽑기", self.reroll_all), ("고른 줄만 다시 뽑기", self.reroll_sel),
                      ("고정 / 해제", self.toggle_lock), ("도형 직접 바꾸기", self.change_shape)):
            ttk.Button(side, text=t, command=fn).pack(fill="x", pady=1)
        self.stats = ttk.Label(side, text="", wraplength=200, style="Hint.TLabel", justify="left")
        self.stats.pack(anchor="w", pady=8)

        bottom = ttk.Frame(self, padding=PAD)
        bottom.pack(fill="x", side="bottom")
        self.out_btn = ttk.Button(bottom, text="출력", style="Accent.TButton", command=self.output, state="disabled")
        self.out_btn.pack(side="right")
        info = ttk.Frame(bottom)
        info.pack(side="left", fill="x", expand=True)
        ttk.Label(info, text="고정한 줄은 다시 뽑아도 안 바뀌어요. 줄을 더블클릭하면 도형을 직접 고를 수 있어요. "
                             "판정 기준은 추정치라, 너무 어렵거나 쉬우면 슬라이더로 맞춰 주세요.",
                  style="Hint.TLabel", wraplength=760).pack(anchor="w")
        ttk.Label(info, text="⚠ ENSO 에디터는 ensz를 불러올 때 노트 1~4개짜리 커스텀/변형 도형을 비슷한 기본 도형으로 바꿔 버려요. "
                             "게임 플레이에는 그대로 나오니, 출력한 ensz는 에디터에서 다시 열지 말고 게임 '가져오기'로 바로 넣어 주세요.",
                  style="Warn.TLabel", wraplength=760).pack(anchor="w")
        self.rebuild_cands()

    # ------------------------------------------------------------------
    def opt(self) -> A.Options:
        return A.Options(level=float(self.level_v.get()), repetition=float(self.rep_v.get()), seed=self.seed)

    def rebuild_cands(self):
        mine = self.app.tab_shapes.lib.shapes if (self.use_mine.get() and hasattr(self.app, "tab_shapes")) else []
        self.cands = A.candidates(mine, self.use_var.get())
        for c in self.cands:
            c.enabled = c.key not in self.disabled

    def open(self):
        p = ask_open(self, "레벨 선택", [("ENSO 레벨", "*.ensz")])
        if not p:
            return
        try:
            with open(p, "rb") as f:
                lv = Level.from_ensz(f.read())
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("읽기 실패", str(e), parent=self)
            return
        self.level = lv
        names = list(lv.diffs)
        self.diff_cb.configure(values=names)
        best = max(names, key=lambda n: lv.diffs[n].solo_count)
        self.diff.set(best)
        self.src.configure(text=f"{os.path.basename(p)} · " + ", ".join(
            f"{n}: solo {lv.diffs[n].solo_count}개" for n in names))
        self.run_btn.configure(state="normal")
        self.groups = []
        self.fill()

    def bpm_beat0(self, name):
        c = self.level.diffs[name]
        dm = self.level.diff_media.get(name, {}).get("meta", {})
        bpm = float(dm.get("bpm") or c.get_float("bpm", self.level.bpm) or self.level.bpm)
        beat0 = int(float(dm.get("beat0") or c.get_float("beat0", self.level.beat0)))
        return bpm, beat0

    def run(self):
        if self.level is None:
            return
        name = self.diff.get()
        chart = self.level.diffs[name]
        if chart.solo_count == 0:
            messagebox.showinfo("자동 배치", "이 난이도에는 도형이 없는 노트가 없어요.", parent=self)
            return
        self.rebuild_cands()
        if not any(c.enabled for c in self.cands):
            messagebox.showerror("자동 배치", "쓸 도형이 하나도 없어요.", parent=self)
            return
        bpm, beat0 = self.bpm_beat0(name)
        self.groups = A.auto_map(chart, self.cands, bpm, beat0, self.opt())
        self.fill()
        self.out_btn.configure(state="normal")

    def fill(self, keep_sel=None):
        self.tree.delete(*self.tree.get_children())
        for i, g in enumerate(self.groups):
            gaps = " ".join(str(b - a) for a, b in zip(g.times, g.times[1:]))
            if g.fixed:
                shape, tag = f"(원래) {g.fixed_shape.name}", "fixed"
            elif g.cand:
                shape, tag = g.cand.label, ""
            else:
                shape, tag = "—", "none"
            self.tree.insert("", "end", iid=str(i), tags=(tag,),
                             values=(_fmt(g.start), len(g.times), gaps, shape, g.reason, "●" if g.locked else ""))
        if keep_sel:
            sel = [s for s in keep_sel if self.tree.exists(s)]
            if sel:
                self.tree.selection_set(sel)
                self.tree.see(sel[0])
        new = [g for g in self.groups if not g.fixed]
        if new:
            from collections import Counter
            top = Counter(g.cand.label for g in new if g.cand).most_common(5)
            self.stats.configure(text=f"새 도형 {sum(1 for g in new if g.cand)}개\n많이 쓴 도형:\n" +
                                 "\n".join(f"  {n} × {k}" for n, k in top))
        else:
            self.stats.configure(text="")

    def sel(self) -> list[int]:
        return [int(i) for i in self.tree.selection()]

    def preview(self):
        self.cv.delete("all")
        s = self.sel()
        if not s:
            return
        g = self.groups[s[0]]
        if g.fixed:
            pts = [[p.x, p.y] for p in g.fixed_shape.points if p.has_coords]
            closed = g.fixed_shape.closed
            if closed and len(pts) > 1 and pts[0] == pts[-1]:
                pts = pts[:-1]
            from ..shapes import CustomShape
            draw_shape(self.cv, CustomShape("", pts, closed), 170, pad=24, numbers=True, r=6)
            self.pv_lbl.configure(text="원래 있던 도형 (안 바뀜)")
            return
        if g.cand:
            draw_shape(self.cv, g.cand.shape_points(), 170, pad=24, numbers=True, r=6)
        self.pv_lbl.configure(text=f"{_fmt(g.start)} · 노트 {len(g.times)}개\n{g.reason}")

    def reroll_all(self):
        if not self.groups:
            return
        self.seed += 1
        self.rebuild_cands()
        A.reroll(self.groups, self.cands, self.bpm_beat0(self.diff.get())[0], self.opt())
        self.fill(self.tree.selection())
        self.preview()

    def reroll_sel(self):
        s = self.sel()
        if not s:
            messagebox.showinfo("다시 뽑기", "목록에서 다시 뽑을 줄을 골라 주세요. (Shift/Ctrl로 여러 줄)", parent=self)
            return
        self.seed += 1
        self.rebuild_cands()
        A.reroll(self.groups, self.cands, self.bpm_beat0(self.diff.get())[0], self.opt(), only=set(s))
        self.fill(self.tree.selection())
        self.preview()

    def toggle_lock(self):
        s = self.sel()
        for i in s:
            if not self.groups[i].fixed:
                self.groups[i].locked = not self.groups[i].locked
        self.fill(self.tree.selection())

    def change_shape(self):
        s = self.sel()
        if not s or self.groups[s[0]].fixed:
            return
        g = self.groups[s[0]]
        opts = [c for c in self.cands if c.notes == len(g.times)]
        if not opts:
            messagebox.showinfo("도형 바꾸기", f"노트 {len(g.times)}개짜리 도형이 없어요.", parent=self)
            return
        dlg = CandPicker(self, opts, f"{_fmt(g.start)} · 노트 {len(g.times)}개 도형 고르기", single=True)
        self.wait_window(dlg)
        if dlg.result:
            g.cand, g.locked, g.reason = dlg.result[0], True, "직접 고름"
            self.fill(self.tree.selection())
            self.preview()

    def pick_cands(self):
        self.rebuild_cands()
        dlg = CandPicker(self, self.cands, "자동 배치에 쓸 도형 (체크 해제하면 안 써요)", single=False)
        self.wait_window(dlg)
        if dlg.result is not None:
            on = {c.key for c in dlg.result}
            self.disabled = {c.key for c in self.cands if c.key not in on}
            self.rebuild_cands()

    def output(self):
        if self.level is None or not self.groups:
            return
        name = self.diff.get()
        missing = sum(1 for g in self.groups if not g.fixed and not g.cand)
        if missing and not messagebox.askokcancel(
                "출력", f"도형을 못 정한 묶음이 {missing}개 있어요. 그 노트는 solo로 남아요. 계속할까요?", parent=self):
            return
        lv = self.level
        lv.diffs[name] = A.apply(lv.diffs[name], self.groups)
        settings = self.app.settings

        def work(task):
            os.makedirs(settings.save_dir, exist_ok=True)
            return lv.export_folder(settings.save_dir)

        def done(path):
            left = lv.diffs[name].solo_count
            messagebox.showinfo("출력 완료", f"저장했어요:\n{path}\n\n'{name}' 난이도에 도형을 넣었어요."
                                + (f" 남은 solo 노트 {left}개." if left else " 이제 solo 노트가 없어요.")
                                + "\n게임 메인 화면의 '가져오기'로 .ensz를 넣으면 돼요.", parent=self)
            if settings.open_folder:
                open_folder(path)
            self.groups = []
            self.fill()
            self.out_btn.configure(state="disabled")
        Task(self, "출력하는 중", work, done)


class CandPicker(tk.Toplevel):
    def __init__(self, parent, cands: list[A.Cand], title: str, single: bool):
        super().__init__(parent)
        self.title(title)
        self.transient(parent.winfo_toplevel())
        self.result = None
        self.single = single
        outer = ttk.Frame(self)
        outer.pack(fill="both", expand=True)
        cv = tk.Canvas(outer, width=760, height=460, highlightthickness=0)
        sb = ttk.Scrollbar(outer, orient="vertical", command=cv.yview)
        inner = ttk.Frame(cv)
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.create_window((0, 0), window=inner, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.vars = []
        ordered = sorted(cands, key=lambda c: (c.notes, c.kind != "mine", c.kind != "builtin", c.label))
        for i, c in enumerate(ordered):
            f = ttk.Frame(inner, padding=3)
            f.grid(row=i // 6, column=i % 6, sticky="n")
            cc = tk.Canvas(f, width=96, height=96, bg=BG, highlightthickness=0)
            cc.pack()
            draw_shape(cc, c.shape_points(), 96, pad=10)
            v = tk.BooleanVar(value=c.enabled and not single)
            txt = f"{c.label[:14]}\n노트 {c.notes}"
            if single:
                ttk.Button(f, text=txt, command=lambda c=c: self.pick(c)).pack(fill="x")
            else:
                ttk.Checkbutton(f, text=txt, variable=v).pack()
            self.vars.append((v, c))
        if not single:
            bf = ttk.Frame(self, padding=PAD)
            bf.pack(fill="x")
            ttk.Button(bf, text="확인", style="Accent.TButton", command=self.ok).pack(side="right")
            ttk.Button(bf, text="취소", command=self.destroy).pack(side="right", padx=4)
            ttk.Button(bf, text="모두 켜기", command=lambda: [v.set(True) for v, _ in self.vars]).pack(side="left")
            ttk.Button(bf, text="기본 도형만", command=lambda: [v.set(c.kind != "variant") for v, c in self.vars]).pack(
                side="left", padx=4)
        self.grab_set()

    def pick(self, c):
        self.result = [c]
        self.destroy()

    def ok(self):
        self.result = [c for v, c in self.vars if v.get()]
        self.destroy()
