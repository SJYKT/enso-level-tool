extends Node
# ENSO 같이 하기 프로그램이 넣은 파일 (게임 파일은 그대로). 게임 폴더의 override.cfg 에서 EnsoMulti 줄을 지우면 원래대로 돌아간다.
# 하는 일: 방 번호로 모이기, 같은 곡을 동시에 시작하기, 서로의 점수를 실시간으로 보여 주기.
# 판정은 게임이 하던 그대로다. 게임 쪽 이름이 바뀌어도 게임이 멈추지 않게 get()/has_method() 로 확인하고 쓴다.
# 배포판 게임은 빈 객체를 건드리면 오류 없이 꺼지므로, 장면이 바뀌는 프레임을 특히 조심한다.

const PROTOCOL := 1
const CFG_PATH := "user://enso_multi.json"
const GAME_SCENE := "res://scenes/gameplay/game.tscn"
const WIN_SCENE := "res://scenes/gameplay/win_screen.tscn"
const LIST_SCENE := "res://scenes/menus/level_selector.tscn"
const LOADER := "res://scripts/ui/level_selector/level_loader.gd"
const COLORS := [Color("#7aa2ff"), Color("#ff9e64"), Color("#9ece6a"), Color("#e68cff")]
const CONNECT_MS := 10000
const PING_MS := 10000
const SCORE_MS := 200              # 점수는 1초에 다섯 번까지만 보낸다
const RESULT_SECONDS := 2.4        # 클리어 화면 숫자가 다 나온 뒤에 순위를 띄운다

var cfg := {"server": "", "name": ""}
var code := ""                     # 들어가 있는 방 번호

# ---- 연결
var _ws: WebSocketPeer = null
var _joined := false
var _try_until := 0
var _me := 0
var _next_ping := 0
var _pings := 0
var _best_rtt := 1.0e9
var _offset := 0.0                 # 서버 시각 - 내 시계 (ms)
var _why := ""

# ---- 방
var _room := {}
var _path := ""                    # 지금 곡이 내 PC 에 있는 곳
var _path_hash := ""
var _ready_on := false
var _speed := 1.0                  # 방장이 고르는 중인 배속

# ---- 경기
var _run := 0                      # 0 이면 경기 중이 아님
var _hold := false                 # 로딩을 끝내고 다 모이기를 기다리는 중
var _go_at := 0.0
var _frames := 0
var _sent_loaded := false
var _result_sent := false
var _scores := {}                  # id → {name, s, c, a, state}
var _last_score := ""
var _next_score := 0
var _rank := []
var _rank_at := 0
var _old_mods := {}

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
var _menu: PanelContainer
var _lobby: PanelContainer
var _board: VBoxContainer
var _wait_label: Label
var _ask: PanelContainer
var _result: PanelContainer
var _name_edit: LineEdit
var _code_edit: LineEdit
var _menu_msg: Label
var _ui := {}
var _font: SystemFont


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	process_priority = 1001
	_load_cfg()
	_build_ui()


func _load_cfg() -> void:
	if FileAccess.file_exists(CFG_PATH):
		var d = JSON.parse_string(FileAccess.get_file_as_string(CFG_PATH))
		if d is Dictionary:
			for k in d:
				cfg[k] = d[k]


func _save_cfg() -> void:
	var f := FileAccess.open(CFG_PATH, FileAccess.WRITE)
	if f != null:
		f.store_string(JSON.stringify(cfg, " ") + "\n")


func _process(_delta: float) -> void:
	_net()
	if get_tree().current_scene == null:
		return
	_watch_scene()
	if _run != 0 and _where == GAME_SCENE:
		_watch_match()
	_update_ui()


func _notification(what: int) -> void:
	if (what == NOTIFICATION_WM_CLOSE_REQUEST or what == NOTIFICATION_EXIT_TREE) and _ws != null:
		_ws.close()
		_ws.poll()


