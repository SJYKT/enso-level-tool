"""Only in-memory Meta responses. No application credentials or network calls."""
import json
import logging
from types import SimpleNamespace

import pytest

from enso_reels import instagram as ig
from enso_reels.reel_text import Post


class Stop:
    def __init__(self):
        self.stopped = False
        self.waits = []

    def is_set(self):
        return self.stopped

    def wait(self, seconds):
        self.waits.append(seconds)
        return self.stopped


@pytest.fixture
def session(monkeypatch, tmp_path):
    video = tmp_path / "synthetic.mp4"
    video.write_bytes(b"frame" * 60_000)
    made = SimpleNamespace(video=str(video), seconds=4, note="")
    s = SimpleNamespace(calls=[], stop=Stop(), made=made, video=video, reject=None, fail=None, replies=[
        {"id": "42", "username": "owner"}, {"data": [{"quota_usage": 1}]},
        {"id": "63", "uri": f"https://{ig.UPLOAD}/ig-api-upload/{ig.VERSION}/63"},
        {"success": True}, {"status_code": "IN_PROGRESS"}, {"status_code": "FINISHED"}, {"id": "84"}])
    s.info = SimpleNamespace(has_video=True, has_audio=True, width=1080, height=1920, fps=60, duration_ms=4000)
    s.post = Post("제목", "두 줄\n내용 #play", "한글, #map   demo")
    dummy = "mock-" + str(id(s))

    class FakeConnection:
        def __init__(self, host, timeout):
            self.host = host
            self.index = len(s.calls)
            assert timeout > 0

        def set_debuglevel(self, level):
            assert level == 0

        def request(self, method, path, body, headers):
            scheme = "OAuth " if self.host == ig.UPLOAD else "Bearer "
            assert headers.pop("Authorization") == scheme + dummy
            assert dummy not in path and "access_token" not in path
            if self.host == ig.UPLOAD:
                chunks = list(body)
                assert len(chunks) > 1
                data = b"".join(chunks)
            else:
                data = json.loads(body) if body else None
            s.calls.append((self.host, method, path, data, headers))
            if self.index == s.fail:
                raise OSError("do not echo " + dummy)
            if self.index == s.reject:
                s.stop.stopped = True

        def getresponse(self):
            res = s.replies[self.index]
            status, data = res if isinstance(res, tuple) else (200, res)
            raw = json.dumps(data).encode() if not isinstance(data, bytes) else data
            return SimpleNamespace(read=lambda n: raw[:n], status=status)

        def close(self):
            pass

    monkeypatch.setattr(ig.http.client, "HTTPSConnection", FakeConnection)
    monkeypatch.setattr(ig, "_credentials", lambda: ("42", dummy))
    monkeypatch.setattr(ig.media, "probe", lambda _: s.info)

    def run():
        s.diag = ig.Diagnostic()
        result = ig.publish(s.made, s.post, "@Owner", s.stop, diagnostic=s.diag)
        visible = result + s.diag.text() + repr(s.diag)
        assert dummy not in visible and "private response" not in visible
        return result
    s.run = run
    return s


def test_local_reel_contract(session):
    s = session
    assert s.run() == ig.SUCCESS
    assert s.stop.waits == [60]
    assert [(host, method, path) for host, method, path, _, _ in s.calls] == [
        (ig.GRAPH, "GET", "/v27.0/42?fields=id,username"),
        (ig.GRAPH, "GET", "/v27.0/42/content_publishing_limit?fields=quota_usage"),
        (ig.GRAPH, "POST", "/v27.0/42/media"),
        (ig.UPLOAD, "POST", "/ig-api-upload/v27.0/63"),
        (ig.GRAPH, "GET", "/v27.0/63?fields=status_code"),
        (ig.GRAPH, "GET", "/v27.0/63?fields=status_code"),
        (ig.GRAPH, "POST", "/v27.0/42/media_publish")]
    assert s.calls[2][3] == {"media_type": "REELS", "upload_type": "resumable",
                             "caption": "제목\n\n두 줄\n내용 #play\n\n#한글 #map #demo"}
    assert s.calls[3][3] == s.video.read_bytes()
    assert s.calls[3][4] == {"offset": "0", "file_size": "300000", "Content-Length": "300000",
                             "Content-Type": "application/octet-stream"}
    assert s.calls[6][3] == {"creation_id": "63"}


@pytest.mark.parametrize("index,response", [
    (0, {"id": "42", "username": "someone_else"}), (0, {"id": "99", "username": "owner"}),
    (0, (401, {"error": {"message": "private response"}})), (1, {"data": [{"quota_usage": 100}]}),
    (2, {"id": "63", "uri": "https://rupload.facebook.com.example.org/ig-api-upload/v27.0/63"}),
    (2, {"id": "63", "uri": "https://rupload.facebook.com/ig-api-upload/v27.0/42"}),
    (2, {"id": "../other"}), (2, (403, {})), (2, (429, {})), (2, (302, {})),
    (3, {"success": False, "message": "private response"}), (3, b"not json"),
    (3, (400, {"error": {"code": 190, "message": "private response"}})),
    (4, {"status_code": "ERROR"}), (4, {"status_code": "EXPIRED"}), (4, {"status_code": "other"}),
])
def test_preconditions_fail_closed(session, index, response):
    session.replies[index] = response
    assert session.run() not in (ig.SUCCESS, ig.UNKNOWN)
    assert len(session.calls) == index + 1


