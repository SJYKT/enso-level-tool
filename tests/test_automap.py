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
    groups = A.auto_map(ch, A.candidates(), 120, 0, A.Options(level=0.5, seed=2, slow_build_shapes=False, streams_long=False))
    by_t = {g.times[0]: g for g in groups if len(g.times) == 1}
    stream = times[6:14]
    assert all(by_t[x].stream == A.TAG_STREAM and by_t[x].cand.family == "HLine" for x in stream)
    assert [by_t[x].stream for x in times[3:6]] == [A.TAG_BUILD] * 3
    assert [by_t[x].stream for x in times[14:16]] == [A.TAG_WIND] * 2
    # 다시 뽑아도 ㅡ 연타는 그대로
    A.reroll(groups, A.candidates(), 120, A.Options(seed=9, slow_build_shapes=False, streams_long=False))
    assert all(by_t[x].cand.family == "HLine" for x in times[3:16])
    new = A.apply(ch, groups)
    assert new.solo_count == 0 and sorted(new.all_times) == times
    # 기본: 연타보다 느린 빌드업(250ms 3개)·마무리(2개)는 같은 노트 수 도형 하나씩
    groups = A.auto_map(ch, A.candidates(), 120, 0, A.Options(level=0.5, seed=2, streams_long=False))
    gs = {tuple(g.times): g for g in groups}
    assert gs[tuple(times[3:6])].cand.notes == 3 and not gs[tuple(times[3:6])].stream
    assert gs[tuple(times[14:16])].cand.notes == 2 and "마무리" in gs[tuple(times[14:16])].reason
    assert sum(1 for g in groups if g.stream == A.TAG_STREAM) == 8


def test_no_stream_option_and_clusters():
    # 빠른 5개 → (ㅡ 연타 아님) 모인 5개 = 5노트 도형 하나
    times = [0, 90, 180, 270, 360, 1000, 1500, 2000]
    ch = _chart(times)
    groups = A.auto_map(ch, A.candidates(), 120, 0, A.Options(seed=1, streams=False))
    assert not any(g.stream for g in groups)
    assert groups[0].times == times[:5] and groups[0].cand.family in ("Star5", "ZigZag5")
    opt = A.Options()
    for g in groups[1:]:
        assert all(b - a >= opt.min_inner for a, b in zip(g.times, g.times[1:]))


def test_user_ds_pattern_4_1_1_3_1():
    times = [2460, 2630, 2807, 3010, 3509, 3860, 4211, 4298, 4386, 4561]
    ch = _chart(times)
    ch.meta = [["bpm", "171"], ["beat0", "0"]]
    for seed in range(12):
        groups = A.auto_map(ch, A.candidates(), 171, 0, A.Options(seed=seed))
        sizes = [len(g.times) for g in groups]
        assert sizes in ([4, 1, 1, 3, 1], [2, 2, 1, 1, 3, 1])
        tri = [g for g in groups if len(g.times) == 3][0]
        assert tri.cand.family in ("Triangle", "TriInv", "ZigZag", "S")


def test_stream_section_toggle_keeps_others():
    times = [0, 500, 1000, 1250, 1500, 1750] + [2000 + 110 * k for k in range(8)] + [3020 + 250 * k for k in range(6)]
    times += [6000 + 500 * k for k in range(8)]
    ch = _chart(times)
    cands = A.candidates()
    opt = A.Options(seed=3, streams_long=False)
    groups = A.auto_map(ch, cands, 120, 0, opt)
    gi = next(i for i, g in enumerate(groups) if g.stream == A.TAG_STREAM)
    before = {tuple(g.times): g.cand.key for g in groups if not g.stream}
    off = A.toggle_stream(ch, groups, gi, cands, 120, 0, opt)
    assert not any(g.stream for g in off)
    # 묶음이 그대로인 곳은 도형도 그대로
    same = [g for g in off if tuple(g.times) in before and g.was_sid is None]
    assert same and all(g.cand.key == before[tuple(g.times)] for g in same)
    gi2 = next(i for i, g in enumerate(off) if g.was_sid is not None)
    on = A.toggle_stream(ch, off, gi2, cands, 120, 0, opt)
    assert sum(1 for g in on if g.stream == A.TAG_STREAM) == 8
    assert sorted(t for g in on for t in g.times) == times


