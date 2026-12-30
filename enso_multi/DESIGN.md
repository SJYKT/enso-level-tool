# 같이 하기: 어떻게 돌아가나

## 세 부분

| 파일 | 하는 일 |
| --- | --- |
| `bridge/enso_multi.gd` | 게임 안에서 도는 스크립트 하나. 화면, 연결, 레벨 주고받기, 동시에 시작하기, 점수 보여 주기 |
| `server/src/index.js` | 중계 서버 (Cloudflare Worker + Durable Object). 방 하나가 `Room` 하나. 판정은 모르고 방 상태와 메시지만 전한다 |
| `link.py`, `app.py` | 윈도우 설치 프로그램. 게임 폴더의 `override.cfg` 에 `EnsoMulti="*user://enso_multi.gd"` 한 줄을 넣고, 스크립트와 설정을 사용자 폴더에 둔다 |
| `build_linux.py`, `linux.sh.in` | `python -m enso_multi.build_linux`로 같은 스크립트와 인증서를 담은 `dist/ENSO-Multi-Linux.sh`를 만든다. 리눅스에서 설치할 때 Python은 필요 없다 |

리눅스는 게임을 끄고 압축을 푼 `enso.0.7.1.x86_64` 옆에 설치 파일을 둔다. 그 폴더에서 `sh ENSO-Multi-Linux.sh`를 실행한다. 다시 실행해도 기존 설정과 전적을 남긴다. `--remove`는 자동 실행만 끈다. 사용자 폴더는 `~/.local/share/godot/app_userdata/ENSO`다. `XDG_DATA_HOME`이 지정돼 있으면 `~/.local/share` 대신 그 경로를 쓴다.

사용자 폴더는 윈도우에서 `%APPDATA%\Godot\app_userdata\ENSO` 이다. `levels/` (게임의 레벨), `enso_multi.gd`, `enso_multi.json` (이름, 언어, 하던 방, 받아서 넣은 파일), `enso_multi_ca.pem` (인증서 목록), `enso_multi_tmp/` (받다 만 조각), `enso_multi.log` (연결과 경기 기록)가 있다.

## 한 판의 흐름

1. '새 방 만들기'를 누르면 서버가 번호를 정하고 `hi` 를 보낸다. 친구는 그 번호로 들어온다. 사람 목록(`players`)의 맨 앞이 방장이다.
2. 방을 만들기 전에 첫 곡을 고르거나 대기실에서 방장이 '곡 고르기'와 '선택한 곡으로'를 누르면 `pick`: 채보 파일의 sha256, 크기, 제목 등. 모두의 준비가 풀린다.
3. 각자 `user://levels` 와 `res://levels` 에서 내용이 똑같은 채보를 찾아 `ready` 의 `have` 로 알린다. 없으면 가진 사람에게 받는다.
4. 모두 준비하면 방장의 `start` 를 서버가 받아 `load` 를 보낸다. 각자 게임 장면으로 넘어가 `Intro` 애니메이션을 멈춰 두고, 곡까지 실리면 `loaded` 를 보낸다.
5. 다 모이면 서버가 `go` 로 1.5초 뒤의 서버 시각을 알린다. 각자 `ping` 으로 맞춰 둔 시계로 그 순간에 애니메이션을 다시 튼다. 두 게임의 차이는 보통 0~30ms 이다.
6. 치는 동안 `score` 를 1초에 다섯 번까지 보낸다. 끝나면 `done`, 그만두면 `done` 에 `quit`.
7. 모두 끝나면 `over` 로 순위가 오고 방은 대기실로 돌아간다. 첫 사람이 끝난 뒤 30초까지만 기다리고, 늦게 온 결과는 나중에 끼워 넣어 다시 보낸다.

기다리는 시간들은 `index.js` 와 `enso_multi.gd` 의 맨 위에 모여 있고 무엇인지 적혀 있다.

## 전용 화면과 대기열

