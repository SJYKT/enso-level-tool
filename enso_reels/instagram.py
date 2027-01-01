"""Instagram Graph API with Facebook Login for Business, 로컬 MP4 → Reel.

https://developers.facebook.com/documentation/instagram-platform/content-publishing
편집기에서 한 번 허용한 작업만 호출한다. 외부 응답·예외·인증 정보는 UI나 로그로 넘기지 않는다.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import sys
from dataclasses import dataclass
from functools import partial
from threading import Event

from enso_tool import media

from .lang import tr
from .reel_text import Post, account_name

VERSION = "v27.0"
GRAPH = "graph.facebook.com"
UPLOAD = "rupload.facebook.com"
SERVICE = "ENSO Reels/Instagram"

SUCCESS = "Instagram 릴스에 게시했어요."
CANCELLED = "게시를 중단했어요. MP4는 저장했어요."
UNKNOWN = "게시 결과를 확인하지 못했어요. 재시도 전에 Instagram에서 확인해 주세요."
FAILED = "Instagram 전송이 실패했어요. MP4는 저장했어요."
CREDENTIAL = "Windows 자격 증명에서 Instagram 계정 ID와 토큰을 확인해 주세요."
DENIED = "Meta가 요청을 거부했어요. 토큰, 앱 권한과 계정 상태를 확인해 주세요."
LIMIT = "게시 한도에 도달했어요. 나중에 다시 시도해 주세요."
INVALID = "완성된 영상의 길이, 크기 또는 형식이 Instagram 조건에 맞지 않아요."


def _credentials() -> tuple[str, str]:
    """Windows 일반 자격 증명 한 항목만 요청한다. 토큰은 UTF-16LE 암호 필드로 읽는다."""
    if sys.platform != "win32":
        return "", ""
    import ctypes as ct
    from ctypes import wintypes as w

    class Credential(ct.Structure):
        _fields_ = [("flags", w.DWORD), ("type", w.DWORD), ("target", w.LPWSTR), ("comment", w.LPWSTR),
                    ("written", w.FILETIME), ("size", w.DWORD), ("blob", ct.c_void_p), ("persist", w.DWORD),
                    ("count", w.DWORD), ("attrs", ct.c_void_p), ("alias", w.LPWSTR), ("user", w.LPWSTR)]

    lib = ct.WinDLL("advapi32")
    ptr = ct.POINTER(Credential)()
    lib.CredReadW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ct.POINTER(ct.POINTER(Credential))]
    lib.CredReadW.restype = w.BOOL
    lib.CredFree.argtypes, lib.CredFree.restype = [ct.c_void_p], None
    if not lib.CredReadW(SERVICE, 1, 0, ct.byref(ptr)):  # CRED_TYPE_GENERIC
        return "", ""
    try:
        c = ptr.contents
        if not c.blob or not c.size or c.size % 2:
            return "", ""
        return (c.user or "").strip(), ct.string_at(c.blob, c.size).decode("utf-16-le").rstrip("\0")
    finally:
        lib.CredFree(ptr)


_UPLOAD_STAGE = "MP4 업로드"


@dataclass(slots=True)
class Diagnostic:
    """한 작업의 현재 단계만 보관한다. 응답이나 예외 객체를 담지 않는다."""
    stage: str = "영상 검사"
    status: int | None = None
    code: int | None = None
    subcode: int | None = None
    attempted: bool = False
    debug_present: bool | None = None
    processing_failed: bool = False
    retriable: bool | None = None

    def begin(self, stage):
        self.stage = stage
        self.status = self.code = self.subcode = None
        self.debug_present = self.retriable = None
        self.processing_failed = False

    def read_upload_debug(self, data):
        # Meta Content Publishing의 로컬 업로드 실패 예시. 문자열과 message는 보관하지 않는다.
        self.debug_present = "debug_info" in data
        info = data.get("debug_info")
        if isinstance(info, dict):
            self.processing_failed = info.get("type") == "ProcessingFailedError"
            flag = info.get("retriable")
            if type(flag) is bool:
                self.retriable = flag

    def text(self):
        def number(n):
            return str(n) if type(n) is int and 0 <= n <= 2_147_483_647 else "—"
        sent = "시도함" if self.attempted else "안 함"
        detail = tr("실패 단계  {stage} · HTTP {http}\nMeta 코드 {code} · 서브코드 {sub}\n최종 게시 요청  {sent}",
                    stage=tr(self.stage), http=number(self.status), code=number(self.code),
                    sub=number(self.subcode), sent=tr(sent))
        if self.stage == _UPLOAD_STAGE:
            unknown = tr("기타/미확인")
            present = unknown if self.debug_present is None else tr("있음" if self.debug_present else "없음")
            detail += f"\ndebug_info {present}"
            if self.debug_present:
                kind = "ProcessingFailedError" if self.processing_failed else unknown
                retry = "true" if self.retriable is True else "false" if self.retriable is False else unknown
                detail += f" · type {kind}\nretriable {retry}"
        return detail


class _Rejected(Exception):
    pass


def _request(host, method, path, headers, body, *, diagnostic):
    # 고정 HTTPS 호스트만 쓴다. 리디렉션을 따라가거나 본문에 든 URL을 열지 않는다.
    if host not in (GRAPH, UPLOAD):
        raise _Rejected(FAILED)
    conn = http.client.HTTPSConnection(host, timeout=90 if host == UPLOAD else 30)
    try:
        conn.set_debuglevel(0)
        if diagnostic.stage == "최종 게시":
            diagnostic.attempted = True
        conn.request(method, path, body=body, headers=headers)
        r = conn.getresponse()
        if type(r.status) is int and 100 <= r.status <= 599:
            diagnostic.status = r.status
        raw = r.read(65537)
        try:
            data = json.loads(raw) if len(raw) <= 65536 else None
        except (ValueError, RecursionError):
            data = None
        if host == UPLOAD and isinstance(data, dict):
            diagnostic.read_upload_debug(data)
        error = data.get("error") if isinstance(data, dict) else None
        if isinstance(error, dict):
            code, subcode = error.get("code"), error.get("error_subcode")
            if type(code) is int and 0 <= code <= 2_147_483_647:
                diagnostic.code = code
            if type(subcode) is int and 0 <= subcode <= 2_147_483_647:
                diagnostic.subcode = subcode
        if r.status in (401, 403):
            raise _Rejected(DENIED)
        if r.status == 429:
            raise _Rejected(LIMIT)
        if not isinstance(data, dict):
            raise _Rejected(FAILED)
        if not 200 <= r.status < 300 or "error" in data:
            code = (data.get("error") or {}).get("code")
            raise _Rejected(DENIED if code in (10, 190, 200) else FAILED)
        return data
    finally:
        conn.close()


def _id(value) -> str:
    return value if isinstance(value, str) and re.fullmatch("[0-9]{1,32}", value) else ""


def _chunks(stream, stop):
    while not stop.is_set():
        chunk = stream.read(256 * 1024)
        if not chunk:
            return
        yield chunk
    raise _Rejected(CANCELLED)


def publish(made, post: Post, target: str, stop: Event, *, request=None, credentials=None, probe=None,
            diagnostic: Diagnostic | None = None) -> str:
    """동기식 작업. 호출자는 화면 스레드 밖에서 실행한다. 한 작업에서 게시 요청은 최대 한 번."""
    diag = diagnostic or Diagnostic()
    diag.begin("영상 검사")
    diag.attempted = False
    if stop.is_set() or not account_name(target):
        return CANCELLED
    if post.error():
        return post.error()
    if made.note:
        return "영상에 누락된 효과가 있어요. 저장한 MP4를 확인한 뒤 게시해 주세요."
    sending = False
    try:
        request = request or partial(_request, diagnostic=diag)
        info = (probe or media.probe)(made.video)
        if not (3 <= made.seconds <= 900 and 3000 <= info.duration_ms <= 900000 and info.has_video
                and info.has_audio and 23 <= info.fps <= 60 and 0 < info.width <= 1920 and info.height > 0
                and 0.01 <= info.width / info.height <= 10 and made.video.lower().endswith(".mp4")):
            return INVALID
        with open(made.video, "rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            if not 0 < size <= 300_000_000:
                return INVALID
            diag.begin("자격 증명 확인")
            try:
                user, token = (credentials or _credentials)()
                if not _id(user) or not re.fullmatch(r"[!-~]+", token):
                    return CREDENTIAL
            except Exception:
                return CREDENTIAL

            def graph(path, payload=None):
                if stop.is_set():
                    raise _Rejected(CANCELLED)
                headers = {"Authorization": "Bearer " + token}
                body = None
                if payload is not None:
                    headers["Content-Type"] = "application/json"
                    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                return request(GRAPH, "GET" if body is None else "POST", f"/{VERSION}/{path}", headers, body)

            diag.begin("계정 확인")
            who = graph(f"{user}?fields=id,username")
            if who.get("id") != user or str(who.get("username", "")).lower() != account_name(target):
                return "등록된 계정과 게시할 아이디가 달라 전송을 중단했어요."
            diag.begin("게시 한도 조회")
            usage = graph(f"{user}/content_publishing_limit?fields=quota_usage")["data"][0]["quota_usage"]
            if int(usage) >= 100:
                return LIMIT
            diag.begin("업로드 컨테이너 생성")
            session = graph(f"{user}/media", {"media_type": "REELS", "upload_type": "resumable",
                                             "caption": post.caption})
            container = _id(session.get("id"))
            path = f"/ig-api-upload/{VERSION}/{container}"
            if not container or session.get("uri") != f"https://{UPLOAD}{path}":
                return FAILED
            if stop.is_set():
                return CANCELLED
            headers = {"Authorization": "OAuth " + token, "offset": "0", "file_size": str(size),
                       "Content-Length": str(size), "Content-Type": "application/octet-stream"}
            diag.begin(_UPLOAD_STAGE)
            reply = request(UPLOAD, "POST", path, headers, _chunks(stream, stop))
            if reply.get("success") is not True:
                return FAILED

        # 1분 간격, 최대 5회. 게시 응답이 불확실할 때에는 자동으로 다시 보내지 않는다.
        for attempt in range(5):
            if attempt and stop.wait(60):
                return CANCELLED
            diag.begin("영상 처리 상태 조회")
            state = graph(f"{container}?fields=status_code").get("status_code")
            if state == "PUBLISHED":
                return SUCCESS
            if state == "FINISHED":
                if stop.is_set():
                    return CANCELLED
                sending = True
                diag.begin("최종 게시")
                result = graph(f"{user}/media_publish", {"creation_id": container})
                return SUCCESS if _id(result.get("id")) else UNKNOWN
            if state != "IN_PROGRESS":
                return "Instagram에서 동영상 처리를 완료하지 못했어요. MP4는 저장했어요."
        return "Instagram 처리 대기 시간을 넘겼어요. 게시 요청은 보내지 않았어요."
    except _Rejected as exc:
        if sending:
            return UNKNOWN
        reason = exc.args[0] if exc.args else FAILED
        return reason if reason in (CANCELLED, DENIED, LIMIT) else FAILED
    except Exception:
        # 일반 작업 실행기가 예외의 전체 스택을 기록하므로 여기서 민감한 오류를 모두 차단한다.
        return UNKNOWN if sending else CANCELLED if stop.is_set() else FAILED
