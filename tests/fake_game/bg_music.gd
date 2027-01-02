extends AudioStreamPlayer


func _ready() -> void:
	var data := PackedByteArray()
	data.resize(8000 * 30)
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_8_BITS
	wav.mix_rate = 8000
	wav.data = data
	stream = wav
