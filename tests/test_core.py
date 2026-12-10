import io
import zipfile

from enso_tool import insert
from enso_tool.chart import EnsoChart
from enso_tool.level import Level, MediaFile
from enso_tool.osu import load_osu_source, new_mania_map
from enso_tool.timing import merge_timings

SAMPLE = """[metadata]
name = Test Song
source = Someone
mapper = Me
song = ./song.mp3
color_scheme = ["#FDB9D0", "#9DE2DB"]
preview_start = 1000
bpm = 120
beat0 = 500
overall_difficulty = 0.9
health_gain = 5
health_drain = 5
shape_accuracy = 5
time_accuracy = 5
bg = ./bg.png

[notes]
[[hline]]
@ 1000 0 0.5
! 1 0.5

[(triangle)]
@ 1500 0.5 0
@ 2000 1 1
@ 2500 0 1

[[l]]
@ 3000 0 0
@ 3250 0 1
! 1 1

{deadzone_spawn}
#1200 1 0.1,0.1,0.2,0.2

"""


def make_level() -> Level:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Test Song by Someone mapped by Me/", b"")
        z.writestr("Test Song by Someone mapped by Me/song.mp3", b"ID3fake")
        z.writestr("Test Song by Someone mapped by Me/bg.png", b"PNGfake")
        z.writestr("Test Song by Someone mapped by Me/insane.enso", SAMPLE)
    return Level.from_ensz(buf.getvalue())


def test_roundtrip_text():
    c = EnsoChart.parse(SAMPLE)
    assert len(c.shapes) == 3 and c.note_count == 6
    again = EnsoChart.parse(c.to_text())
    assert [s.times for s in again.shapes] == [s.times for s in c.shapes]
    assert "{deadzone_spawn}" in c.to_text()


def test_overall_difficulty_matches_game_formula():
    c = EnsoChart.parse(SAMPLE)
    # 6 notes over 2.25s, 1 dead zone
    expected = 20 * 0.025 + 6 / 100 * 0.4 + (6 / 2.25) / 3 * 1.2 + 1 / 10 * 0.6 + (1 / 2.25) * 1.2
    assert abs(c.overall_difficulty() - expected) < 1e-9


def test_ensz_olz_roundtrip_keeps_shapes():
    lv = make_level()
    maps, files = load_osu_source(lv.to_olz(), "x.olz")
    assert maps[0].column_times() == [1000, 1500, 2000, 2500, 3000, 3250]
    reps = insert.apply(lv, insert.default_rows(lv, maps), 50)
    assert reps["insane"].kept == 3 and reps["insane"].new_solo == 0


def test_small_edit_keeps_most_shapes():
    c = EnsoChart.parse(SAMPLE)
    out, rep = merge_timings(c, [1000, 1500, 2020, 2500, 3000, 4000])
    assert rep.kept == 1 and rep.moved == 1 and rep.dissolved == 1
    assert sorted(out.all_times) == [1000, 1500, 2020, 2500, 3000, 4000]
    assert out.solo_count == 2  # 3000 (풀린 l) + 4000 (새 타이밍)


def test_global_shift_detected():
    c = EnsoChart.parse(SAMPLE)
    out, rep = merge_timings(c, [t + 40 for t in c.all_times])
    assert rep.global_shift == 40 and rep.dissolved == 0
    assert "#1240" in out.tail


def test_new_map_and_other_columns_preserved():
    m = new_mania_map(title="t", artist="a", creator="c", version="v", audio="song.mp3", background=None,
                      bpm=120, beat0=0, preview=None, times=[100, 200])
    assert m.column_times() == [100, 200]
    from enso_tool.osu import HitObject
    m.hit_objects.append(HitObject(448, 192, 150.0, 1, "0,0:0:0:0:"))
    m2 = m.with_changes(column_times=[300])
    assert m2.column_times() == [300]
    assert any(h.column(4) == 3 for h in m2.hit_objects)


