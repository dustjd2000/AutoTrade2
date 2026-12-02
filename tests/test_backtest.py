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
