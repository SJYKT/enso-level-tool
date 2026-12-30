"""python -m enso_multi.build_linux 로 리눅스에서 sh 하나로 설치할 파일을 만든다."""
import json
from pathlib import Path

import certifi

from . import SERVER, __version__, link


def build(output: Path) -> None:
    template = Path(__file__).with_name("linux.sh.in").read_text(encoding="utf-8")
    text = (template.replace("@VERSION@", __version__)
            .replace("@LINE@", link.LINE)
            .replace("@CONFIG@", json.dumps({"server": SERVER}))
            .replace("@SCRIPT@", Path(link.script_source()).read_text(encoding="utf-8").rstrip())
            .replace("@CERTS@", certifi.contents().rstrip()))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8", newline="\n")
    output.chmod(0o755)


if __name__ == "__main__":
    build(Path("dist/ENSO-Multi-Linux.sh"))
