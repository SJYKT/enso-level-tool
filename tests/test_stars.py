"""ENSO 0.7.0 별점: 게임 코드(Godot 4 헤드리스에서 디컴파일한 DifficultyData 실행)로 구한 값과 비교."""
import os
import random

from enso_tool.chart import EnsoChart
from enso_tool.stars import godot_sort, parse_deadzones, union_area

DATA = os.path.join(os.path.dirname(__file__), "data", "stars")

# Godot 4.4 헤드리스 + 0.7.0 difficulty_data.gd / chart_parser.gd 로 구한 overall_difficulty
GAME = {
    "syn0.enso": 1.80877127422424,
    "syn1.enso": 1.83363361374227,      # 같은 ms 이벤트 순서가 Godot 정렬로 바뀌는 경우
    "syn2.enso": 1.96816454208301,
    "syn3.enso": 2.06265000505577,
    "zenith.enso": 31.3260379558437,
    "karada_normal.enso": 3.63287998391823,
}


def test_stars_match_game():
    for name, want in GAME.items():
        with open(os.path.join(DATA, name), encoding="utf-8") as f:
            c = EnsoChart.parse(f.read())
        assert abs(c.overall_difficulty() - want) < 1e-5, name


def test_no_deadzones_is_plain_beat_star():
    c = EnsoChart.parse("[metadata]\nhealth_gain = 5\nhealth_drain = 5\nshape_accuracy = 5\ntime_accuracy = 5\n"
                        "[notes]\n[[hline]]\n@ 1000 0 0.5\n@ 3000 1 0.5\n")
    assert abs(c.overall_difficulty() - (20 * 0.025 + 2 / 100 * 0.4 + (2 / 2.0) / 3 * 1.2)) < 1e-9


def test_full_screen_deadzone_doubles():
    c = EnsoChart.parse("[metadata]\n[notes]\n[[hline]]\n@ 0 0 0.5\n@ 2000 1 0.5\n\n"
                        "{deadzone_spawn}\n#0 1 0,0,1,1\n")
    beat = 20 * 0.025 + 2 / 100 * 0.4 + (2 / 2.0) / 3 * 1.2
    assert abs(c.overall_difficulty() - beat * 2) < 1e-9


def test_union_area():
    assert union_area([]) == 0
    assert abs(union_area([(0, 0, 0.5, 0.5), (0.25, 0.25, 0.5, 0.5)]) - (0.25 + 0.25 - 0.0625)) < 1e-12
    assert abs(union_area([(-1, -1, 3, 3), (0.2, 0.2, 0.1, 0.1)]) - 1.0) < 1e-12


def test_godot_sort_is_unstable_like_godot():
    # Godot 4.4 sort_custom 결과 (시간만 비교) 와 같은 순서
    r = random.Random(1)
    xs = [(r.randint(0, 5), i) for i in range(40)]
    got = godot_sort(xs, lambda a, b: a[0] < b[0])
    assert [t for t, _ in got] == sorted(t for t, _ in xs)
    assert got != sorted(xs)            # 같은 값끼리 원래 순서가 안 지켜짐


def test_parse_deadzones_defaults():
    ev = parse_deadzones("{deadzone_spawn}\n#10 a 0,0,0.5,2\n{deadzone_trans}\n#20 a 0.5,0,0.5,0.5\n{deadzone_del}\n#30 a\n")
    assert [e["action"] for e in ev] == ["spawn", "trans", "del"]
    assert ev[0]["g"] == (0.0, 0.0, 0.5, 1.0)          # 크기는 0..1 로 잘림
    assert ev[1]["duration_ms"] == 1000 and ev[1]["trans"] == "TRANS_CUBIC"
