"""메모리 안의 가짜 Meta 만 쓴다. 진짜 자격 증명도 네트워크도 건드리지 않는다."""
import json
import logging
import re
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from enso_reels import instagram as ig
from enso_reels.reel_text import Post

USER, TOKEN, LINK = "17841400000000042", "EAAmock-token-for-tests-0123456789", "https://some-words-here.trycloudflare.com/0123456789abcdef/reel.mp4"
TIMED_OUT = (400, {"debug_info": {"retriable": False, "type": "ProcessingFailedError", "message": "Request processing failed"}})
GOING, DONE, ERROR = {"status_code": "IN_PROGRESS"}, {"status_code": "FINISHED"}, \
    {"status_code": "ERROR", "status": "Error: Media upload has failed with error code 2207076"}


class Stop:
    def __init__(self):
        self.stopped, self.waits = False, []

    def is_set(self):
        return self.stopped

    def wait(self, seconds):
        self.waits.append(seconds)
        return self.stopped


class Meta:
    """컨테이너마다 물어볼 때 돌려줄 상태를 차례대로 적어 둔다. 마지막 것은 계속 돌려준다."""

    def __init__(self):
        self.calls = []                 # (서버, 방법, 경로, 보낸 것, 머리글)
        self.states = [[GOING, DONE]]   # 만든 컨테이너 차례대로
        self.uploads = [{"success": True}]
        self.publishes = [{"id": "84"}]
        self.special = {}               # 몇 번째 부름인지 → 답 (예외면 끊긴 것)
        self.at = lambda n, kind: None

    def kinds(self):
        return [self.kind(h, m, p) for h, m, p, _, _ in self.calls]

    @staticmethod
    def kind(host, method, path):
        if host == ig.UPLOAD:
            return "upload"
        name = re.sub(rf"^/{re.escape(ig.VERSION)}/", "", path)
        for key, pattern in (("account", rf"{USER}\?"), ("quota", rf"{USER}/content_publishing_limit"), ("make", rf"{USER}/media$"),
                             ("publish", rf"{USER}/media_publish$"), ("look", r"6\d\d\?")):
            if re.match(pattern, name):
                return key
        return name

    def answer(self, host, method, path, data, headers):
        n, kind = len(self.calls), self.kind(host, method, path)
        self.calls.append((host, method, path, data, headers))
        self.at(n, kind)
        if n in self.special:
            return self.special[n]
        if kind == "account":
            return {"id": USER, "username": "owner"}
        if kind == "quota":
            return {"data": [{"quota_usage": 1}]}
        if kind == "make":
            made = 600 + self.kinds().count("make") - 1
            return {"id": str(made), **({} if "video_url" in data else {"uri": f"https://{ig.UPLOAD}/ig-api-upload/{ig.VERSION}/{made}"})}
        if kind == "upload":
            return self.uploads[min(self.kinds().count("upload"), len(self.uploads)) - 1]
        if kind == "publish":
            return self.publishes[min(self.kinds().count("publish"), len(self.publishes)) - 1]
        which = int(re.search(r"/(6\d\d)\?", path)[1]) - 600
        left = self.states[which]
        return left.pop(0) if len(left) > 1 else left[0]


