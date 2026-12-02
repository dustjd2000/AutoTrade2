# Research Harness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 국내 ETF 일봉으로 후보 전략을 비용·세금 차감 후 검증하고 합격 여부를 표로 내는 연구 하네스를 만든다.

**Architecture:** 전략은 "가격 → 날짜별 목표 비중"을 내는 순수 함수다. 백테스터는 t일 종가의 목표 비중을 t+1일 시가에 정수 수량으로 체결하고 수수료·슬리피지·세금을 뺀다. 검증 모듈은 선택 구간(~2019)에서 조정값을 고르고 확인 구간(2020~)에서 합격 조건 4개를 판정한다.

**Tech Stack:** Python 3.14, pandas, pytest. 다운로드는 표준 라이브러리 `urllib`.

설계서: `docs/superpowers/specs/2026-11-17-research-harness-design.md`

## Global Constraints

- 작업 폴더는 `c:\Users\dustjd1990\Desktop\Project\AutoTrade2` 이다. 이 폴더 밖의 파일은 읽지도 고치지도 않는다. 특히 `Desktop\Project\AutoTrade` 폴더는 열지 않는다.
- 키움 API를 호출하지 않는다. 자격증명 파일(`AutoTrade Env` 폴더)을 읽지 않는다. 1단계에는 비밀값이 필요 없다.
- 셸은 Windows PowerShell 5.1 이다. `&&`, `||` 는 쓸 수 없다. `;` 를 쓴다.
- Python은 항상 `.\.venv\Scripts\python.exe` 로 실행한다.
- git 커밋을 하지 않는다 (git 저장소가 아니며, 커밋은 사용자가 요청할 때만 한다).
- 코드·식별자·로그 문자열은 영어, docstring과 주석은 한국어로 짧게 쓴다.
- 의존성은 `pandas`, `pytest` 둘뿐이다. 다른 패키지를 추가하지 않는다.
- 비용 기본값: 수수료 0.015%, 슬리피지 0.05%, 증권거래세 0%, 매매차익 과세 15.4%.
- 계획에 적힌 코드와 다르게 구현해야 할 이유가 생기면(테스트가 계획대로 통과하지 않는 등) 임의로 테스트를 고치지 말고, 무엇이 어긋났는지 보고서에 적는다.

## File Structure

```
requirements.txt
.gitignore
conftest.py                 빈 파일. pytest가 프로젝트 루트를 import 경로에 넣게 한다
autotrade2/__init__.py      빈 파일
autotrade2/universe.py      대상 ETF 목록과 세금 구분
autotrade2/costs.py         비용 모델
autotrade2/data.py          일봉 다운로드, CSV 저장·읽기
autotrade2/backtest.py      백테스터와 지표
autotrade2/strategies.py    후보 전략
autotrade2/validate.py      구간 분할, 조정값 선택, 합격 판정
scripts/fetch_data.py       일봉 내려받기
scripts/run_research.py     검증 실행, 결과 표 저장
tests/test_costs.py
tests/test_data.py
tests/test_backtest.py
tests/test_strategies.py
tests/test_validate.py
```

---

### Task 1: 프로젝트 뼈대, 대상 ETF, 비용 모델

**Files:**
- Create: `requirements.txt`, `.gitignore`, `conftest.py`, `autotrade2/__init__.py`, `autotrade2/universe.py`, `autotrade2/costs.py`
- Test: `tests/test_costs.py`

**Interfaces:**
- Produces: `autotrade2.universe` 의 `ETFS: dict[str, str]`, `KODEX200`, `CASH`, `BOND`, `RISK: list[str]`, `TAXABLE: frozenset[str]`
- Produces: `autotrade2.costs.Costs(commission, slippage, sell_tax, gains_tax)` 와 메서드 `buy_price(open_)`, `sell_price(open_)`, `fee(amount)`, `sell_taxes(amount, gain, taxable)`

- [ ] **Step 1: 뼈대 파일 작성**

`requirements.txt`:
```
pandas
pytest
```

`.gitignore`:
```
.venv/
__pycache__/
.pytest_cache/
data/
.env
*key*.txt
```

`conftest.py` 와 `autotrade2/__init__.py` 는 빈 파일로 만든다.

- [ ] **Step 2: 가상환경 생성과 설치**

Run:
```powershell
py -3.14 -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt
```
Expected: `Successfully installed ... pandas-... pytest-...`

- [ ] **Step 3: `autotrade2/universe.py` 작성**

```python
"""대상 ETF 목록과 세금 구분. 종목명은 2026-11-17 네이버 금융에서 대조했다."""

KODEX200 = "069500"
CASH = "153130"
BOND = "148070"

ETFS = {
    "069500": "KODEX 200",
    "229200": "KODEX 코스닥150",
    "133690": "TIGER 미국나스닥100",
    "143850": "TIGER 미국S&P500선물(H)",
    "132030": "KODEX 골드선물(H)",
    "148070": "KIWOOM 국고채10년",
    "153130": "KODEX 단기채권",
}

# 모멘텀 순환이 순위를 매기는 위험자산
RISK = ["069500", "229200", "133690", "143850", "132030"]

# 매매차익에 배당소득세 15.4%가 붙는 ETF (국내주식형이 아닌 것)
TAXABLE = frozenset({"133690", "143850", "132030", "148070", "153130"})
```

