extends Node

var autoplay := false
var no_fail := false
var speed_enabled := false
var song_speed := 1.0
var score_multiplier := 1.0


func recompute_score_multiplier() -> void:
	score_multiplier = song_speed if speed_enabled else 1.0
