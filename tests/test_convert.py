from enso_tool import convert
from enso_tool.chart import EnsoChart
from enso_tool.convert import ConvertOptions
from enso_tool.osu import parse_osu

STD = """osu file format v14

[General]
Mode: {mode}

[Difficulty]
SliderMultiplier:1
SliderTickRate:1

[TimingPoints]
0,500,4,2,0,100,1,0

[HitObjects]
256,192,1000,1,0,0:0:0:0:
256,192,1005,1,0,0:0:0:0:
100,100,2000,2,0,L|200:100,2,100
256,192,4000,12,0,5000,0:0:0:0:
"""

MANIA = """osu file format v14

[General]
Mode: 3

[Difficulty]
CircleSize:4

[HitObjects]
64,192,1000,1,0,0:0:0:0:
192,192,1000,1,0,0:0:0:0:
192,192,1500,1,0,0:0:0:0:
320,192,2000,128,0,2600:0:0:0:0:
448,192,3000,1,0,0:0:0:0:
"""


def test_standard_slider_modes():
    m = parse_osu(STD.format(mode=0))
    r = convert.convert(m, ConvertOptions())
    assert r.notes == [1000, 2000] and r.merged == 1 and r.longs == []
    assert r.flickers == [(4000, 2, 1000)]
    r = convert.convert(m, ConvertOptions(slider=convert.POINTS))
    assert r.notes == [1000, 2000, 2500, 3000]
    r = convert.convert(m, ConvertOptions(slider=convert.LONG))
    assert r.notes == [1000] and r.longs == [[2000, 2500, 3000]]


def test_spinner_choices():
    m = parse_osu(STD.format(mode=0))
    assert convert.convert(m, ConvertOptions(spinner=convert.NOTE)).notes == [1000, 2000, 4000]
    r = convert.convert(m, ConvertOptions(spinner=convert.SKIP))
    assert r.notes == [1000, 2000] and r.flickers == []


def test_taiko_and_catch_use_same_rules():
    for mode in (1, 2):
        m = parse_osu(STD.format(mode=mode))
        r = convert.convert(m, ConvertOptions(slider=convert.LONG))
        assert r.notes == [1000] and r.longs == [[2000, 2500, 3000]] and len(r.flickers) == 1


def test_mania_columns_and_holds():
    m = parse_osu(MANIA)
    r = convert.convert(m, ConvertOptions())
    assert r.notes == [1000, 1500, 2000, 3000] and r.merged == 1     # chord at 1000 -> one note
    r = convert.convert(m, ConvertOptions(columns=[0]))
    assert r.notes == [1000]
    r = convert.convert(m, ConvertOptions(columns=[1, 2], hold=convert.POINTS))
    assert r.notes == [1000, 1500, 2000, 2600]
    r = convert.convert(m, ConvertOptions(hold=convert.LONG))
    assert r.notes == [1000, 1500, 3000] and r.longs == [[2000, 2600]]


def test_merge_ms_and_apply_writes_long_notes():
    m = parse_osu(STD.format(mode=0))
    r = convert.convert(m, ConvertOptions(merge_ms=0))
    assert r.notes == [1000, 1005, 2000]
    r = convert.convert(m, ConvertOptions(slider=convert.LONG))
    c = convert.apply(EnsoChart(), r)
    text = c.to_text()
    assert "[[hline]]\nspam = 3\n@ 2000 0 0.5\n@ 2500 1 0.5\n@ 3000 0 0.5\n! 1 0.5" in text
    assert c.solo_count == 1
    again = EnsoChart.parse(text)
    assert sorted(again.all_times) == [1000, 2000, 2500, 3000]
    assert len(again.flickers()) == 1


def test_long_note_with_notes_inside_becomes_separate_notes():
    text = MANIA.replace("448,192,3000,1,0,0:0:0:0:", "448,192,2300,1,0,0:0:0:0:")
    r = convert.convert(parse_osu(text), ConvertOptions(hold=convert.LONG))
    assert r.longs == [] and r.split == 1
    assert r.notes == [1000, 1500, 2000, 2300, 2600]