- [ ] **Step 4: 실패하는 테스트 작성**

`tests/test_costs.py`:
```python
import pytest

from autotrade2.costs import Costs


def test_prices_move_against_us():
    c = Costs()
    assert c.buy_price(10_000) == pytest.approx(10_005)
    assert c.sell_price(10_000) == pytest.approx(9_995)


def test_fee():
    assert Costs().fee(1_000_000) == pytest.approx(150)


def test_tax_free_etf_gain_pays_nothing():
    assert Costs().sell_taxes(1_000_000, 100_000, taxable=False) == 0


def test_taxable_gain_pays_15_4_percent():
    assert Costs().sell_taxes(1_000_000, 100_000, taxable=True) == pytest.approx(15_400)


def test_loss_is_not_refunded():
    assert Costs().sell_taxes(1_000_000, -100_000, taxable=True) == 0


def test_stock_transaction_tax_on_sell_amount():
    assert Costs(sell_tax=0.002).sell_taxes(1_000_000, 0, taxable=False) == pytest.approx(2_000)
```

- [ ] **Step 5: 테스트가 실패하는지 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_costs.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'autotrade2.costs'`

- [ ] **Step 6: `autotrade2/costs.py` 작성**

```python
"""비용 모델: 수수료, 슬리피지, 증권거래세, 매매차익 과세."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Costs:
    commission: float = 0.00015  # 매수·매도 금액 각각
    slippage: float = 0.0005     # 시가 대비 불리하게 체결되는 비율
    sell_tax: float = 0.0        # 증권거래세. ETF 0, 주식 0.0020
    gains_tax: float = 0.154     # 과세 ETF의 매매차익

    def buy_price(self, open_: float) -> float:
        return open_ * (1 + self.slippage)

    def sell_price(self, open_: float) -> float:
        return open_ * (1 - self.slippage)

    def fee(self, amount: float) -> float:
        return amount * self.commission

    def sell_taxes(self, amount: float, gain: float, taxable: bool) -> float:
        """매도 한 건의 세금. 손실은 다른 건의 이익과 상계하지 않는다."""
        tax = amount * self.sell_tax
        if taxable and gain > 0:
            tax += gain * self.gains_tax
        return tax
```

- [ ] **Step 7: 테스트 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_costs.py -q`
Expected: `6 passed`

---

### Task 2: 일봉 다운로드와 저장

**Files:**
- Create: `autotrade2/data.py`, `scripts/fetch_data.py`
- Test: `tests/test_data.py`

**Interfaces:**
- Consumes: `autotrade2.universe.ETFS`
- Produces: `data.parse(text) -> DataFrame` (index 이름 `date`, 컬럼 `open, high, low, close, volume`, float), `data.fetch(code, end=None)`, `data.save(code, df, data_dir=DATA_DIR)`, `data.load(code, data_dir=DATA_DIR)`, `data.load_panel(codes, data_dir=DATA_DIR) -> (opens, closes)` (날짜 합집합 index, 종목코드 컬럼, 없는 날은 NaN)

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_data.py`:
```python
import pandas as pd
import pytest

from autotrade2 import data

HEADER = "[['날짜', '시가', '고가', '저가', '종가', '거래량', '외국인소진율'],\n"
SAMPLE = (
    " " + HEADER
    + '["20030102", 5313, 5313, 5186, 5263, 2473916, 14.04],\n'
    + '["20030103", 5407, 5498, 5371, 5489, 2710224, 13.08]\n]'
)


def test_parse():
    df = data.parse(SAMPLE)
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert df.index.name == "date"
    assert df.index[0] == pd.Timestamp("2003-01-02")
    assert df["close"].tolist() == [5263.0, 5489.0]


def test_parse_drops_untraded_rows():
    text = HEADER + '["20030102", 0, 0, 0, 5263, 0, 0],\n["20030103", 5407, 5498, 5371, 5489, 10, 0]\n]'
    df = data.parse(text)
    assert df.index.tolist() == [pd.Timestamp("2003-01-03")]


def test_parse_rejects_empty():
    with pytest.raises(ValueError):
        data.parse(HEADER + "]")


def test_parse_rejects_duplicate_dates():
    row = '["20030102", 5313, 5313, 5186, 5263, 10, 0]'
    with pytest.raises(ValueError):
        data.parse(HEADER + row + ",\n" + row + "\n]")


def test_parse_rejects_non_positive_price():
    with pytest.raises(ValueError):
        data.parse(HEADER + '["20030102", 0, 5313, 5186, 5263, 10, 0]\n]')


def test_save_load_roundtrip(tmp_path):
    df = data.parse(SAMPLE)
    data.save("069500", df, tmp_path)
    pd.testing.assert_frame_equal(data.load("069500", tmp_path), df)


def test_load_panel_aligns_dates(tmp_path):
    a = data.parse(SAMPLE)
    data.save("A", a, tmp_path)
    data.save("B", a.iloc[1:], tmp_path)
    opens, closes = data.load_panel(["A", "B"], tmp_path)
    assert list(closes.columns) == ["A", "B"]
    assert pd.isna(closes["B"].iloc[0])
    assert closes["B"].iloc[1] == 5489.0
    assert opens["A"].iloc[0] == 5313.0
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_data.py -q`
Expected: FAIL — `ImportError` (`data` 모듈 없음)

- [ ] **Step 3: `autotrade2/data.py` 작성**

```python
"""네이버 금융 공개 일봉 다운로드와 CSV 저장·읽기."""
import ast
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "daily"
URL = (
    "https://api.finance.naver.com/siseJson.naver?symbol={code}"
    "&requestType=1&startTime=20000101&endTime={end}&timeframe=day"
)
COLUMNS = ["open", "high", "low", "close", "volume"]


def parse(text: str) -> pd.DataFrame:
    """응답 본문을 일봉 표로 바꾼다. 이상한 데이터는 ValueError로 중단한다."""
    rows = ast.literal_eval(text.strip())
    if len(rows) < 2:
        raise ValueError("empty response")
    df = pd.DataFrame([r[:6] for r in rows[1:]], columns=["date"] + COLUMNS)
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
    df = df.set_index("date").astype(float)
    df = df[df["volume"] > 0]  # 거래량 0 = 그날 거래 없음
    if df.empty:
        raise ValueError("no traded rows")
    if df.index.has_duplicates:
        raise ValueError("duplicate dates")
    if not df.index.is_monotonic_increasing:
        raise ValueError("dates not sorted")
    if (df[["open", "close"]] <= 0).any().any():
        raise ValueError("non-positive price")
    return df


def fetch(code: str, end: str | None = None) -> pd.DataFrame:
    end = end or date.today().strftime("%Y%m%d")
    req = urllib.request.Request(
        URL.format(code=code, end=end), headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return parse(resp.read().decode("utf-8", errors="replace"))


def save(code: str, df: pd.DataFrame, data_dir: Path = DATA_DIR) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(data_dir / f"{code}.csv")


def load(code: str, data_dir: Path = DATA_DIR) -> pd.DataFrame:
    return pd.read_csv(data_dir / f"{code}.csv", index_col="date", parse_dates=True)


def load_panel(codes: list[str], data_dir: Path = DATA_DIR) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(시가 표, 종가 표). index는 날짜 합집합, 종목이 거래되지 않은 날은 NaN."""
    frames = {c: load(c, data_dir) for c in codes}
    opens = pd.DataFrame({c: f["open"] for c, f in frames.items()}).sort_index()
    closes = pd.DataFrame({c: f["close"] for c, f in frames.items()}).sort_index()
    return opens, closes
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_data.py -q`
Expected: `7 passed`

- [ ] **Step 5: `scripts/fetch_data.py` 작성**

```python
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
```

- [ ] **Step 6: 실제 다운로드 실행**

Run: `.\.venv\Scripts\python.exe -m scripts.fetch_data`
Expected: 7줄 출력. `069500` 은 5,900행 안팎에 2002-10-14 시작, `153130` 은 2012-02-22 시작. 예외가 나면 고치려 하지 말고 오류 전문을 보고한다.

---

### Task 3: 백테스터

**Files:**
- Create: `autotrade2/backtest.py`
- Test: `tests/test_backtest.py`

**Interfaces:**
- Consumes: `autotrade2.costs.Costs`
- Produces: `backtest.run(weights, opens, closes, costs, taxable=frozenset(), capital=10_000_000, band=0.05) -> Result`
  - `weights`: index 날짜, 컬럼 종목코드, 값은 그날 종가 기준 목표 비중(행 합 ≤ 1). 매일 값이 있는 표다. 전날과 값이 달라진 날(또는 첫날)에만 새 주문이 생기고 다음 거래일 시가에 체결된다.
  - `opens`, `closes`: `weights` 의 날짜와 컬럼을 포함하는 표. 거래 없는 날은 NaN.
- Produces: `Result(equity: Series, trades: DataFrame)`, `TRADE_COLUMNS = ["date", "code", "side", "qty", "price", "fee", "tax"]`, `side` 는 `"buy" | "sell" | "liquidate"`
- Produces: `backtest.metrics(result) -> dict` 키 `cagr, mdd, trades, fees, taxes`

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_backtest.py`:
```python
import pandas as pd
import pytest

from autotrade2 import backtest
from autotrade2.costs import Costs

FREE = Costs(commission=0, slippage=0, sell_tax=0, gains_tax=0)
GAINS_ONLY = Costs(commission=0, slippage=0, sell_tax=0, gains_tax=0.154)
DAYS = pd.bdate_range("2024-01-01", periods=4)
NAN = float("nan")


def panel(opens, closes):
    return (
        pd.DataFrame({"A": opens}, index=DAYS, dtype=float),
        pd.DataFrame({"A": closes}, index=DAYS, dtype=float),
    )


def full():
    return pd.DataFrame({"A": 1.0}, index=DAYS)


def test_equity_follows_price_when_free():
    opens, closes = panel([10, 10, 11, 12], [10, 11, 12, 13])
    r = backtest.run(full(), opens, closes, FREE, capital=1000)
    assert r.equity.tolist() == [1000, 1100, 1200, 1300]


def test_signal_executes_at_next_day_open():
    opens, closes = panel([10, 20, 11, 12], [10, 11, 12, 13])
    r = backtest.run(full(), opens, closes, FREE, capital=1000)
    first = r.trades.iloc[0]
    assert first["date"] == DAYS[1]
    assert first["price"] == 20
    assert first["qty"] == 50


def test_integer_quantity_within_cash():
    opens, closes = panel([33, 33, 33, 33], [33, 33, 33, 33])
    r = backtest.run(full(), opens, closes, Costs(), capital=1000)
    buy = r.trades.iloc[0]
    assert buy["qty"] == 30
    assert buy["qty"] * buy["price"] + buy["fee"] <= 1000


def test_exit_sells_everything_and_taxes_the_gain():
    opens, closes = panel([10, 10, 20, 20], [10, 10, 20, 20])
    w = pd.DataFrame({"A": [1.0, 0.0, 0.0, 0.0]}, index=DAYS)
    r = backtest.run(w, opens, closes, GAINS_ONLY, taxable={"A"}, capital=1000)
    assert r.equity.iloc[-1] == pytest.approx(2000 - 154)
    assert r.trades["tax"].sum() == pytest.approx(154)
    assert r.trades["side"].tolist() == ["buy", "sell"]


def test_last_day_liquidates_open_position_net_of_tax():
    opens, closes = panel([10, 10, 10, 10], [10, 10, 10, 20])
    r = backtest.run(full(), opens, closes, GAINS_ONLY, taxable={"A"}, capital=1000)
    assert r.equity.iloc[-1] == pytest.approx(2000 - 154)
    assert backtest.metrics(r)["trades"] == 1
    assert backtest.metrics(r)["taxes"] == pytest.approx(154)


def test_untraded_day_defers_the_order():
    opens, closes = panel([10, NAN, 12, 12], [10, NAN, 12, 12])
    r = backtest.run(full(), opens, closes, FREE, capital=1200)
    assert r.equity.tolist() == [1200, 1200, 1200, 1200]
    first = r.trades.iloc[0]
    assert first["date"] == DAYS[2]
    assert first["qty"] == 100


def test_change_smaller_than_band_is_not_traded():
    flat = pd.DataFrame({"A": 10.0, "B": 10.0}, index=DAYS)
    w = pd.DataFrame({"A": [0.5, 0.5, 0.52, 0.52], "B": [0.5, 0.5, 0.48, 0.48]}, index=DAYS)
    r = backtest.run(w, flat, flat, FREE, capital=1000)
    assert (r.trades["side"] != "liquidate").sum() == 2  # 첫 매수 두 건뿐


def test_metrics():
    idx = pd.to_datetime(["2020-01-01", "2020-07-01", "2021-01-01"])
    r = backtest.Result(
        pd.Series([100.0, 80.0, 121.0], index=idx),
        pd.DataFrame(columns=backtest.TRADE_COLUMNS),
    )
    m = backtest.metrics(r)
    assert m["mdd"] == pytest.approx(0.2)
    assert m["cagr"] == pytest.approx(0.21, abs=0.002)
    assert m["trades"] == 0
    assert m["fees"] == 0
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_backtest.py -q`
Expected: FAIL — `ImportError` (`backtest` 모듈 없음)

