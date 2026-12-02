"""키움 서버 연결 점검. 조회만 하고 주문하지 않는다. 모드는 UI 설정 탭에서 고른다.

실행: python -m scripts.check_kiwoom
"""
from autotrade2 import kiwoom, runner, settings


def main() -> None:
    mode = settings.load()["mode"]
    print("mode:", mode, "server:", kiwoom.SERVERS[mode])
    snap = runner.check(mode=mode)
    for row in snap["holdings"]:
        print(row)


if __name__ == "__main__":
    main()
