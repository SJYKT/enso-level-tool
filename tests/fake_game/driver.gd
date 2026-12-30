extends Node
# 플레이에서 빠져나가는 길을 차례로 다 해 본다. ENSO 처럼 장면은 프레임 중간에 비고 다음 프레임에 새로 생긴다.
# 그때 연결 스크립트가 빈 장면을 건드리면 여기(디버그판)서는 SCRIPT ERROR 가 나고, 배포판인 ENSO 는 그대로 꺼진다.

const GAME := "res://scenes/gameplay/game.tscn"
const WIN := "res://scenes/gameplay/win_screen.tscn"
const MENU := "res://scenes/menus/level_selector.tscn"


func _ready() -> void:
	await get_tree().create_timer(0.5).timeout       # 연결될 때까지
	await _play()
	await _pause()
	await _go(MENU)
	await _play()
	await _pause()
	get_tree().reload_current_scene()
	await _start()
	get_tree().current_scene.get_node("%Game Over").visible = true
	await _frames(3)
	get_tree().reload_current_scene()
	await _start()
	await _go(MENU)
	await _play()
	await _go(WIN)                                   # 클리어하고 바로 나가기
	await _go(MENU)
	await _play()
	await _go(WIN)                                   # 버튼이 생기려는 순간에 다시 하기
	await get_tree().create_timer(2.0).timeout
	await get_tree().process_frame
	OS.delay_msec(500)
	get_tree().change_scene_to_file(GAME)
	await _start()
	await _go(WIN)                                   # 릴스로 제작 버튼
	await get_tree().create_timer(2.6).timeout
	var button := get_tree().current_scene.get_node("Buttons").get_child(0) as Button
	print("BUTTON ", button.text)
	button.pressed.emit()
	await _frames(3)
	await _go(MENU)
	await _play()
	print("DONE")
	get_tree().quit()                                # 플레이 도중에 게임 끄기


func _frames(n: int) -> void:
	for i in n:
		await get_tree().process_frame


func _go(scene: String) -> void:
	get_tree().change_scene_to_file(scene)
	await _frames(4)


func _play() -> void:
	get_tree().change_scene_to_file(GAME)
	await _start()


func _start() -> void:
	await _frames(3)
	BgMusic.play()
	for kind in [0, 0, 3, 4, 1]:
		await _frames(2)
		get_tree().current_scene.get_node("%accuracy_manager").judge(kind)
	await _frames(2)


# 일시정지했다가, ENSO 처럼 풀자마자 같은 프레임에 장면을 바꾸게 둔다
func _pause() -> void:
	Global.pause_game.emit(true)
	BgMusic.stream_paused = true
	await _frames(4)
	Global.pause_game.emit(false)
	BgMusic.stream_paused = false
