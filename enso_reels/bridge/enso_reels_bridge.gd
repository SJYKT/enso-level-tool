extends Node
# ENSO 릴스 프로그램이 넣은 파일 (게임 파일은 그대로). 게임 폴더의 override.cfg 를 지우면 원래대로 돌아간다.
# 하는 일: 실시간 DP 표시, 플레이 진행 상황을 릴스 프로그램(127.0.0.1)으로 보내기, 클리어 화면 버튼.
# 게임 쪽 이름이 바뀌어도 게임이 멈추지 않게 전부 get()/has_method() 로 확인하고 쓴다.

const PROTOCOL := 1
const CFG_PATH := "user://enso_reels.json"
const COVER_PATH := "user://enso_reels_cover.png"
const STATE_PATH := "user://enso_reels_state.txt"      # 어디까지 됐는지. 연결이 안 될 때 프로그램이 읽고 이유를 알려 준다
const GAME_SCENE := "res://scenes/gameplay/game.tscn"
const WIN_SCENE := "res://scenes/gameplay/win_screen.tscn"
const RESULT_SECONDS := 2.4        # 클리어 화면을 이만큼 녹화한 뒤에 버튼을 띄운다 (숫자 애니메이션 약 1.9초)
const RETRY_MS := 1500
# 같은 PC 라서 켜져 있으면 바로 연결된다. Windows 는 꺼져 있어도 오류 없이 계속 기다려서 적당히 끊고 다시 건다.
# 보안 프로그램이 검사하느라 늦게 통과시키는 PC 도 있어서 가끔은 오래 기다린다.
const WAITS_MS := [700, 700, 4000]

var cfg := {"port": 47631, "exe": "", "autostart": true, "dp": true, "button": true,
	"texts": {"make": "방금 플레이 릴스로 제작", "work": "릴스 만드는 중…", "off": "릴스 프로그램이 꺼져 있어요"}}

# ---- 연결
var _tcp: StreamPeerTCP = null
var _rx := PackedByteArray()
var _online := false
var _next_try := 0
var _give_up := 0
var _tries := 0
var _launched := false
var _seen := false             # 이번에 게임을 켠 뒤로 연결된 적이 있음

# ---- 플레이
var _scene_id := 0
var _run := 0
var _playing := false          # 지금 플레이 한 판을 따라가는 중
var _cleared := false          # 클리어 화면이 떠 있음
var _clear_ms := 0
var _acc: Node = null
var _receptor: Node = null
var _over: CanvasItem = null
var _notes := 0
var _stars := 0.0
var _last_key := ""
var _last_song_ms := 0
var _song_on := false
var _paused := false
var _start_msg := {}
var _dp := 0

# ---- 화면
var _layer: CanvasLayer
var _dp_label: Label
var _btn: Button = null
var _btn_action := ""
var _btn_state := ""
var _btn_text := ""
var _view := Vector2.ZERO
var _win := []


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	process_priority = 1000            # 게임이 이번 프레임 판정을 끝낸 다음에 읽는다
	_note("loaded")
	_load_cfg()
	_build_ui()
	var g := get_node_or_null("/root/Global")
	if g != null and g.has_signal("pause_game"):
		g.connect("pause_game", _on_pause)


func _load_cfg() -> void:
	if not FileAccess.file_exists(CFG_PATH):
		return
	var d = JSON.parse_string(FileAccess.get_file_as_string(CFG_PATH))
	if d is Dictionary:
		for k in d:
			cfg[k] = d[k]


func _process(_delta: float) -> void:
	_link()
	if get_tree().current_scene == null:
		return                         # 장면이 바뀌는 프레임에는 비어 있다. 배포판 게임은 빈 것을 건드리면 그대로 꺼진다
	_watch_scene()
	if _playing:
		_watch_play()
	_update_ui()


func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_CLOSE_REQUEST or what == NOTIFICATION_EXIT_TREE:
		if _playing:
			_playing = false
			_send({"e": "end", "why": "quit"})
			if _tcp != null:
				_tcp.poll()


