# 이 저장소에서 일하는 AI 에게

코덱스와 클로드가 같은 파일을 본다 (클로드는 `CLAUDE.md` 가 이 파일을 불러온다). 규칙이 바뀌면 여기를 고친다. '주인'은 이 저장소의 주인, 곧 일을 시키는 사람이다.

## 무엇이 있나

| 폴더 | 무엇 | 자세한 것 |
| --- | --- | --- |
| `enso_multi/` | **ENSO 같이 하기**: 친구와 방 번호로 모여 같은 곡을 동시에 치는 추가 기능. 지금 만들고 있는 것 | `enso_multi/STATUS.md`, `enso_multi/DESIGN.md` |
| `enso_tool/` | ENSO 레벨 도구: osu! 맵과 ENSO 레벨(.ensz)을 오가며 채보를 만드는 윈도우 프로그램 | `README.md` |
| `enso_reels/` | ENSO 릴스: 플레이를 자동으로 녹화해서 세로 영상을 만든다. `main` 에는 없고 PR 1 의 브랜치에 있다 | PR 1 |

ENSO 는 다른 팀이 만든 리듬게임(Godot, 윈도우와 리눅스)이다. 우리는 게임 파일을 고치지 않고 옆에 붙는 것만 만든다.

## 시작하기 전에

1. `git fetch origin` 을 하고 `enso_multi/STATUS.md` 의 첫 표를 본다. 아직 안 합쳐진 PR 에 가장 새 코드가 있을 수 있다. 표에 적힌 방법으로 직접 확인하고, 가장 새 코드가 있는 브랜치에서 시작한다.
2. 같이 하기를 건드리는 일이면 `enso_multi/STATUS.md` 와 `enso_multi/DESIGN.md` 를 끝까지 읽는다. 주인이 이미 정한 것, 남은 일, 빠지기 쉬운 함정이 적혀 있다.
3. 고치기 전에 시험을 한 번 돌려서, 멀쩡한 상태에서 시작하는지 확인한다.

## 시험

```
python tests/run_multi.py              # 같이 하기 전부. 1분이 안 걸린다
python tests/run_multi.py give slow    # 고른 상황만, 기록까지 보여 준다
python -m pytest -q tests              # 레벨 도구까지. 먼저 pip install -r requirements.txt pytest certifi
```

- Python 3.10 이상과 Node 22.19 이상이 필요하다. 윈도우에 없으면 `winget install` 로 `Python.Python.3.13`, `OpenJS.NodeJS.LTS`, `Git.Git` 을 깐다. PR 을 만들려면 `GitHub.cli` 도 깔고, 주인에게 `gh auth login` 을 한 번 해 달라고 한다.
- Godot 과 npm 패키지는 `run_multi.py` 가 처음에 알아서 받는다. `python tests/run_multi.py setup` 은 받기만 하고, 그다음부터는 인터넷 없이 된다.
- 코덱스 웹은 일하는 동안 인터넷이 없으니 위의 `setup` 을 환경의 setup script 에 적어 둔다. 그 스크립트는 고른 브랜치가 아니라 `main` 에서 돌 수 있다. 가장 새 코드가 아직 `main` 에 없으면 앞에 `git fetch https://github.com/SJYKT/enso-level-tool 브랜치 && git checkout FETCH_HEAD &&` 를 붙인다.
- 시험은 이 PC 의 127.0.0.1 에 서버를 켠다. 샌드박스가 막으면 샌드박스 밖에서 실행할 권한을 받아서 돌린다. 시험을 못 돌렸으면 못 돌렸다고 말한다.
- CI(`.github/workflows/build.yml`)가 PR 마다 같은 명령을 리눅스와 윈도우에서 돌리고 설치 파일을 만든다.

## 지킬 것

**주인이 직접 하라고 했을 때만** (한 번 허락받은 것은 한 번만)

- `main` 에 푸시하거나 PR 을 합치기. 합치는 순간 CI 가 누구나 받는 릴리스를 올린다.
- `SJYKT/enso-multi` 에 푸시하기. 그 저장소의 `main` 이 곧 진짜 서버라서, 지금 하고 있는 사람들에게 바로 적용된다.
- force push, 브랜치나 릴리스 지우기.

**하지 않는 것**

- 게임 파일, 게임에서 꺼낸 코드, 레벨 파일(.ensz, .olz 등), 사람 이름, 메일, 토큰을 커밋하기. 이 저장소는 누구나 볼 수 있다.
- 통과시키려고 시험을 지우거나 건너뛰기.

**주인과 말할 때**

- 한국어로, 짧고 쉬운 말로 한다. 무엇이 달라졌고 이제 무엇을 하면 되는지부터 말한다.
- 물어본 것에는 답만 한다. 만들어 달라고 하기 전에는 만들지 않는다.
- 새 기능이나 큰 변경은 계획을 먼저 보여 주고, 좋다고 하면 만든다.
- 직접 확인하지 못한 것은 확인하지 못했다고 말한다.

**코드**

- 옆에 있는 코드처럼 쓴다. 짧게 쓰고, 주석은 한국어로 왜 그런지만 적는다. 안 쓰이는 옵션이나 나중을 위한 코드는 넣지 않는다.

## 브랜치와 PR

- 일마다 새 브랜치를 만든다: 코덱스는 `codex/주제`, 클로드는 `claude/주제`. 가장 새 코드가 있는 브랜치에서 시작하고 PR 도 그 브랜치로 보낸다. 그 브랜치가 `main` 에 합쳐진 뒤에는 `main` 으로 보낸다.
- 커밋 제목은 한국어 한 줄로, 무엇이 달라지는지 쓴다 (`멀티 0.5.1: …`).
- 같이 하기 설치 파일은 매번 윈도우와 리눅스용을 함께 만든다. 주인에게 두 파일과 PR의 Actions 실행 페이지 링크를 준다. 맨 아래 Artifacts의 `ENSO-Multi-win64`와 `ENSO-Multi-linux`다. 리눅스 설치 파일은 `python -m enso_multi.build_linux`로 만든다.

## 끝낼 때 (같이 하기)

1. 버그를 고쳤으면 그 버그를 잡는 시험도 넣고, 고치기 전 코드에서는 실패하는지 본다.
2. `python tests/run_multi.py` 가 모두 통과한다.
3. 게임에 들어가는 것이 바뀌었으면 `enso_multi/__init__.py` 의 `__version__` 과 `enso_multi/bridge/enso_multi.gd` 의 `VERSION` 을 같이 올린다. 서버를 바꿨으면 `enso_multi/server/src/index.js` 의 `VERSION` 도 올린다.
4. 같은 커밋에서 `enso_multi/STATUS.md` 를 고친다. 다음에 일하는 AI 는 이 파일을 보고 이어서 한다. 버전이 안 맞으면 시험이 실패한다.
