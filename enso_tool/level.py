"""ENSO 레벨(.ensz) 모델: 불러오기, osu!에서 만들기, ensz/olz/폴더로 내보내기."""
from __future__ import annotations

import datetime as _dt
import io
import json
import math
import os
import posixpath
import zipfile
from dataclasses import dataclass, field

from .chart import (DEFAULT_DIFF_VALUE, DIFF_KEYS, EnsoChart, fmt_number, sanitize_difficulty_filename,
                    sanitize_folder_name, solo_shapes)
from .osu import OsuMap, find_file, new_mania_map

AUDIO_EXT = (".mp3", ".ogg", ".wav", ".opus")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
VIDEO_EXT = (".mp4", ".ogv")           # ENSO 0.7.0 부터 mp4 도 재생 (VideoStreamMP4)
ENSZ_ALLOWED = AUDIO_EXT + IMAGE_EXT + VIDEO_EXT + (".enso", ".ensh")


MAX_COLORS = 12


def order_stems(names: list[str]) -> dict[str, str]:
    """게임은 난이도를 .enso 파일 이름 순서(유니코드 순)로 보여 준다. 원하는 순서(names)가 되게
    파일 이름 앞에 _ 를 필요한 만큼만 붙인다. 게임은 이름을 보여 줄 때 _ 를 빈칸으로 바꾸고
    앞뒤 빈칸을 지우므로 화면에는 안 보인다. 이미 그 순서면 그대로."""
    names = list(names)
    cnt = [0] * len(names)
    for i in range(len(names) - 2, -1, -1):     # 뒤에서부터: 다음 이름보다 앞에 오게 하는 만큼만
        cnt[i] = cnt[i + 1] + (0 if names[i] < names[i + 1] else 1)
    return {n: "_" * c + n for n, c in zip(names, cnt)}


@dataclass
class MediaFile:
    name: str
    data: bytes


