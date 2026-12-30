extends Node
# ENSO 같이 하기 프로그램이 넣은 파일 (게임 파일은 그대로). 게임 폴더의 override.cfg 에서 EnsoMulti 줄을 지우면 원래대로 돌아간다.
# 하는 일: 방 번호로 모이기, 없는 레벨 주고받기, 같은 곡을 동시에 시작하기, 서로의 점수를 실시간으로 보여 주기.
# 판정은 게임이 하던 그대로다. 게임 쪽 이름이 바뀌어도 게임이 멈추지 않게 get()/has_method() 로 확인하고 쓴다.
# 배포판 게임은 빈 객체를 건드리면 오류 없이 꺼지므로, 장면이 바뀌는 프레임을 특히 조심한다.

const VERSION := "0.11.0"
const PROTOCOL := 1
const CFG_PATH := "user://enso_multi.json"
const CA_PATH := "user://enso_multi_ca.pem"
const LOG_PATH := "user://enso_multi.log"
const HISTORY := "user://enso_multi_history"
const LOGO := "res://assets/branding/modern/logo-transparent.png"
const TMP_DIR := "user://enso_multi_tmp"
const NEWS_URL := "https://github.com/SJYKT/enso-level-tool/releases/download/multi/version.txt"    # 나와 있는 가장 새 버전
const GET_URL := "https://github.com/SJYKT/enso-level-tool/releases/tag/multi"                      # 받는 페이지
const LEVELS := "user://levels"
const GAME_SCENE := "res://scenes/gameplay/game.tscn"
const WIN_SCENE := "res://scenes/gameplay/win_screen.tscn"
const LIST_SCENE := "res://scenes/menus/level_selector.tscn"
const LOADER := "res://scripts/ui/level_selector/level_loader.gd"
const PARSER := "res://scripts/chart/chart_parser.gd"
const MEDIA := ["enso", "ogv", "mp4", "opus", "ogg", "mp3", "wav", "png", "jpg", "jpeg", "webp"]
const COLORS := [Color("#7aa2ff"), Color("#ff9e64"), Color("#9ece6a"), Color("#e68cff")]
const JUDGES := {"PERFECT": Color("#00e7f7"), "OK": Color("#59f28c"), "BAD": Color("#ff9933"), "MISS": Color("#ff4d59")}    # 게임의 판정 순서와 색
const GRADES := {"ss": 100.0, "s": 95.0, "a": 90.0, "b": 80.0, "c": 70.0, "d": 0.0}     # 게임 클리어 화면과 같은 기준
const CONNECT_MS := 12000          # 한 번 연결해 보는 시간
const CONNECT_TRIES := 4
const BACK_MS := [300, 1000, 2000, 3000]    # 끊긴 뒤 다시 해 보는 간격
const PING_MS := 5000
const DEAD_MS := 12000             # 이만큼 아무 말도 안 오면 끊긴 것
const LOBBY_MS := 60000            # 대기실에서는 이만큼 해 보고 그만둔다 (경기 중에는 끝날 때까지)
const ALONE_MS := 10000            # 시작을 기다리다 끊기면 이만큼 뒤에 혼자 시작한다
const SCORE_MS := 200              # 점수는 1초에 다섯 번까지만 보낸다
const TIMING_BLIND := 4
const GAP_MS := 10000
const SKIP_SYNC_MS := 800
const RESULT_SECONDS := 2.4        # 클리어 화면 숫자가 다 나온 뒤에 순위를 띄운다
const CHUNK := 131072              # 레벨 파일 조각
const MIN_WINDOW := CHUNK * 4      # 다음 부탁이 가는 사이에도 먼저 보낸 조각이 오도록
const WINDOW := 4194304            # 한꺼번에 부탁해 두는 최대 크기
const MAX_LEVEL := 209715200       # 영상을 뺀 레벨 크기
const MAX_VIDEO := 524288000

var cfg := {"server": "", "name": ""}    # + lang / room, key, at: 들어가 있던 방 / ca: 되던 인증서 / got: 받아서 넣은 파일
var _lang := "ko"
var code := ""                     # 들어가 있는 방 번호

# ---- 연결
var _ws: WebSocketPeer = null
var _closing := []                 # 닫는 인사를 보내는 중인 연결 [연결, 언제까지]
var _want := false                 # 방에 있으려고 한다 (들어가는 중, 다시 연결하는 중도)
var _joined := false               # 방에 들어갔다 (잠깐 끊긴 동안에도 그대로)
var _online := false               # 지금 연결돼 있다
var _ask_room := ""
var _key := ""                     # 끊겼다가 내 자리로 돌아오는 열쇠
var _tries := 0
var _next_try := 0
var _try_until := 0
var _off_at := 0
var _heard := 0                    # 마지막으로 무언가 받은 시각
var _last_net := 0
var _why := ""
var _ca: X509Certificate = null
var _ca_mine := false
var _me := 0

# ---- 시계
var _next_ping := 0
var _burst := 0
var _samples := []                 # 최근 [왕복 시간의 절반, 서버 시각 - 내 시계, 언제]
var _offset := 0.0

# ---- 방
var _room := {}
var _solo := false
var _path := ""                    # 지금 곡이 내 PC 에 있는 곳
var _path_hash := ""
var _variants := {}                # 방의 기준 채보와 같은 음원을 쓰는 채보 해시 → 내 PC 경로
var _offered := []                 # 방장이 가진 난이도만 신청한다.
var _diff_picks := {}              # 참가자별 [해시, 난이도 이름]. 없으면 방의 기준 채보
var _asked_diffs := false
var _chosen_info := {}             # 대기실에 내 채보의 난이도와 별을 표시한다.
var _audio_id := ""
var _host_audio := ""
var _audio_until := 0
var _wait_ready := false
var _checks := {}
var _sent_step := ""
var _ready_on := false             # 서버가 아는 내 준비
var _ready_said := false           # 내가 마지막으로 말한 준비
var _room_name := ""
var _lineup := []                  # 대기열은 방장이 관리한다. PC 안의 경로는 보내지 않는다.
var _advance := false
var _return_at := 0
var _pending := {}                 # 서버에서 선택이 확인되면 대기열에서 뺀다
var _shared := false
var _rotation := false
var _turns := []                   # 사람 순서. 한 곡을 고른 사람은 맨 뒤로 간다.
var _serial := 0                   # 정렬해도 바뀌지 않는 추가 순서
var _editing := 0
var _vision := 0                   # 내 화면에 적용할 시야
var _personal := false
var _visions := {}                 # 각자 선택할 때만 쓰는 참가자별 시야
var _draft_personal := false
var _cpus := [0, 0, 0]             # 자리별 난이도. 0은 빈자리
var _cpu_play := {}                # 경기 시작 때 고정한 컴퓨터별 판정 기록
var _sync_queue := false
var _confirmed := {}               # 친구가 같은 시야 모드를 지원하는지
var _boost := 1.5
var _draft_speed := 1.0
var _draft_vision := 0
var _mask: ShaderMaterial
var _gate := Vector2.ZERO
var _speed := 1.0                  # 방장이 적용한 배속

# ---- 레벨 주고받기
var _dl := {}                      # 받는 중인 레벨
var _give := {}                    # 해시 → 보낼 파일 목록
var _preview := {}                 # 다음 한 곡의 파일 목록만 미리 받는다.
var _ticket := 0
var _retries := 0
var _stage := "idle"
var _report_run := 0
var _bytes_received := 0
var _last_rate := 0
var _queue := []                   # 보낼 조각 [받을 사람, 해시, 파일, 위치, 크기]

# ---- 경기
var _load_run := 0                 # 시작하라고 온 판
var _run := 0                      # 0 이면 경기 중이 아님
var _row_me := 0                   # 이번 판 점수판에서 나
var _hold := false                 # 로딩을 끝내고 다 모이기를 기다리는 중
var _hold_at := 0
var _go_srv := 0.0                 # 시작할 서버 시각
var _frames := 0
var _sent_loaded := false
var _last_done := {}               # 마지막으로 보낸 결과 (끊겨서 못 갔으면 다시 보낸다)
var _rests := []                   # 내 난이도에서 노트가 비는 구간 [직전 판정, 다음 판정]
var _rest_index := -1
var _base_notes := PackedInt32Array()
var _skip_members := []
var _local_rest := Vector2i.ZERO
var _windows := {}                 # 방장이 모은 참가자별 빈 구간
var _offer := Vector2i.ZERO        # 모두에게 공통인 구간만 제안한다.
var _votes := []
var _voted := false
var _jump_at := 0
var _reservation := {}
var _last_prepare := 0
var _cancel_until := 0
var _split := false
var _restart_votes := []
var _skip_events := []
var _scores := {}                  # id → {name, s, c, a, state, off}, 끝난 사람은 + n: 판정 수, dp. state: playing, done, quit(그만둠), gone(방에서 나감)
var _last_score := ""
var _next_score := 0
var _rank := []
var _rank_at := 0
var _old_mods := {}

var _session := {}                 # 들어온 방 하나. 내 PC에서만 쓰는 번호로 저장
var _record := {}                  # 현재 판. 곡이 바뀌거나 대기실로 돌아가도 늦게 온 결과를 받는다
var _totals := {}                  # 참가자 번호 → 1~4등, FC, S, SS
var _save_failed := false

# ---- 게임 노드
var _scene_id := 0
var _where := ""
var _acc: Node = null
var _receptor: Node = null
var _animator: AnimationPlayer = null

# ---- 화면
var _layer: CanvasLayer
var _view := Vector2.ZERO
var _open := false
var _open_btn: Button
var _history: PanelContainer
var _menu: PanelContainer
var _lobby: PanelContainer
var _board: VBoxContainer
var _wait_label: Label
var _ask: PanelContainer
var _result: PanelContainer
var _name_edit: LineEdit
var _code_edit: LineEdit
var _menu_msg: Label
var _picker: PanelContainer
var _picking := ""                  # first: 만들 때, now: 바로 바꾸기, queue: 다음 곡
var _first := ""
var _list_mode := -1
var _chat: LineEdit
var _messages: RichTextLabel
var _ui := {}
var _font: Font
var _theme: Theme
var _logo: Texture2D
var _backdrop: TextureRect
var _cover_path := ""
var _news: HTTPRequest = null
var _new := ""                     # 새로 나온 버전


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	process_priority = 1001
	_load_cfg()
	_build_ui()
	_clean_tmp()
	_log("---- %s, game %s" % [VERSION, _game_version()])


func _load_cfg() -> void:
	if FileAccess.file_exists(CFG_PATH):
		var d = JSON.parse_string(FileAccess.get_file_as_string(CFG_PATH))
		if d is Dictionary:
			for k in d:
				cfg[k] = d[k]
	_lang = str(cfg.get("lang", ""))
	if not _lang in ["ko", "en"]:          # 설치 창에서 안 골랐으면 PC 의 언어로
		_lang = "ko" if OS.get_locale_language() == "ko" else "en"


func _save_cfg() -> void:
	var f := FileAccess.open(CFG_PATH, FileAccess.WRITE)
	if f != null:
		f.store_string(JSON.stringify(cfg, " ") + "\n")


func _log(s: String) -> void:
	var f := FileAccess.open(LOG_PATH, FileAccess.READ_WRITE) if FileAccess.file_exists(LOG_PATH) else null
	if f == null or f.get_length() > 200000:
		f = FileAccess.open(LOG_PATH, FileAccess.WRITE)
	if f != null:
		f.seek_end()
		f.store_line("%s  %s" % [Time.get_datetime_string_from_system(false, true), s])


func _game_version() -> String:
	return str(ProjectSettings.get_setting("application/config/version", ""))


func _process(_delta: float) -> void:
	_net()
	_get_tick()
	_give_tick()
	_preview_tick()
	_audio_tick()
	if get_tree().current_scene == null:
		return
	_watch_scene()
	if _load_run != 0:
		_start_match(_load_run)
	if _run != 0 and _where == GAME_SCENE:
		_watch_match()
	_update_ui()


func _notification(what: int) -> void:
	if (what == NOTIFICATION_WM_CLOSE_REQUEST or what == NOTIFICATION_EXIT_TREE) and _ws != null:
		_ws.close()
		_ws.poll()


# ============================================================ 연결
func _connect_room(room: String) -> void:
	if _want:
		return
	if str(cfg.get("server", "")) == "":
		_say(_t("서버 주소가 없어요. ENSO 같이 하기 프로그램을 다시 켜 주세요."))
		return
	cfg["name"] = _name_edit.text.strip_edges()
	if cfg["name"] == "":
		_say(_t("이름을 먼저 적어 주세요."))
		return
	_save_cfg()
	_ask_room = room
	_key = str(cfg.get("key", "")) if room != "" and room == str(cfg.get("room", "")) else ""    # 게임이 꺼졌다 켜져도 내 자리로
	_want = true
	_joined = false
	_online = false
	_tries = 0
	_why = ""
	_say(_t("연결하는 중…"))
	_dial()


func _dial() -> void:
	_tries += 1
	var url := "%s/ws?v=%d&game=%s&name=%s" % [str(cfg.get("server", "")).trim_suffix("/"), PROTOCOL,
		_game_version().uri_encode(), str(cfg["name"]).uri_encode()]
	if _ask_room != "":
		url += "&room=" + _ask_room
	if _key != "":
		url += "&key=" + _key
	ProjectSettings.set_setting("network/limits/tcp/connect_timeout_seconds", 3)    # 서버 주소가 여러 개라서, 막힌 주소에서 빨리 넘어간다
	_ws = WebSocketPeer.new()
	_ws.inbound_buffer_size = WINDOW * 2
	_ws.outbound_buffer_size = WINDOW
	_heard = Time.get_ticks_msec()
	_try_until = _heard + CONNECT_MS
	if _ws.connect_to_url(url, _tls()) != OK:
		_drop("bad address")


# PC 의 인증서 목록이 낡았으면 같이 넣어 둔 목록으로 되고, 백신이 사이에 끼어 있으면 PC 의 목록으로 된다 → 번갈아 해 본다.
# 한 번 들어간 뒤에는 그때 된 것을 주로 쓴다.
func _tls() -> TLSOptions:
	_ca_mine = str(cfg.get("ca", "mine")) == "mine"
	if _tries % (4 if _joined else 2) == 0:
		_ca_mine = not _ca_mine
	return _tls_with(_ca_mine)


func _tls_with(mine: bool) -> TLSOptions:
	if mine and _ca == null and FileAccess.file_exists(CA_PATH):
		_ca = X509Certificate.new()
		if _ca.load(CA_PATH) != OK:
			_ca = null
	return TLSOptions.client(_ca) if mine and _ca != null else TLSOptions.client()


func _net() -> void:
	var now := Time.get_ticks_msec()
	if now - _last_net > 500:          # 로딩으로 게임이 멈췄던 시간은 기다린 시간으로 안 친다
		_heard += now - _last_net
		_try_until += now - _last_net
	_last_net = now
	for x in _closing.duplicate():
		x[0].poll()
		if x[0].get_ready_state() == WebSocketPeer.STATE_CLOSED or now > x[1]:
			_closing.erase(x)
	if not _want:
		return
	if _ws == null:
		if now >= _next_try:
			_dial()
		return
	_ws.poll()
	while _ws != null and _ws.get_available_packet_count() > 0:
		var raw := _ws.get_packet()
		_heard = now
		if not _ws.was_string_packet():
			_on_chunk(raw)
			continue
		var d = JSON.parse_string(raw.get_string_from_utf8())
		if d is Dictionary:
			_on_message(d)
	if _ws == null:
		return
	if _ws.get_ready_state() == WebSocketPeer.STATE_CLOSED:
		_drop("closed")
	elif not _online:
		if now > _try_until:
			_drop("no answer")
	elif now - _heard > DEAD_MS:
		_drop("silent")
	elif now >= _next_ping:
		_burst = maxi(_burst - 1, 0)
		_next_ping = now + (200 if _burst > 0 else PING_MS)
		_send({"t": "ping", "c": _clock()})


func _clock() -> float:
	return Time.get_ticks_usec() / 1000.0


# 시계를 맞추려고 잇달아 물어본다
func _sync_clock(times: int) -> void:
	_burst = times
	_next_ping = 0


func _send(d: Dictionary) -> void:
	if _solo:
		_practice(d)
	elif _ws != null and _ws.get_ready_state() == WebSocketPeer.STATE_OPEN:
		_ws.send_text(JSON.stringify(d))


# 연결이 안 되거나 끊겼다 → 다시 해 본다. 서버가 거절했거나 오래 안 되면 그만둔다.
func _drop(what: String) -> void:
	var now := Time.get_ticks_msec()
	var c := _ws.get_close_code()
	if c == 4000 and _why == "":       # 거절한 이유. 메시지와 닫기가 한꺼번에 오면 메시지는 못 읽는다
		_why = _ws.get_close_reason()
	_log("%s (%d %s) try %d, ca %s" % [what, c, _ws.get_close_reason(), _tries, "mine" if _ca_mine else "pc"])
	_ws = null
	if _online:
		_online = false
		_off_at = now
		_tries = 0
	if _why != "" or c == 4003 or (not _joined and _tries >= CONNECT_TRIES) \
			or (_joined and _run == 0 and now - _off_at > LOBBY_MS):
		_lost()
		return
	_next_try = now + int(BACK_MS[mini(_tries, BACK_MS.size() - 1)])
	if not _joined:
		_say(_t("연결하는 중… (다시 해 보는 중 %d/%d)") % [_tries + 1, CONNECT_TRIES])


# 방으로 못 돌아간다. 치는 중이면 그 판은 혼자 끝까지 칠 수 있게 그대로 둔다.
func _lost() -> void:
	var s := _t("서버에 연결할 수 없어요. 인터넷이나 백신 설정을 확인해 주세요.")
	if _why != "":
		s = _reason(_why)
	elif _joined:
		s = _t("연결이 끊겼어요. 인터넷을 확인하고 같은 번호로 다시 들어가 주세요.")
	_log("lost: " + _why)
	if _run != 0:
		for id in _scores:
			if id != _row_me and _scores[id]["state"] == "playing":
				_scores[id]["state"] = "gone"
	_out_of_room()
	_open = true
	_say(s)


func _out_of_room() -> void:
	_solo = false
	_personal = false
	_visions = {}
	_cpus = [0, 0, 0]
	_cpu_play = {}
	_want = false
	_joined = false
	_online = false
	code = ""
	_key = ""
	_room = {}
	_session = {}
	_record = {}
	_totals = {}
	_path = ""
	_path_hash = ""
	_clear_diffs()
	_ready_on = false
	_ready_said = false
	_get_stop()
	_room_name = ""
	_lineup = []
	_pending = {}
	_turns = []
	_serial = 0
	_shared = false
	_rotation = false
	_vision = 0
	_confirmed = {}
	_boost = 1.5
	_return_at = 0
	_advance = false
	_first = ""
	_picking = ""
	_speed = 1.0
	_chat.clear()
	_messages.clear()
	_draw_lineup()
	_give = {}
	_preview = {}
	_queue = []


func _leave() -> void:
	if _ws != null:
		_ws.close()
		_ws.poll()
		_closing.append([_ws, Time.get_ticks_msec() + 2000])
	_ws = null
	cfg.erase("room")
	cfg.erase("key")
	cfg.erase("session")
	_save_cfg()
	_out_of_room()
	_say("")


# 연습은 서버를 열지 않고 같은 곡 선택·결과 처리를 쓴다.
func _open_practice() -> void:
	if _want or _joined:
		return
	_solo = true
	_joined = true
	_online = true
	_me = 1
	_room_name = _ui["room_name"].text.strip_edges()
	cfg["name"] = _name_edit.text.strip_edges()
	var nick := str(cfg["name"]) if cfg["name"] != "" else _t("나")
	cfg.erase("room")
	cfg.erase("key")
	_open_session(false)
	_save_cfg()
	_say("")
	_on_room({"phase": "lobby", "run": 0, "host": _me, "players": [{"id": _me, "name": nick, "have": true, "off": false}]})


func _practice(d: Dictionary) -> void:
	match d["t"]:
		"pick":
			_on_room(_room.merged({"chart": d["chart"], "speed": d["speed"]}, true))
		"start":
			_room["phase"] = "playing"
			_room["run"] += 1
			_load_run = _room["run"]
		"done":
			var r := {"id": _me, "name": _player(_me)["name"], "state": "quit" if d.get("quit") else "done",
				"s": d.get("s", 0), "a": d.get("a", 0), "c": d.get("c", 0)}
			_on_message({"t": "over", "run": d["run"], "rank": [r]})
			_on_room(_room.merged({"phase": "lobby"}, true))


func _on_message(d: Dictionary) -> void:
	match str(d.get("t", "")):
		"hi":
			var back := bool(d.get("back", false))
			_log("in room, back %s, try %d, ca %s" % [back, _tries, "mine" if _ca_mine else "pc"])
			_pending = {}
			_sync_queue = back
			if not back:
				_room = {}
				_lineup = []
				_room_name = ""
				_draw_lineup()
			_joined = true
			_online = true
			_tries = 0
			_me = int(d.get("id", 0))
			code = str(d.get("code", ""))
			_key = str(d.get("key", ""))
			if _ask_room == "":
				_personal = true
				_room_name = _ui["room_name"].text.strip_edges()
			else:
				_first = ""
			_ask_room = code
			_open_session(back)
			cfg.merge({"room": code, "key": _key, "at": Time.get_unix_time_from_system(), "ca": "mine" if _ca_mine else "pc"}, true)
			_save_cfg()
			_say("")
			_queue = []
			_sync_clock(6)
			if back:
				_resend()
				_get_again()
			else:
				_path = ""
				_path_hash = ""
				_ready_on = false
		"bye":
			_why = str(d.get("why", ""))
		"pong":
			var now := _clock()
			var rtt := now - float(d.get("c", now))
			_samples.append([rtt / 2.0, float(d.get("now", 0.0)) + rtt / 2.0 - now, now])
			if _samples.size() > 60:
				_samples.pop_front()
			var best := INF                    # 빨리 돌아온 것일수록 정확하다. 오래된 것은 시계가 어긋난 만큼(1초에 0.05ms) 덜 믿는다
			for x in _samples:
				var err: float = x[0] + (now - x[2]) * 0.00005
				if err < best:
					best = err
					_offset = x[1]
		"room":
			_on_room(d)
		"load":
			_load_run = int(d.get("run", 0))
		"go":
			if int(d.get("run", 0)) == _run:
				_go_srv = float(d.get("at", 0.0))
		"score":
			_on_score(d)
		"left":
			var id := int(d.get("id", 0))
			if _scores.has(id) and _scores[id]["state"] == "playing":
				_scores[id]["state"] = "gone"
			_queue = _queue.filter(func(q): return q[0] != id)
		"over":
			if d.get("rank") is Array:
				var run := int(d.get("run", 0))
				var rank := _with_cpu(run, d["rank"])
				if run == _run:
					_rank = rank
				_record_rank(run, rank)
		"get":
			_player(int(d.get("id", 0)))["get"] = d.get("p", 0)
		"ask":
			_on_ask(d)
		"files":
			if d.has("chat"):
				_add_chat(int(d.get("from", 0)), str(d["chat"]))
			elif d.has("queue_op"):
				_queue_request(int(d.get("from", 0)), d)
			elif d.has("skip"):
				_on_skip(d)
			elif d.has("check"):
				_read_check(d)
			elif d.has("peek"):
				_read_preview(d)
			elif d.has("diff_base"):
				_read_diffs(d)
			elif d.has("my_diff"):
				_request_diff(int(d.get("from", 0)), str(d.get("base", "")), str(d["my_diff"]))
			elif d.has("my_vision"):
				_request_vision(int(d.get("from", 0)), d["my_vision"])
			elif d.has("mode_ok") and _is_host():
				_confirmed[int(d.get("from", 0))] = str(d["mode_ok"])
			elif d.has("lineup"):
				_read_lineup(d)
			elif d.has("want"):
				_tell_detail(int(d.get("from", 0)))
			elif d.has("n"):
				_on_detail(d)
			else:
				_on_files(d)


# 끊긴 사이에 못 간 것을 다시 보낸다 (이미 받은 것이면 서버가 넘어간다)
func _resend() -> void:
	_last_score = ""
	if not _last_done.is_empty():
		_send(_last_done)
		_tell_detail()
	elif _run != 0 and _sent_loaded:
		_send({"t": "loaded", "run": _run})
	if not _record.is_empty():
		_tell({"want": "n"})


func _reason(why: String) -> String:
	if why.begins_with("game:"):
		return _t("방의 게임 버전은 %s 이에요. 같은 버전이어야 해요.") % why.substr(5)
	if _joined:
		return _t("방이 없어졌어요. 새 방을 만들어 주세요.")
	return {"no_room": _t("그런 방이 없어요. 번호를 확인해 주세요."), "full": _t("방이 꽉 찼어요. (4명까지)"),
		"busy": _t("방을 못 만들었어요. 다시 해 주세요."),
		"version": _t("ENSO 같이 하기 프로그램을 새 버전으로 바꿔 주세요.")}.get(why, _t("들어갈 수 없어요."))


