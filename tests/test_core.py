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
    # 0.7.0: 6 notes over 2.25s; 데드존 개수는 안 더하고 막힌 면적 비율만큼 곱함
    beat = 20 * 0.025 + 6 / 100 * 0.4 + (6 / 2.25) / 3 * 1.2
    from enso_tool.stars import safe_area
    sa = safe_area(c.tail, max(c.all_times) / 1000)
    assert 0 < sa < 1
    assert abs(c.overall_difficulty() - beat * (2 - sa)) < 1e-9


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
    base = lv.diffs["insane"]
    # 노트 수가 다르면 별이 달라진다: easy < normal < hard < insane
    for n, keep in (("easy", 2), ("hard", 5), ("normal", 3)):
        c = base.copy()
        c.shapes = [s for s in c.shapes][:keep]
        lv.diffs[n] = c
    stars = {n: lv.stars(n) for n in lv.diffs}
    want = sorted(lv.diffs, key=lambda n: (round(stars[n], 6), n))
    # 0.7.0: 게임이 별 낮은 순으로 정렬 → 파일 이름 앞 _ 없이 그대로
    assert lv.game_order() == want
    assert lv.file_stems() == {n: n for n in lv.diffs}
    lv.colors = ["#111111", "#222222", "#333333"]
    lv.extra_meta["end_song_position"] = "90000"
    data = lv.to_ensz()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        stems = sorted(n.split("/")[-1][:-5] for n in z.namelist() if n.endswith(".enso"))
        txt = z.read([n for n in z.namelist() if n.endswith("insane.enso")][0]).decode()
    assert stems == sorted(lv.diffs)
    assert 'color_scheme = ["#111111", "#222222", "#333333"]' in txt and "end_song_position = 90000" in txt
    back = Level.from_ensz(data)
    assert back.game_order() == want and back.colors == lv.colors
    assert back.extra_meta["end_song_position"] == "90000"
    # 곡 끝 위치를 지우면 파일에서도 빠진다
    back.extra_meta.pop("end_song_position")
    assert "end_song_position" not in back.chart_text("easy")
    # 같은 별이면 파일 이름 순
    lv2 = make_level()
    lv2.diffs = {"b": base.copy(), "a": base.copy()}
    assert lv2.game_order() == ["a", "b"]


def test_first_file_is_main_media_diff():
    from enso_tool.level import MediaFile
    lv = make_level()
    c = lv.diffs["insane"]
    lv.diffs = {"insane": c, "hard": c.copy()}
    lv.diffs["easy_0.8x"] = c.copy()
    lv.diff_media["easy_0.8x"] = {"song": MediaFile("s08.mp3", b"x"), "video": None, "meta": {}}
    # 이름 순 첫 파일(easy_0.8x)이 배속 음원을 쓰므로, 기본 난이도(hard)를 맨 앞으로
    stems = lv.file_stems()
    assert min(stems.values()) == stems["hard"] and stems["hard"].startswith("_")
    assert stems["easy_0.8x"] == "easy_0.8x" and stems["insane"] == "insane"


def test_godot_capitalize_and_overall_format():
    from enso_tool.chart import format_overall, godot_capitalize
    assert godot_capitalize("sj's_insane") == "Sj's Insane"
    assert godot_capitalize("__hard_1.2x") == "Hard 1.2x"
    assert godot_capitalize("hard2") == "Hard 2"
    assert godot_capitalize("easy") == "Easy"
    assert format_overall(3.456) == "3.46" and format_overall(3.4) == "3.4" and format_overall(3.0) == "3"


def test_small_sliders_head_end_or_head_only():
    """사용자 규칙: 마우스를 가만히 둬도 되는 작은 슬라이더 (길이 ≤ 노트 원 반지름).
    왕복이 있으면 앞+끝만, 한 번이면 앞만. 보통 슬라이더는 그대로."""
    from enso_tool.osu import OPTIONS, parse_osu
    text = """osu file format v14

[General]
Mode: 0

[Difficulty]
CircleSize:4.8
SliderMultiplier:2.3
SliderTickRate:1

[TimingPoints]
0,431.654676258993,4,2,0,100,1,0

[HitObjects]
192,96,5519,2,0,L|206:89,7,17.25
100,100,7000,2,0,L|130:100,1,30
100,100,8000,2,0,L|300:100,2,230
"""
    m = parse_osu(text)
    assert abs(m.circle_radius() - (54.4 - 4.48 * 4.8)) < 1e-9
    buzz, single, normal = m.hit_objects
    span = 17.25 / (2.3 * 100) * 431.654676258993
    assert m.slider_times(buzz) == [5519, 5519 + 7 * span]          # 7번 왕복 → 앞+끝
    assert m.slider_times(single) == [7000]                          # 작은 한 번 → 앞만
    assert len(m.slider_times(normal)) == 3                          # 보통 슬라이더 그대로 (앞·왕복점·끝)
    circles, sliders, _ = m.std_objects()
    assert 7000 in circles and [5519, round(5519 + 7 * span)] in sliders
    old = OPTIONS["small_slider"]
    try:
        OPTIONS["small_slider"] = 0                                  # 끄면 예전처럼
        assert len(m.slider_times(buzz)) == 8 and len(m.slider_times(single)) == 2
    finally:
        OPTIONS["small_slider"] = old
