"""같이 켜는 다른 프로그램이 혼자 남지 않게 한다."""
from __future__ import annotations

import subprocess
import sys

_job = None


def tie(p: subprocess.Popen) -> None:
    """이 프로그램이 갑자기 꺼져도 p 가 혼자 남지 않게, 우리가 꺼지면 윈도우가 같이 끄게 묶는다."""
    global _job
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32")
    k.CreateJobObjectW.restype = w.HANDLE
    k.SetInformationJobObject.argtypes = (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
    k.AssignProcessToJobObject.argtypes = (w.HANDLE, w.HANDLE)
    if _job is None:
        limits = (ctypes.c_byte * 144)()                            # JOBOBJECT_EXTENDED_LIMIT_INFORMATION (64비트)
        ctypes.c_uint32.from_buffer(limits, 16).value = 0x2000      # LimitFlags = KILL_ON_JOB_CLOSE
        _job = k.CreateJobObjectW(None, None)
        k.SetInformationJobObject(_job, 9, limits, 144)
    k.AssignProcessToJobObject(_job, int(p._handle))
