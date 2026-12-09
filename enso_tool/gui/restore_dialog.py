"""도형 복구 창: ENSO 에디터가 기본 도형으로 바꾼 커스텀 도형을 되돌린다."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import messagebox, ttk

from .. import restore as R
from ..level import Level
from .common import PAD, Task, ask_open, open_folder


class RestoreDialog(tk.Toplevel):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.title("도형 복구")
        self.transient(parent.winfo_toplevel())
        self.orig: Level | None = None
        self.edited: Level | None = None
        self.reports: list[R.DiffReport] | None = None
        f = ttk.Frame(self, padding=PAD)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="ENSO 레벨 에디터는 ensz를 불러올 때 노트 1~4개짜리 커스텀 도형을 기본 도형으로 바꿔요.\n"
                          "에디터에 넣기 전 파일(커스텀이 살아 있는 것)과 에디터에서 내보낸 파일을 고르면,\n"
                          "에디터가 자동으로 바꾼 도형만 원래 커스텀으로 되돌려 새 폴더에 출력해요.\n"
                          "에디터에서 직접 다른 도형으로 고쳤거나 타이밍을 옮긴 도형은 그대로 둬요.",
                  style="Hint.TLabel", justify="left").pack(anchor="w")
        self.lbl_o = self._row(f, "① 에디터에 넣기 전 ensz", self.pick_orig)
        self.lbl_e = self._row(f, "② 에디터에서 내보낸 ensz", self.pick_edited)
        self.txt = tk.Text(f, width=80, height=12, state="disabled", wrap="word")
        self.txt.pack(fill="both", expand=True, pady=6)
        bf = ttk.Frame(f)
        bf.pack(fill="x")
        self.out_btn = ttk.Button(bf, text="복구해서 출력", style="Accent.TButton", command=self.output, state="disabled")
        self.out_btn.pack(side="right")
        ttk.Button(bf, text="닫기", command=self.destroy).pack(side="right", padx=4)

    def _row(self, f, text, fn):
        r = ttk.Frame(f)
        r.pack(fill="x", pady=3)
        ttk.Button(r, text=text, command=fn, width=26).pack(side="left")
        lbl = ttk.Label(r, text="(안 고름)", style="Hint.TLabel")
        lbl.pack(side="left", padx=6)
        return lbl

    def _load(self, title):
        p = ask_open(self, title, [("ENSO 레벨", "*.ensz")])
        if not p:
            return None, ""
        try:
            with open(p, "rb") as fh:
                return Level.from_ensz(fh.read()), p
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("읽기 실패", str(e), parent=self)
            return None, ""

    def pick_orig(self):
        lv, p = self._load("에디터에 넣기 전 ensz")
        if lv:
            self.orig = lv
            risk = sum(R.count_at_risk(lv).values())
            self.lbl_o.configure(text=f"{os.path.basename(p)} · 에디터가 바꿀 커스텀 도형 {risk}개")
            self.analyze()

    def pick_edited(self):
        lv, p = self._load("에디터에서 내보낸 ensz")
        if lv:
            self.edited = lv
            self.lbl_e.configure(text=os.path.basename(p))
            self.analyze()

    def show(self, text):
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", text)
        self.txt.configure(state="disabled")

    def analyze(self):
        if not (self.orig and self.edited):
            return
        import copy
        work = copy.deepcopy(self.edited)
        self.reports = R.restore_level(work, self.orig)
        self.work = work
        lines, total = [], 0
        for r in self.reports:
            total += r.restored
            if not r.source:
                lines.append(f"• {r.edited}: 맞는 원본 난이도를 못 찾았어요 (그대로 둬요)")
                continue
            src = "" if r.source == r.edited else f" (원본 '{r.source}')"
            line = f"• {r.edited}{src}: 되돌릴 도형 {r.restored}개"
            if r.kept_changed:
                line += f", 에디터에서 직접 고친 것 {r.kept_changed}개는 그대로"
            lines.append(line)
            for ex in r.examples:
                lines.append(f"     {ex}")
        head = f"되돌릴 도형 모두 {total}개\n\n" if total else "되돌릴 도형이 없어요.\n\n"
        self.show(head + "\n".join(lines))
        self.out_btn.configure(state="normal" if total else "disabled")

    def output(self):
        if not self.reports:
            return
        lv = self.work
        settings = self.app.settings

        def work(task):
            os.makedirs(settings.save_dir, exist_ok=True)
            return lv.export_folder(settings.save_dir)

        def done(path):
            messagebox.showinfo("출력 완료", f"저장했어요:\n{path}\n\n이 ensz는 에디터에서 다시 열지 말고 "
                                "게임 메인 화면의 '가져오기'로 바로 넣어 주세요.", parent=self)
            if settings.open_folder:
                open_folder(path)
        Task(self, "출력하는 중", work, done)
