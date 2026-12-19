"""맵 소개 글 (사용자가 쓰는 양식)."""
from __future__ import annotations

from .chart import format_overall, godot_capitalize
from .level import Level


def _fmt_bpm(bpm: float) -> str:
    return str(int(round(bpm))) if abs(bpm - round(bpm)) < 0.01 else f"{bpm:.2f}".rstrip("0").rstrip(".")


def _length(ms: int) -> str:
    s = max(0, int(round(ms / 1000)))
    return f"{s // 60:02d}:{s % 60:02d}"


def diff_stars(level: Level) -> list[tuple[str, str]]:
    """(게임에 보이는 이름, 별점 글자) 게임 목록 순서 (0.7.0: 별 낮은 순). 별점 = 게임의 난이도 값
    (ENSO 0.7.0 공식, 데드존 반영), 게임처럼 소수 둘째 자리까지 (끝의 0 은 뗌)."""
    stems = level.file_stems()
    return [(godot_capitalize(stems[n]), format_overall(level.stars(n))) for n in level.game_order()]


def make_intro(level: Level, handle: str, length_ms: int | None = None) -> str:
    if length_ms is None:
        length_ms = 0
        if level.audio:
            from . import media
            try:
                length_ms = media.audio_duration_ms_bytes(level.audio)
            except Exception:  # noqa: BLE001
                length_ms = 0
        if not length_ms:
            length_ms = max((max(c.all_times) for c in level.diffs.values() if c.all_times), default=0)
    handle = handle.strip() or ("@" + level.mapper.strip() if level.mapper.strip() else "")
    title = level.name.strip()
    if level.source.strip():
        title += f" - {level.source.strip()}"
    lines = [
        f"**Map Name**: {title}",
        f"**Mapped By**: {handle}",
        f"**BPM**: {_fmt_bpm(level.bpm)}",
        f"**Length**: {_length(length_ms)}",
        "**Difficulty**:",
    ]
    lines += [f"- **{n}**: **{s}★**" for n, s in diff_stars(level)]
    return "\n".join(lines)
