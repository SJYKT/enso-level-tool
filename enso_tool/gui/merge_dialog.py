"""2번 탭: 다른 레벨에서 난이도 가져오기(합치기) / 난이도 나누기."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import messagebox, ttk

from .. import merge
from ..chart import sanitize_difficulty_filename
from ..level import Level
from ..rate import is_rate_diff
from .common import PAD, Task, ask_open_many, open_folder

ENSZ_TYPES = [("ENSO 레벨", "*.ensz")]


def start_merge(tab, form, on_merged) -> None:
    """합칠 ensz 고르기 → 음원 비교 → 고르기 창."""
    base: Level = form.level
    paths = ask_open_many(tab, "합칠 .ensz 고르기 (여러 개 가능)", ENSZ_TYPES)
    if not paths:
        return

    def work(task):
        out = []
        for i, p in enumerate(paths):
            task.progress(None, f"{os.path.basename(p)} 읽는 중… ({i + 1}/{len(paths)})")
            with open(p, "rb") as f:
                lv = Level.from_ensz(f.read())
            task.progress(None, f"{os.path.basename(p)} 음원 비교 중…")
            out.append((p, lv, merge.check_audio(base, lv)))
        return out

    def done(items):
        dlg = MergeDialog(tab, base, items)
        tab.wait_window(dlg)
        if dlg.result:
            on_merged(dlg.result)
    Task(tab, "난이도 가져오는 중", work, done)


class MergeDialog(tk.Toplevel):
    def __init__(self, parent, base: Level, items):
        super().__init__(parent)
        self.title("다른 레벨에서 난이도 가져오기")
        self.transient(parent.winfo_toplevel())
        self.base, self.items = base, items
        self.result = None
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="가져올 난이도를 고르고 이름을 정하세요.", style="Title.TLabel").pack(anchor="w")
        ttk.Label(f, text=f"레벨 정보(제목, 배경, 영상, 색, BPM)와 음원은 지금 연 레벨({base.name}) 것을 써요. "
                          "가져온 난이도는 표 맨 아래에 붙어요.", style="Hint.TLabel", wraplength=640).pack(anchor="w", pady=(0, 8))
        self.rows = []          # (item_index, orig_name, BooleanVar, StringVar)
        taken: set[str] = set()
        for idx, (path, lv, chk) in enumerate(items):
            box = ttk.LabelFrame(f, text=os.path.basename(path), padding=PAD)
            box.pack(fill="x", pady=4)
            ttk.Label(box, text=chk.describe(), style="Ok.TLabel" if chk.reliable else "Warn.TLabel").grid(
                row=0, column=0, columnspan=4, sticky="w")
            extra = []
            if lv.mapper.strip() and lv.mapper.strip() != base.mapper.strip():
                extra.append(f"제작자 {lv.mapper} (합친 레벨은 {base.mapper or '빈칸'})")
            if lv.name.strip() != base.name.strip():
                extra.append(f"제목 {lv.name}")
            if extra:
                ttk.Label(box, text=" · ".join(extra), style="Hint.TLabel").grid(row=1, column=0, columnspan=4, sticky="w")
            for c, t in enumerate(("가져오기", "난이도", "노트", "합친 레벨에서 이름")):
                ttk.Label(box, text=t).grid(row=2, column=c, sticky="w", padx=4)
            names = merge.suggest_names(base, lv, taken)
            for r, (n, c) in enumerate(lv.diffs.items()):
                v = tk.BooleanVar(value=chk.reliable)
                s = tk.StringVar(value=names[n])
                taken.add(names[n])
                note = "  (배속, 자기 음원)" if n in lv.diff_media else ("  (배속)" if is_rate_diff(n) else "")
                ttk.Checkbutton(box, variable=v).grid(row=3 + r, column=0)
                ttk.Label(box, text=n + note).grid(row=3 + r, column=1, sticky="w", padx=4)
                ttk.Label(box, text=str(len(c.all_times))).grid(row=3 + r, column=2, padx=4)
                ttk.Entry(box, textvariable=s, width=24).grid(row=3 + r, column=3, padx=4, pady=1)
                self.rows.append((idx, n, v, s))
        bf = ttk.Frame(f)
        bf.pack(fill="x", pady=(10, 0))
        ttk.Button(bf, text="취소", command=self.destroy).pack(side="right")
        ttk.Button(bf, text="가져오기", style="Accent.TButton", command=self.ok).pack(side="right", padx=6)
        self.grab_set()

    def ok(self):
        chosen = [(i, n, sanitize_difficulty_filename(s.get()).lstrip("_") or "difficulty")
                  for i, n, v, s in self.rows if v.get()]
        if not chosen:
            messagebox.showinfo("가져오기", "고른 난이도가 없어요.", parent=self)
            return
        new = [x[2] for x in chosen]
        dup = sorted({x for x in new if new.count(x) > 1} | {x for x in new if x in self.base.diffs})
        if dup:
            messagebox.showerror("이름 겹침", "이 이름은 이미 있거나 서로 겹쳐요: " + ", ".join(dup), parent=self)
            return
        bad = [os.path.basename(self.items[i][0]) for i in sorted({i for i, _, _ in chosen}) if not self.items[i][2].reliable]
        if bad and not messagebox.askyesno(
                "음원이 달라요", "이 파일의 음원이 지금 레벨 음원과 맞지 않아요:\n" + "\n".join(bad)
                + "\n\n다른 곡이면 타이밍이 어긋나요. 노트를 옮기지 않고 그대로 합칠까요?", parent=self):
            return
        added = []
        for i in sorted({i for i, _, _ in chosen}):
            path, lv, chk = self.items[i]
            picks = [merge.Pick(n, nn) for j, n, nn in chosen if j == i]
            res = merge.merge_into(self.base, lv, picks, chk)
            added += res.added
        self.result = added
        self.destroy()


def start_split(tab, form, app) -> None:
    level: Level = form.level
    if not form.collect():
        return
    if not app.settings.save_dir:
        messagebox.showerror("저장 폴더", "설정 탭에서 저장 폴더를 정해 주세요.", parent=tab)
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
        messagebox.showinfo("나누기 완료", f"난이도 {len(names)}개를 따로 된 레벨로 저장했어요:\n{path}\n\n"
                            "고친 뒤에는 '다른 레벨에서 난이도 가져오기'로 다시 합칠 수 있어요.\n"
                            "제목이 모두 같아서, 게임에 하나씩 가져오면 서로 덮어써요. 수정은 에디터에서 하세요.", parent=tab)
        if app.settings.open_folder:
            open_folder(path)
    Task(tab, "나누는 중", work, done)


class SplitDialog(tk.Toplevel):
    def __init__(self, parent, level: Level):
        super().__init__(parent)
        self.title("난이도 나누기")
        self.transient(parent.winfo_toplevel())
        self.result = None
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="따로 뺄 난이도를 고르세요.", style="Title.TLabel").pack(anchor="w")
        ttk.Label(f, text="난이도마다 '제목 [난이도].ensz'와 .olz가 한 폴더에 만들어져요. 지금 레벨은 그대로예요.",
                  style="Hint.TLabel", wraplength=460).pack(anchor="w", pady=(0, 8))
        self.vars = []
        for n, c in level.diffs.items():
            v = tk.BooleanVar(value=True)
            ttk.Checkbutton(f, text=f"{n}  ({len(c.all_times)}노트)", variable=v).pack(anchor="w")
            self.vars.append((n, v))
        bf = ttk.Frame(f)
        bf.pack(fill="x", pady=(10, 0))
        ttk.Button(bf, text="취소", command=self.destroy).pack(side="right")
        ttk.Button(bf, text="나누기", style="Accent.TButton", command=self.ok).pack(side="right", padx=6)
        self.grab_set()

    def ok(self):
        names = [n for n, v in self.vars if v.get()]
        if not names:
            messagebox.showinfo("나누기", "고른 난이도가 없어요.", parent=self)
            return
        self.result = names
        self.destroy()
