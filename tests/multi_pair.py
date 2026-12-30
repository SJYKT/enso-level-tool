"""가짜 게임 두 개를 켜서 같이 하기를 처음부터 끝까지 해 본다 (연결 스크립트 + 서버).

python tests/multi_pair.py --godot GODOT [--server wss://…] [시나리오…]
--server 가 없으면 ws://127.0.0.1:8787 (npx wrangler dev) 을 쓰고, 게임과 서버 사이에서 줄을 끊고 느리게 한다.
보통은 run_multi.py 가 서버까지 켜고 이것을 부른다."""
import argparse
import asyncio
import json
import os
import random
import re
import shutil
import struct
import zlib
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from enso_multi import __version__, link  # noqa: E402

ALL = ["play", "keep", "slow", "room", "queue", "solo", "personal", "difficulty", "history", "latency", "crash", "hole", "give", "bot", "alone", "refuse"]
ALL += ["protect", "resume", "audio", "extras", "pack", "lag", "confirm", "preview"]
CHART = "[metadata]\nname = {name}\nsong = {song}\nbg = bg.png\nvideo_bg = video.mp4\n\n[notes]\n[[L_1]]\n{notes}"


class Net:
    """게임 하나의 인터넷. cut N: N초 동안 끊고 안 받아 줌, hole N: N초 동안 아무것도 안 지나감, rate: 초당 바이트, delay: 밀리초"""

    def __init__(self, port):
        self.up, self.rate, self.delay, self.shut, self.hole, self.links = port, 0, 0, 0, 0, set()

    async def open(self):
        self.srv = await asyncio.start_server(self.link, "127.0.0.1", 0)
        return self.srv.sockets[0].getsockname()[1]

    async def link(self, r, w):
        if time.time() < self.shut:
            return w.transport.abort()
        r2, w2 = await asyncio.open_connection("127.0.0.1", self.up)
        self.links |= {w, w2}
        await asyncio.gather(self.pipe(r, w2), self.pipe(r2, w), return_exceptions=True)
        self.links -= {w, w2}

    async def pipe(self, r, w):
        q = asyncio.Queue(64)

        async def out():
            while item := await q.get():
                t, d = item
                await asyncio.sleep(max(0, t + self.delay / 1000 - time.time()))
                while time.time() < self.hole:
                    await asyncio.sleep(0.05)
                w.write(d)
                await w.drain()
                if self.rate:
                    await asyncio.sleep(len(d) / self.rate)
            w.close()
        task = asyncio.create_task(out())
        try:
            while d := await r.read(16384):
                await q.put((time.time(), d))
        except OSError:
            pass
        await q.put(None)
        await task

    def do(self, cmd, n):
        n = float(n)
        if cmd == "cut":
            self.shut = time.time() + n
            for w in self.links:
                w.transport.abort()
        elif cmd == "hole":
            self.hole = time.time() + n
        else:
            setattr(self, cmd, n)


async def news(r, w):
    """새 버전 번호를 주는 곳. GitHub 처럼 다른 주소로 한 번 넘긴다: /go/1.2.3 → /1.2.3"""
    path = (await r.readuntil(b"\r\n\r\n")).split()[1].decode()
    v = path.rsplit("/", 1)[1]
    if path.startswith("/go/"):
        w.write(f"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:{w.get_extra_info('sockname')[1]}/{v}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
    else:
        w.write(f"HTTP/1.1 200 OK\r\nContent-Length: {len(v) + 1}\r\nConnection: close\r\n\r\n{v}\n".encode())
    await w.drain()
    w.close()


def cover_png(rnd):
    # 실제로 읽을 수 있는 약 200 KB 표지를 만든다.
    def chunk(key, data):
        return struct.pack(">I", len(data)) + key + data + struct.pack(">I", zlib.crc32(key + data))

    raw = b"".join(b"\0" + rnd.randbytes(256 * 3) for _ in range(260))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 256, 260, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 0)) + chunk(b"IEND", b""))


def make_level(folder, seed, notes=40, song=3_000_000, video=6_000_000):
    rnd = random.Random(seed)
    os.makedirs(folder + "/media", exist_ok=True)
    beats = "".join(f"@ {1000 + i * 100} 0.5 0.5\n" for i in range(notes))
    for name, music in (("hard", "media/song.ogg"), ("easy", "media\\song.ogg"), ("fast", "fast.ogg")):
        with open(f"{folder}/{name}.enso", "w", encoding="utf-8", newline="\n") as f:
            f.write(CHART.format(name=f"곡 {seed} {name}", song=music, notes=beats))
    with open(f"{folder}/bg.png", "wb") as f:
        f.write(cover_png(rnd))
    for name, size in (("media/song.ogg", song), ("video.mp4", video), ("fast.ogg", 1000)):
        with open(f"{folder}/{name}", "wb") as f:
            f.write(rnd.randbytes(size))