# ============================================================ 방
func _on_room(d: Dictionary) -> void:
	var previous := _players()
	var all_ready := _all_ready()
	var was_host := _is_host()
	var host_changed: bool = _room.get("host") != d.get("host")
	var from_off := bool(_player(int(_dl.get("from", 0))).get("off", false))
	_room = d
	if host_changed or previous.size() != _players().size() or _sync_queue or _players().any(func(p): return previous.any(func(old): return p["id"] == old["id"] and p.get("off") != old.get("off"))):
		_sent_step = ""
		if host_changed:
			_host_audio = ""
			_checks = {}
			_audio_until = Time.get_ticks_msec() + 3500
			if _is_host() and _path != "":
				_audio_id = _audio_hash(_path)
	var chart = d.get("chart")
	var hash := str(chart.get("hash", "")) if chart is Dictionary else ""
	var mine := _player(_me)
	var have := bool(mine.get("have", false))
	_ready_on = bool(mine.get("ready", false))
	if have:
		_ready_said = _ready_on
	for p in _players():
		if _scores.has(int(p["id"])):
			_scores[int(p["id"])]["off"] = bool(p.get("off", false))
	if str(mine.get("state", "")) == "playing" and _run == 0 and int(_last_done.get("run", 0)) != int(d.get("run", 0)):
		_send_done({"run": int(d.get("run", 0)), "quit": true})     # 게임이 꺼졌다 켜져서 하던 판이 없다
	if not _is_host() or not was_host:
		_speed = float(d.get("speed", 1.0))
	var chosen: bool = hash != "" and hash == _pending.get("hash")
	if chosen and _pending.has("mode"):
		if is_equal_approx(float(d.get("speed", 1.0)), _speed) and not _players().any(func(p): return p.get("ready")):
			_pending = {}
		chosen = false
	if hash != "" and (hash != _path_hash or chosen):
		if hash != _path_hash:
			_clear_diffs()
		_path_hash = hash
		_cover_path = "?"
		_find_level(str(_pending.get("path", "")) if chosen else "")
		if not _is_host():
			_call_me()
	elif hash != "" and _path != "" and not have:
		_send_ready(_ready_said)       # 끊긴 사이에 레벨을 다 받았거나, 이 소식이 내 말보다 먼저 떠났다
	if chosen:
		var entry := int(_pending.get("id", 0))
		_pending = {}
		if _is_host() and entry != 0:
			_consume(entry)
	if from_off and not bool(_player(int(_dl.get("from", 0))).get("off", false)):
		_get_again()                   # 보내던 사람이 돌아왔다
	if was_host != _is_host():
		_ui["modes"].hide()
		_ui["diff_menu"].hide()
		_confirmed = {}
		_pending = {}
		_picking = ""
		_draw_lineup()
	if _advance and d.get("phase") == "lobby" and d.get("run") == _record.get("run"):
		_advance = false
		if not _lineup.is_empty():
			_return_at = maxi(_rank_at, Time.get_ticks_msec()) + 8000
			if _is_host():
				_play_next()
	var sync := _sync_queue
	_sync_queue = false
	if not _is_host():
		return
	# 친구가 들어오면 컴퓨터부터 자리를 비운다. 진행 중인 판은 시작 때 정한 대로 끝낸다.
	var changed := previous.size() != _players().size()
	for id in _diff_picks.keys():
		if _player(int(id)).is_empty():
			_diff_picks.erase(id)
			changed = true
	for id in _visions.keys():
		if _player(int(id)).is_empty():
			_visions.erase(id)
			changed = true
	while _participants().size() > 4 and _cpus.count(0) < 3:
		_cpus[_cpus.rfind_custom(func(level): return level != 0)] = 0
		changed = true
	if not was_host or _players().size() > previous.size() or _all_ready() and not all_ready:
		_call_me()
	if _first != "":
		var path := _first
		_first = ""
		_pick(path)
	if changed or not was_host or sync:
		_confirmed = {}
		_share_lineup()
		return
	for p in _players():
		var id := int(p["id"])
		if id == _me or p.get("off"):
			continue
		if not previous.any(func(x): return int(x["id"]) == id and not x.get("off")):
			_confirmed.erase(id)
			_share_lineup(id)


func _players() -> Array:
	var p = _room.get("players")
	return p if p is Array else []


# 서버에는 사람만 있다. 컴퓨터는 화면과 이 판의 기록에만 붙인다.
func _participants() -> Array:
	var all := _players().duplicate()
	for i in _cpus.size():
		if _cpus[i] > 0:
			all.append({"id": -1 - i, "name": "CPU %d" % (i + 1), "level": _cpus[i], "have": true, "ready": true, "off": false})
	return all


func _player(id: int) -> Dictionary:
	for p in _players():
		if int(p.get("id", 0)) == id:
			return p
	return {}


func _is_host() -> bool:
	return _joined and int(_room.get("host", 0)) == _me


# 다른 창을 보고 있으면 작업 표시줄에서 깜빡인다
func _call_me() -> void:
	if not DisplayServer.window_is_focused():
		DisplayServer.window_request_attention()


func _send_ready(on: bool) -> void:
	_ready_said = on
	_send({"t": "ready", "on": on, "have": _path != "", "hash": _path_hash})


# 방장이 고른 레벨을 내 PC 에서 찾는다 (파일 내용이 똑같은 것). 없으면 가진 사람에게 받는다.
func _find_level(preferred := "") -> void:
	_path = ""
	var chart = _room.get("chart")
	if not (chart is Dictionary):
		return
	var size := int(chart.get("size", -1))
	_path = preferred if preferred != "" else _local_chart(_path_hash, size)
	_send_ready(false)
	if _path != "":
		_scan_diffs()
		_show_level()
	if not _solo and (_path == "" or not _media(_path)["all"]):    # 영상만 빠져 있으면 할 수는 있고, 영상은 뒤에서 받는다
		_get_level()
		if _path == "" and _pending.get("hash") == _path_hash:
			_dl["source"] = _pending.get("owner", 0)
	else:
		_get_stop()
		_request_extras()


func _local_chart(hash: String, size: int) -> String:
	for root in [LEVELS, "res://levels"]:
		for path in _charts_in(root):
			if _length(path) == size and FileAccess.get_sha256(path) == hash and _media(path)["song"]:
				return path
	return ""


func _charts_in(root: String) -> PackedStringArray:
	var out := PackedStringArray()
	if not DirAccess.dir_exists_absolute(root):
		return out
	for sub in DirAccess.get_directories_at(root):
		for f in DirAccess.get_files_at(root.path_join(sub)):
			if f.get_extension().to_lower() == "enso":
				out.append(root.path_join(sub).path_join(f))
	return out


# 방장이 고른 곡을 내 레벨 선택 화면에도 띄운다. fresh = 방금 받은 레벨이라 목록부터 다시 읽는다
func _show_level(fresh := false) -> void:
	var s := get_tree().current_scene
	if _path == "" or s == null or s.scene_file_path != LIST_SCENE:
		return
	var path := _play_path()
	_chosen_info = _chart_info(path) if path != _path and path != "" else {}
	var g := get_node_or_null("/root/Global")
	if fresh and g != null and g.has_signal("refresh_level_selector"):
		load(LOADER).load_chart(_path)     # 목록은 지금 곡의 줄을 고른다
		g.emit_signal("refresh_level_selector")
	if s.has_method("_on_level_item_hovered") and path != "":
		s.call("_on_level_item_hovered", path, true)


func _selected_path() -> String:
	var s := get_tree().current_scene
	if s == null or s.scene_file_path != LIST_SCENE:
		return ""
	var list := s.find_child("Level List", true, false)
	return str(_call(list, "get_selected_chart_path", ""))


func _chart_info(path: String) -> Dictionary:
	if path == "" or not FileAccess.file_exists(path):
		return {}
	var chart = load(LOADER).load_chart(path)
	if chart == null or chart.is_empty():
		return {}
	return {"hash": FileAccess.get_sha256(path), "size": _length(path),
		"title": str(_call(chart, "get_song_title", "")), "artist": str(_call(chart, "get_song_source", "")),
		"diff": path.get_file().get_basename().lstrip("_"), "mapper": str(_call(chart, "get_mapper", "")),
		"stars": float(_call(chart, "get_od", 0.0)), "notes": int(_call(chart, "note_count", 0))}


func _can_pick() -> bool:
	return _joined and _online and _room.get("phase") == "lobby" and _pending.is_empty()


func _pick(path := "") -> void:
	if not _is_host() or not _can_pick():
		return
	if path == "":
		path = _selected_path()
	var chart := _chart_info(path)
	if chart.is_empty():
		_ui["queue_note"].text = _t("곡을 불러오지 못했어요. 다시 골라 주세요.")
		return
	_pending = {"hash": chart["hash"], "path": path}
	_send({"t": "pick", "speed": _speed, "chart": chart})


func _choose(mode: String, entry := 0) -> void:
	if _want and not _joined:
		return
	_editing = entry
	_picking = mode
	_ui["choose_note"].text = _t("오른쪽 목록에서 곡과 난이도를 고르세요.")


func _cancel_pick() -> void:
	_picking = ""
	if _joined:
		_show_level()


func _confirm_song() -> void:
	var path := _selected_path()
	if path == "" or not FileAccess.file_exists(path):
		_ui["choose_note"].text = _t("곡을 불러오지 못했어요. 다시 골라 주세요.")
		return
	if _picking == "first":
		_first = path
	elif _can_pick():
		if _picking == "queue":
			var c := _chart_info(path)
			if c.is_empty():
				_ui["choose_note"].text = _t("곡을 불러오지 못했어요. 다시 골라 주세요.")
				return
			_request_song("add" if _editing == 0 else "edit", _editing, c)
			_show_level()
		elif _picking == "now":
			_pick(path)
	_picking = ""


# 방장만 목록을 바꾼다. 신청자는 서버가 붙인 번호로, 곡은 화면 순서 대신 추가 번호로 확인한다.
func _request_song(op: String, entry: int, chart := {}) -> void:
	if not _can_pick():
		return
	var request := {"queue_op": op, "id": entry, "chart": _queue_chart(chart)}
	if _is_host():
		_queue_request(_me, request)
	else:
		_tell(request, int(_room["host"]))


func _queue_chart(c) -> Dictionary:
	if not c is Dictionary or not c.get("hash") is String or c["hash"].length() != 64:
		return {}
	if c["hash"] != c["hash"].to_lower() or not c["hash"].is_valid_hex_number(false) or c["hash"][0] in ["+", "-"]:
		return {}
	for key in ["size", "stars", "notes"]:
		var n = c.get(key, 0)
		if not (n is int or n is float) or n < 0 or n > 100000000:
			return {}
	if int(c.get("size", 0)) == 0:
		return {}
	return {"hash": c["hash"], "size": int(c["size"]), "title": str(c.get("title", "")).left(48),
		"diff": str(c.get("diff", "")).left(24), "artist": str(c.get("artist", "")).left(36),
		"mapper": str(c.get("mapper", "")).left(24), "stars": float(c.get("stars", 0)), "notes": int(c.get("notes", 0))}


func _queue_request(who: int, d: Dictionary) -> void:
	if not _is_host() or not _online or _room.get("phase") != "lobby" or _player(who).get("off", true):
		return
	var op := str(d.get("queue_op", ""))
	var c := _queue_chart(d.get("chart"))
	if op == "add":
		if c.is_empty() or _lineup.size() >= 8 or (not _shared and who != _me):
			return
		_serial += 1
		_lineup.append(c.merged({"id": _serial, "owner": who}))
		if not who in _turns:
			_turns.append(who)
	else:
		var i := _lineup.find_custom(func(x): return x["id"] == d.get("id"))
		if i == -1 or _lineup[i]["id"] == _pending.get("id"):
			return
		var own: bool = _lineup[i]["owner"] == who
		if op == "remove" and (own or who == _me):
			_lineup.remove_at(i)
		elif op == "edit" and own and not c.is_empty():
			_lineup[i] = c.merged({"id": _lineup[i]["id"], "owner": who})
		else:
			return
	_share_lineup()


func _sort_lineup() -> void:
	_lineup.sort_custom(func(a, b): return a["id"] < b["id"])
	var buckets := {}
	for c in _lineup:
		var owner: int = c["owner"]
		if not buckets.has(owner):
			buckets[owner] = []
		buckets[owner].append(c)
		if not owner in _turns:
			_turns.append(owner)
	_turns = _turns.filter(func(id): return buckets.has(id))
	if not _rotation:
		return
	var total := _lineup.size()
	_lineup = []
	while _lineup.size() < total:
		for owner in _turns:
			if not buckets[owner].is_empty():
				_lineup.append(buckets[owner].pop_front())


func _consume(entry: int) -> void:
	var i := _lineup.find_custom(func(x): return x["id"] == entry)
	if i == -1:
		return
	var owner: int = _lineup[i]["owner"]
	_lineup.remove_at(i)
	_turns.erase(owner)
	_turns.append(owner)
	_share_lineup()


func _toggle_queue(order: bool) -> void:
	if not _is_host() or not _can_pick():
		return
	if order:
		_rotation = not _rotation
	else:
		_shared = not _shared
	_share_lineup()


func _share_lineup(to := 0) -> void:
	_sort_lineup()
	var totals := {}
	for p in _participants():
		var id := int(p["id"])
		if _totals.has(id):
			totals[str(id)] = _totals[id]
	var packet := {"lineup": _lineup, "room_name": _room_name, "totals": totals, "shared": _shared,
		"rotation": _rotation, "turns": _turns, "serial": _serial, "vision": 0 if _personal else _vision,
		"personal": _personal, "visions": _visions, "cpus": _cpus}
	# 긴 제목과 이모지가 8곡에 몰려도 서버의 한 메시지 한도(4096자)를 넘지 않는다.
	if JSON.stringify(packet).to_utf16_buffer().size() > 7800:
		packet["lineup"] = _lineup.duplicate(true)
		for c in packet["lineup"]:
			c["title"] = c["title"].left(24)
			c["diff"] = c["diff"].left(12)
			c.erase("artist")
			c.erase("mapper")
	_tell(packet, to)
	_share_diffs(to)
	if to == 0:
		_draw_lineup()


func _read_lineup(d: Dictionary) -> void:
	if int(d.get("from", 0)) != int(_room.get("host", -1)) or _is_host() or not d["lineup"] is Array:
		return
	var songs := []
	var seen := []
	_serial = int(d.get("serial", 0))
	for item in d["lineup"].slice(0, 8):
		var c := _queue_chart(item)
		if c.is_empty():
			continue
		var number := int(item.get("id", songs.size() + 1))
		if number <= 0 or number in seen:
			continue
		seen.append(number)
		_serial = maxi(_serial, number)
		songs.append(c.merged({"id": number, "owner": int(item.get("owner", d["from"]))}))
	_lineup = songs
	_shared = d.get("shared") == true
	_rotation = d.get("rotation") == true
	_turns = []
	if d.get("turns") is Array:
		for owner in d["turns"].slice(0, 8):
			if (owner is float or owner is int) and not int(owner) in _turns:
				_turns.append(int(owner))
	_personal = d.get("personal") == true
	_visions = {}
	if _personal and d.get("visions") is Dictionary:
		for p in _players():
			var id := str(int(p["id"]))
			_visions[id] = _mode_number(d["visions"].get(id), TIMING_BLIND)
	_vision = int(_visions.get(str(_me), 0)) if _personal else _mode_number(d.get("vision"), TIMING_BLIND)
	_cpus = [0, 0, 0]
	if d.get("cpus") is Array:
		for i in mini(3, d["cpus"].size()):
			if _participants().size() < 4:
				_cpus[i] = _mode_number(d["cpus"][i], 4)
	if d.has("vision"):
		_tell({"mode_ok": _mode_key()}, int(d["from"]))
	if _picking == "queue" and not _may_queue(_editing):
		_cancel_pick()
	# 늦게 들어왔을 때는 앞선 판의 합계만 받는다. 내 전적에 다른 사람들의 지난 판은 넣지 않는다.
	if _session.get("games", []).is_empty() and _record.is_empty() and d.get("totals") is Dictionary:
		var prior := {}
		for p in _participants():
			var id := str(int(p["id"]))
			var counts = d["totals"].get(id)
			if _valid_totals(counts):
				prior[id] = counts
		_session["prior"] = prior
		_count_results()
	_room_name = str(d.get("room_name", "")).strip_edges().left(32)
	_draw_lineup()


func _may_queue(entry: int) -> bool:
	if entry == 0:
		return (_is_host() or _shared) and _lineup.size() < 8
	return _lineup.any(func(c): return c["id"] == entry and c["owner"] == _me)


func _play_next() -> void:
	for c in _lineup:
		if _play_entry(c["id"]):
			break


func _play_entry(entry: int) -> bool:
	if not _is_host() or not _can_pick():
		return false
	var i := _lineup.find_custom(func(x): return x["id"] == entry)
	if i < 0:
		return false
	var c: Dictionary = _lineup[i]
	var path := _local_chart(c["hash"], c["size"])
	var owner: int = c["owner"]
	if path == "" and (owner == _me or _player(owner).get("off", true)):
		_ui["queue_note"].text = _t("내 PC에 이 곡이 없어요. 다른 곡을 골라 주세요.")
		return false
	# 신청자만 가진 곡도 선택할 수 있다. 방장도 같은 채보를 내려받은 뒤 시작한다.
	_pending = {"hash": c["hash"], "path": path, "id": entry, "owner": owner}
	var chart := _chart_info(path) if path != "" and _where == LIST_SCENE and _picking == "" else c
	if chart.is_empty():
		_pending = {}
		return false
	_send({"t": "pick", "speed": _speed, "chart": chart})
	return true


func _send_chat() -> void:
	var message := _chat.text.strip_edges()
	if message == "" or not _online or not _joined:
		return
	_chat.clear()
	_add_chat(_me, message)
	_tell({"chat": message})
	_continue_chat.call_deferred()


# 게임의 화면 키보드가 Enter 처리를 마친 뒤에 다시 입력을 받는다.
func _continue_chat() -> void:
	var focus := get_viewport().gui_get_focus_owner()
	if _joined and _chat.is_visible_in_tree() and (focus == null or focus == _chat):
		_chat.grab_focus()
		_chat.edit()


func _add_chat(id: int, message: String) -> void:
	var p := _player(id)
	message = message.replace("\n", " ").replace("\r", " ").strip_edges().left(160)
	if p.is_empty() or message == "":
		return
	if _messages.get_paragraph_count() > 60:
		_messages.remove_paragraph(0)
	_messages.push_color(_color(id))
	_messages.add_text(str(p["name"]) + "   ")
	_messages.pop()
	_messages.add_text(message + "\n")


# ============================================================ 개인 난이도
func _clear_diffs() -> void:
	_variants = {}
	_chosen_info = {}
	_offered = []
	_diff_picks = {}
	_asked_diffs = false
	_audio_id = ""
	_host_audio = ""
	_audio_until = Time.get_ticks_msec() + 3500
	_wait_ready = false
	_checks = {}
	_sent_step = ""
	_ui["diff_menu"].hide()


func _siblings(path: String) -> Array:
	var dir := path.get_base_dir()
	var song: String = _media(path)["names"][1]
	var paths := [path]
	if song == "":
		return paths
	for file in DirAccess.get_files_at(dir):
		if file.get_extension().to_lower() != "enso" or file == path.get_file():
			continue
		var other := dir.path_join(file)
		if _media(other)["names"][1] == song:
			paths.append(other)
	return paths


func _audio_hash(path: String) -> String:
	if path == "":
		return ""
	var song: String = _media(path)["names"][1]
	if song == "":
		return ""
	var audio := path.get_base_dir().path_join(song)
	if FileAccess.file_exists(audio):
		return FileAccess.get_sha256(audio)
	return audio.sha256_text() if audio.begins_with("res://") and ResourceLoader.exists(audio) else ""


func _audio_conflict() -> bool:
	return not _is_host() and _path != "" and _host_audio != "" and _audio_id != _host_audio


func _waiting_audio() -> bool:
	return not _is_host() and _path != "" and _host_audio == "" and Time.get_ticks_msec() < _audio_until


func _audio_tick() -> void:
	if _solo or not _online or _path_hash == "" or _room.get("phase") != "lobby":
		return
	if _audio_conflict():
		_wait_ready = false
		if _ready_said:
			_send_ready(false)
	elif _wait_ready and not _waiting_audio() and _path != "":
		_wait_ready = false
		_toggle_ready()
	var step := "missing" if _path == "" else "ok"
	if _dl.has("bad"):
		step = "error"
	elif _audio_conflict():
		step = "conflict"
	elif _waiting_audio():
		step = "checking"
	elif _path != "" and not _is_host() and _host_audio == "":
		step = "unknown"
	elif _dl.get("from", 0) != 0:
		step = "video" if _dl.get("in", false) else ("level" if _path == "" else "extras")
	if _sent_step != step:
		_sent_step = step
		_tell({"check":step, "base":_path_hash, "audio":_audio_id, "version":VERSION})


func _read_check(d: Dictionary) -> void:
	var id := int(d.get("from", 0))
	if _player(id).is_empty() or d.get("base") != _path_hash or _room.get("phase") != "lobby":
		return
	if d.get("check") == "retry":
		_sent_step = ""
		if _is_host():
			_share_lineup(id)
		return
	_checks[id] = {"step":str(d["check"]), "audio":str(d.get("audio", "")), "version":str(d.get("version", "")).left(16)}


func _check_step(id: int) -> String:
	var info: Dictionary = _checks.get(id, {})
	if id == _me:
		return _sent_step
	if _is_host() and _audio_id != "" and info.get("audio", "") != "" and info["audio"] != _audio_id:
		return "conflict"
	return str(info.get("step", ""))


func _retry_checks() -> void:
	if not _can_pick():
		return
	_sent_step = ""
	_tell({"check":"retry", "base":_path_hash})
	if _path != "":
		_scan_diffs()
	if _is_host():
		_share_lineup()
	if _dl.has("bad") or _path == "":
		_get_stop()
		_find_level()
	elif not _is_host():
		_asked_diffs = false
		_request_extras()


func _repair_audio() -> void:
	if not _can_pick() or not _audio_conflict():
		return
	_wait_ready = false
	_get_stop()
	_preview = {}
	_path = ""
	_audio_id = ""
	_variants = {}
	_send_ready(false)
	_get_level()
	_dl["source"] = int(_room["host"])
	_dl["repair"] = true


func _scan_diffs() -> void:
	_variants = {}
	for path in _siblings(_path):
		var key := FileAccess.get_sha256(path)
		if key != "" and not _variants.has(key):
			_variants[key] = path
	_audio_id = _audio_hash(_path)
	_sent_step = ""
	if _is_host():
		_give.erase(_path_hash)
		_share_diffs()


func _diff_name(id: int) -> String:
	if _diff_picks.has(str(id)):
		return _diff_picks[str(id)][1]
	var chart = _room.get("chart")
	return str(chart.get("diff", "")) if chart is Dictionary else ""


func _play_path() -> String:
	var choice = _diff_picks.get(str(_me))
	return _variants.get(choice[0], "") if choice is Array else _path


func _share_diffs(to := 0) -> void:
	if not _is_host() or _path == "" or _solo:
		return
	var hashes := _variants.keys()
	for i in range(0, hashes.size(), 40):
		_tell({"diff_base": _path_hash, "audio": _audio_id, "hashes": hashes.slice(i, i + 40),
			"more": i > 0, "last": i + 40 >= hashes.size(), "picks": _diff_picks}, to)


func _read_diffs(d: Dictionary) -> void:
	if _is_host() or int(d.get("from", 0)) != int(_room.get("host", -1)) or d["diff_base"] != _path_hash:
		return
	if not d.get("hashes") is Array or not d.get("picks") is Dictionary:
		return
	if d.get("more") != true:
		_offered = []
	for key in d["hashes"].slice(0, 40):
		if key is String and key.length() == 64 and not key in _offered:
			_offered.append(key)
	if d.get("last") != true:
		return
	_host_audio = str(d.get("audio", ""))
	if _audio_conflict():
		# 복구한 사본이 있으면 원본은 그대로 두고 그쪽을 고른다.
		for path in _charts_in(LEVELS):
			if path != _path and _length(path) == _length(_path) and FileAccess.get_sha256(path) == _path_hash and _audio_hash(path) == _host_audio:
				_path = path
				_scan_diffs()
				_show_level()
				break
	var before := _play_path()
	_diff_picks = {}
	for p in _players():
		var id := str(int(p["id"]))
		var choice = d["picks"].get(id)
		if choice is Array and choice.size() == 2 and choice[0] in _offered:
			_diff_picks[id] = [choice[0], str(choice[1]).left(40)]
	_request_extras()
	if before != _play_path():
		_show_level()
	_tell({"mode_ok": _mode_key()}, int(d["from"]))