# ============================================================ 연결
func _connect_room(room: String) -> void:
	if _ws != null:
		return
	var server := str(cfg.get("server", ""))
	if server == "":
		_say("서버 주소가 없어요. ENSO 같이 하기 프로그램을 다시 켜 주세요.")
		return
	cfg["name"] = _name_edit.text.strip_edges()
	if cfg["name"] == "":
		_say("이름을 먼저 적어 주세요.")
		return
	_save_cfg()
	var url := "%s/ws?v=%d&game=%s&name=%s" % [server.trim_suffix("/"), PROTOCOL,
		str(ProjectSettings.get_setting("application/config/version", "")).uri_encode(), str(cfg["name"]).uri_encode()]
	if room != "":
		url += "&room=" + room
	_ws = WebSocketPeer.new()
	_why = ""
	_joined = false
	_try_until = Time.get_ticks_msec() + CONNECT_MS
	_say("연결하는 중…")
	if _ws.connect_to_url(url) != OK:
		_ws = null
		_say("서버에 연결할 수 없어요.")


func _net() -> void:
	if _ws == null:
		return
	_ws.poll()
	while _ws != null and _ws.get_ready_state() != WebSocketPeer.STATE_CONNECTING and _ws.get_available_packet_count() > 0:
		var d = JSON.parse_string(_ws.get_packet().get_string_from_utf8())
		if d is Dictionary:
			_on_message(d)
	if _ws == null:
		return
	var st := _ws.get_ready_state()
	if st == WebSocketPeer.STATE_CLOSED:
		_lost()
		return
	var now := Time.get_ticks_msec()
	if not _joined:
		if now > _try_until:
			_lost()
		return
	if now >= _next_ping:
		_pings += 1
		_next_ping = now + (250 if _pings < 6 else PING_MS)     # 처음 몇 번은 시계를 맞추려고 잇달아 보낸다
		_send({"t": "ping", "c": _clock()})


func _clock() -> float:
	return Time.get_ticks_usec() / 1000.0


func _send(d: Dictionary) -> void:
	if _ws != null and _ws.get_ready_state() == WebSocketPeer.STATE_OPEN:
		_ws.send_text(JSON.stringify(d))


# 끊겼다. 치는 중이면 그 판은 혼자 끝까지 칠 수 있게 그대로 둔다.
func _lost() -> void:
	var was := _joined
	_ws = null
	_joined = false
	code = ""
	_room = {}
	_ready_on = false
	_open = true
	if _why != "":
		_say(_why)
	else:
		_say("연결이 끊겼어요." if was else "서버에 연결할 수 없어요. 인터넷을 확인해 주세요.")
	if _run != 0:
		for id in _scores:
			if id != _me and _scores[id]["state"] != "done":
				_scores[id]["state"] = "left"
		if _hold:
			_go_at = _clock()


func _leave() -> void:
	if _ws != null:
		_ws.close()
		_ws.poll()
	_ws = null
	_joined = false
	code = ""
	_room = {}
	_ready_on = false
	_say("")


func _on_message(d: Dictionary) -> void:
	match str(d.get("t", "")):
		"hi":
			_joined = true
			_me = int(d.get("id", 0))
			code = str(d.get("code", ""))
			_pings = 0
			_next_ping = 0
			_best_rtt = 1.0e9
			_path = ""
			_path_hash = ""
			_ready_on = false
			_say("")
		"bye":
			_why = _reason(str(d.get("why", "")))
		"pong":
			var now := _clock()
			var rtt := now - float(d.get("c", now))
			if rtt <= _best_rtt + 1.0:         # 가장 빨리 돌아온 것이 가장 정확하다
				_best_rtt = minf(rtt, _best_rtt)
				_offset = float(d.get("now", 0.0)) + rtt / 2.0 - now
		"room":
			_on_room(d)
		"load":
			_start_match(int(d.get("run", 0)))
		"go":
			if int(d.get("run", 0)) == _run:
				_go_at = float(d.get("at", 0.0)) - _offset
		"score":
			_on_score(d)
		"left":
			var id := int(d.get("id", 0))
			if _scores.has(id) and _scores[id]["state"] != "done":
				_scores[id]["state"] = "left"
		"over":
			if d.get("rank") is Array and int(d.get("run", 0)) == _run:
				_rank = d["rank"]


