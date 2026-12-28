"""Windows 소리 녹음: ENSO 프로세스가 내는 소리만 (Discord, 브라우저 소리는 안 들어감).

Windows 10 2004 부터 있는 프로세스 루프백(ActivateAudioInterfaceAsync)을 ctypes 로 직접 부른다.
받은 조각마다 QPC 시각이 있어서, 나중에 영상 시간에 맞춰 빈 곳은 무음으로 채운다."""
from __future__ import annotations

import ctypes as C
import sys
import threading
import time

import numpy as np

from .clock import qpc_to_perf

RATE = 48000
CHANNELS = 2

if sys.platform == "win32":
    from ctypes import wintypes as W
    HRESULT = C.c_long
    FUNC = C.WINFUNCTYPE
else:                       # 문서·검사용으로 가져오기만 가능하게
    W = None
    HRESULT = C.c_long
    FUNC = C.CFUNCTYPE


class GUID(C.Structure):
    _fields_ = [("d1", C.c_uint32), ("d2", C.c_uint16), ("d3", C.c_uint16), ("d4", C.c_ubyte * 8)]

    @classmethod
    def of(cls, s: str) -> "GUID":
        h = s.replace("-", "")
        return cls(int(h[:8], 16), int(h[8:12], 16), int(h[12:16], 16), (C.c_ubyte * 8)(*bytes.fromhex(h[16:])))


IID_IUnknown = GUID.of("00000000-0000-0000-C000-000000000046")
IID_IAgileObject = GUID.of("94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90")
IID_Handler = GUID.of("41D949AB-9862-444A-80F6-C261334DA5EB")
IID_IAudioClient = GUID.of("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")
IID_IAudioCaptureClient = GUID.of("C8ADBD64-E71E-48A0-A4DE-185C395CD317")
CLSID_MMDeviceEnumerator = GUID.of("BCDE0395-E52F-467C-8E3D-C4579291692E")
IID_IMMDeviceEnumerator = GUID.of("A95664D2-9614-4F35-A746-DE8DB63617E6")

STREAM_LOOPBACK = 0x00020000
STREAM_AUTOCONVERT = 0x80000000 | 0x08000000
FLAG_SILENT = 2
FLAG_BAD_TIME = 4


class WAVEFORMATEX(C.Structure):
    _pack_ = 1
    _fields_ = [("tag", C.c_uint16), ("channels", C.c_uint16), ("rate", C.c_uint32), ("bytes", C.c_uint32),
                ("align", C.c_uint16), ("bits", C.c_uint16), ("extra", C.c_uint16)]


class LoopbackParams(C.Structure):         # AUDIOCLIENT_ACTIVATION_PARAMS
    _fields_ = [("type", C.c_int), ("pid", C.c_uint32), ("mode", C.c_int)]


class PropVariantBlob(C.Structure):
    _fields_ = [("vt", C.c_uint16), ("r1", C.c_uint16), ("r2", C.c_uint16), ("r3", C.c_uint16),
                ("size", C.c_uint32), ("data", C.c_void_p)]


class AudioError(OSError):
    pass


def _check(hr: int, what: str) -> None:
    if hr < 0:
        raise AudioError(f"{what} 0x{hr & 0xFFFFFFFF:08X}")


def _call(obj, index: int, *args, types=()):
    """COM 메서드 부르기 (vtable 번호로)."""
    vtbl = C.cast(C.cast(obj, C.POINTER(C.c_void_p))[0], C.POINTER(C.c_void_p))
    return FUNC(HRESULT, C.c_void_p, *types)(vtbl[index])(obj, *args)


def _release(obj) -> None:
    if obj:
        _call(obj, 2)


