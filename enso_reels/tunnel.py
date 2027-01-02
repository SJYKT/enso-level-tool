"""영상 하나를 잠깐만 공개 주소로 연다. Instagram 이 그 주소에서 직접 받아 간다.

cloudflared(github.com/cloudflare/cloudflared, Apache-2.0)의 quick tunnel: 계정 없이 https://아무글자.trycloudflare.com 을 이 PC 의
통로 하나에 이어 준다. 이 PC 쪽은 밖에서 바로 못 들어오는 127.0.0.1 에서 짐작할 수 없는 주소 하나로 그 영상만 내주고, 다 쓰면 둘 다 닫는다."""
from __future__ import annotations

import http.client
import json
import os
import queue
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import child, paths

START, OPEN = 45, 60            # 주소를 받을 때까지, 밖에서 열릴 때까지 기다리는 시간(초)
ADDRESS = re.compile(r"https://([a-z0-9-]+\.trycloudflare\.com)")


def source() -> str:
    """같이 들어 있는 cloudflared. 없으면 빈 글자."""
    path = os.environ.get("ENSO_REELS_CLOUDFLARED") or paths.data_file("bin", "cloudflared.exe")
    return path if os.path.isfile(path) else ""


class _Give(BaseHTTPRequestHandler):
    """영상 하나만. Instagram 은 파일을 조각(Range)으로도 받아 간다."""
    protocol_version = "HTTP/1.1"
    timeout = 60

    def do_GET(self) -> None:  # noqa: N802
        self._give(True)

    def do_HEAD(self) -> None:  # noqa: N802
        self._give(False)

    def _give(self, body: bool) -> None:
        s = self.server
        if self.path != s.where:
            self._head(404, 0)
            return
        size = os.path.getsize(s.video)
        a, b, part = 0, size - 1, re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
        if part and any(part.groups()):
            if part[1]:
                a, b = int(part[1]), min(int(part[2]), b) if part[2] else b
            else:
                a = max(0, size - int(part[2]))
            if a > b:
                self._head(416, 0, f"bytes */{size}")
                return
            self._head(206, b - a + 1, f"bytes {a}-{b}/{size}")
        else:
            self._head(200, size)
        if body:
            with open(s.video, "rb") as f:
                f.seek(a)
                left = b - a + 1
                while left and (chunk := f.read(min(left, 256 * 1024))):
                    self.wfile.write(chunk)
                    left -= len(chunk)

    def _head(self, status: int, length: int, span: str = "") -> None:
        self.send_response_only(status)
        for name, value in (("Content-Type", "video/mp4"), ("Content-Length", str(length)), ("Accept-Ranges", "bytes"),
                            ("Cache-Control", "no-store"), ("Content-Range", span)):
            if value:
                self.send_header(name, value)
        self.end_headers()

    def log_message(self, *_a) -> None:
        pass


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, video: str):
        super().__init__(("127.0.0.1", 0), _Give)
        self.video, self.where = video, f"/{secrets.token_hex(16)}/reel.mp4"

    def handle_error(self, *_a) -> None:        # 받다가 끊은 것
        pass


@contextmanager
def share(video: str, stop: threading.Event):
    """with share(영상, stop) as 주소: 그동안만 밖에서 받을 수 있다. 못 열면 OSError."""
    exe = source()
    if not exe:
        raise OSError("cloudflared 가 들어 있지 않음")
    server = _Server(video)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()
    tmp = tempfile.mkdtemp(prefix="enso_reels_link_")
    p = None
    try:
        for last in (False, True):              # 가끔 끝내 안 열리는 주소를 받는다: 한 번만 새로 받는다
            p, host = _tunnel(exe, server.server_address[1], tmp, stop)
            if _opens(host, server, stop) or last or stop.is_set():
                break
            _end(p)
        yield f"https://{host}{server.where}"
    finally:
        _end(p)
        server.shutdown()
        server.server_close()
        shutil.rmtree(tmp, ignore_errors=True)