@pytest.fixture
def s(monkeypatch, tmp_path):
    video = tmp_path / "synthetic.mp4"
    video.write_bytes(b"frame" * 60_000)
    meta = Meta()
    s = SimpleNamespace(meta=meta, stop=Stop(), video=video, said=[], opened=[], share=None,
                        made=SimpleNamespace(video=str(video), seconds=4, note=""),
                        info=SimpleNamespace(has_video=True, has_audio=True, width=1080, height=1920, fps=60, duration_ms=4000),
                        post=Post("제목", "두 줄\n내용 #play", "한글, #map   demo"))

    class FakeConnection:
        def __init__(self, host, timeout):
            self.host = host
            assert timeout > 0

        def set_debuglevel(self, level):
            assert level == 0

        def request(self, method, path, body, headers):
            assert headers.pop("Authorization") == ("OAuth " if self.host == ig.UPLOAD else "Bearer ") + TOKEN
            assert TOKEN not in path and "access_token" not in path
            if self.host == ig.UPLOAD:
                chunks = list(body)
                assert len(chunks) > 1
                data = b"".join(chunks)
            else:
                data = json.loads(body) if body else None
            self.got = meta.answer(self.host, method, path, data, headers)
            if isinstance(self.got, Exception):
                raise self.got

        def getresponse(self):
            status, data = self.got if isinstance(self.got, tuple) else (200, self.got)
            raw = json.dumps(data).encode() if not isinstance(data, bytes) else data
            return SimpleNamespace(read=lambda n: raw[:n], status=status)

        def close(self):
            pass

    @contextmanager
    def share(path, stop):
        assert path == s.made.video and stop is s.stop
        s.opened.append("open")
        try:
            yield LINK
        finally:
            s.opened.append("closed")

    monkeypatch.setattr(ig.http.client, "HTTPSConnection", FakeConnection)
    monkeypatch.setattr(ig, "_credentials", lambda: (USER, TOKEN))
    monkeypatch.setattr(ig.media, "probe", lambda _: s.info)
    monkeypatch.setattr(logging.Logger, "handle", lambda *a: pytest.fail("기록하면 안 됨"))
    s.share = share

    def run(link=True):
        s.diag = ig.Diagnostic()
        result = ig.publish(s.made, s.post, "@Owner", s.stop, diagnostic=s.diag, say=lambda text, **kw: s.said.append(text.format(**kw)),
                            share=s.share if link else None)
        seen = "\n".join((result, s.diag.text(), repr(s.diag), *s.diag.trail, *s.said))
        assert all(x not in seen for x in (TOKEN, USER, "trycloudflare", "facebook.com", "secret"))
        assert s.opened in ([], ["open", "closed"])
        assert meta.kinds().count("publish") == 0 or result != ig.CANCELLED
        return result
    s.run = run
    return s


def published(s):
    return [data["creation_id"] for _, _, path, data, _ in s.meta.calls if path.endswith("/media_publish")]


# ------------------------------------------------------------ 잘될 때
def test_local_reel_contract(s):
    assert s.run() == ig.SUCCESS
    assert s.stop.waits == [ig.STEP]
    calls, base = s.meta.calls, f"/{ig.VERSION}"
    assert [c[:3] for c in calls] == [
        (ig.GRAPH, "GET", f"{base}/{USER}?fields=id,username"),
        (ig.GRAPH, "GET", f"{base}/{USER}/content_publishing_limit?fields=quota_usage"),
        (ig.GRAPH, "POST", f"{base}/{USER}/media"),
        (ig.UPLOAD, "POST", f"/ig-api-upload/{ig.VERSION}/600"),
        (ig.GRAPH, "GET", f"{base}/600?fields=status_code,status,video_status"),
        (ig.GRAPH, "GET", f"{base}/600?fields=status_code,status,video_status"),
        (ig.GRAPH, "POST", f"{base}/{USER}/media_publish")]
    assert calls[2][3] == {"media_type": "REELS", "upload_type": "resumable", "caption": "제목\n\n두 줄\n내용 #play\n\n#한글 #map #demo"}
    assert calls[3][3] == s.video.read_bytes()
    assert calls[3][4] == {"User-Agent": "ENSO-Reels", "offset": "0", "file_size": "300000", "Content-Length": "300000",
                           "Content-Type": "application/octet-stream"}
    assert published(s) == ["600"] and s.opened == []
    assert s.said[-1] == "게시하는 중…" and "인스타에 올리는 중… 100%" in s.said


# ------------------------------------------------------------ 긴 릴스: 서버가 답을 포기해도 게시한다
def test_reel_still_processing_after_the_servers_timeout_is_published(s):
    s.meta.uploads, s.meta.states = [TIMED_OUT], [[GOING, GOING, GOING, DONE]]
    assert s.run() == ig.SUCCESS and published(s) == ["600"]
    assert s.opened == [] and s.meta.kinds().count("make") == 1
    assert s.diag.trail[0].startswith("MP4 업로드 · HTTP 400 · ProcessingFailedError: Request processing failed: 0 MB, 보내는 데 ")


@pytest.mark.parametrize("dead", [ERROR, {"status_code": "EXPIRED"},
                                  {"status_code": "ERROR", "video_status": {"processing_phase": {"status": "error"}}}])
