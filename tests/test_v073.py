import random

from enso_tool import automap as A
from enso_tool.chart import EnsoChart
from enso_tool.level import Level
from enso_tool.osu import parse_osu
from tests.test_automap import _chart

STD = """osu file format v14

[General]
AudioFilename: a.mp3
Mode: 0

[Metadata]
Title:T
Artist:A
Version:Hard

[Difficulty]
SliderMultiplier:1
SliderTickRate:1

[TimingPoints]
0,500,4,2,0,100,1,0

[HitObjects]
256,192,1000,1,0,0:0:0:0:
256,192,2000,12,0,5000,0:0:0:0:
256,192,6000,1,0,0:0:0:0:
256,192,8000,8,0,8600,0:0:0:0:
"""


def test_spinner_becomes_flicker():
    m = parse_osu(STD)
    assert m.spinners() == [(2000, 5000), (8000, 8600)]
    lv = Level.from_osu([(m, "hard")], {"a.mp3": b"x"}, mapper="me", flicks_per_sec=2)
    c = lv.diffs["hard"]
    assert c.all_times == [1000, 6000]                       # 스피너는 노트가 아님
    assert c.flickers() == [(2000, "1", 6, 3000), (8000, "2", 1, 600)]
    again = EnsoChart.parse(c.to_text())
    assert again.flickers() == c.flickers()
    assert "{flickers}" in c.to_text()


def test_add_flickers_keeps_existing_and_skips_near():
    c = EnsoChart.parse("[metadata]\nbpm = 120\n\n[notes]\n[[solo_1]]\n@ 100\n\n"
                        "{deadzone_spawn}\n#1200 1 0.1,0.1,0.2,0.2\n\n{flickers}\n#song_ms id flicks,dur\n#5000 3 4,2000\n")
    n = c.add_flickers([(5050, 9, 100), (9000, 2, 800)])
    assert n == 1
    assert c.flickers() == [(5000, "3", 4, 2000), (9000, "4", 2, 800)]
    assert "#1200 1 0.1,0.1,0.2,0.2" in c.tail


def test_insert_adds_spinner_flickers():
    from enso_tool import insert
    lv = Level.from_audio(__import__("enso_tool.level", fromlist=["x"]).MediaFile("a.mp3", b"x"), title="T", mapper="me")
    name = next(iter(lv.diffs))
    m = parse_osu(STD)
    insert.apply(lv, [insert.Row(m, name, name, False)], 50, None, 2)
    assert [f[0] for f in lv.diffs[name].flickers()] == [2000, 8000]
    insert.apply(lv, [insert.Row(m, name, name, False)], 50, None, 2)     # 두 번 넣어도 안 겹침
    assert len(lv.diffs[name].flickers()) == 2


def _stream_chart():
    times = [0, 500, 1000, 1500] + [2000 + 100 * k for k in range(14)] + [4000 + 500 * k for k in range(6)]
    return _chart(times), times


def test_stream_strict_levels():
    ch, times = _stream_chart()
    easy = A.auto_map(ch, A.candidates(), 120, 0, A.Options(seed=1, stream_strict=0.0))
    assert any(g.long_sid is not None and len(g.times) == 14 for g in easy)
    mid = A.auto_map(ch, A.candidates(), 120, 0, A.Options(seed=1, stream_strict=0.6))   # 7/0.4 = 17.5개 이상만
    hard = A.auto_map(ch, A.candidates(), 120, 0, A.Options(seed=1, stream_strict=1.0))
    for groups in (mid, hard):
        assert not any(g.long for g in groups)
        strict = [g for g in groups if g.strict_sid is not None]
        assert sum(len(g.times) for g in strict) == 14
        assert all(2 <= len(g.times) <= 6 for g in strict)
        assert all(g.cand is not None and g.cand.kind != "long" for g in strict)
        assert all("빡센 연타 14개" in g.reason for g in strict)
        new = A.apply(ch, groups)
        assert sorted(new.all_times) == times and new.solo_count == 0


def test_strict_section_toggle_to_long_and_back():
    ch, _ = _stream_chart()
    cands = A.candidates()
    opt = A.Options(seed=1, stream_strict=1.0)
    groups = A.auto_map(ch, cands, 120, 0, opt)
    gi = next(i for i, g in enumerate(groups) if g.strict_sid is not None)
    lg = A.toggle_stream_long(ch, groups, gi, cands, 120, 0, opt)
    assert sum(1 for g in lg if g.long_sid is not None and len(g.times) == 14) == 1
    back = A.toggle_stream_long(ch, lg, next(i for i, g in enumerate(lg) if g.long_sid is not None), cands, 120, 0, opt)
    assert not any(g.long for g in back) and any(g.strict_sid is not None for g in back)


def test_strict_sizes_never_leave_one():
    rng = random.Random(4)
    for n in range(2, 60):
        for _ in range(20):
            sz = A.strict_sizes(n, rng)
            assert sum(sz) == n and all(2 <= k <= 6 for k in sz)


def test_stream_sections_summary():
    times = [0, 500] + [1000 + 100 * k for k in range(8)] + [3000, 3500] + [4000 + 100 * k for k in range(20)] + [7000]
    ch = _chart(times)
    secs = A.stream_sections(ch, A.candidates(), 120, 0, A.Options(seed=1, stream_strict=1.0))
    assert [(x.notes, x.ms) for x in secs] == [(8, 700), (20, 1900)]
    st = A.stream_summary(secs, 0.0)
    assert st["all"] == {"sections": 2, "notes": 28, "ms": 2600}
    assert st["long"]["sections"] == 2 and st["split"]["sections"] == 0
    st = A.stream_summary(secs, 0.5)          # 14개 이상만 롱노트
    assert (st["long"]["notes"], st["split"]["notes"], st["split"]["ms"]) == (20, 8, 700)
    st = A.stream_summary(secs, 1.0)
    assert st["long"]["sections"] == 0 and st["split"]["notes"] == 28