func _reason(why: String) -> String:
	if why.begins_with("game:"):
		return "방의 게임 버전은 %s 이에요. 같은 버전이어야 해요." % why.substr(5)
	return {"no_room": "그런 방이 없어요. 번호를 확인해 주세요.", "full": "방이 꽉 찼어요. (4명까지)",
		"playing": "지금 경기 중이에요. 끝난 뒤에 들어와 주세요.", "busy": "방을 못 만들었어요. 다시 해 주세요.",
		"version": "ENSO 같이 하기 프로그램을 새 버전으로 바꿔 주세요."}.get(why, "들어갈 수 없어요.")


# ============================================================ 방
func _on_room(d: Dictionary) -> void:
	_room = d
	var chart = d.get("chart")
	var hash := str(chart.get("hash", "")) if chart is Dictionary else ""
	for p in _players():
		if int(p.get("id", 0)) == _me:
			_ready_on = bool(p.get("ready", false))
	if hash != "" and hash != _path_hash:
		_path_hash = hash
		_find_level()
	if not _is_host():
		_speed = float(d.get("speed", 1.0))


func _players() -> Array:
	var p = _room.get("players")
	return p if p is Array else []


func _is_host() -> bool:
	return _joined and int(_room.get("host", 0)) == _me


# 방장이 고른 레벨을 내 PC 에서 찾는다 (파일 내용이 똑같은 것)
func _find_level() -> void:
	_path = ""
	var chart = _room.get("chart")
	if not (chart is Dictionary):
		return
	var size := int(chart.get("size", -1))
	for root in ["user://levels", "res://levels"]:
		for path in _charts_in(root):
			var f := FileAccess.open(path, FileAccess.READ)
			if f == null or int(f.get_length()) != size:
				continue
			f.close()
			if FileAccess.get_sha256(path) == _path_hash:
				_path = path
				break
		if _path != "":
			break
	if not _is_host():
		_send({"t": "ready", "on": false, "have": _path != "", "hash": _path_hash})
		if _path != "":
			_preview()


func _charts_in(root: String) -> PackedStringArray:
	var out := PackedStringArray()
	if not DirAccess.dir_exists_absolute(root):
		return out
	for sub in DirAccess.get_directories_at(root):
		for f in DirAccess.get_files_at(root.path_join(sub)):
			if f.get_extension().to_lower() == "enso":
				out.append(root.path_join(sub).path_join(f))
	return out


# 방장이 고른 곡을 내 레벨 선택 화면에도 띄운다
func _preview() -> void:
	var s := get_tree().current_scene
	if s != null and s.scene_file_path == LIST_SCENE and s.has_method("_on_level_item_hovered"):
		s.call("_on_level_item_hovered", _path, true)


func _pick() -> void:
	var s := get_tree().current_scene
	if s == null or s.scene_file_path != LIST_SCENE:
		return
	var list := s.find_child("Level List", true, false)
	var path := str(list.call("get_selected_chart_path")) if list != null and list.has_method("get_selected_chart_path") else ""
	if path == "":
		return
	var chart = load(LOADER).load_chart(path)
	if chart == null or chart.is_empty():
		return
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		return
	var size := int(f.get_length())
	f.close()
	_path = path
	_path_hash = FileAccess.get_sha256(path)
	_send({"t": "pick", "speed": _speed, "chart": {"hash": _path_hash, "size": size,
		"title": str(_call(chart, "get_song_title", "")), "artist": str(_call(chart, "get_song_source", "")),
		"diff": path.get_file().get_basename().lstrip("_"), "mapper": str(_call(chart, "get_mapper", "")),
		"stars": float(_call(chart, "get_od", 0.0)), "notes": int(_call(chart, "note_count", 0))}})


