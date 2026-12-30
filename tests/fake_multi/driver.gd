extends Node
# 두 게임(host, friend)이 실제로 쓰는 순서대로 해 본다. 버튼 대신 연결 스크립트의 함수를 부르고, 인터넷은 multi_pair.py 가 끊고 느리게 한다.
# 실행: godot --headless --path tests/fake_multi -- host play

var m: Node
var args := []


func _ready() -> void:
	args = OS.get_cmdline_user_args()
	m = get_node("/root/EnsoMulti")
	m._name_edit.text = "방장" if args[0] == "host" else ("가짜 친구" if args[1] == "bot" else "친구")
	await until("목록 화면", func(): return m._where == m.LIST_SCENE)
	await call("%s_%s" % [args[1], args[0]])
	print("DONE")
	m._leave()
	await sleep(0.3)
	get_tree().quit()


func sleep(s: float) -> void:
	await get_tree().create_timer(s).timeout


func until(what: String, f: Callable, seconds := 25.0) -> void:
	var end := Time.get_ticks_msec() + int(seconds * 1000)
	while not f.call():
		if Time.get_ticks_msec() > end:
			fail("기다리다 끝남: " + what)
			return
		await get_tree().process_frame
	print("  ok ", what)


func check(what: String, ok: bool) -> void:
	if ok:
		print("  ok ", what)
	else:
		fail(what)


func fail(what: String) -> void:
	print("FAIL ", what, " | ", m._menu_msg.text, " | ", m._ui["note"].text, " | dl ", m._dl, " | room ", m._room)
	OS.kill(OS.get_process_id())


func net(cmd: String) -> void:             # 인터넷을 끊거나 느리게. 진짜 서버로 시험할 때는 연결만 버린다
	print("NET ", cmd)
	if args.has("direct") and cmd.begins_with("cut"):
		m._ws = null
		m._online = false
		m._off_at = Time.get_ticks_msec()


func pick(path: String) -> void:
	get_tree().current_scene.get_node("%Level List").selected = path
	m._pick()


func make_room() -> void:
	m._connect_room("")
	await until("방 만들기", func(): return m._online and m.code != "", 60)
	print("CODE ", m.code)
	await until("친구가 들어옴", func(): return m._players().size() == 2, 90)


func key(code: int, letter := 0) -> void:         # 진짜 키보드처럼
	for down in [true, false]:
		var ev := InputEventKey.new()
		ev.keycode = code
		ev.unicode = letter if down else 0
		ev.pressed = down
		Input.parse_input_event(ev)
		await get_tree().process_frame


func button(s: String) -> Button:
	for b in m._layer.find_children("*", "Button", true, false):
		if b.text == s:
			return b
	return null


func join() -> void:
	while not FileAccess.file_exists("user://code.txt"):
		await sleep(0.1)
	m._open_btn.pressed.emit()
	await until("입력 칸이 보임", func(): return m._code_edit.is_visible_in_tree(), 5)
	if args[1] == "play":                         # 친구는 영어로
		await until("새 버전 확인", func(): return FileAccess.get_file_as_string(m.LOG_PATH).contains("news: "), 10)
		button("English").pressed.emit()
		await until("말이 바뀜", func(): return m._open_btn.text == "Multiplayer" and m._code_edit.is_visible_in_tree(), 5)
		check("이름은 그대로", m._name_edit.text == "친구" and button("English") == null and button("한국어") != null)
		check("같은 버전이면 알림이 없다", FileAccess.get_file_as_string(m.LOG_PATH).contains("news: 0 200 " + m.VERSION) and not m._ui["new"].is_visible_in_tree())
	m._code_edit.text = ""
	m._code_edit.edit()
	for ch in "방 " + FileAccess.get_file_as_string("user://code.txt"):
		await key(ch.unicode_at(0), ch.unicode_at(0))
	await key(KEY_ENTER)
	await until("방에 들어감", func(): return m._online, 60)


func start() -> void:                      # 곡을 막 바꿨으면 준비가 풀린 소식이 아직 안 왔을 수 있어서, 시작될 때까지 누른다
	await until("모두 준비하고 시작", func():
		if m._all_ready():
			m._send({"t": "start"})
		return m._room.get("phase") != "lobby", 60)


func ready_up() -> void:
	await until("레벨 있음", func(): return m._path != "", 60)
	m._toggle_ready()


func result() -> void:
	await until("클리어 화면", func(): return m._where == m.WIN_SCENE, 40)
	await until("순위", func(): return not m._rank.is_empty(), 45)
	await details()


# 끝낸 사람마다 판정 수와 DP 가 와서 화면에 나온다. RANK 줄은 두 게임이 같아야 한다.
func details() -> void:
	var done := func(r): return r["state"] == "done"
	await until("판정 수와 DP", func(): return m._result.visible and m._rank.filter(done).all(func(r): return m._scores[int(r["id"])].has("n")), 10)
	await get_tree().process_frame
	for i in m._rank.size():
		var r: Dictionary = m._rank[i]
		var row: Control = m._ui["rank"].get_child(i)
		var shown := row.find_children("*", "Label", true, false).filter(func(l): return l.is_visible_in_tree()).map(func(l): return l.text)
		var grade: Texture2D = row.find_child("Grade", true, false).texture
		if done.call(r):
			var x: Dictionary = m._scores[int(r["id"])]
			var want: Array = [m._comma(int(r["s"])), "%.2f%%" % r["a"], "%.1f" % x["dp"], "%dx" % int(r["c"])] + x["n"].map(func(v): return str(v))
			check("화면에 %s" % [want], want.all(func(w): return w in shown) and x["n"].reduce(func(a, b): return a + b) >= 39)
			check("등급", grade == [SkinManager.grade_ss, SkinManager.grade_s, SkinManager.grade_a, SkinManager.grade_b, SkinManager.grade_c, SkinManager.grade_d][
				[100, 95, 90, 80, 70, 0].find_custom(func(v): return r["a"] >= v)])
		else:
			check("안 끝낸 사람은 등급이 없다", grade == null)
	print("RANK ", m._rank.map(func(r): return [int(r["id"]), int(r["s"]), r["state"], m._scores[int(r["id"])].get("n"), m._scores[int(r["id"])].get("dp")]))


func give(i: int) -> Button:               # 대기실의 i 번째 사람 줄에 있는 '방장 넘기기'
	return m._ui["players"].get_child(i).find_child("Give", true, false)


func row(i: int) -> String:                # 결과창의 i 번째 사람 줄에 보이는 글
	return " ".join(m._ui["rank"].get_child(i).find_children("*", "Label", true, false).filter(func(l): return l.is_visible_in_tree()).map(func(l): return l.text))


func lobby() -> void:
	m._go_list()
	await until("대기실로", func(): return m._where == m.LIST_SCENE and m._run == 0)


func sha(path: String) -> String:
	return FileAccess.get_sha256(path) if FileAccess.file_exists(path) else ""


func folders() -> Array:
	return Array(DirAccess.get_directories_at("user://levels"))


# ------------------------------------------------------------ 없는 레벨 받기 → 한 판(도중에 끊김) → 채보를 고쳐서 한 판 더
func play_host() -> void:
	m._open_btn.pressed.emit()
	await until("새 버전 알림", func(): return m._ui["new"].is_visible_in_tree(), 10)
	check("새 버전 번호", m._ui["new"].text == "새 버전이 나왔어요: 99.10.0")
	await make_room()
	pick("user://levels/One/hard.enso")
	await start()
	await until("시작", func(): return m._run != 0 and not m._hold)
	await until("친구 점수가 온다", func(): return m._scores[2]["c"] > 0)
	await until("친구가 끊긴 것이 보인다", func(): return m._scores[2]["off"])
	await until("친구가 돌아온 것이 보인다", func(): return not m._scores[2]["off"])
	await result()
	await lobby()
	var f := FileAccess.open("user://levels/One/hard.enso", FileAccess.READ_WRITE)
	f.seek_end()
	f.store_string("@ 99000 0.5 0.5\n")
	f.close()
	pick("user://levels/One/hard.enso")
	await start()
	await result()
	await sleep(1.0)