def test_from_osu_selected_difficulties():
    lv0 = make_level()
    maps, files = load_osu_source(lv0.to_olz(), "x.olz")
    lv = Level.from_osu([(maps[0], "mine")], files, mapper="Me", audio_duration_ms=10000)
    assert list(lv.diffs) == ["mine"]
    assert lv.diffs["mine"].solo_count == 6
    assert lv.bpm == 120 and lv.beat0 == 500
    assert "colors" in lv.needs_check


def test_export_folder(tmp_path):
    lv = make_level()
    path = lv.export_folder(str(tmp_path))
    names = sorted(p.name for p in __import__("pathlib").Path(path).iterdir())
    assert names == ["Test Song.ensz", "Test Song.mp3", "Test Song.olz"]


def test_mapper_with_enso_rejected():
    lv = make_level()
    lv.mapper = "ENSO Team"
    assert any("enso" in p for p in lv.problems())


def test_osu_standard_timing_merge_and_slider_ends():
    from enso_tool.osu import parse_osu
    text = """osu file format v14

[General]
Mode: 0

[Difficulty]
SliderMultiplier:1

[TimingPoints]
0,500,4,2,0,100,1,0

[HitObjects]
256,192,1000,1,0,0:0:0:0:
256,192,1005,1,0,0:0:0:0:
100,100,2000,2,0,L|200:100,2,100
256,192,4000,12,0,5000,0:0:0:0:
"""
    m = parse_osu(text)
    times, merged = m.timing_info()
    assert times == [1000, 2000] and merged == 1
    times2, _ = m.timing_info(slider_ends=True)
    assert times2 == [1000, 2000, 2500, 3000]


def test_difficulty_order_colors_and_end():
    lv = make_level()
    for n in ("easy", "hard", "normal"):
        lv.diffs[n] = lv.diffs["insane"].copy()
    names = ["insane", "easy", "hard", "normal"]
    assert list(lv.diffs) == names
    lv.move_diff("easy", -1)
    lv.move_diff("normal", -2)
    lv.move_diff("insane", +5)
    want = ["easy", "normal", "hard", "insane"]
    assert list(lv.diffs) == want and lv.order_problem() == ""
    lv.colors = ["#111111", "#222222", "#333333"]
    lv.extra_meta["end_song_position"] = "90000"
    data = lv.to_ensz()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        stems = sorted(n.split("/")[-1][:-5] for n in z.namelist() if n.endswith(".enso"))
        txt = z.read([n for n in z.namelist() if n.endswith("insane.enso")][0]).decode()
    # 게임은 파일 이름 순서로 보여 준다: 앞의 _ 로 순서를 맞추고, 이름은 _ 가 빈칸이 되어 안 보인다
    assert [s.lstrip("_") for s in stems] == want
    from enso_tool.chart import godot_capitalize
    assert [godot_capitalize(s) for s in stems] == ["Easy", "Normal", "Hard", "Insane"]
    assert 'color_scheme = ["#111111", "#222222", "#333333"]' in txt and "end_song_position = 90000" in txt
    back = Level.from_ensz(data)
    assert list(back.diffs) == want and back.colors == lv.colors
    assert back.extra_meta["end_song_position"] == "90000"
    # 곡 끝 위치를 지우면 파일에서도 빠진다
    back.extra_meta.pop("end_song_position")
    assert "end_song_position" not in back.chart_text("easy")
    # 이미 알파벳 순이면 이름 그대로
    lv.diffs = {n: lv.diffs[n] for n in sorted(lv.diffs)}
    assert lv.file_stems() == {n: n for n in lv.diffs}
    # 숫자로 시작하는 이름은 순서를 못 맞출 수 있다
    lv.diffs = {"hard": lv.diffs["hard"], "2nd": lv.diffs["easy"]}
    assert "2nd" in lv.order_problem()


def test_godot_capitalize_and_overall_format():
    from enso_tool.chart import format_overall, godot_capitalize
    assert godot_capitalize("sj's_insane") == "Sj's Insane"
    assert godot_capitalize("__hard_1.2x") == "Hard 1.2x"
    assert godot_capitalize("hard2") == "Hard 2"
    assert godot_capitalize("easy") == "Easy"
    assert format_overall(3.456) == "3.46" and format_overall(3.4) == "3.4" and format_overall(3.0) == "3"