def test_long_notes_from_standard_sliders():
    from enso_tool.osu import parse_osu
    from enso_tool.level import Level
    text = """osu file format v14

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
100,100,2000,2,0,L|200:100,1,200
100,100,4000,2,0,L|200:100,2,100
"""
    m = parse_osu(text)
    circles, sliders, _ = m.std_objects()
    assert circles == [1000]
    assert sliders == [[2000, 2500, 3000], [4000, 4500, 5000]]
    lv = Level.from_osu([(m, "hard")], {"a.mp3": b"x"}, mapper="me", long_notes=True)
    c = lv.diffs["hard"]
    longs = [s for s in c.shapes if s.spam]
    assert [s.spam for s in longs] == [3, 3]
    assert [(p.x, p.y) for p in longs[0].points] == [(0, 0.5), (1, 0.5), (0, 0.5), (1, 0.5)]
    groups = A.auto_map(c, A.candidates(), 120, 0, A.Options(seed=2, relong=True))
    new = A.apply(c, groups)
    assert new.solo_count == 0 and sorted(new.all_times) == sorted(c.all_times)
    assert all(s.spam == 3 and s.name.split("_")[0] in ("hline", "vline", "diag", "diaginv")
               for s in new.shapes if len(s.times) == 3)
    again = EnsoChart.parse(new.to_text())
    assert sorted(again.all_times) == sorted(c.all_times)


def test_intro_text():
    from enso_tool.level import Level
    from enso_tool.intro import make_intro
    lv = Level(name="Yoidore Shirazu", source="Kanaria", mapper="SangJun")
    lv.bpm = 115
    c = _chart(list(range(0, 10000, 250)))
    lv.diffs["insane"] = c
    lv.diffs["easy_one"] = _chart(list(range(0, 10000, 1000)))
    txt = make_intro(lv, "@me", length_ms=135000)
    lines = txt.splitlines()
    assert lines[0] == "**Map Name**: Yoidore Shirazu - Kanaria"
    assert lines[1] == "**Mapped By**: @me" and lines[2] == "**BPM**: 115" and lines[3] == "**Length**: 02:15"
    # 게임 목록 순서(별 낮은 순), 게임에 보이는 이름, 소수 둘째 자리
    assert lines[5].startswith("- **Easy One**: **") and lines[6].startswith("- **Insane**: **")
    from enso_tool.chart import format_overall
    assert lines[6] == f"- **Insane**: **{format_overall(c.overall_difficulty())}★**"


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


def _std(objs: str):
    from enso_tool.osu import parse_osu
    from enso_tool.level import Level
    text = """osu file format v14

[General]
AudioFilename: a.mp3
Mode: 0

[Metadata]
Title:T
Artist:A
Version:Hard

[Difficulty]
CircleSize:7
SliderMultiplier:1
SliderTickRate:1

[TimingPoints]
0,500,4,2,0,100,1,0

[HitObjects]
""" + objs
    m = parse_osu(text)
    lv = Level.from_osu([(m, "hard")], {"a.mp3": b"x"}, mapper="me", long_notes=True)
    return lv.diffs["hard"]


# 모인 3개 (125ms 간격) 들로 난이도의 모인 간격을 만든다
_BASE = "".join(f"256,192,{t},1,0,0:0:0:0:\n" for t0 in (0, 1000, 2000) for t in (t0, t0 + 125, t0 + 250))


def test_cluster_gap_per_difficulty():
    times = [0, 125, 250, 1000, 1125, 1250, 2000, 2125, 2250, 3000, 3500, 4000]
    assert A.cluster_gap(times, A.Options(), 120) == 125


