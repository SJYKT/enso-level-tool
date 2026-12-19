"""화면 공통 부품: 백그라운드 작업, 진행 창, 파일 고르기."""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, ttk

YELLOW = "#FFF3B0"
PAD = 6


def setup_style(root: tk.Tk) -> None:
    style = ttk.Style(root)
    if "vista" in style.theme_names():
        style.theme_use("vista")
    elif "clam" in style.theme_names():
        style.theme_use("clam")
    family = "Malgun Gothic" if sys.platform == "win32" else "TkDefaultFont"
    root.option_add("*Font", (family, 10))
    style.configure("Title.TLabel", font=(family, 13, "bold"))
    style.configure("Hint.TLabel", foreground="#666666")
    style.configure("Warn.TLabel", foreground="#B45309")
    style.configure("Ok.TLabel", foreground="#15803D")
    style.configure("Accent.TButton", font=(family, 10, "bold"))


class Task:
    """오래 걸리는 일을 스레드에서 돌리고, 진행 창을 띄운다."""

    def __init__(self, root: tk.Misc, title: str, fn, on_done=None, determinate=False):
        self.root, self.fn, self.on_done = root, fn, on_done
        self.q: queue.Queue = queue.Queue()
        self.win = tk.Toplevel(root)
        self.win.title(title)
        self.win.transient(root.winfo_toplevel())
        self.win.resizable(False, False)
        self.win.protocol("WM_DELETE_WINDOW", lambda: None)
        ttk.Label(self.win, text=title, padding=(16, 14, 16, 4)).pack(anchor="w")
        self.msg = ttk.Label(self.win, text="", style="Hint.TLabel", padding=(16, 0))
        self.msg.pack(anchor="w")
        self.bar = ttk.Progressbar(self.win, length=360, mode="determinate" if determinate else "indeterminate")
        self.bar.pack(padx=16, pady=(8, 16))
        if not determinate:
            self.bar.start(12)
        self.win.grab_set()
        threading.Thread(target=self._run, daemon=True).start()
        self.root.after(100, self._poll)

    def progress(self, frac: float | None = None, msg: str | None = None):
        self.q.put(("progress", frac, msg))

    def _run(self):
        try:
            res = self.fn(self)
            self.q.put(("done", res, None))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.q.put(("error", e, None))

    def _poll(self):
        try:
            while True:
                kind, a, b = self.q.get_nowait()
                if kind == "progress":
                    if a is not None:
                        self.bar.stop()
                        self.bar.configure(mode="determinate", value=a * 100)
                    if b is not None:
                        self.msg.configure(text=b)
                    continue
                self.win.grab_release()
                self.win.destroy()
                if kind == "error":
                    messagebox.showerror("오류", str(a), parent=self.root)
                elif self.on_done:
                    self.on_done(a)
                return
        except queue.Empty:
            pass
        self.root.after(100, self._poll)


def ask_open(parent, title, types) -> str:
    return filedialog.askopenfilename(parent=parent, title=title, filetypes=types) or ""


def ask_open_many(parent, title, types) -> list[str]:
    return list(filedialog.askopenfilenames(parent=parent, title=title, filetypes=types) or [])


def open_folder(path: str) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except OSError:
        pass


class LabeledEntry:
    """라벨 + 입력칸. 확인이 필요한 칸은 노란색."""

    def __init__(self, parent, row, label, width=40, hint=""):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=PAD, pady=3)
        self.var = tk.StringVar()
        self.entry = tk.Entry(parent, textvariable=self.var, width=width, relief="solid", bd=1)
        self.entry.grid(row=row, column=1, sticky="we", padx=PAD, pady=3)
        self._normal_bg = self.entry.cget("background")
        if hint:
            ttk.Label(parent, text=hint, style="Hint.TLabel").grid(row=row, column=2, sticky="w", padx=PAD)
        self.var.trace_add("write", lambda *_: self.mark(False))

    def mark(self, on: bool) -> None:
        self.entry.configure(background=YELLOW if on else self._normal_bg)

    def get(self) -> str:
        return self.var.get().strip()

    def set(self, v) -> None:
        self.var.set("" if v is None else str(v))


def set_dpi_aware() -> None:
    """화면 배율(125% 등)에서도 글자가 흐리지 않게 (Windows)."""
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