func _set_speed(step: int) -> void:
	_speed = clampf(snappedf(_speed + step * 0.05, 0.05), 0.5, 2.0)
	if _room.get("chart") is Dictionary and _path != "":      # 이미 고른 곡이면 배속만 바꿔서 다시 알린다
		_send({"t": "pick", "speed": _speed, "chart": _room["chart"]})


func _toggle_ready() -> void:
	if _path == "":
		_find_level()                  # 그사이에 레벨을 가져왔을 수도 있다
	if _path != "":
		_send({"t": "ready", "on": not _ready_on, "have": true, "hash": _path_hash})


func _all_ready() -> bool:
	if not (_room.get("chart") is Dictionary) or _players().size() < 2 or _path == "":
		return false
	for p in _players():
		if int(p.get("id", 0)) != _me and not bool(p.get("ready", false)):
			return false
	return true


func _call(o, m: String, default):
	return o.call(m) if o != null and o.has_method(m) else default


# ============================================================ 경기
func _start_match(run: int) -> void:
	_run = run
	_hold = true
	_go_at = 0.0
	_frames = 0
	_sent_loaded = false
	_result_sent = false
	_last_score = ""
	_next_score = 0
	_rank = []
	_ask.visible = false
	_scores = {}
	for p in _players():
		_scores[int(p["id"])] = {"name": str(p["name"]), "s": 1000000, "c": 0, "a": 100.0, "state": "playing"}
	var chart = load(LOADER).load_chart(_path) if _path != "" else null
	if chart == null or chart.is_empty():
		_send({"t": "done", "run": run, "quit": true})
		_run = 0
		return
	_set_mods()
	var focus := get_viewport().gui_get_focus_owner()
	if focus != null:
		focus.release_focus()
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
	_acc = null
	_receptor = null
	_animator = null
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
		_send({"t": "ready", "on": false, "have": _path != "", "hash": _path_hash})
	if _where == LIST_SCENE and _joined and _path != "" and not _is_host():
		_preview.call_deferred()


func _find(s: Node, n: String) -> Node:
	if s == null:
		return null
	var x := s.get_node_or_null("%" + n)
	return x if x != null else s.find_child(n, true, false)


func _enter_match(s: Node) -> void:
	_acc = _find(s, "accuracy_manager")
	_receptor = _find(s, "beat_receptor")
	_animator = _find(s, "animator") as AnimationPlayer
	var pause := s.find_child("PauseScreen", true, false)
	if pause != null:                  # 같이 치는 중에는 일시정지가 없다
		pause.set_process_unhandled_input(false)
	if _animator != null and _hold:
		_animator.pause()              # 다 모일 때까지 시작 애니메이션에서 멈춰 둔다


func _watch_match() -> void:
	if _hold:
		_frames += 1
		if not _sent_loaded and _frames > 10 and _game_loaded():
			_sent_loaded = true
			_send({"t": "loaded", "run": _run})
		if _go_at > 0.0 and _clock() >= _go_at:
			_hold = false
			if is_instance_valid(_animator):
				_animator.play()
		return
	if not is_instance_valid(_acc):
		return
	var now := Time.get_ticks_msec()
	if now < _next_score:
		return
	var m := _measure()
	var key := "%d/%d/%.2f" % [m["s"], m["c"], m["a"]]
	if key == _last_score:
		return
	_last_score = key
	_next_score = now + SCORE_MS
	_put_score(_me, m)
	_send({"t": "score", "run": _run, "s": m["s"], "c": m["c"], "a": m["a"]})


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
	var ratio := clampf(float(best) / float(n), 0.0, 1.0) if n > 0 else 1.0
	var m := get_node_or_null("/root/Mods")
	var mult = m.get("score_multiplier") if m != null else null
	var s := roundi((int(1000000 * (acc / 100.0 * 0.3 + ratio * 0.7)) + (int(bonus) if bonus != null else 0)) * (float(mult) if mult != null else 1.0))
	return {"s": s, "c": int(_acc.get("combo")), "a": acc}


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
	if d.has("state"):
		x["state"] = str(d["state"])


