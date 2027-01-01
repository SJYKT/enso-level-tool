# 함께 들어 있는 프로그램

- **FFmpeg** (https://ffmpeg.org) — 음원 추출과 영상 변환에 사용. gyan.dev의 Windows "essentials" 빌드를
  그대로 포함하며 GPL v3 라이선스예요. 라이선스 전문은 `FFMPEG_LICENSE.txt`, 소스는 https://ffmpeg.org/download.html
  와 https://www.gyan.dev/ffmpeg/builds/ 에서 받을 수 있어요.
- **NumPy** (BSD), **Pillow** (MIT-CMU), **Python** (PSF) — PyInstaller로 함께 묶여 있어요.
- **Qt / PySide6** (https://www.qt.io, LGPL v3) — ENSO 릴스의 창과 미리보기 재생. 안에 든 FFmpeg 라이브러리는 LGPL v2.1.
  소스는 https://code.qt.io 와 https://download.qt.io 에서 받을 수 있어요. (ENSO 릴스에만 들어 있어요)
- **Pretendard JP** (https://github.com/orioncactus/pretendard, SIL OFL 1.1) — ENSO 릴스의 글꼴.
  라이선스 전문은 `enso_reels/fonts/Pretendard_LICENSE.txt`.
- **tosu** (https://github.com/tosuapp/tosu, LGPL v3) — ENSO 릴스가 osu! lazer 의 PP·정확도·콤보를 읽을 때 따로 켜는 프로그램.
  4.27.0 을 고치지 않고 그대로 넣었어요. 라이선스는 `TOSU_LICENSE.txt` 와 `FFMPEG_LICENSE.txt`(GPL v3 전문),
  소스는 https://github.com/tosuapp/tosu/tree/v4.27.0 에서 받을 수 있어요. (ENSO 릴스에만 들어 있어요)