def test_dead_container_is_replaced_by_a_link(s, dead):
    s.meta.uploads, s.meta.states = [TIMED_OUT], [[dead], [GOING, DONE]]
    assert s.run() == ig.SUCCESS and published(s) == ["601"]
    assert s.opened == ["open", "closed"]
    assert s.meta.calls[5][3] == {"media_type": "REELS", "video_url": LINK, "caption": s.post.caption}


def test_phase_error_while_in_progress_is_waited_for(s):
    """33초 제한에 걸린 뒤의 진짜 답: 단계에는 error, 전체는 IN_PROGRESS. 버리지 않고 기다리면 다 된다."""
    odd = {**GOING, "status": "In Progress: Media is still being processed.",
           "video_status": {"uploading_phase": {"status": "complete"}, "processing_phase": {"status": "error"}}}
    s.meta.uploads, s.meta.states = [TIMED_OUT], [[odd, odd, odd, DONE]]
    assert s.run(link=False) == ig.SUCCESS and published(s) == ["600"] and s.meta.kinds().count("upload") == 1
    assert sum("processing_phase error" in x for x in s.diag.trail) == 1


@pytest.mark.parametrize("second", [{"success": True}, TIMED_OUT, (403, {"debug_info": {"message": "not in the status to upload a video"}})])
def test_slow_container_gets_the_same_video_again(s, second):
    s.meta.uploads, s.meta.states = [TIMED_OUT, second], [[GOING] * 8 + [DONE]]
    assert s.run() == ig.SUCCESS and published(s) == ["600"]
    assert s.meta.kinds().count("upload") == 2 and s.meta.kinds().count("make") == 1 and s.opened == []


def test_first_upload_may_finish_while_the_link_is_open(s):
    s.meta.uploads, s.meta.states = [TIMED_OUT], [[GOING] * 16 + [DONE], [GOING]]
    assert s.run() == ig.SUCCESS and published(s) == ["600"]
    assert s.opened == ["open", "closed"] and s.meta.kinds().count("make") == 2


def test_link_gets_a_second_chance_then_everything_once_more(s):
    s.meta.uploads, s.meta.states = [TIMED_OUT], [[ERROR], [ERROR], [ERROR], [GOING, DONE]]
    assert s.run() == ig.SUCCESS and published(s) == ["603"]
    assert [("video_url" in c[3]) for c in s.meta.calls if c[2].endswith("/media")] == [False, True, True, False]


@pytest.mark.parametrize("way", ["off", "no address"])
def test_without_a_link_it_uploads_again(s, way):
    @contextmanager
    def broken(path, stop):
        raise OSError("임시 주소를 못 받음: https://secret.trycloudflare.com/abc")
        yield
    s.share = broken
    s.meta.uploads, s.meta.states = [TIMED_OUT, {"success": True}], [[ERROR], [DONE]]
    assert s.run(link=way != "off") == ig.SUCCESS
    assert s.meta.kinds().count("upload") == 2 and published(s) == ["601"]
    assert ("임시 주소로 올리기: 임시 주소를 못 받음: …" in s.diag.trail) == (way != "off")


def test_lost_connection_while_telling_the_link(s):
    s.meta.uploads, s.meta.states = [TIMED_OUT], [[ERROR], [], [DONE]]
    s.meta.special[5] = TimeoutError()
    assert s.run() == ig.SUCCESS and published(s) == ["602"]
    assert s.opened == ["open", "closed"] and "임시 주소로 올리기: TimeoutError" in s.diag.trail


def test_gives_up_in_the_end_and_says_why(s):
    s.meta.uploads, s.meta.states = [TIMED_OUT], [[ERROR]] * 4
    assert s.run() == ig.STUCK and published(s) == []
    assert s.diag.text() == "막힌 곳  영상 처리 상태 조회 · HTTP 200 · 2207076\nError: Media upload has failed with error code 2207076"
    assert len(s.diag.trail) == 6               # 업로드 둘, 컨테이너 넷