@pytest.mark.parametrize("failure", ["network", "missing_id", "rejected"])
def test_lost_publish_response_never_retries(session, failure):
    if failure == "network":
        session.fail = 6
    else:
        session.replies[6] = {} if failure == "missing_id" else (500, {"error": {"message": "private response"}})
    assert session.run() == ig.UNKNOWN
    assert len(session.calls) == 7


def test_processing_timeout_is_bounded(session):
    session.replies[4:] = [{"status_code": "IN_PROGRESS"}] * 6
    assert session.run() != ig.SUCCESS
    assert len(session.calls) == 9 and session.stop.waits == [60] * 4


def test_already_published_is_not_sent_twice(session):
    session.replies[4] = {"status_code": "PUBLISHED"}
    assert session.run() == ig.SUCCESS and len(session.calls) == 5
    assert not session.diag.attempted


@pytest.mark.parametrize("index,stage", [
    (0, "계정 확인"), (1, "게시 한도 조회"), (2, "업로드 컨테이너 생성"),
    (3, "MP4 업로드"), (4, "영상 처리 상태 조회"), (5, "영상 처리 상태 조회"), (6, "최종 게시"),
])
def test_only_safe_diagnostics(session, index, stage, capsys):
    s = session
    s.replies[index] = (400, {"error": {"code": 100, "error_subcode": 2207001,
        "message": "private response Authorization: Bearer https://example.invalid/42",
        "error_user_msg": "owner", "fbtrace_id": "hidden"}, "id": "42"})
    assert s.run() == (ig.UNKNOWN if index == 6 else ig.FAILED)
    attempted = "시도함" if index == 6 else "안 함"
    extra = "\ndebug_info 없음" if index == 3 else ""
    assert s.diag.text() == (f"실패 단계  {stage} · HTTP 400\n"
                             "Meta 코드 100 · 서브코드 2207001\n"
                             f"최종 게시 요청  {attempted}{extra}")
    assert len(s.calls) == index + 1
    assert sum(path.endswith("/media_publish") for _, _, path, _, _ in s.calls) == int(index == 6)
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("status,kind,flag,expected_type,expected_retry", [
    (400, "ProcessingFailedError", False, "ProcessingFailedError", "false"),
    (400, "ProcessingFailedError", True, "ProcessingFailedError", "true"),
    (200, "ProcessingFailedError", "false", "ProcessingFailedError", "기타/미확인"),
    (400, "ProcessingFailedError\nprivate response", 1, "기타/미확인", "기타/미확인"),
    (400, "OtherError", 0, "기타/미확인", "기타/미확인"),
    (400, ["private response"], {"private": "response"}, "기타/미확인", "기타/미확인"),
    (400, None, True, "기타/미확인", "true"),
])
def test_upload_debug_is_allowlisted(session, status, kind, flag, expected_type, expected_retry,
                                     monkeypatch, capsys):
    def reject_log(*args, **kwargs):
        pytest.fail("unexpected log call")

    monkeypatch.setattr(logging.Logger, "handle", reject_log)
    private = "private response https://example.invalid/987654321012345 Authorization: Bearer FAKE_SECRET"
    session.replies[3] = (status, {"success": False, "message": private, "id": "987654321012345",
        "debug_info": {"type": kind, "retriable": flag, "message": private, "url": private,
                       "token": "FAKE_SECRET", "headers": {"Authorization": private}}})
    assert session.run() == ig.FAILED
    diag = session.diag
    assert diag.text() == (f"실패 단계  MP4 업로드 · HTTP {status}\n"
                           "Meta 코드 — · 서브코드 —\n최종 게시 요청  안 함\n"
                           f"debug_info 있음 · type {expected_type}\nretriable {expected_retry}")
    assert all(x not in repr(diag) for x in ("FAKE_SECRET", "987654321012345", "example.invalid", "Authorization"))
    assert capsys.readouterr() == ("", "")
    assert not diag.attempted and len(session.calls) == 4
    assert all(not path.endswith("/media_publish") for _, _, path, _, _ in session.calls)


@pytest.mark.parametrize("info", [None, {}, "private response", ["private response"], 1])
def test_malformed_debug_has_no_raw_fallback(session, info):
    session.replies[3] = (400, {"debug_info": info})
    assert session.run() == ig.FAILED
    assert session.diag.text().endswith("debug_info 있음 · type 기타/미확인\nretriable 기타/미확인")
    assert len(session.calls) == 4 and not session.diag.attempted


