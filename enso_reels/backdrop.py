"""플레이 뒤의 배경: 게임에서 까맣게 가리고 쳐도 릴스에는 맵 영상이나 사진을 정한 어둡기로 깐다.

    릴스 = 녹화 + (1 - a) × (새 배경 × 밝기 - 녹화에 보이던 배경 × 그 밝기)
    a = 배경 위에 그려진 것(노트, 글자)의 진하기 = (max(r, g, b) - 보이던 밝기) / (1 - 보이던 밝기)

ENSO에서 배경을 켜고 그린 장면과 비교해서 고른 식이다. 릴스(ffmpeg)는 lay(), 편집 창 미리보기는 mix() 가 만든다."""
from __future__ import annotations

import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter

from enso_tool import media

from . import osu_lane
from .layout import MOVIE, PHOTO
from .leveldata import level_video
from .play import FPS, LATENCY, OSU, Play

ZOOM = 1.1                      # ENSO 는 사진을 화면에 꽉 채운 다음 이만큼 더 키운다 (osu! 는 _osu_zoom)
WHOLE = (0.0, 0.0, 1.0, 1.0)
LIFT = 0.3                      # osu! 는 첫 노트 전, 쉬는 곳, 마지막 노트 뒤에 배경을 이만큼 밝힌다
DARK = {"FL", "BL"}             # osu! 가 배경을 까맣게 가리는 모드: 플래시라이트, 블라인드


@dataclass
class Backdrop:
    """한 판에 깔 수 있는 배경."""
    fits: bool = True                   # 플레이 뒤에 깔 수 있는지 (아니면 뒷배경에만 쓴다)
    movie: str = ""
    photo: str = ""
    size: tuple[int, int] = (0, 0)      # 영상 크기
    length: float = 0.0                 # 영상 길이 (초)
    shown: float = 0.0                  # 녹화에 이미 보이는 밝기 (까맣게 가리고 쳤으면 0)
    shown_kind: str = ""
    osu: bool = False
    front: bool = True                  # 플레이 뒤에도 영상을 깔지 (osu! 에서 꺼 두었으면 게임처럼 사진만)
    soft: float = 0.0                   # osu! 가 사진을 흐리게 하는 폭 (화면 너비의 몇 배)
    open: np.ndarray | None = None      # osu! 화면의 어디에 배경이 얼마나 비치는지 (높이, 너비; 0 가림 ~ 1). None = 어디나
    lane: tuple | None = None           # open 을 못 재었을 때 배경을 안 까는 노트 길
    since: float = 0.0
    until: float = math.inf             # 녹화 시간으로 이때부터는 클리어 화면이라 그대로 둔다

    def gains(self, dim: int) -> dict[str, float]:
        """플레이 뒤에 무엇을 얼마나 더할지 (음수면 뺀다). 뺄 것이 먼저."""
        if not self.fits:
            return {}
        out = {MOVIE if self.movie and self.front else PHOTO: 1 - dim / 100 - (self.shown if self.osu else 0)}
        if self.osu:                    # 보이던 그림에 모자란 만큼만 더한다. 정한 것보다 밝게 친 판은 그대로 둔다
            return {k: v for k, v in out.items() if v > 0.002}
        if self.shown:
            out[self.shown_kind] = out.get(self.shown_kind, 0.0) - self.shown
        return {k: v for k, v in sorted(out.items(), key=lambda x: x[1]) if abs(v) > 0.002}

    def showing_movie(self, play: Play, t: float) -> bool:
        return bool(self.movie) and (not self.osu or 0 <= movie_position(play, t) < self.length)

    def part(self, kind: str, width: float, height: float, aspect: float, region=WHOLE) -> QRectF:
        """배경 그림(width x height)에서 게임 화면의 region(0~1)에 보이는 곳."""
        w, h = width, height
        if not (kind == MOVIE and self.shown_kind == MOVIE):    # 게임은 영상을 화면에 맞춰 늘인다. 이미 보이면 그대로 맞춘다
            w, h = min(w, h * aspect), min(h, w / aspect)
        if kind == PHOTO:
            zoom = _osu_zoom(aspect) if self.osu else ZOOM
            w, h = w / zoom, h / zoom
        x, y, rw, rh = region
        return QRectF((width - w) / 2 + x * w, (height - h) / 2 + y * h, rw * w, rh * h)

    def picture(self, pic: QImage, kind: str, aspect: float, region, w: int, h: int) -> QImage:
        """게임 화면의 region 에 보이는 배경을 w x h 로."""
        out = cut(pic, self.part(kind, pic.width(), pic.height(), aspect, region), w, h)
        return _blurred(out, self.soft * w / region[2]) if self.soft and kind == PHOTO else out

    def veil(self, region, w: int, h: int) -> QImage | None:
        """region 에서 늘 배경을 가리는 곳 (하얄수록 안 비친다)."""
        if self.open is None:
            return None
        n, m = self.open.shape
        v = np.repeat(np.round(255 * (1 - self.open)).astype(np.uint8)[..., None], 4, axis=2)
        x, y, rw, rh = region
        return cut(QImage(v.tobytes(), m, n, m * 4, QImage.Format.Format_RGB32), QRectF(x * m, y * n, rw * m, rh * n), w, h)

    def hide(self, add: np.ndarray, region) -> np.ndarray:
        """배경 그림(light)에서 노트 길 같은 것에 가린 곳을 지운다."""
        h, w = add.shape[:2]
        veil = self.veil(region, w, h)
        if veil is not None:
            return add * (1 - pixels(veil)[..., :1] / np.float32(255))
        if lane := osu_lane.bounds(self.lane, (w, h), region):
            x, y, wide, high = lane
            add[y:y + high, x:x + wide] = 0
        return add


