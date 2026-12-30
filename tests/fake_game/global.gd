extends Node

signal pause_game(paused: bool)

var current_chart = Chart.new()
var result_counts := {0: 2, 1: 1, 2: 0, 3: 0}
var result_accuracy := 88.9
var result_score := 900000
var result_pp := 7
var result_combo := 3


class Chart:
	var chart_path := "user://levels/test/__hard.enso"
	var metadata := {"color_scheme": "#ff8844"}

	func note_count() -> int: return 4
	func get_od() -> float: return 50.0
	func get_song_title() -> String: return "시험 곡"
	func get_song_source() -> String: return "가수"
	func get_mapper() -> String: return "나"
	func get_bpm() -> float: return 2.0
	func preview_start() -> float: return 1.0
	func get_end_song_position() -> float: return 20.0
	func song_path() -> String: return "user://levels/test/song.mp3"
	func get_bg() -> String: return "user://levels/test/bg.png"