# ============================================================ 연결
func _link() -> void:
	var now := Time.get_ticks_msec()
	if _tcp == null:
		if now < _next_try:
			return
		if _tries > 0 and not _playing:
			_load_cfg()                # 프로그램이 다른 통로를 열었을 수도 있다
		_give_up = now + int(WAITS_MS[_tries % WAITS_MS.size()])
		_tries += 1
		_tcp = StreamPeerTCP.new()
		if _tcp.connect_to_host("127.0.0.1", int(cfg.get("port", 47631))) != OK:
			_drop()
		return
	_tcp.poll()
	var st := _tcp.get_status()
	if st == StreamPeerTCP.STATUS_CONNECTING and now < _give_up:
		return
	if st != StreamPeerTCP.STATUS_CONNECTED:
		_drop()
		if not _playing:
			_note("waiting")
		_launch_app()
		return
	if not _online:
		_online = true
		_seen = true
		_tries = 0
		_note("online")
		_tcp.set_no_delay(true)
		_rx.clear()
		_hello()
		if _playing:                   # 플레이 도중에 프로그램이 켜졌으면 지금 판도 알려 준다
			var m := _start_msg.duplicate()
			m["late"] = true
			_send(m)
	var n := _tcp.get_available_bytes()
	if n > 0:
		var r := _tcp.get_partial_data(n)
		if r[0] == OK:
			_rx.append_array(r[1])
			_read_lines()


func _drop() -> void:
	if _tcp != null:
		_tcp.disconnect_from_host()
	_tcp = null
	if _online:
		_online = false
		_btn_state = ""
	_next_try = Time.get_ticks_msec() + RETRY_MS


func _note(state: String) -> void:
	var line := "%d %s\n" % [OS.get_process_id(), state]
	if FileAccess.get_file_as_string(STATE_PATH) == line:      # ensz 를 더블클릭하면 잠깐 켜졌다 꺼지는 ENSO 가 덮어쓰기도 한다
		return
	var f := FileAccess.open(STATE_PATH, FileAccess.WRITE)
	if f != null:
		f.store_string(line)
		f.close()


func _launch_app() -> void:
	# 게임을 켰을 때 프로그램이 꺼져 있으면 한 번 켜 준다 (설정에서 끌 수 있음). 나중에 사람이 끈 것은 다시 안 켠다.
	if _launched or _seen or not bool(cfg.get("autostart", true)):
		return
	_launched = true
	var exe := str(cfg.get("exe", ""))
	if exe != "" and FileAccess.file_exists(exe):
		OS.create_process(exe, ["--tray"])


func _send(d: Dictionary) -> void:
	if not _online or _tcp == null:
		return
	if not d.has("u"):
		d["u"] = Time.get_ticks_usec()
	if not d.has("run"):
		d["run"] = _run
	_tcp.put_data((JSON.stringify(d) + "\n").to_utf8_buffer())


func _hello() -> void:
	_win = _window_info()
	_send({"e": "hello", "v": PROTOCOL, "pid": OS.get_process_id(),
		"hwnd": str(DisplayServer.window_get_native_handle(DisplayServer.WINDOW_HANDLE)),
		"game": str(ProjectSettings.get_setting("application/config/version", "")),
		"user_dir": OS.get_user_data_dir(), "exe": OS.get_executable_path(), "win": _win})


func _window_info() -> Array:
	var s := DisplayServer.window_get_size()
	return [s.x, s.y, DisplayServer.window_get_mode()]


func _read_lines() -> void:
	while true:
		var i := _rx.find(10)
		if i < 0:
			return
		var line := _rx.slice(0, i).get_string_from_utf8()
		_rx = _rx.slice(i + 1)
		var d = JSON.parse_string(line)
		if d is Dictionary:
			_on_message(d)


func _on_message(d: Dictionary) -> void:
	match str(d.get("e", "")):
		"config":
			for k in d:
				if k != "e":
					cfg[k] = d[k]
		"make":
			_btn_state = str(d.get("state", ""))
			_btn_text = str(d.get("text", ""))
			_btn_action = str(d.get("action", ""))


# ============================================================ 장면
func _watch_scene() -> void:
	var s := get_tree().current_scene
	var id := s.get_instance_id()
	if id == _scene_id:
		return
	_scene_id = id
	var path := s.scene_file_path
	if path == WIN_SCENE and _playing:
		_finish()
		return
	if _playing:
		_playing = false
		_send({"e": "end", "why": "restart" if path == GAME_SCENE else "quit"})
	if _cleared:
		_cleared = false
		_send({"e": "leave"})
	if is_instance_valid(_btn) and _btn.get_parent() == _layer:
		_btn.queue_free()
	_btn = null
	if path == GAME_SCENE:
		_begin(s)


func _find(s: Node, n: String) -> Node:
	if s == null:
		return null
	var x := s.get_node_or_null("%" + n)
	return x if x != null else s.find_child(n, true, false)