@dataclass
class Level:
    name: str = ""
    source: str = ""
    mapper: str = ""
    colors: list[str] = field(default_factory=lambda: ["#FDB9D0", "#9DE2DB"])
    preview_start: int = 0
    bpm: float = 120.0
    beat0: int = 0
    audio: MediaFile | None = None
    bg: MediaFile | None = None
    video: MediaFile | None = None
    diffs: dict[str, EnsoChart] = field(default_factory=dict)        # 이름(파일 이름) → 채보
    osu_templates: dict[str, OsuMap] = field(default_factory=dict)   # 이름 → 원래 osu 맵 (있으면 보존)
    extra_meta: dict[str, str] = field(default_factory=dict)         # end_song_position 등
    needs_check: set[str] = field(default_factory=set)               # 확인 화면에서 노란색으로 보일 항목
    # 난이도별로 다른 음원/영상/메타 (배속 난이도). 이름 → {"song": MediaFile, "video": MediaFile|None, "meta": {}}
    diff_media: dict[str, dict] = field(default_factory=dict)
    # ensz 안의 도형 묶음(.ensh). 5번 탭 가져오기용으로만 읽고, 내보낼 때는 안 넣는다
    # (게임이 가져올 때 라이브러리에 도형을 더하므로. 게임 커스텀 도형 = 내 도형만)
    extra_files: list[MediaFile] = field(default_factory=list)

    # ------------------------------------------------------------ 불러오기
    @classmethod
    def from_ensz(cls, data: bytes) -> "Level":
        lv = cls()
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            files = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}
        charts = sorted(k for k in files if k.lower().endswith(".enso"))
        if not charts:
            raise ValueError(".ensz 안에 .enso 채보가 없어요")
        base = posixpath.dirname(charts[0])
        first = None
        parsed = {}
        stems = [posixpath.splitext(posixpath.basename(k))[0] for k in charts]
        clean = [x.lstrip("_") or x for x in stems]
        if len(set(clean)) != len(clean):
            clean = stems        # 앞 _ 를 떼면 이름이 겹치면 그대로
        for k, name in zip(charts, clean):
            c = EnsoChart.parse(files[k].decode("utf-8", "replace"))
            lv.diffs[name] = c
            parsed[name] = c
            first = first or c
        # 기본 음원 = 배속 표시(1.2x)가 없는 첫 난이도의 음원
        from .rate import is_rate_diff  # noqa: PLC0415 (순환 import 방지)
        main = next((parsed[n] for n in parsed if not is_rate_diff(n)), first)
        lv._read_common(main)

        def media(key, chart=None):
            v = ((chart or main).get(key) or "").strip()
            if not v:
                return None
            rel = v[2:] if v.startswith("./") else v
            path = posixpath.normpath(posixpath.join(base, rel)) if base else rel
            k = path if path in files else find_file(files, rel)
            return MediaFile(posixpath.basename(k), files[k]) if k else None

        lv.audio = media("song")
        lv.bg = media("bg")
        lv.video = media("video_bg")
        def own_song(c) -> bool:
            """커버처럼 기본 음원과 다른 음원을 쓰는 난이도."""
            s = media("song", c)
            return s is not None and lv.audio is not None and s.name != lv.audio.name

        if lv.video is None:
            # 기본 난이도에 영상이 안 적혀 있어도, 다른 난이도가 쓰거나 ensz 안에 영상이 하나뿐이면 그걸 쓴다
            # (자기 음원을 쓰는 커버 난이도의 영상은 빼고)
            for n, c in parsed.items():
                if not is_rate_diff(n) and not own_song(c) and media("video_bg", c):
                    lv.video = media("video_bg", c)
                    break
        if lv.video is None:
            other_videos = {v.name for c in parsed.values() if own_song(c) for v in [media("video_bg", c)] if v}
            vids = [k for k in files if k.lower().endswith(VIDEO_EXT)
                    and posixpath.basename(k) not in other_videos
                    and not is_rate_diff(posixpath.splitext(posixpath.basename(k))[0])]
            if len(vids) == 1:
                lv.video = MediaFile(posixpath.basename(vids[0]), files[vids[0]])
        lv.extra_files = [MediaFile(posixpath.basename(k), files[k]) for k in sorted(files)
                          if k.lower().endswith(".ensh")]
        for name, c in parsed.items():
            song, video = media("song", c), media("video_bg", c)
            same_song = (song is None or lv.audio is None or song.name == lv.audio.name)
            same_video = video is None or lv.video is None or video.name == lv.video.name
            if same_song and same_video:
                continue
            meta = {k: c.get(k) for k in ("preview_start", "bpm", "beat0", "end_song_position") if c.get(k)}
            lv.diff_media[name] = {"song": song or lv.audio, "video": video, "meta": meta}
        if lv.audio is None:
            lv.needs_check.add("audio")
        return lv

    def _read_common(self, c: EnsoChart) -> None:
        self.name = c.get("name", "") or ""
        self.source = c.get("source", "") or ""
        self.mapper = c.get("mapper", "") or ""
        try:
            cols = json.loads(c.get("color_scheme", "[]") or "[]")
            if isinstance(cols, list) and cols:
                self.colors = [str(x) for x in cols][:MAX_COLORS]
        except ValueError:
            pass
        self.preview_start = int(c.get_float("preview_start", 0))
        self.bpm = c.get_float("bpm", 120.0)
        self.beat0 = int(c.get_float("beat0", 0))
        if c.get("end_song_position"):
            self.extra_meta["end_song_position"] = c.get("end_song_position")

    @classmethod
    def from_osu(cls, selected: list[tuple[OsuMap, str]], files: dict[str, bytes], *, mapper: str,
                 all_maps: list[OsuMap] | None = None, default_values: dict | None = None,
                 audio_duration_ms: int | None = None, long_notes: bool = False,
                 flicks_per_sec: float = 2.0) -> "Level":
        """selected: [(osu 맵, ENSO 난이도 이름)] — 비어 있으면 빈 난이도 하나.
        long_notes: 스탠다드 맵의 슬라이더를 ENSO 롱노트(선 왕복, spam)로 (시작·틱·왕복점·끝이 노트)."""
        ref = selected[0][0] if selected else (all_maps or [None])[0]
        if ref is None:
            raise ValueError("osu! 맵이 없어요")
        lv = cls(name=ref.title, source=ref.artist, mapper=mapper)
        if not mapper.strip():
            lv.needs_check.add("mapper")
        ak = find_file(files, ref.audio_filename)
        if not ak:
            raise ValueError(f"비트맵 안에서 음원({ref.audio_filename})을 찾지 못했어요")
        lv.audio = MediaFile(posixpath.basename(ak), files[ak])
        bk = find_file(files, ref.background or "")
        if bk and bk.lower().endswith(IMAGE_EXT):
            lv.bg = MediaFile(posixpath.basename(bk), files[bk])
        else:
            lv.needs_check.add("bg")
        bb = ref.bpm_beat0
        if bb:
            lv.bpm, lv.beat0 = round(bb[0], 3), bb[1]
        else:
            lv.needs_check.add("bpm")
        if ref.preview_time is not None:
            lv.preview_start = ref.preview_time
        else:
            lv.preview_start = int((audio_duration_ms or 0) * 0.4)
            lv.needs_check.add("preview_start")
        lv.needs_check.update({"colors", "diff_values"})
        values = default_values or {k: DEFAULT_DIFF_VALUE for k in DIFF_KEYS}
        for m, name in selected:
            c = EnsoChart()
            for k in DIFF_KEYS:
                c.set(k, fmt_number(values.get(k, DEFAULT_DIFF_VALUE)))
            if long_notes and m.mode != 3:
                from .automap import cand_shape, long_cand
                circles, sliders, _ = m.std_objects()
                c.shapes = solo_shapes(circles) + [cand_shape(long_cand("HLine", len(ts)), ts) for ts in sliders]
                c.shapes.sort(key=lambda sh: sh.first_time())
            else:
                c.shapes = solo_shapes(m.timing_times())
            c.add_flickers(m.spinner_flickers(flicks_per_sec))     # 스피너 → 플리커 (자동)
            lv.diffs[name] = c
            lv.osu_templates[name] = m
        if not selected:
            lv.add_empty_diff("normal", values)
        return lv

    @classmethod
    def from_audio(cls, audio: MediaFile, *, title: str, mapper: str, default_values=None,
                   video: MediaFile | None = None, audio_duration_ms: int | None = None) -> "Level":
        lv = cls(name=title, mapper=mapper, audio=audio, video=video)
        lv.preview_start = int((audio_duration_ms or 0) * 0.4)
        lv.needs_check.update({"source", "bpm", "bg", "colors", "preview_start", "diff_values"})
        if not mapper.strip():
            lv.needs_check.add("mapper")
        lv.add_empty_diff("normal", default_values)
        return lv

    def add_empty_diff(self, name: str, values: dict | None = None) -> str:
        name = self.unique_diff_name(name)
        c = EnsoChart()
        values = values or {}
        for k in DIFF_KEYS:
            c.set(k, fmt_number(values.get(k, DEFAULT_DIFF_VALUE)))
        self.diffs[name] = c
        return name

    def unique_diff_name(self, name: str) -> str:
        base = sanitize_difficulty_filename(name)
        n, out = 1, base
        while out in self.diffs:
            n += 1
            out = f"{base}_{n}"
        return out

    def stars(self, name: str) -> float:
        """게임 목록에 보일 별점 (내보낼 채보 그대로, ENSO 0.7.0 공식)."""
        return self.export_chart(name).overall_difficulty()

    def game_order(self) -> list[str]:
        """게임(0.7.0) 난이도 목록 순서: 별 낮은 순, 별이 같으면 파일 이름 순 (게임 정렬 그대로)."""
        from .stars import godot_sort
        stems = self.file_stems()
        stars = {n: self.stars(n) for n in self.diffs}
        names = sorted(self.diffs, key=lambda n: stems[n] + ".enso")

        def less(a, b):
            da, db = stars[a], stars[b]
            if math.isclose(da, db, rel_tol=1e-5, abs_tol=1e-5):
                return (stems[a] + ".enso").lower() < (stems[b] + ".enso").lower()
            return da < db
        return godot_sort(names, less)

    def file_stems(self) -> dict[str, str]:
        """.enso 파일 이름. 게임은 이름 순으로 첫 파일의 메타(제목·음원·배경)를 레벨 정보로 쓰므로,
        첫 파일이 배속·커버처럼 자기 음원을 쓰는 난이도가 되지 않게 필요할 때만 앞에 _ 를 붙인다.
        (0.7.0 부터 난이도 목록 순서는 게임이 별점으로 정한다.)"""
        names = list(self.diffs)
        plain = {n: n for n in names}
        if not names:
            return plain
        first = min(names)
        if first not in self.diff_media:
            return plain
        mains = [n for n in names if n not in self.diff_media]
        if not mains:
            return plain
        pick = min(mains)
        rest = sorted(n for n in names if n != pick)
        return order_stems([pick] + rest)

    def rename_diff(self, old: str, new: str) -> str:
        new = sanitize_difficulty_filename(new).lstrip("_") or "difficulty"     # 앞 _ 는 순서용
        if new == old:
            return old
        if new in self.diffs:
            raise ValueError(f"'{new}' 난이도가 이미 있어요")
        self.diffs = {(new if k == old else k): v for k, v in self.diffs.items()}
        if old in self.diff_media:
            self.diff_media[new] = self.diff_media.pop(old)
        if old in self.osu_templates:
            self.osu_templates[new] = self.osu_templates.pop(old)
        return new

    # ------------------------------------------------------------ 검사
    def problems(self) -> list[str]:
        out = []
        if not self.name.strip():
            out.append("제목이 비어 있어요")
        if "enso" in self.mapper.lower():
            out.append("제작자 이름에 'enso'가 들어가면 게임이 레벨을 거부해요")
        if not self.mapper.strip():
            out.append("제작자 이름이 비어 있어요")
        if self.audio is None:
            out.append("음원이 없어요")
        elif not self.audio.name.lower().endswith(AUDIO_EXT):
            out.append(f"ENSO가 재생하지 못하는 음원 형식이에요: {self.audio.name}")
        if self.bg and not self.bg.name.lower().endswith(IMAGE_EXT):
            out.append(f"ENSO가 쓰지 못하는 이미지 형식이에요: {self.bg.name}")
        if self.video and not self.video.name.lower().endswith(VIDEO_EXT):
            out.append("영상은 .mp4 나 .ogv 여야 해요 (다른 형식은 영상 넣기로 변환)")
        if not self.diffs:
            out.append("난이도가 하나도 없어요")
        if self.bpm <= 0:
            out.append("BPM은 0보다 커야 해요")
        return out

    # ------------------------------------------------------------ 내보내기
    @property
    def folder_name(self) -> str:
        return sanitize_folder_name(f"{self.name} by {self.source} mapped by {self.mapper}")

    def chart_text(self, name: str) -> str:
        return self.export_chart(name).to_text()

    def export_chart(self, name: str) -> EnsoChart:
        """내보낼 때의 채보 (레벨 공통 메타·미디어 경로를 넣은 복사본)."""
        c = self.diffs[name].copy()
        c.set("name", self.name)
        c.set("source", self.source)
        c.set("mapper", self.mapper)
        c.set("song", f"./{self.audio.name}" if self.audio else "")
        c.set("color_scheme", "[" + ", ".join(f'"{x}"' for x in self.colors) + "]")
        c.set("preview_start", str(int(self.preview_start)))
        c.set("bpm", fmt_number(round(self.bpm, 3)))
        c.set("beat0", str(int(self.beat0)))
        if "end_song_position" not in self.extra_meta:
            c.set("end_song_position", "")      # 레벨 수정에서 지운 곡 끝 위치
        for k, v in self.extra_meta.items():
            c.set(k, v)
        for k in DIFF_KEYS:
            if c.get(k) in (None, ""):
                c.set(k, fmt_number(DEFAULT_DIFF_VALUE))
        c.set("bg", f"./{self.bg.name}" if self.bg else "")
        c.set("video_bg", f"./{self.video.name}" if self.video else "")
        dm = self.diff_media.get(name)
        if dm:
            if dm.get("song"):
                c.set("song", f"./{dm['song'].name}")
            c.set("video_bg", f"./{dm['video'].name}" if dm.get("video") else "")
            for k, v in (dm.get("meta") or {}).items():
                c.set(k, v)
        return c

    def media_files(self) -> list[MediaFile]:
        """ensz 에 들어갈 미디어 (난이도별 배속 음원/영상 포함, 이름 중복 제거)."""
        out, seen = [], set()
        extra = []
        for name in self.diffs:
            dm = self.diff_media.get(name) or {}
            extra += [dm.get("song"), dm.get("video")]
        for mf in [self.audio, self.bg, self.video] + extra:
            if mf and mf.name not in seen:
                seen.add(mf.name)
                out.append(mf)
        return out

    def to_ensz(self) -> bytes:
        probs = [p for p in self.problems() if "비어" not in p or "제목" in p]
        if self.audio is None:
            raise ValueError("음원이 없어요")
        buf = io.BytesIO()
        folder = self.folder_name
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(zipfile.ZipInfo(folder + "/"), b"")
            for mf in self.media_files():
                z.writestr(f"{folder}/{mf.name}", mf.data, compress_type=zipfile.ZIP_STORED)
            stems = self.file_stems()
            for name in self.diffs:
                z.writestr(f"{folder}/{stems[name]}.enso", self.chart_text(name).encode("utf-8"),
                           compress_type=zipfile.ZIP_DEFLATED)
        del probs
        return buf.getvalue()

    def osu_maps(self) -> dict[str, OsuMap]:
        out = {}
        for name, chart in self.diffs.items():
            times = chart.all_times
            tpl = self.osu_templates.get(name)
            if tpl is not None and tpl.mode != 3:
                tpl = None      # 스탠다드/태고 원본은 편집용 4K mania 로 새로 만든다
            dm = self.diff_media.get(name)
            if dm:
                meta = dm.get("meta") or {}
                song = dm.get("song") or self.audio
                out[name] = new_mania_map(
                    title=self.name, artist=self.source, creator=self.mapper, version=name,
                    audio=song.name if song else "audio.mp3", background=self.bg.name if self.bg else None,
                    bpm=float(meta.get("bpm", self.bpm)), beat0=int(float(meta.get("beat0", self.beat0))),
                    preview=int(float(meta["preview_start"])) if meta.get("preview_start") else None, times=times)
                continue
            if tpl is not None:
                m = tpl.with_changes(version=name, audio=self.audio.name if self.audio else None,
                                     background=self.bg.name if self.bg else None, column_times=times)
            else:
                m = new_mania_map(title=self.name, artist=self.source, creator=self.mapper, version=name,
                                  audio=self.audio.name if self.audio else "audio.mp3",
                                  background=self.bg.name if self.bg else None, bpm=self.bpm,
                                  beat0=self.beat0, preview=self.preview_start or None, times=times)
            out[name] = m
        return out

    def to_olz(self) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for mf in self.media_files():
                if mf is not self.video and not mf.name.lower().endswith(VIDEO_EXT + (".ensh",)):
                    z.writestr(mf.name, mf.data, compress_type=zipfile.ZIP_STORED)
            used = set()
            for name, m in self.osu_maps().items():
                fn = m.file_name_for()
                if fn in used:
                    fn = fn[:-4] + f" ({name}).osu"
                used.add(fn)
                z.writestr(fn, m.to_text().encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        return buf.getvalue()

    def export_folder(self, root: str, now: _dt.datetime | None = None) -> str:
        """root/<제목_YYYY-MM-DD_HHmm>/ 에 ensz, olz, 음원을 저장하고 폴더 경로를 돌려준다."""
        now = now or _dt.datetime.now()
        title = _win_safe(self.name) or "untitled"
        base = os.path.join(root, f"{title}_{now:%Y-%m-%d_%H%M}")
        path, n = base, 1
        while os.path.exists(path):
            n += 1
            path = f"{base}_{n}"
        if self.audio and not self.audio.name.lower().endswith(".mp3"):
            from .media import to_mp3          # ensz·olz·mp3 모두 같은 mp3
            self.audio = to_mp3(self.audio)
        os.makedirs(path)
        ensz = self.to_ensz()
        olz = self.to_olz()
        with open(os.path.join(path, f"{title}.ensz"), "wb") as f:
            f.write(ensz)
        with open(os.path.join(path, f"{title}.olz"), "wb") as f:
            f.write(olz)
        if self.audio:
            ext = os.path.splitext(self.audio.name)[1].lower() or ".mp3"
            with open(os.path.join(path, f"{title}{ext}"), "wb") as f:
                f.write(self.audio.data)
        return path


def _win_safe(s: str) -> str:
    out = "".join("_" if c in '\\/:*?"<>|' or ord(c) < 32 else c for c in s).strip().rstrip(".")
    return out[:80].strip()