func play_friend() -> void:
	await join()
	await until("레벨 있음", func(): return m._path != "", 60)
	check("새 폴더에 넣음", m._path == "user://levels/One/hard.enso" and folders() == ["One"])
	for f in ["hard.enso", "easy.enso", "bg.png", "media/song.ogg"]:
		check("같은 파일 " + f, FileAccess.file_exists("user://levels/One/" + f))
	check("다른 노래를 쓰는 난이도는 안 온다", not FileAccess.file_exists("user://levels/One/fast.enso"))
	check("목록을 새로 읽음", get_tree().current_scene.get_node("%Level List").selected == m._path)
	check("미리 보기", get_tree().current_scene.shown == m._path)
	await until("영상도 뒤따라 옴", func(): return FileAccess.file_exists("user://levels/One/video.mp4") and m._dl.is_empty(), 60)
	m._toggle_ready()
	await until("시작", func(): return m._run != 0 and not m._hold)
	await until("방장 점수가 온다", func(): return m._scores[1]["c"] > 0)
	await sleep(0.5)
	net("cut 1.5")
	await until("끊김", func(): return not m._online)
	await until("다시 들어감", func(): return m._online)
	await result()
	await lobby()
	await until("고친 채보가 옴", func(): return m._path != "" and FileAccess.get_file_as_string(m._path).contains("@ 99000"), 40)
	check("같은 폴더에서 바뀜", m._path == "user://levels/One/hard.enso" and folders() == ["One"])
	check("받을 것은 채보 하나뿐", true)
	m._toggle_ready()
	await result()
	await sleep(1.0)


# ------------------------------------------------------------ 친구가 같은 이름의 다른 레벨을 갖고 있으면 안 건드린다
func keep_host() -> void:
	await make_room()
	pick("user://levels/One/hard.enso")
	await start()
	await until("시작", func(): return m._run != 0 and not m._hold)
	m._go_list()                                              # 도중에 그만두기
	await until("친구가 끝날 때까지", func(): return m._room.get("phase") == "lobby" and m._players()[1]["state"] == "lobby", 40)
	check("대기실로 먼저 와도 친구만 1등", not m._totals.has(1) and m._totals[2][0] == 1)
	await sleep(0.5)


func keep_friend() -> void:
	var before := [sha("user://levels/One/hard.enso"), sha("user://levels/One/media/song.ogg")]
	await join()
	await ready_up()
	check("옆에 새 폴더", m._path == "user://levels/One (multi)/hard.enso")
	check("내 파일은 그대로", before == [sha("user://levels/One/hard.enso"), sha("user://levels/One/media/song.ogg")])
	check("갖고 있던 노래를 쓴다", sha("user://levels/One (multi)/media/song.ogg") == before[1])
	await until("시작", func(): return m._run != 0 and not m._hold)
	await until("방장이 그만둠", func(): return m._scores[1]["state"] == "quit")
	await result()


# ------------------------------------------------------------ 느린 인터넷, 받는 도중에 끊김, 받는 중에 방장을 넘겨받음
func slow_host() -> void:
	net("rate 400000")
	net("delay 80")
	await make_room()
	pick("user://levels/One/hard.enso")
	await until("받는 중 %가 보인다", func(): return int(m._player(2).get("get", 0)) > 5, 40)
	await until("친구가 끊김", func(): return m._player(2).get("off", false), 40)
	await until("친구가 돌아옴", func(): return not m._player(2).get("off", false))
	give(1).pressed.emit()
	await until("친구가 방장", func(): return not m._is_host())
	m._toggle_ready()
	await result()


func slow_friend() -> void:
	net("rate 400000")
	net("delay 80")
	await join()
	await until("받는 중", func(): return m._get_percent() > 30.0, 60)
	net("cut 1")
	await until("끊김", func(): return not m._online)
	await until("다시 들어감", func(): return m._online)
	check("받던 데부터", m._get_percent() > 25.0)
	await until("방장이 됨", func(): return m._is_host())
	await get_tree().process_frame
	check("방장이지만 아직 시작을 못 한다", m._ui["start"].disabled and m._ui["note"].text.begins_with("이 레벨이 내 PC에 없어서"))
	await start()
	await result()
	check("끊긴 적은 한 번뿐", FileAccess.get_file_as_string(m.LOG_PATH).count("silent") == 0)


func cover(path: String, color: Color) -> ImageTexture:
	var image := Image.create(16, 16, false, Image.FORMAT_RGBA8)
	image.fill(color)
	if path != "":
		check("시험 표지 저장", image.save_png(path) == OK)
	return ImageTexture.create_from_image(image)


# 방 만들기부터 두 번째 곡까지 실제 화면의 버튼으로 진행한다.
func room_host() -> void:
	cover("user://levels/One/bg.png", Color.BLUE)
	# 곡 목록의 미리보기가 새 곡보다 늦게 바뀌는 경우.
	var old := TextureRect.new()
	old.size = Vector2(330, 330)
	old.texture = cover("", Color.RED)
	get_tree().current_scene.add_child(old)
	m._open_btn.pressed.emit()
	await until("전용 화면", func(): return m._menu.visible and not get_tree().current_scene.can_process())
	m._ui["room_name"].text = "주말 합주"
	button("곡 고르기").pressed.emit()
	await until("게임의 곡 목록", func(): return m._picker.visible and get_tree().current_scene.can_process())
	get_tree().current_scene.get_node("%Level List").selected = "user://levels/One/hard.enso"
	m._ui["confirm"].pressed.emit()
	await until("첫 곡 선택", func(): return m._ui["first"].text.contains("hard"))
	m._ui["make"].pressed.emit()
	await until("혼자 입장, 첫 곡", func(): return m._lobby.visible and not m._ui["queue_add"].disabled)
	check("목록이 이전 표지여도 현재 곡은 파란색", m._ui["cover"].texture != null and m._ui["cover"].texture.get_image().get_pixel(0, 0) == Color.BLUE)
	m._ui["queue_add"].pressed.emit()
	await until("다음 곡 고르기", func(): return m._picker.visible)
	get_tree().current_scene.get_node("%Level List").selected = "user://levels/One/easy.enso"
	m._ui["confirm"].pressed.emit()
	await until("대기열 추가", func(): return m._lineup.size() == 1 and m._lobby.visible)
	check("현재 곡은 그대로", m._path.ends_with("hard.enso"))
	print("CODE ", m.code)
	await until("친구 채팅", func(): return m._messages.get_parsed_text().contains("친구   [b]안녕[/b]"))
	m._chat.text = "반가워요"
	await until("전송 가능", func(): return not m._ui["send"].disabled)
	m._ui["send"].pressed.emit()
	await get_tree().process_frame
	await get_tree().process_frame
	check("전송 버튼 뒤에도 바로 입력", m._chat.has_focus() and m._chat.is_editing())
	await until("두 번째 채팅이 한 번 도착", func(): return m._messages.get_parsed_text().count("again") == 1)
	await until("준비 완료", func(): return not m._ui["start"].disabled)
	m._ui["start"].pressed.emit()
	await result()
	await lobby()
	await until("다음 곡 자동 선택", func(): return m._path.ends_with("easy.enso") and m._lineup.is_empty())
	await until("다음 곡 준비", func(): return m._all_ready())
	m._ui["start"].pressed.emit()
	await result()
	await lobby()
	await until("두 판을 친 참가자의 전적", func(): return m._ui["players"].get_child(0).find_child("Stats", true, false) != null, 2)
	check("두 판 누적", m._totals[m._me].slice(0, 4).reduce(func(a,b): return a + b) == 2)
	m._leave()
	await until("전적 열기", func(): return m._menu.visible)
	button("전적").pressed.emit()
	await until("방 하나에 두 판", func(): return m._history.visible and m._ui["rounds"].get_child_count() == 2)
	check("두 사람 모두 기록", m._ui["results"].get_child_count() == 2)
	var rounds = m._ui["rounds"]
	check("고른 순서대로", rounds.get_child(0).text.contains("hard") and rounds.get_child(1).text.contains("easy"))
	rounds.get_child(0).pressed.emit()
	await get_tree().process_frame
	for r in m._ui["results"].get_children():
		check("지난 판에도 등급과 판정 수", r.find_child("Grade", true, false).texture != null and r.find_child("Cells", true, false).get_child(3).get_child(1).text.is_valid_int())
	await key(KEY_ESCAPE)
	check("전적에서 돌아오면 입장 화면", m._menu.visible and not m._history.visible)
	await sleep(1.0)


