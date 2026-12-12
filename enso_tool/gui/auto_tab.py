"""7번 탭: 도형 자동 배치 (3번 탭 안에서도 씀)."""
from __future__ import annotations

import math
import os
import tkinter as tk
from tkinter import messagebox, ttk

from .. import automap as A
from .. import style
from ..level import Level
from .common import PAD, Task, ask_open, ask_open_many, open_folder
from .shapes_tab import BG, draw_shape


def _fmt(ms: int) -> str:
    return f"{ms // 60000}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"


def _dur(ms: int) -> str:
    sec = ms / 1000
    return f"{int(sec // 60)}분 {sec % 60:04.1f}초" if sec >= 60 else f"{sec:.1f}초"


class AutoTab(ttk.Frame):
    def __init__(self, nb, app, embedded: bool = False, before_output=None):
        super().__init__(nb)
        self.app = app
        self.embedded = embedded            # 한 번에 만들기 탭 안에서 쓰는 경우 (레벨은 밖에서 받음)
        self.before_output = before_output
        self.stream_off: set = set()
        self.stream_long: set = set()
        self.stream_short: set = set()
        self.group_seed = None
        self.level: Level | None = None
        self.groups: list[A.Group] = []
        self.cands: list[A.Cand] = []
        self.seed = 1
        self.names: list[str] = []          # 난이도 실제 이름 (콤보에는 ✓ 표시가 붙는다)
        self.orig: dict = {}                # 열었을 때의 채보 (저장 취소용, 자동 배치는 항상 이것 기준)
        self.saved: set[str] = set()
        self.cur_name = ""
        self.path = ""

        top = ttk.Frame(self, padding=PAD)
        top.pack(fill="x")
        if not embedded:
            ttk.Label(top, text="도형 자동 배치", style="Title.TLabel").pack(anchor="w")
            ttk.Label(top, text="도형이 없는 노트(solo)만 채워요. 이미 그린 도형은 그대로 둬요. "
                                "잘 만든 맵들의 통계(묶는 위치, 도형 빈도, 마우스 속도)를 따라 배치해요.",
                      style="Hint.TLabel").pack(anchor="w")
        r1 = ttk.Frame(top)
        r1.pack(anchor="w", pady=4)
        if not embedded:
            ttk.Button(r1, text="레벨 열기 (.ensz)", command=self.open).pack(side="left")
        ttk.Label(r1, text="  난이도").pack(side="left")
        self.diff = tk.StringVar()
        self.diff_cb = ttk.Combobox(r1, textvariable=self.diff, state="readonly", width=24)
        self.diff_cb.pack(side="left", padx=4)
        self.diff_cb.bind("<<ComboboxSelected>>", lambda e: self.switch_diff())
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
        self.slider_v = tk.DoubleVar(value=0.3)
        if self.embedded:
            ttk.Label(r2, text="     슬라이더를 도형으로").pack(side="left")
            self.slider_lbl = ttk.Label(r2, text="30%", width=5)
            ttk.Scale(r2, from_=0, to=1, variable=self.slider_v, length=110,
                      command=lambda v: self.slider_lbl.config(text=f"{round(float(v) * 100)}%")).pack(
                side="left", padx=4)
            self.slider_lbl.pack(side="left")
        self.split_long = tk.BooleanVar(value=True)
        if self.embedded:
            ttk.Checkbutton(r2, text="긴 슬라이더(7점+)는 쪼개서 도형", variable=self.split_long).pack(
                side="left", padx=(10, 0))
        r3 = ttk.Frame(top)
        r3.pack(anchor="w", pady=2)
        self.use_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(r3, text="기본 도형의 뒤집기/회전/역방향도 쓰기", variable=self.use_var,
                        command=self.rebuild_cands).pack(side="left")
        ttk.Button(r3, text="쓸 도형·비율 고르기…", command=self.pick_cands).pack(side="left", padx=(10, 0))
        self.cands_lbl = ttk.Label(r3, text="", style="Hint.TLabel")
        self.cands_lbl.pack(side="left", padx=6)
        r4 = ttk.Frame(top)
        r4.pack(anchor="w", pady=2)
        self.streams = tk.BooleanVar(value=True)
        self.build = tk.BooleanVar(value=True)
        self.wind = tk.BooleanVar(value=True)
        self.clusters = tk.BooleanVar(value=True)
        ttk.Label(r4, text="빠른 연타(7개 이상):").pack(side="left")
        ttk.Checkbutton(r4, text="ㅡ 연타", variable=self.streams).pack(side="left", padx=(4, 0))
        ttk.Checkbutton(r4, text="ㅡ 빌드업", variable=self.build).pack(side="left", padx=(6, 0))
        ttk.Checkbutton(r4, text="ㅡ 마무리", variable=self.wind).pack(side="left", padx=(6, 0))
        self.slow_bw = tk.BooleanVar(value=True)
        ttk.Checkbutton(r4, text="(느리면 도형)", variable=self.slow_bw).pack(side="left", padx=(2, 0))
        st = app.settings
        sg, lg = getattr(st, "stream_gap", None), getattr(st, "line_gap", None)
        self.sgap_auto = tk.BooleanVar(value=sg is None)
        self.sgap_v = tk.DoubleVar(value=float(sg) if sg is not None else 140.0)
        self.lgap_auto = tk.BooleanVar(value=lg is None)
        self.lgap_v = tk.DoubleVar(value=float(lg) if lg is not None else 218.0)
        self._secs, self._secs_key = [], None
        self._line_key, self._line_info = None, None
        for title, auto_v, val_v, lo, kind in (("연타 판정", self.sgap_auto, self.sgap_v, 20, "s"),
                                               ("직선 판정", self.lgap_auto, self.lgap_v, 0, "l")):
            row = ttk.Frame(top)
            row.pack(anchor="w", pady=(2, 0))
            ttk.Label(row, text=f"{title}:", width=9).pack(side="left")
            ttk.Checkbutton(row, text="자동", variable=auto_v,
                            command=lambda k=kind: self.gap_auto_changed(k)).pack(side="left")
            sc = ttk.Scale(row, from_=lo, to=A.STREAM_GAP_MAX, variable=val_v, length=220,
                           command=lambda v, k=kind: self.gap_moved(k))
            sc.pack(side="left", padx=4)
            sc.bind("<ButtonRelease-1>", lambda e: self.save_gaps())
            lbl = ttk.Label(row, text="", style="Hint.TLabel")
            lbl.pack(side="left", padx=6)
            if kind == "s":
                self.sgap_lbl = lbl
            else:
                self.lgap_lbl = lbl
            sub = ttk.Frame(top)
            sub.pack(anchor="w", pady=(0, 2))
            stl = ttk.Label(sub, text="", style="Warn.TLabel")
            stl.pack(side="left", padx=(70, 0))
            if kind == "s":
                self.stats_lbl = stl
            else:
                self.line_stats_lbl = stl
        self.lng_v = tk.DoubleVar(value=float(getattr(st, "long_gap", A.LONG_GAP_DEFAULT) or A.LONG_GAP_DEFAULT))
        self.lng_lbl = self.lng_stats_lbl = None
        if self.embedded:
            row = ttk.Frame(top)
            row.pack(anchor="w", pady=(2, 0))
            ttk.Label(row, text="롱노트 판정:", width=9).pack(side="left")
            ttk.Label(row, text="", width=5).pack(side="left")
            sc = ttk.Scale(row, from_=100, to=A.LONG_GAP_MAX, variable=self.lng_v, length=220,
                           command=lambda v: self.show_strict())
            sc.pack(side="left", padx=4)
            sc.bind("<ButtonRelease-1>", lambda e: self.save_gaps())
            self.lng_lbl = ttk.Label(row, text="", style="Hint.TLabel")
            self.lng_lbl.pack(side="left", padx=6)
            sub = ttk.Frame(top)
            sub.pack(anchor="w", pady=(0, 2))
            self.lng_stats_lbl = ttk.Label(sub, text="", style="Warn.TLabel")
            self.lng_stats_lbl.pack(side="left", padx=(70, 0))
        r4b = ttk.Frame(top)
        r4b.pack(anchor="w", pady=2)
        ttk.Checkbutton(r4b, text="모인 노트는 노트 수와 같은 도형으로", variable=self.clusters).pack(side="left")
        self.tri_only = tk.BooleanVar(value=True)
        ttk.Checkbutton(r4b, text="모인 3개는 고른 도형만:", variable=self.tri_only).pack(side="left", padx=(6, 0))
        self.tri_lbl = ttk.Label(r4b, text="", style="Hint.TLabel")
        self.tri_lbl.pack(side="left", padx=2)
        ttk.Button(r4b, text="고르기…", command=self.pick_tri).pack(side="left", padx=2)
        self.cluster_first = tk.BooleanVar(value=True)
        if self.embedded:
            ttk.Checkbutton(r4b, text="모인 노트를 슬라이더보다 먼저", variable=self.cluster_first).pack(
                side="left", padx=(6, 0))
        r5 = ttk.Frame(top)
        r5.pack(anchor="w", pady=2)
        ttk.Label(r5, text="스타일:").pack(side="left")
        self.style_lbl = ttk.Label(r5, text="", style="Hint.TLabel")
        self.style_lbl.pack(side="left", padx=4)
        ttk.Button(r5, text="스타일 배우기…", command=self.learn_style).pack(side="left", padx=2)
        ttk.Button(r5, text="기본 스타일로", command=self.reset_style).pack(side="left", padx=2)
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
        self.tree.tag_configure("warn", foreground="#B91C1C")
        self.tree.tag_configure("stream", foreground="#1D4ED8")
        self.tree.tag_configure("strict", foreground="#CA8A04")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.preview())
        self.tree.bind("<Double-1>", lambda e: self.change_shape())
        side = ttk.Frame(mid, padding=(PAD, 0))
        side.pack(side="left", fill="y")
        self.cv = tk.Canvas(side, width=170, height=170, bg=BG, highlightthickness=0)
        self.cv.pack()
        self.pv_lbl = ttk.Label(side, text="", wraplength=200, style="Hint.TLabel")
        self.pv_lbl.pack(anchor="w", pady=4)
        for t, fn in (("전체 다시 뽑기", self.reroll_all), ("고른 줄만 다시 뽑기", self.reroll_sel),
                      ("고정 / 해제", self.toggle_lock), ("도형 직접 바꾸기", self.change_shape),
                      ("이 연타 구간 ㅡ 끄기/켜기", self.toggle_section),
                      ("이 연타 구간 롱노트로 / ㅡ로", self.toggle_long),
                      ("모든 연타 롱노트로 / ㅡ로", self.all_long)):
            ttk.Button(side, text=t, command=fn).pack(fill="x", pady=1)
        self.stats = ttk.Label(side, text="", wraplength=200, style="Hint.TLabel", justify="left")
        self.stats.pack(anchor="w", pady=8)

        bottom = ttk.Frame(self, padding=PAD)
        bottom.pack(fill="x", side="bottom", before=mid)
        btns = ttk.Frame(bottom)
        btns.pack(fill="x")
        self.out_btn = ttk.Button(btns, text="출력 (저장한 난이도 모두)", style="Accent.TButton", command=self.output,
                                  state="disabled")
        self.out_btn.pack(side="right")
        self.undo_btn = ttk.Button(btns, text="저장 취소", command=self.unsave_diff, state="disabled")
        self.undo_btn.pack(side="right", padx=4)
        self.save_btn = ttk.Button(btns, text="이 난이도 저장", command=self.save_diff, state="disabled")
        self.save_btn.pack(side="right", padx=4)
        self.intro_btn = ttk.Button(btns, text="소개 글", command=self.show_intro, state="disabled")
        self.intro_btn.pack(side="left")
        self.state_lbl = ttk.Label(btns, text="", style="Hint.TLabel")
        self.state_lbl.pack(side="right", padx=8)
        info = ttk.Frame(bottom)
        info.pack(fill="x", pady=(4, 0))
        if not embedded:
            ttk.Label(info, text="고정한 줄은 다시 뽑아도 안 바뀌어요. 줄을 더블클릭하면 도형을 직접 고를 수 있어요. "
                                 "편하게↔빡세게는 마우스 속도 한계(1.6~3.0px/ms), 한 도형 안 최소 간격, 날카로운 꺾임 비율을 바꿔요. "
                                 "⚠ 표시는 손이 많이 빨라야 하거나 빽빽한 곳이에요.",
                      style="Hint.TLabel", wraplength=940).pack(anchor="w")
        ttk.Label(info, text="⚠ ENSO 에디터는 ensz를 불러올 때 노트 1~4개짜리 커스텀/변형 도형을 비슷한 기본 도형으로 바꿔 버려요. "
                             "게임 플레이에는 그대로 나오니, 출력한 ensz는 게임 '가져오기'로 바로 넣어 주세요. "
                             "에디터에서 열었다면 5번 탭의 '도형 복구'로 되돌릴 수 있어요.",
                  style="Warn.TLabel", wraplength=940).pack(anchor="w")
        self.rebuild_cands()
        self.show_style()
        self.show_strict()
        # 5번 탭에서 도형을 바꾸고 돌아오면 목록 숫자도 맞춘다
        self.bind("<Map>", lambda e: self.rebuild_cands() if e.widget is self else None, add="+")

    # ------------------------------------------------------------------
    def opt(self) -> A.Options:
        return A.Options(level=float(self.level_v.get()), repetition=float(self.rep_v.get()), seed=self.seed,
                         profile=self.app.settings.style_profile or None, streams=bool(self.streams.get()),
                         build=bool(self.build.get()), wind=bool(self.wind.get()),
                         clusters=bool(self.clusters.get()), stream_off=self.stream_off, relong=self.embedded,
                         cluster_first=bool(self.cluster_first.get()), slider_shape=float(self.slider_v.get()),
                         stream_long=self.stream_long, stream_short=self.stream_short,
                         tri_only=bool(self.tri_only.get()), tri_keys=self.tri_keys(),
                         slow_build_shapes=bool(self.slow_bw.get()), group_seed=self.group_seed,
                         stream_gap=self.stream_gap(), line_gap=self.line_gap(),
                         split_long=bool(self.split_long.get()), long_gap=self.long_gap())

    def long_gap(self):
        v = float(round(self.lng_v.get()))
        return A.LONG_GAP_MAX if v >= A.LONG_GAP_MAX - 5 else v

    def stream_gap(self):
        return None if self.sgap_auto.get() else float(round(self.sgap_v.get()))

    def line_gap(self):
        return None if self.lgap_auto.get() else float(round(self.lgap_v.get()))

    def tri_keys(self):
        k = getattr(self.app.settings, "tri_keys", None)
        return None if k is None else tuple(k)

    def gap_moved(self, kind):
        (self.sgap_auto if kind == "s" else self.lgap_auto).set(False)
        self.show_strict()

    def gap_auto_changed(self, kind):
        self.show_strict(set_auto=True)
        self.save_gaps()

    def save_gaps(self):
        st = self.app.settings
        st.stream_gap, st.line_gap = self.stream_gap(), self.line_gap()
        st.long_gap = self.long_gap()
        try:
            st.save()
        except OSError:
            pass

    def show_tri(self):
        keys = self.tri_keys()
        keys = list(A.TRI_ONLY_POOL) if keys is None else list(keys)
        lab = {c.key: c.label for c in self.cands}
        names = [lab[k] for k in keys if k in lab]
        self.tri_lbl.configure(text=" ".join(names) if names else "(없음 → 켜 둔 3노트 도형 아무거나)")

    def pick_tri(self):
        self.rebuild_cands()
        tri = [c for c in self.cands if c.notes == 3]
        keys = self.tri_keys()
        on = set(A.TRI_ONLY_POOL) if keys is None else set(keys)
        dlg = CandPicker(self, tri, "모인 3개에 쓸 도형 (체크한 것만)", single=False, checked=on, weights=False)
        self.wait_window(dlg)
        if dlg.result is not None:
            self.app.settings.tri_keys = [c.key for c in dlg.result]
            try:
                self.app.settings.save()
            except OSError:
                pass
            self.show_tri()

    def show_strict(self, set_auto: bool = False):
        """연타·직선 판정 막대 옆에 지금 난이도에서 그 구간이 어느 정도인지 보여 준다."""
        if not hasattr(self, "line_stats_lbl"):
            return
        ch = self.orig.get(self.cur_name) if self.level is not None and self.cur_name else None
        bpm = self.bpm_beat0(self.cur_name)[0] if ch is not None else 0.0
        o = self.opt()
        auto_s = A.auto_stream_gap(ch, o) if ch is not None else None
        li = self._line(ch, o) if ch is not None else None
        if set_auto:
            if self.sgap_auto.get() and auto_s:
                self.sgap_v.set(auto_s)
            if self.lgap_auto.get() and li:
                self.lgap_v.set(li["auto"])
        sg = o.stream_gap if o.stream_gap is not None else auto_s
        lg = o.line_gap if o.line_gap is not None else (li["auto"] if li else None)

        def ms_txt(x):
            if x is None:
                return "자동 (레벨을 열면 계산)"
            bt = A.beat_text(x, bpm)
            return f"{x:.0f}ms" + (f" ≈ {bt}" if bt else "")
        self.sgap_lbl.configure(text=("자동: " if o.stream_gap is None else "") + ms_txt(sg)
                                + " 이하로 7개 이상 이어지면 연타 (작을수록 빡셈)")
        if lg is not None and lg <= 0:
            self.lgap_lbl.configure(text="끔 (ㅡ ㅣ 한 노트 어디든 허용)")
        else:
            self.lgap_lbl.configure(text=("자동: " if o.line_gap is None else "") + ms_txt(lg)
                                    + " 이하 간격은 같은 간격끼리 도형 (짝 없을 때만 ㅡ ㅣ)")
        if self.lng_lbl is not None:
            lg2 = o.long_gap
            self.lng_lbl.configure(text="모든 슬라이더 롱노트" if lg2 >= A.LONG_GAP_MAX else
                                   ms_txt(lg2) + " 이하 간격 슬라이더만 롱노트 (더 느리면 일반 노트처럼 도형)")
            if ch is not None:
                inf = A.long_info(ch, lg2)
                self.lng_stats_lbl.configure(
                    text=f"{self.cur_name}: 슬라이더 {inf['sliders']}개 중 {inf['slow']}개({inf['slow_notes']}노트) → 도형"
                    if inf["sliders"] else f"{self.cur_name}: 슬라이더 없음")
            else:
                self.lng_stats_lbl.configure(text="")
        if ch is None:
            self.stats_lbl.configure(text="")
            self.line_stats_lbl.configure(text="")
            return
        if li["total"]:
            n = li["notes"] if o.line_gap is None or o.line_gap > 0 else 0
            main = f" · 이 난이도 기본 간격 {li['main']:.0f}ms" if li["main"] else ""
            self.line_stats_lbl.configure(
                text=f"{self.cur_name}: 직선 금지 {n}노트 / 전체 {li['total']}노트 ({n * 100 // li['total']}%){main}")
        secs = self._stream_secs()
        if secs is None:
            self.stats_lbl.configure(text="")
            return
        st = A.stream_summary(secs, o.stream_gap)
        lo, sp = st["long"], st["split"]
        if not lo["sections"] and not sp["sections"]:
            self.stats_lbl.configure(text=f"{self.cur_name}: 연타 구간 없음")
            return
        txt = f"{self.cur_name}: 연타 {lo['sections']}구간 · {lo['notes']}노트 · 총 {_dur(lo['ms'])} → 롱노트"
        if sp["sections"]:
            txt += f"   /   판정 밖 {sp['sections']}구간 {sp['notes']}노트 ({_dur(sp['ms'])}) → 도형으로 쪼갬"
        self.stats_lbl.configure(text=txt)

    def _line(self, ch, o):
        key = (self.cur_name, id(ch), o.line_gap)
        if key != self._line_key:
            self._line_info, self._line_key = A.line_info(ch, o), key
        return self._line_info

    def _stream_secs(self):
        """지금 난이도의 연타 구간 (설정이 바뀔 때만 다시 계산)."""
        if self.level is None or not self.cur_name or self.cur_name not in self.orig:
            return None
        if not self.cands:
            self.rebuild_cands()
        o = self.opt()
        key = (self.cur_name, id(self.orig[self.cur_name]), frozenset(o.stream_long), frozenset(o.stream_short),
               frozenset(o.stream_off), o.streams, o.build, o.wind, o.clusters, o.cluster_first, o.tri_only, o.tri_keys,
               o.split_long, o.slider_shape, o.long_gap,
               o.slow_build_shapes, tuple(sorted({c.notes for c in self.cands if c.enabled})))
        if key != self._secs_key:
            bpm, beat0 = self.bpm_beat0(self.cur_name)
            self._secs = A.stream_sections(self.orig[self.cur_name], self.cands, bpm, beat0, o)
            self._secs_key = key
        return self._secs

    def toggle_section(self):
        s = self.sel()
        if not s or self.level is None:
            messagebox.showinfo("연타 구간", "목록에서 ㅡ 연타(파란 줄)나, 꺼 둔 연타 구간의 줄을 골라 주세요.", parent=self)
            return
        g = self.groups[s[0]]
        if g.sid is None and g.was_sid is None:
            messagebox.showinfo("연타 구간", "고른 줄은 ㅡ 연타 구간이 아니에요.", parent=self)
            return
        bpm, beat0 = self.bpm_beat0(self.cur_name)
        self.rebuild_cands()
        start = g.start
        self.groups = A.toggle_stream(self.orig[self.cur_name], self.groups, s[0], self.cands, bpm, beat0, self.opt())
        self.fill()
        near = min(range(len(self.groups)), key=lambda i: abs(self.groups[i].start - start))
        self.tree.selection_set([str(near)])
        self.tree.see(str(near))
        self.preview()
        self.refresh_diffs()

    def _after_regroup(self, start):
        self.fill()
        near = min(range(len(self.groups)), key=lambda i: abs(self.groups[i].start - start))
        self.tree.selection_set([str(near)])
        self.tree.see(str(near))
        self.preview()
        self.refresh_diffs()

    def toggle_long(self):
        s = self.sel()
        g = self.groups[s[0]] if s and self.level is not None else None
        if g is None or (not g.stream and g.long_sid is None and g.strict_sid is None):
            messagebox.showinfo("연타 → 롱노트", "목록에서 ㅡ 연타 구간의 줄(파란 줄)이나 롱노트로 바꾼 연타 줄을 골라 주세요.",
                                parent=self)
            return
        bpm, beat0 = self.bpm_beat0(self.cur_name)
        self.rebuild_cands()
        start = g.start
        self.groups = A.toggle_stream_long(self.orig[self.cur_name], self.groups, s[0], self.cands, bpm, beat0,
                                           self.opt())
        self._after_regroup(start)

    def all_long(self):
        if self.level is None or not self.groups:
            return
        has_stream = any(g.stream or g.strict_sid is not None for g in self.groups)
        has_long = any(g.long_sid is not None for g in self.groups)
        if not has_stream and not has_long:
            messagebox.showinfo("연타 → 롱노트", "ㅡ 연타 구간이 없어요.", parent=self)
            return
        bpm, beat0 = self.bpm_beat0(self.cur_name)
        self.rebuild_cands()
        s = self.sel()
        start = self.groups[s[0]].start if s else self.groups[0].start
        self.groups = A.all_streams_long(self.orig[self.cur_name], self.groups, self.cands, bpm, beat0, self.opt(),
                                         on=has_stream)
        self._after_regroup(start)

    def sync_from_level(self):
        """레벨 정보 화면에서 난이도를 지우거나 이름을 바꿨으면 맞춘다."""
        if self.level is None:
            return
        names = list(self.level.diffs)
        if names == self.names:
            return
        for n in names:
            if n not in self.orig:
                self.orig[n] = self.level.diffs[n].copy()
        self.orig = {n: self.orig[n] for n in names}
        self.saved &= set(names)
        self.names = names
        if self.cur_name not in names:
            self.cur_name = names[0] if names else ""
            self.groups = []
            self.fill()
        self.refresh_diffs()

    def load_level(self, level: Level, label: str):
        """밖(한 번에 만들기 탭)에서 만든 레벨을 받는다."""
        self.level = level
        self.path = label
        self.names = list(level.diffs)
        self.orig = {n: c.copy() for n, c in level.diffs.items()}
        self.saved = set()
        self.stream_off = set()
        self.stream_long = set()
        self.stream_short = set()
        self.cur_name = self.names[0] if self.names else ""
        self.run_btn.configure(state="normal" if self.names else "disabled")
        self.groups = []
        self.refresh_diffs()
        self.fill()

    def show_style(self):
        p = style.get(self.app.settings.style_profile or None)
        self.style_lbl.configure(text=f"{p.get('name', '?')} (도형 {p.get('shapes', 0)}개)")

    def learn_style(self):
        paths = ask_open_many(self, "스타일을 배울 레벨들 (여러 개 고를 수 있어요)", [("ENSO 레벨", "*.ensz")])
        if not paths:
            return
        charts, names = [], []
        for p in paths:
            try:
                with open(p, "rb") as f:
                    lv = Level.from_ensz(f.read())
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("읽기 실패", f"{os.path.basename(p)}\n{e}", parent=self)
                return
            charts.extend(lv.diffs.values())
            names.append(lv.name or os.path.splitext(os.path.basename(p))[0])
        try:
            prof = style.learn(charts, name="배운 스타일: " + ", ".join(names)[:40])
        except ValueError as e:
            messagebox.showerror("스타일 배우기", str(e), parent=self)
            return
        self.app.settings.style_profile = prof
        self.app.settings.save()
        self.show_style()
        sz = prof["size"]
        messagebox.showinfo("스타일 배우기", f"도형 {prof['shapes']}개에서 배웠어요.\n\n"
                            f"노트 수 비율: 1개 {sz['1']:.0%} · 2개 {sz['2']:.0%} · 3개 {sz['3']:.0%} · 4개 {sz['4']:.0%}\n"
                            f"같은 도형 연속: {prof['repeat']:.0%} · 날카로운 꺾임: {prof['sharp']:.0%}\n\n"
                            "표본이 적으면 기본 스타일과 섞어서 써요. 다음 '자동 배치'부터 적용돼요.", parent=self)

    def reset_style(self):
        self.app.settings.style_profile = {}
        self.app.settings.save()
        self.show_style()

    def rebuild_cands(self):
        """게임 기본 도형 + 5번 탭 내 도형. '쓸 도형 고르기'에서 체크한 것만, 정한 비율대로."""
        mine = self.app.tab_shapes.lib.shapes if hasattr(self.app, "tab_shapes") else None
        self.cands = A.candidates(mine, self.use_var.get())
        st = self.app.settings
        off = set(st.shape_off or [])
        wts = st.shape_weight or {}
        for c in self.cands:
            c.enabled = c.key not in off
            try:
                c.weight = max(0.1, min(3.0, float(wts.get(c.key, 1.0))))
            except (TypeError, ValueError):
                c.weight = 1.0
        if hasattr(self, "cands_lbl"):
            n = sum(1 for c in self.cands if c.enabled)
            self.cands_lbl.config(text=f"쓰는 도형 {n}개 / {len(self.cands)}개")
        if hasattr(self, "tri_lbl"):
            self.show_tri()

    def open(self):
        if self.saved and not messagebox.askyesno(
                "레벨 열기", "저장한 난이도를 아직 출력하지 않았어요. 버리고 다른 레벨을 열까요?", parent=self):
            return
        if not self.confirm_discard():
            return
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
        self.path = p
        self.names = list(lv.diffs)
        self.orig = {n: c.copy() for n, c in lv.diffs.items()}
        self.saved = set()
        self.stream_off = set()
        self.stream_long = set()
        self.stream_short = set()
        best = max(self.names, key=lambda n: lv.diffs[n].solo_count)
        self.cur_name = best
        self.run_btn.configure(state="normal")
        self.groups = []
        self.refresh_diffs()
        self.fill()

    def label_of(self, n: str) -> str:
        return f"{n}  ✓ 저장됨" if n in self.saved else n

    def refresh_diffs(self):
        """콤보·상단 요약·버튼 상태를 지금 상태로."""
        if self.level is None:
            return
        self.diff_cb.configure(values=[self.label_of(n) for n in self.names])
        self.diff.set(self.label_of(self.cur_name))
        parts = []
        for n in self.names:
            if n in self.saved:
                parts.append(f"{n}: ✓")
            else:
                parts.append(f"{n}: solo {self.orig[n].solo_count}개")
        self.src.configure(text=f"{os.path.basename(self.path)} · " + ", ".join(parts))
        self.intro_btn.configure(state="normal")
        cur_saved = self.cur_name in self.saved
        self.save_btn.configure(state="normal" if self.groups else "disabled")
        self.undo_btn.configure(state="normal" if cur_saved else "disabled")
        self.out_btn.configure(state="normal" if (self.saved or self.groups) else "disabled")
        if self.groups:
            st = "배치 중 (아직 저장 안 함)"
        elif cur_saved:
            st = "이 난이도는 저장됨. 다시 배치하면 바꿀 수 있어요"
        else:
            st = ""
        self.state_lbl.configure(text=st + (f"   저장한 난이도 {len(self.saved)}개" if self.saved else ""))
        self.show_strict(set_auto=True)

    def confirm_discard(self) -> bool:
        if not self.groups:
            return True
        r = messagebox.askyesnocancel(
            "저장 안 한 배치", f"'{self.cur_name}' 난이도에 배치한 도형을 아직 저장하지 않았어요.\n"
                           "저장할까요? (아니요 = 버리기)", parent=self)
        if r is None:
            return False
        if r:
            self.save_diff()
        else:
            self.groups = []
        return True

    def switch_diff(self):
        if self.level is None:
            return
        idx = self.diff_cb.current()
        if idx < 0 or self.names[idx] == self.cur_name:
            self.refresh_diffs()
            return
        new = self.names[idx]
        if not self.confirm_discard():
            self.refresh_diffs()        # 콤보를 원래 난이도로 되돌림
            return
        self.cur_name = new
        self.stream_off = set()
        self.stream_long = set()
        self.stream_short = set()
        self.groups = []
        self.fill()
        self.cv.delete("all")
        self.pv_lbl.configure(text="")
        self.refresh_diffs()

    def save_diff(self):
        if self.level is None or not self.groups:
            return
        missing = sum(1 for g in self.groups if not g.fixed and not g.cand)
        if missing and not messagebox.askokcancel(
                "저장", f"도형을 못 정한 묶음이 {missing}개 있어요. 그 노트는 solo로 남아요. 저장할까요?", parent=self):
            return
        name = self.cur_name
        new = A.apply(self.orig[name], self.groups)
        new.meta = [list(x) for x in self.level.diffs[name].meta]     # 수치는 지금 레벨 값 유지
        self.level.diffs[name] = new
        self.saved.add(name)
        self.groups = []
        self.fill()
        self.cv.delete("all")
        self.pv_lbl.configure(text="")
        self.refresh_diffs()

    def unsave_diff(self):
        name = self.cur_name
        if self.level is None or name not in self.saved:
            return
        back = self.orig[name].copy()
        back.meta = [list(x) for x in self.level.diffs[name].meta]
        self.level.diffs[name] = back
        self.saved.discard(name)
        self.refresh_diffs()

    def bpm_beat0(self, name):
        c = self.level.diffs[name]
        dm = self.level.diff_media.get(name, {}).get("meta", {})
        bpm = float(dm.get("bpm") or c.get_float("bpm", self.level.bpm) or self.level.bpm)
        beat0 = int(float(dm.get("beat0") or c.get_float("beat0", self.level.beat0)))
        return bpm, beat0

    def run(self):
        if self.level is None:
            return
        name = self.cur_name
        chart = self.orig[name]
        if chart.solo_count == 0:
            messagebox.showinfo("자동 배치", "이 난이도에는 도형이 없는 노트가 없어요.", parent=self)
            return
        self.rebuild_cands()
        if not any(c.enabled for c in self.cands):
            messagebox.showerror("자동 배치", "쓸 도형이 하나도 없어요.", parent=self)
            return
        bpm, beat0 = self.bpm_beat0(name)
        self.group_seed = self.seed
        self.groups = A.auto_map(chart, self.cands, bpm, beat0, self.opt())
        self.fill()
        self.refresh_diffs()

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
            if g.warn and tag == "":
                tag = "warn"
            elif g.stream and tag == "":
                tag = "stream"
            elif (g.strict_sid is not None or g.yellow) and tag == "":
                tag = "strict"
            why = f"{g.warn} · {g.reason}" if g.warn else g.reason
            self.tree.insert("", "end", iid=str(i), tags=(tag,),
                             values=(_fmt(g.start), len(g.times), gaps, shape, why, "●" if g.locked else ""))
        if keep_sel:
            sel = [s for s in keep_sel if self.tree.exists(s)]
            if sel:
                self.tree.selection_set(sel)
                self.tree.see(sel[0])
        new = [g for g in self.groups if not g.fixed]
        if new:
            from collections import Counter
            top = Counter(g.cand.label for g in new if g.cand and not g.stream).most_common(5)
            streams = sum(1 for g in new if g.stream)
            warns = sum(1 for g in new if g.warn)
            self.stats.configure(text=f"새 도형 {sum(1 for g in new if g.cand)}개"
                                 + (f"\nㅡ 연타 구간 {streams}개" if streams else "")
                                 + (f"\n⚠ 확인할 곳 {warns}개" if warns else "")
                                 + "\n많이 쓴 도형:\n" + "\n".join(f"  {n} × {k}" for n, k in top))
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
        self.pv_lbl.configure(text=f"{_fmt(g.start)} · 노트 {len(g.times)}개\n{g.reason}" + (f"\n{g.warn}" if g.warn else ""))

    def reroll_all(self):
        if not self.groups:
            return
        self.seed += 1
        self.rebuild_cands()
        bpm, beat0 = self.bpm_beat0(self.cur_name)
        self.groups = A.regroup_all(self.orig[self.cur_name], self.groups, self.cands, bpm, beat0, self.opt())
        self.fill(self.tree.selection())
        self.preview()

    def reroll_sel(self):
        s = self.sel()
        if not s:
            messagebox.showinfo("다시 뽑기", "목록에서 다시 뽑을 줄을 골라 주세요. (Shift/Ctrl로 여러 줄)", parent=self)
            return
        self.seed += 1
        self.rebuild_cands()
        A.reroll(self.groups, self.cands, self.bpm_beat0(self.cur_name)[0], self.opt(), only=set(s))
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
        dlg = CandPicker(self, self.cands, "자동 배치에 쓸 도형 (체크한 것만 써요, 비율 1 = 보통, 0.1 = 약 10분의 1)",
                         single=False)
        self.wait_window(dlg)
        if dlg.result is not None:
            on = {c.key for c in dlg.result}
            st = self.app.settings
            shown = {c.key for c in self.cands}
            st.shape_off = sorted((set(st.shape_off or []) - shown) | {k for k in shown if k not in on})
            wts = {k: v for k, v in (st.shape_weight or {}).items() if k not in shown}
            wts.update({k: v for k, v in dlg.weights.items() if abs(v - 1.0) > 1e-9})
            st.shape_weight = wts
            st.save()
            self.rebuild_cands()

    def show_intro(self):
        if self.level is None:
            return
        from .intro_dialog import IntroDialog
        IntroDialog(self, self.app, self.level)

    def output(self):
        if self.level is None:
            return
        if self.before_output is not None and not self.before_output():
            return
        if self.groups:
            r = messagebox.askyesnocancel(
                "출력", f"'{self.cur_name}' 난이도 배치를 아직 저장하지 않았어요. 저장하고 출력할까요?\n"
                       "(아니요 = 이 배치는 빼고 출력)", parent=self)
            if r is None:
                return
            if r:
                self.save_diff()
                if self.groups:         # 저장을 취소한 경우
                    return
            else:
                self.groups = []
                self.fill()
        if not self.saved:
            messagebox.showinfo("출력", "저장한 난이도가 없어요. 자동 배치 후 '이 난이도 저장'을 눌러 주세요.", parent=self)
            self.refresh_diffs()
            return
        done_names = [n for n in self.names if n in self.saved]
        if not messagebox.askokcancel(
                "출력", "이 난이도들에 넣은 도형으로 새 폴더에 출력해요:\n\n" + "\n".join(f"  ✓ {n}" for n in done_names)
                + "\n\n나머지 난이도는 원래대로 들어가요.", parent=self):
            return
        lv = self.level
        settings = self.app.settings

        def work(task):
            os.makedirs(settings.save_dir, exist_ok=True)
            return lv.export_folder(settings.save_dir)

        def done(path):
            left = {n: lv.diffs[n].solo_count for n in done_names if lv.diffs[n].solo_count}
            messagebox.showinfo("출력 완료", f"저장했어요:\n{path}\n\n도형을 넣은 난이도: {', '.join(done_names)}"
                                + ("\n남은 solo 노트: " + ", ".join(f"{n} {k}개" for n, k in left.items()) if left else "")
                                + "\n게임 메인 화면의 '가져오기'로 .ensz를 넣으면 돼요.", parent=self)
            if settings.open_folder:
                open_folder(path)
            # 출력한 상태를 새 기준으로
            self.orig = {n: c.copy() for n, c in lv.diffs.items()}
            self.saved = set()
            self.groups = []
            self.fill()
            self.refresh_diffs()
        Task(self, "출력하는 중", work, done)


