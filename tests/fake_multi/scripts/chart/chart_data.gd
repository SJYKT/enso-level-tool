extends RefCounted

var chart_path := ""
var metadata := {}
var notes := 0


func is_empty() -> bool: return metadata.is_empty()
func note_count() -> int: return notes
func get_od() -> float: return 5.0
func get_song_title() -> String: return metadata.get("name", "")
func get_song_source() -> String: return "가수"
func get_mapper() -> String: return "나"
func song_path() -> String: return _full("song")
func get_video_background() -> String: return _full("video_bg")


func _full(key: String) -> String:
	var v := str(metadata.get(key, ""))
	return v if v == "" else chart_path.get_base_dir().path_join(v).simplify_path()
