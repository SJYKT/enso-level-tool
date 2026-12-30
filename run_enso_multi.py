"""ENSO 같이 하기 설치 프로그램. --selftest 빌드 검사, --link-on/--link-off 폴더 (관리자 권한으로만)."""
import sys

from enso_multi.app import main

if __name__ == "__main__":
    sys.exit(main())
