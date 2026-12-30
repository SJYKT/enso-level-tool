"""설치 창: 처음에 언어를 고르고, 게임 폴더를 찾아서 넣기/빼기 버튼 하나씩."""
from __future__ import annotations

import os
import subprocess
import sys

from . import __version__, link

EN = {                                     # 코드 안의 한국어가 열쇠 (게임 안의 글은 enso_multi.gd 끝에 있다)
    "ENSO 같이 하기": "ENSO Multiplayer",
    "옛 버전이 설치되어 있어요": "An older version is installed",
    "설치되어 있어요": "Installed",
    "아직 설치 안 됨": "Not installed yet",
    "ENSO 폴더를 못 찾았어요. '폴더 고르기'로 enso.exe 가 있는 폴더를 골라 주세요.":
        "The ENSO folder was not found. Press 'Choose folder' and pick the folder that has enso.exe in it.",
    "게임을 끄고 '업데이트'를 눌러 주세요.": "Close the game, then press 'Update'.",
    "게임을 켜고 레벨 선택 화면 아래쪽의 '같이 하기'를 누르세요.":
        "Start the game and press 'Multiplayer' at the bottom of the level select screen.",
    "업데이트": "Update",
    "다시 설치": "Reinstall",
    "설치": "Install",
    "지우기": "Uninstall",
    "폴더 고르기": "Choose folder",
    "ENSO 가 켜져 있어요. 게임을 끄고 다시 눌러 주세요.": "ENSO is running. Close the game and try again.",
    "파일을 쓸 수 없어요: %s": "Couldn't write the files: %s",
    "관리자 권한을 허용해야 해요. 다시 눌러 주세요.": "Administrator permission is needed. Please try again.",
    "ENSO 폴더": "ENSO folder",
    "그 폴더에는 enso.exe 가 없어요.": "There is no enso.exe in that folder.",
}


def game_running() -> bool:
    if sys.platform != "win32":
        return False
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {link.EXE}", "/NH"], capture_output=True,
                         creationflags=0x08000000).stdout
    return link.EXE.encode() in out.lower()


class App:
    def __init__(self, root) -> None:
        self.root = root
        self.dir = link.find_game_dir()
        self.lang = str(link.config().get("lang", ""))
        self.note = ""
        root.resizable(False, False)
        root.configure(padx=28, pady=22)
        self.update_old()
        self.draw()

    def t(self, text: str) -> str:
        return EN[text] if self.lang == "en" else text

    def update_old(self) -> None:              # 새 버전을 열면 게임 안의 옛 버전을 바로 바꾼다
        if link.is_linked(self.dir) and not link.is_current() and not game_running():
            try:
                link.write_script()
            except OSError:
                pass

    # ---- 화면 (바뀔 때마다 새로 그린다)
    def draw(self) -> None:
        import tkinter as tk
        for w in self.root.winfo_children():
            w.destroy()
        family = "맑은 고딕" if self.lang == "ko" else "Segoe UI"
        big, font, small = (family, 16, "bold"), (family, 11), (family, 9)
        if self.lang not in ("ko", "en"):      # 처음에는 언어부터
            self.root.title(f"ENSO Multi {__version__}")
            tk.Label(self.root, font=big, text="언어를 골라 주세요\nChoose your language").pack(pady=(4, 18))
            row = tk.Frame(self.root)
            row.pack(pady=(0, 6))
            for lang, name in (("ko", "한국어"), ("en", "English")):
                tk.Button(row, font=(family, 13), width=12, text=name, command=lambda x=lang: self.set_lang(x)).pack(side="left", padx=8)
            return
        t = self.t
        self.root.title(f"{t('ENSO 같이 하기')} {__version__}")
        on = link.is_linked(self.dir)
        old = on and not link.is_current()
        head = tk.Frame(self.root)
        head.pack(fill="x")
        tk.Label(head, font=big, text=t("옛 버전이 설치되어 있어요") if old else t("설치되어 있어요") if on else t("아직 설치 안 됨")).pack(side="left")
        tk.Button(head, font=small, text="한국어" if self.lang == "en" else "English",
                  command=lambda: self.set_lang("ko" if self.lang == "en" else "en")).pack(side="right", padx=(40, 0))
        text = self.note or (t("ENSO 폴더를 못 찾았어요. '폴더 고르기'로 enso.exe 가 있는 폴더를 골라 주세요.") if not self.dir
                             else t("게임을 끄고 '업데이트'를 눌러 주세요.") if old
                             else t("게임을 켜고 레벨 선택 화면 아래쪽의 '같이 하기'를 누르세요.") if on else self.dir)
        tk.Label(self.root, font=font, justify="left", wraplength=460, text=text).pack(anchor="w", pady=(8, 16))
        row = tk.Frame(self.root)
        row.pack(anchor="w")
        for name, command, ok in (
                (t("업데이트") if old else t("다시 설치") if on else t("설치"), lambda: self.run(True), bool(self.dir)),
                (t("지우기"), lambda: self.run(False), on),
                (t("폴더 고르기"), self.pick, True)):
            tk.Button(row, font=font, width=12, text=name, command=command,
                      state="normal" if ok else "disabled").pack(side="left", padx=(0, 8))

    def show(self, note: str = "") -> None:
        self.note = note
        self.draw()

    # ---- 버튼
    def set_lang(self, lang: str) -> None:
        self.lang = lang
        if link.config():                      # 이미 설치했으면 게임 안의 말도 같이 바꾼다
            try:
                link.set_config(lang=lang)
            except OSError:
                pass
        self.show()

    def run(self, on: bool) -> None:
        if game_running():
            return self.show(self.t("ENSO 가 켜져 있어요. 게임을 끄고 다시 눌러 주세요."))
        try:
            ok = link.set_link(self.dir, on, lang=self.lang)
        except OSError as e:
            return self.show(self.t("파일을 쓸 수 없어요: %s") % e)
        self.show("" if ok else self.t("관리자 권한을 허용해야 해요. 다시 눌러 주세요."))

    def pick(self) -> None:
        from tkinter import filedialog
        d = filedialog.askdirectory(title=self.t("ENSO 폴더"))
        if d and os.path.isfile(os.path.join(d, link.EXE)):
            self.dir = os.path.normpath(d)
            self.show()
        elif d:
            self.show(self.t("그 폴더에는 enso.exe 가 없어요."))


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if any(a.startswith("--link-") for a in argv):
        return link.admin_main(argv)

    import tkinter as tk
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    app = App(root)
    if "--selftest" in argv:               # 빌드 검사: 두 언어의 창이 다 만들어지고, 게임에 넣을 것이 다 들어 있는지
        import tempfile
        for lang in ("", "ko", "en"):
            app.lang = lang
            app.draw()
            root.update()
        root.destroy()
        with tempfile.TemporaryDirectory() as d:
            link.write_ca(d)
        return 0 if os.path.isfile(link.script_source()) else 1
    root.mainloop()
    return 0
