extends RefCounted


static func parse_metadata(path: String) -> Dictionary:
	var out := {}
	for line in FileAccess.get_file_as_string(path).split("\n"):
		if line.strip_edges() == "[notes]":
			break
		var kv := line.split("=", true, 1)
		if kv.size() == 2:
			out[kv[0].strip_edges()] = kv[1].strip_edges()
	return out
