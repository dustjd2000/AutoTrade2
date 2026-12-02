"""대상 ETF 일봉을 내려받아 data/daily/에 저장한다. 실행: python -m scripts.fetch_data"""
import time

from autotrade2 import data
from autotrade2.universe import ETFS


def main() -> None:
    for code, name in ETFS.items():
        df = data.fetch(code)
        data.save(code, df)
        print(f"{code} {name}: {len(df)} rows, {df.index[0].date()} ~ {df.index[-1].date()}")
        time.sleep(0.5)


if __name__ == "__main__":
    main()
