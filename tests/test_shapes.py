import json
import os

from enso_tool.chart import EnsoChart
from enso_tool.shapes import (CustomShape, ShapeLibrary, ensh_names, from_ensh, name_is_reserved, shapes_from_chart,
                              to_ensh)

DATA = os.path.join(os.path.dirname(__file__), "data", "ensh")

CHART = """[metadata]
name = t
mapper = me

[notes]
[(sq)]
@ 100 0 0
@ 200 1 0
@ 300 1 1
@ 400 0 1
@ 500 0 0

[[zig]]
@ 600 0 0
@ 700 1 0.5
! 0 1

[[solo_1]]
@ 800

"""


def test_note_counts_follow_enso_rules():
    assert CustomShape("a", [[0, 0], [1, 0], [1, 1]], closed=False).notes == 2
    assert CustomShape("b", [[0, 0], [1, 0], [1, 1]], closed=True).notes == 3
    assert CustomShape("c", [[0, 0], [1, 0]], closed=True).problems()
    assert not CustomShape("d", [[0, 0], [0.01, 0], [1, 1]]).problems()


def test_transforms():
    s = CustomShape("s", [[0, 0], [1, 0.25]])
    assert s.flipped_x().points == [[1, 0], [0, 0.25]]
    assert s.flipped_y().points == [[0, 1], [1, 0.75]]
    assert s.rotated().points == [[1, 0], [0.75, 1]]
    assert s.reversed().points == [[1, 0.25], [0, 0]]


def test_import_from_chart():
    found = shapes_from_chart(EnsoChart.parse(CHART))
    assert len(found) == 2
    sq, zig = found
    assert sq.closed and sq.points == [[0, 0], [1, 0], [1, 1], [0, 1]] and sq.notes == 4
    assert not zig.closed and zig.points == [[0, 0], [1, 0.5], [0, 1]] and zig.notes == 2


def test_library_roundtrip(tmp_path):
    p = tmp_path / "shapes.json"
    lib = ShapeLibrary(str(p))
    lib.shapes.append(CustomShape("별", [[0.5, 0], [1, 1], [0, 0.4]], True))
    lib.save()
    again = ShapeLibrary.load(str(p))
    assert again.shapes == lib.shapes
    assert again.unique_name("별") == "별 2"


def test_old_library_with_overlay_flag_still_loads(tmp_path):
    p = tmp_path / "shapes.json"
    p.write_text(json.dumps({"version": 1, "shapes": [{"name": "a", "points": [[0, 0], [1, 1]], "closed": False,
                                                        "overlay": True}]}), encoding="utf-8")
    assert ShapeLibrary.load(str(p)).shapes == [CustomShape("a", [[0, 0], [1, 1]], False)]


def test_ensh_names_avoid_builtin_and_duplicates():
    assert name_is_reserved("square") and name_is_reserved("Custom") and name_is_reserved("L 2")
    assert name_is_reserved("hline_3") and not name_is_reserved("Star") and not name_is_reserved("L shape")
    assert ensh_names(["Square", "Star", "star", ""]) == ["Square (내 도형)", "Star", "star (2)", "도형"]


def test_ensh_export_matches_game_format():
    txt = to_ensh([CustomShape("sq", [[0, 0], [1, 0], [1, 1], [0, 1]], True),
                   CustomShape("m", [[0, 1], [0, 0], [0.5, 0.5], [1, 0], [1, 1]])], mapper=" me ")
    d = json.loads(txt)
    assert d["version"] == 1 and d["type"] == "enso_shape_templates"
    sq, m = d["templates"]
    assert sq["closed"] and sq["base_beats"] == 4 and len(sq["points"]) == 5 and sq["points"][0] == sq["points"][-1]
    assert not m["closed"] and m["base_beats"] == 4 and m["points"][2] == {"x": 0.5, "y": 0.5}
    assert m["mapper"] == "me" and m["chart_name"] == ""
    assert from_ensh(txt) == [CustomShape("sq", [[0, 0], [1, 0], [1, 1], [0, 1]], True),
                              CustomShape("m", [[0, 1], [0, 0], [0.5, 0.5], [1, 0], [1, 1]], False)]


def test_ensh_from_game_export():
    """게임(ShapeTemplateStore)이 가져왔다가 다시 내보낸 파일 (float32 값, 닫힌 도형 끝점 겹침)."""
    with open(os.path.join(DATA, "game_export.ensh"), encoding="utf-8") as f:
        got = from_ensh(f.read())
    assert [s.name for s in got] == ["Square (내 도형)", "M", "L 2 (내 도형)", "star", "Star (2)"]
    assert got[3].closed and got[3].points == [[0.5, 0.0], [0.8, 1.0], [0.0, 0.35], [1.0, 0.35], [0.2, 1.0]]
    assert got[4].points == [[0.0, 0.0], [1.0, 1.0]]


def test_ensh_tolerates_odd_input():
    raw = json.dumps([{"name": "two", "closed": True, "points": [[0, 0], [1, 1], [0, 0]]},
                      {"name": "bad", "points": [{"x": 1}]}, "junk", {"points": [[0, 0], [2, -1]]}])
    got = from_ensh(raw)
    assert got == [CustomShape("two", [[0, 0], [1, 1], [0, 0]], False), CustomShape("도형", [[0, 0], [1, 0]], False)]
