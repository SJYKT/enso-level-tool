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

    from . import APP_NAME, APP_TITLE, lang, link
    from .controller import Controller
    from .server import BridgeServer, ask_running_to_show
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
    if not server.listen():             # 이미 켜져 있으면 그 창을 띄우고 끝
        if "--tray" in argv or ask_running_to_show(server.port):
            return 0
        error_box(lang.tr("다른 프로그램이 연결 통로(47631)를 쓰고 있어서 켤 수 없어요."))
        return 1
    apply_style(app)
    app.setWindowIcon(app_icon())
    found = link.find_game_dir(settings.game_dir)
    if found != settings.game_dir:
        settings.game_dir = found
        settings.save()
    if link.refresh(found, settings.start_with_game, settings.show_dp) and not settings.linked:
        settings.linked = True          # 0.4.0 까지는 안 적어 두었다
        settings.save()
    store = Store()
    store.clean()
    ctl = Controller(settings, server, store)
    win = MainWindow(ctl)
    if "--tray" not in argv:
        win.show()
    code = app.exec()
    server.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
