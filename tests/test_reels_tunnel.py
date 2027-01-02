"""영상을 잠깐 여는 주소. 진짜 cloudflared 대신 같은 글을 찍는 가짜를 켠다 (진짜는 selftest 가 윈도우에서 켜 본다)."""
import http.client
import os
import sys
import threading
import time

import pytest

from enso_reels import tunnel

FAKE = '''#!{python}
import sys, time
n = open({count!r}, "a+"); n.write("x"); n.flush(); n.seek(0); n = len(n.read())
assert sys.argv[1:4] == ["tunnel", "--no-autoupdate", "--config"] and open(sys.argv[4]).read() == ""
assert sys.argv[5] == "--url" and sys.argv[6].startswith("http://127.0.0.1:")
def say(x): print("2027-01-01T00:00:00Z " + x, file=sys.stderr, flush=True)
say("ERR Configuration file " + sys.argv[4] + " was empty")
say("INF Requesting new quick Tunnel on trycloudflare.com...")
if n <= {silent}: time.sleep(60)
if {broken}:
    say("ERR failed to request quick Tunnel: 429 Too Many Requests")
    sys.exit(1)
say("INF |  https://words-number-%d.trycloudflare.com  |" % n)
time.sleep({late})
say("INF Registered tunnel connection connIndex=0 protocol=quic")
for i in range(3000): say("INF more " + "x" * 200)
time.sleep(60)
'''


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "reel.mp4"
    path.write_bytes(bytes(range(256)) * 4000)
    return str(path)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """가짜 cloudflared 를 놓는다. 몇 번 켰는지는 fake.count 파일의 길이."""
    if sys.platform == "win32":
        pytest.skip("윈도우에서는 진짜로 시험한다")

    def put(broken=False, late=0.0, silent=0):
        exe = tmp_path / "cloudflared"
        exe.write_text(FAKE.format(python=sys.executable, count=str(put.count), broken=broken, late=late, silent=silent))
        exe.chmod(0o755)
        monkeypatch.setenv("ENSO_REELS_CLOUDFLARED", str(exe))
    put.count = tmp_path / "count"
    put.started = []
    real = tunnel.subprocess.Popen

    def popen(args, **kw):
        p = real(args, **kw)
        if args[0] == str(tmp_path / "cloudflared"):        # 앞선 시험이 뒤에서 마저 켜는 것은 빼고
            put.started.append(p)
        return p
    monkeypatch.setattr(tunnel.subprocess, "Popen", popen)
    return put


@pytest.fixture
def stop(monkeypatch):
    """쉬는 시간이 짧은 Event."""
    event = threading.Event()
    monkeypatch.setattr(event, "wait", lambda s: time.sleep(0.05))
    return event


def get(port, path, **headers):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(headers.pop("method", "GET"), path, headers=headers)
    r = conn.getresponse()
    out = r.status, dict(r.getheaders()), r.read()
    conn.close()
    return out


def test_server_gives_only_the_video(video):
    data = open(video, "rb").read()
    s = tunnel._Server(video)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    port = s.server_address[1]
    try:
        assert s.server_address[0] == "127.0.0.1" and len(s.where) == len("//reel.mp4") + 32
        status, head, body = get(port, s.where)
        assert status == 200 and body == data
        assert head == {"Content-Type": "video/mp4", "Content-Length": str(len(data)), "Accept-Ranges": "bytes", "Cache-Control": "no-store"}
        status, head, body = get(port, s.where, method="HEAD")
        assert status == 200 and head["Content-Length"] == str(len(data)) and body == b""
        for span, a, b in (("0-", 0, len(data)), ("0-63", 0, 64), ("700000-", 700_000, len(data)), ("5-9999999", 5, len(data)),
                           ("-10", len(data) - 10, len(data))):
            status, head, body = get(port, s.where, Range="bytes=" + span)
            assert status == 206 and body == data[a:b] and head["Content-Range"] == f"bytes {a}-{b - 1}/{len(data)}", span
        assert get(port, s.where, Range="bytes=9999999-")[0] == 416
        assert get(port, s.where, Range="bytes=-")[0] == get(port, s.where, Range="lines=1-2")[0] == 200
        for path in ("/", "/reel.mp4", s.where + "?a", s.where.upper(), "/../reel.mp4"):
            assert get(port, path)[::2] == (404, b""), path
        assert get(port, s.where, method="POST")[0] == 501
    finally:
        s.shutdown()
        s.server_close()


