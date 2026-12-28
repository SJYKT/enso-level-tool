"""ENSO 릴스 실행 파일. --tray 창 없이 시작, --selftest 빌드 검사, --link-on/--link-off 폴더 (관리자 권한으로만)."""
import os
import sys


def main() -> int:
    if "--selftest" in sys.argv:
        from enso_reels.selftest import main as selftest
        return selftest(sys.argv[1:])
    from enso_reels.app import main as app
    return app()


if __name__ == "__main__":
    os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.*=false")
    sys.exit(main())