def test_slider_end_cut_into_cluster():
    # 4칸 슬라이더 (6000~7500) 끝 + 125ms 뒤 노트 2개 → 슬라이더는 3칸 롱노트, 끝+2개 = 모인 3개
    c = _std(_BASE + "100,100,6000,2,0,L|200:100,1,300\n256,192,7625,1,0,0:0:0:0:\n256,192,7750,1,0,0:0:0:0:\n")
    groups = A.auto_map(c, A.candidates(), 120, 0, A.Options(seed=1, relong=True, gap_rules=False))
    longs = [g for g in groups if g.long]
    assert [g.times for g in longs] == [[6000, 6500, 7000]]
    tri = next(g for g in groups if 7500 in g.times)
    assert tri.times == [7500, 7625, 7750] and tri.cand.family in ("Triangle", "TriInv", "ZigZag", "U", "UInv")
    new = A.apply(c, groups)
    assert new.solo_count == 0 and sorted(new.all_times) == sorted(c.all_times)
    assert [s.spam for s in new.shapes if s.spam] == [3]


def test_slider_both_ends_cut_middle_single_line():
    # 3칸 슬라이더 앞뒤가 모두 모인 간격 → 앞뒤는 모인 노트, 가운데 1칸은 ㅡ/ㅣ/대각선 한 노트
    c = _std(_BASE + "256,192,5875,1,0,0:0:0:0:\n100,100,6000,2,0,L|200:100,1,200\n256,192,7125,1,0,0:0:0:0:\n")
    groups = A.auto_map(c, A.candidates(), 120, 0, A.Options(seed=1, relong=True))
    assert not any(g.long for g in groups)
    mid = next(g for g in groups if 6500 in g.times)
    assert mid.times == [6500] and mid.cand.family in ("HLine", "VLine", "Diag", "DiagInv")
    assert next(g for g in groups if 6000 in g.times).times == [5875, 6000]
    assert next(g for g in groups if 7000 in g.times).times == [7000, 7125]
    new = A.apply(c, groups)
    assert new.solo_count == 0 and sorted(new.all_times) == sorted(c.all_times)
    assert not any(s.spam for s in new.shapes)


def test_slider_at_cluster_gap_becomes_shape():
    # 짧은 슬라이더 (점 2개, 125ms) + 125ms 뒤 노트 → 모인 3개 도형, 롱노트 아님
    c = _std(_BASE + "100,100,6000,2,0,L|150:100,1,25\n256,192,6250,1,0,0:0:0:0:\n")
    assert [s.times for s in c.shapes if s.spam] == [[6000, 6125]]
    groups = A.auto_map(c, A.candidates(), 120, 0, A.Options(seed=1, relong=True))
    g = next(g for g in groups if 6000 in g.times)
    assert g.times == [6000, 6125, 6250] and not g.long
    off = A.auto_map(c, A.candidates(), 120, 0, A.Options(seed=1, relong=True, cluster_first=False))
    assert any(g.long and g.times == [6000, 6125] for g in off)


def test_cluster_not_taken_by_buildup_or_winddown():
    # 연타(81ms × 8) 바로 앞뒤의 모인 3개(81ms)는 ㅡ 빌드업·마무리가 아니라 3노트 도형 하나
    base = [t0 + d for t0 in (0, 1000, 2000) for d in (0, 81, 162)]
    pre = [4000, 4081, 4162]
    stream = [4324 + 81 * k for k in range(8)]
    post = [stream[-1] + 162 + d for d in (0, 81, 162)]
    times = base + pre + stream + post + [7000, 7500, 8000]
    ch = _chart(times)
    for seed in range(4):
        groups = A.auto_map(ch, A.candidates(), 185, 0, A.Options(seed=seed, streams_long=False))
        gs = {tuple(g.times): g for g in groups}
        for tri in (pre, post):
            g = gs[tuple(tri)]
            assert not g.stream and g.cand.notes == 3
        assert sum(1 for g in groups if g.stream == A.TAG_STREAM) == 8