# 이미 기준 채보가 있어도 다른 난이도만 빠져 있을 수 있다.
func _request_extras() -> void:
	if _asked_diffs or _is_host() or not _path.begins_with(LEVELS + "/") or _host_audio != _audio_id or not _dl.is_empty():
		return
	if _offered.any(func(key): return not _variants.has(key)):
		_asked_diffs = true
		_get_level()
		_dl["source"] = int(_room["host"])


func _diff_keys() -> Array:
	if _is_host():
		return _variants.keys()
	if _audio_id == "" or _audio_id != _host_audio:
		return []
	return _variants.keys().filter(func(key): return key in _offered)


func _request_diff(id: int, base: String, key: String) -> void:
	var p := _player(id)
	if not _is_host() or not _can_pick() or p.is_empty() or p.get("off") or (id != _me and p.get("ready")):
		return
	if base != _path_hash or not _variants.has(key):
		return
	if key == _path_hash:
		_diff_picks.erase(str(id))
	else:
		_diff_picks[str(id)] = [key, str(_variants[key]).get_file().get_basename().lstrip("_").left(40)]
	_confirmed = {}
	_share_diffs()
	if id == _me:
		_show_level()


func _can_choose_diff() -> bool:
	return _can_pick() and (_is_host() or not _ready_on and not _ready_said)


func _choose_diff(key: String) -> void:
	_ui["diff_menu"].hide()
	if not _can_choose_diff() or not key in _diff_keys():
		return
	if _is_host():
		_request_diff(_me, _path_hash, key)
	else:
		_tell({"my_diff": key, "base": _path_hash}, int(_room["host"]))


func _mode_number(value, limit: int) -> int:
	if (value is int or value is float) and value >= 0 and value <= limit and value == int(value):
		return int(value)
	return 0


func _vision_for(id: int) -> int:
	return int(_visions.get(str(id), 0)) if _personal else _vision


func _cpu_name(level: int) -> String:
	return ["", _t("쉬움"), _t("보통"), _t("어려움"), _t("퍼펙트")][level]


func _change_cpu(id: int, remove := false) -> void:
	if not _is_host() or not _can_pick():
		return
	if id == 0:
		if _participants().size() >= 4:
			return
		_cpus[_cpus.find(0)] = 2
	elif id < 0 and id >= -3:
		var slot := -id - 1
		_cpus[slot] = 0 if remove else _cpus[slot] % 4 + 1
	_update_modes(_players().any(func(p): return p.get("ready") == true))


func _vision_names() -> Array:
	return [_t("기본"), _t("여운"), _t("바늘눈"), _t("틈새"), "Timing Blind"]


func _build_diff_menu() -> void:
	var shade := ColorRect.new()
	shade.color = Color("#000000b9")
	shade.hide()
	_layer.add_child(shade)
	_ui["diff_menu"] = shade
	var panel := _surface(shade, 32)
	(panel.get_theme_stylebox("panel") as StyleBoxFlat).bg_color = Color("#101012")
	_ui["diff_panel"] = panel
	var v := _column(panel, 16)
	v.custom_minimum_size.x = 730
	var h := _top(v, _t("내 난이도"))
	_spacer(h)
	_action(h, _t("닫기"), shade.hide)
	_rule(v, RED)
	_text(v, _t("현재 곡과 같은 음원 파일을 쓰는 난이도만 보여요."), 22, MUTED)
	_ui["diff_rows"] = _scroll_list(v)


func _open_diff_menu() -> void:
	if not _can_choose_diff():
		return
	_chat.release_focus()
	var box: VBoxContainer = _ui["diff_rows"]
	_clear_rows(box)
	var keys := _diff_keys()
	for key in keys:
		var path: String = _variants[key]
		var title := path.get_file().get_basename().lstrip("_")
		var notes := _note_times(path).size()
		var desc := _t("노트 %d개") % notes
		if key == _path_hash:
			desc += "   ·   " + _t("방 기준")
		if path == _play_path():
			desc += "   ·   " + _t("선택 중")
		_choice(box, title, desc, _choose_diff.bind(key))
	box.get_parent().custom_minimum_size.y = mini(keys.size(), 5) * 108
	_highlight(box, keys.find(_diff_picks.get(str(_me), [_path_hash])[0]))
	_ui["diff_menu"].show()


func _build_modes() -> void:
	var shade := ColorRect.new()
	shade.color = Color("#000000b9")
	shade.hide()
	_layer.add_child(shade)
	_ui["modes"] = shade
	var panel := _surface(shade, 36)
	(panel.get_theme_stylebox("panel") as StyleBoxFlat).bg_color = Color("#101012")
	_ui["mode_panel"] = panel
	var v := _column(panel, 20)
	v.custom_minimum_size.x = 920
	var row := _top(v, _t("플레이 모드"))
	_spacer(row)
	_action(row, _t("닫기"), shade.hide)
	_rule(v, RED)
	row = _row(v)
	_text(row, _t("노트와 도형이 보이는 구간"), 24, MUTED)
	_spacer(row)
	_ui["policy"] = _action(row, "", _toggle_policy)
	row = _row(v)
	_ui["visions"] = row
	var names := _vision_names()
	for i in names.size():
		var button := _action(row, names[i], _select_vision.bind(i))
		_grow(button)
		button.custom_minimum_size.y = 66
	var track := Control.new()
	track.custom_minimum_size.y = 108
	track.draw.connect(_draw_track.bind(track))
	v.add_child(track)
	_ui["track"] = track
	_ui["vision_desc"] = _text(v, "", 23)
	_rule(v)
	row = _row(v)
	_ui["rate_row"] = row
	_text(row, _t("배속"), 25)
	_ui["rate_toggle"] = _action(row, "", _toggle_rate)
	_spacer(row)
	for rate in [0.75, 1.0, 1.25, 1.5]:
		_action(row, "%.2fx" % rate, _preview_speed.bind(rate))
	_ui["minus"] = _action(row, "−", _set_speed.bind(-1))
	_ui["rate_value"] = _text(row, "", 29)
	_ui["rate_value"].custom_minimum_size.x = 96
	_ui["rate_value"].horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_ui["plus"] = _action(row, "+", _set_speed.bind(1))
	_rule(v)
	row = _row(v)
	_ui["normal"] = _action(row, _t("모두 초기화"), _normal_play)
	_spacer(row)
	_ui["mode_hint"] = _text(row, "", 20, MUTED)
	_ui["apply"] = _action(row, _t("적용"), _apply_modes, true)
	_ui["apply"].custom_minimum_size.x = 155


func _can_choose_mode() -> bool:
	return _can_pick() and (_is_host() or _personal and not _ready_on and not _ready_said)


func _open_modes() -> void:
	if not _can_choose_mode():
		return
	_chat.release_focus()
	_draft_personal = _personal
	_ui["modes"].show()
	_ui["rate_row"].visible = _is_host()
	_ui["policy"].visible = _is_host() and not _solo
	_mode_hint()
	_select_vision(_vision)
	_preview_speed(_speed)


func _toggle_policy() -> void:
	_draft_personal = not _draft_personal
	_mode_hint()


func _mode_hint() -> void:
	_ui["policy"].text = _t("각자 선택") if _draft_personal else _t("같은 모드")
	var hint := _t("모두에게 적용되며 준비가 풀려요.")
	if _solo:
		hint = _t("연습할 시야와 배속을 골라 주세요.")
	elif not _is_host():
		hint = _t("내 시야만 바뀌어요. 방 배속은 %.2fx예요.") % _speed
	elif _draft_personal:
		hint = _t("시야는 각자 고르고 배속은 모두 같아요.")
	_ui["mode_hint"].text = hint


func _select_vision(i: int) -> void:
	_draft_vision = i
	_highlight(_ui["visions"], i)
	_ui["track"].queue_redraw()
	_ui["vision_desc"].text = [_t("노트와 도형이 처음부터 끝까지 보여요."),
		_t("판정선까지 3분의 1이 남으면 완전히 사라져요."),
		_t("판정 원 앞 40%가 보여요. 배속을 올리면 더 멀리 보여요."),
		_t("레인 가운데를 지나는 동안만 보여요. 박자를 기억하세요."),
		_t("위쪽 타이밍 노트만 숨겨요. 아래 도형과 판정 원은 그대로 보여요.")][i]


# 빠른 곡에서도 판정 원에 닿기 전에 도형을 읽을 시간을 준다.
func _window_size(speed: float) -> float:
	return clampf(0.40 * speed, 0.40, 0.65)


func _draw_track(track: Control) -> void:
	var w := track.size.x
	track.draw_rect(Rect2(0, 0, w, 108), Color("#080809"))
	var white := Color("#eeeeee")
	track.draw_circle(Vector2(58, 36), 22, white, false, 3.0, true)
	for i in 12:
		var t := i / 12.0
		var alpha := 1.0
		match _draft_vision:
			1: alpha = smoothstep(0.333, 0.60, t)
			2: alpha = 1.0 - smoothstep(_window_size(_draft_speed) - 0.08, _window_size(_draft_speed), t)
			3: alpha = smoothstep(0.23, 0.32, t) * (1.0 - smoothstep(0.62, 0.71, t))
		var x := 58.0 + (w - 58.0) * t
		var tint := Color(COLORS[i % 4], alpha)
		if _draft_vision != TIMING_BLIND:
			track.draw_circle(Vector2(x, 36), 16, tint, true, -1.0, true)
		track.draw_rect(Rect2(x - 18, 67, 36, 27), Color(white, 0.13 * alpha))
		track.draw_line(Vector2(x - 9, 81), Vector2(x + 9, 81), Color(white, alpha), 3.0, true)


func _normal_play() -> void:
	_select_vision(0)
	if _is_host():
		_preview_speed(1.0)


func _toggle_rate() -> void:
	_preview_speed(_boost if is_equal_approx(_draft_speed, 1.0) else 1.0)


func _set_speed(step: int) -> void:
	_preview_speed(clampf(snappedf(_draft_speed + step * 0.05, 0.05), 0.5, 2.0))


func _preview_speed(rate: float) -> void:
	_draft_speed = rate
	_ui["track"].queue_redraw()
	var on := not is_equal_approx(rate, 1.0)
	if on:
		_boost = rate
	_ui["rate_toggle"].text = _t("켜짐") if on else _t("꺼짐")
	_ui["rate_value"].text = "%.2fx" % rate
	_ui["minus"].disabled = rate <= 0.5
	_ui["plus"].disabled = rate >= 2.0


func _apply_modes() -> void:
	_ui["modes"].hide()
	if not _can_choose_mode():
		return
	if not _is_host():
		if _vision != _draft_vision:
			_tell({"my_vision": _draft_vision}, int(_room["host"]))
		return
	var reset := _personal != _draft_personal or not is_equal_approx(_speed, _draft_speed)
	if not reset and _vision == _draft_vision:
		return
	if _personal != _draft_personal:
		_visions = {}
	_personal = _draft_personal
	_vision = _draft_vision
	if _personal:
		_visions[str(_me)] = _vision
	_speed = _draft_speed
	_update_modes(reset or not _personal)


func _request_vision(id: int, choice) -> void:
	var p := _player(id)
	if not _is_host() or id == _me or p.is_empty() or p.get("ready") or p.get("off"):
		return
	if not _personal or _room.get("phase") != "lobby" or not (choice is int or choice is float):
		return
	if _mode_number(choice, TIMING_BLIND) != choice or _vision_for(id) == int(choice):
		return
	_visions[str(id)] = int(choice)
	_update_modes(false)


func _update_modes(reset: bool) -> void:
	_confirmed = {}
	_ui["start"].disabled = true
	if reset and _room.get("chart") is Dictionary:
		_pending = {"hash": _path_hash, "mode": true}
		_send({"t": "pick", "speed": _speed, "chart": _room["chart"]})
	_share_lineup()


# 모두가 같은 참가자·시야·컴퓨터를 확인한 뒤 시작한다. 공통 모드는 0.8.0과 같은 답을 쓴다.
func _mode_key() -> String:
	if not _personal and _cpus.count(0) == 3 and _diff_picks.is_empty():
		return str(_vision)
	var modes := _players().map(func(p): return [int(p["id"]), _vision_for(int(p["id"]))])
	if not _diff_picks.is_empty():
		return JSON.stringify([_personal, modes, _cpus, _path_hash, _diff_picks])
	return JSON.stringify([_personal, modes, _cpus])


func _same_mode() -> bool:
	if not _is_host():
		return true
	if _diff_picks.is_empty() and _cpus.count(0) == 3 and not _players().any(func(p): return _vision_for(int(p["id"])) != 0):
		return true
	var key := _mode_key()
	for p in _players():
		var id := int(p["id"])
		if id != _me and _confirmed.get(id) != key:
			return false
	return true


func _toggle_ready() -> void:
	if _path == "":
		_get_stop()
		_find_level()                  # 그사이에 레벨을 가져왔을 수도 있다
	if _play_path() == "":
		return
	if _ready_on:
		_wait_ready = false
		_send_ready(false)
		return
	if _waiting_audio():
		_wait_ready = true
		return
	_audio_id = _audio_hash(_path)
	if not _audio_conflict() and _audio_id != "":
		_send_ready(true)


func _start_ready() -> void:
	if _is_host() and _can_pick() and _all_ready() and _room["chart"]["hash"] == _path_hash:
		var current := _audio_hash(_path)
		if current == "" or current != _audio_id:
			_scan_diffs()
			return
		_send({"t": "start"})


func _all_ready() -> bool:
	if not _pending.is_empty() or not _same_mode() or not (_room.get("chart") is Dictionary) or _players().is_empty() or _play_path() == "":
		return false
	for p in _players():
		if int(p.get("id", 0)) != _me and (not bool(p.get("ready", false)) or bool(p.get("off", false)) or _check_step(int(p["id"])) in ["conflict", "checking", "missing", "level"]):
			return false
	return true


func _call(o, m: String, default):
	return o.call(m) if o != null and o.has_method(m) else default


# ============================================================ 레벨 보내기 (가진 사람)
# 없는 사람이 목록을 부탁하고(ask), 조각을 하나씩 부탁하면(ask + f, o, n) 그만큼 보낸다. 서버는 넘기기만 한다.
# 대기 중 다음 한 곡의 목록만 확인한다. 재생 중에는 파일을 읽지 않는다.
func _preview_tick() -> void:
	if _solo or not _online or _run != 0 or _room.get("phase") != "lobby":
		return
	if _lineup.is_empty() or _lineup[0]["hash"] == _path_hash:
		_preview = {}
		return
	var first: Dictionary = _lineup[0]
	var owner := int(first["owner"])
	if _preview.get("hash") != first["hash"] or _preview.get("owner") != owner or _preview.get("id") != first["id"]:
		_ticket += 1
		_preview = {"hash":first["hash"], "owner":owner, "id":first["id"], "ticket":_ticket, "at":Time.get_ticks_msec()+350}
	if not _dl.is_empty() or not _pending.is_empty() or not _preview.has("at") or Time.get_ticks_msec() < _preview["at"]:
		return
	if _player(owner).get("off", true):
		return
	_preview.erase("at")
	if _local_chart(first["hash"], first["size"]) != "":
		_preview["local"] = true
	elif owner != _me:
		_tell({"peek":true, "ticket":_preview["ticket"], "hash":first["hash"]}, owner)


func _read_preview(d: Dictionary) -> void:
	if _solo or _run != 0 or _room.get("phase") != "lobby" or _lineup.is_empty():
		return
	var first: Dictionary = _lineup[0]
	var who := int(d.get("from", 0))
	if d.get("hash") != first["hash"] or _player(who).is_empty():
		return
	if d.has("files"):
		if not d.has("ticket") or first["id"] != _preview.get("id") or _preview.get("hash") != first["hash"]:
			return
		if who == first["owner"] and _collect_list(_preview, d) and not d["files"].is_empty() and d.has("name") and d.has("late"):
			_preview["list"] = {"from":who, "hash":first["hash"], "files":d["files"], "name":d["name"], "late":d["late"]}
		return
	if first["owner"] != _me or int(d.get("ticket", 0)) <= 0:
		return
	var hash: String = first["hash"]
	if not _give.has(hash):
		var path := _local_chart(hash, first["size"])
		if path == "":
			return
		_give[hash] = _list_files(path)
	_send_list(who, hash, _give[hash], int(d["ticket"]), true)


func _on_ask(d: Dictionary) -> void:
	if _run != 0 and _where != WIN_SCENE:   # 결과를 보는 동안에는 다음 곡을 보낼 수 있다
		return
	var hash := str(d.get("hash", ""))
	var to := int(d.get("from", 0))
	if not _give.has(hash) and hash == _path_hash and _path != "":
		_give[hash] = _list_files(_path)
	if d.has("f") and _give.has(hash):
		if _queue.size() < 256:
			_queue.append([to, hash, int(d["f"]), int(d.get("o", 0)), int(d.get("n", 0))])
		return
	_send_list(to, hash, _give.get(hash, {}), int(d.get("ticket", 0)))


# 4096자 제한 안에서 파일 번호와 영상 시작 번호는 전체 목록 기준으로 유지한다.
func _send_list(to: int, hash: String, g: Dictionary, ticket: int, peek := false) -> void:
	var part := {"hash": hash, "name": g.get("name", ""), "files": [], "late": g.get("late", 0)}
	if ticket > 0:
		part.merge({"ticket": ticket, "page": 0})
	if peek:
		part["peek"] = true
	for f in g.get("files", []):
		part["files"].append(f)
		if JSON.stringify(part).to_utf16_buffer().size() > 7800:
			part["files"].pop_back()
			if ticket == 0:
				break
			_tell(part, to)
			part["page"] += 1
			part["files"] = [f]
	if ticket > 0:
		part["last"] = true
	_tell(part, to)


func _collect_list(state: Dictionary, d: Dictionary) -> bool:
	if not d.has("ticket"):
		return not state.has("parts")
	if d.get("ticket") != state.get("ticket") or not d.get("files") is Array:
		return false
	if d.get("page") == 0:
		state["parts"] = []
		state["page"] = 0
		state["peer"] = d.get("from")
	if not state.has("parts") or d.get("page") != state["page"] or d.get("from") != state["peer"]:
		return false
	state["parts"].append_array(d["files"])
	state["page"] += 1
	if not d.get("last"):
		return false
	d["files"] = state["parts"]
	state.erase("parts")
	return true


# 보낼 파일 [이름, 크기, sha256]: 채보, 같은 노래를 쓰는 다른 난이도, 배경, 노래, 그리고 late 번째부터 영상
func _list_files(path: String) -> Dictionary:
	var dir := path.get_base_dir()
	if not dir.begins_with(LEVELS + "/"):
		return {}
	var files := []
	var videos := []
	var seen := {}
	for other in _siblings(path):
		var media: Array = _media(other)["names"]
		var main := [_entry(dir, str(other).get_file())]
		var late := []
		for n in media:
			if n == "" or seen.has(n) or not _safe(n) or not FileAccess.file_exists(dir.path_join(n)):
				continue
			if n == media[2]:
				late.append(_entry(dir, n))
			else:
				main.append(_entry(dir, n))
		for n in media:
			seen[n] = true
		files.append_array(main)
		videos.append_array(late)
	return {"name": dir.get_file(), "dir": dir, "files": files + videos, "late": files.size()}


func _entry(dir: String, n: String) -> Array:
	return [n, _length(dir.path_join(n)), FileAccess.get_sha256(dir.path_join(n))]


func _give_tick() -> void:
	var left := 8
	while left > 0 and _online and (_run == 0 or _where == WIN_SCENE) and not _queue.is_empty() and _ws.get_current_outbound_buffered_amount() < CHUNK * 2:
		left -= 1
		var q: Array = _queue.pop_front()
		var g: Dictionary = _give.get(q[1], {})
		var files: Array = g.get("files", [])
		if q[2] < 0 or q[2] >= files.size():
			continue
		var f := FileAccess.open(str(g["dir"]).path_join(str(files[q[2]][0])), FileAccess.READ)
		if f == null:
			_give.erase(q[1])          # 파일이 바뀌었다 → 목록부터 다시
			continue
		f.seek(q[3])
		var raw := PackedByteArray()
		raw.resize(16)
		raw.encode_u32(0, q[0])
		raw.encode_u32(4, q[2])
		raw.encode_u32(8, q[3])
		raw.encode_u32(12, _tag(q[1]))
		raw.append_array(f.get_buffer(mini(q[4], CHUNK)))
		_ws.put_packet(raw)


func _tag(hash: String) -> int:
	return hash.left(8).hex_to_int()


func _length(path: String) -> int:
	var f := FileAccess.open(path, FileAccess.READ)
	return int(f.get_length()) if f != null else 0


# 채보가 쓰는 파일: names = [배경, 노래, 영상] (레벨 폴더 기준 이름, 없으면 ""), song = 노래가 있다, all = 다 있다
func _media(path: String) -> Dictionary:
	var dir := path.get_base_dir()
	var meta = load(PARSER).parse_metadata(path) if ResourceLoader.exists(PARSER) else {}
	var out := {"names": [], "song": true, "all": true}
	for k in ["bg", "song", "video_bg"]:
		var v := str(meta.get(k, "")).replace("\\", "/")
		var full := v if v.begins_with("user://") or v.begins_with("res://") or v == "" else dir.path_join(v)
		full = full.simplify_path()
		if not full.begins_with(dir + "/"):
			out["names"].append("")
			continue
		out["names"].append(full.substr(dir.length() + 1))
		if not FileAccess.file_exists(full) and not (full.begins_with("res://") and ResourceLoader.exists(full)):
			out["all"] = false
			out["song"] = out["song"] and k != "song"
	return out


# ============================================================ 레벨 받기 (없는 사람)
# _dl: hash, from(보내는 사람, 0 이면 목록을 부탁하는 중), all(파일들), need(받을 파일들), k(부탁하는 중인 파일),
#       fly(부탁하고 아직 안 온 크기), win(한꺼번에 부탁할 크기), times(부탁한 시각들), at(마지막으로 받은 시각), tries
func _get_level() -> void:
	if str(_dl.get("hash", "")) == _path_hash and not _dl.has("bad"):
		return
	_get_stop()
	_dl = {"hash": _path_hash, "from": 0, "next": 0, "tries": 0, "need": [], "all": []}
	_stage = "list"
	if _path == "" and _preview.get("hash") == _path_hash and _preview.has("list") and not _player(_preview["owner"]).get("off", true):
		_dl["cached"] = _preview["list"]
		_preview = {}


func _get_stop() -> void:
	# 목록을 다시 읽을 때 마지막 조각까지 파일 길이에 반영돼야 한다.
	_close_parts()
	_dl = {}


func _close_parts() -> void:
	for f in _dl.get("need", []):
		if f.get("file") is FileAccess:
			f["file"].close()
			f["file"] = null


func _get_bad(why: String) -> void:
	_close_parts()
	_stage = "error"
	_log("get: " + why)
	_dl = {"hash": _dl["hash"], "bad": true}


func _get_tick() -> void:
	if _dl.is_empty() or _dl.has("bad"):
		return
	var now := Time.get_ticks_msec()
	if not _online or (_run != 0 and _where != WIN_SCENE) or str(_room.get("phase", "lobby")) != "lobby":
		_dl["at"] = now - 6000        # 돌아오면 곧 다시 부탁한다
		return
	if _dl["from"] == 0:
		if _dl.has("cached"):
			var manifest: Dictionary = _dl["cached"]
			_dl.erase("cached")
			_on_files(manifest)
			return
		if now >= _dl["next"]:
			_dl["next"] = now + 6000
			_dl["tries"] += 1
			var source := int(_room.get("host", 0)) if _dl.get("repair") else int(_dl.get("source", 0))
			_dl.erase("source")
			_ticket += 1
			_dl["ticket"] = _ticket
			_dl.erase("parts")
			_send({"t": "ask", "hash": _dl["hash"], "ticket": _ticket, "to": source})
		return
	if _dl["fly"] > 0 and now - _dl["at"] > 8000:
		_get_again()
	var need: Array = _dl["need"]
	# 곡을 먼저 다 받고 영상은 반 초 분량만 앞서 부탁한다. 시작 신호가 영상 뒤에 밀리면 안 된다.
	var limit: int = _dl["win"]
	var chunk := CHUNK
	if _path != "":
		limit = clampi(int(_dl["rate"] * 0.5), 65536, limit) if _dl["rate"] > 0 else CHUNK
		chunk = mini(CHUNK, limit >> 2)
	while _dl["from"] != 0 and _dl["fly"] < limit and _dl["k"] < need.size():
		var f: Dictionary = need[_dl["k"]]
		if f["late"] and not _dl.get("in", false):
			break
		var n := mini(chunk, f["size"] - f["asked"])
		if n <= 0:
			_dl["k"] += 1
			continue
		_send({"t": "ask", "to": _dl["from"], "hash": _dl["hash"], "f": f["i"], "o": f["asked"], "n": n})
		f["asked"] += n
		_dl["fly"] += n
		_dl["times"].append(now)


