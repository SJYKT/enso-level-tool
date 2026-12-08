from enso_tool import automap as A
from enso_tool.chart import EnsoChart, solo_shapes


def _chart(times):
    c = EnsoChart()
    c.meta = [["bpm", "120"], ["beat0", "0"]]
    c.shapes = solo_shapes(times)
    return c


def test_candidates_note_counts():
    cs = A.candidates(None, variants=False)
    by = {c.label.split()[-1]: c for c in cs}
    assert by["Square"].notes == 4 and by["Square"].closed
    assert by["Triangle"].notes == 3 and by["L"].notes == 2 and by["HLine"].notes == 1
    assert len(A.candidates(None, variants=True)) > len(cs)


def test_auto_map_fills_all_and_is_valid():
    times = []
    t = 0
    for bar in range(16):
        for d in (500, 250, 250, 500, 125, 125, 250):
            times.append(t)
            t += d
    ch = _chart(times)
    cands = A.candidates(None, True)
    groups = A.auto_map(ch, cands, 120, 0, A.Options(seed=3))
    assert sum(len(g.times) for g in groups) == len(times)
    assert all(g.cand and g.cand.notes == len(g.times) for g in groups)
    new = A.apply(ch, groups)
    assert new.solo_count == 0
    again = EnsoChart.parse(new.to_text())
    assert sorted(again.all_times) == sorted(times)
    # 같은 도형이 3번 연속 나오지 않는다 (반복 적게 기본값)
    labels = [g.cand.key for g in groups]
    assert not any(labels[i] == labels[i + 1] == labels[i + 2] for i in range(len(labels) - 2))


def test_existing_shapes_are_kept_and_locked_reroll():
    ch = EnsoChart.parse("""[metadata]
bpm = 120
beat0 = 0

[notes]
[[l]]
@ 1000 0 0
@ 1500 0 1
! 1 1

[[solo_1]]
@ 0

[[solo_2]]
@ 500

[[solo_3]]
@ 2000

[[solo_4]]
@ 2250

[[solo_5]]
@ 2500

""")
    cands = A.candidates(None, True)
    groups = A.auto_map(ch, cands, 120, 0, A.Options(seed=1))
    fixed = [g for g in groups if g.fixed]
    assert len(fixed) == 1 and fixed[0].times == [1000, 1500]
    free = [g for g in groups if not g.fixed]
    free[0].locked = True
    keep = free[0].cand
    for s in range(5):
        A.reroll(groups, cands, 120, A.Options(seed=10 + s))
        assert free[0].cand is keep
    new = A.apply(ch, groups)
    assert [s.name for s in new.shapes if s.times == [1000, 1500]] == ["l"]
    assert new.solo_count == 0