func _begin(s: Node) -> void:
	var g := get_node_or_null("/root/Global")
	var chart = g.get("current_chart") if g != null else null
	_acc = _find(s, "accuracy_manager")
	_receptor = _find(s, "beat_receptor")
	_over = _find(s, "Game Over") as CanvasItem
	if chart == null or _acc == null:
		return
	_run += 1
	_playing = true
	_cleared = false
	_paused = false
	_song_on = false
	_last_key = ""
	_dp = 0
	_btn_state = ""
	_notes = int(chart.call("note_count")) if chart.has_method("note_count") else 0
	_stars = float(chart.call("get_od")) if chart.has_method("get_od") else 0.0
	_start_msg = {"e": "start", "run": _run, "u": Time.get_ticks_usec(), "chart": _chart_info(chart),
		"mods": _mods(), "win": _window_info(),
		"hwnd": str(DisplayServer.window_get_native_handle(DisplayServer.WINDOW_HANDLE))}
	_send(_start_msg.duplicate())


func _call(o, m: String, default):
	return o.call(m) if o != null and o.has_method(m) else default


func _real(p: String) -> String:
	return "" if p == "" or p.begins_with("res://") else ProjectSettings.globalize_path(p)


func _chart_info(chart) -> Dictionary:
	var meta = chart.get("metadata")
	var path := str(chart.get("chart_path"))
	var bg := str(_call(chart, "get_bg", ""))
	var out := {
		"path": path, "file": _real(path), "diff": path.get_file().get_basename(),
		"title": str(_call(chart, "get_song_title", "")), "source": str(_call(chart, "get_song_source", "")),
		"mapper": str(_call(chart, "get_mapper", "")), "bpm": float(_call(chart, "get_bpm", 0.0)) * 60.0,
		"preview": float(_call(chart, "preview_start", 0.0)), "end": float(_call(chart, "get_end_song_position", 0.0)),
		"song": _real(str(_call(chart, "song_path", ""))), "bg": _real(bg),
		"notes": _notes, "stars": _stars, "colors": "", "length": 0.0}
	if meta is Dictionary:
		out["colors"] = str(meta.get("color_scheme", ""))
	if out["bg"] == "" and bg != "":
		out["bg"] = _export_cover(bg)          # 기본 레벨은 게임 안에 들어 있어서 커버만 꺼내 준다
	var bgm := get_node_or_null("/root/BgMusic") as AudioStreamPlayer
	if bgm != null and bgm.stream != null:
		out["length"] = bgm.stream.get_length()
	return out


func _export_cover(bg: String) -> String:
	if not ResourceLoader.exists(bg):
		return ""
	var tex = load(bg)
	if tex is Texture2D:
		var img: Image = tex.get_image()
		if img != null:
			if img.is_compressed():
				img.decompress()
			if img.save_png(COVER_PATH) == OK:
				return ProjectSettings.globalize_path(COVER_PATH)
	return ""


func _mods() -> Dictionary:
	var m := get_node_or_null("/root/Mods")
	if m == null:
		return {}
	return {"autoplay": bool(m.get("autoplay")), "no_fail": bool(m.get("no_fail")),
		"speed": float(_call(m, "get_song_speed", 1.0)), "mult": _mult()}


func _mult() -> float:
	var m := get_node_or_null("/root/Mods")
	var x = m.get("score_multiplier") if m != null else null
	return float(x) if x != null else 1.0


# ============================================================ 플레이
func _on_pause(paused: bool) -> void:
	if not _playing or paused == _paused:
		return
	_paused = paused
	_send({"e": "pause" if paused else "resume", "pos": _pos()})


func _pos() -> float:
	var b := get_node_or_null("/root/BgMusic") as AudioStreamPlayer
	return b.get_playback_position() if b != null else 0.0


func _watch_play() -> void:
	if not is_instance_valid(_acc):
		return
	if is_instance_valid(_over) and _over.visible:
		_playing = false
		_send({"e": "end", "why": "fail"})
		return
	var bgm := get_node_or_null("/root/BgMusic") as AudioStreamPlayer
	var on := bgm != null and bgm.playing and not bgm.stream_paused
	var now := Time.get_ticks_msec()
	if on and (not _song_on or now - _last_song_ms >= 1000):
		_send({"e": "song", "pos": bgm.get_playback_position(), "first": not _song_on,
			"len": bgm.stream.get_length() if bgm.stream != null else 0.0, "rate": bgm.pitch_scale, "back": _back()})
		_song_on = true
		_last_song_ms = now
	elif not on:
		_song_on = false               # 일시정지가 풀리면 곡 위치를 바로 다시 보낸다
	_sample(false)


