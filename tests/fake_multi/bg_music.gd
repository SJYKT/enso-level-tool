extends AudioStreamPlayer

var position_ms := 0
var seeks := []


func _process(_delta: float) -> void:
	if playing:
		var now := roundi(get_playback_position() * 1000)
		if now - position_ms > 2000:
			seeks.append(now)
		position_ms = now
