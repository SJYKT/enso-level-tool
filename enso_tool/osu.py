"""osu! (.osu / .osz / .olz) 읽기와 4K mania 맵 쓰기."""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field

TIMING_COLUMN = 0  # 1번 칸 (맨 왼쪽)
MERGE_MS = 10      # 이 안으로 붙은 노트는 하나로 합침 (겹쳐 찍힌 노트 -> solo 하나 남는 문제 방지)
OPTIONS = {"slider_ends": False,   # 설정 탭에서 바꿈
           "small_slider": 1.0}    # 작은 슬라이더 = 길이 ≤ 노트 원 반지름 × 이 값 (0 = 끔)


@dataclass
class HitObject:
    x: int
    y: int
    time: float
    type: int
    rest: str  # hitSound 이후 원문 (예: "0,0:0:0:0:")

    def column(self, keys: int) -> int:
        return min(max(int(self.x * keys // 512), 0), keys - 1)


@dataclass
class OsuMap:
    lines: list[str]                      # 원문 줄 (HitObjects 제외 섹션 보존용)
    sections: dict[str, list[str]] = field(default_factory=dict)
    hit_objects: list[HitObject] = field(default_factory=list)
    file_name: str = ""

    # ----- 편의 속성 -----
    def kv(self, section: str) -> dict[str, str]:
        out = {}
        for line in self.sections.get(section, []):
            if ":" in line:
                k, v = line.split(":", 1)
                out[k.strip()] = v.strip()
        return out

    @property
    def general(self): return self.kv("General")

    @property
    def metadata(self): return self.kv("Metadata")

    @property
    def difficulty(self): return self.kv("Difficulty")

    @property
    def mode(self) -> int:
        try:
            return int(self.general.get("Mode", "0"))
        except ValueError:
            return 0

    @property
    def keys(self) -> int:
        try:
            return max(1, round(float(self.difficulty.get("CircleSize", "4"))))
        except ValueError:
            return 4

    @property
    def version(self) -> str:
        return self.metadata.get("Version", "") or "Difficulty"

    @property
    def title(self) -> str:
        m = self.metadata
        return m.get("TitleUnicode") or m.get("Title", "")

    @property
    def artist(self) -> str:
        m = self.metadata
        return m.get("ArtistUnicode") or m.get("Artist", "")

    @property
    def audio_filename(self) -> str:
        return self.general.get("AudioFilename", "")

    @property
    def preview_time(self) -> int | None:
        try:
            v = int(float(self.general.get("PreviewTime", "-1")))
        except ValueError:
            return None
        return v if v >= 0 else None

    @property
    def background(self) -> str | None:
        for line in self.sections.get("Events", []):
            p = [x.strip() for x in line.split(",")]
            if len(p) >= 3 and p[0] == "0" and p[1] == "0":
                return p[2].strip('"')
        return None

    @property
    def video(self) -> tuple[str, int] | None:
        """(파일 이름, 시작 오프셋 ms)"""
        for line in self.sections.get("Events", []):
            p = [x.strip() for x in line.split(",")]
            if len(p) >= 3 and p[0] in ("Video", "1"):
                try:
                    return p[2].strip('"'), int(float(p[1]))
                except ValueError:
                    return p[2].strip('"'), 0
        return None

    @property
    def red_lines(self) -> list[tuple[float, float]]:
        """(time ms, beatLength ms) — 빨간(비상속) 타이밍 포인트"""
        out = []
        for line in self.sections.get("TimingPoints", []):
            p = line.split(",")
            if len(p) < 2:
                continue
            try:
                t, bl = float(p[0]), float(p[1])
            except ValueError:
                continue
            uninherited = len(p) < 7 or p[6].strip() == "1"
            if uninherited and bl > 0:
                out.append((t, bl))
        return out

    @property
    def bpm_beat0(self) -> tuple[float, int] | None:
        r = self.red_lines
        if not r:
            return None
        t, bl = r[0]
        return 60000.0 / bl, int(round(t))

    def column_times(self, column: int = TIMING_COLUMN, offset: int = 0) -> list[int]:
        k = self.keys
        ts = {int(round(h.time + offset)) for h in self.hit_objects if h.column(k) == column}
        return sorted(t for t in ts if t >= 0)

    def _timing_at(self, t: float) -> tuple[float, float]:
        """(beatLength, SV 배수) at time t"""
        bl, sv = 500.0, 1.0
        pts = []
        for line in self.sections.get("TimingPoints", []):
            p = line.split(",")
            try:
                pts.append((float(p[0]), float(p[1]), len(p) < 7 or p[6].strip() == "1"))
            except (ValueError, IndexError):
                continue
        pts.sort(key=lambda x: x[0])
        for pt, v, red in pts:
            if pt > t + 1e-6:
                break
            if red and v > 0:
                bl, sv = v, 1.0
            elif not red and v < 0:
                sv = max(0.1, min(10.0, -100.0 / v))
        return bl, sv

    def _slider_mult(self) -> float:
        try:
            return float(self.difficulty.get("SliderMultiplier", "1.4"))
        except ValueError:
            return 1.4

    def circle_radius(self) -> float:
        """스탠다드 노트 원 반지름 (osu! 픽셀): 54.4 - 4.48 × CS."""
        try:
            cs = float(self.difficulty.get("CircleSize", "5"))
        except ValueError:
            cs = 5.0
        return max(1.0, 54.4 - 4.48 * cs)

    def is_small_slider(self, h: HitObject, ratio: float | None = None) -> bool:
        """마우스를 가만히 둬도 되는 슬라이더: 길이가 노트 원 반지름 × ratio 이하 (공이 첫 원 밖으로 안 나감).
        스탠다드만 (태고·캐치는 원 크기 뜻이 다름)."""
        ratio = OPTIONS["small_slider"] if ratio is None else ratio
        if self.mode != 0 or not ratio or ratio <= 0 or not h.type & 2:
            return False
        try:
            length = float(h.rest.split(",")[3])
        except (ValueError, IndexError):
            return False
        return length <= self.circle_radius() * ratio

    def slider_times(self, h: HitObject) -> list[float]:
        """슬라이더 하나의 노트 시간: 시작, 틱(SliderTickRate), 왕복점, 끝.
        osu! lazer 와 같이 틱 간격 = beatLength / tickRate (SV 와 무관), 끝에서 10ms 안의 틱은 뺀다.
        작은 슬라이더(is_small_slider)는 왕복이 있으면 시작·끝만, 한 번이면 시작만 (사용자 규칙)."""
        p = h.rest.split(",")
        try:
            slides, length = max(1, int(p[2])), float(p[3])
        except (ValueError, IndexError):
            return [h.time]
        bl, sv = self._timing_at(h.time)
        span = length / (self._slider_mult() * 100.0 * sv) * bl
        if span <= 0:
            return [h.time]
        if self.is_small_slider(h):
            return [h.time] if slides == 1 else [h.time, h.time + slides * span]
        try:
            rate = float(self.difficulty.get("SliderTickRate", "1"))
        except ValueError:
            rate = 1.0
        tick_dt = bl / rate if rate > 0 else 10 ** 9
        ticks = []
        k = 1
        while k * tick_dt < span - 10 and len(ticks) < 64:
            ticks.append(k * tick_dt)
            k += 1
        out = [h.time]
        for r in range(slides):
            base = h.time + r * span
            offs = ticks if r % 2 == 0 else [span - x for x in reversed(ticks)]
            out += [base + o for o in offs]
            out.append(base + span)
        return out

    def spinners(self) -> list[tuple[int, int]]:
        """스탠다드/태고/캐치 스피너 [(시작, 끝)] (ms)."""
        if self.mode == 3:
            return []
        out = []
        for h in self.hit_objects:
            if h.type & 8:
                p = h.rest.split(",")
                try:
                    end = int(float(p[1]))
                except (IndexError, ValueError):
                    continue
                if end > h.time >= 0:
                    out.append((int(round(h.time)), end))
        return sorted(out)

    def spinner_flickers(self, per_sec: float = 2.0) -> list[tuple[int, int, int]]:
        """스피너 → ENSO 플리커 [(시간, 플릭 수, 길이)]. 플릭 수 = 길이(초) × per_sec (최소 1)."""
        return [(a, max(1, round((b - a) / 1000 * per_sec)), b - a) for a, b in self.spinners()]

    def std_objects(self, merge_ms: int = MERGE_MS) -> tuple[list[int], list[list[int]], int]:
        """스탠다드/태고/캐치: (서클 시간, 슬라이더별 노트 시간 목록, 겹쳐서 뺀 수). 스피너 제외.
        슬라이더 노트와 10ms 안으로 겹치는 서클은 뺀다."""
        circles, sliders = [], []
        for h in self.hit_objects:
            if h.type & 8 or h.type & 128:
                continue
            if h.type & 2:
                ts = []
                for t in self.slider_times(h):
                    t = int(round(t))
                    if t >= 0 and (not ts or t - ts[-1] > merge_ms):
                        ts.append(t)
                if len(ts) >= 2:
                    sliders.append(ts)
                elif ts:
                    circles.append(ts[0])
            elif h.time >= 0:
                circles.append(int(round(h.time)))
        sliders.sort()
        used = sorted(t for s in sliders for t in s)
        import bisect
        out, dropped = [], 0
        for t in sorted(circles):
            i = bisect.bisect_left(used, t - merge_ms)
            if (i < len(used) and abs(used[i] - t) <= merge_ms) or (out and t - out[-1] <= merge_ms):
                dropped += 1
                continue
            out.append(t)
        # 슬라이더끼리 겹치면 뒤의 것을 줄인다
        clean, last = [], -10 ** 9
        for s in sliders:
            s2 = [t for t in s if t - last > merge_ms]
            dropped += len(s) - len(s2)
            if len(s2) >= 2:
                clean.append(s2)
                last = s2[-1]
            elif s2:
                out.append(s2[0])
                last = s2[0]
        return sorted(out), clean, dropped

    def timing_info(self, slider_ends: bool = False, merge_ms: int = MERGE_MS) -> tuple[list[int], int]:
        """ENSO 타이밍으로 쓸 시간 목록과, 겹쳐서 합친 노트 수.
        mania = 1번 칸, 스탠다드/태고/캐치 = 서클·슬라이더 시작 (선택: 슬라이더 틱·왕복점·끝), 스피너 제외."""
        if self.mode == 3:
            raw = [h.time for h in self.hit_objects if h.column(self.keys) == TIMING_COLUMN]
        else:
            raw = []
            for h in self.hit_objects:
                if h.type & 8 or h.type & 128:      # 스피너, mania 롱노트 형식
                    continue
                if slider_ends and h.type & 2:
                    raw += self.slider_times(h)
                else:
                    raw.append(h.time)
        ts = sorted(int(round(t)) for t in raw if t >= 0)
        out: list[int] = []
        merged = 0
        for t in ts:
            if out and t - out[-1] <= merge_ms:
                merged += 1
                continue
            out.append(t)
        return out, merged

    def timing_times(self, slider_ends: bool | None = None) -> list[int]:
        return self.timing_info(OPTIONS["slider_ends"] if slider_ends is None else slider_ends)[0]

    @property
    def mode_name(self) -> str:
        return {0: "스탠다드", 1: "태고", 2: "캐치", 3: "mania"}.get(self.mode, "?")

    # ----- 쓰기 -----
    def with_changes(self, *, version=None, audio=None, background=None,
                     column_times=None, metadata=None) -> "OsuMap":
        """원문을 최대한 보존하며 일부 값만 바꾼 새 맵."""
        import copy
        m = copy.deepcopy(self)
        if version is not None:
            m._set_kv("Metadata", "Version", version)
        if metadata:
            for k, v in metadata.items():
                m._set_kv("Metadata", k, v)
        if audio is not None:
            m._set_kv("General", "AudioFilename", audio)
        if background is not None:
            ev = m.sections.setdefault("Events", [])
            for i, line in enumerate(ev):
                p = [x.strip() for x in line.split(",")]
                if len(p) >= 3 and p[0] == "0" and p[1] == "0":
                    ev[i] = f'0,0,"{background}",0,0'
                    break
            else:
                ev.insert(0, f'0,0,"{background}",0,0')
        if column_times is not None:
            k = m.keys
            others = [h for h in m.hit_objects if h.column(k) != TIMING_COLUMN]
            x = int(512 * (TIMING_COLUMN + 0.5) / k)
            mine = [HitObject(x, 192, float(t), 1, "0,0:0:0:0:") for t in column_times]
            m.hit_objects = sorted(others + mine, key=lambda h: (h.time, h.x))
        return m

    def _set_kv(self, section: str, key: str, value: str) -> None:
        lines = self.sections.setdefault(section, [])
        for i, line in enumerate(lines):
            if ":" in line and line.split(":", 1)[0].strip() == key:
                lines[i] = f"{key}:{value}"
                return
        lines.append(f"{key}:{value}")

    def to_text(self) -> str:
        order = ["General", "Editor", "Metadata", "Difficulty", "Events", "TimingPoints", "Colours"]
        names = order + [s for s in self.sections if s not in order and s != "HitObjects"]
        out = ["osu file format v14", ""]
        for name in names:
            if name not in self.sections:
                continue
            out.append(f"[{name}]")
            out.extend(self.sections[name])
            out.append("")
        out.append("[HitObjects]")
        for h in self.hit_objects:
            t = int(round(h.time)) if abs(h.time - round(h.time)) < 1e-6 else h.time
            out.append(f"{h.x},{h.y},{t},{h.type},{h.rest}")
        return "\r\n".join(out) + "\r\n"

    def file_name_for(self) -> str:
        m = self.metadata
        name = f"{m.get('Artist', '')} - {m.get('Title', '')} ({m.get('Creator', '')}) [{self.version}].osu"
        return re.sub(r'[\\/:*?"<>|]', "_", name)


def parse_osu(text: str, file_name: str = "") -> OsuMap:
    text = text.lstrip("﻿").replace("\r\n", "\n")
    lines = text.split("\n")
    m = OsuMap(lines=lines, file_name=file_name)
    cur = None
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("//") and cur != "Events":
            continue
        sm = re.fullmatch(r"\[(.+)\]", line)
        if sm:
            cur = sm.group(1)
            m.sections.setdefault(cur, [])
            continue
        if cur is None:
            continue
        if cur == "HitObjects":
            p = line.split(",", 5)
            if len(p) < 4:
                continue
            try:
                m.hit_objects.append(HitObject(int(float(p[0])), int(float(p[1])), float(p[2]), int(p[3]), p[4] + ("," + p[5] if len(p) > 5 else "")))
            except ValueError:
                continue
        else:
            m.sections[cur].append(line)
    return m


def new_mania_map(*, title: str, artist: str, creator: str, version: str, audio: str,
                  background: str | None, bpm: float, beat0: int, preview: int | None,
                  times: list[int], keys: int = 4) -> OsuMap:
    bl = 60000.0 / bpm if bpm > 0 else 500.0
    text = "\n".join([
        "osu file format v14", "",
        "[General]", f"AudioFilename: {audio}", "AudioLeadIn: 0",
        f"PreviewTime: {preview if preview is not None else -1}", "Countdown: 0", "SampleSet: Soft",
        "StackLeniency: 0.7", "Mode: 3", "LetterboxInBreaks: 0", "SpecialStyle: 0", "WidescreenStoryboard: 0", "",
        "[Editor]", "DistanceSpacing: 1", "BeatDivisor: 4", "GridSize: 4", "TimelineZoom: 1", "",
        "[Metadata]", f"Title:{title}", f"TitleUnicode:{title}", f"Artist:{artist}", f"ArtistUnicode:{artist}",
        f"Creator:{creator}", f"Version:{version}", "Source:", "Tags:ENSO", "BeatmapID:0", "BeatmapSetID:-1", "",
        "[Difficulty]", "HPDrainRate:5", f"CircleSize:{keys}", "OverallDifficulty:5", "ApproachRate:5",
        "SliderMultiplier:1.4", "SliderTickRate:1", "",
        "[Events]", f'0,0,"{background}",0,0' if background else "//Background and Video events", "",
        "[TimingPoints]", f"{beat0},{bl!r},4,2,0,50,1,0", "",
        "[HitObjects]", "",
    ])
    m = parse_osu(text)
    return m.with_changes(column_times=times)


def load_osu_source(path_or_bytes, file_name: str = "") -> tuple[list[OsuMap], dict[str, bytes]]:
    """.osu 하나 또는 .osz/.olz(zip). (맵 목록, zip 안 모든 파일) 반환."""
    if isinstance(path_or_bytes, (bytes, bytearray)):
        data = bytes(path_or_bytes)
    else:
        file_name = file_name or str(path_or_bytes)
        with open(path_or_bytes, "rb") as f:
            data = f.read()
    if file_name.lower().endswith(".osu"):
        return [parse_osu(data.decode("utf-8", "replace"), file_name)], {}
    files: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            if not info.is_dir():
                files[info.filename] = z.read(info)
    maps = [parse_osu(v.decode("utf-8", "replace"), k) for k, v in files.items() if k.lower().endswith(".osu")]
    if not maps:
        raise ValueError(".osu 파일을 찾지 못했어요")
    return maps, files


def find_file(files: dict[str, bytes], name: str) -> str | None:
    """대소문자 무시, 하위 폴더 무시하고 zip 안 파일 찾기."""
    if not name:
        return None
    want = name.replace("\\", "/").lower()
    for k in files:
        if k.lower() == want:
            return k
    base = want.split("/")[-1]
    for k in files:
        if k.lower().split("/")[-1] == base:
            return k
    return None