def test_slider_shape_share_only_where_crowded():
    # 3칸 슬라이더 10개가 몰린 구간 + 멀리 떨어진 슬라이더 1개
    objs = "".join(f"100,100,{1000 + 1500 * k},2,0,L|200:100,1,200\n" for k in range(10))
    objs += "256,192,20000,1,0,0:0:0:0:\n256,192,21000,1,0,0:0:0:0:\n100,100,22000,2,0,L|200:100,1,200\n"
    objs += "".join(f"256,192,{24000 + 1000 * k},1,0,0:0:0:0:\n" for k in range(4))
    c = _std(objs)
    lone = (22000, 22500, 23000)
    g0 = A.auto_map(c, A.candidates(), 120, 0, A.Options(seed=1, relong=True, slider_shape=0))
    assert all(g.cand.kind == "long" for g in g0 if g.long)
    shaped = 0
    for seed in range(8):
        gs = A.auto_map(c, A.candidates(), 120, 0, A.Options(seed=seed, relong=True, slider_shape=1.0))
        lg = [g for g in gs if g.long or "슬라이더 많음" in g.why0]
        assert len(lg) == 11
        conv = [g for g in lg if g.cand.kind != "long"]
        shaped += len(conv)
        assert all(g.cand.notes == 3 and "슬라이더 많음" in g.reason for g in conv)
        assert next(g for g in lg if tuple(g.times) == lone).cand.kind == "long"
        new = A.apply(c, gs)
        assert sorted(new.all_times) == sorted(c.all_times) and new.solo_count == 0
        assert sum(1 for s in new.shapes if s.spam) == 11 - len(conv)
    assert 8 <= shaped <= 70


def test_slider_tick_end_and_next_head_make_three():
    # 슬라이더 A [6000, 틱 6500, 끝 6625] + 슬라이더 B [6750, 7250, 7750]: 틱·끝·다음 시작 = 모인 3개
    c = _std(_BASE + "100,100,6000,2,0,L|200:100,1,125\n100,100,6750,2,0,L|200:100,1,200\n")
    assert sorted(s.times for s in c.shapes if s.spam) == [[6000, 6500, 6625], [6750, 7250, 7750]]
    for seed in range(4):
        groups = A.auto_map(c, A.candidates(), 120, 0, A.Options(seed=seed, relong=True, gap_rules=False, slider_shape=0))
        gs = {tuple(g.times): g for g in groups}
        tri = gs[(6500, 6625, 6750)]
        assert tri.cand.notes == 3 and tri.cand.kind != "long"
        assert gs[(6000,)].cand.family in ("HLine", "VLine", "Diag", "DiagInv")
        assert gs[(7250, 7750)].long and gs[(7250, 7750)].cand.kind == "long"
        new = A.apply(c, groups)
        assert sorted(new.all_times) == sorted(c.all_times) and new.solo_count == 0


def test_stream_to_long_note_with_buildup():
    times = [0, 500, 1000, 1500, 1750] + [2000 + 110 * k for k in range(8)] + [3020 + 250 * k for k in range(4)]
    times += [6000 + 500 * k for k in range(8)]
    ch = _chart(times)
    cands = A.candidates()
    opt = A.Options(seed=3, streams_long=False)
    groups = A.auto_map(ch, cands, 120, 0, opt)
    sec = [g for g in groups if g.stream]
    gi = next(i for i, g in enumerate(groups) if g.stream == A.TAG_STREAM)
    keep = {tuple(g.times): g.cand.key for g in groups if not g.stream}
    lg = A.toggle_stream_long(ch, groups, gi, cands, 120, 0, opt)
    longs = [g for g in lg if g.long_sid is not None]
    assert len(longs) == 1 and longs[0].times == sorted(t for g in sec for t in g.times)
    assert longs[0].cand.kind == "long" and longs[0].cand.notes == len(longs[0].times)
    assert not any(g.stream for g in lg)
    same = [g for g in lg if tuple(g.times) in keep]
    assert same and all(g.cand.key == keep[tuple(g.times)] for g in same)
    A.reroll(lg, cands, 120, A.Options(seed=9, stream_long=opt.stream_long, streams_long=False))
    assert next(g for g in lg if g.long_sid is not None).cand.kind == "long"
    new = A.apply(ch, lg)
    assert sorted(new.all_times) == times and new.solo_count == 0
    assert [s.spam for s in new.shapes if s.spam] == [len(longs[0].times)]
    back = A.toggle_stream_long(ch, lg, lg.index(next(g for g in lg if g.long_sid is not None)), cands, 120, 0, opt)
    assert sum(1 for g in back if g.stream == A.TAG_STREAM) == 8
    allg = A.all_streams_long(ch, back, cands, 120, 0, opt, on=True)
    assert sum(1 for g in allg if g.long_sid is not None) == 1