- [ ] **Step 3: `autotrade2/backtest.py` 작성**

```python
"""일봉 백테스터. t일 종가의 목표 비중을 t+1일 시가에 체결한다."""
import math
from dataclasses import dataclass

import pandas as pd

from autotrade2.costs import Costs

TRADE_COLUMNS = ["date", "code", "side", "qty", "price", "fee", "tax"]


@dataclass
class Result:
    equity: pd.Series      # 일별 순자산 (마지막 날은 전량 청산 가정)
    trades: pd.DataFrame   # TRADE_COLUMNS


def run(
    weights: pd.DataFrame,
    opens: pd.DataFrame,
    closes: pd.DataFrame,
    costs: Costs,
    taxable=frozenset(),
    capital: float = 10_000_000,
    band: float = 0.05,
) -> Result:
    codes = list(weights.columns)
    cash = float(capital)
    shares = dict.fromkeys(codes, 0)
    avg = dict.fromkeys(codes, 0.0)    # 평균 매입단가 (이동평균법)
    last = dict.fromkeys(codes, 0.0)   # 마지막으로 본 종가
    trades = []
    equity = {}
    pending = None  # 아직 체결하지 못한 목표 비중
    prev = None

    for day in weights.index:
        o = opens.loc[day]
        if pending is not None:
            px = {c: (o[c] if pd.notna(o[c]) else last[c]) for c in codes}
            total = cash + sum(shares[c] * px[c] for c in codes)
            deferred = False
            # 매도 먼저
            for c in codes:
                if shares[c] == 0:
                    continue
                diff = pending[c] * total - shares[c] * px[c]
                if pending[c] == 0:
                    qty = shares[c]
                elif diff <= -band * total:
                    qty = min(shares[c], math.floor(-diff / px[c]))
                else:
                    continue
                if pd.isna(o[c]):
                    deferred = True
                    continue
                if qty == 0:
                    continue
                price = costs.sell_price(o[c])
                amount = qty * price
                fee = costs.fee(amount)
                tax = costs.sell_taxes(amount, qty * (price - avg[c]), c in taxable)
                cash += amount - fee - tax
                shares[c] -= qty
                trades.append((day, c, "sell", qty, price, fee, tax))
            # 남은 현금 안에서 매수
            for c in codes:
                diff = pending[c] * total - shares[c] * px[c]
                if diff < band * total:
                    continue
                if pd.isna(o[c]):
                    deferred = True
                    continue
                price = costs.buy_price(o[c])
                qty = math.floor(min(diff, cash) / (price * (1 + costs.commission)))
                if qty <= 0:
                    continue
                amount = qty * price
                fee = costs.fee(amount)
                cash -= amount + fee
                avg[c] = (avg[c] * shares[c] + amount) / (shares[c] + qty)
                shares[c] += qty
                trades.append((day, c, "buy", qty, price, fee, 0.0))
            if not deferred:
                pending = None

        close = closes.loc[day]
        for c in codes:
            if pd.notna(close[c]):
                last[c] = close[c]
        equity[day] = cash + sum(shares[c] * last[c] for c in codes)

        w = weights.loc[day]
        if prev is None or not w.equals(prev):
            pending = w
        prev = w

    # 마지막 날: 보유분을 종가에 전부 판 것으로 계산해 미실현 이익의 세금까지 뺀다
    end = weights.index[-1]
    final = cash
    for c in codes:
        if shares[c] == 0:
            continue
        price = costs.sell_price(last[c])
        amount = shares[c] * price
        fee = costs.fee(amount)
        tax = costs.sell_taxes(amount, shares[c] * (price - avg[c]), c in taxable)
        final += amount - fee - tax
        trades.append((end, c, "liquidate", shares[c], price, fee, tax))
    equity[end] = final

    return Result(pd.Series(equity), pd.DataFrame(trades, columns=TRADE_COLUMNS))


def metrics(result: Result) -> dict:
    eq = result.equity
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    t = result.trades
    return {
        "cagr": float((eq.iloc[-1] / eq.iloc[0]) ** (1 / years) - 1),
        "mdd": float((1 - eq / eq.cummax()).max()),
        "trades": int((t["side"] != "liquidate").sum()),
        "fees": float(t["fee"].sum()),
        "taxes": float(t["tax"].sum()),
    }
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_backtest.py -q`
Expected: `8 passed`