def _osu_zoom(aspect: float) -> float:
    """osu! 는 마우스를 따라 배경이 움직일 자리만큼 사진을 키운다: 높이 768 짜리 화면에서 둘레에 50씩 (UI 크기를 안 바꿨을 때)."""
    return (1 + 100 / max(1024, 768 * aspect)) * 1.002


# ------------------------------------------------------------ 살펴보기
def look(play: Play) -> Backdrop:
    """녹화 하나에 깔 배경을 찾는다. (ffmpeg 를 몇 번 불러서 느리다)"""
    out = Backdrop(photo=play.cover_path if os.path.isfile(play.cover_path) else "", osu=play.game == OSU)
    if out.osu and out.photo and QImage(out.photo).isNull():
        out.photo = ""
    for path in (play.path(play.movie), "" if out.osu else level_video(play.chart)):
        if path and os.path.isfile(path) and play.song and not out.movie:
            try:
                p = media.probe(path)
            except RuntimeError:                    # 망가진 영상이면 사진으로
                continue
            if p.has_video and p.width and p.height and p.duration_ms > 0:
                out.movie, out.size, out.length = path, (p.width, p.height), p.duration_ms / 1000
    if out.osu:
        # 밝기를 모르는 판과 게임이 배경을 숨기는 모드에서는 덧칠하지 않는다. 뒷배경은 별도로 쓸 수 있다.
        amount = play.back.get("amount")
        known = isinstance(amount, (int, float)) and 0 <= amount < 1 and DARK.isdisjoint(re.findall("..", str(play.mods.get("name") or "")))
        out.shown, out.fits = float(amount or 0), known and bool(out.photo or out.movie)
        out.front, out.soft = play.back.get("movie") is not False, 25 * float(play.back.get("blur") or 0) / max(1, play.width)
        if out.fits:
            out.since = max(0.0, play.song[0][0]) if play.song else 0.0
            out.until = _result_screen(play) if play.clear is not None else math.inf
            mode = play.chart.get("mode")
            if mode in (osu_lane.TAIKO, osu_lane.MANIA):
                out.open = _openings(play, out)
            if mode in (osu_lane.TAIKO, osu_lane.MANIA) and out.open is None:
                a, b = play.auto_range()
                b = min(b, out.until)
                frames = []
                for fraction in (0.2, 0.5, 0.8):
                    frame = _gray(play.video_path, a + (b - a) * fraction, 0.08, size=(320, 180))
                    if len(frame):
                        frames.append(frame[0].reshape(180, 320))
                out.lane = osu_lane.lane(mode, play.aspect, play.chart.get("keys") or 0, frames)
        return out
    out.until = _result_screen(play)
    out.shown_kind = play.back.get("kind") or ""
    if play.back:
        out.shown = float(play.back.get("amount") or 0)
        least = 0.004
    else:                                           # 게임이 알려 주지 않은 녹화 (따로 녹화한 영상 등)
        out.shown, least = _brightness(play, out.until), 0.07
    if out.shown < least:                           # 까맣게 가리고 친 녹화
        out.shown, out.fits = 0.0, bool(out.movie or out.photo)
    else:                                           # 무엇이 보이는지 정확히 모르면 녹화한 그대로 둔다
        known = {MOVIE: out.movie, PHOTO: out.photo and not play.back.get("sway")}.get(out.shown_kind)
        out.fits = bool(known) and out.shown < 0.9 and abs(play.aspect - 16 / 9) < 0.01
    return out