def test_unreadable_upload_response_is_not_reported_as_absent(session):
    session.replies[3] = (400, b"private response")
    assert session.run() == ig.FAILED
    assert session.diag.text().endswith("debug_info 기타/미확인")
    assert len(session.calls) == 4 and not session.diag.attempted


def test_debug_does_not_carry_into_processing_or_parse_graph_errors(session):
    info = {"type": "ProcessingFailedError", "retriable": True, "message": "private response"}
    session.replies[3] = {"success": True, "debug_info": info}
    session.replies[4] = (400, {"debug_info": info})
    assert session.run() == ig.FAILED
    assert session.diag == ig.Diagnostic("영상 처리 상태 조회", 400)
    assert "debug_info" not in session.diag.text()
    assert len(session.calls) == 5


@pytest.mark.parametrize("value", [True, False, "190", "private response", 1.5, -1,
                                   12345678901234567, {"id": "42"}, ["private response"], None])
def test_reject_non_code_values(session, value):
    session.replies[2] = (403, {"error": {"code": value, "error_subcode": value}})
    assert session.run() == ig.DENIED
    assert session.diag.status == 403
    assert session.diag.code is session.diag.subcode is None
    assert "Meta 코드 — · 서브코드 —" in session.diag.text()


@pytest.mark.parametrize("status,reason", [(401, ig.DENIED), (403, ig.DENIED), (429, ig.LIMIT)])
def test_http_classification_keeps_numeric_codes(session, status, reason):
    session.replies[0] = (status, {"error": {"code": 190, "error_subcode": 463}})
    assert session.run() == reason
    assert (session.diag.status, session.diag.code, session.diag.subcode) == (status, 190, 463)


@pytest.mark.parametrize("index", [1, 3, 5, 6])
def test_connection_failure_does_not_reuse_previous_status(session, index):
    session.fail = index
    assert session.run() == (ig.UNKNOWN if index == 6 else ig.FAILED)
    assert session.diag.status is session.diag.code is session.diag.subcode is None
    assert session.diag.attempted == (index == 6)
    assert len(session.calls) == index + 1
    assert "do not echo" not in session.diag.text()


@pytest.mark.parametrize("data", [b"private response", b"x" * 65537, {}, {"error": "private response"}],
                         ids=["malformed", "oversized", "empty", "non-object-error"])
def test_unusable_final_response_keeps_uncertainty(session, data):
    session.replies[6] = data
    assert session.run() == ig.UNKNOWN
    assert session.diag == ig.Diagnostic("최종 게시", 200, attempted=True)
    assert len(session.calls) == 7


def test_local_failure_stages(session, monkeypatch):
    session.info.has_audio = False
    assert session.run() == ig.INVALID
    assert session.diag == ig.Diagnostic("영상 검사")
    session.info.has_audio = True
    monkeypatch.setattr(ig, "_credentials", lambda: ("", ""))
    assert session.run() == ig.CREDENTIAL
    assert session.diag == ig.Diagnostic("자격 증명 확인")
    assert not session.calls


@pytest.mark.parametrize("cancel_at", [0, 2, 3, 4, 5])
def test_stop_before_publish(session, cancel_at):
    session.reject = cancel_at
    assert session.run() == ig.CANCELLED
    assert len(session.calls) == cancel_at + 1


@pytest.mark.parametrize("change", ["short", "long", "silent", "missing", "empty", "large", "fallback", "caption"])
def test_invalid_export_makes_no_request(session, change, monkeypatch):
    s = session
    monkeypatch.setattr(ig, "_credentials", lambda: pytest.fail("must not read credentials"))
    if change == "short":
        s.made.seconds = 2.999
    elif change == "long":
        s.info.duration_ms = 900010
    elif change == "silent":
        s.info.has_audio = False
    elif change == "missing":
        s.made.video += ".missing"
    elif change == "empty":
        s.video.write_bytes(b"")
    elif change == "large":
        monkeypatch.setattr(ig.os, "fstat", lambda _: SimpleNamespace(st_size=300_000_001))
    elif change == "fallback":
        s.made.note = "fallback"
    else:
        s.post = Post("a" * 2201)
    assert s.run() != ig.SUCCESS and not s.calls


def test_missing_credentials_and_invalid_id_are_safe(session, monkeypatch):
    for values in (("", ""), ("42", ""), ("42/path", "x"), ("42", "x\r\nheader")):
        monkeypatch.setattr(ig, "_credentials", lambda: values)
        assert session.run() == ig.CREDENTIAL
    assert session.calls == []


def test_caption_limits_include_title_and_body():
    assert not Post("a" * 2200).error()
    assert Post("a" * 2200, "b").error()
    assert Post("#one", tags="tag " * 30).error()
    assert Post(description="@someone " * 21).error()
    assert not Post(tags="tag " * 30).error()
