"""6번 탭: 배속 버전 (1.2x, 0.8x 등) 난이도를 레벨 안에 추가."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import messagebox, ttk

from .. import rate
from ..level import Level
from .common import PAD, Task, ask_open, open_folder

KEEP = "음 높이 유지 (DT/HT)"
SHIFT = "음 높이도 변화 (나이트코어/데이코어)"


class RateRow:
    def __init__(self, parent, r: float, row: int, on_remove=None):
        self.rate = r
        self.on = tk.BooleanVar(value=False)
        self.pitch = tk.StringVar(value=SHIFT if r > 1 else KEEP)
        self.widgets = [
            ttk.Checkbutton(parent, text=rate.label(r), variable=self.on, width=8),
            ttk.Combobox(parent, textvariable=self.pitch, values=[KEEP, SHIFT], state="readonly", width=34),
        ]
        self.widgets[0].grid(row=row, column=0, sticky="w", padx=PAD, pady=1)
        self.widgets[1].grid(row=row, column=1, sticky="w", padx=PAD, pady=1)
        if on_remove:
            b = ttk.Button(parent, text="빼기", width=5, command=lambda: on_remove(self))
            b.grid(row=row, column=2, sticky="w")
            self.widgets.append(b)

    def destroy(self):
        for w in self.widgets:
            w.destroy()


class RateTab(ttk.Frame):
    def __init__(self, nb, app):
        super().__init__(nb)
        self.app = app
        self.level: Level | None = None
        self.path = ""
        top = ttk.Frame(self, padding=PAD)
        top.pack(fill="x")
        ttk.Label(top, text="배속 버전 만들기", style="Title.TLabel").pack(anchor="w")
        ttk.Label(top, text="osu!의 DT/HT처럼 빠르거나 느린 난이도를 같은 레벨 안에 추가해요. "
                            "음원·영상·노트·데드존·플리커 시간이 모두 같이 바뀌어요.",
                  style="Hint.TLabel", wraplength=900).pack(anchor="w")
        bf = ttk.Frame(top)
        bf.pack(anchor="w", pady=6)
        ttk.Button(bf, text="레벨 열기 (.ensz)", command=self.open).pack(side="left")
        self.src = ttk.Label(bf, text="", style="Hint.TLabel")
        self.src.pack(side="left", padx=8)
        vf = ttk.Frame(top)
        vf.pack(anchor="w")
        self.video_btn = ttk.Button(vf, text="영상 넣기/바꾸기 (mp4/ogv)", command=self.pick_video, state="disabled")
        self.video_btn.pack(side="left")
        self.video_lbl = ttk.Label(vf, text="")
        self.video_lbl.pack(side="left", padx=8)

        body = ttk.Frame(self, padding=PAD)
        body.pack(fill="both", expand=True)
        left = ttk.LabelFrame(body, text="어느 난이도로 만들까요", padding=PAD)
        left.pack(side="left", fill="y")
        self.base_box = ttk.Frame(left)
        self.base_box.pack(anchor="w")
        self.base_vars: dict[str, tk.BooleanVar] = {}
        self.existing = ttk.Label(left, text="", style="Hint.TLabel", wraplength=260, justify="left")
        self.existing.pack(anchor="w", pady=(8, 0))

        right = ttk.LabelFrame(body, text="배속과 음 높이", padding=PAD)
        right.pack(side="left", fill="both", expand=True, padx=(PAD, 0))
        self.rate_box = ttk.Frame(right)
        self.rate_box.pack(anchor="w")
        self.rows: list[RateRow] = []
        for r in rate.PRESETS:
            self.rows.append(RateRow(self.rate_box, r, len(self.rows)))
        add = ttk.Frame(right)
        add.pack(anchor="w", pady=6)
        ttk.Label(add, text="직접 입력:").pack(side="left")
        self.custom = tk.StringVar(value="1.25")
        ttk.Entry(add, textvariable=self.custom, width=7).pack(side="left", padx=4)
        ttk.Label(add, text="x").pack(side="left")
        ttk.Button(add, text="추가", command=self.add_custom).pack(side="left", padx=6)
        ttk.Label(right, text=f"{rate.MIN_RATE}~{rate.MAX_RATE}x. 1보다 크면 빠르게, 작으면 느리게. "
                              "난이도 이름은 '원래이름_1.2x'가 돼요.", style="Hint.TLabel").pack(anchor="w")
        self.drop_old = tk.BooleanVar(value=False)
        ttk.Checkbutton(right, text="여기서 체크하지 않은 기존 배속 난이도는 지우기", variable=self.drop_old).pack(anchor="w",
                                                                                                pady=(10, 0))

        bottom = ttk.Frame(self, padding=PAD)
        bottom.pack(fill="x", side="bottom")
        self.out_btn = ttk.Button(bottom, text="출력", style="Accent.TButton", command=self.output, state="disabled")
        self.out_btn.pack(side="right")
        ttk.Label(bottom, wraplength=760, style="Warn.TLabel", justify="left", text=(
            "⚠ ENSO 레벨 에디터는 내보낼 때 모든 난이도에 같은 음원을 넣어요. 배속 난이도가 든 ensz를 에디터에서 "
            "다시 내보냈다면, 그 ensz를 여기서 다시 열고 출력해 주세요. 배속 난이도는 기본 난이도에서 새로 만들어져요."
        )).pack(side="left")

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
        if lv.audio is None:
            messagebox.showerror("읽기 실패", "이 레벨에서 음원을 찾지 못했어요.", parent=self)
            return
        self.level, self.path = lv, p
        self.src.configure(text=f"{os.path.basename(p)} · 음원 {lv.audio.name}")
        self.video_btn.configure(state="normal")
        self.show_video()
        for w in self.base_box.winfo_children():
            w.destroy()
        self.base_vars = {}
        for n in rate.base_diffs(lv):
            v = tk.BooleanVar(value=True)
            dm = lv.diff_media.get(n) or {}
            own = f"\n   자기 음원: {dm['song'].name}" if dm.get("song") and lv.audio and dm["song"].name != lv.audio.name else ""
            ttk.Checkbutton(self.base_box, text=f"{n}  (노트 {lv.diffs[n].note_count}){own}", variable=v).pack(anchor="w")
            self.base_vars[n] = v
        old = [n for n in lv.diffs if rate.is_rate_diff(n)]
        self.existing.configure(text=("이미 있는 배속 난이도: " + ", ".join(old) + "\n같은 이름은 새로 만들어요.")
                                if old else "")
        self.out_btn.configure(state="normal")

    def show_video(self):
        lv = self.level
        if lv is None:
            self.video_lbl.configure(text="")
        elif lv.video:
            self.video_lbl.configure(text=f"영상: {lv.video.name} ({len(lv.video.data) / 1e6:.1f}MB) → 모든 배속 난이도에 "
                                          "배속 변환해서 넣어요 (자기 음원·영상이 있는 커버 난이도는 그걸로)", style="Ok.TLabel")
        else:
            self.video_lbl.configure(text="이 레벨에는 배경 영상이 없어요. 넣으려면 왼쪽 버튼으로 골라 주세요.",
                                     style="Warn.TLabel")

    def pick_video(self):
        if self.level is None:
            return
        from .level_form import add_video
        p = ask_open(self, "배경 영상", [("영상", "*.mp4 *.mov *.mkv *.webm *.ogv"), ("모든 파일", "*.*")])
        if not p:
            return
        add_video(self, self.level, p, self.app.settings,
                  lambda note: (self.show_video(), messagebox.showinfo("영상", note, parent=self)))

    def add_custom(self):
        try:
            r = round(float(self.custom.get().strip().rstrip("xX")), 3)
        except ValueError:
            messagebox.showerror("배속", "숫자로 적어 주세요. 예: 1.25", parent=self)
            return
        if not (rate.MIN_RATE <= r <= rate.MAX_RATE) or r == 1:
            messagebox.showerror("배속", f"{rate.MIN_RATE}~{rate.MAX_RATE} 사이, 1이 아닌 값이어야 해요.", parent=self)
            return
        for row in self.rows:
            if abs(row.rate - r) < 1e-9:
                row.on.set(True)
                return
        row = RateRow(self.rate_box, r, len(self.rows) + 100, on_remove=self.remove_row)
        row.on.set(True)
        self.rows.append(row)

    def remove_row(self, row: RateRow):
        row.destroy()
        self.rows.remove(row)

    def output(self):
        lv = self.level
        if lv is None:
            return
        bases = [n for n, v in self.base_vars.items() if v.get()]
        jobs = [rate.RateJob(r.rate, r.pitch.get() == KEEP) for r in self.rows if r.on.get()]
        if not bases:
            messagebox.showerror("배속", "난이도를 하나 이상 골라 주세요.", parent=self)
            return
        if not jobs:
            messagebox.showerror("배속", "배속을 하나 이상 체크해 주세요.", parent=self)
            return
        if not self.app.settings.save_dir:
            messagebox.showerror("저장 위치", "설정 탭에서 저장 위치를 정해 주세요.", parent=self)
            return
        if self.drop_old.get():
            for n in [n for n in lv.diffs if rate.is_rate_diff(n)]:
                del lv.diffs[n]
                lv.diff_media.pop(n, None)
        settings = self.app.settings

        def work(task):
            made = rate.make_rate_versions(lv, bases, jobs, max_fps=settings.max_fps,
                                           video_format=settings.video_format,
                                           progress=lambda f, m=None: task.progress(f * 0.95, m))
            task.progress(0.97, "출력하는 중")
            os.makedirs(settings.save_dir, exist_ok=True)
            return made, lv.export_folder(settings.save_dir)

        def done(res):
            made, path = res
            vid = "배경 영상도 배속마다 변환해서 넣었어요." if lv.video else "배경 영상은 없어요."
            messagebox.showinfo("출력 완료", f"배속 난이도 {len(made)}개를 넣었어요. {vid}\n" + ", ".join(made) +
                                f"\n\n저장했어요:\n{path}\n\n게임 메인 화면의 '가져오기'로 .ensz를 넣으면 돼요.", parent=self)
            if settings.open_folder:
                open_folder(path)
            self.level = None
            self.out_btn.configure(state="disabled")
            self.src.configure(text="출력했어요. 다시 만들려면 레벨을 새로 열어 주세요.")
            self.video_btn.configure(state="disabled")
            self.show_video()
        Task(self, "배속 버전 만드는 중", work, done, determinate=True)