---

### Task 4: 후보 전략

**Files:**
- Create: `autotrade2/strategies.py`
- Test: `tests/test_strategies.py`

**Interfaces:**
- Consumes: `autotrade2.universe` 의 `KODEX200, CASH, BOND, RISK`
- Produces: 모두 `closes` 와 같은 index·컬럼의 비중 표(매일 값 있음)를 돌려준다.
  - `strategies.hold(closes, code)`
  - `strategies.trend(closes, n)`
  - `strategies.momentum(closes, lookback_months, top_k)`
  - `strategies.rebound(closes, threshold)`
  - `strategies.rsi(px, period=2) -> Series`

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_strategies.py`:
```python
import pandas as pd

from autotrade2 import strategies
from autotrade2.universe import BOND, CASH, ETFS, KODEX200

NASDAQ = "133690"


def test_hold():
    closes = pd.DataFrame({"A": [1.0, 2.0], "B": [1.0, 2.0]})
    w = strategies.hold(closes, "A")
    assert w["A"].tolist() == [1.0, 1.0]
    assert w["B"].tolist() == [0.0, 0.0]


def test_trend_switches_between_index_and_cash():
    px = [100.0] * 5 + [110.0] * 3 + [90.0] * 3
    closes = pd.DataFrame({KODEX200: px, CASH: 100.0}, index=pd.bdate_range("2024-01-01", periods=11))
    w = strategies.trend(closes, n=3)
    assert (w[KODEX200].iloc[1], w[CASH].iloc[1]) == (0.0, 1.0)  # 이동평균 계산 전
    assert (w[KODEX200].iloc[4], w[CASH].iloc[4]) == (0.0, 1.0)  # 평균과 같음
    assert (w[KODEX200].iloc[5], w[CASH].iloc[5]) == (1.0, 0.0)  # 평균 위
    assert (w[KODEX200].iloc[8], w[CASH].iloc[8]) == (0.0, 1.0)  # 평균 아래
    assert (w.sum(axis=1) == 1.0).all()


