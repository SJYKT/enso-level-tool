extends Control

var shown := ""


func _ready() -> void:
	Global.refresh_level_selector.connect(func(): %"Level List".reload_levels())


func _on_level_item_hovered(path: String, _force := false) -> void:
	shown = path