def test_endless_processing_is_bounded(s):
    s.meta.uploads, s.meta.states = [TIMED_OUT], [[GOING]] * 4
    assert s.run() == ig.STUCK and published(s) == []
    assert sum(s.stop.waits) == 60 + 60 + 600 + 600 + 180 + 180
    assert s.diag.text().startswith("막힌 곳  MP4 업로드 · HTTP 400 · ProcessingFailedError\nRequest processing failed")


def test_lost_connection_while_uploading_asks_the_container(s):
    s.meta.uploads = [BrokenPipeError()]
    s.meta.special[3] = TimeoutError()
    assert s.run() == ig.SUCCESS and published(s) == ["600"]
    assert s.diag.trail[0].startswith("MP4 업로드: TimeoutError: ")


def test_lost_connection_while_looking_is_asked_again(s):
    s.meta.special[4] = ConnectionResetError()
    assert s.run() == ig.SUCCESS and published(s) == ["600"]


def test_video_status_may_be_refused(s):
    s.meta.special[4] = (400, {"error": {"code": 100, "error_subcode": 2207065, "message": "no video_status"}})
    assert s.run() == ig.SUCCESS
    assert s.meta.calls[5][2].endswith("/600?fields=status_code,status")


# ------------------------------------------------------------ 한 번만 게시
@pytest.mark.parametrize("answer", [ConnectionResetError(), {}, (500, {"error": {"message": "x"}}), b"not json", b"x" * 65537, {"error": "x"}],
                         ids=["lost", "empty", "500", "malformed", "oversized", "odd error"])
@pytest.mark.parametrize("went", [True, False])
def test_unclear_publish_answer_is_never_repeated(s, answer, went):
    s.meta.states, s.meta.publishes = [[DONE, GOING, {"status_code": "PUBLISHED"} if went else DONE]], [answer]
    assert s.run() == (ig.SUCCESS if went else ig.UNKNOWN)
    assert published(s) == ["600"] and s.diag.attempted


def test_publish_is_repeated_only_when_meta_says_it_was_too_early(s):
    early = (400, {"error": {"code": 9007, "error_subcode": ig.NOT_READY, "message": "Media ID is not available"}})
    s.meta.publishes = [early, early, {"id": "84"}]
    assert s.run() == ig.SUCCESS and published(s) == ["600"] * 3


def test_container_that_never_gets_ready_to_publish_is_replaced(s):
    early = (400, {"error": {"code": 9007, "error_subcode": ig.NOT_READY, "message": "Media ID is not available"}})
    s.meta.uploads, s.meta.states, s.meta.publishes = [TIMED_OUT], [[DONE], [DONE]], [early] * 6 + [{"id": "84"}]
    assert s.run() == ig.SUCCESS and published(s) == ["600"] * 6 + ["601"]
    s.meta.publishes, s.meta.states = [early], [[DONE]] * 3
    s.meta.calls.clear()
    assert s.run(link=False) == ig.STUCK_LINK and published(s) == ["600"] * 6 + ["601"] * 6 and not s.diag.attempted
    assert s.diag.text() == "막힌 곳  최종 게시 · HTTP 400 · 9007/2207027\nMedia ID is not available"


@pytest.mark.parametrize("went", [True, False])
def test_refused_publish_is_told_unless_it_went_through(s, went):
    s.meta.publishes = [(403, {"error": {"code": 4, "error_subcode": 2207051, "message": "Application request limit reached",
                                         "error_user_msg": "We restrict certain activity to protect our community."}})]
    s.meta.states = [[DONE, GOING, {"status_code": "PUBLISHED"} if went else DONE]]
    assert s.run() == (ig.SUCCESS if went else ig.BLOCKED) and len(published(s)) == 1
    if not went:
        assert s.diag.text() == "막힌 곳  최종 게시 · HTTP 403 · 4/2207051\nWe restrict certain activity to protect our community."
        assert s.diag.trail == ["최종 게시 · HTTP 403 · 4/2207051: We restrict certain activity to protect our community."]


def test_already_published_is_not_sent_again(s):
    s.meta.states = [[DONE]]
    s.meta.publishes = [ConnectionResetError()]
    s.meta.at = lambda n, kind: s.meta.states.__setitem__(0, [{"status_code": "PUBLISHED"}]) if kind == "publish" else None
    assert s.run() == ig.SUCCESS and published(s) == ["600"]


