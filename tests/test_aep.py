import os
import shutil
import subprocess

import pytest

from enso_tool import aep
from enso_tool.chart import EnsoChart

DATA = os.path.join(os.path.dirname(__file__), "data", "enzo_test.aep")


def comp():
    with open(DATA, "rb") as f:
        cs = aep.read_aep(f.read())
    assert len(cs) == 1
    return cs[0]


def test_read_comp_and_solids():
    c = comp()
    assert c.name == "Karada wa Shoujiki datte Itteno"
    assert (c.width, c.height) == (1920, 1080)
    assert len(c.solids) == 5
    assert aep.default_comp([c], "Karada wa Shoujiki datte Itteno") == 0


def test_not_aep():
    with pytest.raises(aep.AepError):
        aep.read_aep(b"RIFF0000")


def rect_at(c, idx, t):
    L = c.layers[idx]
    return aep.motion(L, c.width, c.height).rect(t)


def test_linear_layer_one_move():
    c = comp()
    r = aep.comp_deadzones(c)
    assert r.count == 5
    assert r.spawn[0] == (0, 1, (0, 1, 1, 0))                 # 맨 아래 레이어 = 1번, 화면 밖은 잘림
    first = [x for x in r.trans if x[1] == 1]
    assert first[1] == (8, 1, (0, 0, 1, 1), 792)              # 선형은 화면에 들어온 뒤 한 번에
    assert len(first) == 4


def test_easy_ease_symmetric_and_custom_graph():
    c = comp()
    # 레이어 3: 기본 easy ease (2.233s 시작, 0.8s 동안 위로) → 가운데에서 절반, 앞쪽은 느림
    y0, y1 = 1628.955 / 1080 - 0.5, 0.0
    mid = rect_at(c, 3, 2.2333 + 0.4)[1]
    assert abs(mid - (y0 + y1) / 2) < 0.01
    early = rect_at(c, 3, 2.2333 + 0.08)[1]
    assert (1 - early) / (y0 - y1) < 0.05                    # 앞쪽은 느림
    # 레이어 2: 사용자가 고친 그래프 (빠르게 들어와서 천천히 멈춤) → 10% 시간에 이미 40% 넘게
    early2 = rect_at(c, 2, 4.4667 + 0.08)[1]
    assert (1 - early2) / (y0 - y1) > 0.4


def test_scale_band_spawns_when_growing_and_rotation_90():
    c = comp()
    r = aep.comp_deadzones(c)
    sp = {i: (t, rr) for t, i, rr in r.spawn}
    assert sp[4] == (6700, (0, 0.5, 1, 0))
    assert sp[5] == (9967, (0.5, 0, 0, 1))                    # 90° 회전 = 세로 띠
    assert (9967, 5, (0.2188, 0, 0.5625, 1), 766) in r.trans
    assert not r.warnings
    dels = dict((i, t) for t, i in r.dele)
    assert dels[4] == 7867 and dels[5] == 11133


def test_merge_tail_replace_and_append():
    c = comp()
    ch = EnsoChart.parse("[metadata]\nname = x\n\n[notes]\n[[solo_1]]\n@ 100\n\n{deadzone_spawn}\n#0 1 0,0,1,1\n\n"
                         "{deadzone_del}\n#50 1\n\n{flickers}\n#song_ms id flicks,dur\n#500 1 2,300\n")
    r = aep.comp_deadzones(c)
    rep = aep.merge_tail(ch.tail, r, True)
    assert "#0 1 0,0,1,1\n" not in rep + "\n" and "#500 1 2,300" in rep
    assert sorted(aep.deadzone_ids(rep)) == [1, 2, 3, 4, 5]
    r2 = aep.comp_deadzones(c, first_id=2)
    app = aep.merge_tail(ch.tail, r2, False)
    assert sorted(aep.deadzone_ids(app)) == [1, 2, 3, 4, 5, 6]
    assert app.count("{deadzone_spawn}") == 1 and "#500 1 2,300" in app
    out = EnsoChart.parse(EnsoChart.parse(ch.to_text()).to_text())
    assert out.tail


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")
def test_export_converts_audio_to_mp3(tmp_path):
    from enso_tool.level import Level, MediaFile
    ogg = tmp_path / "a.ogg"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=d=1", "-c:a", "libvorbis", str(ogg)],
                   check=True)
    lv = Level(name="Ogg Song", mapper="me", audio=MediaFile("song.ogg", ogg.read_bytes()))
    lv.add_empty_diff("normal")
    path = lv.export_folder(str(tmp_path / "out"))
    names = sorted(os.listdir(path))
    assert names == ["Ogg Song.ensz", "Ogg Song.mp3", "Ogg Song.olz"]
    import zipfile
    z = zipfile.ZipFile(os.path.join(path, "Ogg Song.ensz"))
    mp3 = [n for n in z.namelist() if n.endswith(".mp3")]
    assert mp3 and z.read(mp3[0]) == open(os.path.join(path, "Ogg Song.mp3"), "rb").read()
    assert "song = ./song.mp3" in z.read([n for n in z.namelist() if n.endswith(".enso")][0]).decode()


def test_nulls_skipped_and_parenting():
    with open(os.path.join(os.path.dirname(__file__), "data", "flamewall_test.aep"), "rb") as f:
        cs = aep.read_aep(f.read())
    c = cs[aep.default_comp(cs, "Flamewall")]
    assert c.name == "Flamewall"
    assert sum(L.null for L in c.layers) == 3
    r = aep.comp_deadzones(c)
    assert r.count == 12 and not r.skipped                   # 널 3개는 데드존이 아님
    sp = {i: (t, rr) for t, i, rr in r.spawn}
    # 정지한 널(기준점 왼쪽 위)에 붙은 위아래 막대: 화면 가운데 300~780px 틈
    assert sp[11] == (16067, (0, 0.7222, 1, 0.2778))
    assert sp[12] == (16133, (0, 0, 1, 0.2778))
    # 움직이는 널에 붙은 300px 상자: 오른쪽 화면 밖에서 세로 가운데로 시작
    assert sp[4] == (6133, (1, 0.3611, 0, 0.2778))
    # 레이어를 자른 곳(아웃 포인트)에서 바로 지운다
    de = {i: t for t, i in r.dele}
    assert de[5] == 15333 and sp[6][0] == 15800 and de[6] == 21800


def test_spawn_before_first_move_and_delete_after_last():
    """같은 ms 의 생성·이동은 게임에서 순서가 안 정해져 데드존이 안 보일 수 있음 → 생성 1ms 앞, 삭제 1ms 뒤."""
    r = aep.Result()
    r.spawn = [(12800, 8, (0, 0, 0, 1)), (0, 9, (0, 0, 0, 1)), (500, 10, (0, 0, 1, 1))]
    r.trans = [(12800, 8, (0, 0, 0.29, 1), 733), (0, 9, (0, 0, 0.5, 1), 300), (900, 10, (0, 0, 0.5, 1), 100)]
    r.dele = [(15333, 8), (2000, 9), (900, 10)]
    txt = r.tail_text()
    assert "#12799 8 0,0,0,1" in txt
    assert "#0 9 0,0,0,1" in txt and "#1 9 0,0,0.5,1,TRANS_LINEAR,EASE_IN_OUT,299" in txt
    assert "#901 10" in txt
    sp = {i: t for t, i, _ in r.spawn}
    for t, i, *_ in r.trans:
        assert t > sp[i]