def through(monkeypatch, opens=lambda host: True):
    """밖에서 받아 보는 것 대신 이 PC 의 통로에서 바로 받는다."""
    asked = []

    def fetch(host, ip, where):
        asked.append(host)
        return get(through.port, where, Range="bytes=0-63")[2] if opens(host) else b""
    real = tunnel._Server.__init__

    def init(self, path):
        real(self, path)
        through.port = self.server_address[1]
    monkeypatch.setattr(tunnel._Server, "__init__", init)
    monkeypatch.setattr(tunnel, "_address", lambda host: "192.0.2.1")
    monkeypatch.setattr(tunnel, "_fetch", fetch)
    return asked


def test_share_opens_and_closes_everything(video, fake, monkeypatch):
    fake(late=0.2)
    asked = through(monkeypatch)
    with tunnel.share(video, threading.Event()) as url:
        assert url.startswith("https://words-number-1.trycloudflare.com/") and url.endswith("/reel.mp4")
        assert get(through.port, url.split(".com")[1])[0] == 200 and fake.started[0].poll() is None
        folder = fake.started[0].args[4]
        assert os.path.isfile(folder)
    assert asked == ["words-number-1.trycloudflare.com"]
    assert fake.started[0].poll() is not None and not os.path.exists(os.path.dirname(folder))
    with pytest.raises(OSError):
        get(through.port, "/")


def test_address_that_never_opens_is_replaced_once(video, fake, monkeypatch, stop):
    fake()
    monkeypatch.setattr(tunnel, "OPEN", 0.3)
    through(monkeypatch, lambda host: "number-2" in host)
    with tunnel.share(video, stop) as url:
        assert "words-number-2" in url
        assert [p.poll() is None for p in fake.started] == [False, True]
    assert all(p.poll() is not None for p in fake.started)


def test_it_asks_again_when_no_address_comes(video, fake, monkeypatch, stop):
    fake(silent=2)
    monkeypatch.setattr(tunnel, "START", 1)
    through(monkeypatch)
    with tunnel.share(video, stop) as url:
        assert "words-number-3" in url and [p.poll() is None for p in fake.started] == [False, False, True]
    fake.count.unlink()
    fake(silent=3)
    with pytest.raises(OSError, match="못 받음: INF Requesting new quick Tunnel"), tunnel.share(video, stop):
        pass
    assert len(fake.started) == 6 and all(p.poll() is not None for p in fake.started)


def test_it_says_why_there_is_no_address(video, fake, monkeypatch, stop):
    monkeypatch.setenv("ENSO_REELS_CLOUDFLARED", video + ".none")
    monkeypatch.setattr(tunnel.paths, "data_file", lambda *a: video + ".none")
    with pytest.raises(OSError, match="cloudflared 가 들어 있지 않음"), tunnel.share(video, stop):
        pass
    fake(broken=True)
    with pytest.raises(OSError, match="임시 주소를 못 받음: failed to request quick Tunnel: 429"), tunnel.share(video, stop):
        pass
    assert len(fake.started) == 3


def test_stop_while_waiting_for_the_address(video, fake, monkeypatch):
    fake(late=30)
    through(monkeypatch)
    stop, began = threading.Event(), time.monotonic()
    threading.Timer(0.5, stop.set).start()
    with pytest.raises(OSError), tunnel.share(video, stop):
        pass
    assert time.monotonic() - began < 5 and fake.started[0].poll() is not None