# 노트 뒤에 보이는 배경의 종류와 밝기 (dim 100% 면 0). 릴스에서 다른 어둡기로 바꿀 때 쓴다.
func _back() -> Dictionary:
	var s := get_tree().current_scene
	var dim := _find(s, "BGDim") as ColorRect
	if dim == null:
		return {}
	var light := 1.0 - _alpha(dim) * dim.color.a
	var box := _find(s, "video_bg") as CanvasItem
	var video := _find(s, "VideoStreamPlayer") as CanvasItem
	if box != null and box.visible and video != null:
		return {"kind": "movie", "amount": light * _alpha(video), "sway": false}
	var photo := get_node_or_null("/root/GlobalBackground")
	var g := get_node_or_null("/root/Global")
	var save := get_node_or_null("/root/SaveManager")
	var chart = g.get("current_chart") if g != null else null
	var shown := str(photo.get("current_bg")) if photo != null else ""
	if shown.ends_with("/black.png"):       # 사진이 없는 맵
		light = 0.0
	var opts = save.get("settingsData") if save != null else null
	return {"kind": "photo" if shown == str(_call(chart, "get_bg", "")) else "other", "amount": light, "sway": opts != null and bool(opts.get("sway_bg"))}


func _alpha(c: CanvasItem) -> float:
	return c.modulate.a * c.self_modulate.a if c.visible else 0.0


func _sample(force: bool) -> void:
	var counts = _acc.get("counts")
	if not (counts is Dictionary):
		return
	var c := [0, 0, 0, 0, 0]
	var total := 0
	for k in counts:
		var n := int(counts[k])
		total += n
		if int(k) >= 0 and int(k) < 5:
			c[int(k)] = n
	var combo := int(_acc.get("combo"))
	var best := int(_acc.get("max_combo"))
	var bonus := int(_acc.get("bonus_score")) if _acc.get("bonus_score") != null else 0
	var key := "%s/%d/%d/%d" % [c, combo, best, bonus]
	if key == _last_key and not force:
		return
	_last_key = key
	var acc := float(_acc.get("avg_accuracy"))
	_dp = _live_dp(acc, total, best, bonus)
	_send({"e": "hit", "pos": _pos(), "c": c, "combo": combo, "max": best, "acc": acc, "dp": _dp, "bonus": bonus})


# 지금까지 나온 노트만으로 계산한 DP (맵이 여기서 끝났다면 받을 점수). 그래서 틀리면 떨어진다.
# 게임 공식과 같은 식이라 마지막 노트까지 판정되면 클리어 화면 DP 와 같아진다.
func _live_dp(avg: float, total: int, best: int, bonus: int) -> int:
	var n := _judged()
	n = mini(total if n < 0 else n, _notes)
	if n <= 0:
		return 0
	var acc := clampf(avg / 100.0, 0.0, 1.0)
	var combo := clampf(float(best) / float(n), 0.0, 1.0)
	var score := roundi((int(1000000 * (acc * 0.3 + combo * 0.7)) + bonus) * _mult())
	var ratio := clampf(score / 1000000.0, 0.0, 1.0)
	return roundi(20.0 * _stars * sqrt(n / 300.0) * pow(acc, 2.0) * ratio * (0.8 + 0.2 * combo))


# 판정이 끝난 노트 수. 데드존·플리커·삐뚤한 도형처럼 노트가 아닌 감점은 안 센다. 모르면 -1.
func _judged() -> int:
	if not is_instance_valid(_receptor):
		return -1
	var pool = _receptor.get("_pool")
	var cur = _receptor.get("_cursor")
	if not (pool is Array) or typeof(cur) != TYPE_INT:
		return -1
	var n := int(cur)
	var i := n
	var limit := _pos() + 2.0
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


func _finish() -> void:
	_playing = false
	_cleared = true
	_clear_ms = Time.get_ticks_msec()
	var g := get_node_or_null("/root/Global")
	var c := [0, 0, 0, 0, 0]
	var counts = g.get("result_counts")
	if counts is Dictionary:
		for k in counts:
			if int(k) >= 0 and int(k) < 5:
				c[int(k)] = int(counts[k])
	_send({"e": "clear", "c": c, "acc": float(g.get("result_accuracy")), "score": int(g.get("result_score")),
		"dp": int(round(float(g.get("result_pp")))), "max": int(g.get("result_combo")), "live": _dp})
	_dp = int(round(float(g.get("result_pp"))))