func room_friend() -> void:
	await join()
	await until("뒤늦게 들어와도 방 이름·대기열 동기화", func(): return m._ui["room_title"].text.contains("주말 합주") and m._lineup.size() == 1)
	check("경로를 안 보냄", not JSON.stringify(m._lineup).contains("user://"))
	check("방장만 곡 관리", not m._ui["queue_add"].visible and not m._ui["host_row"].visible)
	m._chat.edit()
	m._chat.text = "[b]안녕[/b]"
	await key(KEY_ENTER)
	await until("채팅 답장", func(): return m._messages.get_parsed_text().contains("반가워요"))
	check("한 번만 보냄", m._chat.text == "" and m._messages.get_parsed_text().count("안녕") == 1)
	check("Enter 뒤에도 입력 중", m._chat.has_focus() and m._chat.is_editing())
	for ch in "again":
		await key(ch.unicode_at(0), ch.unicode_at(0))
	check("다시 누르지 않고 두 번째 채팅 입력", m._chat.text == "again")
	await key(KEY_ENTER)
	await get_tree().process_frame
	check("두 번 연속 보내도 입력 중", m._chat.is_editing() and m._messages.get_parsed_text().count("again") == 1)
	await key(KEY_ESCAPE)
	await get_tree().process_frame
	check("Esc로 입력 끝", not m._chat.has_focus() and m._lobby.visible)
	m._chat.text = "작성 중"
	m._ui["language"].pressed.emit()
	await until("대기실에서 영어로", func(): return m._ui["ready"].text == "Ready" and m._lobby.visible)
	check("언어를 바꿔도 채팅과 대기열 유지", m._messages.get_parsed_text().contains("반가워요") and m._chat.text == "작성 중" and m._lineup.size() == 1)
	m._ui["language"].pressed.emit()
	await until("한국어 복귀", func(): return m._ui["ready"].text == "준비")
	await until("준비 버튼", func(): return m._path.ends_with("hard.enso") and not m._ui["ready"].disabled)
	m._ui["ready"].pressed.emit()
	await result()
	await lobby()
	await until("다음 곡과 빈 대기열", func(): return m._path.ends_with("easy.enso") and m._lineup.is_empty())
	m._ui["ready"].pressed.emit()
	await result()
	m._leave()
	check("나가면 대화 지움", m._messages.get_parsed_text() == "")


# 친구 PC에만 있는 곡을 신청하고, 한 판 뒤에는 신청자가 다른 곡으로 넘어간다.
func lineup() -> Array:
	return m._lineup.map(func(c): return c["id"])


func queue_button(index: int, title: String) -> Button:
	for b in m._ui["songs"].get_child(index).find_children("*", "Button", true, false):
		if b.text == title:
			return b
	return null


func queue_select(path: String) -> void:
	await until("대기열 곡 선택", func(): return m._picker.visible)
	get_tree().current_scene.get_node("%Level List").selected = path
	await get_tree().process_frame
	m._ui["confirm"].pressed.emit()


func queue_host() -> void:
	for owner in [1, 1, 1, 2, 2, 3, 4, 4]:
		m._lineup.append({"owner": owner, "id": m._lineup.size() + 1})
	m._rotation = true
	m._sort_lineup()
	check("네 명의 교대 순서", lineup() == [1, 4, 6, 7, 2, 5, 8, 3])
	m._lineup = []
	m._turns = []
	m._rotation = false
	cover("user://levels/One/bg.png", Color.BLUE)
	await make_room()
	pick("user://levels/One/hard.enso")
	await until("친구 준비", func(): return m._all_ready())
	for name in ["easy", "fast"]:
		m._request_song("add", 0, m._chart_info("user://levels/One/" + name + ".enso"))
	await until("신청 잠금 시험", func(): return m._messages.get_parsed_text().contains("locked"))
	check("허용 전에는 추가 불가", lineup() == [1, 2])
	m._ui["shared"].pressed.emit()
	await until("친구가 자기 곡 수정·삭제 후 재신청", func(): return lineup() == [1, 2, 3, 5])
	check("대리 삭제·수정 거부", m._lineup[0]["owner"] == 1 and m._lineup[0]["diff"] == "easy")
	check("친구가 교체한 곡", m._lineup[2]["owner"] == 2 and m._lineup[2]["diff"] == "easy")
	m._ui["rotation"].pressed.emit()
	check("교대하면서 개인별 순서 유지", lineup() == [1, 3, 2, 5])
	m._ui["rotation"].pressed.emit()
	check("추가 순서 복원", lineup() == [1, 2, 3, 5])
	m._ui["rotation"].pressed.emit()
	m._ui["shared"].pressed.emit()
	check("친구 곡은 재생·삭제만", queue_button(1, "수정") == null and queue_button(1, "×") != null)
	await until("친구도 교대 순서 확인", func(): return m._messages.get_parsed_text().contains("ordered"))
	queue_button(1, "▶").pressed.emit()
	await until("방장이 친구의 곡을 자동으로 받음", func(): return m._path.ends_with("Two/easy.enso") and m._all_ready(), 45)
	check("현재 곡과 새 표지 일치", m._ui["song"].text == "곡 2 easy" and m._ui["cover"].texture.get_image().get_pixel(0, 0) == Color.GREEN)
	check("선택한 곡만 대기열에서 빠짐", lineup() == [1, 5, 2])
	m._ui["mode_button"].pressed.emit()
	m._ui["visions"].get_child(1).pressed.emit()
	m._ui["rate_toggle"].pressed.emit()
	check("기본 빠른 배속", m._draft_speed == 1.5)
	m._ui["minus"].pressed.emit()
	m._ui["rate_toggle"].pressed.emit()
	check("배속 끔", m._draft_speed == 1.0)
	m._ui["rate_toggle"].pressed.emit()
	check("이전 배속 기억", is_equal_approx(m._draft_speed, 1.45))
	m._ui["normal"].pressed.emit()
	check("기본으로 복원", m._draft_vision == 0 and m._draft_speed == 1.0)
	m._ui["policy"].pressed.emit()   # 이 두 판은 예전처럼 같은 모드로
	m._ui["visions"].get_child(2).pressed.emit()
	m._ui["plus"].pressed.emit()
	m._ui["apply"].pressed.emit()
	check("모드 변경 즉시 시작 잠금", m._ui["start"].disabled and not m._all_ready())
	await until("새 모드 확인과 재준비", func(): return m._all_ready() and not m._ui["start"].disabled)
	m._ui["start"].pressed.emit()
	await mode_round()
	await until("다음 곡 전환과 자동 복귀", func(): return m._lobby.visible and m._path.ends_with("One/easy.enso") and m._run == 0, 20)
	check("재생한 신청자는 끝으로", lineup() == [5, 2])
	check("표지 복귀", m._ui["cover"].texture.get_image().get_pixel(0, 0) == Color.BLUE)
	await until("친구도 복귀", func(): return m._messages.get_parsed_text().contains("returned"))
	give(1).pressed.emit()
	await until("방장을 넘겨도 대기열과 시야 유지", func(): return not m._is_host() and lineup() == [5, 2] and m._vision == 2)
	await until("새 방장 수정 동기화", func(): return lineup() == [2] and m._shared)
	await until("타이밍 숨김 동기화", func(): return m._vision == 4 and m._speed == 1.0)
	m._toggle_ready()
	await timing_round()
	await sleep(0.5)