def monthly_panel():
    """월 안에서는 값이 고정이고 달이 바뀔 때만 오른다: KODEX200 +10%, 나스닥 +5%, 단기채권 +1%, 나머지 0%."""
    idx = pd.bdate_range("2020-01-01", "2020-06-30")
    month = (idx.month - 1).to_numpy()
    growth = {KODEX200: 1.10, NASDAQ: 1.05, CASH: 1.01}
    return pd.DataFrame({c: 100.0 * growth.get(c, 1.0) ** month for c in ETFS}, index=idx)


def test_momentum_picks_top_assets_that_beat_cash():
    closes = monthly_panel()
    w = strategies.momentum(closes, lookback_months=1, top_k=2)
    march = w.loc["2020-03-02"]  # 2월 말 결정이 이어진다
    assert march[KODEX200] == 0.5
    assert march[NASDAQ] == 0.5
    assert march.sum() == 1.0


def test_momentum_fills_weak_slots_with_bond():
    closes = monthly_panel()
    w = strategies.momentum(closes, lookback_months=1, top_k=3)
    march = w.loc["2020-03-02"]
    assert march[KODEX200] == 1 / 3
    assert march[NASDAQ] == 1 / 3
    assert abs(march[BOND] - 1 / 3) < 1e-12


def test_momentum_without_history_holds_bond():
    closes = monthly_panel()
    w = strategies.momentum(closes, lookback_months=1, top_k=2)
    assert w.loc["2020-02-14", BOND] == 1.0  # 1월 말에는 수익률을 계산할 수 없다
    assert w.loc["2020-01-15"].sum() == 0.0  # 첫 결정 전


