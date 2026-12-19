"""PyInstaller 진입점. --selftest 는 빌드 확인용."""
import sys


def selftest() -> int:
    import os
    from enso_tool import media
    out = os.path.join(os.path.dirname(sys.executable), "selftest.txt")
    try:
        ff = media._bin("ffmpeg")
        r = media._run([ff, "-hide_banner", "-encoders"])
        enc = r.stdout.decode("utf-8", "replace")
        ok = all(x in enc for x in ("libtheora", "libmp3lame", "libx264"))
        import tempfile
        import numpy  # noqa: F401
        import PIL  # noqa: F401
        import tkinter  # noqa: F401
        import enso_tool.gui.app  # noqa: F401
        from enso_tool.stars import overall_difficulty  # noqa: F401
        with tempfile.TemporaryDirectory() as d:     # mp4 (ENSO 0.7.0) 변환이 실제로 되는지
            src, dst = os.path.join(d, "s.mkv"), os.path.join(d, "o.mp4")
            media._run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=161x121:r=30", "-t", "0.5", src])
            media.convert_video(src, dst, fmt="mp4")
            ok = ok and media.probe(dst).has_video
        msg = f"{'OK' if ok else 'MISSING ENCODER'} {ff}"
    except Exception as e:  # noqa: BLE001
        ok, msg = False, f"FAIL {e!r}"
    with open(out, "w", encoding="utf-8") as f:
        f.write(msg + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    from enso_tool.gui.app import main
    main()