func queue_friend() -> void:
	cover("user://levels/Two/bg.png", Color.GREEN)
	await join()
	await ready_up()
	await until("방장 곡 두 개", func(): return lineup() == [1, 2])
	var c: Dictionary = m._chart_info("user://levels/Two/hard.enso")
	m._request_song("add", 0, c)
	m._tell({"chat": "locked"})
	await until("참가자 추가 허용", func(): return m._shared and m._ui["queue_add"].is_visible_in_tree())
	check("남의 곡 관리 불가", queue_button(0, "수정") == null and queue_button(0, "×") == null)
	m._request_song("remove", 1)
	m._request_song("edit", 1, c)
	m._ui["queue_add"].pressed.emit()
	await queue_select("user://levels/Two/hard.enso")
	await until("신청자 표시", func(): return lineup() == [1, 2, 3] and queue_button(2, "수정") != null)
	queue_button(2, "수정").pressed.emit()
	await queue_select("user://levels/Two/easy.enso")
	await until("자기 곡 교체", func(): return m._lineup[2]["diff"] == "easy")
	m._request_song("add", 0, c)
	await until("자기 곡 삭제 가능", func(): return lineup() == [1, 2, 3, 4])
	queue_button(3, "×").pressed.emit()
	await until("자기 곡 삭제", func(): return lineup() == [1, 2, 3])
	m._request_song("add", 0, c)
	await until("추가를 꺼도 자기 곡 관리 가능", func(): return not m._shared and lineup() == [1, 3, 2, 5] and queue_button(1, "수정") != null)
	m._tell({"chat": "ordered"})
	await until("내 신청 곡이 현재 곡", func(): return m._path.ends_with("Two/easy.enso"))
	m._toggle_ready()
	await until("모드·배속 변경과 준비 해제", func(): return m._vision == 2 and is_equal_approx(m._speed, 1.05) and not m._ready_on)
	m._toggle_ready()
	await mode_round()
	await until("자동으로 대기실 복귀", func(): return m._lobby.visible and m._path.ends_with("One/easy.enso") and m._run == 0, 20)
	m._tell({"chat": "returned"})
	await until("방장 넘겨받음", func(): return m._is_host() and m._same_mode())
	check("넘겨받아도 순서·모드 유지", lineup() == [5, 2] and m._rotation and m._vision == 2)
	m._ui["shared"].pressed.emit()
	queue_button(0, "×").pressed.emit()
	m._ui["mode_button"].pressed.emit()
	m._ui["normal"].pressed.emit()
	m._ui["visions"].get_child(4).pressed.emit()
	m._ui["apply"].pressed.emit()
	await until("타이밍 숨김 준비", func(): return m._all_ready() and not m._ui["start"].disabled)
	m._ui["start"].pressed.emit()
	await timing_round()
	await sleep(1.5)


func timing_round() -> void:
	await until("Timing Blind 시작", func(): return m._where == m.GAME_SCENE and not m._hold)
	var lane := get_tree().current_scene.get_node("note_column")
	check("타이밍 노트만 숨김", lane.get_node("beat_column").modulate.a == 0.0)
	check("도형과 판정 원 유지", m._mask == null and lane.get_node("shape_column").modulate.a == 1.0 and m._receptor.modulate.a == 1.0)
	await result()
	check("타이밍 숨김 전적", m._record["vision"] == 4)


func mode_round() -> void:
	await until("시야 모드로 플레이", func(): return m._where == m.GAME_SCENE and not m._hold)
	var lane := get_tree().current_scene.get_node("note_column")
	check("노트와 그림만 가림", m._mask != null and m._mask.get_shader_parameter("sight") == 2 and lane.get_child(0).material == m._mask and lane.get_child(1).material == m._mask and m._receptor.material == null)
	check("바늘눈은 판정 원보다 멀리까지 보임", is_equal_approx(m._mask.get_shader_parameter("reach"), 0.42) and m._window_size(1.0) == 0.4 and m._window_size(2.0) == 0.65)
	var late := ColorRect.new()
	lane.add_child(late)
	check("뒤에 나온 도형도 가림", late.material == m._mask and m._gate.x < m._gate.y)
	check("실제 배속", Mods.speed_enabled and is_equal_approx(Mods.song_speed, 1.05))
	await result()
	check("종료하면 복원", m._mask == null and not Mods.speed_enabled and Mods.song_speed == 1.0)
	check("전적에 플레이한 곡과 모드 저장", m._record["chart"]["title"] == "곡 2 easy" and m._record["vision"] == 2)
	check("자동 복귀 안내", m._return_at > 0)


func solo_host() -> void:
	m.cfg["server"] = ""
	m._open = true
	await until("연습 메뉴", func(): return m._menu.visible)
	check("혼자 연습 버튼", m._ui.has("solo"))
	m._first = "user://levels/One/hard.enso"
	m._ui["solo"].pressed.emit()
	await until("서버 없이 시작 가능", func(): return m._lobby.visible and not m._ui["start"].disabled)
	check("공개 번호와 접속 없음", m.code == "" and m._ws == null and not m._ui["copy"].visible and not m._chat.is_visible_in_tree())
	m._ui["mode_button"].pressed.emit()
	m._ui["visions"].get_child(4).pressed.emit()
	m._ui["apply"].pressed.emit()
	m._request_song("add", 0, m._chart_info("user://levels/One/easy.enso"))
	m._ui["start"].pressed.emit()
	await until("혼자 Timing Blind", func(): return m._where == m.GAME_SCENE and not m._hold)
	check("타이밍만 숨김", get_tree().current_scene.get_node("note_column/beat_column").modulate.a == 0.0)
	await until("혼자 결과", func(): return m._result.visible and m._rank.size() == 1)
	check("시야 모드와 한 명의 결과", row(0).contains("Timing Blind") and m._record["detail"].size() == 1)
	await lobby()
	check("다음 곡으로", m._path.ends_with("easy.enso"))
	for i in 4:
		m._ui["cpu_add"].pressed.emit()
	await until("빈자리에만 CPU 추가", func(): return m._ui["players"].get_child_count() == 4 and m._ui["cpu_add"].disabled)
	check("컴퓨터는 방장 불가", not give(1).visible)
	m._ui["players"].get_child(2).find_child("Remove", true, false).pressed.emit()
	await until("가운데 CPU 삭제", func(): return m._participants().size() == 3 and m._participants()[2]["id"] == -3)
	m._ui["start"].pressed.emit()
	await until("두 번째 판", func(): return m._run == 2 and m._where == m.GAME_SCENE and not m._hold)
	await until("컴퓨터와 연습 완료", func(): return m._result.visible and m._rank.size() == 3 and m._ui["again"].is_visible_in_tree())
	var totals: Dictionary = m._totals.duplicate(true)
	m._ui["again"].pressed.emit()
	await until("같은 모드와 컴퓨터로 다시 연습", func(): return m._run == 3 and m._where == m.GAME_SCENE and not m._hold)
	check("시야와 CPU 복원", m._vision == 4 and m._record["cpu"] == {"-1":2, "-3":2})
	m._go_list()
	await until("도중 포기", func(): return m._lobby.visible and m._session["games"].size() == 3)
	check("전원 포기 시 CPU 승리 없음", m._totals == totals)
	m._leave()
	check("연습 설정 초기화", not m._solo and m._participants().is_empty())


func solo_friend() -> void:
	m._connect_room("")
	await until("한 명의 온라인 방", func(): return m._is_host())
	pick("user://levels/One/hard.enso")
	await until("혼자 레벨 선택", func(): return m._path != "")
	check("친구가 없어도 시작 가능", m._all_ready())
	m._start_ready()
	await result()
	check("혼자서도 순위가 옴", m._rank.size() == 1 and m._record["rank"].size() == 1)



# 파일 전송은 실제 서버를 통과시킨다. 시험 폴더의 영상과 음원은 임의 바이트다.
func send_level() -> void:
	await make_room()
	pick("user://levels/One/hard.enso")
	await until("전송 시험 완료", func(): return m._messages.get_parsed_text().contains("checked"), 45)


func checked() -> void:
	m._tell({"chat":"checked"})
	await sleep(0.4)


func protect_host() -> void:
	await send_level()


func protect_friend() -> void:
	net("rate 1600000")
	var path := "user://levels/One/video.mp4"
	var original := sha(path)
	await join()
	await until("분리한 폴더에서 영상 전송 중",func():return m._path != "" and m._dl.get("in",false) and m._get_percent()>3 and m._get_percent()<85)
	var file:Dictionary=m._dl["need"].back()
	var part:String=file["part"]
	var received:int=file["got"]
	m._get_stop()
	m._get_level()
	await until("같은 영상의 이어받기",func():return m._dl.get("from",0)!=0 and not m._dl["need"].is_empty())
	check("동일한 영상의 조각은 재사용",m._dl["need"].back()["part"]==part and m._dl["need"].back()["got"]>=received)
	await until("영상 설치 완료",func(): return m._path != "" and m._dl.is_empty())
	check("채보와 음원이 겹치지 않아도 기존 영상 보존",sha(path) == original and m._path.contains("(multi)"))
	check("새 폴더에 영상도 함께 설치",FileAccess.file_exists(m._path.get_base_dir()+"/video.mp4"))
	var downloaded: int = m._bytes_received
	m._get_level()
	await until("별도 폴더에서 같은 레벨 다시 확인", func(): return m._dl.is_empty())
	check("이미 받은 사본을 재사용", m._bytes_received == downloaded and sha(path) == original)
	var changed: String = m._path.get_base_dir()+"/video.mp4"
	var sha_before:=sha(changed)
	var tmp:=FileAccess.open("user://incoming.mp4",FileAccess.WRITE)
	tmp.store_string("updated")
	tmp.close()
	m._dl={"dir":changed.get_base_dir(), "hash":m._path_hash, "all":[{"late":true,"src":"","n":"video.mp4","size":7,"part":"user://incoming.mp4","sha":sha("user://incoming.mp4")}]}
	check("저장 직전 영상이 달라지면 중단",not m._install(true) and m._dl.has("bad") and sha(changed)==sha_before)
	await checked()