- '같이 하기'를 열면 원래 곡 목록의 처리 모드를 기억하고 잠시 멈춘다. 화면을 닫거나 곡을 고를 때 돌려놓는다. 목록을 쓰는 중에는 왼쪽에 확인 창을 둔다.
- 곡 선택 요청을 보낸 뒤 서버의 `room`에 같은 해시가 오면 실제 채보 경로와 표지를 바꾸고 선택한 항목을 뺀다. 표지는 채보의 `bg`에서 읽는다. 목록의 이전 미리보기가 남아 있어도 그 이미지를 가져오지 않는다.
- 방장이 `files`에 `room_name`, `lineup`, `totals`, `shared`, `rotation`, `turns`, `serial`, `vision`을 실어 보낸다. 서버가 붙인 `from`이 방장일 때만 반영한다. 바뀔 때, 입장·재연결·방장 교체 때 공유한다. 길이가 4096자를 넘지 않게 긴 제목과 부가 정보는 줄인다. PC 안의 경로는 보내지 않는다.
- 참가자는 `queue_op`로 추가·교체·삭제를 부탁한다. 방장이 신청 허용 여부, 8곡 제한, 신청자와 고유 번호를 확인한다. 교체는 본인만, 삭제는 신청자와 방장만 된다. 추가를 꺼도 이미 넣은 곡은 관리할 수 있다. 교대 순서는 추가 번호 순으로 사람마다 한 곡씩 뽑고, 고른 사람을 뒤로 보낸다.
- 방장에게 없는 곡도 신청자가 접속해 있으면 고를 수 있다. 방장은 `pick` 직후 `ready`의 `have`를 바로잡고 신청자에게 먼저 `ask`를 보낸다. 이미 나간 사람의 곡은 방장에게도 없으면 건너뛴다.
- 경기를 시작할 때 `_advance`를 켜고 같은 판이 대기 상태로 돌아오면 한 번만 다음 곡을 선택한다. 결과를 보는 동안에도 전송할 수 있다. 다음 곡이 있으면 결과 표시 후 8초 뒤에 대기실로 돌아간다. ‘계속 보기’로 자동 복귀를 멈춘다. 자동 시작은 하지 않는다.
- 채팅은 `files`의 `chat`으로 보내며, 참가자 이름은 방 정보에서 읽는다. 최근 60줄을 화면에만 두고 방을 나가면 지운다. 언어를 바꿀 때 채팅 노드를 새 화면으로 옮기고 입력 중인 글도 복원한다.
- Enter로 보낸 뒤에도 입력을 유지한다. 게임의 화면 키보드가 처리를 마친 뒤 다른 칸을 선택하지 않았다면 채팅 입력을 다시 시작한다. Esc로 끝낸다.
- 받는 쪽은 곡 조각을 최소 4개 분량까지 겹쳐 부탁한다. 하나씩 요청하면 매번 왕복 시간이 든다. 영상은 준비할 수 있게 된 뒤에 부탁하고, 시작 신호가 늦어지지 않게 최근 속도를 보고 앞서 부탁할 양을 줄인다. 이어 받을 때 속도를 새로 잰다.

## 플레이 모드

- 방장만 변경할 수 있다. 적용 전에는 미리보기만 바뀐다. 배속은 0.50~2.00배 사이에서 0.05배씩 바꾼다. 끄면 1배, 다시 켜면 마지막 배속이며 처음은 1.5배다.
- 적용하면 `pick`으로 준비를 해제하고 `vision`으로 시야 모드를 알린다. 기본 외의 모드에서는 모두가 같은 모드를 `mode_ok`로 확인해야 시작할 수 있다. 옛 버전과는 기본 모드를 쓴다.
- 플레이 중 `note_column`의 노트와 도형에만 같은 셰이더를 적용한다. `beat_receptor` 위치와 너비를 화면 좌표로 바꾼다. 여운은 판정선까지 마지막 3분의 1에서 사라지고, 바늘눈은 판정 원까지 남은 구간이 40%일 때부터 보인다. 배속이 높으면 최대 65%까지 넓힌다. 틈새는 가운데 구간만 보인다. Timing Blind는 `beat_column`만 투명하게 해 아래의 `shape_column`과 왼쪽 판정 원을 남긴다. 판정과 점수 계산은 게임에 맡긴다. 각 판의 전적에 시야 모드와 배속을 기록한다.

## 스킨과 방별 전적

