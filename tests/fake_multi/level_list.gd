extends Control

var selected := ""
var reloads := 0


func get_selected_chart_path() -> String:
	return selected


func reload_levels() -> void:
	reloads += 1
	if Global.current_chart != null:
		selected = Global.current_chart.chart_path