func resume_host() -> void:
	await make_room()
	pick("user://levels/One/hard.enso")
	await until("첫 곡 전송 중",func(): return m._messages.get_parsed_text().contains("change"))
	pick("user://levels/Two/hard.enso")
	await until("두 번째 음원",func(): return m._path.contains("/Two/"))
	m._tell({"chat":sha("user://levels/Two/video.mp4")})
	await until("다른 영상 완료",func(): return m._messages.get_parsed_text().contains("checked"),45)


func resume_friend() -> void:
	net("rate 1000000")
	await join()
	await until("첫 곡 영상 일부",func(): return m._path != "" and m._get_percent() > 5.0 and m._get_percent() < 80)
	m._tell({"chat":"change"})
	await until("두 번째 영상 완료",func(): return m._path.contains("/Two/") and m._dl.is_empty(),45)
	var hash := sha("user://levels/Two/video.mp4")
	check("같은 이름과 크기인 다른 영상의 조각을 섞지 않는다",hash != "" and m._messages.get_parsed_text().contains(hash))
	await checked()


func audio_host() -> void:
	await make_room()
	pick("user://levels/One/hard.enso")
	await until("방장에게 음원 차이 표시",func(): return m._ui["note"].text.contains("음원") and not m._all_ready())
	await until("음원 복구 후에 준비",func(): return m._all_ready())
	m._start_ready()
	await result()


func audio_friend() -> void:
	var path := "user://levels/One/media/song.ogg"
	var before := sha(path)
	await join()
	await until("서로 다른 음원",func(): return m._host_audio != "" and m._audio_id != "" and m._audio_id != m._host_audio)
	await sleep(0.3)
	m._toggle_ready()
	check("음원 불일치 준비 금지",not m._ready_said and m._ui["ready"].disabled)
	check("음원 복구 안내",m._ui["repair"].visible and m._ui["note"].text.contains("음원"))
	m._ui["repair"].pressed.emit()
	await until("방장 음원과 일치",func(): return m._path != "" and m._host_audio == m._audio_id and not m._ui["ready"].disabled)
	check("원본을 보존한 복구",sha(path)==before and m._path.contains("(multi)"))
	m._retry_checks()
	check("재확인도 복구한 음원 유지",m._host_audio==m._audio_id and not m._audio_conflict())
	m._toggle_ready()
	await result()


func extras_host() -> void:
	await send_level()


func extras_friend() -> void:
	net("rate 180000")
	await join()
	await until("영상 없는 추가 채보",func(): return m._path != "" and m._dl.get("from",0) != 0 and m._dl["need"].size() == 1 and m._dl["need"][0]["got"] > 0)
	var f: Dictionary = m._dl["need"][0]
	check("추가 채보 진행률", absf(m._get_percent() - 100.0*f["got"]/f["size"]) < 0.1)
	check("영상으로 잘못 표시하지 않음",m._ui["note"].text.contains("추가 채보") and not m._ui["note"].text.contains("영상"))
	await until("추가 채보 설치",func(): return m._diff_keys().size()==2 and m._dl.is_empty())
	await checked()


func pack_host() -> void:
	await send_level()


func pack_friend() -> void:
	await join()
	await until("대형 묶음 다운로드 완료",func(): return m._path != "" and m._dl.is_empty() and m._offered.size()==50)
	check("같은 음원 채보 50개 모두 선택 가능",m._diff_keys().size()==50)
	await checked()


func lag_host() -> void:
	await skip_delay(true,false)


func lag_friend() -> void:
	await skip_delay(false,false)


func confirm_host() -> void:
	await skip_delay(true,true)


func confirm_friend() -> void:
	await skip_delay(false,true)


func skip_delay(host: bool, final_only: bool) -> void:
	if host:
		await make_room()
		pick("user://levels/One/easy.enso")
		await start()
	else:
		await join()
		await ready_up()
	await until("빈 도입부",func(): return m._ui["skip"].visible and m._offer==Vector2i(0,12000))
	if host:
		await until("친구만 찬성",func(): return m._votes.size()==1)
		await sleep(0.55)
		m._vote_skip()
	else:
		m._vote_skip()
		await until("첫 표 전달",func(): return m._votes.size()==1)
		if not final_only:
			net("hole 2.8")
		else:
			await until("최종 이동 대기",func(): return m._jump_at > 0)
			m._offset += 1800.0  # 최종 예약을 이미 놓친 프레임
			await sleep(0.08)
			m._offset -= 1800.0
	await sleep(3.6)
	if final_only:
		check("양쪽에 이동 실패 경고",m._ui["split"].is_visible_in_tree())
		check("다른 구간 강제 이동 없음",BgMusic.seeks.size()==(1 if host else 0))
		if host:
			m._ui["restart"].pressed.emit()
		else:
			await until("첫 표만으로는 재시작하지 않음",func(): return m._restart_votes.size()==1 and m._run!=0)
			m._ui["restart"].pressed.emit()
		await until("같은 곡 대기실",func():return m._lobby.visible and m._room["phase"]=="lobby" and m._path.ends_with("easy.enso"))
		await sleep(0.4)
	else:
		check("응답 없는 사람을 두고 먼저 스킵하지 않는다",BgMusic.seeks.is_empty())
		check("예약 취소 기록",m._skip_events.any(func(e):return e["event"]=="cancel"))


func preview_host() -> void:
	await make_room()
	m._request_song("add",0,m._chart_info("user://levels/One/fast.enso"))
	await until("목록만 받음",func():return m._messages.get_parsed_text().contains("peek1"))
	m._request_song("edit",1,m._chart_info("user://levels/One/hard.enso"))
	await until("이전 목록 폐기",func():return m._messages.get_parsed_text().contains("peek2"))
	m._play_entry(1)
	await until("미리 확인한 곡 설치",func():return m._messages.get_parsed_text().contains("checked"))


func preview_friend() -> void:
	await join()
	await until("미리 확인",func():return m._preview.has("list"))
	check("선택 전 파일 본문은 받지 않음",m._dl.is_empty() and m._bytes_received==0)
	var first:String=m._preview["hash"]
	m._tell({"chat":"peek1"})
	await until("새 곡 목록",func():return m._preview.has("list") and m._preview["hash"]!=first)
	check("목록의 곡과 대기열 일치",m._preview["list"]["hash"]==m._lineup[0]["hash"])
	m._tell({"chat":"peek2"})
	await until("바뀐 곡 설치",func():return m._path.ends_with("hard.enso") and m._dl.is_empty())
	check("취소한 곡은 설치하지 않는다",not FileAccess.file_exists("user://levels/One/fast.enso"))
	m._ui["language"].pressed.emit()
	await get_tree().process_frame
	m._ui["report_btn"].pressed.emit()
	var preview:String=m._ui["report_data"].text
	var data:Dictionary=JSON.parse_string(preview)
	check("영어 진단 보고서",m._ui["report_btn"].text=="Diagnostics" and data["received_bytes"]>0 and data["multiplayer"]==m.VERSION)
	check("민감한 항목 없음",not ["peek1","peek2","user://","room","name","chat","key","code","hard.enso",m._key].any(func(s):return preview.contains(s)))
	m._ui["save_report"].pressed.emit()
	var reports:=DirAccess.get_files_at("user://enso_multi_reports")
	check("미리 본 내용만 저장",reports.size()==1 and FileAccess.get_file_as_string("user://enso_multi_reports/"+reports[0])==preview)
	await checked()


