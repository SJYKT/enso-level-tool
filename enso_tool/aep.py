"""After Effects 프로젝트(.aep) → ENSO 데드존.

컴포지션 안의 솔리드 레이어 하나 = 데드존 하나 (사각형).
위치·기준점·크기(Scale) 키프레임을 AE 그래프(속도·영향) 그대로 계산해서,
짧은 직선 이동(TRANS_LINEAR)을 이어 붙여 같은 움직임을 만든다.
회전·효과·마스크·불투명도는 게임에 없어서 쓰지 않는다.

.aep = RIFX(빅 엔디언) 청크. 직접 읽어 알아낸 구조:
  LIST Item → idta([0:2] 종류 4=컴포, 7=푸티지, [16:20] 아이템 id), Utf8(이름), cdta(컴포: [140:144] 폭·높이)
  솔리드: LIST Pin → sspc([32:34] 폭, [36:38] 높이), opti("Soli…", [26:] 이름)
  컴포 안 LIST Layr → ldta([12:16]/[16:20] 시작, [20:24]/[24:28] 인, [28:32]/[32:36] 아웃 (둘 다 시작 기준), [40:44] 소스 id), Utf8(레이어 이름)
  속성: tdgp/tdbs 안 tdmn 이름 ("ADBE Position" 등), cdat(고정 값, double), LIST list → lhd3([10:12] 개수, [16:20] 크기) + ldat(키프레임)
  키프레임: [0:4] 시간(레이어 시작 기준), [4] 들어오는 보간 [5] 나가는 보간 (1 선형, 2 베지어, 3 정지)
    위치(공간): [16] 다음 키까지 경로 길이, [24] 들어오는 속도 [32] 영향 [40] 나가는 속도 [48] 영향, [56] x y z, [80] 들어오는 접선, [104] 나가는 접선
    그 밖(n차원): [8] 값 n개, 들어오는 속도 n, 영향 n, 나가는 속도 n, 영향 n
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field

LINEAR, BEZIER, HOLD = 1, 2, 3
STEP = 1 / 120          # 그래프 계산 간격 (초)
TOL = 0.0015            # 직선으로 합칠 때 허용 오차 (화면 비율, 1080p에서 약 1.6px)


class AepError(ValueError):
    pass


# ---------------------------------------------------------------- RIFX
class _Rifx:
    def __init__(self, data: bytes):
        if data[:4] != b"RIFX":
            raise AepError("After Effects 프로젝트(.aep) 파일이 아니에요")
        self.d = data

    def chunks(self, p, end):
        d = self.d
        while p + 8 <= end:
            cid = d[p:p + 4]
            size = struct.unpack(">I", d[p + 4:p + 8])[0]
            body = p + 8
            if body + size > end:
                return
            yield cid, body, size
            p = body + size + (size & 1)

    def lists(self, p, end, typ):
        for c, b, s in self.chunks(p, end):
            if c == b"LIST" and self.d[b:b + 4] == typ:
                yield b + 4, b + s

    def sub(self, p, end, cid):
        for c, b, s in self.chunks(p, end):
            if c == cid:
                return self.d[b:b + s]
        return None

    def walk(self, p, end, fn):
        for c, b, s in self.chunks(p, end):
            if c in (b"LIST", b"RIFX"):
                fn(self.d[b:b + 4], b + 4, b + s)
                self.walk(b + 4, b + s, fn)


def _u16(b, o): return struct.unpack(">H", b[o:o + 2])[0]
def _u32(b, o): return struct.unpack(">I", b[o:o + 4])[0]
def _i32(b, o): return struct.unpack(">i", b[o:o + 4])[0]
def _dbl(b, o): return struct.unpack(">d", b[o:o + 8])[0]


def _text(b: bytes | None) -> str:
    return (b or b"").split(b"\0")[0].decode("utf-8", "replace").strip()


# ---------------------------------------------------------------- 모델
@dataclass
class Key:
    t: float                 # 초 (레이어 시작 기준)
    v: list[float]
    in_type: int = LINEAR
    out_type: int = LINEAR
    in_speed: list[float] = field(default_factory=list)
    in_infl: list[float] = field(default_factory=list)
    out_speed: list[float] = field(default_factory=list)
    out_infl: list[float] = field(default_factory=list)
    in_tan: list[float] = field(default_factory=list)      # 공간 접선 (위치)
    out_tan: list[float] = field(default_factory=list)


@dataclass
class Track:
    static: list[float]
    keys: list[Key] = field(default_factory=list)
    spatial: bool = False


@dataclass
class Layer:
    name: str
    source: int
    start: float
    t_in: float
    t_out: float
    props: dict[str, dict] = field(default_factory=dict)
    solid: tuple[str, int, int] | None = None     # (이름, 폭, 높이) — 데드존이 되는 솔리드
    lid: int = 0                                   # 레이어 id
    parent: int = 0                                # 부모 레이어 id (0 = 없음)
    size: tuple[int, int] | None = None            # 소스 크기 (널 포함)
    null: bool = False


@dataclass
class Comp:
    name: str
    width: int
    height: int
    layers: list[Layer] = field(default_factory=list)   # 위 → 아래 (AE 순서)

    @property
    def solids(self) -> list[Layer]:
        return [L for L in self.layers if L.solid]


def read_aep(data: bytes) -> list[Comp]:
    a = _Rifx(data)
    solids: dict[int, tuple[str, int, int]] = {}
    kinds: dict[int, int] = {}
    comps: list[tuple[str, int, int, int, int]] = []      # (이름, 폭, 높이, p, end)

    def fn(typ, p, end):
        if typ != b"Item":
            return
        idta = a.sub(p, end, b"idta")
        if idta is None or len(idta) < 20:
            return
        kind, iid = _u16(idta, 0), _u32(idta, 16)
        kinds[iid] = kind
        if kind == 4:
            cd = a.sub(p, end, b"cdta") or b""
            w, h = (_u16(cd, 140), _u16(cd, 142)) if len(cd) >= 144 else (1920, 1080)
            comps.append((_text(a.sub(p, end, b"Utf8")), w or 1920, h or 1080, p, end))
        for pp, pe in a.lists(p, end, b"Pin "):
            sspc = a.sub(pp, pe, b"sspc")
            opti = a.sub(pp, pe, b"opti") or b""
            if sspc and len(sspc) >= 38 and opti[:4] == b"Soli":
                solids[iid] = (_text(opti[26:]) or "Solid", _u16(sspc, 32), _u16(sspc, 36))
    a.walk(0, len(a.d), fn)

    out = []
    for name, w, h, p, end in comps:
        c = Comp(name or "Comp", w, h)
        for lp, le in a.lists(p, end, b"Layr"):
            ld = a.sub(lp, le, b"ldta")
            if ld is None or len(ld) < 44:
                continue
            den = _u32(ld, 16) or 30720
            start = _i32(ld, 12) / den
            t_in = start + _i32(ld, 20) / (_u32(ld, 24) or den)
            t_out = start + _i32(ld, 28) / (_u32(ld, 32) or den)     # 아웃 포인트 (레이어 시작 기준)
            src = _u32(ld, 40)
            props: dict[str, dict] = {}
            _props(a, lp, le, props)
            sol = solids.get(src)
            null = len(ld) > 38 and bool(ld[37] & 0x01 or ld[38] & 0x80)       # 널 오브젝트
            L = Layer(_text(a.sub(lp, le, b"Utf8")) or (sol[0] if sol else ""), src, start, t_in, t_out, props,
                      None if null else sol, _u32(ld, 0), _u32(ld, 132) if len(ld) >= 136 else 0,
                      (sol[1], sol[2]) if sol else None, null)
            L.den = den  # type: ignore[attr-defined]
            L.kind = kinds.get(src, 0)  # type: ignore[attr-defined]  4 컴포, 7 푸티지, 0 셰이프·텍스트 등
            c.layers.append(L)
        out.append(c)
    return out


def _props(a: _Rifx, p, end, out):
    name = None
    for c, b, s in a.chunks(p, end):
        if c == b"tdmn":
            name = _text(a.d[b:b + s])
        elif c == b"LIST":
            typ = a.d[b:b + 4]
            if typ in (b"tdgp", b"otst"):
                _props(a, b + 4, b + s, out)
            elif typ == b"tdbs" and name:
                info = {}
                for c2, b2, s2 in a.chunks(b + 4, b + s):
                    if c2 == b"cdat":
                        info["cdat"] = a.d[b2:b2 + s2]
                    elif c2 == b"LIST" and a.d[b2:b2 + 4] == b"list":
                        for c3, b3, s3 in a.chunks(b2 + 4, b2 + s2):
                            if c3 in (b"lhd3", b"ldat"):
                                info[c3.decode()] = a.d[b3:b3 + s3]
                out.setdefault(name, info)


def _track(info: dict | None, dims: int, default, *, spatial: bool, den: int) -> Track:
    tr = Track(list(default), spatial=spatial)
    if not info:
        return tr
    cd = info.get("cdat")
    if cd and len(cd) >= 8 * dims:
        tr.static = [_dbl(cd, 8 * i) for i in range(dims)]
    lh, dat = info.get("lhd3"), info.get("ldat")
    if not lh or not dat or len(lh) < 20:
        return tr
    n, sz = _u16(lh, 10), _u32(lh, 16)
    if sz <= 8 or n * sz > len(dat):
        return tr
    for k in range(n):
        kf = dat[k * sz:(k + 1) * sz]
        key = Key(_i32(kf, 0) / den, [], kf[4], kf[5])
        if spatial and sz >= 80:
            key.v = [_dbl(kf, 56 + 8 * i) for i in range(dims)]
            key.in_speed, key.in_infl = [_dbl(kf, 24)], [_dbl(kf, 32)]
            key.out_speed, key.out_infl = [_dbl(kf, 40)], [_dbl(kf, 48)]
            if sz >= 128:
                key.in_tan = [_dbl(kf, 80 + 8 * i) for i in range(dims)]
                key.out_tan = [_dbl(kf, 104 + 8 * i) for i in range(dims)]
        else:
            if sz < 8 + 40 * dims:
                dims_here = max(1, (sz - 8) // 40)
            else:
                dims_here = dims
            vals = [_dbl(kf, 8 + 8 * i) for i in range(dims_here * 5)]
            m = dims_here
            key.v = vals[:m] + list(default[m:dims])
            key.in_speed, key.in_infl = vals[m:2 * m], vals[2 * m:3 * m]
            key.out_speed, key.out_infl = vals[3 * m:4 * m], vals[4 * m:5 * m]
        tr.keys.append(key)
    tr.keys.sort(key=lambda k: k.t)
    return tr


# ---------------------------------------------------------------- 그래프 계산
def _bezier_y(x: float, x1: float, y1: float, x2: float, y2: float) -> float:
    """(0,0)-(x1,y1)-(x2,y2)-(1,1) 베지어에서 시간 x(0~1)일 때 값(0~1)."""
    lo, hi = 0.0, 1.0
    u = x
    for _ in range(40):
        u = (lo + hi) / 2
        bx = 3 * (1 - u) ** 2 * u * x1 + 3 * (1 - u) * u * u * x2 + u ** 3
        if bx < x:
            lo = u
        else:
            hi = u
    return 3 * (1 - u) ** 2 * u * y1 + 3 * (1 - u) * u * u * y2 + u ** 3


def _progress(a: Key, b: Key, f: float, dim: int, span: float) -> float:
    """구간 a→b에서 시간 비율 f일 때 진행 비율 (0~1, 넘칠 수 있음). span = 이 차원의 변화량."""
    if a.out_type == HOLD:
        return 0.0
    if a.out_type == LINEAR and b.in_type == LINEAR:
        return f
    dt = b.t - a.t
    if dt <= 0:
        return 1.0

    def pick(lst, d):
        return lst[d] if d < len(lst) else (lst[0] if lst else 0.0)
    if a.out_type == BEZIER:
        x1 = min(max(pick(a.out_infl, dim), 0.0), 1.0)
        y1 = pick(a.out_speed, dim) * x1 * dt / span if span else 0.0
    else:
        x1 = y1 = 1 / 3
    if b.in_type == BEZIER:
        x2i = min(max(pick(b.in_infl, dim), 0.0), 1.0)
        x2 = 1 - x2i
        y2 = 1 - (pick(b.in_speed, dim) * x2i * dt / span if span else 0.0)
    else:
        x2 = y2 = 2 / 3
    return _bezier_y(f, x1, y1, x2, y2)


def _seg(tr: Track, lt: float):
    ks = tr.keys
    if lt <= ks[0].t:
        return None, ks[0]
    for a, b in zip(ks, ks[1:]):
        if lt < b.t:
            return a, b
    return ks[-1], None


def _value(tr: Track, lt: float) -> list[float]:
    if not tr.keys:
        return tr.static
    a, b = _seg(tr, lt)
    if a is None:
        return list(b.v)
    if b is None:
        return list(a.v)
    f = (lt - a.t) / (b.t - a.t) if b.t > a.t else 1.0
    if tr.spatial:
        p = _progress(a, b, f, 0, _path_len(a, b))
        return _path_point(a, b, p)
    out = []
    for d in range(len(a.v)):
        span = b.v[d] - a.v[d]
        out.append(a.v[d] + span * _progress(a, b, f, d, span))
    return out


def _path_ctrl(a: Key, b: Key):
    p0, p3 = a.v, b.v
    ot = a.out_tan or [0.0] * len(p0)
    it = b.in_tan or [0.0] * len(p0)
    return p0, [x + t for x, t in zip(p0, ot)], [x + t for x, t in zip(p3, it)], p3


def _bez(p0, p1, p2, p3, u):
    return [(1 - u) ** 3 * a + 3 * (1 - u) ** 2 * u * b + 3 * (1 - u) * u * u * c + u ** 3 * d
            for a, b, c, d in zip(p0, p1, p2, p3)]


def _path_table(a: Key, b: Key, n: int = 64):
    pts = [_bez(*_path_ctrl(a, b), i / n) for i in range(n + 1)]
    acc = [0.0]
    for p, q in zip(pts, pts[1:]):
        acc.append(acc[-1] + math.dist(p, q))
    return pts, acc


def _path_len(a: Key, b: Key) -> float:
    return _path_table(a, b)[1][-1]


def _path_point(a: Key, b: Key, p: float) -> list[float]:
    pts, acc = _path_table(a, b)
    total = acc[-1]
    if total <= 0:
        return list(a.v)
    s = p * total
    if s <= 0:
        return _lerp(pts[0], pts[1], s / (acc[1] or 1))
    for i in range(1, len(acc)):
        if s <= acc[i] or i == len(acc) - 1:
            seg = acc[i] - acc[i - 1]
            return _lerp(pts[i - 1], pts[i], (s - acc[i - 1]) / seg if seg else 0.0)
    return list(b.v)


def _lerp(p, q, f):
    return [x + (y - x) * f for x, y in zip(p, q)]


# ---------------------------------------------------------------- 레이어 → 사각형
@dataclass
class LayerMotion:
    layer: Layer
    tracks: dict[str, Track]
    sep: bool
    cw: int
    ch: int
    warnings: list[str] = field(default_factory=list)
    parent: "LayerMotion | None" = None

    def matrix(self, t: float):
        """레이어 좌표 → 컴포 좌표 (a, b, c, d, e, f): x' = a x + c y + e, y' = b x + d y + f. 부모 포함."""
        L, tr = self.layer, self.tracks
        lt = t - L.start
        if self.sep:
            x, y = _value(tr["x"], lt)[0], _value(tr["y"], lt)[0]
        else:
            x, y = _value(tr["pos"], lt)[:2]
        ax, ay = _value(tr["anchor"], lt)[:2]
        sc = _value(tr["scale"], lt)
        sx, sy = sc[0], sc[1]
        th = math.radians(_value(tr["rot"], lt)[0])
        co, si = math.cos(th), math.sin(th)
        if abs(co) < 1e-9:
            co = 0.0
        if abs(si) < 1e-9:
            si = 0.0
        # T(pos) R S T(-anchor)
        a, b, c, d = co * sx, si * sx, -si * sy, co * sy
        m = (a, b, c, d, x - (a * ax + c * ay), y - (b * ax + d * ay))
        if self.parent is not None:
            p = self.parent.matrix(t)
            m = (p[0] * m[0] + p[2] * m[1], p[1] * m[0] + p[3] * m[1],
                 p[0] * m[2] + p[2] * m[3], p[1] * m[2] + p[3] * m[3],
                 p[0] * m[4] + p[2] * m[5] + p[4], p[1] * m[4] + p[3] * m[5] + p[5])
        return m

    def rect(self, t: float) -> tuple[float, float, float, float]:
        sw, sh = self.layer.size
        a, b, c, d, e, f = self.matrix(t)
        xs, ys = [], []
        for px, py in ((0, 0), (sw, 0), (0, sh), (sw, sh)):
            xs.append(a * px + c * py + e)
            ys.append(b * px + d * py + f)
        # 화면 밖은 잘라낸다 (게임은 화면 안 부분만 의미 있음)
        def cl(v):
            return min(max(v, 0.0), 1.0)
        l, r = cl(min(xs) / self.cw), cl(max(xs) / self.cw)
        t_, b = cl(min(ys) / self.ch), cl(max(ys) / self.ch)
        return (l, t_, r - l, b - t_)

    def _chain(self):
        m = self
        while m is not None:
            yield m
            m = m.parent

    def key_times(self) -> list[float]:
        L = self.layer
        ts = {L.t_in, L.t_out}
        for mo in self._chain():
            for tr in mo.tracks.values():
                for k in tr.keys:
                    t = mo.layer.start + k.t
                    if L.t_in < t < L.t_out:
                        ts.add(t)
        return sorted(ts)

    def holds(self) -> set[float]:
        """정지 키 다음 키 시간 (값이 그때 바로 바뀜)."""
        out = set()
        for mo in self._chain():
            for tr in mo.tracks.values():
                for a, b in zip(tr.keys, tr.keys[1:]):
                    if a.out_type == HOLD:
                        out.add(mo.layer.start + b.t)
        return out


def motion(layer: Layer, cw: int, ch: int, comp: "Comp | None" = None, _depth: int = 0) -> LayerMotion:
    P = layer.props
    den = getattr(layer, "den", 30720)
    if layer.size is None and layer.solid:
        layer.size = (layer.solid[1], layer.solid[2])
    sw, sh = layer.size or (100, 100)
    warn = []
    x0 = P.get("ADBE Position_0")
    y0 = P.get("ADBE Position_1")
    sep = "ADBE Position" not in P and any(
        d and (d.get("ldat") or (d.get("cdat") and any(d["cdat"][:8]))) for d in (x0, y0))
    tracks = {
        "pos": _track(P.get("ADBE Position"), 3, (cw / 2, ch / 2, 0.0), spatial=True, den=den),
        "x": _track(x0, 1, (cw / 2,), spatial=False, den=den),
        "y": _track(y0, 1, (ch / 2,), spatial=False, den=den),
        # 널은 기준점 기본값이 왼쪽 위 (0, 0)
        "anchor": _track(P.get("ADBE Anchor Point"), 3, (0.0, 0.0, 0.0) if layer.null else (sw / 2, sh / 2, 0.0),
                         spatial=True, den=den),
        "scale": _track(P.get("ADBE Scale"), 3, (1.0, 1.0, 1.0), spatial=False, den=den),
        "rot": _track(P.get("ADBE Rotate Z"), 1, (0.0,), spatial=False, den=den),
    }
    rot = tracks["rot"]
    angles = [rot.static[0]] if not rot.keys else [k.v[0] for k in rot.keys]
    if any(abs(a / 90 - round(a / 90)) > 1e-6 for a in angles) or (rot.keys and len({round(a, 6) for a in angles}) > 1):
        warn.append(f"'{layer.name}' 회전이 90° 단위가 아니라서 감싸는 사각형으로 넣었어요")
    for nm in ("ADBE Rotate X", "ADBE Rotate Y", "ADBE Orientation"):
        info = P.get(nm)
        if info and (info.get("ldat") or (info.get("cdat") and any(info["cdat"][:8]))):
            warn.append(f"'{layer.name}' 3D 회전은 게임에 없어서 뺐어요")
            break
    mo = LayerMotion(layer, tracks, sep, cw, ch, warn)
    if comp is not None and layer.parent and _depth < 20:
        par = next((x for x in comp.layers if x.lid == layer.parent), None)
        if par is not None:
            mo.parent = motion(par, cw, ch, comp, _depth + 1)
            mo.warnings += mo.parent.warnings
    return mo


def _simplify(samples: list[tuple[float, tuple]], tol: float) -> list[tuple[float, tuple]]:
    """시간에 따른 사각형 값을 오차 tol 안에서 직선 구간으로 줄인다 (Douglas–Peucker)."""
    if len(samples) <= 2:
        return samples
    keep = [False] * len(samples)
    keep[0] = keep[-1] = True
    stack = [(0, len(samples) - 1)]
    while stack:
        i, j = stack.pop()
        t0, r0 = samples[i]
        t1, r1 = samples[j]
        worst, wi = 0.0, -1
        for k in range(i + 1, j):
            t, r = samples[k]
            f = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            e = max(abs(r[d] - (r0[d] + (r1[d] - r0[d]) * f)) for d in range(4))
            if e > worst:
                worst, wi = e, k
        if worst > tol and wi > 0:
            keep[wi] = True
            stack += [(i, wi), (wi, j)]
    return [s for s, k in zip(samples, keep) if k]


def _area0(r) -> bool:
    return r[2] <= 1e-5 or r[3] <= 1e-5


def _r(r):
    return tuple(round(v, 4) for v in r)


@dataclass
class Result:
    spawn: list = field(default_factory=list)     # (ms, id, rect)
    trans: list = field(default_factory=list)     # (ms, id, rect, dur)
    dele: list = field(default_factory=list)      # (ms, id)
    count: int = 0
    skipped: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def safe_order(self) -> None:
        """게임은 같은 ms 이벤트의 순서를 보장하지 않는다. 이동이 생성보다 먼저 처리되면 뒤의 생성(크기 0)이
        이동을 취소해 데드존이 안 보이고, 이동이 삭제 뒤에 처리되면 지워진 데드존이 다시 생긴다.
        → 생성은 첫 이동보다 1ms 먼저, 삭제는 마지막 이동보다 1ms 뒤에."""
        first: dict = {}
        last: dict = {}
        for t, i, *_ in self.trans:
            first[i] = min(first.get(i, t), t)
            last[i] = max(last.get(i, t), t)
        sp = []
        for t, i, r in self.spawn:
            if i in first and first[i] <= t:
                if first[i] >= 1:
                    t = first[i] - 1
                else:      # 0ms 에 생성·이동이 겹치면 이동을 1ms 뒤로
                    self.trans = [(max(1, tt), ii, rr, max(0, d - 1) if tt < 1 else d) if ii == i else (tt, ii, rr, d)
                                  for tt, ii, rr, d in self.trans]
            sp.append((t, i, r))
        self.spawn = sp
        last = {}
        for t, i, *_ in self.trans:
            last[i] = max(last.get(i, t), t)
        self.dele = [(max(t, last[i] + 1) if i in last else t, i) for t, i in self.dele]

    def tail_text(self) -> str:
        self.safe_order()
        f = lambda r: ",".join(f"{v:g}" for v in r)  # noqa: E731
        s = ["{deadzone_spawn}"] + [f"#{t} {i} {f(r)}" for t, i, r in sorted(self.spawn)]
        s += ["", "{deadzone_trans}"] + [f"#{t} {i} {f(r)},TRANS_LINEAR,EASE_IN_OUT,{d}"
                                          for t, i, r, d in sorted(self.trans)]
        s += ["", "{deadzone_del}"] + [f"#{t} {i}" for t, i in sorted(self.dele)]
        return "\n".join(s)


def comp_deadzones(comp: Comp, *, first_id: int = 1, step: float = STEP, tol: float = TOL,
                   song_end_ms: int | None = None) -> Result:
    """컴포지션의 솔리드 레이어 → 데드존 이벤트. 아래 레이어부터 번호를 붙인다."""
    res = Result()
    for L in comp.layers:
        if not L.solid and not L.null and getattr(L, "kind", 0) != 7:   # 널·음원·사진·영상 레이어는 말 안 함
            res.skipped.append(L.name or "이름 없는 레이어")
    zid = first_id
    for L in reversed(comp.layers):
        if not L.solid or L.t_out <= L.t_in:
            continue
        mo = motion(L, comp.width, comp.height, comp)
        res.warnings += mo.warnings
        t_end = L.t_out
        if song_end_ms:
            t_end = min(t_end, song_end_ms / 1000)
        if t_end <= L.t_in:
            continue
        keys = [t for t in mo.key_times() if t <= t_end] + ([t_end] if t_end not in mo.key_times() else [])
        keys = sorted(set(keys))
        holds = mo.holds()
        pts: list[tuple[float, tuple]] = []
        for a, b in zip(keys, keys[1:]):
            n = max(1, math.ceil((b - a) / step))
            seg = [(a + (b - a) * i / n, mo.rect(a + (b - a) * i / n)) for i in range(n)]
            seg = _simplify(seg + [(b, mo.rect(b - 1e-6))], tol)
            if pts and abs(seg[0][0] - pts[-1][0]) < 1e-9:
                seg = seg[1:]
            pts += seg
            if b in holds:
                pts.append((b, mo.rect(b)))
        if not pts:
            pts = [(L.t_in, mo.rect(L.t_in))]
        # 크기 0으로 시작하면 처음 커지기 직전에 만든다
        i0 = 0
        while i0 + 1 < len(pts) and _area0(pts[i0][1]) and _area0(pts[i0 + 1][1]):
            i0 += 1
        if all(_area0(r) for _, r in pts):
            continue
        pts = pts[i0:]
        # 크기 0으로 끝나면 그때 지운다
        i1 = len(pts) - 1
        while i1 > 0 and _area0(pts[i1][1]) and _area0(pts[i1 - 1][1]):
            i1 -= 1
        end_t = pts[i1][0] if i1 < len(pts) - 1 else t_end
        pts = pts[:i1 + 1]
        ms = [round(t * 1000) for t, _ in pts]
        res.spawn.append((ms[0], zid, _r(pts[0][1])))
        cur = _r(pts[0][1])
        for k in range(1, len(pts)):
            r = _r(pts[k][1])
            if r == cur:
                continue
            d = ms[k] - ms[k - 1]
            hold = pts[k][0] in holds
            res.trans.append((ms[k - 1] if not hold else ms[k], zid, r, 0 if hold else max(0, d)))
            cur = r
        res.dele.append((round(end_t * 1000), zid))
        res.count += 1
        zid += 1
    return res


def default_comp(comps: list[Comp], *names: str) -> int:
    """기본 선택: 이름이 같은 컴포 → 솔리드가 가장 많은 컴포."""
    def norm(s):
        return "".join((s or "").lower().split())
    for n in names:
        for i, c in enumerate(comps):
            if n and norm(c.name) == norm(n):
                return i
    if not comps:
        return -1
    return max(range(len(comps)), key=lambda i: len(comps[i].solids))


# ---------------------------------------------------------------- 채보에 넣기
def strip_deadzones(tail: str) -> str:
    out, section = [], ""
    for line in tail.splitlines():
        t = line.strip()
        if t.startswith("{") and t.endswith("}"):
            section = t[1:-1].strip()
            if section.startswith("deadzone_"):
                continue
        if section.startswith("deadzone_"):
            continue
        out.append(line)
    return "\n".join(out).strip()


def deadzone_ids(tail: str) -> list[int]:
    ids, section = [], ""
    for line in tail.splitlines():
        t = line.strip()
        if t.startswith("{") and t.endswith("}"):
            section = t[1:-1].strip()
        elif section == "deadzone_spawn" and t.startswith("#"):
            p = t[1:].split()
            if len(p) >= 2 and p[1].lstrip("-").isdigit():
                ids.append(int(p[1]))
    return ids


def merge_tail(tail: str, res: Result, replace: bool) -> str:
    """채보 끝부분(tail)에 데드존을 넣는다. replace면 기존 데드존을 지우고."""
    base = strip_deadzones(tail) if replace else tail
    if not replace and deadzone_ids(tail):
        # 기존 데드존과 섹션을 합친다
        sections: dict[str, list[str]] = {}
        order, section, keep = [], "", []
        for line in tail.splitlines():
            t = line.strip()
            if t.startswith("{") and t.endswith("}"):
                section = t[1:-1].strip()
                if section.startswith("deadzone_"):
                    sections.setdefault(section, [])
                    order.append(section)
                    continue
            if section.startswith("deadzone_"):
                if t:
                    sections[section].append(t)
            else:
                keep.append(line)
        new = res.tail_text()
        section = ""
        for line in new.splitlines():
            t = line.strip()
            if t.startswith("{"):
                section = t[1:-1]
                sections.setdefault(section, [])
            elif t:
                sections[section].append(t)
        body = []
        for sec in ("deadzone_spawn", "deadzone_trans", "deadzone_del"):
            body += ["{" + sec + "}"] + sections.get(sec, []) + [""]
        return ("\n".join(body).strip() + "\n\n" + "\n".join(keep).strip()).strip()
    return ((base + "\n\n") if base.strip() else "") + res.tail_text()
