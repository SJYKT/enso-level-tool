from enso_tool import restore as R
from enso_tool.chart import EnsoChart

ORIG = """[metadata]
bpm = 120

[notes]
[[custom]]
@ 1000 0 0
@ 1500 0.5 1
! 1 0

[[custom_2]]
@ 2000 0 0
@ 2250 1 0
@ 2500 1 1
! 0 0.5

[[custom_3]]
@ 3000 0 0
@ 3500 1 0.5
! 0 1

[[l]]
@ 4000 0 0
@ 4500 0 1
! 1 1

[[custom_4]]
@ 5000 0.2 0
! 0.8 1

"""

# ENSO 에디터가 불러와서 내보낸 모습: 커스텀은 기본 도형으로 바뀜, 세 번째는 사용자가 직접 ㄱ 으로 고침
EDITED = """[metadata]
bpm = 120

[notes]
[[l]]
@ 1000 0 0
@ 1500 0 1
! 1 1

[[u]]
@ 2000 0 0
@ 2250 0 1
@ 2500 1 1
! 1 0

[[l90]]
@ 3000 0 0
@ 3500 1 0
! 1 1

[[l_2]]
@ 4000 0 0
@ 4500 0 1
! 1 1

[[vline]]
@ 5000 0.5 0
! 0.5 1

"""


def test_infer_name_matches_editor_rules():
    assert R.infer_name(4, [(0, 0), (0.3, 1)]) == "Square"
    assert R.infer_name(3, [(0, 0), (1, 0), (1, 1), (0, 0.5)]) == "U"
    assert R.infer_name(2, [(0, 0), (0.5, 1), (1, 0)]) == "L"
    assert R.infer_name(2, [(1, 0), (0, 0), (0, 1)]) == "LFlip"
    assert R.infer_name(1, [(0.2, 0), (0.8, 1)]) == "VLine"
    assert R.infer_name(1, [(0, 0.2), (1, 0.6)]) == "HLine"


def test_restore_chart_only_editor_changes():
    o, e = EnsoChart.parse(ORIG), EnsoChart.parse(EDITED)
    assert sum(R.editor_changes(s) for s in o.shapes) == 4
    rep = R.DiffReport("x", "x")
    out = R.restore_chart(e, o, rep)
    assert rep.restored == 3 and rep.kept_changed == 1
    by_t = {min(s.times): s for s in out.shapes}
    assert [(p.x, p.y) for p in by_t[1000].points] == [(0, 0), (0.5, 1), (1, 0)]
    assert [(p.x, p.y) for p in by_t[2000].points][-1] == (0, 0.5)
    assert by_t[3000].name == "l90"            # 직접 고친 건 그대로
    assert by_t[4000].name == "l_2"            # 원래 기본 도형
    assert [(p.x, p.y) for p in by_t[5000].points] == [(0.2, 0), (0.8, 1)]
    again = EnsoChart.parse(out.to_text())
    assert sorted(again.all_times) == sorted(o.all_times)