func difficulty_host() -> void:
	await make_room()
	pick("user://levels/One/hard.enso")
	await until("기준 채보 선택", func(): return m._path != "")
	check("난이도 버튼", m._ui.has("difficulty"))
	await until("친구는 easy로 준비", func(): return m._all_ready() and m._diff_name(2) == "easy")
	check("방장 기본 난이도 유지", m._diff_name(1) == "hard" and m._play_path() == m._path)
	m._start_ready()
	await difficulty_round(true)
	await until("친구 복귀", func(): return m._messages.get_parsed_text().contains("again"))
	pick("user://levels/One/fast.enso")
	await until("다른 음원으로 전환", func(): return m._path.ends_with("fast.enso"))
	check("다른 곡은 선택을 초기화", m._diff_picks.is_empty() and m._diff_name(2) == "fast")
	await sleep(1.0)


func difficulty_friend() -> void:
	await join()
	await until("채보가 왔다", func(): return m._path != "", 45)
	check("같은 음원의 다른 표지도 전송", FileAccess.file_exists("user://levels/One/easy.enso") and FileAccess.file_exists("user://levels/One/easy.png"))
	check("같은 내용이라도 다른 MP3이면 제외", not FileAccess.file_exists("user://levels/One/copy.enso") and not FileAccess.file_exists("user://levels/One/fast.enso"))
	await until("내 난이도 선택 가능", func(): return m._ui["difficulty"].is_visible_in_tree() and not m._ui["difficulty"].disabled)
	m._ui["difficulty"].pressed.emit()
	await until("두 난이도만 표시", func(): return m._ui["diff_rows"].get_child_count() == 2)
	m._ui["diff_rows"].get_child(1).pressed.emit()
	await until("난이도 반영", func(): return m._play_path().ends_with("easy.enso"))
	await until("곡 정보에 내 난이도", func(): return m._ui["info"].text.contains("easy"))
	m._toggle_ready()
	await difficulty_round(false)
	m._tell({"chat":"again"})
	await until("친구도 다른 곡", func(): return m._path.ends_with("fast.enso"))
	check("선택지 한 개면 숨김", not m._ui["difficulty"].visible)


func difficulty_round(host: bool) -> void:
	await until("각자 난이도로 시작", func(): return m._where == m.GAME_SCENE and not m._hold)
	check("실제 플레이 채보", Global.current_chart.chart_path.ends_with("hard.enso" if host else "easy.enso"))
	check("10초부터, 9.999초는 제외", m._gaps([10000,19999,29999], 31000) == [Vector2i(0,10000),Vector2i(19999,29999)])
	await until("공통 도입부", func(): return m._ui["skip"].visible and m._offer == Vector2i(0,12000))
	if host:
		await key(KEY_SPACE)
		await key(KEY_SPACE)
		await sleep(0.15)
		check("혼자 두 번 눌러도 이동 안 함", m._votes.size()==1 and BgMusic.position_ms < 3000)
		m._tell({"chat":"voted"})
	else:
		await until("다른 한 사람만 찬성", func(): return m._messages.get_parsed_text().contains("voted") and m._votes.size()==1)
		m._ui["skip"].pressed.emit()
	await until("첫 노트보다 2초 앞", func(): return BgMusic.position_ms >= 10000 and BgMusic.position_ms < 10500)
	check("음악과 영상 같이 이동", BgMusic.seeks.size() == 1 and get_tree().current_scene.get_node("VideoStreamPlayer").stream_position >= 10.0)
	await until("두 번째 구간은 새 투표", func(): return m._ui["skip"].visible and m._offer == Vector2i(16000,30000) and m._votes.is_empty())
	if host:
		m._on_message({"t":"files","from":2,"skip":"yes","run":m._run,"lo":0,"hi":12000})
		check("직전 구간 표는 무시", m._votes.is_empty())
		await sleep(0.20)
		m._ui["skip"].pressed.emit()
	else:
		await until("재투표", func(): return m._votes.size()==1)
		await key(KEY_SPACE)
	await until("중간 구간도 함께 이동", func(): return BgMusic.position_ms >= 28000 and BgMusic.seeks.size()==2)
	await until("완주", func(): return m._result.visible and m._rank.size()==2 and m._record.detail.size()==2)
	var game: Dictionary = m._read_session(m.cfg["session"])["games"][0]
	check("저장된 난이도", game["diffs"] == {"1":"hard","2":"easy"})
	check("결과에 혼합 표시와 노트 수",m._ui["rank_song"].text.contains("난이도 혼합") and row(0).contains("노트 5개"))
	check("전적에 참가자별 노트 수",game.get("mixed") and int(game["chart_notes"]["1"])==5 and int(game["chart_notes"]["2"])==5)
	for i in 2:
		check("결과에 난이도", row(i).contains(game["diffs"][str(int(m._rank[i]["id"]))]))
	await lobby()


func personal_host() -> void:
	m._connect_room("")
	await until("혼자 방에 입장", func(): return m._is_host())
	for i in 3:
		m._ui["cpu_add"].pressed.emit()
	print("CODE ", m.code)
	await until("사람이 들어오면 마지막 CPU 교체", func(): return m._players().size() == 2 and m._cpus == [2,2,0])
	m._change_cpu(-2, true)
	m._change_cpu(-1, true)
	pick("user://levels/One/hard.enso")
	await until("곡 선택 완료", func(): return m._path != "")
	check("각자 선택과 컴퓨터 지원", m._ui.has("cpu_add") and m._ui.has("policy"))
	m._open_modes()
	m._select_vision(2)
	m._preview_speed(1.25)
	m._apply_modes()
	await until("배속 확정", func(): return m._can_pick())
	for i in 2:
		m._ui["cpu_add"].pressed.emit()
	await until("참가자 네 명", func(): return m._ui["players"].get_child_count() == 4)
	for i in 2:
		m._ui["players"].get_child(3).find_child("Difficulty", true, false).pressed.emit()
	await until("각자 선택 확인", func(): return m._all_ready() and m._vision_for(2) == 4)
	check("내 설정과 빈자리 제한", m._vision == 2 and m._ui["cpu_add"].disabled)
	var confirmed: String = m._confirmed[2]
	m._confirmed[2] = "0"
	check("옛 버전의 공통 모드 확인으로 시작 불가", not m._all_ready())
	m._confirmed[2] = confirmed
	m._on_message({"t": "files", "from": 99, "my_vision": 1})
	m._on_message({"t": "files", "from": 2, "my_vision": 0})
	check("준비 후 변경 거부", m._vision_for(2) == 4 and m._vision == 2)
	m._start_ready()
	await personal_result()
	give(1).pressed.emit()
	await until("모드 유지", func(): return not m._is_host() and m._cpus == [2,4,0] and m._vision == 2)
	await until("새 방장의 변경", func(): return m._cpus == [2,0,0])
	await sleep(0.5)


func personal_friend() -> void:
	await join()
	await until("내 모드 버튼", func(): return m._path != "" and m._ui["mode_button"].is_visible_in_tree() and m._speed == 1.25 and m._cpus == [2,4,0])
	check("친구는 기본 시야", m._vision == 0 and m._vision_for(1) == 2 and not m._ui["cpu_add"].is_visible_in_tree())
	m._ui["mode_button"].pressed.emit()
	check("배속과 공통 설정은 방장만", not m._ui["plus"].is_visible_in_tree() and not m._ui["policy"].is_visible_in_tree())
	m._ui["visions"].get_child(4).pressed.emit()
	m._ui["apply"].pressed.emit()
	await until("방장에게서 내 설정 확인", func(): return m._vision == 4 and m._speed == 1.25)
	m._toggle_ready()
	await personal_result()
	await until("권한 이전", func(): return m._is_host() and m._same_mode())
	check("방장 변경 후 모드와 CPU 유지", m._vision == 4 and m._vision_for(1) == 2 and m._cpus == [2,4,0])
	m._ui["players"].get_child(3).find_child("Remove", true, false).pressed.emit()
	await sleep(1.0)


