"""하루 실행. 거래일 09:10 이후에 한 번 돌린다. 모드는 UI 설정 탭에서 고른다.

실행: python -m scripts.trade_day            (모의투자 설정이면 주문)
      python -m scripts.trade_day --dry-run  (조회와 계산만)
      python -m scripts.trade_day --live     (실투자 설정일 때 실제 주문에 필요)
"""
import argparse

from autotrade2 import runner, settings
from autotrade2.ledger import Ledger, path_for


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()

    current = settings.load()
    mode = current["mode"]
    if args.live and mode != "live":
        print("--live given but the settings are in mock mode: switch in the UI first")
        return
    if mode == "live" and not args.dry_run and not args.live:
        print("settings are in live mode: add --live to place real orders (or use --dry-run)")
        return
    budget = current["live_budget"] if mode == "live" else None
    book = Ledger(path_for(mode))

    def log(text: str) -> None:
        print(text)
        book.add_log(text)

    try:
        log(f"mode: {mode}")
        log(f"result: {runner.run_today(args.dry_run, log, mode=mode, budget=budget)}")
    finally:
        book.close()


if __name__ == "__main__":
    main()
