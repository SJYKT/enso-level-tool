extends RefCounted


static func load_chart(path: String):
	var chart = load("res://scripts/chart/chart_data.gd").new()
	chart.chart_path = path
	chart.metadata = load("res://scripts/chart/chart_parser.gd").parse_metadata(path)
	chart.notes = FileAccess.get_file_as_string(path).count("\n@ ")
	(Engine.get_main_loop() as SceneTree).root.get_node("Global").current_chart = chart
	return chart