def test_rsi_of_rising_series_is_100():
    px = pd.Series(range(1, 20), dtype=float)
    assert strategies.rsi(px).iloc[-1] == 100.0


def rebound_panel():
    px = [float(100 + i) for i in range(250)] + [340.0, 330.0, 345.0, 350.0]
    return pd.DataFrame({KODEX200: px, CASH: 100.0}, index=pd.bdate_range("2020-01-01", periods=254))


def test_rebound_enters_on_dip_and_exits_above_ma5():
    w = strategies.rebound(rebound_panel(), threshold=15)
    assert w[KODEX200].iloc[249:253].tolist() == [0.0, 1.0, 1.0, 0.0]
    assert (w[CASH] == 0.0).all()


def test_rebound_lower_threshold_enters_later():
    w = strategies.rebound(rebound_panel(), threshold=5)
    assert w[KODEX200].iloc[249:253].tolist() == [0.0, 0.0, 1.0, 0.0]
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_strategies.py -q`
Expected: FAIL — `ImportError` (`strategies` 모듈 없음)

- [ ] **Step 3: `autotrade2/strategies.py` 작성**

```python
"""후보 전략. 모두 그날 종가까지의 가격만 써서 날짜별 목표 비중을 낸다."""
import pandas as pd

from autotrade2.universe import BOND, CASH, KODEX200, RISK