def test_tri_only_cluster_pool():
    times = [t0 + d for t0 in range(0, 40000, 1000) for d in (0, 90, 180)]
    ch = _chart(times)
    groups = A.auto_map(ch, A.candidates(), 120, 0, A.Options(seed=1))
    fams = {g.cand.family for g in groups if len(g.times) == 3}
    assert fams <= {"Triangle", "TriInv", "ZigZag", "S"} and len(fams) >= 3
    assert any(p[0] == "S" for p in A.PRESETS)


def test_stream_split_where_gap_changes():
    # 110ms 8개 → 70ms 8개: 간격이 바뀌는 곳에서 연타 구간 둘. 끝에 140ms 하나 낀 것도 따로.
    a = [2000 + 110 * k for k in range(8)]
    b = [a[-1] + 70 * (k + 1) for k in range(8)]
    times = [0, 1000] + a + b + [b[-1] + 135, 4500, 5500, 6500]
    ch = _chart(times)
    opt = A.Options(seed=1, level=1.0, streams_long=False)
    groups = A.auto_map(ch, A.candidates(), 120, 0, opt)
    sids = {g.sid for g in groups if g.stream == A.TAG_STREAM}
    assert len(sids) == 2
    for sid in sids:
        ts = [t for g in groups if g.stream == A.TAG_STREAM and g.sid == sid for t in g.times]
        gaps = [y - x for x, y in zip(ts, ts[1:])]
        assert max(gaps) <= min(gaps) * A.SAME_GAP
    # 롱노트로 바꾸면 같은 간격 부분만
    gi = next(i for i, g in enumerate(groups) if g.stream == A.TAG_STREAM)
    lg = A.toggle_stream_long(ch, groups, gi, A.candidates(), 120, 0, opt)
    long = next(g for g in lg if g.long_sid is not None)
    gaps = [y - x for x, y in zip(long.times, long.times[1:])]
    assert max(gaps) <= min(gaps) * A.SAME_GAP
    new = A.apply(ch, lg)
    assert sorted(new.all_times) == times and new.solo_count == 0


def test_gap_pieces_boundary_joins_narrow_side():
    # 218 218 109 109 → 경계 노트는 좁은 쪽: ㄴ(2) + 세모(3)
    assert A.gap_pieces([0, 218, 436, 545, 654]) == [(0, 1), (2, 4)]
    assert A.gap_pieces([0, 218, 327, 545]) == [(0, 0), (1, 2), (3, 3)]
    times = [0, 1000, 1218, 1436, 1545, 1654, 3000, 4000]
    groups = A.auto_map(_chart(times), A.candidates(), 138, 0, A.Options(seed=1))
    gs = {tuple(g.times) for g in groups}
    assert (1436, 1545, 1654) in gs and (1000, 1218) in gs
    for g in groups:
        gp = [b - a for a, b in zip(g.times, g.times[1:])]
        assert not gp or max(gp) <= min(gp) * A.SAME_GAP


def test_long_note_split_by_gap():
    # 슬라이더 [6000, 6500, 7000, 7250]: 간격 500 500 250 → 롱노트 ×2 두 개 (7000 은 좁은 쪽)
    c = _std(_BASE + "100,100,6000,2,0,L|200:100,1,250\n256,192,9000,1,0,0:0:0:0:\n")
    assert [s.times for s in c.shapes if s.spam] == [[6000, 6500, 7000, 7250]]
    groups = A.auto_map(c, A.candidates(), 120, 0, A.Options(seed=1, relong=True, gap_rules=False, slider_shape=0))
    longs = sorted(g.times for g in groups if g.long)
    assert longs == [[6000, 6500], [7000, 7250]]
    new = A.apply(c, groups)
    assert sorted(new.all_times) == sorted(c.all_times) and new.solo_count == 0
    assert sorted(s.spam for s in new.shapes if s.spam) == [2, 2]


