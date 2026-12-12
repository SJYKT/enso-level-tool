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


def test_stream_gap_levels():
    ch, times = _stream_chart()
    easy = A.auto_map(ch, A.candidates(), 120, 0, A.Options(seed=1))
    assert any(g.long_sid is not None and len(g.times) == 14 for g in easy)
    ok = A.auto_map(ch, A.candidates(), 120, 0, A.Options(seed=1, stream_gap=100))    # 100ms 이하 = 연타
    assert any(g.long_sid is not None and len(g.times) == 14 for g in ok)
    hard = A.auto_map(ch, A.candidates(), 120, 0, A.Options(seed=1, stream_gap=60))   # 100ms 는 판정 밖
    assert not any(g.long for g in hard)
    strict = [g for g in hard if g.strict_sid is not None]
    assert sum(len(g.times) for g in strict) == 14
    assert all(2 <= len(g.times) <= 6 for g in strict)
    assert all(g.cand is not None and g.cand.kind != "long" for g in strict)
    assert all("연타 판정 밖 14개" in g.reason for g in strict)
    new = A.apply(ch, hard)
    assert sorted(new.all_times) == times and new.solo_count == 0
    # 쉬우면 500ms 간격 6개(7개 미만)는 그대로, 500ms 7개 이상이면 연타
    t2 = [0] + [1000 + 300 * k for k in range(8)] + [5000]
    g2 = A.auto_map(_chart(t2), A.candidates(), 120, 0, A.Options(seed=1, stream_gap=300))
    assert any(g.long_sid is not None and len(g.times) == 8 for g in g2)


def test_strict_section_toggle_to_long_and_back():
    ch, _ = _stream_chart()
    cands = A.candidates()
    opt = A.Options(seed=1, stream_gap=60)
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
    times = [0, 500] + [1000 + 100 * k for k in range(8)] + [3000, 3500] + [4000 + 60 * k for k in range(20)] + [7000]
    ch = _chart(times)
    secs = A.stream_sections(ch, A.candidates(), 120, 0, A.Options(seed=1))
    assert [(x.notes, x.ms, x.gap) for x in secs] == [(8, 700, 100), (20, 1140, 60)]
    st = A.stream_summary(secs, None)
    assert st["long"] == {"sections": 2, "notes": 28, "ms": 1840} and st["split"]["sections"] == 0
    st = A.stream_summary(secs, 80)          # 80ms 이하만 연타
    assert (st["long"]["notes"], st["split"]["notes"], st["split"]["ms"]) == (20, 8, 700)
    st = A.stream_summary(secs, 20)
    assert st["long"]["sections"] == 0 and st["split"]["notes"] == 28


def test_no_mixed_gap_shapes():
    # 273 68 205 68 204 273 (보사노바 맵): 68ms 둘 + 204ms 를 한 도형으로 묶지 않는다
    times = [0, 273, 546, 819, 1092, 1160, 1365, 1433, 1637, 1910, 2183, 2456, 2729, 3002, 3275, 3548]
    groups = A.auto_map(_chart(times), A.candidates(), 110, 0, A.Options(seed=1))
    for g in groups:
        gaps = [b - a for a, b in zip(g.times, g.times[1:])]
        assert not gaps or max(gaps) <= min(gaps) * A.SAME_GAP, g.times
    lone = next(g for g in groups if g.times == [1637])
    assert "같은 간격 짝" in lone.reason


def test_line_gap_forbids_single_lines():
    times = [0] + [1000 + 250 * k for k in range(9)] + [5000]
    ch = _chart(times)
    free = A.auto_map(ch, A.candidates(), 120, 0, A.Options(seed=1, line_gap=0, stream_gap=100))
    no = A.auto_map(ch, A.candidates(), 120, 0, A.Options(seed=1, line_gap=300, stream_gap=100))
    inside = set(times[1:10])
    assert all(len(g.times) >= 2 for g in no if set(g.times) <= inside)
    assert any(g.yellow for g in no)
    info = A.line_info(ch, A.Options(line_gap=300))
    assert info["notes"] == 9 and info["total"] == 11
    assert A.beat_text(125, 120) == "1/4박" and A.beat_text(375, 120) == "3/4박"