# ------------------------------------------------------------ 못 올리는 때
@pytest.mark.parametrize("index,answer,said", [
    (0, {"id": USER, "username": "someone_else"}, ig.OTHER), (0, {"id": "99", "username": "owner"}, ig.OTHER),
    (0, (401, {"error": {"message": "x"}}), ig.EXPIRED), (0, (400, {"error": {"code": 190, "error_subcode": 463}}), ig.EXPIRED),
    (1, {"data": [{"quota_usage": 100}]}, ig.LIMIT), (1, (429, {}), ig.LIMIT),
    (2, {"id": "../other"}, ig.FAILED), (2, (403, {}), ig.DENIED), (2, (400, {"error": {"code": 10}}), ig.DENIED), (2, (302, {}), ig.FAILED),
    (2, (400, {"error": {"code": 9, "error_subcode": 2207042}}), ig.LIMIT),
    (3, (401, {"debug_info": {"type": "NotAuthorizedError", "message": "x"}}), ig.EXPIRED), (3, (429, {}), ig.LIMIT),
    (3, (400, {"error": {"code": 190, "message": "x"}}), ig.EXPIRED),
    (4, (400, {"error": {"code": 190, "message": "x"}}), ig.EXPIRED),
])
def test_clear_refusals_stop_at_once(s, index, answer, said):
    s.meta.special[index] = answer
    assert s.run() == said
    assert len(s.meta.calls) == index + 1 and s.opened == []


@pytest.mark.parametrize("uri", ["https://rupload.facebook.com.example.org/ig-api-upload/v27.0/600",
                                 "https://rupload.facebook.com/ig-api-upload/v27.0/42", "https://example.org/", 5, None])
def test_upload_goes_only_to_our_own_container(s, uri):
    s.meta.special[2] = {"id": "600", "uri": uri}
    assert s.run() == ig.SUCCESS
    assert s.meta.calls[3][0] == ig.UPLOAD and s.meta.calls[3][2] == f"/ig-api-upload/{ig.VERSION}/600"


def test_unreadable_quota_does_not_stop_it(s):
    s.meta.special[1] = (400, {"error": {"code": 100}})
    assert s.run() == ig.SUCCESS


def test_only_the_two_meta_hosts(s):
    with pytest.raises(OSError):
        ig._ask("example.org", "GET", "/", {})
    assert not s.meta.calls


def test_reason_is_shown_without_secrets(s, capsys):
    s.meta.special[2] = (400, {"error": {"code": 100, "error_subcode": 2207001, "fbtrace_id": "secret", "message": "secret",
                                         "error_user_msg": f"Sorry {USER}: {TOKEN} Authorization: Bearer secretsecretsecret see "
                                                           "https://example.invalid/secret 123456789012 \n try again"}})
    assert s.run() == ig.FAILED
    assert s.diag.text() == ("막힌 곳  업로드 컨테이너 생성 · HTTP 400 · 100/2207001\n"
                             "Sorry …: … Authorization: … see … … try again")
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("info", [None, {}, "secret", ["secret"], 1, {"type": "Other\nsecret", "message": ["secret"]}, {"type": ["secret"]}])
def test_odd_upload_answers_say_nothing_odd(s, info):
    s.meta.uploads, s.meta.states = [(400, {"debug_info": info})], [[ERROR]] * 4
    assert s.run() == ig.STUCK
    assert s.diag.trail[0].startswith("MP4 업로드 · HTTP 400: 0 MB")


@pytest.mark.parametrize("value", [True, "190", 1.5, -100, 12345678901234567, {"id": "42"}, None])
def test_odd_numbers_are_left_out(s, value):
    s.meta.special[2] = (403, {"error": {"code": value, "error_subcode": value}})
    assert s.run() == ig.DENIED
    assert s.diag.code is s.diag.subcode is None and s.diag.text() == "막힌 곳  업로드 컨테이너 생성 · HTTP 403"


@pytest.mark.parametrize("at", ["account", "make", "upload", "look"])
def test_stop_before_publishing(s, at):
    s.meta.at = lambda n, kind: setattr(s.stop, "stopped", s.stop.stopped or kind == at)
    assert s.run() == ig.CANCELLED
    assert s.meta.kinds()[-1] == at and not published(s)