class CandPicker(tk.Toplevel):
    def __init__(self, parent, cands: list[A.Cand], title: str, single: bool, checked: set | None = None,
                 weights: bool = True):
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
        self.wvars = []
        self.weights: dict = {}
        ordered = sorted(cands, key=lambda c: (c.notes, c.kind != "mine", c.kind != "builtin", c.label))
        for i, c in enumerate(ordered):
            f = ttk.Frame(inner, padding=3)
            f.grid(row=i // 6, column=i % 6, sticky="n")
            cc = tk.Canvas(f, width=96, height=96, bg=BG, highlightthickness=0)
            cc.pack()
            draw_shape(cc, c.shape_points(), 96, pad=10)
            v = tk.BooleanVar(value=(c.key in checked) if checked is not None else (c.enabled and not single))
            txt = f"{c.label[:14]}\n노트 {c.notes}"
            if single:
                ttk.Button(f, text=txt, command=lambda c=c: self.pick(c)).pack(fill="x")
            else:
                ttk.Checkbutton(f, text=txt, variable=v).pack()
                if not weights:
                    self.vars.append((v, c))
                    continue
                wf = ttk.Frame(f)
                wf.pack()
                ttk.Label(wf, text="비율").pack(side="left")
                w = tk.StringVar(value=f"{c.weight:g}")
                ttk.Spinbox(wf, from_=0.1, to=3.0, increment=0.1, width=5, textvariable=w,
                            format="%.1f").pack(side="left", padx=2)
                self.wvars.append((w, c))
            self.vars.append((v, c))
        if not single:
            bf = ttk.Frame(self, padding=PAD)
            bf.pack(fill="x")
            ttk.Button(bf, text="확인", style="Accent.TButton", command=self.ok).pack(side="right")
            ttk.Button(bf, text="취소", command=self.destroy).pack(side="right", padx=4)
            ttk.Button(bf, text="모두 켜기", command=lambda: [v.set(True) for v, _ in self.vars]).pack(side="left")
            ttk.Button(bf, text="모두 끄기", command=lambda: [v.set(False) for v, _ in self.vars]).pack(
                side="left", padx=4)
            if weights:
                ttk.Button(bf, text="비율 모두 1로", command=lambda: [w.set("1") for w, _ in self.wvars]).pack(
                    side="left")
        self.grab_set()

    def pick(self, c):
        self.result = [c]
        self.destroy()

    def ok(self):
        self.result = [c for v, c in self.vars if v.get()]
        for w, c in self.wvars:
            try:
                x = float(w.get().replace(",", "."))
            except ValueError:
                x = c.weight
            self.weights[c.key] = round(max(0.1, min(3.0, x)), 2)
        self.destroy()
