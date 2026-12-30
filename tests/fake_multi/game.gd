extends Control
# 시작 애니메이션이 끝나면 곡이 나오고, 노트를 0.1초에 하나씩 친다. 다 치면 클리어 화면으로.

class Video extends Control:
	var stream_position := 0.0

	func is_playing() -> bool:
		return true


var seed_ := 0


func _ready() -> void:
	var chart = Global.current_chart
	assert(FileAccess.file_exists(chart.song_path()))
	print("VIDEO ", chart.get_video_background())
	var wav := AudioStreamWAV.new()
	wav.data = PackedByteArray([0, 0, 0, 0])
	var breaks := OS.get_cmdline_user_args()[1] in ["difficulty", "lag", "confirm"]
	if breaks:
		wav.mix_rate = 8000
		var silence := PackedByteArray()
		silence.resize(40 * wav.mix_rate)
		wav.data = silence
		var video := Video.new()
		video.name = "VideoStreamPlayer"
		add_child(video)
	BgMusic.stream = wav                 # 게임은 로딩이 끝나면 곡을 넣어 둔다
	await %animator.animation_finished
	print("START %.3f" % Time.get_unix_time_from_system())
	if breaks:
		BgMusic.play()
		while BgMusic.position_ms < 28200:
			await get_tree().process_frame
			if not is_inside_tree():
				BgMusic.stop()
				return
		BgMusic.stop()
	var rng := RandomNumberGenerator.new()
	rng.seed = hash(OS.get_cmdline_user_args()[0])
	for i in chart.note_count():
		await get_tree().create_timer(0.1).timeout
		%accuracy_manager.judge(0 if rng.randf() < 0.8 else rng.randi_range(1, 3))
	var acc: float = %accuracy_manager.avg_accuracy
	Global.result_counts = %accuracy_manager.counts.duplicate()
	Global.result_accuracy = acc
	Global.result_combo = %accuracy_manager.max_combo
	Global.result_score = roundi(int(1000000 * (acc / 100.0 * 0.3 + float(%accuracy_manager.max_combo) / chart.note_count() * 0.7)) * Mods.score_multiplier)
	Global.result_pp = roundi(acc * 2.0)
	get_tree().change_scene_to_file("res://scenes/gameplay/win_screen.tscn")