func personal_result() -> void:
	await until("개인 모드로 연주", func(): return m._where == m.GAME_SCENE and not m._hold)
	var beats := get_tree().current_scene.get_node("note_column/beat_column")
	check("각자 다른 시야", (m._mask != null and beats.modulate.a == 1.0) if m._me == 1 else (m._mask == null and beats.modulate.a == 0.0))
	check("배속 공통, 사람은 자동 플레이 끔", Mods.song_speed == 1.25 and not Mods.autoplay)
	await until("CPU 실시간 콤보", func(): return m._scores[-2]["c"] > 1 and m._scores[-2]["c"] < 40)
	await until("네 명의 상세 결과", func(): return m._result.visible and m._rank.size() == 4 and m._record["detail"].size() == 4)
	check("퍼펙트 CPU의 점수·콤보·SS·FC", m._rank[0]["id"] == -2 and m._rank[0]["s"] == 1250000 and m._rank[0]["c"] == 40 and m._totals[-2] == [1,0,0,0,1,0,1])
	check("보통과 퍼펙트는 다른 판정", m._record["detail"]["-2"]["n"] == [40,0,0,0] and m._record["detail"]["-1"]["n"][0] < 40)
	var saved: Dictionary = m._read_session(m.cfg["session"])["games"][0]
	m._show_round(saved, 0)
	for i in 4:
		var id := int(m._rank[i]["id"])
		var mode: String = {1:"바늘눈", 2:"Timing Blind", -1:"보통", -2:"퍼펙트"}[id]
		var archived := m._ui["results"].get_child(i) as Control
		check("참가자별 모드와 난이도 " + mode, row(i).contains(mode) and archived.find_child("Mode", true, false).text.contains(mode))
		if id < 0:
			check("CPU에 가짜 DP 없음", archived.find_child("Cells", true, false).get_child(1).get_child(1).text == "-")
	print("RANK ", m._rank.map(func(r): return [int(r["id"]), int(r["s"]), m._record["detail"][str(int(r["id"]))]["n"]]))
	await lobby()


# ------------------------------------------------------------ 네 명이 같은 곡 여섯 판. 다시 켜서 두 방을 구분한다.
func history_host() -> void:
	await history()


func history_friend() -> void:
	m._set_lang("en")
	await history()


func history() -> void:
	m._open = true
	await until("입장 화면", func(): return m._menu.visible)
	m._ui["history"].pressed.emit()
	await get_tree().process_frame
	var sessions: VBoxContainer = m._ui["sessions"]
	var rounds: VBoxContainer = m._ui["rounds"]
	if FileAccess.file_exists("user://played"):
		check("다시 켜도 두 방", sessions.get_child_count() == 2 and rounds.get_child_count() == 1)
		sessions.get_child(1).pressed.emit()
		check("같은 곡 여섯 판 보존", rounds.get_child_count() == 6)
		for i in 6:
			rounds.get_child(i).pressed.emit()
			var results: VBoxContainer = m._ui["results"]
			var winner := results.get_child(0)
			var cells := winner.find_child("Cells", true, false)
			check("점수·판정·소수점 DP 복원", results.get_child_count() == 4 and cells.get_child(1).get_child(1).text == "%.1f" % (i + 1.5) and cells.get_child(3).get_child(1).text == "40" and winner.find_child("Right", true, false).text == "1,000,000")
			check("포기한 사람에게 등급 없음", (results.get_child(3).find_child("Grade", true, false).texture == null) == (i == 5))
		return
	check("빈 전적", m._ui["empty"].is_visible_in_tree())
	m._history.hide()
	var rank := []
	for id in range(1, 5):
		rank.append({"id": id, "name": "동명", "s": 1000000 - (id - 1) * 30000, "c": 40, "a": [100.0, 95.0, 94.99, 90.0][id-1], "state": "done"})
	for n in [6, 1]:
		m._me = 2
		m._joined = true
		m._room = {"players": rank.map(func(r): return {"id": r["id"], "name": r["name"], "state": "lobby", "off": false, "have": true}), "host": 1, "chart": {"title": "반복", "diff": "hard"}, "phase": "lobby"}
		m._room_name = "시험"
		m._open_session(false)
		check("같은 이름의 새 방은 초기화", m._totals.is_empty())
		if n == 1:
			var info := {"t": "files", "from": 3, "lineup": [], "totals": {"1": [2.0, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0]}}
			m._on_message(info)
			check("방장이 아닌 사람이 보낸 전적 무시", m._totals.is_empty())
			info["from"] = 1
			m._on_message(info)
			check("늦게 들어오면 앞선 횟수만 받음", m._totals[1][0] == 2 and m._session["games"].is_empty())
		for run in range(1, n + 1):
			m._begin_record(run)
			if run == 6:
				rank[3].merge({"state": "quit", "a": 100.0}, true)
			var over := {"t": "over", "run": run, "rank": rank}
			m._on_message(over)
			m._on_message(over)
			for id in [1, 3, 4]:
				m._on_message({"t": "files", "from": id, "run": run, "n": [40, 0, 0, 0] if id != 3 else [37, 1, 1, 1], "dp": run + 0.5})
			if run == 3:
				m._session = {}
				m._open_session(true)
				check("다시 입장해도 누적", m._totals[1] == [3, 0, 0, 0, 3, 0, 3])
		check("저장 성공", not m._save_failed)
		if n == 6:
			await get_tree().process_frame
			await get_tree().process_frame
			check("중복 순위, 늦은 판정, FC와 SS", m._totals[1] == [6, 0, 0, 0, 6, 0, 6])
			check("같은 이름의 2등과 S, 상세 미수신", m._totals[2] == [0, 6, 0, 0, 0, 6, 0])
			check("미스가 있으면 FC가 아님", m._totals[3] == [0, 0, 6, 0, 0, 0, 0])
			check("포기 제외", m._totals[4] == [0, 0, 0, 5, 5, 0, 0])
			var stats: Node = m._ui["players"].get_child(3).find_child("Stats", true, false)
			check("네 번째 줄에 누적", stats.get_child(3).get_child(1).text == "5" and stats.get_child(4).get_child(1).text == "5")
			check("네 줄이 다 들어감", m._lobby.size.y <= m._view.y)
		else:
			check("앞선 두 판에 직접 친 한 판 추가", m._totals[1][0] == 3 and m._session["games"].size() == 1)
		m._leave()
		await sleep(0.05)
	FileAccess.open(m.HISTORY + "/0.json", FileAccess.WRITE).store_string("{")
	FileAccess.open("user://played", FileAccess.WRITE).store_string("1")
	print("RESTART")
	OS.kill(OS.get_process_id())


# 긴 왕복 시간에 조각 하나씩만 부탁하면 매번 보내는 쪽이 놀게 된다.
func latency_host() -> void:
	net("rate 800000")
	net("delay 120")
	await make_room()
	pick("user://levels/One/hard.enso")
	await until("레벨을 받음", func(): return m._player(2).get("have", false), 60)
	await sleep(1.0)


func latency_friend() -> void:
	net("delay 100")
	await join()
	await until("파일 목록", func(): return int(m._dl.get("from", 0)) != 0)
	var began := Time.get_ticks_msec()
	var single := 0
	var had_rate := false
	while m._path == "" and Time.get_ticks_msec() - began < 40000:
		if m._get_percent() > 20 and m._get_percent() < 90 and m._dl["win"] <= m.CHUNK:
			single += 1
		had_rate = had_rate or (m._ui["progress"].visible and m._ui["rate"].text.contains("iB/s") and m._ui["rate"].text.contains("초 남음"))
		await get_tree().process_frame
	print("DOWNLOAD ", Time.get_ticks_msec() - began, " ms")
	check("곡을 다 받음", m._path != "" and FileAccess.file_exists("user://levels/One/media/song.ogg"))
	check("느린 구간에도 요청을 겹친다", single == 0)
	check("속도와 남은 시간 표시", had_rate)


# ------------------------------------------------------------ 경기 중에 친구 게임이 꺼졌다가 다시 켜짐
func crash_host() -> void:
	await make_room()
	pick("user://levels/One/hard.enso")
	await start()
	await until("친구가 끊긴 것이 보인다", func(): return m._run != 0 and m._scores[2]["off"], 40)
	await until("친구가 돌아와서 그만둔 것으로", func(): return m._scores[2]["state"] == "quit", 40)
	await result()
	await lobby()
	pick("user://levels/One/hard.enso")
	await start()
	await result()
	await sleep(1.0)