def _end(p: subprocess.Popen | None) -> None:
    if p is not None:
        p.kill()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            pass


def _tunnel(exe: str, port: int, tmp: str, stop: threading.Event) -> tuple[subprocess.Popen, str]:
    """공개 주소를 받는다. 가끔 답이 없어서 (진짜 윈도우에서 아홉 번에 한 번) 세 번까지 켜 본다."""
    left = 2
    while True:
        try:
            return _start(exe, port, tmp, stop)
        except OSError:
            if not left or stop.is_set():
                raise
            left -= 1
            stop.wait(3)


def _start(exe: str, port: int, tmp: str, stop: threading.Event) -> tuple[subprocess.Popen, str]:
    """cloudflared 를 켜고 공개 주소를 받는다."""
    empty = os.path.join(tmp, "none.yml")       # 사용자의 ~/.cloudflared 설정이 있으면 quick tunnel 이 안 된다
    open(empty, "w").close()
    p = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--config", empty, "--url", f"http://127.0.0.1:{port}"],
                         cwd=tmp, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                         creationflags=0x08000000 if sys.platform == "win32" else 0)
    child.tie(p)
    said: queue.Queue = queue.Queue()

    def read():                                 # 끝까지 읽어 준다. 안 읽으면 cloudflared 가 멈춘다
        for raw in p.stderr:
            said.put(raw.decode("utf-8", "replace"))
        said.put(None)
    threading.Thread(target=read, daemon=True).start()
    host, on, trouble, last, end = "", False, "", "", time.monotonic() + START
    while not (host and on):
        try:
            line = said.get(timeout=0.5)
        except queue.Empty:
            line = ""
        if line:
            found = ADDRESS.search(line)
            if found and found[1] != "api.trycloudflare.com":
                host = found[1]
            on = on or "Registered tunnel connection" in line
            last = line.partition(" ")[2].strip()[:200] or last
            if (" ERR " in line or "failed" in line) and "was empty" not in line:
                trouble = line.split(" ERR ")[-1].strip()[:200]
        if line is None or time.monotonic() > end or stop.is_set():
            _end(p)
            raise OSError("임시 주소를 못 받음: " + (trouble or last or "no answer"))
    return p, host


def _opens(host: str, server: _Server, stop: threading.Event) -> bool:
    """밖에서 그 주소로 영상이 받아지는지 기다려 본다."""
    with open(server.video, "rb") as f:
        head = f.read(64)
    end = time.monotonic() + OPEN
    while time.monotonic() < end and not stop.is_set():
        try:
            ip = _address(host)
            if ip and _fetch(host, ip, server.where) == head:
                return True
        except (OSError, http.client.HTTPException, ValueError):
            pass
        stop.wait(2)
    return False


def _address(host: str) -> str:
    """공개 DNS 에 올라온 주소. 이 PC 의 DNS 로 찾아보면 '없음'이 한동안 남아서 따로 물어본다."""
    conn = http.client.HTTPSConnection("cloudflare-dns.com", timeout=10)
    try:
        conn.request("GET", f"/dns-query?name={host}&type=A", headers={"Accept": "application/dns-json"})
        got = json.loads(conn.getresponse().read(65536))
    finally:
        conn.close()
    return next((a["data"] for a in got.get("Answer") or [] if a.get("type") == 1), "")


def _fetch(host: str, ip: str, where: str) -> bytes:
    """밖으로 나갔다가 그 주소로 들어와서 첫 64바이트를 받아 본다."""
    conn = http.client.HTTPSConnection(host, timeout=10)
    try:
        conn.sock = ssl.create_default_context().wrap_socket(socket.create_connection((ip, 443), timeout=10), server_hostname=host)
        conn.request("GET", where, headers={"Range": "bytes=0-63", "User-Agent": "ENSO-Reels"})
        r = conn.getresponse()
        return r.read(64) if r.status == 206 else b""
    finally:
        conn.close()