def test_regroup_all_keeps_locked():
    times = [0, 500, 1000, 1500, 2000, 2250, 2500, 3500, 4000, 4500, 5000]
    ch = _chart(times)
    cands = A.candidates()
    opt = A.Options(seed=1, group_seed=1)
    groups = A.auto_map(ch, cands, 120, 0, opt)
    groups[0].locked = True
    key = (tuple(groups[0].times), groups[0].cand.key)
    new = A.regroup_all(ch, groups, cands, 120, 0, A.Options(seed=2, group_seed=1))
    assert [tuple(g.times) for g in new] == [tuple(g.times) for g in groups]
    assert (tuple(new[0].times), new[0].cand.key) == key and new[0].locked


def test_wide_slider_inside_narrow_rhythm_is_not_long():
    # 1/2박(250ms) 리듬 사이의 1박(500ms) 슬라이더 → 롱노트로 묶지 않고 앞뒤 같은 간격 노트와 묶는다
    pre = [10000, 10250, 10500]
    post = [11500, 11750, 12000]
    objs = "".join(f"256,192,{t},1,0,0:0:0:0:\n" for t in pre + post + [14000, 15000])
    objs += "100,100,10750,2,0,L|200:100,1,100\n"
    c = _std(objs)
    assert [s.times for s in c.shapes if s.spam] == [[10750, 11250]]
    groups = A.auto_map(c, A.candidates(), 120, 0, A.Options(seed=1, relong=True, slider_shape=0))
    assert not any(g.long and 10750 in g.times and 11250 in g.times for g in groups)
    gs = {tuple(g.times) for g in groups}
    assert (10000, 10250, 10500, 10750) in gs and (11250, 11500, 11750, 12000) in gs
    new = A.apply(c, groups)
    assert sorted(new.all_times) == sorted(c.all_times) and new.solo_count == 0


def test_gap_levels_main_fast_slow():
    # 반박(250) 이 가장 많고, 연타(110 × 10) 안 간격은 세지 않는다
    times = [250 * k for k in range(20)] + [6000 + 110 * k for k in range(10)] + [8000, 8500, 9000]
    lv = A.gap_levels(times, A.Options())
    assert lv.main == 250 and lv.fast_auto == 200 and lv.fast == lv.slow == 312.5


def test_fast_gap_never_cut_into_single():
    # 기본 간격 500 (한 박). 375 → 250: 간격이 달라 한 도형으로 묶지 않는다 (v0.7.5 사용자 규칙).
    # 3000 은 직선 판정 안이지만 같은 간격 짝이 없어 한 노트 + 노란 표시
    times = [500 * k for k in range(6)] + [3000, 3375, 3625] + [4500 + 500 * k for k in range(6)]
    times = sorted(set(times))
    for seed in range(4):
        groups = A.auto_map(_chart(times), A.candidates(), 120, 0, A.Options(seed=seed))
        g = next(g for g in groups if 3375 in g.times)
        assert g.times == [3375, 3625] and g.cand.notes == 2
        assert "같은 간격 짝" in next(x for x in groups if x.times == [3000]).reason
    off = A.auto_map(_chart(times), A.candidates(), 120, 0, A.Options(seed=1, gap_rules=False))
    assert [3000] in [g.times for g in off]


def test_slow_gap_always_split():
    # 기본 간격 125. 500 간격 슬라이더는 롱노트로 묶지 않고 한 노트씩, 어떤 묶음도 느린 간격을 건너지 않는다
    c = _std(_BASE + "100,100,6000,2,0,L|200:100,1,300\n256,192,9000,1,0,0:0:0:0:\n")
    groups = A.auto_map(c, A.candidates(), 120, 0, A.Options(seed=1, relong=True))
    lv = A.gap_levels(sorted(set(c.all_times)), A.Options())
    assert not any(g.long for g in groups)
    for g in groups:
        assert all(b - a <= lv.slow for a, b in zip(g.times, g.times[1:]))
    assert [6500] in [g.times for g in groups]
    new = A.apply(c, groups)
    assert sorted(new.all_times) == sorted(c.all_times) and new.solo_count == 0


