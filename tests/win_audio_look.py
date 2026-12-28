"""임시: AudioSes.dll 어디에서 0x8000FFFF 를 돌려주는지 (공개 심볼로)."""
import glob
import os
import re
import subprocess
import sys

DLL = r"C:\Windows\System32\AudioSes.dll"


def notice(title, text):
    text = text[:60000].replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::notice title={title}::{text}", flush=True)


def cdb(exe, *cmds):
    f = os.path.join(os.environ["RUNNER_TEMP"], "c.txt")
    open(f, "w").write("\n".join([*cmds, "q"]))
    r = subprocess.run([exe, "-y", r"srv*C:\sym*https://msdl.microsoft.com/download/symbols", "-z", DLL, "-cf", f],
                       capture_output=True, timeout=300)
    return r.stdout.decode("utf-8", "replace")


def main():
    exe = next(iter(glob.glob(r"C:\Program Files*\Windows Kits\10\Debuggers\x64\cdb.exe")), "")
    notice("cdb", exe or "없음")
    if not exe:
        return
    out = cdb(exe, ".reload /f", "lm m AudioSes", "s -[1]b AudioSes L?200000 ff ff 00 80", "x AudioSes!*MixerClient*")
    addr = re.findall(r"^(0x[0-9a-f`]+)\s*$", out, re.M)
    names = re.findall(r"^[0-9a-f`]+\s+(AudioSes!\S*MixerClient\S*)", out, re.M)
    notice("찾은 것", f"{len(addr)}곳\n" + "\n".join(sorted(set(names)))[:20000] + "\n" + out[:1500])
    if not addr:
        return
    near = cdb(exe, ".reload /f", *(f"ln {a}" for a in addr))
    fns = re.findall(r"^\([0-9a-f`]+\)\s+(AudioSes!.+?)\+0x[0-9a-f]+", near, re.M)
    uniq = list(dict.fromkeys(fns))
    notice("0x8000FFFF 가 있는 함수", "\n".join(f"{fns.count(f)} {f}" for f in uniq))
    want = [f for f in uniq if re.search("Mixer|Loopback|Process", f)]
    text = cdb(exe, ".reload /f", "uf AudioSes!CMixerClient::Initialize", *(f"uf {f}" for f in want[:12]))
    for i in range(0, min(len(text), 420000), 60000):
        notice(f"코드 {i // 60000}", text[i:i + 60000])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
