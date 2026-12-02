import numpy as np
import pandas as pd
import pytest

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


def volatile_panel():
    """앞 30일은 매일 +0.1%로 잔잔하고, 뒤 30일은 +5% / -5%를 번갈아 간다."""
    steps = [1.001] * 30 + [1.05, 0.95] * 15
    px = 100.0 * np.cumprod(steps)
    return pd.DataFrame({"A": px, "B": 100.0}, index=pd.bdate_range("2024-01-01", periods=60))


def test_vol_scaled_keeps_calm_period_and_cuts_volatile_period():
    closes = volatile_panel()
    w = strategies.vol_scaled(strategies.hold(closes, "A"), closes, target_vol=0.15)
    assert w["A"].iloc[25] == 1.0
    realized = closes["A"].pct_change().iloc[-20:].std(ddof=0) * 252 ** 0.5
    assert w["A"].iloc[-1] == pytest.approx(0.15 / realized)
    assert w["A"].iloc[-1] < 0.3
    assert (w["A"] <= 1.0).all()
    assert (w["B"] == 0.0).all()


def test_vol_scaled_uses_only_past_prices():
    closes = volatile_panel()
    base = strategies.vol_scaled(strategies.hold(closes, "A"), closes, target_vol=0.15)
    changed = closes.copy()
    changed.iloc[45:] *= 2.0
    again = strategies.vol_scaled(strategies.hold(changed, "A"), changed, target_vol=0.15)
    pd.testing.assert_frame_equal(again.iloc[:45], base.iloc[:45])
