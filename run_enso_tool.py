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
        ok = "libtheora" in enc and "libmp3lame" in enc
        import numpy  # noqa: F401
        import PIL  # noqa: F401
        import tkinter  # noqa: F401
        from enso_tool import winput
        import enso_tool.gui.shapes_tab  # noqa: F401
        winput.cursor_pos()
        winput.client_rect(winput.user32.GetDesktopWindow())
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
