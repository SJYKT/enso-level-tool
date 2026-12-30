extends Node

const WEIGHTS := [1.0, 0.6667, 0.3334, 0.0]

var counts := {0: 0, 1: 0, 2: 0, 3: 0}
var combo := 0
var max_combo := 0
var bonus_score := 0
var avg_accuracy := 100.0


# kind: 0 PERFECT, 1 OK, 2 BAD, 3 MISS
func judge(kind: int) -> void:
	%beat_receptor._cursor += 1
	combo = 0 if kind == 3 else combo + 1
	max_combo = maxi(max_combo, combo)
	counts[kind] += 1
	var total := 0
	var sum := 0.0
	for k in counts:
		total += counts[k]
		sum += WEIGHTS[k] * counts[k]
	avg_accuracy = 100.0 * sum / total
