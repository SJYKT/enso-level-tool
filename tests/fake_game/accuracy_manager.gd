extends Node

var counts := {0: 0, 1: 0, 2: 0, 3: 0}
var combo := 0
var max_combo := 0
var bonus_score := 0
var avg_accuracy := 0.0


func hit() -> void:
	counts[0] += 1
	combo += 1
	max_combo = combo
	avg_accuracy = 100.0
