"""설치 창: 게임 폴더를 찾아서 넣기/빼기 버튼 하나씩."""
from __future__ import annotations

import os
import subprocess
import sys

from . import __version__, link


def game_running() -> bool:
    if sys.platform != "win32":
        return False
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {link.EXE}", "/NH"], capture_output=True,
                         creationflags=0x08000000).stdout
    return link.EXE.encode() in out.lower()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if any(a.startswith("--link-") for a in argv):
        return link.admin_main(argv)

    import tkinter as tk
    from tkinter import filedialog

    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    root.title(f"ENSO 같이 하기 {__version__}")
    root.resizable(False, False)
    root.configure(padx=28, pady=22)
    big, font = ("맑은 고딕", 16, "bold"), ("맑은 고딕", 11)
    state = {"dir": link.find_game_dir()}
    title = tk.Label(root, font=big)
    title.pack(anchor="w")
    msg = tk.Label(root, font=font, justify="left", wraplength=460)
    msg.pack(anchor="w", pady=(8, 16))
    row = tk.Frame(root)
    row.pack(anchor="w")

    def show(text: str = "") -> None:
        d = state["dir"]
        on = link.is_linked(d)
        old = on and not link.is_current()
        title.config(text="옛 버전이 설치되어 있어요" if old else "설치되어 있어요" if on else "아직 설치 안 됨")
        if not d:
            text = text or "ENSO 폴더를 못 찾았어요. '폴더 고르기'로 enso.exe 가 있는 폴더를 골라 주세요."
        elif old:
            text = text or "게임을 끄고 '업데이트'를 눌러 주세요."
        elif on:
            text = text or "게임을 켜고 레벨 선택 화면 아래쪽의 '같이 하기'를 누르세요."
        msg.config(text=text or d)
        put.config(text="업데이트" if old else "다시 설치" if on else "설치", state="normal" if d else "disabled")
        cut.config(state="normal" if on else "disabled")

    def run(on: bool) -> None:
        if game_running():
            return show("ENSO 가 켜져 있어요. 게임을 끄고 다시 눌러 주세요.")
        try:
            ok = link.set_link(state["dir"], on)
        except OSError as e:
            return show(f"파일을 쓸 수 없어요: {e}")
        show("" if ok else "관리자 권한을 허용해야 해요. 다시 눌러 주세요.")

    def pick() -> None:
        d = filedialog.askdirectory(title="ENSO 폴더")
        if d and os.path.isfile(os.path.join(d, link.EXE)):
            state["dir"] = os.path.normpath(d)
            show()
        elif d:
            show("그 폴더에는 enso.exe 가 없어요.")

    put = tk.Button(row, font=font, width=10, command=lambda: run(True))
    cut = tk.Button(row, font=font, width=10, text="지우기", command=lambda: run(False))
    for b in (put, cut, tk.Button(row, font=font, width=12, text="폴더 고르기", command=pick)):
        b.pack(side="left", padx=(0, 8))
    if link.is_linked(state["dir"]) and not link.is_current() and not game_running():       # 새 버전을 열면 바로 바꾼다
        try:
            link.write_script()
        except OSError:
            pass
    show()
    if "--selftest" in argv:               # 빌드 검사: 창이 만들어지고, 게임에 넣을 것이 다 들어 있는지
        import tempfile
        root.update()
        root.destroy()
        with tempfile.TemporaryDirectory() as d:
            link.write_ca(d)
        return 0 if os.path.isfile(link.script_source()) else 1
    root.mainloop()
    return 0