class Pair:
    def __init__(self, a, what):
        self.a, self.what, self.log, self.starts, self.ranks, self.code = a, what, [], {}, {}, None
        self.dir = tempfile.mkdtemp(prefix=f"enso_{what}_")

    async def game(self, who):
        home = os.path.join(self.dir, who)
        base = "Godot" if sys.platform == "win32" else "godot"
        user = os.path.join(home, base, "app_userdata", "ENSO")
        env = dict(os.environ, APPDATA=home, XDG_DATA_HOME=home)
        net = None
        server = self.a.server
        if not os.path.exists(user):
            os.makedirs(user)
            shutil.copy(os.path.join(ROOT, "enso_multi", "bridge", "enso_multi.gd"), user)
            link.write_ca(user)
            if self.what == "ca":           # 우리 서버와 상관없는 인증서 하나만 든 목록
                with open(os.path.join(user, link.CA), encoding="utf-8") as f, open(user + "/bad_ca.pem", "w") as g:
                    g.write(f.read().split("Amazon Root CA 1", 1)[1].split("-----END", 1)[0].split("-----BEGIN", 1)[1].join(["-----BEGIN", "-----END CERTIFICATE-----\n"]))
            if not server:
                net = Net(self.a.port)
                server = f"ws://127.0.0.1:{await net.open()}"
                for cmd in self.a.net:
                    net.do(*cmd.split())
            with open(user + "/enso_multi.json", "w", encoding="utf-8") as f:
                json.dump({"server": server, "name": who, "lang": "ko",
                           "news": f"http://127.0.0.1:{self.a.news}/go/{'99.10.0' if who == 'host' else __version__}"}, f)
            small = dict(song=1_500_000, video=8_000_000) if self.what == "slow" else dict(video=self.a.video)
            if who == "host":
                make_level(user + "/levels/One", 1, **small)
                if self.what == "extras":
                    with open(user + "/levels/One/easy.enso", "a", encoding="utf-8") as f:
                        f.write(" " * 400000)
                if self.what == "resume":
                    make_level(user + "/levels/Two", 2, song=10000, video=self.a.video)
                if self.what == "pack":
                    for i in range(48):
                        with open(user + f"/levels/One/Extra{i:02}.enso", "w", encoding="utf-8") as f:
                            f.write(CHART.format(name=f"Extra{i:02}", song="media/song.ogg", notes=f"@ {10000+i} 0.5 0.5\n"))
                if self.what in ("difficulty", "lag", "confirm"):
                    folder = user + "/levels/One"
                    for diff, start, last in (("hard", 14500, 32500), ("easy", 12000, 30000)):
                        beats = "".join(f"@ {t} 0.5 0.5\n" for t in (start, 15000, 16000, last, 33000))
                        song = "./media/song.mp3" if diff == "hard" else "media\\song.mp3"
                        chart = CHART.format(name=diff, song=song, notes=beats)
                        if diff == "easy":
                            chart = chart.replace("bg.png", "easy.png").replace("video.mp4", "easy.mp4")
                        with open(f"{folder}/{diff}.enso", "w", encoding="utf-8") as f:
                            f.write(chart)
                    shutil.copy(folder + "/bg.png", folder + "/easy.png")
                    shutil.copy(folder + "/media/song.ogg", folder + "/media/song.mp3")
                    shutil.copy(folder + "/media/song.mp3", folder + "/copy.mp3")
                    with open(folder + "/copy.enso", "w", encoding="utf-8") as f:
                        f.write(CHART.format(name="copy", song="copy.mp3", notes=beats))
            elif self.what == "protect":
                os.makedirs(user + "/levels/One")
                with open(user + "/levels/One/video.mp4", "wb") as f:
                    f.write(b"local video")
            elif self.what in ("audio", "extras"):
                make_level(user + "/levels/One", 1, **small)
                if self.what == "audio":
                    with open(user + "/levels/One/media/song.ogg", "r+b") as f:
                        f.write(b"test audio")
                else:
                    os.remove(user + "/levels/One/easy.enso")
            elif self.what == "queue":
                make_level(user + "/levels/Two", 2, **small)
            elif self.what in ("keep", "crash", "hole", "alone", "solo"):
                make_level(user + "/levels/One", 1, notes=39 if self.what == "keep" else 40, **small)
        while True:
            again = False
            p = await asyncio.create_subprocess_exec(
                self.a.godot, "--headless", "--path", os.path.join(ROOT, "tests", "fake_multi"), "--", who, self.what,
                *(["direct"] if self.a.server else []), env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
            self.ps = getattr(self, "ps", []) + [p]
            async for raw in p.stdout:
                s = raw.decode("utf-8", "replace").rstrip()
                self.log.append(f"{time.time() - self.t0:6.2f} {who:6} {s}")
                k = s.split(" ", 1)
                if k[0] == "CODE":
                    self.code = k[1]
                    self.friend_dir = self.friend_dir or await self.wait_friend()
                    with open(self.friend_dir + "/code.txt.tmp", "w") as f:
                        f.write(k[1])
                    os.replace(self.friend_dir + "/code.txt.tmp", self.friend_dir + "/code.txt")
                elif k[0] == "NET" and net:
                    net.do(*k[1].split())
                elif k[0] == "START":
                    self.starts.setdefault(who, []).append(float(k[1]))
                elif k[0] == "RANK":
                    self.ranks[who] = k[1]
                elif k[0] == "RESTART":
                    again = True
                elif k[0] == "DONE":
                    self.done.add(who)
                elif "SCRIPT ERROR" in s or "Parse Error" in s or k[0] == "FAIL":
                    self.bad.append(s)
                    if k[0] == "FAIL" or "Parse Error" in s:
                        for q in self.ps:
                            if q.returncode is None:
                                q.kill()
            await p.wait()
            if not again:
                return

    async def wait_friend(self):
        base = "Godot" if sys.platform == "win32" else "godot"
        d = os.path.join(self.dir, "friend", base, "app_userdata", "ENSO")
        while not os.path.exists(d):
            await asyncio.sleep(0.05)
        return d

    async def run(self):
        self.t0, self.bad, self.done, self.friend_dir = time.time(), [], set(), None
        try:
            await asyncio.wait_for(asyncio.gather(self.game("host"), self.game("friend")), self.a.limit)
        except asyncio.TimeoutError:
            self.bad.append("너무 오래 걸림")
            for q in self.ps:
                if q.returncode is None:
                    q.kill()
        if self.done != {"host", "friend"}:
            self.bad.append(f"끝까지 못 감: {self.done}")
        if len(set(self.ranks.values())) > 1:
            self.bad.append(f"순위가 다름: {self.ranks}")
        gaps = [round(abs(x - y) * 1000) for x, y in zip(self.starts.get("host", []), self.starts.get("friend", []))]
        if self.what in ("play", "slow") and (not gaps or max(gaps) > self.a.gap):
            self.bad.append(f"시작 차이가 큼: {gaps} ms")
        print(f"{'FAIL' if self.bad else 'ok  '} {self.what}: {time.time() - self.t0:.1f}초, 시작 차이 {gaps} ms, 순위 {next(iter(self.ranks.values()), None)}", flush=True)
        if self.bad or self.a.verbose:
            print("\n".join(["   " + x for x in self.log + ["!! " + b for b in self.bad]]), flush=True)
            for who in ("host", "friend"):
                for p in (("Godot" if sys.platform == "win32" else "godot"),):
                    f = os.path.join(self.dir, who, p, "app_userdata", "ENSO", "enso_multi.log")
                    if os.path.exists(f):
                        print(f"   -- {who} log\n" + open(f, encoding="utf-8").read(), flush=True)
        shutil.rmtree(self.dir, ignore_errors=True)
        return not self.bad


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--godot", required=True)
    p.add_argument("--server", default="")
    p.add_argument("--port", type=int, default=8787)
    p.add_argument("--gap", type=int, default=120, help="두 게임의 시작 시각 차이 허용(ms)")
    p.add_argument("--limit", type=float, default=100)
    p.add_argument("--net", action="append", default=[], help="처음부터 이런 인터넷으로 (예: 'delay 100')")
    p.add_argument("--video", type=int, default=6_000_000)
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("what", nargs="*", default=ALL)
    a = p.parse_args()
    srv = await asyncio.start_server(news, "127.0.0.1", 0)
    a.news = srv.sockets[0].getsockname()[1]
    ok = await asyncio.gather(*(Pair(a, w).run() for w in a.what))
    sys.exit(not all(ok))


asyncio.run(main())
