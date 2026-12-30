"""같이 하기 시험 전부. 필요한 것은 처음에 알아서 받는다 (Python 3.10+, Node 22+ 만 있으면 된다).

python tests/run_multi.py               전부
python tests/run_multi.py give slow     가짜 게임 두 개로 하는 시험 중에서 고른 것만, 기록까지 보여 준다
python tests/run_multi.py setup         받기만 한다. 그다음부터는 인터넷 없이 된다
python tests/run_multi.py live          올라가 있는 진짜 서버로 (저장소의 서버와 버전이 같을 때만)
python tests/run_multi.py friend 123456 진짜 ENSO 로 만든 방에 가짜 친구가 들어가서 같이 친다 (혼자서 확인할 때)

받은 것은 .tools 와 enso_multi/server/node_modules 에 있다. 다른 Godot 을 쓰려면 환경 변수 GODOT 에 적는다."""
import importlib.util
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "enso_multi", "server")
TOOLS = os.path.join(ROOT, ".tools")
WIN = sys.platform == "win32"
GODOT = "4.8-stable"                       # 게임(ENSO 0.7.1)과 같은 버전
os.environ.update(PYTHONUTF8="1", WRANGLER_SEND_METRICS="false", XDG_CONFIG_HOME=os.path.join(TOOLS, "config"))     # 저장소 밖에는 안 쓴다
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)


def tool(name):
    path = shutil.which(name)
    if not path:
        sys.exit(f"{name} 이(가) 없어요. 설치한 뒤 다시 해 주세요.")
    return path


def setup():
    packages = [x for x in ("certifi", "pytest") if not importlib.util.find_spec(x)]
    if packages:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", *packages], check=True)
    lock, done = (os.path.join(SERVER, x) for x in ("package-lock.json", "node_modules/.package-lock.json"))
    if not os.path.isfile(done) or os.path.getmtime(done) < os.path.getmtime(lock):
        subprocess.run([tool("npm"), "ci"], cwd=SERVER, check=True)
    return godot()


def godot():
    if os.environ.get("GODOT"):
        return os.environ["GODOT"]
    if not WIN and sys.platform != "linux":
        sys.exit(f"환경 변수 GODOT 에 Godot {GODOT} 실행 파일을 적어 주세요.")
    name = f"Godot_v{GODOT}_" + ("win64.exe" if WIN else "linux.x86_64")
    exe = os.path.join(TOOLS, name.replace("win64.exe", "win64_console.exe"))
    if not os.path.isfile(exe):
        os.makedirs(TOOLS, exist_ok=True)
        file = os.path.join(TOOLS, "godot.zip")
        subprocess.run([tool("curl"), "-fsSL", "--retry", "3", "-o", file,
                        f"https://github.com/godotengine/godot/releases/download/{GODOT}/{name}.zip"], check=True)
        with zipfile.ZipFile(file) as z:
            z.extractall(TOOLS)
        os.remove(file)
        os.chmod(exe, 0o755)
    return exe


def check_local():
    try:
        with socket.create_server(("127.0.0.1", 0)) as s, socket.create_connection(s.getsockname(), 5):
            pass
    except OSError as e:
        sys.exit(f"127.0.0.1 에 연결할 수 없어서 시험을 못 해요 ({e}). 샌드박스 안이면 밖에서 실행할 권한을 받아서 다시 해 주세요.")


def step(name, cmd, cwd=ROOT, show=False):
    start = time.time()
    p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(f"{'FAIL' if p.returncode else 'ok  '} {name} ({time.time() - start:.0f}초)")
    if p.returncode or show:
        print(p.stdout.decode("utf-8", "replace").rstrip())
    return p.returncode == 0


def pair(exe, *args):
    return [sys.executable, os.path.join(ROOT, "tests", "multi_pair.py"), "--godot", exe, "--gap", "250", *args]


def local_server(run):
    """서버를 내 PC 에 켜 놓고 run(포트) 을 한다."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    folder = tempfile.mkdtemp(prefix="enso_server_")
    with open(os.path.join(folder, "log.txt"), "wb") as log:
        p = subprocess.Popen([tool("node"), "node_modules/wrangler/bin/wrangler.js", "dev", "--ip", "127.0.0.1", "--port", str(port), "--persist-to", folder],
                             cwd=SERVER, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=not WIN)
        try:
            end = time.time() + 60
            while time.time() < end and p.poll() is None:
                with socket.socket() as s:
                    if s.connect_ex(("127.0.0.1", port)) == 0:
                        break
                time.sleep(0.2)
            ok = run(port)
        finally:
            if WIN:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            else:
                os.killpg(p.pid, signal.SIGKILL)
            p.wait()
    if not ok:
        with open(log.name, encoding="utf-8", errors="replace") as f:
            print("-- 서버 기록\n" + f.read()[-4000:])
    shutil.rmtree(folder, ignore_errors=True)
    return ok


def live(exe):
    sys.path.insert(0, ROOT)
    from enso_multi import SERVER as url
    with open(os.path.join(SERVER, "src", "index.js"), encoding="utf-8") as f:
        want = re.search(r'const VERSION = "(.+)"', f.read())[1]
    now = subprocess.run([tool("curl"), "-fsS", url.replace("wss://", "https://") + "/"], check=True, capture_output=True, text=True).stdout.strip()
    print(f"진짜 서버: {now} / 저장소: {want}")
    if f"({want})" not in now:
        print("버전이 달라서 건너뜀")
        return True
    return step("두 게임, 진짜 서버", pair(exe, "--server", url, "-v", "play", "keep", "crash", "give", "ca"), show=True)


def friend(exe, code, version="0.7.1"):
    sys.path.insert(0, ROOT)
    from enso_multi import link
    with tempfile.TemporaryDirectory(prefix="enso_friend_", ignore_cleanup_errors=True) as home:
        os.environ.update(APPDATA=home, XDG_DATA_HOME=home)
        link.write_script(lang="ko")
        with open(os.path.join(link.game_user_dir(), "code.txt"), "w") as f:
            f.write(code)
        return not subprocess.run([exe, "--headless", "--path", os.path.join(ROOT, "tests", "fake_multi"), "--", "friend", "bot", version]).returncode


def main(what):
    exe = setup()
    if what == ["setup"]:
        return True
    if what[:1] == ["friend"]:
        return friend(exe, *what[1:])
    check_local()
    if what == ["live"]:
        return live(exe)
    if what:
        return local_server(lambda port: step("두 게임", pair(exe, "--port", str(port), "-v", *what), show=True))
    return all([step("설치 프로그램", [sys.executable, "-m", "pytest", "-q", "tests/test_multi.py"]),
                step("서버", [tool("npm"), "test"], SERVER),
                local_server(lambda port: step("두 게임", pair(exe, "--port", str(port)), show=True))])


if __name__ == "__main__":
    sys.exit(not main(sys.argv[1:]))
