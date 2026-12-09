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


def test_fast_stream_becomes_hline_with_buildup_and_winddown():
    # 120bpm: 박 500ms. 반박 노트 몇 개 → 1/4박(125ms) 8연타 → 반박 노트 몇 개
    times = [0, 500, 1000, 1250, 1500, 1750]
    t = 2000
    for _ in range(8):
        times.append(t)
        t += 110
    t = times[-1] + 250
    for _ in range(6):
        times.append(t)
        t += 250
    ch = _chart(times)
    groups = A.auto_map(ch, A.candidates(), 120, 0, A.Options(level=0.5, seed=2))
    by_t = {g.times[0]: g for g in groups if len(g.times) == 1}
    stream = times[6:14]
    assert all(by_t[x].stream == A.TAG_STREAM and by_t[x].cand.family == "HLine" for x in stream)
    assert [by_t[x].stream for x in times[3:6]] == [A.TAG_BUILD] * 3
    assert [by_t[x].stream for x in times[14:16]] == [A.TAG_WIND] * 2
    # 다시 뽑아도 ㅡ 연타는 그대로
    A.reroll(groups, A.candidates(), 120, A.Options(seed=9))
    assert all(by_t[x].cand.family == "HLine" for x in times[3:16])
    new = A.apply(ch, groups)
    assert new.solo_count == 0 and sorted(new.all_times) == times


def test_no_stream_option_and_min_inner_gap():
    times = [0, 90, 180, 270, 360, 1000, 1500, 2000]
    ch = _chart(times)
    groups = A.auto_map(ch, A.candidates(), 120, 0, A.Options(seed=1, streams=False))
    assert not any(g.stream for g in groups)
    opt = A.Options()
    for g in groups:
        assert all(b - a >= opt.min_inner for a, b in zip(g.times, g.times[1:]))


def test_style_learn_and_default_profile():
    from enso_tool import style
    assert style.get(None) is style.DEFAULT and style.get({"x": 1}) is style.DEFAULT
    times = list(range(0, 16000, 250))
    ch = _chart(times)
    groups = A.auto_map(ch, A.candidates(), 120, 0, A.Options(seed=4))
    made = A.apply(ch, groups)
    prof = style.learn([made], name="t")
    assert prof["name"] == "t" and prof["shapes"] == len(groups)
    assert abs(sum(prof["size"].values()) - 1) < 0.05
    assert len(prof["brk"]) == style.BUCKETS
    # 배운 프로필로도 돌아간다
    A.auto_map(ch, A.candidates(), 120, 0, A.Options(seed=4, profile=prof))


def test_family_mix_follows_reference():
    # 반박 간격 긴 구간: 1노트 도형이 ㅡ 하나로만 나오지 않는다
    times = list(range(0, 60000, 500))
    groups = A.auto_map(_chart(times), A.candidates(), 120, 0, A.Options(seed=5, streams=False))
    fams = {g.cand.family for g in groups}
    assert len(fams) >= 4
