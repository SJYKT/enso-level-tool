"""Instagram Graph API with Facebook Login for Business, 로컬 MP4 → Reel.

https://developers.facebook.com/documentation/instagram-platform/content-publishing
편집기에서 한 번 허용한 작업만 호출한다. 토큰은 화면에도 기록에도 남기지 않고, Meta 가 적어 준 까닭은 토큰·주소·번호를 빼고 보여 준다.

MP4 를 바로 올리면(rupload) Meta 서버는 그 요청 안에서 영상을 끝까지 처리해 보고 답한다. 그러다 33초쯤 지나면 처리하던 중이라도
'400 ProcessingFailedError' 라고 답한다 (2026년 10월부터, 30fps 로 40초쯤 되는 릴스부터). 그래도 처리는 이어져서 조금 뒤에 다 되는 때가
많으니 그 답만 보고 그만두지 않고 컨테이너에 물어보고, 아직이면 같은 컨테이너에 한 번 더 보낸다. 그래도 안 되면 잠깐만 여는 주소(tunnel)에서 Instagram 이 직접 받아 가게 하고,
그것도 안 되면 처음부터 한 번 더 올려 본다."""
from __future__ import annotations

import http.client
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field, replace
from threading import Event
from urllib.parse import quote

from enso_tool import media

from .lang import tr, tr_error
from .reel_text import Post, account_name

VERSION = "v27.0"
GRAPH = "graph.facebook.com"
UPLOAD = "rupload.facebook.com"
SERVICE = "ENSO Reels/Instagram"
NEEDS = ("instagram_basic", "instagram_content_publish", "pages_read_engagement")     # 토큰에 있어야 하는 권한

SUCCESS = "Instagram 릴스에 게시했어요."
CANCELLED = "게시를 중단했어요. MP4는 저장했어요."
UNKNOWN = "게시 결과를 확인하지 못했어요. 재시도 전에 Instagram에서 확인해 주세요."
FAILED = "Instagram 전송이 실패했어요. MP4는 저장했어요."
CREDENTIAL = "인스타 토큰이 없어요. '토큰 넣기'를 눌러 주세요."
EXPIRED = "인스타 토큰이 끝났어요. '토큰 넣기'로 새 토큰을 넣어 주세요."
WRONG_KIND = "이 토큰으로는 PC에 있는 영상을 못 올려요. Facebook 로그인으로 만든 토큰(EAA로 시작)이 필요해요."
DENIED = "Meta가 요청을 거부했어요. '토큰 넣기'로 새 토큰을 넣어 보고, 그래도 안 되면 앱 권한을 확인해 주세요."
BLOCKED = "인스타그램이 이 계정의 게시를 막고 있어요. 인스타 앱에서 알림을 확인해 주세요."
LIMIT = "게시 한도에 도달했어요. 나중에 다시 시도해 주세요."
INVALID = "완성된 영상의 길이, 크기 또는 형식이 Instagram 조건에 맞지 않아요."
OTHER = "등록된 계정과 게시할 아이디가 달라 전송을 중단했어요."
STUCK = "Instagram에서 동영상 처리를 완료하지 못했어요. 폴더의 MP4를 직접 올려 주세요."
STUCK_LINK = "영상이 길어서 인스타 서버가 처리를 못 끝냈어요. '막히면 임시 주소로 다시 올리기'를 켜고 다시 올려 주세요."
WRONG_COPY = "토큰을 다시 복사해서 붙여 넣어 주세요."
NO_ACCOUNT = "이 토큰으로 볼 수 있는 인스타 계정이 없어요. pages_show_list 권한과 페이스북 페이지 연결을 확인해 주세요."

STEP = 10                       # 이만큼(초)마다 물어본다
DONE, SENT, DEAD = "FINISHED", "PUBLISHED", ("ERROR", "EXPIRED")
NOT_READY = 2207027             # 아직 게시할 준비가 안 됨: 게시되지 않은 것이 분명해서 다시 보내도 된다
LOST = (OSError, http.client.HTTPException)