# 부탁한 것이 안 온다 → 받은 데부터 다시. 여러 번 안 되면 목록부터 다시 (다른 사람이 줄 수도 있다)
func _get_again() -> void:
	if int(_dl.get("from", 0)) == 0:
		return
	_retries += 1
	_close_parts()
	for f in _dl["need"]:
		f["asked"] = f["got"]
	_dl.merge({"k": 0, "fly": 0, "win": MIN_WINDOW, "times": [], "at": Time.get_ticks_msec(), "tries": _dl["tries"] + 1}, true)
	_dl.erase("base")
	_reset_rate()
	if _dl["tries"] % 4 == 0:
		_dl.merge({"from": 0, "next": 0}, true)


func _on_files(d: Dictionary) -> void:
	if _dl.is_empty() or _dl.has("bad") or str(d.get("hash", "")) != _dl["hash"]:
		return
	if _dl["from"] != 0 or not _collect_list(_dl, d):
		return
	var list = d.get("files")
	var from := int(d.get("from", 0))
	if from == 0 or not (list is Array) or list.is_empty():     # 보낼 사람이 없거나 잠깐 끊겼다 → 조금 뒤에 다시
		_dl.merge({"from": 0, "next": Time.get_ticks_msec() + 2000 * mini(_dl["tries"], 5)}, true)
		return
	var name := _clean(str(d.get("name", "")))
	var home := _path.get_base_dir() if _path != "" else ""     # 영상만 빠진 레벨이면 그 폴더에 채운다
	var all := []
	var need := []
	var big := 0
	var ok := false
	if home != "":
		name = home.get_file()
	# 긴 목록에서 파일마다 똑같은 20곳을 확인하면 채팅까지 기다리게 된다.
	var folders := []
	if home != "":
		folders.append(home)
	for j in 20:
		var folder := _folder(name, j)
		if folder != home and DirAccess.dir_exists_absolute(folder):
			folders.append(folder)
	for i in list.size():
		var x = list[i]
		if not (x is Array) or x.size() < 3 or not _safe(str(x[0])) or int(x[1]) <= 0:
			continue
		if home != "" and str(x[0]).get_extension().to_lower() == "enso" and str(x[2]) != _path_hash and not str(x[2]) in _offered:
			continue
		var f := {"i": i, "n": str(x[0]), "size": int(x[1]), "sha": str(x[2]), "late": i >= int(d.get("late", 999)), "got": 0, "asked": 0}
		if f["late"] and f["size"] > MAX_VIDEO:
			continue
		f["src"] = _find_same(folders, f)
		if not f["late"]:
			big += f["size"]
			ok = ok or f["sha"] == _dl["hash"] and f["n"].get_extension().to_lower() == "enso"
		all.append(f)
		if f["src"] == "":
			f["part"] = TMP_DIR.path_join(("%s|%s|%d|%s" % [_path_hash, f["n"], f["size"], f["sha"]]).sha256_text())
			# 옛 버전이 해시를 보내지 않은 영상은 처음부터 받는다.
			if f["sha"] != "" and FileAccess.file_exists(f["part"]) and _length(f["part"]) <= f["size"]:
				f["got"] = _length(f["part"])
			f["asked"] = f["got"]
			need.append(f)
	if not ok or big > MAX_LEVEL:
		_get_bad("can not use this list")
		return
	DirAccess.make_dir_recursive_absolute(TMP_DIR)
	_dl.merge({"from": from, "name": name, "dir": "", "all": all, "need": need, "k": 0, "fly": 0, "win": MIN_WINDOW,
		"times": [], "at": Time.get_ticks_msec(), "tries": 0, "tag": _tag(_dl["hash"]), "p": -1}, true)
	_dl.erase("base")
	_reset_rate()
	_log("get %s: %d of %d files" % [name, need.size(), all.size()])
	_get_step()


func _on_chunk(raw: PackedByteArray) -> void:
	if int(_dl.get("from", 0)) == 0 or raw.size() <= 16 or raw.decode_u32(12) != _dl["tag"]:
		return
	var now := Time.get_ticks_msec()
	var n := raw.size() - 16
	var f = null
	for x in _dl["need"]:
		if x["i"] == int(raw.decode_u32(4)):
			f = x
	if f == null or int(raw.decode_u32(8)) != f["got"] or f["got"] + n > f["asked"]:     # 다시 부탁하기 전에 오던 것
		return
	_dl["fly"] = maxi(0, _dl["fly"] - n)
	if not (f.get("file") is FileAccess):
		f["file"] = FileAccess.open(f["part"], FileAccess.READ_WRITE if f["got"] > 0 else FileAccess.WRITE)
		if f["file"] == null:
			_get_bad("can not write")
			return
		f["file"].seek(f["got"])
	if not f["file"].store_buffer(raw.slice(16)):
		_get_bad("write failed")
		return
	f["got"] += n
	if f["got"] >= f["size"]:
		f["file"].close()
		f["file"] = null
	var took: int = now - int(_dl["times"].pop_front()) if not _dl["times"].is_empty() else 0
	_dl["base"] = mini(took, int(_dl.get("base", took)))       # 안 밀릴 때 걸리는 시간
	if took - _dl["base"] < 80:        # 안 밀리면 더 많이, 밀리면 적게 부탁한다. 줄이 길면 시작 신호도 늦게 온다
		_dl["win"] = mini(_dl["win"] + CHUNK, WINDOW)
	elif took - _dl["base"] > 250:
		_dl["win"] = maxi(_dl["win"] - CHUNK, MIN_WINDOW)
	_dl["bytes"] += n
	_bytes_received += n
	var elapsed := now - int(_dl["since"])
	if elapsed >= 500 or (_dl["fly"] == 0 and elapsed > 0):
		var rate := float(_dl["bytes"]) * 1000 / elapsed
		_dl["rate"] = lerpf(_dl["rate"], rate, 0.4) if _dl["rate"] > 0 else rate
		_last_rate = roundi(_dl["rate"])
		_dl["since"] = now
		_dl["bytes"] = 0
	_dl["at"] = now
	_dl["tries"] = 0
	_get_step()


func _reset_rate() -> void:
	_dl.merge({"rate": 0.0, "since": Time.get_ticks_msec(), "bytes": 0}, true)


# 다 받은 만큼 레벨 폴더에 넣는다. 영상은 나중에 와도 된다.
func _get_step() -> void:
	var main_left := false
	var late_left := false
	for f in _dl["need"]:
		if f["got"] < f["size"]:
			main_left = main_left or not f["late"]
			late_left = late_left or f["late"]
	if _path == "":
		var p := int(_get_percent())
		if p != _dl["p"] and (p - int(_dl["p"]) >= 3 or p == 100):
			_dl["p"] = p
			_send({"t": "get", "p": p})
	if main_left:
		_stage = "level" if _path == "" else "extras"
		return
	if not _dl.has("in"):
		if not _install(false):
			return
		_dl["in"] = true
		if _dl["rate"] > 0 and _dl["p"] == 100:
			_log("get: playable, %.0f KiB/s" % (_dl["rate"] / 1024))
	_stage = "video" if late_left else "complete"
	if not late_left and _install(true):
		_log("get: done")
		_dl = {}
		_request_extras()


func _get_percent() -> float:
	var got := 0
	var size := 0
	var video := bool(_dl.get("in", false))
	for f in _dl.get("need", []):
		if f["late"] == video:
			got += f["got"]
			size += f["size"]
	return 100.0 * got / size if size > 0 else 0.0


# 이름과 길이가 같아도 다른 영상일 수 있다.
func _find_same(folders: Array, f: Dictionary) -> String:
	for dir: String in folders:
		var path := dir.path_join(f["n"])
		if _is_same(path, f):
			return path
	return ""


func _is_same(path: String, f: Dictionary) -> bool:
	return f["sha"] != "" and FileAccess.file_exists(path) and _length(path) == f["size"] and FileAccess.get_sha256(path) == f["sha"]


func _folder(name: String, i: int) -> String:
	return LEVELS.path_join(name + ("" if i == 0 else (" (multi)" if i == 1 else " (multi %d)" % i)))


# 넣을 폴더. 원래 갖고 있던 파일은 절대 안 덮어쓴다: 내용이 다른 파일이 있으면 옆에 새 폴더를 만든다.
# 전에 같이 하기로 받아서 그대로인 파일만 새 것으로 바꾼다 (방장이 채보를 고칠 때마다 폴더가 늘지 않게).
func _pick_folder(files: Array) -> String:
	var got: Dictionary = cfg.get("got", {})
	for i in 20:
		var dir := _folder(_dl["name"], i)
		var mine: Dictionary = got.get(dir.get_file(), {})
		var ok := true
		for f in files:
			var p: String = dir.path_join(f["n"])
			if FileAccess.file_exists(p) and not _is_same(p, f) and (p.get_extension().to_lower() != "enso" or not mine.has(f["n"]) or str(mine[f["n"]]) != _sign(p)):
				ok = false
				break
		if ok:
			return dir
	var i := 20
	while DirAccess.dir_exists_absolute(_folder(_dl["name"], i)):
		i += 1
	return _folder(_dl["name"], i)


func _sign(path: String) -> String:
	return FileAccess.get_sha256(path)


func _install(late: bool) -> bool:
	var files: Array = _dl["all"].filter(func(f): return f["late"] == late)
	for f in files:
		if f["src"] == "" and f["sha"] != "" and FileAccess.get_sha256(f["part"]) != f["sha"]:
			_log("get: broken " + f["n"])
			DirAccess.remove_absolute(f["part"])
			_dl.merge({"from": 0, "next": Time.get_ticks_msec() + 1000, "broken": int(_dl.get("broken", 0)) + 1}, true)
			if _dl["broken"] > 3:
				_get_bad("broken files")
			return false
	if _dl["dir"] == "":
		_dl["dir"] = _pick_folder(_dl["all"])
	var dir: String = _dl["dir"]
	var got: Dictionary = cfg.get("got", {})
	var mine: Dictionary = got.get(dir.get_file(), {})
	for f in files:
		var to: String = dir.path_join(f["n"])
		# 폴더를 고른 뒤 영상이 도착하기 전에도 원본이 바뀔 수 있다.
		if FileAccess.file_exists(to):
			if _is_same(to, f):
				continue
			if to.get_extension().to_lower() != "enso" or not mine.has(f["n"]) or mine[f["n"]] != _sign(to):
				_get_bad("destination changed")
				return false
		DirAccess.make_dir_recursive_absolute(to.get_base_dir())
		var from: String = f["src"] if f["src"] != "" else f["part"]
		var err := DirAccess.copy_absolute(from, to) if f["src"] != "" else DirAccess.rename_absolute(from, to)
		if err != OK and f["src"] == "":
			err = DirAccess.copy_absolute(from, to)
		if err != OK:
			_get_bad("can not put %s (%d)" % [f["n"], err])
			return false
		f["src"] = to
		mine[f["n"]] = f["sha"] if f["sha"] != "" else _sign(to)
	got[dir.get_file()] = mine
	cfg["got"] = got
	_save_cfg()
	if not late and (_path == "" or _path.get_base_dir() != dir):
		for f in files:
			if f["sha"] == _dl["hash"]:
				_path = dir.path_join(f["n"])
		_scan_diffs()
		_send_ready(false)
		_show_level(true)
		_call_me()
	elif not late and _path != "":
		_scan_diffs()
	return true


