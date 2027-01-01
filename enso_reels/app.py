"""프로그램 시작."""
from __future__ import annotations

import os
import sys


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if any(a.startswith("--link-") for a in argv):
        from .link import admin_main
        return admin_main(argv)

    from PySide6.QtWidgets import QApplication

    from . import APP_NAME, APP_TITLE, lang, link, single, startup
    from .controller import Controller
    from .osu import OsuSource
    from .popup import Popup
    from .server import BridgeServer
    from .settings import Settings
    from .store import Store
    from .ui import app_icon, apply_style
    from .window import MainWindow, error_box

    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("enso.reels")
    if getattr(sys, "frozen", False):   # 게임이 켜 줬으면 현재 폴더가 게임 폴더라서, 붙잡고 있지 않게 옮긴다
        os.chdir(os.path.dirname(sys.executable))
    settings = Settings.load()
    lang.use(settings.lang)
    app = QApplication([APP_NAME])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(lang.tr(APP_TITLE))
    app.setQuitOnLastWindowClosed(False)
    server = BridgeServer()
    claimed = single.claim(server, settings, "--tray" in argv)
    if claimed == single.SHOWN:
        return 0
    if claimed != single.GO:
        error_box(lang.tr("다른 ENSO Reels 가 켜져 있어요. 작업 표시줄 아이콘 오른쪽 클릭 > 종료를 누르고 다시 켜 주세요."
                          if claimed == single.STUCK else "ENSO 와 연결할 통로를 못 열었어요. PC 를 다시 시작하고 켜 주세요."))
        return 1
    apply_style(app)
    app.setWindowIcon(app_icon())
    found = link.find_game_dir(settings.game_dir)
    if found != settings.game_dir:
        settings.game_dir = found
        settings.save()
    if link.refresh(settings) and not settings.linked:
        settings.linked = True          # 0.4.0 까지는 안 적어 두었다
        settings.save()
    startup.apply(settings.start_with_windows)
    store = Store()
    store.clean()
    osu = OsuSource(Popup())
    ctl = Controller(settings, server, store, osu)
    win = MainWindow(ctl)
    if "--tray" not in argv:
        win.show()
    else:
        win.sizeHint()                  # 글꼴을 지금 읽어 둔다. 안 그러면 첫 판을 저장할 때 멈춰서 F7 이 늦게 먹힌다
    osu.watch()
    code = app.exec()
    server.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