# ============================================================ 화면
func _build_ui() -> void:
	_layer = CanvasLayer.new()
	_layer.layer = 90
	add_child(_layer)
	_dp_label = Label.new()
	_dp_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_dp_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_dp_label.add_theme_color_override("font_color", Color(1, 1, 1, 0.95))
	_dp_label.add_theme_color_override("font_outline_color", Color(0, 0, 0, 0.75))
	_dp_label.visible = false
	_layer.add_child(_dp_label)


func _make_button() -> Button:
	var b := Button.new()
	b.focus_mode = Control.FOCUS_NONE
	b.pressed.connect(_on_button)
	var f := SystemFont.new()
	f.font_names = PackedStringArray(["Malgun Gothic", "맑은 고딕", "Noto Sans CJK KR", "Noto Sans KR", "sans-serif"])
	f.font_weight = 700
	b.add_theme_font_override("font", f)
	var fills := {"normal": Color("#7aa2ff"), "hover": Color("#93b4ff"), "pressed": Color("#5f86e0"),
		"disabled": Color("#2a3148")}
	for st in fills:
		var box := StyleBoxFlat.new()
		box.bg_color = fills[st]
		b.add_theme_stylebox_override(st, box)
	for c in ["font_color", "font_hover_color", "font_pressed_color", "font_focus_color", "font_hover_pressed_color"]:
		b.add_theme_color_override(c, Color("#0b0d16"))
	b.add_theme_color_override("font_disabled_color", Color(1, 1, 1, 0.85))
	return b


func _layout(v: Vector2) -> void:
	_view = v
	var u := v.y / 1080.0
	_dp_label.add_theme_font_size_override("font_size", int(40 * u))
	_dp_label.add_theme_constant_override("outline_size", int(10 * u))


func _update_ui() -> void:
	var v := get_viewport().get_visible_rect().size
	if v != _view:
		_layout(v)
	var u := v.y / 1080.0
	_dp_label.visible = _playing and bool(cfg.get("dp", true))
	if _dp_label.visible:
		_dp_label.text = "%d DP" % _dp
		_dp_label.reset_size()
		_dp_label.position = Vector2(v.x - _dp_label.size.x - 26 * u, 16 * u)
	_update_button()


# 클리어 화면의 '다시 하기' 버튼 바로 위에 넣는다. 녹화에 안 찍히게 숫자가 다 나온 뒤에.
func _update_button() -> void:
	var show := _cleared and bool(cfg.get("button", true)) and Time.get_ticks_msec() - _clear_ms >= RESULT_SECONDS * 1000.0
	if not show:
		return
	if not is_instance_valid(_btn):
		_btn = _make_button()
		var back := get_tree().current_scene.find_child("BackToMenu", true, false) as Control
		if back != null and back.get_parent() is BoxContainer:
			var h := back.size.y
			_btn.custom_minimum_size = Vector2(0, h)
			_btn.add_theme_font_size_override("font_size", maxi(12, int(h * 0.44)))
			_round(_btn, h * 0.14)
			back.get_parent().add_child(_btn)
			back.get_parent().move_child(_btn, 0)
		else:                      # 화면 구성이 바뀌었으면 오른쪽 아래에 띄운다
			var u := _view.y / 1080.0
			_btn.custom_minimum_size = Vector2(620, 84) * u
			_btn.add_theme_font_size_override("font_size", int(34 * u))
			_round(_btn, 14 * u)
			_layer.add_child(_btn)
			_btn.position = _view - _btn.custom_minimum_size - Vector2(40, 40) * u
	if not _online:
		_btn.text = _say("off")
		_btn.disabled = true
	elif _btn_state == "":
		_btn.text = _say("make")
		_btn.disabled = false
	else:
		_btn.text = _btn_text
		_btn.disabled = _btn_action == ""


# 프로그램에서 고른 언어의 글
func _say(key: String) -> String:
	var t = cfg.get("texts")
	return str(t.get(key, "")) if t is Dictionary else ""


func _round(b: Button, r: float) -> void:
	for st in ["normal", "hover", "pressed", "disabled"]:
		(b.get_theme_stylebox(st) as StyleBoxFlat).set_corner_radius_all(int(r))


func _on_button() -> void:
	if _btn_state == "":
		_btn_state = "wait"
		_btn_text = _say("work")
		_btn_action = ""
		_send({"e": "make"})
	elif _btn_action != "":
		_send({"e": _btn_action})