# 폴더·파일 이름으로 쓸 수 없는 글자를 게임과 똑같이 바꾼다
func _clean(s: String) -> String:
	for c in ["/", "\\", ":", "*", "?", "\"", "<", ">", "|"]:
		s = s.replace(c, "_")
	s = s.strip_edges().rstrip(". ").left(150)
	if s.get_slice(".", 0).to_upper() in ["CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "LPT1", "LPT2", "LPT3"]:
		s = "_" + s
	return s if s != "" else "level"


# 레벨 폴더 안의 채보·노래·그림·영상 파일 이름만 받는다
func _safe(rel: String) -> bool:
	if not (rel.get_extension().to_lower() in MEDIA) or rel.length() > 200:
		return false
	for part in rel.split("/"):
		if part != _clean(part):
			return false
	return true


func _clean_tmp() -> void:             # 하루 넘게 안 이어 받은 조각은 지운다
	if DirAccess.dir_exists_absolute(TMP_DIR):
		for f in DirAccess.get_files_at(TMP_DIR):
			if Time.get_unix_time_from_system() - FileAccess.get_modified_time(TMP_DIR.path_join(f)) > 86400:
				DirAccess.remove_absolute(TMP_DIR.path_join(f))


# ============================================================ 경기
func _start_match(run: int) -> void:
	_load_run = 0
	if run == _run:                    # 다시 연결돼서 한 번 더 온 것
		return
	var can_load := _where == LIST_SCENE or _solo and _where == WIN_SCENE
	var path := _play_path()
	var choice = _diff_picks.get(str(_me))
	if not _is_host() and _host_audio != "" and _audio_hash(path) != _host_audio:
		_send_done({"run": run, "quit": true})
		return
	if choice != null and (path == "" or FileAccess.get_sha256(path) != choice[0] or _media(path)["names"][1] != _media(_path)["names"][1]):
		_send_done({"run": run, "quit": true})
		return
	var chart = load(LOADER).load_chart(path) if path != "" and can_load else null
	if chart == null or chart.is_empty():
		_send_done({"run": run, "quit": true})
		return
	_run = run
	_report_run = run
	_begin_record(run)
	_advance = true
	_return_at = 0
	_row_me = _me
	_hold = true
	_go_srv = 0.0
	_frames = 0
	_sent_loaded = false
	_last_done = {}
	_last_score = ""
	_next_score = 0
	_rank = []
	_queue = []
	_ask.visible = false
	_scores = {}
	for p in _participants():
		_scores[int(p["id"])] = {"name": str(p["name"]), "s": 1000000, "c": 0, "a": 100.0, "state": "playing", "off": false}
	var video := str(_call(chart, "get_video_background", ""))
	if video.begins_with("user://") and not FileAccess.file_exists(video):
		chart.get("metadata").erase("video_bg")        # 영상을 아직 못 받았으면 배경 그림으로
	_set_mods()
	_begin_cpu(chart)
	_skip_members = _record["ids"].filter(func(id): return id > 0)
	_split = false
	_last_prepare = 0
	_cancel_until = 0
	_restart_votes = []
	_reset_skip()
	_rest_index = -1
	_base_notes = PackedInt32Array()
	if not _cpu_play.is_empty():
		_base_notes = PackedInt32Array(_note_times(_path))
	var focus := get_viewport().gui_get_focus_owner()
	if focus != null:
		focus.release_focus()
	if not DisplayServer.window_is_focused():
		DisplayServer.window_move_to_foreground()
	_log("match %d" % run)
	_sync_clock(6)
	get_tree().change_scene_to_file(GAME_SCENE)


# 모두 같은 조건: 방장이 고른 배속, 자동 플레이 끔, 체력이 0 이어도 끝까지 (감점 없음)
func _set_mods() -> void:
	var m := get_node_or_null("/root/Mods")
	if m == null:
		return
	if _old_mods.is_empty():
		for k in ["autoplay", "no_fail", "speed_enabled", "song_speed", "score_multiplier"]:
			_old_mods[k] = m.get(k)
	var speed := float(_room.get("speed", 1.0))
	m.set("autoplay", false)
	m.set("no_fail", false)
	m.set("speed_enabled", not is_equal_approx(speed, 1.0))
	m.set("song_speed", speed)
	if m.has_method("recompute_score_multiplier"):
		m.call("recompute_score_multiplier")
	m.set("no_fail", true)


func _restore_mods() -> void:
	var m := get_node_or_null("/root/Mods")
	if m != null:
		for k in _old_mods:
			m.set(k, _old_mods[k])
	_old_mods = {}


func _watch_scene() -> void:
	var s := get_tree().current_scene
	var id := s.get_instance_id()
	if id == _scene_id:
		return
	_scene_id = id
	var before := _where
	_where = s.scene_file_path
	_list_mode = -1
	_picking = ""
	_acc = null
	_receptor = null
	_animator = null
	_mask = null
	_gate = Vector2.ZERO
	if _where == GAME_SCENE and _run != 0 and _hold:
		_enter_match(s)
		return
	if before == GAME_SCENE and _run != 0:
		if _where == WIN_SCENE:
			_finish()
		else:                          # 게임의 다른 길로 나갔다
			_quit_match()
	elif _where == GAME_SCENE and before == WIN_SCENE:
		_run = 0                       # 결과 화면의 '다시 하기' 는 혼자 치기
	if _where != WIN_SCENE and _where != GAME_SCENE:
		_run = 0
	if not _old_mods.is_empty() and _run == 0 or _where == WIN_SCENE:
		_restore_mods()
	if _where != LIST_SCENE and _ready_on and _run == 0:
		_send_ready(false)
	if _where == LIST_SCENE and _joined:
		_show_level.call_deferred()


func _find(s: Node, n: String) -> Node:
	if s == null:
		return null
	var x := s.get_node_or_null("%" + n)
	return x if x != null else s.find_child(n, true, false)


# 판정 원과 그리는 영역은 그대로 두고, 움직이는 노트와 도형에만 투명도를 준다.
const LANE_MASK := """
shader_type canvas_item;
uniform int sight;
uniform vec2 gate;
uniform float reach;
void fragment() {
	float x = SCREEN_UV.x;
	float origin = (gate.x + gate.y) * 0.5;
	float distance_left = (x - origin) / max(1.0 - origin, 0.001);
	float opacity = 1.0;
	if (sight == 1) {
		opacity = smoothstep(0.333, 0.60, distance_left);
	} else if (sight == 2) {
		opacity = smoothstep(gate.x, gate.x + 0.004, x) * (1.0 - smoothstep(reach - 0.08, reach, distance_left));
	} else if (sight == 3) {
		opacity = smoothstep(0.23, 0.32, distance_left) * (1.0 - smoothstep(0.62, 0.71, distance_left));
	}
	COLOR.a *= opacity;
}
"""


func _mask_lane(node: Node) -> void:
	if node is CanvasItem and node.material == null:
		node.material = _mask
	if not node.child_entered_tree.is_connected(_mask_lane):
		node.child_entered_tree.connect(_mask_lane)
	for child in node.get_children():
		_mask_lane(child)


func _fit_mask() -> void:
	if _mask == null or not is_instance_valid(_receptor) or not _receptor is Control:
		return
	var target := _receptor as Control
	var width := get_viewport().get_visible_rect().size.x
	if width <= 0.0:
		return
	var transform := target.get_global_transform_with_canvas()
	var edges := Vector2(transform.origin.x, (transform * Vector2(target.size.x, 0)).x) / width
	if edges != _gate:
		_gate = edges
		_mask.set_shader_parameter("gate", edges)


func _enter_match(s: Node) -> void:
	_acc = _find(s, "accuracy_manager")
	_receptor = _find(s, "beat_receptor")
	_animator = _find(s, "animator") as AnimationPlayer
	var lane := _find(s, "note_column")
	if _vision == TIMING_BLIND:
		# 도형과 판정 원은 다른 노드다. 입력과 판정은 계속 처리하게 둔다.
		var beats := _find(s, "beat_column") as CanvasItem
		if beats != null:
			beats.modulate.a = 0.0
	elif _vision != 0 and lane != null and _receptor is Control:
		_mask = ShaderMaterial.new()
		var shader := Shader.new()
		shader.code = LANE_MASK
		_mask.shader = shader
		_mask.set_shader_parameter("sight", _vision)
		_mask.set_shader_parameter("reach", _window_size(float(_room.get("speed", 1.0))))
		_fit_mask()
		_mask_lane(lane)
	var pause := s.find_child("PauseScreen", true, false)
	if pause != null:                  # 같이 치는 중에는 일시정지가 없다
		pause.set_process_unhandled_input(false)
	if _animator != null and _hold:
		_animator.pause()              # 다 모일 때까지 시작 애니메이션에서 멈춰 둔다


func _watch_match() -> void:
	_fit_mask()
	var now := Time.get_ticks_msec()
	if _hold:
		_frames += 1
		if not _sent_loaded and _frames > 10 and _game_loaded():
			_sent_loaded = true
			_hold_at = now
			_sync_clock(4)
			_send({"t": "loaded", "run": _run})
		var alone := _sent_loaded and (not _want or not _online and now - maxi(_off_at, _hold_at) > ALONE_MS)
		if alone or _go_srv > 0.0 and _clock() >= _go_srv - _offset:
			_log("start %s, %.0f ms late" % ["alone" if alone else "together", _clock() - _go_srv + _offset if _go_srv > 0.0 else 0.0])
			_hold = false
			if is_instance_valid(_animator):
				_animator.play()
		return
	_watch_skip()
	if not is_instance_valid(_acc) or now < _next_score:
		return
	_next_score = now + SCORE_MS
	var m := _measure()
	var key := "%d/%d/%.2f" % [m["s"], m["c"], m["a"]]
	if key == _last_score:
		return
	_last_score = key
	_put_score(_row_me, m)
	_send({"t": "score", "run": _run, "s": m["s"], "c": m["c"], "a": m["a"]})


# ============================================================ 구간 건너뛰기
func _note_times(path: String) -> Array:
	var times := []
	for line in FileAccess.get_file_as_string(path).split("\n"):
		var t := line.strip_edges()
		if t.begins_with("@"):
			times.append(roundi(t.substr(1).strip_edges().to_float()))
	times.sort()
	return times


func _gaps(times: Array, end: int) -> Array:
	var spans := []
	if times.is_empty():
		return spans
	var last := 0
	for t in times:
		if t - last >= GAP_MS:
			spans.append(Vector2i(last, t))
		last = maxi(last, t)
	if end - last >= GAP_MS:
		spans.append(Vector2i(last, end))
	return spans


func _find_rests(end: int) -> void:
	var chart = _global("current_chart")
	var times := []
	if chart != null and chart.has_method("note_time"):
		for i in chart.note_count():
			times.append(roundi(chart.note_time(i)))
	else:
		times = _note_times(_play_path())
	# 플리커 도중이나 컴퓨터가 치는 노트 위로 뛰어넘지 않는다.
	if not _cpu_play.is_empty() and _path != _play_path():
		times.append_array(Array(_base_notes))
	var flickers := false
	for line in FileAccess.get_file_as_string(_play_path()).split("\n"):
		var t := line.strip_edges()
		if t.begins_with("{"):
			flickers = t == "{flickers}"
		elif flickers and t.begins_with("#"):
			var parts := t.substr(1).replace("\t", " ").split(" ", false)
			if parts.size() >= 3 and parts[0].is_valid_float():
				var start := roundi(parts[0].to_float())
				var duration := roundi(parts[2].get_slice(",", 1).to_float())
				var stop := clampi(start + duration, start, maxi(start, end))
				for at in range(start, stop, GAP_MS - 1):
					times.append(at)
				times.append(stop)
	times.sort()
	_rests = _gaps(times, end)
	_rest_index = 0


func _reset_skip() -> void:
	_reservation = {}
	_windows = {}
	_local_rest = Vector2i.ZERO
	_offer = Vector2i.ZERO
	_votes = []
	_voted = false
	_jump_at = 0
	_ui["skip"].hide()


func _skip_speed() -> float:
	return float(_record.get("speed", 1.0))


func _skip_target() -> int:
	return _offer.y - maxi(2000, roundi(2000.0 * _skip_speed()))


func _watch_skip() -> void:
	if _split:
		return
	_check_landing()
	if _split:
		return
	var bgm := get_node_or_null("/root/BgMusic") as AudioStreamPlayer
	if bgm == null or not bgm.playing or bgm.stream == null:
		_ui["skip"].hide()
		return
	if _rest_index < 0:
		_find_rests(roundi(bgm.stream.get_length() * 1000.0))
	if _rests.is_empty():
		return
	if not _online or _skip_members.any(func(id): return _player(id).get("off", true) or _player(id).get("state") == "quit" or _scores[id]["state"] == "quit"):
		if _reservation.get("committed"):
			_warn_split()
		_reset_skip()
		return
	var pos := roundi(bgm.get_playback_position() * 1000.0)
	while _rest_index < _rests.size() and pos >= _rests[_rest_index].y:
		_rest_index += 1
	var span := Vector2i.ZERO
	if _rest_index < _rests.size() and pos >= _rests[_rest_index].x + 350:
		span = _rests[_rest_index]
	if span != _local_rest:
		_local_rest = span
		_offer = Vector2i.ZERO
		_votes = []
		_voted = false
		_jump_at = 0
		if span != Vector2i.ZERO:
			if _is_host():
				_windows[_me] = span
				_offer_skip()
			else:
				_tell({"skip": "window2", "run": _run, "lo": span.x, "hi": span.y}, int(_room["host"]))
	var button := _ui["skip"] as Button
	button.visible = not _ask.visible and _offer != Vector2i.ZERO and pos < _skip_target() - 1100 * _skip_speed()
	if _jump_at > 0:
		var late := roundi(_clock() + _offset) - _jump_at
		if late >= 0:
			var target := _skip_target() + roundi(late * _skip_speed())
			var safe := pos < target and target < _offer.y - 1000 * _skip_speed()
			if safe:
				_seek_together(bgm, target / 1000.0)
			_skip_log("jump" if safe else "missed", late, target)
			if not _reservation.is_empty():
				_reservation["outcomes"][_me] = safe
				_skip_signal("outcome", 0, safe)
			_offer = Vector2i.ZERO
			_jump_at = 0
			button.hide()
			return
	if not button.visible and not _ask.visible and Time.get_ticks_msec() < _cancel_until:
		button.visible = true
		button.text = _t("응답이 늦어 스킵을 취소했어요.")
		button.disabled = true
		return
	if button.visible:
		var seconds := ceili((_skip_target() - pos) / (1000.0 * _skip_speed()))
		var action := _t("찬성 완료") if _voted else _t("건너뛰기")
		if _jump_at > 0:
			action = _t("곧 건너뛰어요")
		elif not _reservation.is_empty():
			action = _t("응답 확인 중")
		button.text = "%s   ·   %s   ·   %d/%d" % [action, _t("%d초") % seconds, _votes.size(), _skip_members.size()]
		if not _voted:
			button.text += "    [Space]"
		button.disabled = _voted


func _seek_together(bgm: AudioStreamPlayer, target: float) -> void:
	bgm.seek(target)
	var video := _find(get_tree().current_scene, "VideoStreamPlayer")
	if video != null and video.has_method("is_playing") and video.call("is_playing"):
		video.set("stream_position", target)
	_log("skip %d to %.3f" % [_run, target])


func _offer_skip() -> void:
	var span := _local_rest
	for id in _skip_members:
		if not _windows.has(id):
			return
		span.x = maxi(span.x, _windows[id].x)
		span.y = mini(span.y, _windows[id].y)
	if span.y - span.x < GAP_MS or span == _offer:
		return
	_offer = span
	_votes = []
	_voted = false
	_jump_at = 0
	_share_votes()


# 전원 동의와 실행 예약을 분리한다. 늦은 답은 이미 취소한 예약을 살릴 수 없다.
func _share_votes() -> void:
	var full := _votes.size() == _skip_members.size()
	if full and _skip_members.size() == 1:
		_jump_at = roundi(_clock() + _offset)
		return
	if full:
		_reserve(roundi(_clock() + _offset) + SKIP_SYNC_MS)
		if not _can_reserve(_last_prepare):
			_cancel_reservation()
			return
	_tell({"skip":"offer", "run":_run, "lo":_offer.x, "hi":_offer.y, "votes":_votes, "prepare":_reservation.get("at", 0)})


func _can_reserve(at: int) -> bool:
	var wait := at - roundi(_clock() + _offset)
	var bgm := get_node_or_null("/root/BgMusic") as AudioStreamPlayer
	if wait < 250 or wait > SKIP_SYNC_MS + 500 or bgm == null or not bgm.playing:
		return false
	var pos := roundi(bgm.get_playback_position() * 1000.0)
	return pos >= _offer.x and pos + wait * _skip_speed() < _skip_target()


func _reserve(at: int) -> void:
	_last_prepare = at
	_skip_log("prepare", 0, _skip_target())
	_reservation = {"at":at, "span":_offer, "acks":[_me], "outcomes":{}, "committed":false}


func _skip_signal(kind: String, to := 0, moved := false) -> void:
	var span: Vector2i = _reservation["span"]
	_tell({"skip":kind, "run":_run, "lo":span.x, "hi":span.y, "at":_reservation["at"], "moved":moved}, to)


func _cancel_reservation() -> void:
	if _is_host():
		_skip_signal("cancel")
	_offer = Vector2i.ZERO
	_reservation = {}
	_jump_at = 0
	_ui["skip"].hide()
	_cancel_until = Time.get_ticks_msec() + 1800
	_skip_log("cancel")


func _check_landing() -> void:
	if _reservation.is_empty():
		return
	var remaining := int(_reservation["at"]) - roundi(_clock() + _offset)
	if not _reservation["committed"]:
		if remaining < (250 if _is_host() else -1500):
			_cancel_reservation()
		return
	var results: Dictionary = _reservation["outcomes"]
	if results.size() == _skip_members.size() or remaining < -2000:
		if results.size() != _skip_members.size() or results.values().has(false):
			_warn_split()
		else:
			_reservation = {}


func _warn_split() -> void:
	if _split:
		return
	_split = true
	_tell({"skip":"split", "run":_run, "at":_last_prepare})
	_skip_log("split")
	_reset_skip()


func _restart_vote() -> void:
	if not _split or _me in _restart_votes or not _online:
		return
	_restart_votes.append(_me)
	_tell({"skip":"restart", "run":_run, "at":_last_prepare})
	_restart_if_agreed()


func _restart_if_agreed() -> void:
	if _restart_votes.size() == _skip_members.size():
		_advance = false
		_return_at = 0
		_go_list()


func _reservation_signal(d: Dictionary, id: int, span: Vector2i) -> void:
	if _reservation.get("span") != span or d.get("at") != _reservation.get("at"):
		return
	var at := int(_reservation["at"])
	if d["skip"] == "outcome" and d.get("moved") is bool:
		_reservation["outcomes"][id] = d["moved"]
		if not _reservation["committed"] and d["moved"]:
			_warn_split()
		return
	if _reservation["committed"]:
		return
	if _is_host():
		if d["skip"] != "ack" or id in _reservation["acks"] or at - roundi(_clock() + _offset) < 250:
			return
		_reservation["acks"].append(id)
		if _reservation["acks"].size() == _skip_members.size():
			_jump_at = at
			_skip_log("commit", 0, _skip_target())
			_reservation["committed"] = true
			_skip_signal("commit")
	elif id == int(_room["host"]):
		if d["skip"] == "cancel":
			_cancel_reservation()
		elif d["skip"] == "commit" and _voted and span == _offer:
			_reservation["committed"] = true
			_skip_log("commit", 0, _skip_target())
			_jump_at = at


func _skip_log(event: String, delay := 0, position := 0) -> void:
	_skip_events.append({"event":event, "run":_run, "server_ms":roundi(_clock()+_offset), "late_ms":delay, "target_ms":position})
	if _skip_events.size() > 24:
		_skip_events.pop_front()


func _vote_skip() -> void:
	if _voted or not _ui["skip"].visible or _offer == Vector2i.ZERO or _ask.visible:
		return
	_voted = true
	if _is_host():
		_votes.append(_me)
		_share_votes()
	else:
		_tell({"skip": "yes", "run": _run, "lo": _offer.x, "hi": _offer.y}, int(_room["host"]))


func _on_skip(d: Dictionary) -> void:
	var id := int(d.get("from", 0))
	if _run == 0 or _where != GAME_SCENE or d.get("run") != _run or not id in _skip_members or id == _me:
		return
	if d["skip"] in ["restart", "split"] and (_last_prepare == 0 or d.get("at") != _last_prepare):
		return
	if d["skip"] == "restart":
		if _split and not id in _restart_votes:
			_restart_votes.append(id)
			_restart_if_agreed()
		return
	if d["skip"] == "split" and _voted:
		_warn_split()
		return
	if _split or not _online:
		return
	if not (d.get("lo") is float or d.get("lo") is int) or not (d.get("hi") is float or d.get("hi") is int):
		return
	var span := Vector2i(int(d["lo"]), int(d["hi"]))
	if span.x < 0 or span.y - span.x < GAP_MS:
		return
	if d["skip"] in ["ack", "commit", "cancel", "outcome"]:
		_reservation_signal(d, id, span)
		return
	if _is_host():
		if d["skip"] == "window2":
			_windows[id] = span
			_offer_skip()
		elif d["skip"] == "yes" and span == _offer and not id in _votes:
			_votes.append(id)
			_share_votes()
	elif d["skip"] == "offer" and id == int(_room["host"]) and d.get("votes") is Array:
		if span.x < _local_rest.x or span.y > _local_rest.y:
			return
		if _offer != span:
			_voted = false
		_offer = span
		_votes = _skip_members.filter(func(who): return d["votes"].any(func(v): return v == who))
		if _voted and _votes.size() == _skip_members.size() and _reservation.is_empty():
			var at := int(d.get("prepare", 0))
			if at <= _last_prepare:
				return
			_reserve(at)
			if _can_reserve(at):
				_skip_signal("ack", id)
			else:
				_cancel_reservation()


func _game_loaded() -> bool:
	var bgm := get_node_or_null("/root/BgMusic") as AudioStreamPlayer
	return bgm != null and bgm.stream != null


# 지금까지 나온 노트만으로 계산한 점수. 게임 공식과 같은 식이라 마지막 노트까지 치면 클리어 화면 점수와 같다.
func _measure() -> Dictionary:
	var acc := float(_acc.get("avg_accuracy"))
	var best := int(_acc.get("max_combo"))
	var bonus = _acc.get("bonus_score")
	var total := 0
	var counts = _acc.get("counts")
	if counts is Dictionary:
		for k in counts:
			total += int(counts[k])
	var n := _judged()
	if n < 0:
		n = total
	var chart = _global("current_chart")
	n = mini(n, int(_call(chart, "note_count", n)))
	if total == 0:
		acc = 100.0
	if not _cpu_play.is_empty():
		var bgm := get_node_or_null("/root/BgMusic") as AudioStreamPlayer
		if bgm != null and bgm.playing and not _base_notes.is_empty():
			_step_cpu(_base_notes.bsearch(roundi(bgm.get_playback_position() * 1000), false))
		else:
			_step_cpu(n)
	var s := _score_value(acc, best, n, int(bonus) if bonus != null else 0, _multiplier())
	return {"s": s, "c": int(_acc.get("combo")), "a": acc}


func _multiplier() -> float:
	var m := get_node_or_null("/root/Mods")
	var mult = m.get("score_multiplier") if m != null else null
	return float(mult) if mult != null else 1.0


func _score_value(acc: float, best: int, n: int, bonus: int, mult: float) -> int:
	var ratio := clampf(float(best) / float(n), 0.0, 1.0) if n > 0 else 1.0
	return roundi((int(1000000 * (acc / 100.0 * 0.3 + ratio * 0.7)) + bonus) * mult)


# 같은 곡·판·자리에서 같은 난수가 나오므로 통신 시각과 화면 속도가 달라도 컴퓨터 점수는 같다.
func _begin_cpu(chart) -> void:
	_cpu_play = {}
	var notes := int(_record["chart"].get("notes", _call(chart, "note_count", 0)))
	for key in _record["cpu"]:
		var id := int(key)
		var rng := RandomNumberGenerator.new()
		rng.seed = hash("%s/%d/%d" % [_path_hash, _run, id])
		_cpu_play[id] = {"rng": rng, "level": _record["cpu"][key], "mult": _multiplier(),
			"notes": notes, "played": 0, "best": 0, "n": [0, 0, 0, 0]}


# PERFECT, OK, BAD의 누적 확률. 나머지는 MISS. 사람의 입력과 판정에는 관여하지 않는다.
const CPU_ODDS := [[55.0, 82.0, 93.0], [79.0, 95.0, 98.0], [95.0, 99.4, 99.9], [100.0, 100.0, 100.0]]


func _step_cpu(judged: int, finish := false) -> void:
	for id in _cpu_play:
		var bot: Dictionary = _cpu_play[id]
		var score: Dictionary = _scores[id]
		var n := int(bot["notes"]) if finish else mini(judged, bot["notes"])
		if n <= int(bot["played"]) and not finish:
			continue
		var odds: Array = CPU_ODDS[bot["level"] - 1]
		var counts: Array = bot["n"]
		var rng: RandomNumberGenerator = bot["rng"]
		while bot["played"] < n:
			var roll := rng.randf() * 100.0
			var k := 0 if roll <= odds[0] else (1 if roll <= odds[1] else (2 if roll <= odds[2] else 3))
			counts[k] += 1
			score["c"] = 0 if k == 3 else score["c"] + 1
			bot["best"] = maxi(bot["best"], score["c"])
			bot["played"] += 1
		score["a"] = 100.0 * (counts[0] + counts[1] * 0.6667 + counts[2] * 0.3334) / maxi(n, 1)
		score["s"] = _score_value(score["a"], bot["best"], n, 0, bot["mult"])
		if finish:
			score["c"] = bot["best"]
			score["state"] = "done"
			score["n"] = counts
			_record["detail"][str(id)] = {"n": counts}


func _with_cpu(run: int, humans: Array) -> Array:
	if run != int(_record.get("run", 0)) or _record.get("cpu", {}).is_empty():
		return humans
	var rows := humans.duplicate()
	if not _cpu_play.is_empty():
		var completed := humans.any(func(p): return p.get("state") == "done")
		if completed:
			_step_cpu(0, true)
		for id in _cpu_play:
			var x: Dictionary = _scores[id]
			rows.append({"id": id, "name": x["name"], "state": "done" if completed else "quit",
				"s": x["s"], "c": x["c"], "a": x["a"]})
	else:
		# 게임 재시작 뒤 늦게 도착한 순위에는 이미 저장한 컴퓨터 기록을 합친다.
		rows.append_array(_record["rank"].filter(func(r): return int(r["id"]) < 0))
	for i in range(humans.size(), rows.size()):
		var cpu: Dictionary = rows[i]
		if cpu["state"] != "done":
			continue
		var j := i
		while j > 0:
			var other: Dictionary = rows[j - 1]
			if other["state"] == "done" and (other["s"] > cpu["s"] or other["s"] == cpu["s"] and other["a"] >= cpu["a"]):
				break
			rows[j] = other
			j -= 1
		rows[j] = cpu
	return rows


# 판정이 끝난 노트 수 (데드존·플리커 같은 감점은 안 센다). 모르면 -1.
func _judged() -> int:
	if not is_instance_valid(_receptor):
		return -1
	var pool = _receptor.get("_pool")
	var cur = _receptor.get("_cursor")
	if not (pool is Array) or typeof(cur) != TYPE_INT:
		return -1
	var bgm := get_node_or_null("/root/BgMusic") as AudioStreamPlayer
	var limit := (bgm.get_playback_position() if bgm != null else 0.0) + 2.0
	var n := int(cur)
	var i := n
	while i < pool.size():
		var node = pool[i]
		if not is_instance_valid(node):
			n += 1
		elif node.has_method("is_judged") and bool(node.call("is_judged")):
			n += 1
		elif float(node.get("hit_time")) > limit:
			break
		i += 1
	return n


func _global(key: String):
	var g := get_node_or_null("/root/Global")
	return g.get(key) if g != null else null


func _put_score(id: int, d: Dictionary) -> void:
	if not _scores.has(id):
		return
	var x: Dictionary = _scores[id]
	x["s"] = int(d.get("s", x["s"]))
	x["c"] = int(d.get("c", x["c"]))
	x["a"] = float(d.get("a", x["a"]))
	if d.get("n") is Array and d["n"].size() == JUDGES.size():
		x["n"] = d["n"].map(func(v): return int(v))
		x["dp"] = float(d.get("dp", 0))
	if d.has("state"):
		x["state"] = str(d["state"])


func _on_score(d: Dictionary) -> void:
	if int(d.get("id", 0)) != _row_me:
		_put_score(int(d.get("id", 0)), d)


func _send_done(d: Dictionary) -> void:
	_last_done = d
	d["t"] = "done"
	_send(d)


# 서버가 모르는 것은 상대에게 바로 말한다 (서버는 "files" 를 읽지 않고 그대로 넘겨준다)
func _tell(d: Dictionary, to := 0) -> void:
	for p in _players():
		var id := int(p["id"])
		if id != _me and (to == 0 or to == id):
			_send(d.merged({"t": "files", "to": id}, true))


# 판정 수와 DP. 그때 끊겨 있던 사람은 돌아와서 물어본다 (want).
func _tell_detail(to := 0) -> void:
	if _last_done.has("n"):
		_tell(_last_done, to)


func _on_detail(d: Dictionary) -> void:
	var id := int(d.get("from", 0))
	var run := int(d.get("run", 0))
	if id == _me or not _valid_detail(d):
		return
	if run == _run:
		_put_score(id, {"n": d["n"], "dp": d["dp"]})
	_record_detail(run, id, d)


func _finish() -> void:
	_ask.visible = false
	_step_cpu(0, true)
	_rank_at = Time.get_ticks_msec() + int(RESULT_SECONDS * 1000.0)
	var d := {"s": int(_global("result_score")), "c": int(_global("result_combo")), "a": float(_global("result_accuracy"))}
	var counts = _global("result_counts")
	var dp = _global("result_pp")
	if counts is Dictionary and dp != null:
		d["n"] = range(JUDGES.size()).map(func(kind): return int(counts.get(kind, 0)))
		d["dp"] = snappedf(float(dp), 0.1)
	_put_score(_row_me, d)
	_record_detail(_run, _row_me, d)
	_scores[_row_me]["state"] = "done"
	d["run"] = _run
	_send_done(d)
	_tell_detail()


func _quit_match() -> void:
	if _run != 0 and _last_done.is_empty():
		_send_done({"run": _run, "quit": true})
	_ask.visible = false
	_run = 0
	_hold = false


func _go_list() -> void:
	_quit_match()
	_open = true
	get_tree().change_scene_to_file(LIST_SCENE)


# ============================================================ 방별 전적
func _room_title() -> String:
	if _solo:
		return _t("혼자 연습") + ("  /  " + _room_name if _room_name != "" else "")
	var host := _player(int(_room.get("host", 0)))
	return _room_name if _room_name != "" else _t("%s의 방") % str(host.get("name", ""))


func _open_session(back: bool) -> void:
	if back and not _session.is_empty():
		return
	_save_failed = false
	_report_run = 0
	_retries = 0
	_bytes_received = 0
	_last_rate = 0
	_stage = "idle"
	_skip_events = []
	_last_done = {}
	_session = _read_session(str(cfg.get("session", ""))) if back else {}
	_record = {}
	if _session.is_empty():
		var key := int(Time.get_unix_time_from_system() * 1000000)
		while FileAccess.file_exists(HISTORY.path_join(str(key) + ".json")):
			key += 1
		cfg["session"] = str(key)
		_session = {"at": Time.get_datetime_string_from_system(false, true).left(16), "games": []}
	else:
		_record = _session["games"].back()
		_room_name = str(_session.get("name", ""))
	_count_results()


func _read_session(key: String) -> Dictionary:
	var path := HISTORY.path_join(key + ".json")
	if not key.is_valid_int() or not FileAccess.file_exists(path):
		return {}
	var json := JSON.new()
	if json.parse(FileAccess.get_file_as_string(path)) != OK:
		return {}
	var data = json.data
	if not data is Dictionary or not data.get("games") is Array or data["games"].is_empty():
		return {}
	if not data.get("prior", {}) is Dictionary:
		return {}
	for counts in data.get("prior", {}).values():
		if not _valid_totals(counts):
			return {}
	for game in data["games"]:
		if not game is Dictionary or not game.get("chart") is Dictionary or not game.get("rank") is Array or not game.get("detail") is Dictionary:
			return {}
		if not game.get("run") is float or not game.get("ids") is Array or game["rank"].is_empty():
			return {}
		if not game["rank"].all(func(r): return r is Dictionary and r.get("id") is float):
			return {}
		if not game.get("diffs", {}) is Dictionary or not game.get("chart_notes", {}) is Dictionary:
			return {}
		if not game.get("visions", {}) is Dictionary or not game.get("cpu", {}) is Dictionary:
			return {}
		if not game["detail"].keys().all(func(k): return game["detail"][k] is Dictionary and _valid_detail(game["detail"][k], int(k) < 0)):
			return {}
	return data


func _write_session() -> bool:
	if DirAccess.make_dir_recursive_absolute(HISTORY) != OK:
		return false
	var path := HISTORY.path_join(str(cfg["session"]) + ".json")
	var f := FileAccess.open(path + ".tmp", FileAccess.WRITE)
	if f == null or not f.store_string(JSON.stringify(_session)):
		return false
	f.flush()
	if f.get_error() != OK:
		return false
	f.close()
	return DirAccess.rename_absolute(path + ".tmp", path) == OK


func _begin_record(run: int) -> void:
	if _session["games"].is_empty():
		_session["name"] = _room_name
		_session["title"] = _room_title()
	_record = {"run": run, "vision": _vision, "personal": _personal, "visions": {}, "cpu": {}, "diffs": {},
		"chart": _room["chart"].duplicate(), "speed": _room.get("speed", 1.0), "rank": [], "detail": {}, "ids": []}
	_record["chart_notes"] = {}
	var counts := {}
	for p in _participants():
		var id := int(p["id"])
		var key: String = _diff_picks.get(str(id), [_path_hash])[0]
		if not counts.has(key):
			var path: String = _variants.get(key, "")
			counts[key] = _note_times(path).size() if path != "" else 0
		_record["chart_notes"][str(id)] = counts[key]
		_record["ids"].append(id)
		_record["diffs"][str(id)] = _diff_name(id)
		if id < 0:
			_record["cpu"][str(id)] = p["level"]
		else:
			_record["visions"][str(id)] = _vision_for(id)
	_record["mixed"] = counts.size() > 1


func _valid_totals(counts) -> bool:
	return counts is Array and counts.size() == 7 and counts.all(func(n): return n is float and n >= 0 and n <= 100000 and n == int(n))


func _valid_detail(d: Dictionary, cpu := false) -> bool:
	var counts = d.get("n")
	var dp = d.get("dp")
	return counts is Array and counts.size() == JUDGES.size() and (cpu or (dp is float or dp is int) and is_finite(dp)) and \
		counts.all(func(n): return (n is float or n is int) and n >= 0 and n <= 10000000 and n == int(n))


func _record_detail(run: int, id: int, d: Dictionary) -> void:
	if run <= 0 or not _valid_detail(d):
		return
	var game := _record
	if int(game.get("run", 0)) != run:
		game = {}
		for old in _session.get("games", []):
			if int(old["run"]) == run:
				game = old
				break
	if not game.get("ids", []).any(func(x): return int(x) == id):
		return
	var detail := {"n": d["n"].map(func(n): return int(n)), "dp": float(d["dp"])}
	if game["detail"].get(str(id)) == detail:
		return
	game["detail"][str(id)] = detail
	if not game["rank"].is_empty():
		_save_results()


func _record_rank(run: int, rank: Array) -> void:
	if run <= 0 or run != int(_record.get("run", 0)) or rank.is_empty():
		return
	if _record["rank"].is_empty():
		_session["games"].append(_record)
	_record["rank"] = rank.duplicate(true)
	_save_results()


func _save_results() -> void:
	_count_results()
	if _is_host():
		for p in _players():
			var id := int(p["id"])
			if not _record["ids"].any(func(n): return int(n) == id):
				_share_lineup(id)
	_save_failed = not _write_session()
	if _save_failed:
		_log("history write failed")


func _full_combo(r: Dictionary, detail: Dictionary) -> bool:
	if not _valid_detail(detail, int(r.get("id", 0)) < 0) or r.get("state") != "done":
		return false
	var n: Array = detail["n"]
	return int(n[3]) == 0 and int(r.get("c", 0)) > 0 and int(r["c"]) == int(n[0] + n[1] + n[2])


# 순위가 다시 오거나 판정 수가 뒤늦게 와도 같은 판은 한 번만 센다.
func _count_results() -> void:
	_totals = {}
	for id in _session.get("prior", {}):
		_totals[int(id)] = _session["prior"][id].map(func(n): return int(n))
	for game in _session["games"]:
		var place := 0
		for r in game["rank"]:
			if r.get("state") != "done" or r.get("gone", false):
				continue
			var id := int(r["id"])
			if not _totals.has(id):
				_totals[id] = [0, 0, 0, 0, 0, 0, 0]
			var counts: Array = _totals[id]
			if place < 4:
				counts[place] += 1
			place += 1
			if _full_combo(r, game["detail"].get(str(id), {})):
				counts[4] += 1
			var acc := float(r.get("a", 0))
			if acc >= GRADES["ss"]:
				counts[6] += 1
			elif acc >= GRADES["s"]:
				counts[5] += 1


func _input(event: InputEvent) -> void:
	if _where == LIST_SCENE and (_open or _joined) and event.is_action_pressed("ui_cancel"):
		var focus := get_viewport().gui_get_focus_owner()
		if _ui["report"].visible:
			_ui["report"].hide()
		elif focus is LineEdit:
			focus.release_focus()
		elif _ui["modes"].visible:
			_ui["modes"].hide()
		elif _ui["diff_menu"].visible:
			_ui["diff_menu"].hide()
		elif _history.visible:
			_history.hide()
		elif _picking != "":
			_cancel_pick()
		elif not _joined:
			_close_menu()
		get_viewport().set_input_as_handled()
		return
	if _run == 0 or _where != GAME_SCENE:
		return
	if event is InputEventKey and event.keycode == KEY_SPACE and _ui["skip"].visible and not _ask.visible:
		if event.pressed and not event.echo:
			_vote_skip()
		get_viewport().set_input_as_handled()
		return
	if (InputMap.has_action("pause") and event.is_action_pressed("pause")) or event.is_action_pressed("ui_cancel"):
		_ask.visible = not _ask.visible
		get_viewport().set_input_as_handled()


# ============================================================ 화면
# 공유할 수 있는 숫자와 정해진 상태값만 담고 원본 로그와 방 정보는 읽지 않는다.
func _open_report() -> void:
	var data := {"multiplayer":VERSION, "game":_game_version(), "godot":Engine.get_version_info()["string"],
		"platform":OS.get_name(), "round":_report_run, "stage":_stage, "retries":_retries,
		"received_bytes":_bytes_received, "last_bytes_per_second":_last_rate,
		"clock_offset_ms":roundi(_clock() + _offset - Time.get_unix_time_from_system() * 1000) if not _samples.is_empty() else 0,
		"rtt_ms":roundi(_samples.back()[0] * 2) if not _samples.is_empty() else 0,
		"skips":_skip_events}
	_ui["report_data"].text = JSON.stringify(data, "  ")
	_ui["folder"].hide()
	_ui["save_report"].disabled = false
	_ui["report_status"].text = _t("표시된 내용만 이 PC에 저장합니다. 자동 전송하지 않습니다.")
	_ui["report"].show()


func _save_report() -> void:
	var folder := "user://enso_multi_reports"
	if DirAccess.make_dir_recursive_absolute(folder) == OK:
		var path := folder.path_join("ENSO-%d.json" % int(Time.get_unix_time_from_system() * 1000000))
		var file := FileAccess.open(path, FileAccess.WRITE)
		if file != null and file.store_string(_ui["report_data"].text):
			file.flush()
			if file.get_error() == OK:
				file.close()
				_ui["report_status"].text = _t("저장 완료") + "  ·  " + path.get_file()
				_ui["save_report"].disabled = true
				_ui["folder"].show()
				return
	_ui["report_status"].text = _t("진단 파일을 저장하지 못했어요.")


func _build_report() -> void:
	var shade := ColorRect.new()
	shade.color = Color("#000000b9")
	shade.hide()
	_layer.add_child(shade)
	_ui["report"] = shade
	var panel := _surface(shade, 32)
	(panel.get_theme_stylebox("panel") as StyleBoxFlat).bg_color = Color("#101012")
	_ui["report_panel"] = panel
	var v := _column(panel, 16)
	v.custom_minimum_size.x = 830
	var h := _top(v, _t("진단 보고서"))
	_spacer(h)
	_action(h, _t("닫기"), shade.hide)
	_rule(v, RED)
	var preview := TextEdit.new()
	preview.editable = false
	preview.add_theme_color_override("font_readonly_color", Color("#e4e4ec"))
	preview.custom_minimum_size = Vector2(820, 480)
	preview.add_theme_font_size_override("font_size", 20)
	v.add_child(preview)
	_ui["report_data"] = preview
	_ui["report_status"] = _text(v, "", 20, MUTED)
	h = _row(v)
	_ui["folder"] = _action(h, _t("폴더 열기"), func(): OS.shell_open(ProjectSettings.globalize_path("user://enso_multi_reports")))
	_spacer(h)
	_ui["save_report"] = _action(h, _t("파일로 저장"), _save_report, true)


func _build_ui() -> void:
	var fallback := SystemFont.new()
	fallback.font_names = PackedStringArray(["Malgun Gothic", "맑은 고딕", "Noto Sans CJK KR", "Noto Sans KR", "sans-serif"])
	_font = fallback
	var skin := get_node_or_null("/root/SkinManager")
	if skin != null:
		_theme = skin.get("default_theme") as Theme
		var base := skin.get("base_font") as Font
		if base != null:
			# 게임에서 쓰는 원본을 바꾸지 않고 한글만 보충한다.
			var font := FontVariation.new()
			font.base_font = base
			font.fallbacks = [fallback]
			_font = font
	_logo = load(LOGO) if ResourceLoader.exists(LOGO) else null
	_layer = CanvasLayer.new()
	_layer.layer = 91
	add_child(_layer)

	_open_btn = _button(_t("같이 하기"), _open_menu)
	_open_btn.icon = _logo
	_open_btn.add_theme_constant_override("icon_max_width", 38)
	_open_btn.add_theme_constant_override("h_separation", 12)
	_layer.add_child(_open_btn)
	var wall := ColorRect.new()
	wall.color = Color("#252525")
	_layer.add_child(wall)
	_backdrop = _picture(wall, null, 0)
	_backdrop.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_backdrop.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
	_cover_path = "?"
	_build_menu()
	_build_lobby()
	_build_history()
	_build_modes()
	_build_diff_menu()

	_board = VBoxContainer.new()
	_board.add_theme_constant_override("separation", 6)
	_board.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_layer.add_child(_board)

	_ui["skip"] = _action(_layer, "", _vote_skip, true)
	_ui["skip"].custom_minimum_size = Vector2(360, 66)
	_ui["skip"].hide()
	_ui["split"] = _panel()
	var split_box := _column(_ui["split"], 8)
	_text(split_box, _t("스킵 위치가 다를 수 있어요. 전원 동의 시 같은 곡의 대기실로 돌아갑니다."), 21)
	_ui["restart"] = _action(split_box, "", _restart_vote, true)
	_ui["split"].hide()

	_wait_label = _label("", 40)
	_wait_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_wait_label.add_theme_color_override("font_outline_color", Color(0, 0, 0, 0.8))
	_wait_label.add_theme_constant_override("outline_size", 10)
	_layer.add_child(_wait_label)

	_ask = _panel()
	var v := _column(_ask, 18)
	v.add_child(_label(_t("이번 판을 그만할까요? (멈추지 않고 계속 흘러가요)"), 28))
	var h := _row(v)
	h.add_child(_button(_t("계속 치기"), func(): _ask.visible = false, true))
	h.add_child(_button(_t("그만하기"), _go_list))
	_ask.visible = false

	_result = _panel()
	(_result.get_theme_stylebox("panel") as StyleBoxFlat).bg_color = Color("#101010")
	v = _column(_result, 14)
	var title := _row(v)
	_picture(title, _logo, 48)
	_text(title, _t("순위"), 36)
	_ui["rank_song"] = _line(title, "", 22, MUTED)
	_ui["rank_song"].horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_rule(v, RED)
	_ui["rank"] = _column(v, 12)
	_ui["rank"].size_flags_vertical = Control.SIZE_EXPAND_FILL
	_ui["rank_msg"] = _label("", 24, 0.7)
	v.add_child(_ui["rank_msg"])
	h = _row(v)
	_ui["again"] = _action(h, _t("다시 연습"), _start_ready)
	_ui["stay"] = _action(h, _t("계속 보기"), func(): _return_at = 0)
	_ui["back"] = _action(h, _t("대기실로"), _go_list, true)
	_grow(_ui["back"])
	_build_report()


func _language_button(parent: Control) -> Button:
	return _action(parent, "English" if _lang == "ko" else "한국어", func(): _set_lang("en" if _lang == "ko" else "ko"))


# 새 언어로 화면을 다시 그려도 채팅 기록과 작성 중인 글은 유지한다.
func _set_lang(lang: String) -> void:
	_lang = lang
	cfg["lang"] = lang
	cfg["name"] = _name_edit.text.strip_edges()
	_save_cfg()
	var draft := _chat.text
	var typing := _chat.has_focus()
	var caret := _chat.caret_column
	var typed := _code_edit.text
	var title: String = _ui["room_name"].text
	_layer.visible = false
	_layer.queue_free()
	_build_ui()
	_code_edit.text = typed
	_ui["room_name"].text = title
	_chat.text = draft
	_chat.caret_column = caret
	if typing:
		_continue_chat.call_deferred()


func _t(s: String) -> String:
	return EN.get(s, s) if _lang == "en" else s


func _open_menu() -> void:
	_open = true
	if _news == null:                  # 게임을 켜고 처음 열 때 한 번만 본다
		_news = HTTPRequest.new()
		_news.timeout = 15.0
		add_child(_news)
		_news.request_completed.connect(_on_news)
		_ask_news(true)


func _ask_news(mine: bool) -> void:
	_news.set_meta("mine", mine)
	_news.set_tls_options(_tls_with(mine))
	_news.request(str(cfg.get("news", NEWS_URL)))


func _on_news(result: int, status: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	if result == HTTPRequest.RESULT_TLS_HANDSHAKE_ERROR and _news.get_meta("mine"):
		_ask_news.call_deferred(false)     # PC 의 인증서 목록으로 한 번 더
		return
	var v := body.get_string_from_utf8().strip_edges() if status == 200 and body.size() < 20 else ""
	if v.count(".") == 2 and v.replace(".", "").is_valid_int() and v.naturalnocasecmp_to(VERSION) > 0:
		_new = v
	_log("news: %d %d %s" % [result, status, v])


# 전용 화면은 게임 위에 올린다. 레벨을 고를 때만 원래 목록을 열어 둔다.
const RED := Color("#ff241b")
const MUTED := Color("#bbbbbb")
const LINE := Color("#6e6e6e")
const TABLET := "res://assets/textures/backgrounds/enso-tablet.png"


func _style(kind: String, state: String) -> StyleBoxFlat:
	if _theme != null and _theme.has_stylebox(state, kind):
		var skin := _theme.get_stylebox(state, kind) as StyleBoxFlat
		if skin != null:
			return skin.duplicate()
	var box := StyleBoxFlat.new()
	box.bg_color = Color("#0d0d0dce")
	box.set_corner_radius_all(8)
	box.set_border_width_all(3)
	box.border_color = RED if state in ["hover", "focus"] else LINE
	return box


func _surface(parent: Node, padding: int) -> PanelContainer:
	var p := PanelContainer.new()
	var style := _style("PanelContainer", "panel")
	style.set_content_margin_all(padding)
	p.add_theme_stylebox_override("panel", style)
	parent.add_child(p)
	return p


func _rule(parent: Node, color := LINE, vertical := false) -> void:
	var line := ColorRect.new()
	line.color = color
	line.custom_minimum_size = Vector2(2, 0) if vertical else Vector2(0, 3)
	parent.add_child(line)


func _picture(parent: Node, image: Texture2D, side: int) -> TextureRect:
	var pic := TextureRect.new()
	pic.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	pic.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	pic.mouse_filter = Control.MOUSE_FILTER_IGNORE
	pic.custom_minimum_size = Vector2(side, side)
	pic.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	pic.texture = image
	parent.add_child(pic)
	return pic


# 목록은 다른 곡을 미리 듣던 중일 수 있다. 채보에 적힌 그림만 현재 곡과 배경에 쓴다.
func _background(path: String) -> void:
	if _cover_path == path:
		return
	_cover_path = path
	var art: Texture2D
	if path != "" and FileAccess.file_exists(path):
		var name := str(load(PARSER).parse_metadata(path).get("bg", "")).replace("\\", "/")
		var file := name if name.begins_with("res://") or name.begins_with("user://") else path.get_base_dir().path_join(name).simplify_path()
		if path.begins_with("res://") and file.begins_with("res://") and ResourceLoader.exists(file, "Texture2D"):
			art = load(file) as Texture2D
		elif file.simplify_path().begins_with(path.get_base_dir() + "/") and file.get_extension().to_lower() in ["png", "jpg", "jpeg", "webp"] and FileAccess.file_exists(file):
			var image := Image.new()
			if image.load(file) == OK:
				art = ImageTexture.create_from_image(image)
	_ui["cover"].texture = art if art != null else _logo
	_ui["cover"].stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED if art != null else TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	if art == null and ResourceLoader.exists(TABLET):
		art = load(TABLET)
	_backdrop.texture = art


func _grow(c: Control) -> Control:
	c.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	return c


func _text(parent: Node, s: String, size: int, color := Color.WHITE) -> Label:
	var l := _label(s, size)
	l.add_theme_color_override("font_color", color)
	parent.add_child(l)
	return l


func _line(parent: Node, s: String, size: int, color := Color.WHITE) -> Label:
	var l := _text(parent, s, size, color)
	_grow(l)
	l.clip_text = true
	l.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	return l


func _action(parent: Node, s: String, action: Callable, strong := false) -> Button:
	var b := _button(s, action, strong)
	b.add_theme_font_size_override("font_size", 23)
	b.custom_minimum_size.y = 52
	parent.add_child(b)
	return b


func _spacer(parent: Node) -> void:
	var c := Control.new()
	if parent is HBoxContainer:
		_grow(c)
	else:
		c.size_flags_vertical = Control.SIZE_EXPAND_FILL
	parent.add_child(c)


func _screen() -> PanelContainer:
	var p := PanelContainer.new()
	var style := StyleBoxFlat.new()
	style.bg_color = Color("#050505bc")
	style.set_content_margin_all(48)
	p.add_theme_stylebox_override("panel", style)
	p.visible = false
	p.mouse_force_pass_scroll_events = false
	_layer.add_child(p)
	return p


func _top(v: Control, title: String) -> HBoxContainer:
	var h := _row(v)
	h.add_theme_constant_override("separation", 20)
	_picture(h, _logo, 68)
	_text(h, title, 38)
	return h


func _build_menu() -> void:
	_menu = _screen()
	var v := _column(_menu, 24)
	var top := _row(v)
	_line(top, "ENSO   /   v" + VERSION, 25, MUTED)
	_action(top, _t("진단 보고서"), _open_report)
	_language_button(top)
	_action(top, _t("닫기"), _close_menu)
	var h := _row(v)
	h.size_flags_vertical = Control.SIZE_EXPAND_FILL
	h.add_theme_constant_override("separation", 64)
	var left := _column(h, 17)
	_grow(left)
	left.size_flags_stretch_ratio = 0.85
	_spacer(left)
	var logo := _picture(left, _logo, 260)
	logo.visible = _logo != null
	_text(left, _t("친구와 같이 하기"), 52).horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_text(left, _t("혼자 연습하거나 최대 4명이 함께 연주해요."), 25, MUTED).horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_spacer(left)
	_text(left, _t("이름"), 24, MUTED)
	_name_edit = _edit(_t("친구에게 보일 이름"), 16)
	_name_edit.name = "Name"
	_name_edit.text = str(cfg.get("name", ""))
	left.add_child(_name_edit)
	_ui["history"] = _action(left, _t("전적"), _open_history)
	_ui["history"].custom_minimum_size.y = 68
	_ui["history"].add_theme_font_size_override("font_size", 28)
	_spacer(left)
	_rule(h, LINE, true)
	var right := _column(h, 16)
	_grow(right)
	_spacer(right)
	_text(right, _t("새 방 만들기"), 38)
	_rule(right, RED)
	_text(right, _t("방 이름"), 23, MUTED)
	_ui["room_name"] = _edit(_t("비워 두면 내 이름을 써요"), 32)
	right.add_child(_ui["room_name"])
	var pick := _row(right)
	_ui["first"] = _line(pick, "", 23, MUTED)
	_ui["first_pick"] = _action(pick, _t("곡 고르기"), _choose.bind("first"))
	_ui["make"] = _button(_t("새 방 만들기"), func(): _leave() if _want else _connect_room(""), true)
	var create := _row(right)
	_ui["solo"] = _grow(_action(create, _t("혼자 연습"), _open_practice))
	create.add_child(_grow(_ui["make"]))
	_spacer(right)
	_text(right, _t("친구 방에 들어가기"), 38)
	_rule(right, RED)
	_text(right, _t("방 번호"), 23, MUTED)
	_code_edit = _edit(_t("친구가 알려 준 6자리"), 40)
	_code_edit.name = "Code"
	if Time.get_unix_time_from_system() - float(cfg.get("at", 0.0)) < 1800.0:
		_code_edit.text = str(cfg.get("room", ""))
	right.add_child(_code_edit)
	_submit(_code_edit, _join)
	_text(right, _t("없는 곡은 방에서 자동으로 받아요."), 23, MUTED)
	_ui["join"] = _button(_t("들어가기"), _join, true)
	right.add_child(_ui["join"])
	_spacer(right)
	_menu_msg = _text(v, "", 24, Color("#ffc5bb"))
	_menu_msg.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	h = _row(v)
	h.visible = false
	_ui["new"] = _line(h, "", 24)
	_action(h, _t("받기"), func(): OS.shell_open(GET_URL))

	_picker = _panel()
	var box := _column(_picker, 20)
	var title := _top(box, _t("곡 고르기"))
	_grow(title)
	_rule(box, RED)
	_ui["choose_note"] = _text(box, "", 25)
	_ui["selected"] = _line(box, "", 24, MUTED)
	_spacer(box)
	h = _row(box)
	_action(h, _t("취소"), _cancel_pick)
	_ui["confirm"] = _grow(_action(h, _t("선택한 곡으로"), _confirm_song, true))


func _build_history() -> void:
	_history = _screen()
	var v := _column(_history, 28)
	var top := _top(v, _t("전적"))
	_ui["history_title"] = _line(top, "", 28, MUTED)
	_action(top, _t("뒤로"), _history.hide)
	_ui["empty"] = _text(v, _t("아직 전적이 없어요. 친구와 한 판을 마치면 여기에 남아요."), 30, MUTED)
	_ui["empty"].horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_ui["empty"].size_flags_vertical = Control.SIZE_EXPAND_FILL
	var body := _row(v)
	body.add_theme_constant_override("separation", 24)
	body.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_ui["history_body"] = body
	var sessions := _pane(body, _t("참여한 방"), 0.9)
	_ui["sessions"] = _scroll_list(sessions)
	_rule(body, LINE, true)
	var maps := _pane(body, _t("플레이한 곡"), 1.0)
	_ui["round_count"] = _text(maps.get_child(0), "", 23, MUTED)
	_ui["rounds"] = _scroll_list(maps)
	_rule(body, LINE, true)
	var right := _column(body, 12)
	_grow(right)
	right.size_flags_stretch_ratio = 2.55
	_ui["map_title"] = _line(right, "", 40)
	_rule(right, RED)
	_ui["map_info"] = _line(right, "", 23, MUTED)
	_ui["results"] = _column(right, 12)
	_spacer(right)


func _choice(parent: Control, title: String, info: String, action: Callable) -> Button:
	var b := _action(parent, title + "\n" + info, action)
	b.clip_text = true
	b.tooltip_text = b.text
	b.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	b.alignment = HORIZONTAL_ALIGNMENT_LEFT
	b.custom_minimum_size.y = 97
	return b


func _highlight(box: Control, index: int) -> void:
	for b in box.get_children():
		var selected := b.get_index() == index
		var style := b.get_theme_stylebox("normal") as StyleBoxFlat
		style.set_border_width_all(1)
		style.border_width_left = 8 if selected else 1
		style.border_color = RED if selected else LINE
		style.bg_color = Color("#120e0ee0") if selected else Color("#0d0d0db0")


func _open_history() -> void:
	var box: VBoxContainer = _ui["sessions"]
	_clear_rows(box)
	_ui["history_title"].text = ""
	if DirAccess.dir_exists_absolute(HISTORY):
		var names := DirAccess.get_files_at(HISTORY)
		names.sort()
		names.reverse()
		for file in names:
			if file.get_extension() != "json":
				continue
			var key := file.get_basename()
			var data := _read_session(key)
			if not data.is_empty():
				_choice(box, str(data.get("title", "")), str(data.get("at", "")), _show_session.bind(key, box.get_child_count()))
	_ui["empty"].visible = box.get_child_count() == 0
	_ui["history_body"].visible = not _ui["empty"].visible
	_history.show()
	if box.get_child_count() > 0:
		box.get_parent().scroll_vertical = 0
		box.get_child(0).pressed.emit()


func _show_session(key: String, index: int) -> void:
	var data := _read_session(key)
	if data.is_empty():
		return
	_highlight(_ui["sessions"], index)
	var box: VBoxContainer = _ui["rounds"]
	_clear_rows(box)
	box.get_parent().scroll_vertical = 0
	var games: Array = data["games"]
	_ui["history_title"].text = " /  " + str(data.get("title", ""))
	_ui["round_count"].text = _t("%d판") % games.size()
	for i in games.size():
		var game: Dictionary = games[i]
		var c: Dictionary = game["chart"]
		var title := "%02d   %s" % [i + 1, str(c.get("title", ""))]
		var info := "%s    ·    %.2fx" % [_t("난이도 혼합") if game.get("mixed") else str(c.get("diff", "")), float(game.get("speed", 1.0))]
		_choice(box, title, info, _show_round.bind(game, i))
	box.get_child(0).pressed.emit()


func _show_round(game: Dictionary, index: int) -> void:
	_highlight(_ui["rounds"], index)
	var c: Dictionary = game["chart"]
	_ui["map_title"].text = str(c.get("title", ""))
	var mode: String = _t("각자 선택") if game.get("personal") else _vision_names()[_mode_number(game.get("vision"), TIMING_BLIND)]
	_ui["map_info"].text = (_t("난이도 혼합") + "  ·  " if game.get("mixed") else "") + _chart_text(c) + "    ·    %s   %.2fx" % [mode, float(game.get("speed", 1.0))]
	_show_results(_ui["results"], game["rank"], game["detail"], true, game)


func _chart_text(c: Dictionary) -> String:
	return "    ·    ".join([c.get("artist", ""), c.get("diff", ""), "★ %.2f" % float(c.get("stars", 0.0)), c.get("mapper", "")].filter(func(x): return x != ""))


func _close_menu() -> void:
	if _want:
		_leave()
	_open = false


# 게임의 화면 키보드가 Enter를 먼저 가로채서 포커스만 빠질 때도 있다.
func _submit(edit: LineEdit, action: Callable) -> void:
	edit.text_submitted.connect(func(_s): action.call())
	edit.focus_exited.connect(func():
		if Input.is_key_pressed(KEY_ENTER) or Input.is_key_pressed(KEY_KP_ENTER):
			action.call())


func _join() -> void:
	var c := ""
	for ch in _code_edit.text:
		if ch >= "0" and ch <= "9":
			c += ch
	if c.length() != 6:
		_say(_t("방 번호는 숫자 6자리예요."))
		return
	_connect_room(c)


func _pane(h: Control, title: String, ratio: float) -> VBoxContainer:
	var v := _column(h, 14)
	_grow(v)
	v.size_flags_stretch_ratio = ratio
	var heading := _row(v)
	_text(heading, title, 30)
	_rule(v)
	return v


func _scroll_list(parent: Control) -> VBoxContainer:
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	parent.add_child(scroll)
	var box := _column(scroll, 10)
	_grow(box)
	return box


func _build_lobby() -> void:
	_lobby = _screen()
	var v := _column(_lobby, 18)
	var h := _top(v, _t("같이 하기"))
	_ui["room_title"] = _line(h, "", 30, MUTED)
	_ui["code"] = _text(h, "", 34)
	_ui["report_btn"] = _action(h, _t("진단 보고서"), _open_report)
	_ui["language"] = _language_button(h)
	_ui["copy"] = _action(h, _t("번호 복사"), func(): DisplayServer.clipboard_set(code))
	_action(h, _t("나가기"), _leave)
	h = _row(v)
	h.add_theme_constant_override("separation", 28)
	_ui["cover"] = _picture(h, _logo, 146)
	var song := _column(h, 5)
	_grow(song)
	song.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_text(song, _t("현재 곡"), 21, MUTED)
	_ui["song"] = _line(song, "", 44)
	_rule(song, RED)
	_ui["info"] = _line(song, "", 24, MUTED)
	_ui["speed"] = _text(h, "", 35)
	_ui["difficulty"] = _action(h, _t("내 난이도"), _open_diff_menu)
	_ui["difficulty"].size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_ui["mode_button"] = _action(h, _t("플레이 모드"), _open_modes)
	_ui["mode_button"].size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_ui["host_row"] = _row(h)
	var host: HBoxContainer = _ui["host_row"]
	host.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_ui["pick"] = _action(host, _t("곡 고르기"), _choose.bind("now"), true)
	h = _row(v)
	h.add_theme_constant_override("separation", 26)
	h.size_flags_vertical = Control.SIZE_EXPAND_FILL
	var players := _pane(h, _t("참가자"), 1.33)
	_ui["count"] = _text(players.get_child(0), "", 24, MUTED)
	_ui["ping"] = _line(players.get_child(0), "", 19, MUTED)
	_ui["ping"].horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_ui["cpu_add"] = _action(players.get_child(0), _t("＋ 컴퓨터 추가"), _change_cpu.bind(0))
	_ui["cpu_add"].add_theme_font_size_override("font_size", 20)
	_ui["players"] = _column(players, 10)
	_rule(h, LINE, true)
	var songs := _pane(h, _t("다음 곡"), 1.0)
	_ui["queue_count"] = _text(songs.get_child(0), "", 24, MUTED)
	var rules := _row(songs)
	_ui["shared"] = _action(rules, "", _toggle_queue.bind(false))
	_ui["rotation"] = _action(rules, "", _toggle_queue.bind(true))
	for b in [_ui["shared"], _ui["rotation"]]:
		_grow(b)
		b.add_theme_font_size_override("font_size", 20)
	_ui["queue_add"] = _action(songs, _t("＋  대기열에 추가"), _choose.bind("queue"))
	_ui["songs"] = _scroll_list(songs)
	_ui["queue_note"] = _text(songs, "", 20, MUTED)
	_ui["queue_note"].autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_rule(h, LINE, true)
	_ui["chat_rule"] = h.get_child(-1)
	var chat := _pane(h, _t("채팅"), 0.95)
	_ui["chat"] = chat
	if is_instance_valid(_messages):
		_messages.get_parent().remove_child(_messages)
	else:
		_messages = RichTextLabel.new()
	_messages.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_messages.scroll_following = true
	_messages.selection_enabled = true
	_messages.add_theme_font_override("normal_font", _font)
	_messages.add_theme_font_size_override("normal_font_size", 22)
	_messages.add_theme_constant_override("line_separation", 7)
	chat.add_child(_messages)
	h = _row(chat)
	_chat = _edit(_t("메시지 입력"), 160)
	_chat.keep_editing_on_text_submit = true
	_chat.add_theme_font_size_override("font_size", 21)
	_submit(_chat, _send_chat)
	h.add_child(_chat)
	_ui["send"] = _action(h, _t("전송"), _send_chat)

	_rule(v)
	h = _row(v)
	var status := _column(h, 8)
	_grow(status)
	status.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_ui["note"] = _text(status, "", 23)
	_ui["note"].autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	var progress := ProgressBar.new()
	progress.custom_minimum_size.y = 8
	progress.show_percentage = false
	for st in ["background", "fill"]:
		var bar := StyleBoxFlat.new()
		bar.set_corner_radius_all(4)
		bar.bg_color = RED if st == "fill" else LINE
		progress.add_theme_stylebox_override(st, bar)
	status.add_child(progress)
	_ui["progress"] = progress
	_ui["rate"] = _text(h, "", 22, Color.WHITE)
	_ui["repair"] = _action(h, _t("방장 음원 받기"), _repair_audio)
	_ui["retry"] = _action(h, _t("다시 확인"), _retry_checks)
	_ui["start"] = _action(h, _t("시작"), _start_ready, true)
	_ui["ready"] = _action(h, _t("준비"), _toggle_ready, true)
	for b in [_ui["start"], _ui["ready"]]:
		b.custom_minimum_size = Vector2(350, 72)
		b.add_theme_font_size_override("font_size", 27)
	_draw_lineup()


func _draw_lineup() -> void:
	var box: VBoxContainer = _ui["songs"]
	_clear_rows(box)
	_ui["queue_count"].text = "%d / 8" % _lineup.size()
	_ui["shared"].text = _t("모두 추가 가능") if _shared else _t("방장만 추가")
	_ui["rotation"].text = _t("한 명씩 교대") if _rotation else _t("추가 순서")
	_ui["queue_note"].text = _t("대기열이 비어 있어요.") if _lineup.is_empty() else _t("한 판이 끝나면 다음 곡을 불러와요.")
	for i in _lineup.size():
		var c: Dictionary = _lineup[i]
		var entry: int = c["id"]
		var owner: int = c["owner"]
		var h := _row(_surface(box, 10))
		var color := _color(owner)
		_text(h, "%02d" % (i + 1), 21, color)
		var info := _column(h, 2)
		_grow(info)
		_line(info, c["title"], 23)
		_line(info, c["diff"] + "  ·  " + str(_player(owner).get("name", _t("나갔어요"))), 18, color)
		if _is_host():
			_queue_button(h, "▶", _play_entry.bind(entry), _t("선택한 곡으로"))
		if owner == _me:
			_queue_button(h, _t("수정"), _choose.bind("queue", entry), _t("곡 교체"))
		if _is_host() or owner == _me:
			_queue_button(h, "×", _request_song.bind("remove", entry), _t("대기열에서 빼기"))


func _queue_button(h: Control, title: String, action: Callable, hint: String) -> void:
	var b := _action(h, title, action)
	b.tooltip_text = hint
	b.add_theme_font_size_override("font_size", 20)
	for st in ["normal", "pressed", "hover", "disabled"]:
		var box := b.get_theme_stylebox(st) as StyleBoxFlat
		box.content_margin_left = 12
		box.content_margin_right = 12


func _transfer_status() -> void:
	var busy := int(_dl.get("from", 0)) != 0 and _online
	_ui["progress"].visible = busy
	_ui["rate"].text = ""
	if not busy:
		return
	_ui["progress"].value = _get_percent()
	var rate: float = _dl["rate"]
	if rate <= 0 or Time.get_ticks_msec() - int(_dl["at"]) > 4000:
		_ui["rate"].text = _t("속도 측정 중…")
		return
	var left := 0
	for f in _dl["need"]:
		if f["late"] == _dl.get("in", false):
			left += f["size"] - f["got"]
	var speed := "%.2f MiB/s" % (rate / 1048576) if rate >= 1048576 else "%.0f KiB/s" % (rate / 1024)
	_ui["rate"].text = _t("%s   ·   약 %d초 남음") % [speed, ceili(left / rate)]


func _say(s: String) -> void:
	_menu_msg.text = s


func _update_ui() -> void:
	var v := get_viewport().get_visible_rect().size
	var in_list := _where == LIST_SCENE
	var full := in_list and (_open or _joined) and _picking == ""
	var u := minf(v.y / 1080.0, v.x / 1660.0) if full else v.y / 1080.0
	_layer.scale = Vector2(u, u)
	_view = v / u
	_open_btn.visible = in_list and not _joined and not _open
	_history.visible = _history.visible and full and not _joined
	_menu.visible = full and not _joined and not _history.visible
	_lobby.visible = full and _joined
	_backdrop.get_parent().visible = full
	if full:
		_place(_backdrop.get_parent(), Rect2(Vector2.ZERO, _view))
		_background(_play_path() if _joined else _first)
	elif _cover_path != "?":
		_cover_path = "?"
		_backdrop.texture = null
		_ui["cover"].texture = null
	if _history.visible:
		_place(_history, Rect2(Vector2.ZERO, _view))
	_picker.visible = in_list and _picking != ""
	_open_btn.position = Vector2(640, 968)
	# 전체 화면에서 대화할 때 아래 곡 목록이 키 입력을 받거나 혼자 시작하지 않게 한다.
	var s := get_tree().current_scene
	if in_list and full and _list_mode == -1:
		_list_mode = s.process_mode
		s.process_mode = Node.PROCESS_MODE_DISABLED
	elif in_list and not full and _list_mode != -1:
		s.process_mode = _list_mode
		_list_mode = -1
	if _picker.visible:
		_place(_picker, Rect2(38, 552, 880, 490))
		var path := _selected_path()
		_ui["confirm"].disabled = path == "" or (_joined and not _online)
		_ui["confirm"].text = _t("선택한 곡으로")
		if _picking == "queue":
			_ui["confirm"].disabled = _ui["confirm"].disabled or not _may_queue(_editing)
			_ui["confirm"].text = _t("곡 교체") if _editing != 0 else _t("＋  대기열에 추가")
		_ui["selected"].text = _short_path(path)
	if _menu.visible:
		_place(_menu, Rect2(Vector2.ZERO, _view))
		_ui["first"].text = _short_path(_first) if _first != "" else _t("첫 곡은 나중에 골라도 돼요.")
		_ui["make"].text = _t("그만두기") if _want else _t("새 방 만들기")
		_ui["solo"].disabled = _want
		_ui["history"].disabled = _want
		_ui["join"].disabled = _want
		_ui["first_pick"].disabled = _want
		_ui["new"].text = _t("새 버전이 나왔어요: %s") % _new
		_ui["new"].get_parent().visible = _new != ""
	if _lobby.visible:
		_place(_lobby, Rect2(Vector2.ZERO, _view))
		_update_lobby()
	if _ui["diff_menu"].visible:
		if not _lobby.visible or not _can_choose_diff() or _diff_keys().size() < 2:
			_ui["diff_menu"].hide()
		else:
			_place(_ui["diff_menu"], Rect2(Vector2.ZERO, _view))
			_center(_ui["diff_panel"], 0.5)
	if _ui["modes"].visible:
		if not _lobby.visible or not _can_choose_mode():
			_ui["modes"].hide()
		else:
			_place(_ui["modes"], Rect2(Vector2.ZERO, _view))
			_center(_ui["mode_panel"], 0.5)
	if _ui["report"].visible:
		_ui["report"].visible = _lobby.visible or _menu.visible
		_place(_ui["report"], Rect2(Vector2.ZERO, _view))
		_center(_ui["report_panel"], 0.5)
	var playing := _run != 0 and _where == GAME_SCENE
	_board.visible = playing
	_ui["split"].visible = playing and _split and not _ask.visible
	if _ui["split"].visible:
		_ui["restart"].text = _t("다시 연주 요청  %d/%d") % [_restart_votes.size(), _skip_members.size()]
		_ui["restart"].disabled = _me in _restart_votes or not _online
		_center(_ui["split"], 0.94)
	if playing and _ui["skip"].visible:
		var skip := _ui["skip"] as Button
		skip.reset_size()
		skip.position = _view - skip.size - Vector2(44, 42)
	else:
		_ui["skip"].hide()
	_wait_label.visible = playing and _hold
	_ask.visible = _ask.visible and playing
	if playing:
		_update_board()
		if _hold:
			_wait_label.text = _t("곧 시작해요!") if _go_srv > 0.0 else (_t("다른 사람을 기다리는 중…") if _online else _t("다시 연결하는 중…"))
			_wait_label.size = Vector2(_view.x, 60)
			_wait_label.position = Vector2(0, _view.y * 0.62)
		if _ask.visible:
			_center(_ask, 0.5)
	_result.visible = _run != 0 and _where == WIN_SCENE and Time.get_ticks_msec() >= _rank_at
	if _result.visible:
		_update_result()
		# 게임의 오른쪽 등급 그림 자리에 맞춘다. 아래 다시 하기와 왼쪽 내 기록은 그대로 둔다.
		var width := maxf(768, roundf(_view.x * 0.425) - 48)
		_place(_result, Rect2(_view.x - width - 48, 116, width, 744))


func _short_path(path: String) -> String:
	return path.get_base_dir().get_file() + "  /  " + path.get_file().get_basename().lstrip("_") if path != "" else ""


func _place(c: Control, r: Rect2) -> void:
	if c.position != r.position or c.size != r.size:
		c.position = r.position
		c.size = r.size


func _center(c: Control, y: float) -> void:
	c.reset_size()
	c.position = Vector2((_view.x - c.size.x) / 2.0, (_view.y - c.size.y) * y)


func _color(id: int) -> Color:
	return COLORS[posmod(id - 1 if id > 0 else id, COLORS.size())]


func _check_label(id: int) -> String:
	match _check_step(id):
		"conflict": return _t("음원 불일치")
		"checking": return _t("음원 확인 중")
		"unknown": return _t("음원 확인 불가")
		"missing": return _t("목록 요청 중")
		"level": return _t("레벨 받는 중")
		"extras": return _t("추가 채보 받는 중")
		"video": return _t("영상 받는 중")
		"error": return _t("받기 실패")
		"ok": return _t("음원 일치")
	return _t("버전 확인 중")


func _update_lobby() -> void:
	var host := _is_host()
	var idle := str(_room.get("phase", "lobby")) == "lobby"
	var c = _room.get("chart")
	var picked := c is Dictionary
	_ui["code"].text = _t("방 ") + code + ("" if _online else _t("  (연결 끊김)"))
	_ui["code"].visible = not _solo
	_ui["copy"].visible = not _solo
	_ui["chat"].visible = not _solo
	_ui["chat_rule"].visible = not _solo
	_ui["shared"].get_parent().visible = not _solo
	var list := _participants()
	_ui["room_title"].text = " /  " + _room_title()
	_ui["count"].text = "%d / 4" % list.size()
	if not _session.get("games", []).is_empty():
		_ui["count"].text += "    ·    " + _t("%d판") % _session["games"].size()
	_ui["ping"].text = _t("서버 응답  %d ms") % roundi(_samples.back()[0] * 2) if _online and not _solo and not _samples.is_empty() else ""
	_ui["cpu_add"].visible = host
	_ui["cpu_add"].disabled = not _can_pick() or list.size() >= 4
	_ui["send"].disabled = not _online or _chat.text.strip_edges() == ""
	_ui["queue_add"].visible = host or _shared
	_ui["queue_add"].disabled = not _can_pick() or _lineup.size() >= 8
	for b in [_ui["shared"], _ui["rotation"]]:
		b.disabled = not host or not _can_pick()
	_ui["difficulty"].visible = _diff_keys().size() > 1
	_ui["difficulty"].disabled = not _can_choose_diff()
	_ui["mode_button"].disabled = not _can_choose_mode() or (picked and _path == "")
	_ui["mode_button"].text = _t("내 모드") if _personal and not host else _t("플레이 모드")
	_transfer_status()
	if not _lineup.is_empty():
		var next := _t("한 판이 끝나면 다음 곡을 불러와요.")
		if _preview.has("list"):
			next = _t("다음 곡 파일 목록 확인 완료")
		elif _preview.get("local"):
			next = _t("다음 곡이 내 PC에 있어요.")
		_ui["queue_note"].text = next
	var box: VBoxContainer = _ui["players"]
	_fit_rows(box, list.size(), _lobby_row)
	var off := ""
	var getting := ""
	var mismatch := ""
	var waiting := ""
	for i in list.size():
		var p: Dictionary = list[i]
		var id := int(p.get("id", 0))
		var boss := id == int(_room.get("host", 0))
		var ready := bool(p.get("ready", false))
		var state := _t("방장") if boss else (_t("준비 완료") if ready else _t("준비 중"))
		if bool(p.get("off")) and id != _me:
			state = _t("연결 끊김")
			off = str(p.get("name", ""))
		elif str(p.get("state", "lobby")) != "lobby":
			state = {"quit": _t("그만뒀어요"), "done": _t("끝")}.get(str(p.get("state")), _t("치는 중"))
		elif not boss and picked and not (_path != "" if id == _me else bool(p.get("have"))):
			var n = _get_percent() if id == _me and int(_dl.get("from", 0)) != 0 else p.get("get")
			state = _t("레벨 없음") if n == null else _t("레벨 받는 중 %d%%") % int(n)
			getting = str(p.get("name", "")) if n != null else getting
		var row := box.get_child(i) as Control
		if id < 0:
			state = "" if host else _cpu_name(p["level"])
		else:
			state = _vision_names()[_vision_for(id)] + "  ·  " + state
			if picked:
				state = _diff_name(id).left(14) + "  ·  " + state
		var nick := str(p.get("name", ""))
		var reason := ""
		if id > 0 and picked and not _solo and idle and not p.get("off"):
			reason = _check_label(id)
			if _check_step(id) == "conflict":
				mismatch = nick
			elif host and id != _me and not _same_mode() and _confirmed.get(id) != _mode_key():
				reason = _t("설정·버전 확인 중")
				waiting = nick
			var version := VERSION if id == _me else str(_checks.get(id, {}).get("version", ""))
			if version.split(".").size() == 3 and version.replace(".", "").is_valid_int():
				reason += "  ·  v" + version
		_row_text(row, _color(id), nick + (_t(" (나)") if id == _me and nick != _t("나") else ""), state, reason)
		var status := row.get_child(0).get_child(0).get_child(1) as Label
		var tint := _color(id) if boss else (JUDGES["OK"] if ready and not p.get("off") else MUTED)
		if status.get_theme_color("font_color") != tint:
			status.add_theme_color_override("font_color", tint)
		var stats := row.get_child(0).get_child(2)
		var counts: Array = _totals.get(id, [0, 0, 0, 0, 0, 0, 0])
		for k in 7:
			(stats.get_child(k).get_child(1) as Label).text = str(counts[k])
		row.set_meta("id", id)
		(row.find_child("Give", true, false) as Button).visible = id > 0 and host and idle and _online and not boss and not bool(p.get("off"))
		var difficulty := row.find_child("Difficulty", true, false) as Button
		var remove := row.find_child("Remove", true, false) as Button
		difficulty.visible = host and id < 0
		remove.visible = difficulty.visible
		if difficulty.visible:
			difficulty.text = _t("난이도") + "  ·  " + _cpu_name(p["level"]) + "  ›"
			difficulty.disabled = not _can_pick()
			remove.disabled = difficulty.disabled
	if picked:
		_ui["song"].text = str(c.get("title", ""))
		_ui["info"].text = _chart_text(c if _chosen_info.is_empty() else _chosen_info)
	else:
		_ui["song"].text = _t("아직 고른 곡이 없어요")
		_ui["info"].text = ""
	var note := ""
	if not _online:
		note = _t("인터넷이 끊겨서 다시 연결하는 중이에요…")
	elif not idle:
		note = _t("다른 사람이 아직 치고 있어요.")
	elif host:
		if not picked:
			note = _t("위의 ‘곡 고르기’를 눌러 첫 곡을 골라 주세요.") if _lineup.is_empty() else _t("대기열에서 ▶를 눌러 첫 곡을 골라 주세요.")
		elif _path == "":              # 레벨을 받는 중에 방장을 넘겨받았다
			note = _get_text()
		elif list.size() < 2:
			note = _t("바로 시작하거나 컴퓨터를 추가해 보세요.")
		elif off != "":
			note = _t("%s 님이 다시 들어오기를 기다리는 중…") % off
		elif getting != "":
			note = _t("%s 님에게 레벨을 보내는 중이에요.") % getting
		elif not _same_mode():
			note = _t("시야 모드를 확인하고 있어요. 모두 0.8.0 이상이어야 해요.")
			if not _diff_picks.is_empty():
				note = _t("각자 다른 난이도로 연주하려면 모두 0.10.0 이상이어야 해요.")
			elif _personal or _cpus.count(0) != 3:
				note = _t("개인 모드와 컴퓨터를 쓰려면 모두 0.9.0 이상이어야 해요.")
		elif not _all_ready():
			note = _t("모두 준비하면 시작할 수 있어요.")
		elif _cpus.count(0) < 3:
			note = _t("컴퓨터의 난이도를 눌러 변경할 수 있어요. 퍼펙트는 모든 노트를 맞혀요.")
		else:
			note = _t("모두 준비됐어요. 시작을 눌러 주세요.")
	elif not picked:
		note = _t("방장이 곡을 고르고 있어요.")
	elif _path == "":
		note = _get_text()
	else:
		note = _t("배속 %.2fx") % _speed
	_ui["repair"].visible = _can_pick() and _audio_conflict()
	_ui["retry"].visible = picked and idle and not _solo and not _audio_conflict() and (_dl.has("bad") or waiting != "" or _host_audio == "" and not host or mismatch != "" or host and not _all_ready())
	_ui["retry"].disabled = not _can_pick()
	if idle and _online and picked:
		if _audio_conflict():
			note = _t("방장과 음원이 달라요. 원본을 보존하고 별도 폴더로 받으세요.")
		elif mismatch != "":
			note = _t("%s 님의 음원이 달라요. 방장 음원을 다시 받아야 해요.") % mismatch
		elif _waiting_audio():
			note = _t("음원 확인 중")
		elif not host and _path != "" and _host_audio == "":
			note = _t("음원 확인 불가 · 방장 버전을 확인해 주세요.")
		elif waiting != "":
			note = waiting + "  ·  " + note
		elif _dl.has("bad") and _path != "":
			note = _t("받기 실패")
	if _path != "" and int(_dl.get("from", 0)) != 0:
		note += (_t("   ·   영상 받는 중 %d%%") if _dl.get("in", false) else _t("   ·   추가 채보 받는 중 %d%%")) % int(_get_percent())
	_ui["note"].text = _t("전적을 저장하지 못했어요. 디스크 공간을 확인해 주세요.") if _save_failed else note
	_ui["mode_button"].visible = host or _personal
	_ui["host_row"].visible = host
	_ui["ready"].visible = not host
	_ui["speed"].text = "%s   %.2fx" % [_vision_names()[_vision], _speed]
	_ui["pick"].disabled = not _can_pick()
	_ui["start"].visible = host
	_ui["start"].disabled = not (_can_pick() and _all_ready() and c.get("hash") == _path_hash)
	var busy := _path == "" and int(_dl.get("from", 0)) != 0
	_ui["ready"].disabled = not idle or not picked or busy or not _online or _audio_conflict() or _waiting_audio() or (_path != "" and _play_path() == "")
	_ui["ready"].text = _t("레벨 받는 중 %d%%") % int(_get_percent()) if busy else \
		(_t("다시 찾기") if picked and _path == "" else (_t("준비 취소") if _ready_on else _t("준비")))


func _get_text() -> String:
	if int(_dl.get("from", 0)) != 0:
		var size := 0
		for f in _dl["need"]:
			size += 0 if f["late"] else int(f["size"])
		return _t("이 레벨이 내 PC에 없어서 받고 있어요. (%.1f MiB)") % (size / 1048576.0)
	if _dl.has("bad") or int(_dl.get("tries", 0)) > 3:
		return _t("레벨을 못 받고 있어요. 방장에게 ensz 파일을 받아서 가져온 뒤 '다시 찾기'를 눌러도 돼요.")
	return _t("이 레벨이 내 PC에 없어서 부탁하는 중이에요…")


func _order() -> Array:
	var ids := _scores.keys()
	ids.sort_custom(func(a, b):
		var x: Dictionary = _scores[a]
		var y: Dictionary = _scores[b]
		if _group(x) != _group(y):
			return _group(x) < _group(y)
		if x["s"] != y["s"]:
			return x["s"] > y["s"]
		if x["a"] != y["a"]:
			return x["a"] > y["a"]
		return a < b if a > 0 and b > 0 else a > b)
	return ids


# 위에서부터: 치거나 끝낸 사람, 끊긴 사람, 그만두거나 나간 사람
func _group(x: Dictionary) -> int:
	return 2 if _out(x) else int(x["off"] and x["state"] == "playing")


func _out(x: Dictionary) -> bool:
	return x["state"] == "quit" or x["state"] == "gone"


func _update_board() -> void:
	var ids := _order()
	_fit_rows(_board, ids.size(), _player_row.bind(true))
	for i in ids.size():
		var x: Dictionary = _scores[ids[i]]
		var info := "%dx   %.2f%%" % [x["c"], x["a"]]
		if x["state"] == "quit":
			info = _t("그만뒀어요")
		elif x["state"] == "gone":
			info = _t("나갔어요")
		elif not _online if ids[i] == _row_me else x["off"]:
			info = _t("연결 끊김")
		var row := _board.get_child(i) as Control
		_row_text(row, _color(ids[i]), "%d  %s" % [i + 1, x["name"]], _comma(x["s"]), info)
		row.modulate.a = 0.45 if _out(x) else 1.0
	_board.reset_size()
	_board.position = Vector2(30, 430)


func _update_result() -> void:
	var left := ceili((_return_at - Time.get_ticks_msec()) / 1000.0)
	_ui["again"].visible = _solo and _path_hash == _record.get("chart", {}).get("hash")
	_ui["stay"].visible = _return_at > 0
	_ui["back"].text = _t("대기실로") + ("  ·  %d" % maxi(0, left) if _return_at > 0 else "")
	if _return_at > 0 and left <= 0:
		_go_list()
		return
	var rows := _rank
	var waiting := rows.is_empty() and _joined
	if rows.is_empty():                # 끝낸 사람부터
		var ids := _order()
		var done := func(id): return _scores[id]["state"] == "done"
		rows = (ids.filter(done) + ids.filter(func(id): return not done.call(id))).map(func(id): return _scores[id].merged({"id": id}))
	_ui["rank_song"].text = (_t("난이도 혼합") + "  ·  " if _record.get("mixed") else "") + str(_record.get("chart", {}).get("title", "")) + "   ·   %.2fx" % float(_record.get("speed", 1.0))
	_show_results(_ui["rank"], rows, _scores, false, _record)
	_ui["rank_msg"].text = "" if not waiting else (_t("다른 사람이 끝나기를 기다리는 중…") if _online else _t("다시 연결하는 중…"))
	_ui["rank_msg"].visible = waiting


func _show_results(box: VBoxContainer, rows: Array, details: Dictionary, archived: bool, game: Dictionary) -> void:
	var tall := not archived and rows.size() <= 2
	if box.get_child_count() != rows.size():
		_clear_rows(box)
		_fit_rows(box, rows.size(), _result_row.bind(archived, tall))
	for i in rows.size():
		var r: Dictionary = rows[i]
		var id := int(r.get("id", 0))
		var st := "gone" if r.get("gone", false) else str(r.get("state", "done"))
		var acc := float(r.get("a", 0.0))
		var right := _comma(int(r.get("s", 0)))
		if st == "quit":
			right = _t("그만뒀어요")
		elif st == "gone":
			right = _t("나갔어요")
		elif st == "left" or r.get("off", false) and st == "playing":
			right = _t("끊겼어요  ") + right
		elif st == "playing" or st == "late":
			right = _t("치는 중  ") + right
		var row := box.get_child(i) as Control
		var more: Dictionary = details.get(str(id), {}) if archived else details.get(id, {})
		var place := "%d  " % (i + 1) if not archived or st == "done" else ""
		var notes := int(game.get("chart_notes", {}).get(str(id), 0))
		_row_text(row, _color(id), place + str(r.get("name", "")), right, _t("노트 %d개") % notes if notes > 0 and st != "gone" else "")
		var mode := row.find_child("Mode", true, false) as Label
		if id < 0:
			mode.text = _cpu_name(_mode_number(game.get("cpu", {}).get(str(id)), 4))
		else:
			var vision = game.get("visions", {}).get(str(id), game.get("vision"))
			mode.text = _vision_names()[_mode_number(vision, TIMING_BLIND)] if vision != null else ""
		var diff := str(game.get("diffs", {}).get(str(id), ""))
		mode.tooltip_text = diff + ("  ·  " + _t("노트 %d개") % notes if notes > 0 else "")
		if diff != "":
			var limit := 18 if archived else 11
			mode.text = (diff.left(limit) + "…" if diff.length() > limit else diff) + "  ·  " + mode.text
		mode.visible = mode.text != "" and st != "gone"
		row.find_child("FC", true, false).visible = _full_combo(r, more)
		(row.find_child("Grade", true, false) as TextureRect).texture = _grade(acc) if st == "done" else null
		var cells := row.find_child("Cells", true, false)
		cells.visible = st != "quit" and st != "gone"
		var values := ["%.2f%%" % acc, "-", "%dx" % int(r.get("c", 0)), "-", "-", "-", "-"]
		if _valid_detail(more, id < 0):
			if id > 0:
				values[1] = "%.1f" % float(more["dp"])
			for k in JUDGES.size():
				values[k + 3] = str(int(more["n"][k]))
		for k in values.size():
			(cells.get_child(k).get_child(1) as Label).text = str(values[(k + 3) % 7] if tall else values[k])


func _grade(acc: float) -> Texture2D:
	var skin := get_node_or_null("/root/SkinManager")
	for k in GRADES:
		if skin != null and acc >= GRADES[k]:
			return skin.get("grade_" + k) as Texture2D
	return null


func _comma(n: int) -> String:
	var s := str(absi(n))
	var i := s.length() - 3
	while i > 0:
		s = s.insert(i, ",")
		i -= 3
	return s


# ---- 만들기 도우미
func _clear_rows(box: VBoxContainer) -> void:
	for row in box.get_children():
		box.remove_child(row)
		row.queue_free()


func _fit_rows(box: VBoxContainer, n: int, make: Callable) -> void:
	while box.get_child_count() > n:
		var c := box.get_child(box.get_child_count() - 1)
		box.remove_child(c)
		c.queue_free()
	while box.get_child_count() < n:
		box.add_child(make.call())


# 색 막대 | 이름 | 오른쪽 글 (| 아래 작은 글)
func _player_row(dark: bool) -> PanelContainer:
	var p := PanelContainer.new()
	p.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var box := StyleBoxFlat.new()
	box.bg_color = Color(0, 0, 0, 0.45) if dark else Color("#090909ba")
	box.border_width_left = 6
	box.set_corner_radius_all(6)
	box.content_margin_left = 20
	box.content_margin_right = 16
	box.content_margin_top = 3
	box.content_margin_bottom = 3
	p.add_theme_stylebox_override("panel", box)
	p.custom_minimum_size.x = 330 if dark else 620
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", -4)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.add_child(v)
	var h := HBoxContainer.new()
	h.mouse_filter = Control.MOUSE_FILTER_IGNORE
	h.add_theme_constant_override("separation", 16)
	v.add_child(h)
	var a := _label("", 24 if dark else 28)
	a.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	a.clip_text = true
	a.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	h.add_child(a)
	var right := _label("", 24 if dark else 26)
	right.name = "Right"
	h.add_child(right)
	v.add_child(_label("", 18, 0.7))
	return p


func _seat_button(h: Node, key: String, title: String, action: Callable) -> void:
	var b := _button(title, action)
	b.name = key
	b.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	b.add_theme_font_size_override("font_size", 18)
	for st in ["normal", "hover", "pressed", "disabled"]:
		var box := b.get_theme_stylebox(st) as StyleBoxFlat
		box.content_margin_left = 10
		box.content_margin_right = 10
		box.content_margin_top = 2
		box.content_margin_bottom = 2
	h.add_child(b)


# 대기실의 한 사람. 방장에게는 넘기는 버튼이 보인다
func _lobby_row() -> PanelContainer:
	var p := _player_row(false)
	p.custom_minimum_size = Vector2(0, 115)
	var v := p.get_child(0) as VBoxContainer
	v.add_theme_constant_override("separation", 4)
	v.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	var h := v.get_child(0)
	(h.get_child(0) as Label).add_theme_font_size_override("font_size", 25)
	(h.get_child(1) as Label).add_theme_font_size_override("font_size", 19)
	_seat_button(h, "Give", _t("방장 넘기기"), func(): _send({"t": "host", "to": p.get_meta("id", 0)}))
	_seat_button(h, "Difficulty", "", func(): _change_cpu(p.get_meta("id", 0)))
	_seat_button(h, "Remove", "×", func(): _change_cpu(p.get_meta("id", 0), true))
	var stats := _row(v)
	stats.name = "Stats"
	stats.add_theme_constant_override("separation", 4)
	var labels := [_t("1등"), _t("2등"), _t("3등"), _t("4등"), "FC", "S", "SS"]
	var colors := [Color("#ffdd70"), MUTED, MUTED, MUTED, JUDGES["PERFECT"], Color("#ffff92"), Color.WHITE]
	for k in labels.size():
		var cell := _column(stats, -4)
		_grow(cell)
		_text(cell, labels[k], 18, colors[k])
		_text(cell, "0", 24)
	return p


# 결과 한 사람: 등급 그림 | 순위·이름, 점수 | 게임 클리어 화면에 나오는 숫자들. 칸 너비는 비율로 정해서 사람끼리 줄이 맞는다.
func _result_row(archived: bool, tall: bool) -> PanelContainer:
	var p := _player_row(false)
	p.custom_minimum_size = Vector2(0, 164) if archived else Vector2(710, 114)
	if not archived:
		p.size_flags_vertical = Control.SIZE_EXPAND_FILL
	var v := p.get_child(0) as VBoxContainer
	var large := tall or archived
	v.add_theme_constant_override("separation", 8 if large else 2)
	v.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	var hbox := v.get_child(0) as HBoxContainer
	var mode := _text(hbox, "", 22 if large else 19, Color("#c9c9d4"))
	mode.name = "Mode"
	hbox.move_child(mode, 1)
	var fc := _text(hbox, "FC", 23, JUDGES["PERFECT"])
	fc.name = "FC"
	hbox.move_child(fc, 1)
	(hbox.get_node("Right") as Label).add_theme_font_size_override("font_size", 42 if large else 30)     # 점수
	(p.get_theme_stylebox("panel") as StyleBoxFlat).content_margin_left = 134 if large else 96
	var left := Control.new()          # 넓힌 왼쪽 여백에 등급 그림을 둔다
	left.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.add_child(left)
	var pic := TextureRect.new()
	pic.name = "Grade"
	pic.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	pic.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	pic.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var at := {"anchor_top": 0.5, "anchor_bottom": 0.5, "offset_left": -76, "offset_right": -12, "offset_top": -32, "offset_bottom": 32}
	if large:
		at.merge({"offset_left": -115, "offset_right": -19, "offset_top": -48, "offset_bottom": 48}, true)
	for k in at:
		pic.set(k, at[k])
	left.add_child(pic)
	var heads := [[_t("정확도"), 1.6], ["DP", 1.1], [_t("최대 콤보"), 1.45], ["PERFECT", 1.3], ["OK", 0.85], ["BAD", 0.85], ["MISS", 0.85]]
	var h: Container
	if tall:                           # 두 명일 때는 원래 결과창처럼 판정 네 칸을 윗줄에 둔다.
		var grid := GridContainer.new()
		grid.columns = 4
		grid.add_theme_constant_override("v_separation", 10)
		v.add_child(grid)
		h = grid
		heads = heads.slice(3) + heads.slice(0, 3)
	else:
		h = _row(v)
		h.add_theme_constant_override("separation", 8)
	h.name = "Cells"
	for x in heads:
		var c := _column(h, -4)
		c.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		c.size_flags_stretch_ratio = x[1]
		for l in [_label(x[0], 18 if large else 16, 0.7), _label("", 28 if large else 23)]:
			l.clip_text = true
			c.add_child(l)
		if JUDGES.has(x[0]):
			(c.get_child(0) as Label).add_theme_color_override("font_color", JUDGES[x[0]])
	return p


func _row_text(row: Control, color: Color, left: String, right: String, small := "") -> void:
	(row.get_theme_stylebox("panel") as StyleBoxFlat).border_color = color
	var v := row.get_child(0)
	var h := v.get_child(0)
	(h.get_child(0) as Label).text = left
	(h.get_node("Right") as Label).text = right
	var s := v.get_child(1) as Label
	s.text = small
	s.visible = small != ""


func _label(s: String, size: int, alpha := 1.0) -> Label:
	var l := Label.new()
	l.text = s
	l.mouse_filter = Control.MOUSE_FILTER_IGNORE
	l.add_theme_font_override("font", _font)
	l.add_theme_font_size_override("font_size", size)
	l.add_theme_color_override("font_color", Color(1, 1, 1, alpha))
	return l


func _panel() -> PanelContainer:
	var p := _surface(_layer, 24)
	(p.get_theme_stylebox("panel") as StyleBoxFlat).bg_color = Color("#0c0c0cf7")
	return p


func _column(parent: Control, gap: int) -> VBoxContainer:
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", gap)
	parent.add_child(v)
	return v


func _row(parent: Control) -> HBoxContainer:
	var h := HBoxContainer.new()
	h.add_theme_constant_override("separation", 12)
	parent.add_child(h)
	return h


func _edit(hint: String, limit: int) -> LineEdit:
	var e := LineEdit.new()
	e.placeholder_text = hint
	e.max_length = limit
	e.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	e.add_theme_font_override("font", _font)
	e.add_theme_font_size_override("font_size", 24)
	e.custom_minimum_size.y = 58
	e.add_theme_color_override("font_color", Color.WHITE)
	e.add_theme_color_override("font_placeholder_color", Color("#969696"))
	for st in ["normal", "focus"]:
		var style := _style("LineEdit", st)
		style.set_content_margin_all(14)
		e.add_theme_stylebox_override(st, style)
	return e


func _button(s: String, action: Callable, strong := false) -> Button:
	var b := Button.new()
	b.text = s
	b.focus_mode = Control.FOCUS_NONE
	b.pressed.connect(action)
	b.add_theme_font_override("font", _font)
	b.add_theme_font_size_override("font_size", 28)
	for st in ["normal", "hover", "pressed", "disabled"]:
		var box := _style("Button", st)
		if strong and st == "normal":
			box.border_color = RED
		if st == "hover":
			box.bg_color = Color("#671819dc")
		box.content_margin_left = 20
		box.content_margin_right = 20
		box.content_margin_top = 9
		box.content_margin_bottom = 9
		b.add_theme_stylebox_override(st, box)
	b.add_theme_color_override("font_color", Color.WHITE if strong else Color("#dfdfdf"))
	b.add_theme_color_override("font_disabled_color", Color(1, 1, 1, 0.35))
	return b


# ============================================================ 영어 (코드 안의 한국어가 열쇠. 화면에 새 글을 넣으면 여기에도 넣는다)
const EN := {
	"응답이 늦어 스킵을 취소했어요.": "Skip canceled. A reply was late.",
	"응답 확인 중": "Checking players",
	"표시된 내용만 이 PC에 저장합니다. 자동 전송하지 않습니다.": "Only the preview below is saved on this PC. Nothing is sent automatically.",
	"저장 완료": "Saved",
	"진단 파일을 저장하지 못했어요.": "Could not save the diagnostic report.",
	"진단 보고서": "Diagnostics",
	"폴더 열기": "Open folder",
	"파일로 저장": "Save file",
	"스킵 위치가 다를 수 있어요. 전원 동의 시 같은 곡의 대기실로 돌아갑니다.": "Skip positions may differ. Vote to return to the room with this song.",
	"난이도 혼합": "Mixed charts",
	"방장 음원 받기": "Get host audio",
	"다시 확인": "Recheck",
	"다시 연주 요청  %d/%d": "Vote to replay  %d/%d",
	"음원 불일치": "Audio mismatch",
	"음원 확인 중": "Checking audio",
	"음원 확인 불가": "Audio unverified",
	"목록 요청 중": "Requesting files",
	"레벨 받는 중": "Getting level",
	"추가 채보 받는 중": "Getting charts",
	"영상 받는 중": "Getting video",
	"받기 실패": "Download failed",
	"음원 일치": "Audio matches",
	"버전 확인 중": "Checking version",
	"다음 곡 파일 목록 확인 완료": "Next song file list checked",
	"다음 곡이 내 PC에 있어요.": "Next song available locally",
	"설정·버전 확인 중": "Checking settings and version",
	"방장과 음원이 달라요. 원본을 보존하고 별도 폴더로 받으세요.": "Your audio differs. Get a separate copy from the host to keep your original.",
	"%s 님의 음원이 달라요. 방장 음원을 다시 받아야 해요.": "%s has different audio and needs the host’s copy.",
	"음원 확인 불가 · 방장 버전을 확인해 주세요.": "Audio unverified. Check the host’s version.",
	"   ·   추가 채보 받는 중 %d%%": "   ·   Getting charts %d%%",
	"건너뛰기": "Skip",
	"찬성 완료": "Voted",
	"곧 건너뛰어요": "Skipping soon",
	"%d초": "%ds",
	"내 난이도": "My difficulty",
	"현재 곡과 같은 음원 파일을 쓰는 난이도만 보여요.": "Only difficulties using the same audio file are shown.",
	"노트 %d개": "%d notes",
	"방 기준": "Room default",
	"선택 중": "Selected",
	"각자 다른 난이도로 연주하려면 모두 0.10.0 이상이어야 해요.": "Individual difficulties require version 0.10.0 or later for everyone.",
	"대기열에서 ▶를 눌러 첫 곡을 골라 주세요.": "Press ▶ in the queue to select the first song.",
	"플레이 모드": "Play modes",
	"배속": "Speed",
	"기본": "Normal",
	"여운": "Afterglow",
	"바늘눈": "Needle eye",
	"틈새": "Glimpse",
	"노트와 도형이 보이는 구간": "Note and shape visibility",
	"노트와 도형이 처음부터 끝까지 보여요.": "Notes and shapes stay visible across the entire lane.",
	"판정선까지 3분의 1이 남으면 완전히 사라져요.": "Notes fade away before the final third of the lane.",
	"판정 원 앞 40%가 보여요. 배속을 올리면 더 멀리 보여요.": "See the final 40% of the lane. Higher speeds widen the view.",
	"위쪽 타이밍 노트만 숨겨요. 아래 도형과 판정 원은 그대로 보여요.": "Hide only the timing notes. Shapes and the hit circle stay visible.",
	"레인 가운데를 지나는 동안만 보여요. 박자를 기억하세요.": "Only the middle of the lane is visible. Remember the rhythm.",
	"모두 초기화": "Reset all",
	"모두에게 적용되며 준비가 풀려요.": "Changes apply to everyone and reset readiness.",
	"적용": "Apply",
	"켜짐": "On",
	"꺼짐": "Off",
	"시야 모드를 확인하고 있어요. 모두 0.8.0 이상이어야 해요.": "Checking visibility support. Everyone needs version 0.8.0 or later.",
	"방장만 추가": "Host only",
	"모두 추가 가능": "Everyone can add",
	"한 명씩 교대": "Round robin",
	"추가 순서": "In order",
	"수정": "Edit",
	"곡 교체": "Replace song",
	"계속 보기": "Stay here",
	"같이 하기": "Multiplayer",
	"닫기": "Close",
	"이름": "Name",
	"친구에게 보일 이름": "Shown to your friends",
	"방 번호": "Room code",
	"친구가 알려 준 6자리": "6 digits from your friend",
	"들어가기": "Join",
	"새 방 만들기": "Create a room",
	"그만두기": "Cancel",
	"새 버전이 나왔어요: %s": "A new version is out: %s",
	"받기": "Get it",
	"방 번호는 숫자 6자리예요.": "A room code has 6 digits.",
	"서버 주소가 없어요. ENSO 같이 하기 프로그램을 다시 켜 주세요.": "No server address. Please open the ENSO Multi program again.",
	"이름을 먼저 적어 주세요.": "Enter your name first.",
	"연결하는 중…": "Connecting…",
	"연결하는 중… (다시 해 보는 중 %d/%d)": "Connecting… (try %d of %d)",
	"서버에 연결할 수 없어요. 인터넷이나 백신 설정을 확인해 주세요.": "Can't reach the server. Check your internet or antivirus settings.",
	"연결이 끊겼어요. 인터넷을 확인하고 같은 번호로 다시 들어가 주세요.": "The connection was lost. Check your internet, then join again with the same code.",
	"방의 게임 버전은 %s 이에요. 같은 버전이어야 해요.": "This room uses ENSO %s. Everyone needs the same version.",
	"방이 없어졌어요. 새 방을 만들어 주세요.": "The room is gone. Please create a new one.",
	"그런 방이 없어요. 번호를 확인해 주세요.": "There is no such room. Check the code.",
	"방이 꽉 찼어요. (4명까지)": "The room is full. (up to 4 players)",
	"방을 못 만들었어요. 다시 해 주세요.": "Couldn't create a room. Please try again.",
	"ENSO 같이 하기 프로그램을 새 버전으로 바꿔 주세요.": "Please update the ENSO Multi program.",
	"들어갈 수 없어요.": "Can't join this room.",
	"방 ": "Room ",
	"  (연결 끊김)": "  (disconnected)",
	"번호 복사": "Copy code",
	"나가기": "Leave",
	" (나)": " (you)",
	"방장": "Host",
	"방장 넘기기": "Make host",
	"준비 완료": "Ready",
	"준비 중": "Not ready",
	"연결 끊김": "Disconnected",
	"그만뒀어요": "Quit",
	"끝": "Finished",
	"치는 중": "Playing",
	"레벨 없음": "Needs the level",
	"레벨 받는 중 %d%%": "Getting level %d%%",
	"아직 고른 곡이 없어요": "No song picked yet",
	"인터넷이 끊겨서 다시 연결하는 중이에요…": "Connection lost. Reconnecting…",
	"다른 사람이 아직 치고 있어요.": "Someone is still playing.",
	"위의 ‘곡 고르기’를 눌러 첫 곡을 골라 주세요.": "Press 'Choose song' above to pick your first song.",
	"친구와 같이 하기": "Play together",
	"혼자 연습하거나 최대 4명이 함께 연주해요.": "Practice solo or play with up to 4 players.",
	"방 이름": "Room name",
	"비워 두면 내 이름을 써요": "Leave blank to use your name",
	"곡 고르기": "Choose song",
	"친구 방에 들어가기": "Join a room",
	"없는 곡은 방에서 자동으로 받아요.": "Missing songs download automatically.",
	"취소": "Cancel",
	"현재 곡": "Current song",
	"참가자": "Players",
	"다음 곡": "Up next",
	"＋  대기열에 추가": "＋  Add to queue",
	"채팅": "Chat",
	"메시지 입력": "Message",
	"전송": "Send",
	"대기열이 비어 있어요.": "The queue is empty.",
	"한 판이 끝나면 다음 곡을 불러와요.": "The next song loads after the round.",
	"대기열에서 빼기": "Remove from queue",
	"속도 측정 중…": "Measuring speed…",
	"%s   ·   약 %d초 남음": "%s   ·   ~%ds left",
	"첫 곡은 나중에 골라도 돼요.": "You can choose a song later.",
	"%s의 방": "%s's room",
	"서버 응답  %d ms": "Ping  %d ms",
	"모두 준비됐어요. 시작을 눌러 주세요.": "Everyone is ready. Press Start.",
	"곡을 불러오지 못했어요. 다시 골라 주세요.": "Could not load that song. Choose another one.",
	"오른쪽 목록에서 곡과 난이도를 고르세요.": "Pick a song and difficulty from the list on the right.",
	"내 PC에 이 곡이 없어요. 다른 곡을 골라 주세요.": "You do not have this song. Choose another one.",
	"바로 시작하거나 컴퓨터를 추가해 보세요.": "Start now or add a computer opponent.",
	"혼자 연습": "Solo practice",
	"다시 연습": "Practice again",
	"나": "You",
	"쉬움": "Easy",
	"보통": "Normal",
	"어려움": "Hard",
	"퍼펙트": "Perfect",
	"난이도": "Difficulty",
	"＋ 컴퓨터 추가": "＋ Add CPU",
	"각자 선택": "Individual modes",
	"같은 모드": "Shared mode",
	"내 모드": "My mode",
	"연습할 시야와 배속을 골라 주세요.": "Pick a mode and speed to practice.",
	"내 시야만 바뀌어요. 방 배속은 %.2fx예요.": "Only your view changes. Room speed is %.2fx.",
	"시야는 각자 고르고 배속은 모두 같아요.": "Everyone chooses their view and shares the same speed.",
	"개인 모드와 컴퓨터를 쓰려면 모두 0.9.0 이상이어야 해요.": "Individual modes and CPU opponents need version 0.9.0 or later for everyone.",
	"컴퓨터의 난이도를 눌러 변경할 수 있어요. 퍼펙트는 모든 노트를 맞혀요.": "Click a CPU difficulty to change it. Perfect hits every note.",
	"%s 님이 다시 들어오기를 기다리는 중…": "Waiting for %s to come back…",
	"%s 님에게 레벨을 보내는 중이에요.": "Sending the level to %s…",
	"모두 준비하면 시작할 수 있어요.": "You can start when everyone is ready.",
	"방장이 곡을 고르고 있어요.": "The host is picking a song.",
	"배속 %.2fx": "Speed %.2fx",
	"   ·   영상 받는 중 %d%%": "   ·   Getting video %d%%",
	"이 레벨이 내 PC에 없어서 받고 있어요. (%.1f MiB)": "You don't have this level, so it is being sent to you. (%.1f MiB)",
	"레벨을 못 받고 있어요. 방장에게 ensz 파일을 받아서 가져온 뒤 '다시 찾기'를 눌러도 돼요.": "The level isn't coming through. You can also import the host's .ensz file and press 'Search again'.",
	"이 레벨이 내 PC에 없어서 부탁하는 중이에요…": "You don't have this level. Asking for it…",
	"선택한 곡으로": "Use this song",
	"시작": "Start",
	"준비": "Ready",
	"준비 취소": "Cancel ready",
	"다시 찾기": "Search again",
	"곧 시작해요!": "Get ready!",
	"다른 사람을 기다리는 중…": "Waiting for the others…",
	"다시 연결하는 중…": "Reconnecting…",
	"이번 판을 그만할까요? (멈추지 않고 계속 흘러가요)": "Quit this match? (The song keeps playing.)",
	"계속 치기": "Keep playing",
	"그만하기": "Quit",
	"나갔어요": "Left",
	"순위": "Results",
	"정확도": "Accuracy",
	"최대 콤보": "Max combo",
	"전적": "History",
	"뒤로": "Back",
	"참여한 방": "Sessions",
	"플레이한 곡": "Songs",
	"%d판": "%d rounds",
	"아직 전적이 없어요. 친구와 한 판을 마치면 여기에 남아요.": "Finish a round with friends to see your history here.",
	"전적을 저장하지 못했어요. 디스크 공간을 확인해 주세요.": "Could not save history. Check your disk space.",
	"1등": "1st",
	"2등": "2nd",
	"3등": "3rd",
	"4등": "4th",
	"끊겼어요  ": "Disconnected  ",
	"치는 중  ": "Playing  ",
	"다른 사람이 끝나기를 기다리는 중…": "Waiting for the others to finish…",
	"대기실로": "Back to the room",
}