# ------------------------------------------------------------ 자격 증명
def _advapi():
    """(라이브러리, CREDENTIALW)."""
    import ctypes as ct
    from ctypes import wintypes as w

    class Credential(ct.Structure):
        _fields_ = [("flags", w.DWORD), ("type", w.DWORD), ("target", w.LPWSTR), ("comment", w.LPWSTR),
                    ("written", w.FILETIME), ("size", w.DWORD), ("blob", ct.c_void_p), ("persist", w.DWORD),
                    ("count", w.DWORD), ("attrs", ct.c_void_p), ("alias", w.LPWSTR), ("user", w.LPWSTR)]

    lib = ct.WinDLL("advapi32")
    lib.CredReadW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ct.POINTER(ct.POINTER(Credential))]
    lib.CredReadW.restype = w.BOOL
    lib.CredWriteW.argtypes, lib.CredWriteW.restype = [ct.POINTER(Credential), w.DWORD], w.BOOL
    lib.CredFree.argtypes, lib.CredFree.restype = [ct.c_void_p], None
    return lib, Credential


def _credentials() -> tuple[str, str]:
    """Windows 일반 자격 증명 한 항목만 요청한다. 토큰은 UTF-16LE 암호 필드로 읽는다."""
    if sys.platform != "win32":
        return "", ""
    import ctypes as ct
    lib, Credential = _advapi()
    ptr = ct.POINTER(Credential)()
    if not lib.CredReadW(SERVICE, 1, 0, ct.byref(ptr)):  # CRED_TYPE_GENERIC
        return "", ""
    try:
        c = ptr.contents
        if not c.blob or not c.size or c.size % 2:
            return "", ""
        return (c.user or "").strip(), ct.string_at(c.blob, c.size).decode("utf-16-le").rstrip("\0")
    finally:
        lib.CredFree(ptr)


def _keep(user: str, token: str) -> None:
    """같은 항목에 넣어 둔다. 사용자가 새 토큰을 넣고 저장을 누른 때만 부른다."""
    if sys.platform != "win32":
        raise OSError("윈도우에서만 저장할 수 있음")
    import ctypes as ct
    lib, Credential = _advapi()
    raw = token.encode("utf-16-le")
    blob = ct.create_string_buffer(raw, len(raw))
    c = Credential(type=1, target=SERVICE, size=len(raw), blob=ct.cast(blob, ct.c_void_p), persist=2, user=user)
    try:
        if not lib.CredWriteW(ct.byref(c), 0):
            raise OSError(f"자격 증명을 저장하지 못함 ({ct.GetLastError()})")
    finally:
        ct.memset(blob, 0, len(raw))


# ------------------------------------------------------------ 막힌 까닭
def _plain(text, *secrets: str) -> str:
    """Meta 가 적어 준 까닭을 한 줄로. 토큰, 주소, 긴 번호는 뺀다."""
    if not isinstance(text, str):
        return ""
    try:                                            # 업로드 서버는 JSON 을 글자로 한 번 더 싸서 준다
        inner = json.loads(text)
        if isinstance(inner, dict):
            error = inner.get("error")
            text = (error.get("message") if isinstance(error, dict) else error) or inner.get("message") or ""
    except (ValueError, RecursionError):
        pass
    text = str(text)
    for s in secrets:
        if s:
            text = text.replace(s, "…")
    for pattern in (r"(?i)\b(?:bearer|oauth)\s+[\w|=.-]{12,}", r"\w+://\S+", r"[A-Za-z0-9_|=+/-]{28,}", r"\d{9,}"):
        text = re.sub(pattern, "…", text)
    return " ".join(text.split())[:180]


def _number(value) -> int | None:
    return value if type(value) is int and -99 <= value <= 2_147_483_647 else None


