"""2번 탭: After Effects 프로젝트(.aep)의 솔리드 레이어를 데드존으로 넣기."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import messagebox, ttk

from .. import aep
from ..chart import godot_capitalize
from ..level import Level
from .common import PAD, Task, ask_open

AEP_TYPES = [("After Effects 프로젝트", "*.aep")]


def start_aep(tab, form, ensz_path: str | None, on_done) -> None:
    level: Level = form.level
    p = ask_open(tab, ".aep 고르기", AEP_TYPES)
    if not p:
        return

    def work(task):
        with open(p, "rb") as f:
            return aep.read_aep(f.read())

    def done(comps):
        if not comps:
            messagebox.showerror("aep", "컴포지션이 없어요.", parent=tab)
            return
        stem = os.path.splitext(os.path.basename(ensz_path))[0] if ensz_path else ""
        sel = form.tree.selection()
        dlg = AepDialog(tab, level, comps, aep.default_comp(comps, stem, level.name), sel[0] if sel else None,
                        os.path.basename(p))
        tab.wait_window(dlg)
        if dlg.result:
            on_done(dlg.result)
    Task(tab, "aep 읽는 중", work, done)


class AepDialog(tk.Toplevel):
    def __init__(self, parent, level: Level, comps: list[aep.Comp], default: int, cur_diff: str | None, fname: str):
        super().__init__(parent)
        self.title(f"aep 넣기 — {fname}")
        self.transient(parent.winfo_toplevel())
        self.level, self.comps = level, comps
        self.result = None
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)

        ttk.Label(f, text="컴포지션", style="Title.TLabel").pack(anchor="w")
        self.comp_var = tk.StringVar()
        names = [self._comp_label(c) for c in comps]
        self.cb = ttk.Combobox(f, values=names, state="readonly", width=60, textvariable=self.comp_var)
        self.cb.current(max(0, default))
        self.cb.pack(anchor="w", pady=(2, 4))
        self.cb.bind("<<ComboboxSelected>>", lambda e: self._preview())
        self.info = ttk.Label(f, text="", style="Hint.TLabel", wraplength=520, justify="left")
        self.info.pack(anchor="w")
        self.warn = ttk.Label(f, text="", style="Warn.TLabel", wraplength=520, justify="left")
        self.warn.pack(anchor="w", pady=(0, 8))

        ttk.Label(f, text="넣을 난이도", style="Title.TLabel").pack(anchor="w")
        self.vars = []
        for n, c in level.diffs.items():
            v = tk.BooleanVar(value=(n == cur_diff) if cur_diff else False)
            have = len(aep.deadzone_ids(c.tail))
            extra = f", 데드존 {have}개 있음" if have else ""
            ttk.Checkbutton(f, text=f"{godot_capitalize(n)}  ({n}{extra})", variable=v).pack(anchor="w")
            self.vars.append((n, v))
        if self.vars and not any(v.get() for _, v in self.vars):
            self.vars[0][1].set(True)
        self.replace = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="그 난이도에 있던 데드존은 지우고 넣기", variable=self.replace).pack(anchor="w", pady=(8, 0))

        bf = ttk.Frame(f)
        bf.pack(fill="x", pady=(12, 0))
        ttk.Button(bf, text="취소", command=self.destroy).pack(side="right")
        ttk.Button(bf, text="넣기", style="Accent.TButton", command=self.ok).pack(side="right", padx=6)
        self._preview()
        self.grab_set()

    @staticmethod
    def _comp_label(c: aep.Comp) -> str:
        return f"{c.name}  ({c.width}x{c.height}, 솔리드 {len(c.solids)}개)"

    def _comp(self) -> aep.Comp:
        return self.comps[max(0, self.cb.current())]

    def _preview(self):
        c = self._comp()
        try:
            r = aep.comp_deadzones(c)
        except Exception as e:  # noqa: BLE001
            self.info.configure(text="")
            self.warn.configure(text=f"읽기 실패: {e}")
            return
        if r.count:
            t0 = min(t for t, _, _ in r.spawn) / 1000
            t1 = max(t for t, _ in r.dele) / 1000
            txt = f"데드존 {r.count}개, 움직임 {len(r.trans)}개 ({_mmss(t0)} ~ {_mmss(t1)})"
        else:
            txt = "넣을 솔리드 레이어가 없어요."
        self.info.configure(text=txt)
        w = list(dict.fromkeys(r.warnings))
        if r.skipped:
            w.append(f"솔리드가 아닌 레이어 {len(r.skipped)}개는 뺐어요: {', '.join(r.skipped[:5])}"
                     + (" …" if len(r.skipped) > 5 else ""))
        if (c.width, c.height) != (1920, 1080):
            w.append(f"컴포지션 크기가 {c.width}x{c.height}이에요. 화면 비율로 바꿔서 넣어요.")
        self.warn.configure(text="\n".join(w))

    def ok(self):
        names = [n for n, v in self.vars if v.get()]
        if not names:
            messagebox.showinfo("aep 넣기", "고른 난이도가 없어요.", parent=self)
            return
        c = self._comp()
        total = 0
        for n in names:
            chart = self.level.diffs[n]
            first = 1
            if not self.replace.get():
                ids = aep.deadzone_ids(chart.tail)
                first = (max(ids) + 1) if ids else 1
            r = aep.comp_deadzones(c, first_id=first)
            chart.tail = aep.merge_tail(chart.tail, r, self.replace.get())
            total = r.count
        self.result = (c.name, names, total)
        self.destroy()


def _mmss(s: float) -> str:
    return f"{int(s // 60)}:{s % 60:05.2f}"