- 실행 중인 ENSO에서 로고와 태블릿 배경을 읽는다. SkinManager의 글꼴에 한글 대체 글꼴을 더하고 버튼과 입력칸 스타일은 복제한다. 게임 파일이나 그림은 설치 파일에 넣지 않는다.
- 방에 새로 들어갈 때마다 PC에서 저장 번호를 만든다. 서버가 같은 자리로 돌려준 경우에만 이전 번호를 쓴다. 방 번호나 참가자 이름이 같아도 서로 다른 기록이다.
- 경기 시작 때 곡 정보와 배속, 참가자 번호를 기억한다. 서버에서 순위가 오면 `user://enso_multi_history`에 방마다 JSON 한 개를 저장한다. 방 정보와 결과만 저장하고 채팅, 방 열쇠, PC 경로는 넣지 않는다.
- 판 번호가 같은 순위는 덮어쓰고, 먼저 도착하거나 늦게 도착한 판정과 DP는 판 번호와 참가자 번호로 맞춘다. 예전 버전에서 보내지 않은 상세 기록은 ‘-’로 둔다.
- 완료한 참가자만 서버 순서로 집계한다. FC는 미스 없이 최대 콤보가 전체 판정 수와 같을 때다. 95% 이상은 S, 100%는 SS로 따로 센다. 늦게 온 사람에게 방장이 `lineup`과 함께 현재 참가자들의 누적 횟수만 보낸다. 전적 화면에는 본인이 참여한 판만 나온다.

## 메시지 (JSON, `t` 가 이름)

게임 → 서버

| t | 칸 | 뜻 |
| --- | --- | --- |
| `ping` | c | 5초마다. 답은 `pong`. 시계를 맞추고 살아 있다는 표시도 된다 |
| `pick` | chart, speed | 방장만. chart: hash, size, title, artist, diff, mapper, stars, notes |
| `ready` | on, have, hash | hash 가 지금 곡과 다르면 늦게 온 말이라 무시한다 |
| `host` | to | 방장 넘기기. 끊긴 사람에게는 못 넘긴다 |
| `start` | | 방장만. 나머지가 모두 준비했고 끊긴 사람이 없을 때만 |
| `loaded` | run | 로딩이 끝났다. run 은 몇 번째 판인지 |
| `score` | run, s, c, a | 점수, 콤보, 정확도 |
| `done` | run, s, c, a 또는 run, quit | 끝까지 쳤다 / 그만뒀다 |
| `ask` | hash, 그다음 to, f, o, n | 레벨의 파일 목록을 달라, f 번째 파일의 o 부터 n 바이트를 달라 |
| `files` | to, … | 서버가 읽지 않고 `to` 에게 그대로 넘긴다. 방 이름과 대기열, 채팅, 레벨의 파일 목록, 결과의 판정 수(`n`)와 DP(`dp`), 그것을 다시 달라는 말(`want`)이 이 길로 간다 |
| `get` | p | 레벨을 몇 % 받았는지 |
| `leave` | | 나가기. 지금 스크립트는 이것 대신 연결을 닫는다 |

서버 → 게임

| t | 칸 | 뜻 |
| --- | --- | --- |
| `hi` | id, code, key, back | 들어왔다. 끊긴 뒤 같은 key 로 오면 같은 자리로 돌아간다 (back) |
| `room` | phase, run, host, chart, speed, players | 방 상태 전부. 바뀔 때마다 모두에게. phase: lobby, loading, playing. players: id, name, ready, have, state, off, get |
| `load`, `go` | run, at | 로딩 시작, 이 시각에 시작 |
| `score` | id, s, c, a, state | 다른 사람의 점수 |
| `over` | run, rank | 순위. state: done, quit, late(아직 치는 중), left(끊김). 게임을 끄고 나간 사람은 left 에 `gone: true` |
| `left` | id, name | 방에서 나갔다 |
| `get` | id, p | 그 사람이 레벨을 몇 % 받았는지 |
| `pong` | c, now | `ping` 의 답 |
| `bye` | why | 못 들어간다: no_room, full, version, busy, game:0.7.1(방의 게임 버전). 연결을 닫을 때(4000)의 이유에도 똑같이 적는다 |

`ask` 와 `files` 는 서버가 보낸 사람 번호(`from`)를 붙여 상대에게 넘긴다. 레벨 조각은 JSON 이 아니라 바이트로 보낸다: 받을 사람, 몇 번째 파일, 위치, 해시 앞 8자리 (각각 4바이트), 그 뒤에 내용 (128KB 까지). 서버는 맨 앞 4바이트만 보고 넘긴다.

**옛 버전과 같이 되게 하기.** 친구마다 버전이 다를 수 있고 서버는 하나다. `PROTOCOL` 은 1 그대로 두고, 새 기능은 새 메시지나 새 칸으로 넣는다. 서버도 게임도 모르는 메시지와 칸은 그냥 넘어간다. 두 사람만 알면 되는 것은 `_tell()` 로 `files` 에 실으면 서버를 안 바꿔도 된다.