def _gray(path: str, t: float, seconds: float, more: str = "", size=(64, 36)) -> np.ndarray:
    """녹화의 작은 흑백 장면들."""
    w, h = size
    r = media._run([media._bin("ffmpeg"), "-v", "error", "-ss", f"{max(0.0, t):.4f}", "-t", f"{seconds:.4f}", "-i", path,
                    "-an", "-vf", f"scale={w}:{h}:flags=area:out_range=pc,format=gray{more}", "-f", "rawvideo", "-"])
    pixels = w * h
    return np.frombuffer(r.stdout, np.uint8, len(r.stdout) // pixels * pixels).reshape(-1, pixels).astype(np.int16)


def _shot(path: str, t: float, w: int, h: int) -> QImage:
    """영상의 한 장면."""
    r = media._run([media._bin("ffmpeg"), "-v", "error", "-ss", f"{max(0.0, t):.4f}", "-i", path, "-frames:v", "1",
                    "-vf", f"scale={w}:{h}:flags=area,format=bgr0", "-f", "rawvideo", "-"])
    return QImage(r.stdout, w, h, w * 4, QImage.Format.Format_RGB32).copy() if len(r.stdout) == w * h * 4 else QImage()


def _openings(play: Play, back: Backdrop) -> np.ndarray | None:
    """노트 길처럼 늘 배경을 가리는 곳 찾기: 마지막 노트를 친 뒤에 게임이 배경을 밝히니, 그때와 치는 동안을 견주면 배경이 비치는 곳만
    밝아져 있다. 쉬는 곳에서 밝히지 않게 해 두었으면 알 수 없다 (None)."""
    if play.clear is None or not play.events:
        return None
    h = 360
    w = round(h * play.aspect / 2) * 2
    a, b = play.events[0][0], play.events[-1][0]
    lit = [play.clear - x for x in (0.35, 0.22, 0.1)]
    with ThreadPoolExecutor(4) as pool:
        played = list(pool.map(lambda x: _shot(play.video_path, a + (b - a) * x / 10, w, h), range(1, 10)))
        after = list(pool.map(lambda t: _shot(play.video_path, t, w, h), lit))
        behind = list(pool.map(lambda t: (MOVIE, _shot(back.movie, movie_position(play, t), *back.size))
                               if back.front and back.showing_movie(play, t) else (PHOTO, QImage(back.photo)), lit))
    if any(x.isNull() for x in (*played, *after, *(x for _, x in behind))):
        return None
    dark = np.percentile([pixels(x)[..., :3] for x in played], 30, axis=0)      # 노트가 안 지나갈 때
    num, den = np.zeros((h, w)), np.zeros((h, w))
    for now, (kind, pic) in zip(after, behind):
        seen = pixels(back.picture(pic, kind, play.aspect, WHOLE, w, h))[..., :3].astype(float)
        num += ((pixels(now)[..., :3] - dark) * seen).sum(axis=2)
        den += (seen * seen).sum(axis=2)
    see = (num + 0.05 * _near(num)) / (den + 0.05 * _near(den) + 1) / min(LIFT, 1 - back.shown)     # 배경이 까만 곳은 둘레를 따른다
    top = float(np.percentile(see, 95))
    return np.clip((see / min(top, 1.2) - 0.05) / 0.9, 0, 1) if top >= 0.5 else None


def _near(a: np.ndarray, r: int = 8) -> np.ndarray:
    """둘레의 평균."""
    for axis in (0, 1):
        pad = [(r + 1, r) if k == axis else (0, 0) for k in (0, 1)]
        c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis)
        n = a.shape[axis]
        a = (np.take(c, range(2 * r + 1, n + 2 * r + 1), axis) - np.take(c, range(n), axis)) / (2 * r + 1)
    return a