@dataclass(slots=True)
class Diagnostic:
    """지금 하는 일과 막힌 까닭. 토큰이나 받은 답을 그대로 담지 않는다."""
    stage: str = "영상 검사"
    status: int | None = None
    code: int | None = None
    subcode: int | None = None
    kind: str = ""              # 업로드 서버가 적어 준 이름 (ProcessingFailedError …)
    reason: str = ""            # Meta 가 적어 준 까닭
    attempted: bool = False     # 최종 게시를 요청했는지
    trail: list = field(default_factory=list)       # 기록에 남길 줄
    last: "Diagnostic | None" = None                # 마지막으로 적은 까닭

    def begin(self, stage: str) -> None:
        self.stage = stage
        self.status = self.code = self.subcode = None
        self.kind = self.reason = ""

    def line(self, names=str) -> str:
        """'MP4 업로드 · HTTP 400 · ProcessingFailedError'."""
        numbers = "/".join(str(n) for n in (self.code, self.subcode) if n is not None)
        return " · ".join(x for x in (names(self.stage), f"HTTP {self.status}" if self.status else "", numbers, self.kind) if x)

    def note(self, more: str = "") -> None:
        self.trail.append(": ".join(x for x in (self.line(), self.reason, more) if x))
        self.last = replace(self, trail=[], last=None)

    def text(self) -> str:
        """편집 창에 보일 글."""
        d = self.last if self.last is not None and not self.reason else self
        return tr("막힌 곳  {where}", where=d.line(tr)) + (f"\n{tr_error(d.reason)}" if d.reason else "")


class Refused(Exception):
    """더 해 볼 것이 없는 거절. args[0] = 화면에 보일 글."""


def _meaning(status: int, code: int | None, sub: int | None) -> str:
    if code == 190 or status == 401 and code is None:
        return EXPIRED
    if sub in (2207050, 2207051):
        return BLOCKED
    if status == 429 or code in (4, 9, 17, 32, 613):
        return LIMIT
    if status == 403 or code in (3, 10) or code is not None and 200 <= code < 300:
        return DENIED
    return FAILED


# ------------------------------------------------------------ 주고받기
def _ask(host: str, method: str, path: str, headers: dict, body=None) -> tuple[int, dict | None]:
    """(HTTP 번호, 받은 JSON). 고정 HTTPS 호스트만 쓴다. 리디렉션을 따라가거나 본문에 든 URL을 열지 않는다."""
    if host not in (GRAPH, UPLOAD):
        raise OSError("모르는 서버")
    conn = http.client.HTTPSConnection(host, timeout=150)          # 주소를 주면 받아 보고 나서 답하기도 한다
    try:
        conn.set_debuglevel(0)
        try:
            conn.request(method, path, body=body, headers={"User-Agent": "ENSO-Reels", **headers})
        except ConnectionError:
            if host != UPLOAD:
                raise               # 올리는 도중에 거절하고 끊었으면 답이 와 있을 수 있다
        r = conn.getresponse()
        raw = r.read(65537)
    finally:
        conn.close()
    try:
        data = json.loads(raw) if len(raw) <= 65536 else None
    except (ValueError, RecursionError):
        data = None
    return r.status, data if isinstance(data, dict) else None


def _id(value) -> str:
    return value if isinstance(value, str) and re.fullmatch("[0-9]{1,32}", value) else ""