func crash_friend() -> void:
	if FileAccess.file_exists("user://crashed"):
		check("하던 방 번호가 적혀 있다", m._code_edit.text == FileAccess.get_file_as_string("user://code.txt"))
		m._join()
		await until("다시 들어감", func(): return m._online)
		check("같은 자리", m._me == 2)
		await until("다음 판을 고름", func(): return m._room.get("phase") == "lobby" and m._path != "", 40)
		while m._run == 0:                                    # 방장이 곡을 고르면 준비가 풀린다
			if not m._ready_on:
				m._toggle_ready()
			await sleep(0.5)
		await result()
		return
	await join()
	await ready_up()
	await until("시작", func(): return m._run != 0 and not m._hold)
	await sleep(0.6)
	FileAccess.open("user://crashed", FileAccess.WRITE).store_string("1")
	print("RESTART")
	OS.kill(OS.get_process_id())


# ------------------------------------------------------------ 시작을 기다리는 중에 방장이 끊김, 경기 중에 줄은 살아 있는데 아무것도 안 옴
func hole_host() -> void:
	await make_room()
	pick("user://levels/One/hard.enso")
	await until("모두 준비", func(): return m._all_ready(), 60)
	m._send({"t": "start"})
	await until("로딩 끝", func(): return m._sent_loaded)
	net("cut 1")
	await until("끊김", func(): return not m._online)
	await until("다시 들어가서 시작", func(): return m._online and not m._hold)
	await sleep(0.5)
	net("hole 14")
	await until("끊긴 것을 알아챔", func(): return not m._online, 20)
	await until("다시 들어감", func(): return m._online, 20)
	await result()
	await sleep(1.0)


func hole_friend() -> void:
	await join()
	await ready_up()
	await until("시작", func(): return m._run != 0 and not m._hold)
	await result()
	await sleep(1.0)


# ------------------------------------------------------------ 받자마자 준비, 방장 넘기기, 도중에 게임을 끈 사람도 순위에
func give_host() -> void:
	await make_room()
	pick("user://levels/One/hard.enso")
	await until("친구 준비", func(): return m._all_ready(), 60)
	await sleep(0.5)
	check("준비가 안 풀린다", m._all_ready())
	check("넘기는 버튼은 친구 줄에만", give(1).is_visible_in_tree() and not give(0).is_visible_in_tree())
	give(1).pressed.emit()
	await until("친구가 방장", func(): return m._players()[0]["id"] == 2 and not m._is_host())
	await get_tree().process_frame
	check("이제 준비 버튼", m._ui["ready"].visible and not m._ui["host_row"].visible and not give(0).visible and not give(1).visible)
	await until("친구가 고른 곡", func(): return m._path == "user://levels/One/easy.enso", 40)
	m._toggle_ready()
	await until("시작", func(): return m._run != 0 and not m._hold)
	await until("조금 침", func(): return m._scores[1]["c"] > 3)
	print("DONE")
	get_tree().quit()
	await sleep(9)


func give_friend() -> void:
	await join()
	await until("레벨 있음", func(): return m._path != "", 60)
	var late: Dictionary = m._room.duplicate(true)            # 서버가 내 레벨을 모를 때 보낸 소식이 준비를 누른 뒤에 도착
	late["players"][1].merge({"have": false, "ready": false}, true)
	m._toggle_ready()
	m._on_room(late)
	await until("방장이 됨", func(): return m._is_host(), 30)
	pick("user://levels/One/easy.enso")
	await start()
	await until("방장이던 사람이 나감", func(): return m._run != 0 and m._scores[1]["state"] == "gone", 40)
	await result()
	check("나간 사람도 순위에", row(0).begins_with("1  친구") and row(1) == "2  방장 나갔어요")


# ------------------------------------------------------------ 가짜 친구: 들어가서, 곡을 고르면 준비하고 같이 친다. 혼자 남으면 끝.
# 진짜 ENSO 로 만든 방에도 들어간다: python tests/run_multi.py friend 방번호
func bot_host() -> void:
	await make_room()
	for f in ["hard", "easy"]:
		pick("user://levels/One/%s.enso" % f)
		await start()
		await result()
		await lobby()


func bot_friend() -> void:
	if args.size() > 2:
		ProjectSettings.set_setting("application/config/version", args[2])     # 게임 버전이 방과 같아야 들어간다
	await join()
	await until("방 소식", func(): return m._players().size() > 1)
	while m._players().size() > 1:
		if m._where == m.LIST_SCENE and m._path != "" and not m._is_host() and not m._ready_on:
			m._toggle_ready()
		elif m._where == m.WIN_SCENE and not m._rank.is_empty():
			m._go_list()
		await sleep(0.5)


# ------------------------------------------------------------ 시작을 기다리다 오래 끊기면 혼자 시작하고, 나중에 결과가 합쳐진다
func alone_host() -> void:
	await make_room()
	pick("user://levels/One/hard.enso")
	await start()
	await until("기다리는 동안의 순위", func(): return m._result.visible and m._rank.is_empty(), 40)
	await get_tree().process_frame
	check("끊긴 친구는 끝낸 나보다 아래", row(0).begins_with("1  방장") and row(1).begins_with("2  친구") and row(1).contains("끊겼어요"))
	await result()
	await until("늦은 결과가 들어옴", func(): return m._rank.all(func(r): return r["state"] == "done"), 60)
	await details()
	await sleep(1.0)


func alone_friend() -> void:
	await join()
	await ready_up()
	await until("로딩 중", func(): return m._run != 0)
	net("cut 17")
	await until("끊김", func(): return not m._online)
	await until("혼자 시작", func(): return m._sent_loaded and not m._hold, 15)
	check("시작 신호 없이", m._go_srv == 0.0)
	await result()
	await sleep(1.0)


# ------------------------------------------------------------ 못 들어가는 경우
func refuse_host() -> void:
	m._code_edit.text = "999999"
	m._join()
	await until("없는 방", func(): return m._menu_msg.text.begins_with("그런 방이 없어요"))
	net("cut 60")
	m._connect_room("")
	await until("다시 해 보는 중", func(): return m._menu_msg.text.contains("다시 해 보는 중"))
	await until("서버에 연결할 수 없어요", func(): return m._menu_msg.text.begins_with("서버에 연결할 수 없어요") and not m._want, 60)
	print("CODE 0")


func refuse_friend() -> void:
	cfg_server("ws://127.0.0.1:9")
	m._connect_room("")
	await sleep(0.5)
	m._leave()                                                # 연결 중에 그만두기
	check("그만둠", not m._want and m._ws == null)


func cfg_server(url: String) -> void:
	m.cfg["server"] = url


# ------------------------------------------------------------ 인증서 두 가지 (진짜 서버로만): 같이 넣은 목록, PC 의 목록, 엉뚱한 목록
func ca_host() -> void:
	for mode in ["mine", "pc", "bad"]:
		m.cfg["ca"] = "mine" if mode == "bad" else mode
		if mode == "bad":
			DirAccess.copy_absolute("user://bad_ca.pem", m.CA_PATH)
			m._ca = null
		var t := Time.get_ticks_msec()
		m._connect_room("")
		await until("연결 끝 " + mode, func(): return m._online or not m._want, 60)
		print("CA %s: 들어감 %s (%s), %d ms" % [mode, m._online, "mine" if m._ca_mine else "pc", Time.get_ticks_msec() - t])
		if mode == "mine":
			check("같이 넣은 목록으로 한 번에", m._online and m._ca_mine)
		m._leave()
		await sleep(0.5)
		m.cfg["news"] = "https://github.com/godotengine/godot/releases/download/4.8-stable/SHA512-SUMS.txt"     # GitHub 의 파일은 다른 주소로 넘어간다
		if mode == "mine":
			m._open_menu()
		else:
			m._ask_news(mode == "bad")                          # 엉뚱한 목록이면 PC 의 목록으로 한 번 더
		var r: Array = await m._news.request_completed
		if mode == "bad":
			check("엉뚱한 목록으로는 안 된다 %d" % r[0], r[0] == HTTPRequest.RESULT_TLS_HANDSHAKE_ERROR)
			r = await m._news.request_completed
		check("GitHub 에서 받기 %s: %d %d, %d바이트" % [mode, r[0], r[1], r[3].size()], r[0] == HTTPRequest.RESULT_SUCCESS and r[1] == 200 and r[3].size() > 100)
	print("CODE 0")


func ca_friend() -> void:
	pass