func _on_score(d: Dictionary) -> void:
	if int(d.get("id", 0)) != _me:
		_put_score(int(d.get("id", 0)), d)


func _finish() -> void:
	_result_sent = true
	_ask.visible = false
	_rank_at = Time.get_ticks_msec() + int(RESULT_SECONDS * 1000.0)
	var d := {"s": int(_global("result_score")), "c": int(_global("result_combo")), "a": float(_global("result_accuracy")), "state": "done"}
	_put_score(_me, d)
	_send({"t": "done", "run": _run, "s": d["s"], "c": d["c"], "a": d["a"]})


func _quit_match() -> void:
	if _run != 0 and not _result_sent:
		_send({"t": "done", "run": _run, "quit": true})
	_ask.visible = false
	_run = 0
	_hold = false


func _go_list() -> void:
	_quit_match()
	_open = true
	get_tree().change_scene_to_file(LIST_SCENE)


func _input(event: InputEvent) -> void:
	if _run == 0 or _where != GAME_SCENE:
		return
	if (InputMap.has_action("pause") and event.is_action_pressed("pause")) or event.is_action_pressed("ui_cancel"):
		_ask.visible = not _ask.visible
		get_viewport().set_input_as_handled()


# ============================================================ 화면
func _build_ui() -> void:
	_font = SystemFont.new()
	_font.font_names = PackedStringArray(["Malgun Gothic", "맑은 고딕", "Noto Sans CJK KR", "Noto Sans KR", "sans-serif"])
	_font.font_weight = 600
	_layer = CanvasLayer.new()
	_layer.layer = 91
	add_child(_layer)

	_open_btn = _button("같이 하기", func(): _open = true)
	_layer.add_child(_open_btn)
	_build_menu()
	_build_lobby()

	_board = VBoxContainer.new()
	_board.add_theme_constant_override("separation", 6)
	_board.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_layer.add_child(_board)

	_wait_label = _label("", 40)
	_wait_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_wait_label.add_theme_color_override("font_outline_color", Color(0, 0, 0, 0.8))
	_wait_label.add_theme_constant_override("outline_size", 10)
	_layer.add_child(_wait_label)

	_ask = _panel()
	var v := _column(_ask, 18)
	v.add_child(_label("이번 판을 그만할까요? (멈추지 않고 계속 흘러가요)", 28))
	var h := _row(v)
	h.add_child(_button("계속 치기", func(): _ask.visible = false, true))
	h.add_child(_button("그만하기", _go_list))
	_ask.visible = false

	_result = _panel()
	v = _column(_result, 14)
	v.add_child(_label("순위", 40))
	_ui["rank"] = _column(v, 8)
	_ui["rank_msg"] = _label("", 24, 0.7)
	v.add_child(_ui["rank_msg"])
	v.add_child(_button("대기실로", _go_list, true))


func _build_menu() -> void:
	_menu = _panel()
	var v := _column(_menu, 16)
	var h := _row(v)
	var t := _label("같이 하기", 40)
	t.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	h.add_child(t)
	h.add_child(_button("닫기", func(): _open = false))
	h = _row(v)
	h.add_child(_label("이름", 28, 0.7))
	_name_edit = _edit("친구에게 보일 이름", 16)
	_name_edit.name = "Name"
	_name_edit.text = str(cfg.get("name", ""))
	h.add_child(_name_edit)
	h = _row(v)
	h.add_child(_label("방 번호", 28, 0.7))
	_code_edit = _edit("친구가 알려 준 6자리", 6)
	_code_edit.name = "Code"
	_code_edit.text_submitted.connect(func(_t): _join())
	h.add_child(_code_edit)
	h.add_child(_button("들어가기", _join))
	var make := _button("새 방 만들기", func(): _connect_room(""), true)
	v.add_child(make)
	_menu_msg = _label("", 26)
	_menu_msg.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	v.add_child(_menu_msg)


