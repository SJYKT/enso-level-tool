"""ENSO level (.ensz) model: load, make from osu!, export to .ensz / folder."""
from __future__ import annotations

import datetime as _dt
import io
import json
import os
import posixpath
import zipfile
from dataclasses import dataclass, field

from .chart import (DEFAULT_DIFF_VALUE, DIFF_KEYS, EnsoChart, fmt_number, sanitize_difficulty_filename,
                    sanitize_folder_name, solo_shapes)
from . import convert
from .osu import OsuMap, find_file

AUDIO_EXT = (".mp3", ".ogg", ".wav", ".opus")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
ENSZ_ALLOWED = AUDIO_EXT + IMAGE_EXT + (".ogv", ".enso")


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

    # ------------------------------------------------------------ 불러오기
    @classmethod
    def from_ensz(cls, data: bytes) -> "Level":
        lv = cls()
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            files = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}
        charts = sorted(k for k in files if k.lower().endswith(".enso"))
        if not charts:
            raise ValueError("There is no .enso chart inside the .ensz")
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
            ogvs = [k for k in files if k.lower().endswith(".ogv")
                    and posixpath.basename(k) not in other_videos
                    and not is_rate_diff(posixpath.splitext(posixpath.basename(k))[0])]
            if len(ogvs) == 1:
                lv.video = MediaFile(posixpath.basename(ogvs[0]), files[ogvs[0]])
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
    def from_osu(cls, selected: list, files: dict[str, bytes], *, mapper: str,
                 all_maps: list[OsuMap] | None = None, default_values: dict | None = None,
                 audio_duration_ms: int | None = None) -> "Level":
        """selected: [(osu 맵, ENSO 난이도 이름)] — 비어 있으면 빈 난이도 하나.
        long_notes: 스탠다드 맵의 슬라이더를 ENSO 롱노트(선 왕복, spam)로 (시작·틱·왕복점·끝이 노트)."""
        ref = selected[0][0] if selected else (all_maps or [None])[0]
        if ref is None:
            raise ValueError("There is no osu! map")
        lv = cls(name=ref.title, source=ref.artist, mapper=mapper)
        if not mapper.strip():
            lv.needs_check.add("mapper")
        ak = find_file(files, ref.audio_filename)
        if not ak:
            raise ValueError(f"Could not find the audio ({ref.audio_filename}) in the beatmap")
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
        for m, name, opt in selected:
            c = EnsoChart()
            for k in DIFF_KEYS:
                c.set(k, fmt_number(values.get(k, DEFAULT_DIFF_VALUE)))
            convert.apply(c, convert.convert(m, opt))
            lv.diffs[name] = c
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

    def move_diff(self, name: str, delta: int) -> None:
        """난이도 순서를 옮긴다 (게임 목록 순서)."""
        names = list(self.diffs)
        i = names.index(name)
        j = max(0, min(len(names) - 1, i + delta))
        if i == j:
            return
        names.insert(j, names.pop(i))
        self.diffs = {n: self.diffs[n] for n in names}

    def file_stems(self) -> dict[str, str]:
        return order_stems(list(self.diffs))

    def order_problem(self) -> str:
        """정한 순서가 게임에서 그대로 안 나오면 이유."""
        stems = self.file_stems()
        got = sorted(self.diffs, key=lambda n: stems[n])
        if got == list(self.diffs):
            return ""
        bad = [n for n in self.diffs if n and n[0] < "_"]
        return ("Difficulty names that start with a number or symbol cannot be ordered in the game: " + ", ".join(bad)
                + ". Please start them with a letter.") if bad else "The game may not show them in this order."

    def rename_diff(self, old: str, new: str) -> str:
        new = sanitize_difficulty_filename(new).lstrip("_") or "difficulty"     # 앞 _ 는 순서용
        if new == old:
            return old
        if new in self.diffs:
            raise ValueError(f"A difficulty named '{new}' already exists")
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
            out.append("The title is empty")
        if "enso" in self.mapper.lower():
            out.append("The game rejects levels whose mapper name contains 'enso'")
        if not self.mapper.strip():
            out.append("The mapper name is empty")
        if self.audio is None:
            out.append("There is no audio")
        elif not self.audio.name.lower().endswith(AUDIO_EXT):
            out.append(f"ENSO cannot play this audio format: {self.audio.name}")
        if self.bg and not self.bg.name.lower().endswith(IMAGE_EXT):
            out.append(f"ENSO cannot use this image format: {self.bg.name}")
        if self.video and not self.video.name.lower().endswith(".ogv"):
            out.append("The video must be .ogv (add an mp4 with Add video to convert it)")
        if not self.diffs:
            out.append("There are no difficulties")
        if self.bpm <= 0:
            out.append("BPM must be greater than 0")
        return out

    # ------------------------------------------------------------ 내보내기
    @property
    def folder_name(self) -> str:
        return sanitize_folder_name(f"{self.name} by {self.source} mapped by {self.mapper}")

    def chart_text(self, name: str) -> str:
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
        return c.to_text()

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
        probs = [p for p in self.problems() if "empty" not in p or "title" in p]
        if self.audio is None:
            raise ValueError("There is no audio")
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

    def export_folder(self, root: str, now: _dt.datetime | None = None) -> str:
        """root/<제목_YYYY-MM-DD_HHmm>/ 에 ensz, olz, 음원을 저장하고 폴더 경로를 돌려준다."""
        now = now or _dt.datetime.now()
        title = _win_safe(self.name) or "untitled"
        base = os.path.join(root, f"{title}_{now:%Y-%m-%d_%H%M}")
        path, n = base, 1
        while os.path.exists(path):
            n += 1
            path = f"{base}_{n}"
        os.makedirs(path)
        ensz = self.to_ensz()
        with open(os.path.join(path, f"{title}.ensz"), "wb") as f:
            f.write(ensz)
        if self.audio:
            ext = os.path.splitext(self.audio.name)[1].lower() or ".mp3"
            with open(os.path.join(path, f"{title}{ext}"), "wb") as f:
                f.write(self.audio.data)
        return path


def _win_safe(s: str) -> str:
    out = "".join("_" if c in '\\/:*?"<>|' or ord(c) < 32 else c for c in s).strip().rstrip(".")
    return out[:80].strip()
