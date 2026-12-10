from enso_tool import winput
from enso_tool.chart import EnsoChart
from enso_tool.shapes import CustomShape, ShapeLibrary, shapes_from_chart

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
    assert any("too close" in p for p in CustomShape("d", [[0, 0], [0.01, 0], [1, 1]]).problems())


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
    lib.shapes.append(CustomShape("별", [[0.5, 0], [1, 1], [0, 0.4]], True, True))
    lib.save()
    again = ShapeLibrary.load(str(p))
    assert again.shapes == lib.shapes
    assert again.unique_name("별") == "별 2"


def test_canvas_click_mapping():
    calib = {"canvas_tl": [0.25, 0.25], "canvas_br": [0.75, 0.75], "closed": [0.8, 0.8], "confirm": [0.9, 0.9]}
    assert winput.check_calibration(calib) == ""
    rect = (100, 50, 1000, 800)
    pts = winput.canvas_clicks(CustomShape("x", [[0, 0], [1, 1], [0.5, 0.5]]), calib, rect)
    assert pts == [(351, 251), (849, 649), (600, 450)]
    assert winput.to_screen(calib["confirm"], rect) == (1000, 770)
    assert winput.check_calibration({}) != ""