def _empty(closes: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(0.0, index=closes.index, columns=closes.columns)


def hold(closes: pd.DataFrame, code: str) -> pd.DataFrame:
    w = _empty(closes)
    w[code] = 1.0
    return w


def trend(closes: pd.DataFrame, n: int) -> pd.DataFrame:
    """KODEX 200 종가가 n일 이동평균 위면 KODEX 200, 아니면 단기채권."""
    px = closes[KODEX200].ffill()
    on = (px > px.rolling(n).mean()).astype(float)
    w = _empty(closes)
    w[KODEX200] = on
    w[CASH] = 1.0 - on
    return w


def momentum(closes: pd.DataFrame, lookback_months: int, top_k: int) -> pd.DataFrame:
    """매월 마지막 거래일에 위험자산 수익률 상위 top_k개를 같은 비중으로 보유.

    단기채권보다 수익률이 낮은 자리와 빈 자리는 국고채10년으로 채운다.
    """
    px = closes.ffill()
    month_end = px.groupby(px.index.to_period("M")).tail(1)
    ret = month_end / month_end.shift(lookback_months) - 1
    slot = 1.0 / top_k
    rows = {}
    for day, r in ret.iterrows():
        w = pd.Series(0.0, index=closes.columns)
        floor = r[CASH] if pd.notna(r[CASH]) else 0.0
        ranked = r[RISK].dropna().sort_values(ascending=False).head(top_k)
        for code, value in ranked.items():
            w[code if value > floor else BOND] += slot
        w[BOND] += slot * (top_k - len(ranked))
        rows[day] = w
    monthly = pd.DataFrame(rows).T
    return monthly.reindex(closes.index).ffill().fillna(0.0)


def rsi(px: pd.Series, period: int = 2) -> pd.Series:
    """Wilder RSI."""
    d = px.diff()
    up = d.clip(lower=0).ewm(alpha=1 / period, adjust=False).mean()
    down = (-d.clip(upper=0)).ewm(alpha=1 / period, adjust=False).mean()
    return 100 - 100 / (1 + up / down)


def rebound(closes: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """200일 이동평균 위에서 RSI(2)가 threshold 아래면 매수, 종가가 5일 이동평균 위면 매도.

    보유하지 않는 동안은 현금(비중 0)이다.
    """
    px = closes[KODEX200].ffill()
    enter = (px > px.rolling(200).mean()) & (rsi(px) < threshold)
    leave = px > px.rolling(5).mean()
    holding = False
    state = []
    for e, x in zip(enter, leave):
        if not holding and e:
            holding = True
        elif holding and x:
            holding = False
        state.append(1.0 if holding else 0.0)
    w = _empty(closes)
    w[KODEX200] = state
    return w
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_strategies.py -q`
Expected: `8 passed`

---

### Task 5: 검증과 합격 판정

**Files:**
- Create: `autotrade2/validate.py`
- Test: `tests/test_validate.py`

**Interfaces:**
- Consumes: `backtest.run`, `backtest.metrics`, `strategies.hold/trend/momentum/rebound`, `Costs`, `universe.CASH/KODEX200/TAXABLE`
- Produces:
  - `validate.SPLIT = "2020-01-01"`, `validate.MAX_MDD = 0.20`, `validate.GRIDS`, `validate.BUILDERS`
  - `validate.combos(grid) -> list[dict]`, `validate.neighbors(grid, params) -> list[dict]`
  - `validate.start_date(closes) -> Timestamp`
  - `validate.evaluate(weights, opens, closes, start, end, costs=Costs()) -> dict` (`backtest.metrics` 와 같은 키)
  - `validate.score(m) -> float`
  - `validate.select(family, opens, closes, start) -> (params, metrics)`
  - `validate.gate(family, opens, closes) -> dict` 키 `family, params, is, oos, checks, passed`. `checks` 의 키는 `beats_cash, mdd_ok, stress_ok, neighbors_ok`

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_validate.py`:
```python
import numpy as np
import pandas as pd
import pytest

from autotrade2 import validate
from autotrade2.universe import ETFS


@pytest.fixture(scope="module")
def panel():
    rng = np.random.default_rng(0)
    idx = pd.bdate_range("2012-01-02", "2022-12-30")
    closes = pd.DataFrame(
        {c: 10_000 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, len(idx)))) for c in ETFS},
        index=idx,
    )
    opens = closes.shift(1).fillna(10_000.0)
    return opens, closes


def test_combos():
    assert len(validate.combos(validate.GRIDS["momentum"])) == 6
    assert validate.combos(validate.GRIDS["trend"]) == [{"n": 60}, {"n": 120}, {"n": 200}]


def test_neighbors_step_one_parameter_at_a_time():
    grid = validate.GRIDS["momentum"]
    assert validate.neighbors(grid, {"lookback_months": 6, "top_k": 1}) == [
        {"lookback_months": 3, "top_k": 1},
        {"lookback_months": 12, "top_k": 1},
        {"lookback_months": 6, "top_k": 2},
    ]
    assert validate.neighbors(validate.GRIDS["trend"], {"n": 60}) == [{"n": 120}]


def test_score_prefers_return_per_drawdown():
    assert validate.score({"cagr": 0.1, "mdd": 0.1}) > validate.score({"cagr": 0.1, "mdd": 0.2})


def test_selection_ignores_confirmation_period(panel):
    opens, closes = panel
    start = validate.start_date(closes)
    base = validate.select("trend", opens, closes, start)
    opens2, closes2 = opens.copy(), closes.copy()
    opens2.loc[validate.SPLIT:] *= 3.0
    closes2.loc[validate.SPLIT:] *= 0.2
    assert validate.select("trend", opens2, closes2, start) == base


def test_gate_result_shape(panel):
    g = validate.gate("trend", *panel)
    assert set(g["checks"]) == {"beats_cash", "mdd_ok", "stress_ok", "neighbors_ok"}
    assert g["passed"] == all(g["checks"].values())
    assert g["params"] in validate.combos(validate.GRIDS["trend"])
    assert set(g["oos"]) == {"cagr", "mdd", "trades", "fees", "taxes"}
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_validate.py -q`
Expected: FAIL — `ImportError` (`validate` 모듈 없음)

- [ ] **Step 3: `autotrade2/validate.py` 작성**

```python
"""구간 분할, 조정값 선택, 합격 판정."""
import itertools

import pandas as pd

from autotrade2 import backtest, strategies
from autotrade2.costs import Costs
from autotrade2.universe import CASH, KODEX200, TAXABLE

SPLIT = "2020-01-01"       # 이 날부터 확인 구간
MAX_MDD = 0.20
STRESS_SLIPPAGE = 0.001    # 슬리피지 2배

# 검증 전에 고정한 후보와 조정값 범위. 결과를 보고 늘리지 않는다.
GRIDS = {
    "trend": {"n": [60, 120, 200]},
    "momentum": {"lookback_months": [3, 6, 12], "top_k": [1, 2]},
    "rebound": {"threshold": [5, 10, 15]},
}
BUILDERS = {
    "trend": strategies.trend,
    "momentum": strategies.momentum,
    "rebound": strategies.rebound,
}


def combos(grid: dict) -> list[dict]:
    return [dict(zip(grid, values)) for values in itertools.product(*grid.values())]


def neighbors(grid: dict, params: dict) -> list[dict]:
    """조정값 하나만 한 칸 옮긴 조합들."""
    out = []
    for key, values in grid.items():
        i = values.index(params[key])
        for j in (i - 1, i + 1):
            if 0 <= j < len(values):
                out.append({**params, key: values[j]})
    return out


def start_date(closes: pd.DataFrame) -> pd.Timestamp:
    """KODEX 200과 단기채권이 모두 거래된 첫날."""
    return closes[[KODEX200, CASH]].dropna().index[0]


def evaluate(weights, opens, closes, start, end, costs: Costs = Costs()) -> dict:
    result = backtest.run(weights.loc[start:end], opens, closes, costs, TAXABLE)
    return backtest.metrics(result)


def score(m: dict) -> float:
    return m["cagr"] / max(m["mdd"], 0.01)


def select(family: str, opens, closes, start) -> tuple[dict, dict]:
    """선택 구간 성적만으로 조정값 하나를 고른다."""
    end = pd.Timestamp(SPLIT) - pd.Timedelta(days=1)
    best = None
    for params in combos(GRIDS[family]):
        m = evaluate(BUILDERS[family](closes, **params), opens, closes, start, end)
        if best is None or score(m) > score(best[1]):
            best = (params, m)
    return best


def gate(family: str, opens, closes) -> dict:
    start = start_date(closes)
    split = pd.Timestamp(SPLIT)
    end = closes.index[-1]
    stress = Costs(slippage=STRESS_SLIPPAGE)
    build = BUILDERS[family]

    params, is_metrics = select(family, opens, closes, start)
    weights = build(closes, **params)
    oos = evaluate(weights, opens, closes, split, end)
    oos_stress = evaluate(weights, opens, closes, split, end, stress)

    cash_weights = strategies.hold(closes, CASH)
    cash = evaluate(cash_weights, opens, closes, split, end)
    cash_stress = evaluate(cash_weights, opens, closes, split, end, stress)

    checks = {
        "beats_cash": oos["cagr"] > cash["cagr"],
        "mdd_ok": oos["mdd"] <= MAX_MDD,
        "stress_ok": oos_stress["cagr"] > cash_stress["cagr"] and oos_stress["mdd"] <= MAX_MDD,
        "neighbors_ok": all(
            evaluate(build(closes, **p), opens, closes, split, end)["cagr"] > cash["cagr"]
            for p in neighbors(GRIDS[family], params)
        ),
    }
    return {
        "family": family,
        "params": params,
        "is": is_metrics,
        "oos": oos,
        "checks": checks,
        "passed": all(checks.values()),
    }
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_validate.py -q`
Expected: `5 passed`

---

### Task 6: 검증 실행 스크립트와 결과 보고서

**Files:**
- Create: `scripts/run_research.py`

**Interfaces:**
- Consumes: `data.load_panel`, `strategies.hold`, `validate` 전체, `universe.ETFS/KODEX200/CASH`
- Produces: `reports/research-YYYY-MM-DD.md` (표 두 개: 합격 판정, 전체 조정값 성적)

- [ ] **Step 1: `scripts/run_research.py` 작성**

```python
"""전 후보를 검증해 결과 표를 출력하고 reports/에 저장한다. 실행: python -m scripts.run_research"""
from datetime import date
from pathlib import Path

import pandas as pd

from autotrade2 import data, strategies, validate
from autotrade2.universe import CASH, ETFS, KODEX200

REPORT_DIR = Path(__file__).resolve().parent.parent / "reports"
CHECKS = ["beats_cash", "mdd_ok", "stress_ok", "neighbors_ok"]


def pct(x: float) -> str:
    return f"{x * 100:+.1f}%"


def perf(m: dict) -> list[str]:
    return [pct(m["cagr"]), pct(-m["mdd"])]


def line(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def main() -> None:
    opens, closes = data.load_panel(list(ETFS))
    start = validate.start_date(closes)
    split = pd.Timestamp(validate.SPLIT)
    is_end = split - pd.Timedelta(days=1)
    end = closes.index[-1]

    out = [
        f"# Research results ({date.today()})",
        "",
        f"- selection period: {start.date()} ~ {is_end.date()}",
        f"- confirmation period: {split.date()} ~ {end.date()}",
        "- costs: commission 0.015%, slippage 0.05%, gains tax 15.4% on taxable ETFs, capital 10,000,000",
        "",
        "## Gate",
        "",
        line(["strategy", "params", "sel CAGR", "sel MDD", "conf CAGR", "conf MDD",
              "conf trades", "conf fees", "conf taxes",
              "beats cash", "MDD<=20%", "2x slippage", "neighbors", "result"]),
        line(["---"] * 14),
    ]

    for name, code in (("hold KODEX 200", KODEX200), ("hold cash ETF", CASH)):
        w = strategies.hold(closes, code)
        m_is = validate.evaluate(w, opens, closes, start, is_end)
        m_oos = validate.evaluate(w, opens, closes, split, end)
        out.append(line([name, "-"] + perf(m_is) + perf(m_oos)
                        + [str(m_oos["trades"]), f"{m_oos['fees']:,.0f}", f"{m_oos['taxes']:,.0f}"]
                        + ["-"] * 5))

    for family in validate.GRIDS:
        g = validate.gate(family, opens, closes)
        oos = g["oos"]
        out.append(line([family, str(g["params"])] + perf(g["is"]) + perf(oos)
                        + [str(oos["trades"]), f"{oos['fees']:,.0f}", f"{oos['taxes']:,.0f}"]
                        + ["O" if g["checks"][k] else "X" for k in CHECKS]
                        + ["PASS" if g["passed"] else "FAIL"]))

    out += [
        "",
        "## All parameter combinations",
        "",
        line(["strategy", "params", "sel CAGR", "sel MDD", "conf CAGR", "conf MDD", "conf trades"]),
        line(["---"] * 7),
    ]
    for family, grid in validate.GRIDS.items():
        for params in validate.combos(grid):
            w = validate.BUILDERS[family](closes, **params)
            m_is = validate.evaluate(w, opens, closes, start, is_end)
            m_oos = validate.evaluate(w, opens, closes, split, end)
            out.append(line([family, str(params)] + perf(m_is) + perf(m_oos) + [str(m_oos["trades"])]))

    text = "\n".join(out) + "\n"
    REPORT_DIR.mkdir(exist_ok=True)
    path = REPORT_DIR / f"research-{date.today()}.md"
    path.write_text(text, encoding="utf-8")
    print(text)
    print(f"saved: {path}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: 전체 테스트 실행**

Run: `.\.venv\Scripts\python.exe -m pytest -q`
Expected: `34 passed`

- [ ] **Step 3: 검증 실행**

Run: `.\.venv\Scripts\python.exe -m scripts.run_research`
Expected: 표 두 개가 출력되고 마지막 줄에 `saved: ...\reports\research-2026-11-17.md`. 숫자가 어떻게 나오든 고치지 않는다. 출력 전문을 보고서에 그대로 붙인다.