def _result_screen(play: Play) -> float:
    """클리어 화면으로 바뀌는 순간 (녹화 시간): 그 무렵에 화면이 가장 크게 바뀌는 곳."""
    if play.clear is not None:
        a, seconds, usual = play.clear - 0.1, 0.6, play.clear + LATENCY
    else:
        length = float(play.chart.get("end") or 0) or float(play.chart.get("length") or 0)
        end = play.song_to_t(length)
        if end is None or not length:
            return math.inf
        a, seconds, usual = end, 2.5, end + 0.95
    a = max(0.0, math.floor(a * FPS) / FPS)
    f = _gray(play.video_path, a - 0.004, seconds, f",fps={FPS}")
    if len(f) < 2:
        return usual
    d = np.abs(np.diff(f, axis=0)).mean(axis=1)
    i = int(d.argmax())
    return a + (i + 1) / FPS if d[i] > 3 else usual


def _brightness(play: Play, end: float) -> float:
    """노트 말고 배경이 얼마나 환한 녹화인지 어림 (0 까맘 ~ 1): 띄엄띄엄 본 장면에서 내내 그대로인 밝기로."""
    a, b = play.auto_range()
    b = min(b, end)
    shots = [_gray(play.video_path, a + (b - a) * x, 0.1)[:1] for x in (0.1, 0.3, 0.5, 0.7, 0.9)]
    shots = [f[0] for f in shots if len(f)]
    return min(1.0, float(np.percentile(np.median(shots, axis=0), 75)) / 150) if shots else 1.0