def test_streams_are_long_by_default():
    times = [0, 500, 1000, 1250, 1500, 1750] + [2000 + 110 * k for k in range(8)] + [3020 + 250 * k for k in range(6)]
    ch = _chart(times)
    cands = A.candidates()
    opt = A.Options(seed=3)
    groups = A.auto_map(ch, cands, 120, 0, opt)
    assert not any(g.stream == A.TAG_STREAM for g in groups)
    long = next(g for g in groups if g.long_sid is not None)
    assert long.times == times[6:14] and long.cand.kind == "long"
    # 구간 버튼으로 이 구간만 ㅡ 연타
    lg = A.toggle_stream_long(ch, groups, groups.index(long), cands, 120, 0, opt)
    assert sum(1 for g in lg if g.stream == A.TAG_STREAM) == 8 and long.long_sid in opt.stream_short
    back = A.all_streams_long(ch, lg, cands, 120, 0, opt, on=True)
    assert sum(1 for g in back if g.long_sid is not None) == 1
    new = A.apply(ch, back)
    assert sorted(new.all_times) == times and new.solo_count == 0


def test_speed_three_notes_never_u():
    # 반 박(250) 이하 빠른 구간의 3노트 도형은 U·∩ 를 쓰지 않는다 (모인 3개 옵션이 켜져 있을 때)
    times = [250 * k for k in range(120)]
    seen = set()
    for seed in range(6):
        groups = A.auto_map(_chart(times), A.candidates(), 120, 0, A.Options(seed=seed, clusters=False))
        for g in groups:
            if len(g.times) == 3:
                seen.add(g.cand.family)
    assert seen and not seen & {"U", "UInv"}


def test_presets_only_from_my_shapes():
    from enso_tool.shapes import CustomShape
    lib = [s for s in A.preset_shapes() if "육각" not in s.name]      # 육각별·육각형을 지운 내 도형
    lib.append(CustomShape("내꺼", [[0, 0], [1, 0.2], [0.3, 1], [1, 1], [0, 0.6], [0.5, 0.5], [0.2, 0.1]], False))
    cands = A.candidates(lib)
    keys = {c.key for c in cands}
    assert "p:Star6" not in keys and "p:Hexagon" not in keys
    assert {"p:TriInv", "p:S", "p:Star5", "m:내꺼"} <= keys
    # 모인 6개도 육각별·육각형 없이 (켜 둔 6노트 도형으로)
    times = [t0 + d for t0 in range(0, 20000, 1000) for d in (0, 80, 160, 240, 320, 400)]
    for seed in range(3):
        groups = A.auto_map(_chart(times), cands, 120, 0, A.Options(seed=seed))
        fams = {g.cand.family for g in groups if g.cand}
        assert not fams & {"Star6", "Hexagon"}
    # 끈 도형은 안 나온다
    for c in cands:
        c.enabled = c.family not in ("Triangle", "ZigZag")
    groups = A.auto_map(_chart([t0 + d for t0 in range(0, 20000, 1000) for d in (0, 90, 180)]), cands, 120, 0,
                        A.Options(seed=1))
    fams = {g.cand.family for g in groups if len(g.times) == 3}
    assert fams and not fams & {"Triangle", "ZigZag", "U", "UInv"}


def test_shape_weight_lowers_use():
    times = [t0 + d for t0 in range(0, 60000, 1000) for d in (0, 90, 180)]
    def count(w):
        n = 0
        for seed in range(4):
            cands = A.candidates()
            for c in cands:
                if c.family == "Triangle":
                    c.weight = w
            n += sum(1 for g in A.auto_map(_chart(times), cands, 120, 0, A.Options(seed=seed))
                     if g.cand.family == "Triangle")
        return n
    full, low = count(1.0), count(0.1)
    assert full > 40 and low <= full * 0.2