class _Handler:
    """IActivateAudioInterfaceCompletionHandler (끝나면 이벤트만 켠다). 다른 스레드에서 불려서 IAgileObject 도 답해야 한다."""

    def __init__(self):
        self.done = threading.Event()
        qi = FUNC(HRESULT, C.c_void_p, C.POINTER(GUID), C.POINTER(C.c_void_p))
        ref = FUNC(C.c_ulong, C.c_void_p)
        fin = FUNC(HRESULT, C.c_void_p, C.c_void_p)
        self._keep = (qi(self._query), ref(lambda this: 2), ref(lambda this: 1), fin(self._completed))
        self._vtbl = (C.c_void_p * 4)(*(C.cast(f, C.c_void_p).value for f in self._keep))
        self._obj = (C.c_void_p * 1)(C.addressof(self._vtbl))
        self.ptr = C.c_void_p(C.addressof(self._obj))

    def _query(self, this, iid, out):
        got = bytes(iid.contents)
        if got in (bytes(IID_IUnknown), bytes(IID_Handler), bytes(IID_IAgileObject)):
            out[0] = this
            return 0
        out[0] = None
        return -2147467262          # E_NOINTERFACE

    def _completed(self, this, op):
        self.done.set()
        return 0


def _format(is_float: bool) -> WAVEFORMATEX:
    bits = 32 if is_float else 16
    align = CHANNELS * bits // 8
    return WAVEFORMATEX(3 if is_float else 1, CHANNELS, RATE, RATE * align, align, bits, 0)


def _process_client(pid: int):
    """프로세스 하나의 소리를 듣는 IAudioClient."""
    dll = C.WinDLL("Mmdevapi.dll")
    try:
        fn = dll.ActivateAudioInterfaceAsync
    except AttributeError:
        raise AudioError("이 Windows 는 프로그램별 녹음을 지원하지 않아요") from None
    fn.restype = HRESULT
    fn.argtypes = [C.c_wchar_p, C.POINTER(GUID), C.c_void_p, C.c_void_p, C.POINTER(C.c_void_p)]
    params = LoopbackParams(1, pid, 0)      # PROCESS_LOOPBACK, 이 프로세스와 자식
    pv = PropVariantBlob(65, 0, 0, 0, C.sizeof(params), C.addressof(params))    # VT_BLOB
    handler, op = _Handler(), C.c_void_p()
    _check(fn("VAD\\Process_Loopback", C.byref(IID_IAudioClient), C.byref(pv), handler.ptr, C.byref(op)),
           "ActivateAudioInterfaceAsync")
    try:
        if not handler.done.wait(5):
            raise AudioError("ActivateAudioInterfaceAsync 응답 없음")
        res, unk = HRESULT(-1), C.c_void_p()
        _check(_call(op, 3, C.byref(res), C.byref(unk), types=(C.POINTER(HRESULT), C.POINTER(C.c_void_p))),
               "GetActivateResult")
        _check(res.value, "프로세스 녹음")
        return unk
    finally:
        _release(op)


def _device_client():
    """기본 스피커에서 나는 소리 전체 (프로세스 녹음이 안 되는 PC 검사용)."""
    ole = C.WinDLL("ole32.dll")
    en, dev, cl = C.c_void_p(), C.c_void_p(), C.c_void_p()
    ole.CoCreateInstance.restype = HRESULT
    ole.CoCreateInstance.argtypes = [C.POINTER(GUID), C.c_void_p, C.c_uint32, C.POINTER(GUID), C.POINTER(C.c_void_p)]
    _check(ole.CoCreateInstance(C.byref(CLSID_MMDeviceEnumerator), None, 23, C.byref(IID_IMMDeviceEnumerator),
                                C.byref(en)), "MMDeviceEnumerator")
    try:
        _check(_call(en, 4, 0, 0, C.byref(dev), types=(C.c_int, C.c_int, C.POINTER(C.c_void_p))),
               "GetDefaultAudioEndpoint")
        _check(_call(dev, 3, C.byref(IID_IAudioClient), 23, None, C.byref(cl),
                     types=(C.POINTER(GUID), C.c_uint32, C.c_void_p, C.POINTER(C.c_void_p))), "Activate")
        return cl
    finally:
        _release(dev)
        _release(en)