# ------------------------------------------------------------ 릴스 (ffmpeg)
def lay(g, back: Backdrop, play: Play, dim: int, segs, counts, rec: str, size, region, tmp: str) -> str:
    """[rec] 뒤에 배경을 까는 필터를 g 에 더하고 결과 이름을 돌려준다.
    size = rec 의 크기, region = 게임 화면에서 rec 에 보이는 곳 (0~1)."""
    gains = back.gains(dim)
    first, last = (_frames_until(segs, counts, t, back.osu) for t in (back.since, back.until))
    if not gains or last <= first:
        return rec
    w, h = size
    n = len(gains)
    g.add(f"[{rec}]split[bd0][bd]")
    veil, over = back.veil(region, w, h), ""
    if veil is not None:                # 가리는 곳은 그 위에 무엇이 그려진 것처럼 친다
        path = os.path.join(tmp, "veil.png")
        veil.save(path)
        g.add(f"[{g.input(path)}:v]format=gray,setsar=1,loop=-1:1:0,fps={FPS}[bs]")
        over = "[bm];[bm][bs]blend=shortest=1:all_mode=screen"
    g.add(f"[bd]{_mask(back.shown)}{over},split[bl][bc];[bc]field=top,scale={w // 2}:{h // 2}:flags=neighbor,setsar=1,split[bu][bv];"
          f"[bl][bu][bv]mergeplanes=map0s=0:map1s=1:map2s=2:format=yuv420p,split={n}" + "".join(f"[ba{i}]" for i in range(n)))
    g.add(f"color=c=black:s={w}x{h}:r={FPS},trim=end_frame=1,format=yuv420p,lutyuv=y=0,loop=-1:1:0,split={n}"
          + "".join(f"[bz{i}]" for i in range(n)))
    for i, (kind, gain) in enumerate(gains.items()):
        light = _light(abs(gain), osu_lane.bounds(back.lane, size, region) if veil is None else None)
        if kind == MOVIE:
            movie(g, back, play, segs, counts, back.part(MOVIE, *back.size, play.aspect, region), size, f"bg{i}",
                  "," + light, region)
        else:
            _photo(g, back, play, light, size, region, tmp, f"bg{i}")
        off = f",lutyuv=y=0:u=128:v=128:enable='lt(n,{first})+gte(n,{last})'" if first or last < sum(counts) else ""
        luma, chroma = ("addition", "grainmerge") if gain > 0 else ("subtract", "grainextract")
        g.add(f"[bg{i}]setsar=1{off}[bh{i}]")
        g.add(f"[bh{i}][bz{i}][ba{i}]maskedmerge[bw{i}]")
        g.add(f"[bd{i}][bw{i}]blend=shortest=1:c0_mode={luma}:c1_mode={chroma}:c2_mode={chroma}[bd{i + 1}]")
    return f"bd{n}"


def _mask(shown: float) -> str:
    """yuv 장면 → a (흑백). max(r, g, b) = 밝기 y + 색 u, v 가 보태는 몫."""
    more = "max(max(1.5748*(y-128),1.8556*(x-128)),-0.1873*(x-128)-0.4681*(y-128))*255/224+0.5"
    f = (f"extractplanes=y+u+v[by][bx0][bx1];[bx0][bx1]lut2=c0='{more}',scale=iw*2:ih*2:flags=neighbor[bq];"
         "[by]lut=y='max(0,(val-16)*255/219+0.5)'[bp];[bp][bq]blend=all_mode=addition")
    return f + (f",lut=y='clip((val-{255 * shown:.3f})/{1 - shown:.5f}+0.5,0,255)'" if shown else "")


def _light(gain: float, lane=None) -> str:
    """그림을 gain 만큼 어둡게. 밝기는 16 이 아니라 0 부터라서 그대로 더할 수 있다."""
    block = ""
    if lane:
        x, y, w, h = lane
        block = f"drawbox=x={x}:y={y}:w={w}:h={h}:color=black:t=fill,"
    return (f"format=yuv420p,{block}lutyuv=y='max(0,(val-16)*{gain:.4f}+0.5)':u='128+(val-128)*{gain:.4f}+0.5'"
            f":v='128+(val-128)*{gain:.4f}+0.5'")


def _photo(g, back: Backdrop, play: Play, light: str, size, region, tmp: str, out: str) -> None:
    img = QImage(back.photo)
    path = os.path.join(tmp, "photo.png")
    back.picture(img, PHOTO, play.aspect, region, *size).save(path)
    k = g.input(path)
    g.add(f"[{k}:v]scale=out_color_matrix=bt709:out_range=tv,{light},loop=-1:1:0,fps={FPS}[{out}]")


