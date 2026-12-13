"""PyInstaller entry point. --selftest checks the build."""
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
        import enso_tool.gui.app  # noqa: F401
        import enso_tool.gui.merge_dialog  # noqa: F401
        import enso_tool.gui.intro_dialog  # noqa: F401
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