## 게임에서 쓰는 이름 (ENSO 0.7.1)

| 어디 | 무엇 |
| --- | --- |
| `res://scenes/menus/level_selector.tscn` | `Level List` 의 `get_selected_chart_path()`, 장면의 `_on_level_item_hovered(path, true)` |
| `res://scenes/gameplay/game.tscn` | `%accuracy_manager`: `avg_accuracy`, `combo`, `max_combo`, `bonus_score`, `counts`. `%beat_receptor`: `_pool`, `_cursor` 와 노트의 `is_judged()`, `hit_time`. `%animator`: `Intro`. `PauseScreen` |
| `res://scenes/gameplay/win_screen.tscn` | 이 장면이 뜨면 끝까지 친 것이다 |
| `/root/Global` | `current_chart`, `result_score`, `result_accuracy`, `result_combo`, `result_counts` (0 PERFECT, 1 OK, 2 BAD, 3 MISS), `result_pp` (DP), 시그널 `refresh_level_selector` |
| `/root/Mods` | `autoplay`, `no_fail`, `speed_enabled`, `song_speed`, `score_multiplier`, `recompute_score_multiplier()` |
| `/root/BgMusic`, `/root/SkinManager` | 지금 곡, 등급 그림 `grade_ss` ~ `grade_d` |
| `level_loader.gd`, `chart_parser.gd` | `load_chart(path)`, `parse_metadata(path)` |

`tests/fake_multi` 는 이 이름들만 흉내 낸 가짜 게임이다. 새 이름을 쓰면 가짜 게임에도 넣는다.