def test_stop_while_the_link_is_open(s):
    s.meta.uploads, s.meta.states = [TIMED_OUT], [[ERROR], [GOING]]
    s.meta.at = lambda n, kind: setattr(s.stop, "stopped", s.meta.kinds().count("look") == 4)
    assert s.run() == ig.CANCELLED and s.opened == ["open", "closed"]


def test_stop_after_sending_still_finds_out(s):
    s.meta.states, s.meta.publishes = [[DONE, {"status_code": "PUBLISHED"}]], [ConnectionResetError()]
    s.meta.at = lambda n, kind: setattr(s.stop, "stopped", kind == "publish" or s.stop.stopped)
    assert s.run() == ig.SUCCESS and published(s) == ["600"]


@pytest.mark.parametrize("change", ["short", "long", "silent", "missing", "empty", "large", "fallback", "caption", "tags"])
def test_invalid_export_makes_no_request(s, change, monkeypatch):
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
        monkeypatch.setattr(ig.os.path, "getsize", lambda _: 300_000_001)
    elif change == "fallback":
        s.made.note = "fallback"
    elif change == "caption":
        s.post = Post("a" * 2201)
    else:
        s.post = Post("#1a #2a #3a", "#4a", "5a 6a")
    assert s.run() != ig.SUCCESS and not s.meta.calls


def test_missing_credentials_and_invalid_id_are_safe(s, monkeypatch):
    for values in (("", ""), (USER, ""), ("42/path", "x"), (USER, "x\r\nheader")):
        monkeypatch.setattr(ig, "_credentials", lambda: values)
        assert s.run() == ig.CREDENTIAL
    monkeypatch.setattr(ig, "_credentials", lambda: 1 / 0)
    assert s.run() == ig.CREDENTIAL
    monkeypatch.setattr(ig, "_credentials", lambda: (USER, "IGsomething"))
    assert s.run() == ig.WRONG_KIND
    assert s.meta.calls == []


def test_caption_limits_include_title_and_body():
    assert not Post("a" * 2200).error()
    assert Post("a" * 2200, "b").error()
    assert not Post("#one", tags="b c d e").error() and Post("#one", tags="b c d e f").error()
    assert Post("#one", tags="b c d e f").hashtags == 6
    assert Post(description="@someone " * 21).error()
    assert not Post(tags="tag " * 30).error()                   # 같은 태그는 한 번만 들어간다


# ------------------------------------------------------------ 토큰 넣기
class Graph:
    """토큰마다 볼 수 있는 것을 적어 둔 가짜 Graph API."""

    def __init__(self, **tokens):
        self.tokens = tokens

    def __call__(self, host, method, path, headers, body=None):
        assert host == ig.GRAPH and method == "GET" and body is None
        token = headers["Authorization"].removeprefix("Bearer ")
        name = path.removeprefix(f"/{ig.VERSION}/")
        for start, answer in self.tokens.get(token, {}).items():
            if name.startswith(start):
                if isinstance(answer, Exception):
                    raise answer
                return answer if isinstance(answer, tuple) else (200, answer)
        return 400, {"error": {"code": 100, "message": "nothing"}}


NOW = 1_800_000_000
USER_TOKEN, PAGE_TOKEN = "EAAuser" + "u" * 40, "EAApage" + "p" * 40
ALL = {"data": [{"permission": p, "status": "granted"} for p in (*ig.NEEDS, "pages_show_list")]}


def pages(*names):
    return {"data": [{"access_token": PAGE_TOKEN, "instagram_business_account": {"id": str(42 + i), "username": n}}
                     for i, n in enumerate(names)] + [{"access_token": "EAAwithout_instagram_account"}]}


def until(**ends):
    """토큰이 끝나는 때. 진짜 Meta 처럼 앱 개발자의 사용자 토큰으로 물어볼 때만 답한다 (페이지 토큰에는 안 적어 둔다)."""
    return {"debug_token?input_token=" + {"user": USER_TOKEN, "page": PAGE_TOKEN}[k]: {"data": {"expires_at": v}} for k, v in ends.items()}


def connect(graph, token=USER_TOKEN, wanted="", old=("", "")):
    return ig.connect(token, wanted, ask=graph, credentials=lambda: old, now=lambda: NOW)