def movie(g, back: Backdrop, play: Play, segs, counts, part: QRectF, size, out: str, look: str = "", region=None) -> None:
    """맵 영상의 part 를 size 크기로, 릴스의 장면마다 곡 위치에 맞춰서 [out] 으로. look = 장면마다 더 할 필터."""
    old = back.size[0] < 704 and back.size[1] < 576 if back.osu else \
        os.path.splitext(back.movie)[1].lower() in (".ogv", ".ogg") or back.size[1] < 720
    names = []
    for i, (pos, frames) in enumerate(pieces(play, segs, counts, back.length)):
        names.append(f"[{out}p{i}]")
        if pos is None:             # osu! 영상이 없는 구간에는 사진. 뒷배경도 같은 시각에 바뀐다.
            if back.photo:
                k = g.input(back.photo)
                img = QImage(back.photo)
                area = back.part(PHOTO, img.width(), img.height(), play.aspect if region else size[0] / size[1],
                                 region or WHOLE)
                src = (f"[{k}:v]crop={area.width():.0f}:{area.height():.0f}:{area.x():.0f}:{area.y():.0f},"
                       f"scale={size[0]}:{size[1]}:out_color_matrix=bt709:out_range=tv,trim=end_frame=1,loop=-1:1:0")
            else:
                src = f"color=black:s={size[0]}x{size[1]}:r={FPS}"
            g.add(f"{src},format=yuv420p{look},setsar=1,fps={FPS},trim=end_frame={frames},setpts=PTS-STARTPTS{names[-1]}")
            continue
        wait = min(frames, round(max(0.0, -pos) / play.rate * FPS))         # 곡이 시작하기 전에는 첫 장면
        at = min(max(0.0, pos), max(0.0, back.length - 0.2))                # 영상이 먼저 끝나면 마지막 장면
        k = g.input("-noautorotate", "-ss", f"{at:.6f}", "-t", f"{(frames - wait) / FPS * play.rate + 1:.6f}", back.movie)
        skip = max(0.0, pos - at) if back.osu else 0.0
        g.add(f"[{k}:v]settb=AVTB,setpts=(PTS-{skip:.6f}/TB)/{play.rate:.6f},"
              f"crop={part.width():.0f}:{part.height():.0f}:{part.x():.0f}:{part.y():.0f},"
              f"scale={size[0]}:{size[1]}:flags=bilinear:in_color_matrix={'bt601' if old else 'bt709'}"
              f":out_color_matrix=bt709:out_range=tv,format=yuv420p{look},setsar=1,fps={FPS}:start_time=0,"
              f"tpad=start={wait}:start_mode=clone:stop=-1:stop_mode=clone,trim=end_frame={frames},"
              f"setpts=PTS-STARTPTS[{out}p{i}]")
    g.add(f"{''.join(names)}{join(len(names))}[{out}]")


def join(n: int) -> str:
    """조각들을 잇는 필터. 이으면 시각이 조금씩 틀어져서 다른 그림과 한 장 어긋날 수 있으니 장 번호로 다시 매긴다."""
    return f"concat=n={n}:v=1:a=0,settb=1/{FPS},setpts=N" if n > 1 else "null"


def movie_position(play: Play, t: float) -> float:
    """녹화 시각 → 맵 영상 시각. 파일 시작 오프셋은 곡과 같은 시간 단위다."""
    pos = play.t_to_song(round(t - LATENCY, 9))
    return round(pos - play.chart.get("video_offset", 0.0), 9) if play.game == OSU else pos