class LoopbackRecorder:
    """켜면 스레드에서 소리를 모으고, 끄면 (float32 스테레오 48kHz, 첫 샘플의 perf_counter 시각)을 준다."""

    def __init__(self, pid: int, device: bool = False):
        self.pid = pid
        self.device = device
        self.error = ""
        self.packets: list[tuple[float, np.ndarray]] = []       # (시각, 샘플)
        self.started = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._main, name="wasapi", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.ident:
            self._thread.join(5)

    # ------------------------------------------------------------ 스레드
    def _main(self) -> None:
        ole = C.WinDLL("ole32.dll")
        ole.CoInitializeEx(None, 0)
        client = capture = None
        try:
            client, is_float = self._open()
            capture = C.c_void_p()
            _check(_call(client, 14, C.byref(IID_IAudioCaptureClient), C.byref(capture),
                         types=(C.POINTER(GUID), C.POINTER(C.c_void_p))), "GetService")
            off = qpc_to_perf()
            _check(_call(client, 10), "Start")
            self.started.set()
            while not self._stop.is_set():
                self._drain(capture, is_float, off)
                time.sleep(0.008)
            self._drain(capture, is_float, off)
            _call(client, 11)
        except Exception as e:  # noqa: BLE001  (소리만 못 쓰고 녹화는 계속)
            self.error = str(e)
        finally:
            _release(capture)
            _release(client)
            ole.CoUninitialize()
            self.started.set()

    def _open(self):
        err = None
        for is_float in (True, False):
            client = _device_client() if self.device else _process_client(self.pid)
            fmt = _format(is_float)
            flags = STREAM_LOOPBACK | STREAM_AUTOCONVERT
            hr = _call(client, 3, 0, flags, 2000000, 0, C.byref(fmt), None,     # 공유 모드, 버퍼 0.2초
                       types=(C.c_int, C.c_uint32, C.c_longlong, C.c_longlong, C.c_void_p, C.c_void_p))
            if hr >= 0:
                return client, is_float
            err = hr
            _release(client)
        _check(err, "Initialize")

    def _drain(self, capture, is_float: bool, off: float) -> None:
        size = C.c_uint32()
        while _call(capture, 5, C.byref(size), types=(C.POINTER(C.c_uint32),)) == 0 and size.value:
            data, frames, flags = C.c_void_p(), C.c_uint32(), C.c_uint32()
            pos, qpc = C.c_uint64(), C.c_uint64()
            hr = _call(capture, 3, C.byref(data), C.byref(frames), C.byref(flags), C.byref(pos), C.byref(qpc),
                       types=(C.POINTER(C.c_void_p), C.POINTER(C.c_uint32), C.POINTER(C.c_uint32),
                              C.POINTER(C.c_uint64), C.POINTER(C.c_uint64)))
            now = time.perf_counter()
            if hr != 0 or not frames.value:
                break
            n = frames.value
            if flags.value & FLAG_SILENT or not data.value:
                a = np.zeros((n, CHANNELS), np.float32)
            elif is_float:
                a = np.frombuffer(C.string_at(data, n * 8), np.float32).reshape(n, CHANNELS).copy()
            else:
                a = np.frombuffer(C.string_at(data, n * 4), np.int16).reshape(n, CHANNELS).astype(np.float32) / 32768
            _call(capture, 4, n, types=(C.c_uint32,))
            t = qpc.value / 1e7 + off
            if flags.value & FLAG_BAD_TIME or not qpc.value or abs(now - t) > 1.0:
                t = now - n / RATE              # 시각이 이상하면 받은 때로
            self.packets.append((t, a))


def join_packets(packets, t0: float, length: float, rate: int = RATE, slack: float = 0.06) -> np.ndarray:
    """조각들을 t0 부터 length 초짜리 소리 하나로. 이어진 조각은 그대로 붙이고 slack 넘게 벌어지면 시각에 맞춰 다시 놓는다."""
    out = np.zeros((max(0, int(round(length * rate))), CHANNELS), np.float32)
    at = None
    for t, a in packets:
        want = (t - t0) * rate
        if at is None or abs(want - at) > slack * rate:
            at = int(round(want))
        i, j = at, at + len(a)
        x, y = max(0, i), min(len(out), j)
        if y > x:
            out[x:y] = a[x - i:y - i]
        at = j
    return out