func _join() -> void:
	var c := ""
	for ch in _code_edit.text:
		if ch >= "0" and ch <= "9":
			c += ch
	if c.length() != 6:
		_say("방 번호는 숫자 6자리예요.")
		return
	_connect_room(c)


func _build_lobby() -> void:
	_lobby = _panel()
	var v := _column(_lobby, 10)
	var h := _row(v)
	_ui["code"] = _label("", 38)
	_ui["code"].size_flags_horizontal = Control.SIZE_EXPAND_FILL
	h.add_child(_ui["code"])
	_ui["copy"] = _button("번호 복사", func(): DisplayServer.clipboard_set(code))
	h.add_child(_ui["copy"])
	h.add_child(_button("나가기", _leave))
	_ui["players"] = _column(v, 4)
	_ui["players"].size_flags_vertical = Control.SIZE_EXPAND_FILL
	_ui["song"] = _label("", 26)
	_ui["song"].clip_text = true
	_ui["song"].text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	v.add_child(_ui["song"])
	_ui["note"] = _label("", 22, 0.7)
	_ui["note"].autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	v.add_child(_ui["note"])
	h = _row(v)
	_ui["host_row"] = h
	_ui["pick"] = _button("선택한 곡으로", _pick)
	h.add_child(_ui["pick"])
	h.add_child(_button("-", _set_speed.bind(-1)))
	_ui["speed"] = _label("", 28)
	_ui["speed"].custom_minimum_size.x = 100
	_ui["speed"].horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	h.add_child(_ui["speed"])
	h.add_child(_button("+", _set_speed.bind(1)))
	_ui["start"] = _button("시작", func(): _send({"t": "start"}), true)
	_ui["start"].size_flags_horizontal = Control.SIZE_EXPAND_FILL
	h.add_child(_ui["start"])
	_ui["ready"] = _button("준비", _toggle_ready, true)
	v.add_child(_ui["ready"])


func _say(s: String) -> void:
	_menu_msg.text = s


func _update_ui() -> void:
	var v := get_viewport().get_visible_rect().size
	var u := v.y / 1080.0
	_layer.scale = Vector2(u, u)       # 게임과 같이 세로 1080 기준으로 그린다
	_view = v / u
	var in_list := _where == LIST_SCENE
	_open_btn.visible = in_list and not _joined and not _open
	_menu.visible = in_list and not _joined and _open
	_lobby.visible = in_list and _joined
	_open_btn.position = Vector2(640, 968)
	# 왼쪽의 모디파이어·그리기 칸을 덮는다. 방에 있는 동안 혼자 시작해 버리지 않고, 곡 목록은 그대로 쓸 수 있다.
	for p in [_menu, _lobby]:
		_place(p, Rect2(38, 552, 880, 490))
	if _lobby.visible:
		_update_lobby()
	var playing := _run != 0 and _where == GAME_SCENE
	_board.visible = playing
	_wait_label.visible = playing and _hold
	_ask.visible = _ask.visible and playing
	if playing:
		_update_board()
		if _hold:
			_wait_label.text = "다른 사람을 기다리는 중…" if _go_at <= 0.0 else "곧 시작해요!"
			_wait_label.size = Vector2(_view.x, 60)
			_wait_label.position = Vector2(0, _view.y * 0.62)
		if _ask.visible:
			_center(_ask, 0.5)
	_result.visible = _run != 0 and _where == WIN_SCENE and Time.get_ticks_msec() >= _rank_at
	if _result.visible:
		_update_result()
		_center(_result, 0.4)
		_result.position.x = _view.x * 0.75 - _result.size.x / 2.0   # 점수는 보이게 오른쪽 등급 글자 위에


func _place(c: Control, r: Rect2) -> void:
	if c.position != r.position or c.size != r.size:
		c.position = r.position
		c.size = r.size


func _center(c: Control, y: float) -> void:
	c.reset_size()
	c.position = Vector2((_view.x - c.size.x) / 2.0, (_view.y - c.size.y) * y)