def pieces(play: Play, segs, counts, length=math.inf) -> list[tuple[float | None, int]]:
    """릴스 순서대로 (영상 위치, 장수). 일시정지처럼 영상이 이어지는 곳은 하나로 합친다."""
    out: list[tuple[float | None, int]] = []
    for (a, _b), n in zip(segs, counts):
        if play.game == OSU:
            # 인트로 건너뛰기도 한 구간 안에 들어갈 수 있다. 프레임 경계를 기준으로 나눠 장수를 보존한다.
            breaks = {0, n}
            for t, _ in play.song[1:]:
                i = math.ceil((t + LATENCY - a) * FPS - 1e-7)
                if 0 < i < n:
                    breaks.add(i)
            edges = sorted(breaks)
            for begin, end in zip(edges, edges[1:]):
                pos = movie_position(play, a + begin / FPS)
                count = end - begin
                before = min(count, max(0, math.ceil(-pos * FPS / play.rate - 1e-6)))
                after = count
                if math.isfinite(length):
                    after = min(count, max(before, math.ceil((length - pos) * FPS / play.rate - 1e-6)))
                if before:
                    out.append((None, before))
                if after > before:
                    out.append((max(0, pos + before * play.rate / FPS), after - before))
                if count > after:
                    out.append((None, count - after))
            continue
        pos = movie_position(play, a)
        if out and abs(out[-1][0] + out[-1][1] / FPS * play.rate - pos) < 0.06:
            out[-1] = (out[-1][0], out[-1][1] + n)
        else:
            out.append((pos, n))
    return out


def _frames_until(segs, counts, t: float, osu: bool = False) -> int:
    """릴스에서 녹화 시간 t 보다 앞에 있는 장수."""
    n = 0
    for (a, b), c in zip(segs, counts):
        if t < b:
            # osu!의 미리보기는 합성 시작을 포함하고 끝은 제외한다. 경계 직전 장까지 세어 준다.
            at = (t - a) * FPS
            frames = math.ceil(at - 1e-7) if osu else math.floor(at + 0.1)
            return n + min(c, max(0, frames))
        n += c
    return n


# ------------------------------------------------------------ 미리보기 (numpy)
def cut(img: QImage, part: QRectF, w: int, h: int) -> QImage:
    """그림의 한 부분을 w x h 로."""
    k = max(1.0, min(part.width() / w, part.height() / h) / 2)      # 많이 줄일 때는 먼저 부드럽게 줄여야 안 깨진다
    if k > 1:
        img = img.scaled(round(img.width() / k), round(img.height() / k), Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
        part = QRectF(part.x() / k, part.y() / k, part.width() / k, part.height() / k)
    out = QImage(w, h, QImage.Format.Format_RGB32)
    out.fill(0)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawImage(QRectF(0, 0, w, h), img, part)
    p.end()
    return out


def _blurred(img: QImage, sigma: float) -> QImage:
    from PIL import Image, ImageFilter
    pic = Image.frombuffer("RGBX", (img.width(), img.height()), img.constBits(), "raw", "RGBX", img.bytesPerLine(), 1)
    return QImage(pic.filter(ImageFilter.GaussianBlur(sigma)).tobytes(), img.width(), img.height(), img.width() * 4,
                  QImage.Format.Format_RGB32).copy()


class _Held:
    """numpy 가 그림의 메모리를 쓰는 동안 그 그림을 붙들어 둔다 (안 그러면 먼저 지워진 그림을 읽어 꺼질 수 있다)."""

    def __init__(self, img: QImage):
        self.img = img
        self.__array_interface__ = np.frombuffer(img.bits(), np.uint8).reshape(img.height(), img.width(), 4).__array_interface__


def pixels(img: QImage) -> np.ndarray:
    """RGB32 그림의 화소 (높이, 너비, 파랑 초록 빨강 _). 고치면 그림도 바뀐다."""
    return np.asarray(_Held(img))


def light(img: QImage, gain: float) -> np.ndarray:
    return pixels(img)[..., :3] * np.float32(gain)


def mix(img: QImage, add: np.ndarray, shown: float) -> None:
    """장면(RGB32)에 배경을 깐다. add = light() 를 더한 것."""
    px = pixels(img)
    top = np.maximum(np.maximum(px[..., 0], px[..., 1]), px[..., 2])
    see = 1 - np.clip((np.arange(256, dtype=np.float32) / 255 - shown) / (1 - shown), 0, 1)
    px[..., :3] = np.clip(px[..., :3] + see[top][..., None] * add + 0.5, 0, 255)
