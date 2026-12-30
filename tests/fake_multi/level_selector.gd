extends Control

var shown := ""


func _ready() -> void:
	Global.refresh_level_selector.connect(func(): %"Level List".reload_levels())


func _on_level_item_hovered(path: String, _force := false) -> void:
	shown = path


func _input(event: InputEvent) -> void:              # 진짜 게임의 화면 키보드(addons/onscreenkeyboard)가 하는 일
	var focus := get_viewport().gui_get_focus_owner()
	if event is InputEventKey and event.keycode == KEY_ENTER and focus is LineEdit:
		focus.release_focus()