func _color(id: int) -> Color:
	return COLORS[(id - 1) % COLORS.size()]


func _update_lobby() -> void:
	var host := _is_host()
	var idle := str(_room.get("phase", "lobby")) == "lobby"
	_ui["code"].text = "방 " + code
	var list := _players()
	var box: VBoxContainer = _ui["players"]
	_fit_rows(box, list.size())
	for i in list.size():
		var p: Dictionary = list[i]
		var id := int(p.get("id", 0))
		var state := "방장" if id == int(_room.get("host", 0)) else ("준비 완료" if bool(p.get("ready")) else "준비 중")
		if str(p.get("state", "lobby")) != "lobby":
			state = "그만뒀어요" if str(p.get("state")) == "quit" else ("끝" if str(p.get("state")) == "done" else "치는 중")
		elif id != int(_room.get("host", 0)) and _room.get("chart") is Dictionary and not bool(p.get("have")):
			state = "레벨 없음"
		_row_text(box.get_child(i), _color(id), str(p.get("name", "")) + (" (나)" if id == _me else ""), state)
	var c = _room.get("chart")
	if c is Dictionary:
		_ui["song"].text = "%s - %s [%s]  ★%.2f" % [c.get("title", ""), c.get("artist", ""), c.get("diff", ""), float(c.get("stars", 0.0))]
	else:
		_ui["song"].text = "아직 고른 곡이 없어요"
	var note := ""
	if not idle:
		note = "다른 사람이 아직 치고 있어요."
	elif host:
		if not (c is Dictionary):
			note = "오른쪽 목록에서 곡과 난이도를 고르고 '선택한 곡으로'를 누르세요."
		elif list.size() < 2:
			note = "친구에게 방 번호를 알려 주세요."
		elif not _all_ready():
			note = "모두 준비하면 시작할 수 있어요."
	elif not (c is Dictionary):
		note = "방장이 곡을 고르고 있어요."
	elif _path == "":
		note = "이 레벨이 내 PC에 없어요. 방장에게 ensz 파일을 받아서 가져온 뒤 다시 눌러 주세요."
	else:
		note = "배속 %.2fx" % _speed
	_ui["note"].text = note
	_ui["host_row"].visible = host
	_ui["ready"].visible = not host
	_ui["speed"].text = "%.2fx" % _speed
	_ui["pick"].disabled = not idle
	_ui["start"].disabled = not (idle and _all_ready())
	_ui["ready"].disabled = not idle or not (c is Dictionary)
	_ui["ready"].text = "다시 찾기" if c is Dictionary and _path == "" else ("준비 취소" if _ready_on else "준비")


func _order() -> Array:
	var ids := _scores.keys()
	ids.sort_custom(func(a, b):
		var x: Dictionary = _scores[a]
		var y: Dictionary = _scores[b]
		if _out(x) != _out(y):
			return _out(y)
		return x["s"] > y["s"] if x["s"] != y["s"] else a < b)
	return ids


func _out(x: Dictionary) -> bool:
	return x["state"] == "quit" or x["state"] == "left"


func _update_board() -> void:
	var ids := _order()
	_fit_rows(_board, ids.size(), true)
	for i in ids.size():
		var x: Dictionary = _scores[ids[i]]
		var info := "%dx   %.2f%%" % [x["c"], x["a"]]
		if x["state"] == "quit":
			info = "그만뒀어요"
		elif x["state"] == "left":
			info = "끊겼어요"
		var row := _board.get_child(i) as Control
		_row_text(row, _color(ids[i]), "%d  %s" % [i + 1, x["name"]], _comma(x["s"]), info)
		row.modulate.a = 0.45 if _out(x) else 1.0
	_board.reset_size()
	_board.position = Vector2(30, 430)