**게임 코드 보기.** 표에 없는 것이 필요하면 주인 PC 에 깔린 게임에서 꺼내 본다. [GDRE Tools](https://github.com/GDRETools/gdsdecomp/releases) 2.7.4 로 몇 초면 된다 (ENSO 0.7.1 에서 확인).

```
gdre_tools --headless --recover="C:\Program Files (x86)\ENSO\enso.exe" --output=저장소_밖의_폴더
```

스크립트(.gd)와 장면(.tscn)이 나온다. 읽기만 하고 저장소에는 넣지 않는다. 게임이 업데이트되면 위 표의 이름이 그대로인지 이 방법으로 본다.

## 시험

`python tests/run_multi.py` 가 하는 일은 셋이다.

- 설치 프로그램 (`tests/test_multi.py`): 줄 넣기와 빼기, 리눅스 설치와 재설치, 버전과 번역, 이 문서가 코드와 맞는지
- 서버 (`server/test/room.test.js`): 진짜 서버 프로그램을 켜고 여러 사람인 척한다
- 두 게임 (`tests/multi_pair.py`): 가짜 게임 두 개를 진짜 Godot 으로 켜고 사이의 인터넷을 끊거나 느리게 한다. 상황마다 `tests/fake_multi/driver.gd` 에 `이름_host()` 와 `이름_friend()` 가 있다

| 상황 | 보는 것 |
| --- | --- |
| `play` | 없는 레벨 받기, 치다가 끊겼다 돌아오기, 채보를 고쳐서 한 판 더, 영어로 바꾸기, 새 버전 알림 |
| `keep` | 이름만 같은 다른 레벨은 안 건드리고 옆에 새 폴더, 방장이 도중에 그만두기 |
| `room` | 첫 곡을 고르고 방 만들기, 뒤늦게 들어온 친구의 대기열, 이전 표지와 새 표지 구분, 대기실 언어 전환, 연속 채팅과 입력 해제, 두 판 연속 진행, 나가서 전적 보기 |
| `queue` | 방장의 신청 권한 설정, 본인 곡 수정·삭제, 교대와 순서 복원, 친구에게만 있는 곡 받기, 바늘눈 범위·배속, 자동 복귀와 방장 넘기기, Timing Blind의 도형 유지 |
| `history` | 네 명의 여섯 판, 중복·늦은 결과와 중도 포기, 재실행 뒤 두 방과 각 판의 기록 |
| `latency` | 왕복 시간이 길 때 곡 조각을 겹쳐 요청하고 속도와 남은 시간 표시 |
| `slow` | 느린 인터넷, 받다가 끊김, 받는 중에 방장을 넘겨받기 |
| `crash` | 치다가 게임이 꺼졌다 켜짐 |
| `hole` | 시작을 기다리다 끊김, 연결은 살아 있는데 아무것도 안 옴 |
| `give` | 방장 넘기기, 받자마자 누른 준비, 도중에 나간 사람도 순위에 |
| `bot` | 가짜 친구와 두 판 |
| `alone` | 시작 신호를 못 받으면 혼자 시작하고, 결과는 나중에 합쳐진다 |
| `refuse` | 없는 방, 서버에 연결 안 됨, 연결 중에 그만두기 |
| `ca` | `live` 에서만: 인증서 목록 세 가지, GitHub 에서 받기 |

새 상황은 `driver.gd` 에 두 함수를 쓰고 `multi_pair.py` 의 `ALL` 에 이름을 넣는다.

**진짜 ENSO 로 보기** (주인 PC)

1. 게임을 끄고 `python run_enso_multi.py` 로 설치 창을 연다. '다시 설치'를 누르면 이 저장소의 스크립트가 게임에 들어간다.
2. 게임을 켜고 레벨 선택 화면의 '같이 하기'에서 방을 만든다.
3. 혼자라면 `python tests/run_multi.py friend 방번호`. 가짜 친구가 들어와서 레벨을 받고, 준비하고, 같이 친다. 내가 나가면 끝난다. 게임에 처음부터 들어 있는 레벨은 보낼 수 없으니 가져온 레벨로 고른다.
4. 이상하면 사용자 폴더의 `enso_multi.log` 와 `logs/godot.log` 를 본다.

## 함정

- 배포판 게임은 null 이나 이미 없어진 객체를 건드리면 오류도 없이 꺼진다. 장면이 바뀌는 프레임에는 `current_scene` 이 null 이다. 게임 쪽 것은 `get_node_or_null`, `is_instance_valid`, `get`, `has_method` 로 확인하고 쓴다.
- `_get`, `_set` 처럼 Godot 이 부르는 함수의 이름을 변수 이름으로 쓰지 않는다.
- 닫기와 함께 온 마지막 메시지는 Godot 이 버릴 때가 있다. 그래서 거절 이유를 닫는 이유에도 적는다.
- 방에 들어간 바로 그 순간(`hi`)에는 사람 목록이 비어 있다. `room` 은 그다음에 온다 (윈도우에서는 다음 프레임에 올 때가 많다).
- `room` 은 내가 방금 보낸 말보다 먼저 떠난 소식일 수 있다. 준비가 저절로 풀리던 버그가 이것이었다 (`_ready_said`).
- 입력 칸에서 Enter 는 게임의 화면 키보드가 먼저 가져가서 `text_submitted` 가 안 온다.
- 설치 파일은 디스코드로 보낼 수 있게 10MB 보다 작아야 한다 (CI 가 잰다). 그래서 `ssl`, `socket`, `hashlib` 의 일부 등을 뺐다. `app.py` 와 `link.py` 에서 인터넷이나 새 모듈을 쓰면 exe 에서만 안 될 수 있다.
- ENSO 는 PC 하나에 하나만 켜진다.

## 자주 하는 일

**화면에 글 넣기.** 게임 안에서는 `_t("한국어")`, 설치 창에서는 `t("한국어")` 로 쓰고 같은 파일의 `EN` 표에 영어를 넣는다. 빠지면 시험이 실패한다. PERFECT 같은 판정 이름은 게임처럼 늘 영어다.

**새 메시지 넣기.** `index.js` 의 `webSocketMessage` 와 `enso_multi.gd` 의 `_on_message`, 위의 표, `room.test.js` 를 같이 고친다.

**서버 올리기** (주인이 허락했을 때만)

1. 이 저장소의 `enso_multi/server` 를 고치고 `VERSION` 을 올린 뒤 시험을 통과시킨다. 이미 나간 옛 프로그램으로도 되는지 본다.
2. 그 폴더의 내용을 `SJYKT/enso-multi` 의 `main` 에 그대로 옮겨 푸시한다. Cloudflare 가 1~2분 안에 올린다 (그 커밋의 `Workers Builds: enso-multi` 가 성공인지 본다). 하던 방은 잠깐 끊겼다가 저절로 이어진다.
3. `python tests/run_multi.py live` 로 올라간 서버를 시험한다. 잘못되면 그 저장소에서 되돌리는 커밋을 푸시한다.
4. 서버를 먼저 올리고, 새 프로그램은 그다음에 준다.