class _Session:
    """토큰 하나로 하는 일들."""

    def __init__(self, user: str, token: str, stop: Event, diag: Diagnostic, say=None, ask=None):
        self.user, self.token, self.stop, self.diag = user, token, stop, diag
        self.say = say or (lambda text, **kw: None)
        self.ask = ask or _ask
        self.odd: set[str] = set()  # 처리 중이라면서 잘못됐다고 적힌 단계 (기록에 한 번만)
        self.sent = False           # 최종 게시를 보낸 뒤에는 중단해도 없던 일이 안 된다

    def check(self) -> None:
        if self.stop.is_set() and not self.sent:
            raise Refused(CANCELLED)

    def graph(self, path: str, payload: dict | None = None) -> dict:
        self.check()
        headers, body = {"Authorization": "Bearer " + self.token}, None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        status, data = self.ask(GRAPH, "GET" if body is None else "POST", f"/{VERSION}/{path}", headers, body)
        d = self.diag
        d.status = status
        if 200 <= status < 300 and data is not None and "error" not in data:
            return data
        error = (data or {}).get("error")
        error = error if isinstance(error, dict) else {}
        d.code, d.subcode = _number(error.get("code")), _number(error.get("error_subcode"))
        d.reason = _plain(error.get("error_user_msg") or error.get("message"), self.token, self.user)
        raise Refused(_meaning(status, d.code, d.subcode))

    # ---------------- 순서대로
    def account(self, target: str) -> None:
        self.diag.begin("계정 확인")
        who = self.graph(f"{self.user}?fields=id,username")
        if who.get("id") != self.user or str(who.get("username", "")).lower() != account_name(target):
            raise Refused(OTHER)

    def quota(self) -> None:
        self.diag.begin("게시 한도 조회")
        try:
            used = self.graph(f"{self.user}/content_publishing_limit?fields=quota_usage")["data"][0]["quota_usage"]
        except (KeyError, IndexError, TypeError):
            return                  # 못 읽었으면 그냥 해 본다
        except Refused as e:
            if e.args[0] != FAILED:
                raise
            return
        if type(used) is int and used >= 100:
            raise Refused(LIMIT)

    def container(self, how: dict, caption: str) -> tuple[str, str]:
        """(컨테이너, MP4 를 올릴 곳)."""
        data = self.graph(f"{self.user}/media", {"media_type": "REELS", "caption": caption, **how})
        made = _id(data.get("id"))
        if not made:
            raise Refused(FAILED)
        if "video_url" in how:
            return made, ""
        where = re.fullmatch(rf"https://{re.escape(UPLOAD)}(/ig-api-upload/(?:v\d+\.\d+/)?{made})", str(data.get("uri")))
        return made, where[1] if where else f"/ig-api-upload/{VERSION}/{made}"

    def upload(self, path: str, video: str) -> bool:
        """MP4 를 그대로 올린다. 다 받아서 처리했다는 답이면 True. False 여도 컨테이너에서는 처리가 이어지고 있을 수 있다."""
        d, size, began, sent = self.diag, os.path.getsize(video), time.monotonic(), [0.0]
        d.begin("MP4 업로드")
        headers = {"Authorization": "OAuth " + self.token, "offset": "0", "file_size": str(size),
                   "Content-Length": str(size), "Content-Type": "application/octet-stream"}

        def chunks(f):
            at = 0
            while chunk := f.read(256 * 1024):
                self.check()
                yield chunk
                at += len(chunk)
                self.say("인스타에 올리는 중… {n}%", n=at * 100 // size)
            sent[0] = time.monotonic()
        try:
            with open(video, "rb") as f:
                d.status, data = self.ask(UPLOAD, "POST", path, headers, chunks(f))
        except LOST as e:
            d.reason = type(e).__name__
            data = None
        if d.status and 200 <= d.status < 300 and data and data.get("success") is True:
            return True
        info = (data or {}).get("debug_info")
        info = info if isinstance(info, dict) else {}
        kind = info.get("type")
        d.kind = kind if isinstance(kind, str) and re.fullmatch("[A-Za-z]{3,40}", kind) else ""
        error = (data or {}).get("error")
        error = error if isinstance(error, dict) else {}
        d.code = _number(error.get("code"))
        d.reason = _plain(info.get("message") or error.get("message") or (data or {}).get("message"), self.token, self.user) or d.reason
        if d.status in (401, 403, 429) or d.code == 190:
            raise Refused(_meaning(d.status, d.code, None))
        d.note("{:.0f} MB, 보내는 데 {:.0f}초, 답까지 {:.0f}초".format(
            size / 1e6, (sent[0] or time.monotonic()) - began, time.monotonic() - sent[0] if sent[0] else 0))
        return False

    def look(self, container: str) -> str:
        """컨테이너의 상태. 33초 제한에 걸린 것은 단계(video_status)에 error 라고 적히고도 처리가 이어져 FINISHED 가 되므로
        status_code 만 믿는다."""
        try:
            data = self.graph(f"{container}?fields=status_code,status,video_status")
        except Refused as e:                        # video_status 를 안 주는 때가 있다 (서브코드 2207065)
            if e.args[0] != FAILED:
                raise
            data = self.graph(f"{container}?fields=status_code,status")
        state, video = str(data.get("status_code")), data.get("video_status")
        for name, phase in video.items() if state == "IN_PROGRESS" and isinstance(video, dict) else ():
            if isinstance(phase, dict) and phase.get("status") == "error" and re.fullmatch("[a-z_]{3,30}", name) \
                    and f"{container} {name}" not in self.odd:
                self.odd.add(f"{container} {name}")
                self.diag.trail.append(f"{self.diag.stage}: IN_PROGRESS, {name} error")
        if state in DEAD:
            d, text = self.diag, data.get("status")
            found = re.search(r"\b2207\d{3}\b", text) if isinstance(text, str) else None
            d.subcode = int(found[0]) if found else None
            d.reason = _plain(text, self.token, self.user)
            d.note()
        return state

    def ready(self, live: list[str], seconds: int) -> str:
        """처리가 끝난 컨테이너. 잘못된 것은 live 에서 뺀다. 남은 것이 없거나 시간이 다 되면 빈 글자."""
        self.diag.begin("영상 처리 상태 조회")
        spent = 0
        while live:
            for c in tuple(live):
                try:
                    state = self.look(c)
                except LOST:                        # 잠깐 끊긴 것
                    continue
                if state in (DONE, SENT):
                    return c
                if state in DEAD:
                    live.remove(c)
            if spent >= seconds or not live:
                break
            if self.stop.wait(STEP):
                raise Refused(CANCELLED)
            spent += STEP
        return ""

    def direct(self, video: str, caption: str, live: list[str], patience: int) -> str:
        """MP4 를 바로 올린다. patience = 서버가 답을 포기했을 때 이어지는 처리를 기다려 볼 시간(초)."""
        self.diag.begin("업로드 컨테이너 생성")
        made, where = self.container({"upload_type": "resumable"}, caption)
        live.append(made)
        fine = self.upload(where, video)
        self.say("인스타가 영상을 처리하는 중…")
        if (done := self.ready(live, 600 if fine else patience)) or fine or made not in live:
            return done
        try:                        # 아직 처리 중이면 같은 곳에 다시 보낸다: 앞에서 해 둔 것이 있어 금방 끝나기도 한다
            self.upload(where, video)
        except Refused as e:
            if e.args[0] in (CANCELLED, EXPIRED):
                raise
            self.diag.note()
        self.say("인스타가 영상을 처리하는 중…")
        return self.ready(live, patience)

    def by_link(self, share, video: str, caption: str, live: list[str]) -> str:
        """잠깐 여는 주소를 알려 주고 Instagram 이 받아 가게 한다. 앞에 올린 것이 그새 다 되면 그것을 쓴다."""
        d = self.diag
        self.say("임시 주소로 다시 올리는 중…")
        try:
            with share(video, self.stop) as url:
                for _ in range(2):
                    d.begin("임시 주소로 올리기")
                    try:
                        live.append(self.container({"video_url": url}, caption)[0])
                        if done := self.ready(live, 600):
                            return done
                    except Refused as e:
                        if e.args[0] != FAILED:
                            raise
                        d.note()
                    except LOST as e:
                        d.reason = type(e).__name__
                        d.note()
        except LOST as e:                           # 주소를 못 열었다
            self.check()
            d.begin("임시 주소로 올리기")
            d.reason = _plain(str(e), self.token, self.user) or type(e).__name__
            d.note()
        return ""

    def send(self, container: str) -> str:
        """게시한다. 답이 확실하지 않으면 다시 보내지 않고 올라갔는지만 물어본다.
        빈 글자 = 끝까지 준비가 안 됐다는 답뿐이라 게시되지 않은 것이 분명함."""
        d, refused = self.diag, None
        d.begin("최종 게시")
        self.check()
        d.attempted = self.sent = True
        for _ in range(6):
            try:
                if _id(self.graph(f"{self.user}/media_publish", {"creation_id": container}).get("id")):
                    return SUCCESS
            except Refused as e:
                if d.subcode == NOT_READY:
                    self.stop.wait(STEP)
                    continue
                if d.status < 500 and d.code is not None:
                    refused = e
                else:
                    d.note()
            except LOST as e:
                d.reason = type(e).__name__
                d.note()
            break
        else:
            d.note()
            d.attempted = self.sent = False
            return ""
        self.diag = Diagnostic()        # 물어보다 막혀도 위에서 적은 까닭이 남게
        try:
            for _ in range(3 if refused else 6):        # 거절이라고 답하고도 올라간 때가 있다
                try:
                    if self.look(container) == SENT:
                        return SUCCESS
                except (Refused, *LOST):
                    pass
                self.stop.wait(STEP)
        finally:
            self.diag = d
        if refused:
            raise refused
        return UNKNOWN


def publish(made, post: Post, target: str, stop: Event, *, ask=None, credentials=None, probe=None, share=None,
            diagnostic: Diagnostic | None = None, say=None) -> str:
    """동기식 작업. 호출자는 화면 스레드 밖에서 실행한다. 한 작업에서 게시되는 것은 최대 하나.
    share = 영상을 잠깐 공개 주소로 여는 것 (tunnel.share). say = 지금 하는 일을 알릴 곳."""
    diag = diagnostic or Diagnostic()
    diag.begin("영상 검사")
    diag.attempted = False
    if stop.is_set() or not account_name(target):
        return CANCELLED
    if post.error():
        return post.error()
    if made.note:
        return "영상에 누락된 효과가 있어요. 저장한 MP4를 확인한 뒤 게시해 주세요."
    s = None
    try:
        info = (probe or media.probe)(made.video)
        if not (3 <= made.seconds <= 900 and 3000 <= info.duration_ms <= 900000 and info.has_video
                and info.has_audio and 23 <= info.fps <= 60 and 0 < info.width <= 1920 and info.height > 0
                and 0.01 <= info.width / info.height <= 10 and made.video.lower().endswith(".mp4")
                and 0 < os.path.getsize(made.video) <= 300_000_000):
            return INVALID
        diag.begin("자격 증명 확인")
        try:
            user, token = (credentials or _credentials)()
        except Exception:  # noqa: BLE001
            return CREDENTIAL
        if not _id(user) or not re.fullmatch(r"[!-~]+", token):
            return CREDENTIAL
        if token.startswith("IG"):
            return WRONG_KIND
        s = _Session(user, token, stop, diag, say, ask)
        s.account(target)
        s.quota()
        live: list[str] = []        # 아직 처리되고 있을 수 있는 것들. 먼저 다 된 것 하나만 게시한다
        ways = [lambda: s.direct(made.video, post.caption, live, 60), lambda: s.direct(made.video, post.caption, live, 180)]
        if share is not None:
            ways.insert(1, lambda: s.by_link(share, made.video, post.caption, live))
        for way in ways:
            if done := way():
                s.say("게시하는 중…")
                if result := s.send(done):
                    return result
                live.remove(done)
        return STUCK if share is not None else STUCK_LINK
    except Refused as e:
        if s is not None and e.args[0] not in (CANCELLED, OTHER):
            diag.note()
        return e.args[0]
    except Exception as e:  # noqa: BLE001
        # 일반 작업 실행기가 예외의 전체 스택을 기록하므로 여기서 민감한 오류를 모두 차단한다.
        diag.reason = type(e).__name__
        diag.note()
        return UNKNOWN if diag.attempted else CANCELLED if stop.is_set() else FAILED


# ------------------------------------------------------------ 토큰 넣기
@dataclass(slots=True)
class Link:
    """확인한 토큰."""
    user: str                   # Instagram 계정 번호
    name: str                   # @아이디
    token: str = field(repr=False)
    until: int = 0              # 언제까지 쓸 수 있는지 (유닉스 시각, 0 = 계속, -1 = 모름)


def connect(token: str, wanted: str = "", *, ask=None, credentials=None, now=time.time) -> Link:
    """새 토큰이 쓸 만한지 보고 계정을 찾는다. 못 쓰면 Refused(까닭). 아무것도 저장하지 않는다."""
    token = token.strip()
    if not re.fullmatch(r"[!-~]{20,1280}", token):
        raise Refused(WRONG_COPY)
    if token.startswith("IG"):
        raise Refused(WRONG_KIND)
    diag = Diagnostic()
    s = _Session("", token, Event(), diag, ask=ask)

    def found(path: str) -> list[dict]:
        try:
            data = s.graph(path)
        except Refused as e:
            if e.args[0] == EXPIRED:
                raise Refused(EXPIRED if diag.subcode else WRONG_COPY) from None      # 끝난 토큰에는 서브코드가 붙는다
            return []
        return [d for d in data.get("data", [data]) if isinstance(d, dict)]

    try:
        pages = found("me/accounts?fields=access_token,instagram_business_account%7Bid,username%7D&limit=100") \
            or found("me?fields=instagram_business_account%7Bid,username%7D")           # 페이지 토큰을 넣었을 때
        names = {}
        for page in pages:
            who = page.get("instagram_business_account")
            if isinstance(who, dict) and _id(who.get("id")):
                names[str(who.get("username", "")).lower()] = (who["id"], page.get("access_token"))
        if not names:                               # 페이지 목록은 못 봐도 전에 쓰던 계정은 볼 수 있을 때
            old = (credentials or _credentials)()[0]
            who = found(f"{old}?fields=id,username") if _id(old) else []
            if not who or who[0].get("id") != old:
                raise Refused(NO_ACCOUNT)
            names[str(who[0].get("username", "")).lower()] = (old, None)
        name = account_name(wanted)
        if name not in names:
            if name or len(names) > 1:
                raise Refused(tr("이 토큰에는 @{name} 계정이 없어요. 있는 계정: {all}", name=name or "?",
                                 all=", ".join("@" + n for n in names)))
            name = next(iter(names))
        user, page_token = names[name]
        have = {p.get("permission") for p in found("me/permissions") if p.get("status") == "granted"}
        lacks = [x for x in NEEDS if x not in have] if have else []
        if lacks:
            raise Refused(tr("토큰에 권한이 빠졌어요: {names}", names=", ".join(lacks)))
        until = _until(s, token)
        # 오래가는 토큰에서 나온 페이지 토큰은 끝나지 않는다. 그것으로도 계정이 보이면 그것을 쓴다
        if isinstance(page_token, str) and re.fullmatch(r"[!-~]{20,1280}", page_token) and (until == 0 or until > now() + 2 * 86400):
            page = _Session("", page_token, Event(), Diagnostic(), ask=ask)
            try:
                if page.graph(f"{user}?fields=id").get("id") == user and _until(s, page_token) == 0:
                    token, until = page_token, 0
            except Refused:
                pass
        return Link(user, name, token, until)
    except LOST:
        raise Refused("인터넷 연결을 확인해 주세요.") from None


def _until(s: _Session, token: str) -> int:
    """토큰이 끝나는 때. 0 = 안 끝남, -1 = 모름. 앱 개발자의 사용자 토큰(s)으로만 물어볼 수 있다: 페이지 토큰은 자기 것도 못 본다."""
    try:
        end = s.graph("debug_token?input_token=" + quote(token, safe=""))["data"]["expires_at"]
    except (Refused, KeyError, TypeError):
        return -1
    return end if type(end) is int and end >= 0 else -1


def keep(link: Link) -> None:
    _keep(link.user, link.token)