func _update_result() -> void:
	var rows := _rank
	var waiting := rows.is_empty() and _joined
	if rows.is_empty():
		for id in _order():
			var x: Dictionary = _scores[id].duplicate()
			x["id"] = id
			rows = rows + [x]
	var box: VBoxContainer = _ui["rank"]
	_fit_rows(box, rows.size())
	for i in rows.size():
		var r: Dictionary = rows[i]
		var id := int(r.get("id", 0))
		var st := str(r.get("state", "done"))
		var right := _comma(int(r.get("s", 0)))
		if st == "quit" or st == "left":
			right = "그만뒀어요"
		elif st == "playing":
			right = "치는 중 " + right
		else:
			right += "   %.2f%%" % float(r.get("a", 0.0))
		_row_text(box.get_child(i), _color(id), "%d  %s" % [i + 1, str(r.get("name", ""))], right)
	_ui["rank_msg"].text = "다른 사람이 끝나기를 기다리는 중…" if waiting else ""
	_ui["rank_msg"].visible = waiting


func _comma(n: int) -> String:
	var s := str(absi(n))
	var i := s.length() - 3
	while i > 0:
		s = s.insert(i, ",")
		i -= 3
	return s


# ---- 만들기 도우미
func _fit_rows(box: VBoxContainer, n: int, dark := false) -> void:
	while box.get_child_count() > n:
		var c := box.get_child(box.get_child_count() - 1)
		box.remove_child(c)
		c.queue_free()
	while box.get_child_count() < n:
		box.add_child(_player_row(dark))


# 색 막대 | 이름 | 오른쪽 글 (| 아래 작은 글)
func _player_row(dark: bool) -> Control:
	var p := PanelContainer.new()
	p.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var box := StyleBoxFlat.new()
	box.bg_color = Color(0, 0, 0, 0.45) if dark else Color(1, 1, 1, 0.05)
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
	h.add_child(_label("", 24 if dark else 26))
	v.add_child(_label("", 18, 0.7))
	return p


func _row_text(row: Control, color: Color, left: String, right: String, small := "") -> void:
	(row.get_theme_stylebox("panel") as StyleBoxFlat).border_color = color
	var v := row.get_child(0)
	var h := v.get_child(0)
	(h.get_child(0) as Label).text = left
	(h.get_child(1) as Label).text = right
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
	var p := PanelContainer.new()
	p.mouse_filter = Control.MOUSE_FILTER_STOP
	var box := StyleBoxFlat.new()
	box.bg_color = Color(0.06, 0.07, 0.11, 0.97)
	box.border_color = Color(1, 1, 1, 0.25)
	box.set_border_width_all(2)
	box.set_corner_radius_all(12)
	box.set_content_margin_all(24)
	p.add_theme_stylebox_override("panel", box)
	_layer.add_child(p)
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
	e.add_theme_font_size_override("font_size", 28)
	return e


func _button(s: String, action: Callable, strong := false) -> Button:
	var b := Button.new()
	b.text = s
	b.focus_mode = Control.FOCUS_NONE
	b.pressed.connect(action)
	b.add_theme_font_override("font", _font)
	b.add_theme_font_size_override("font_size", 28)
	var base := Color("#7aa2ff") if strong else Color("#2a3148")
	for st in {"normal": 0.0, "hover": 0.12, "pressed": -0.12, "disabled": 0.0}:
		var box := StyleBoxFlat.new()
		var d: float = {"hover": 0.12, "pressed": -0.12}.get(st, 0.0)
		box.bg_color = base.lightened(d) if d >= 0.0 else base.darkened(-d)
		if st == "disabled":
			box.bg_color = Color("#20263a")
		box.set_corner_radius_all(8)
		box.content_margin_left = 20
		box.content_margin_right = 20
		box.content_margin_top = 8
		box.content_margin_bottom = 8
		b.add_theme_stylebox_override(st, box)
	for c in ["font_color", "font_hover_color", "font_pressed_color", "font_focus_color", "font_hover_pressed_color"]:
		b.add_theme_color_override(c, Color("#0b0d16") if strong else Color(1, 1, 1, 0.92))
	b.add_theme_color_override("font_disabled_color", Color(1, 1, 1, 0.35))
	return b