def test_tri_keys_pool():
    times = [0, 1000, 1100, 1200, 2200, 3200]
    opt = A.Options(seed=1, tri_keys=("b:U",))
    groups = A.auto_map(_chart(times), A.candidates(), 120, 0, opt)
    g = next(g for g in groups if g.times == [1000, 1100, 1200])
    assert g.cand.key == "b:U"


def test_narrowest_first_then_leftovers():
    # -000-000-000-00-00-00-0-0-000- : 좁은 간격부터 묶고, 남은 같은 간격끼리 묶고, 짝 없으면 선 한 노트
    u = 150
    t = [0]
    for g in [3, 3, 3, 2, 2, 2, 1, 1, 3]:
        t.append(t[-1] + g * u)
    assert A.gap_pieces(t, 10 ** 9) == [(0, 2), (3, 5), (6, 8), (9, 9)]
    pad = [-4000 + 500 * k for k in range(8)]
    ts = pad + t + [t[-1] + 500 * k for k in range(1, 9)]
    for seed in range(3):
        groups = A.auto_map(_chart(ts), A.candidates(), 100, 0, A.Options(seed=seed))
        got = [g.times for g in groups if 0 <= g.times[0] <= t[-1]]
        assert got[:3] == [t[0:3], t[3:6], t[6:9]], got
        for g in groups:
            gaps = [b - a for a, b in zip(g.times, g.times[1:])]
            assert not gaps or max(gaps) <= min(gaps) * A.SAME_GAP


def test_long_slow_slider_split_into_shapes():
    # 비기너처럼 긴 슬라이더(170ms 틱 17개)만 있는 맵: 연타 판정보다 느리면 롱노트 대신 2~5노트 도형
    long_ts = [1000 + 170 * k for k in range(17)]
    from enso_tool.chart import Point, Shape
    ch = _chart([])
    ch.shapes = [Shape(name="hline_1", closed=False, spam=16,
                       points=[Point(float(k % 2), 0.5, t) for k, t in enumerate(long_ts)])]
    on = A.auto_map(ch, A.candidates(), 140, 0, A.Options(seed=1, relong=True))
    assert not any(g.long for g in on)
    assert sorted(t for g in on for t in g.times) == long_ts
    assert all(2 <= len(g.times) <= 5 for g in on)
    off = A.auto_map(ch, A.candidates(), 140, 0, A.Options(seed=1, relong=True, split_long=False))
    assert any(g.long and len(g.times) == 17 for g in off)
    fast = A.auto_map(ch, A.candidates(), 140, 0, A.Options(seed=1, relong=True, stream_gap=200))
    assert any(g.long and len(g.times) == 17 for g in fast)     # 연타 판정 안이면 롱노트 그대로


def test_slow_sliders_become_shapes():
    # 쉬운 맵: 한 박(435ms) 슬라이더 + 서클 → 롱노트 대신 일반 노트처럼 2~4노트 도형 (Bad Apple easy)
    from enso_tool.chart import Point, Shape
    ch = _chart([1000, 3175])
    ch.shapes += [Shape(name=f"vline_{k}", closed=False, spam=len(ts) - 1,
                        points=[Point(0.5, float(i % 2), t) for i, t in enumerate(ts)])
                  for k, ts in enumerate([[1435, 1870, 2305, 2740], [3610, 4045, 4480]])]
    keep = A.auto_map(ch, A.candidates(), 138, 0, A.Options(seed=1, relong=True))
    assert sum(g.long for g in keep) == 2
    on = A.auto_map(ch, A.candidates(), 138, 0, A.Options(seed=1, relong=True, long_gap=300))
    assert not any(g.long for g in on)
    assert all(2 <= len(g.times) <= 4 for g in on)
    assert A.long_info(ch, 300) == {"sliders": 2, "notes": 7, "slow": 2, "slow_notes": 7}
    assert A.long_info(ch, 500)["slow"] == 0
