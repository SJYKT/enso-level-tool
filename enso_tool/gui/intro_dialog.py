"""소개 글 창."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..intro import make_intro
from ..level import Level
from .common import PAD


class IntroDialog(tk.Toplevel):
    def __init__(self, parent, app, level: Level):
        super().__init__(parent)
        self.app, self.level = app, level
        self.title("소개 글")
        self.transient(parent.winfo_toplevel())
        f = ttk.Frame(self, padding=PAD)
        f.pack(fill="both", expand=True)
        r = ttk.Frame(f)
        r.pack(fill="x")
        ttk.Label(r, text="Mapped By 아이디").pack(side="left")
        self.handle = tk.StringVar(value=app.settings.intro_handle or ("@" + level.mapper if level.mapper else ""))
        e = ttk.Entry(r, textvariable=self.handle, width=24)
        e.pack(side="left", padx=6)
        ttk.Button(r, text="다시 만들기", command=self.make).pack(side="left")
        self.txt = tk.Text(f, width=60, height=14, wrap="word")
        self.txt.pack(fill="both", expand=True, pady=6)
        bf = ttk.Frame(f)
        bf.pack(fill="x")
        ttk.Button(bf, text="복사", style="Accent.TButton", command=self.copy).pack(side="right")
        ttk.Button(bf, text="닫기", command=self.destroy).pack(side="right", padx=4)
        self.msg = ttk.Label(bf, text="글은 직접 고칠 수 있어요.", style="Hint.TLabel")
        self.msg.pack(side="left")
        self.make()

    def make(self):
        h = self.handle.get().strip()
        if h and not h.startswith("@"):
            h = "@" + h
            self.handle.set(h)
        if h != self.app.settings.intro_handle:
            self.app.settings.intro_handle = h
            self.app.settings.save()
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", make_intro(self.level, h))

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.txt.get("1.0", "end").rstrip())
        self.msg.configure(text="복사했어요.")