def test_long_user_token_becomes_a_page_token_that_never_ends():
    graph = Graph(**{USER_TOKEN: {"me/accounts": pages("Owner.x"), "me/permissions": ALL, **until(user=NOW + 60 * 86400, page=0)},
                     PAGE_TOKEN: {"42?": {"id": "42"}}})
    link = connect(graph, f"  {USER_TOKEN}\n")
    assert (link.user, link.name, link.token, link.until) == ("42", "owner.x", PAGE_TOKEN, 0)
    assert PAGE_TOKEN not in repr(link)


@pytest.mark.parametrize("page,ends", [({}, {"user": NOW + 60 * 86400, "page": 0}),                     # 페이지 토큰으로는 계정이 안 보임
                                       ({"42?": {"id": "42"}}, {"user": NOW + 3600, "page": 0}),        # 한 시간짜리에서 나온 것
                                       ({"42?": {"id": "42"}}, {"user": NOW + 60 * 86400}),             # 언제 끝나는지 모름
                                       ({"42?": {"id": "42"}}, {"user": NOW + 60 * 86400, "page": NOW + 86400})])
def test_user_token_is_kept_when_the_page_token_is_no_better(page, ends):
    graph, end = Graph(**{USER_TOKEN: {"me/accounts": pages("owner"), "me/permissions": ALL, **until(**ends)}, PAGE_TOKEN: page}), ends["user"]
    link = connect(graph, wanted="@Owner")
    assert (link.token, link.until) == (USER_TOKEN, end)


def test_page_token_and_known_account():
    page = Graph(**{PAGE_TOKEN: {"me?": {"id": "7", "instagram_business_account": {"id": "42", "username": "owner"}}}})
    link = connect(page, PAGE_TOKEN)
    assert (link.user, link.token, link.until) == ("42", PAGE_TOKEN, -1)
    old = Graph(**{USER_TOKEN: {"me/accounts": {"data": []}, "me?": {"id": "1"}, "42?": {"id": "42", "username": "owner"}, "me/permissions": ALL}})
    link = connect(old, old=("42", "x"))
    assert (link.user, link.name, link.until) == ("42", "owner", -1)


@pytest.mark.parametrize("token,wanted,sees,said", [
    ("short", "", {}, ig.WRONG_COPY), ("two words " + "x" * 30, "", {}, ig.WRONG_COPY),
    ("IG" + "x" * 40, "", {}, ig.WRONG_KIND), (USER_TOKEN, "", {}, ig.NO_ACCOUNT),
    (USER_TOKEN, "", {"me/accounts": (400, {"error": {"code": 190}})}, ig.WRONG_COPY),
    (USER_TOKEN, "", {"me/accounts": (400, {"error": {"code": 190, "error_subcode": 463}})}, ig.EXPIRED),
    (USER_TOKEN, "other", {"me/accounts": pages("owner")}, "이 토큰에는 @other 계정이 없어요. 있는 계정: @owner"),
    (USER_TOKEN, "", {"me/accounts": pages("owner", "second")}, "이 토큰에는 @? 계정이 없어요. 있는 계정: @owner, @second"),
    (USER_TOKEN, "", {"me/accounts": pages("owner"), "me/permissions": {"data": [{"permission": "instagram_basic", "status": "granted"}]}},
     "토큰에 권한이 빠졌어요: instagram_content_publish, pages_read_engagement"),
    (USER_TOKEN, "", {"me/accounts": OSError("secret")}, "인터넷 연결을 확인해 주세요."),
])
def test_useless_tokens_say_why(token, wanted, sees, said):
    with pytest.raises(ig.Refused) as e:
        connect(Graph(**{USER_TOKEN: sees}), token, wanted)
    assert e.value.args[0] == said and token not in said


def test_plain_reasons():
    assert ig._plain('{"error": {"message": "inner  text"}}') == "inner text" == ig._plain('{"message": "inner text"}')
    assert ig._plain(None) == ig._plain(5) == "" and len(ig._plain("word " * 90)) == 180
    assert ig._plain("code 2207076 stays, 12345678901 goes") == "code 2207076 stays, … goes"
