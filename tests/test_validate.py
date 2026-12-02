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


def test_vol_families_are_registered():
    assert len(validate.combos(validate.GRIDS["momentum_vol"])) == 18
    assert validate.GRIDS["trend_vol"] == {"n": [60, 120, 200], "target_vol": [0.10, 0.15, 0.20]}
    assert validate.neighbors(validate.GRIDS["trend_vol"], {"n": 60, "target_vol": 0.15}) == [
        {"n": 120, "target_vol": 0.15},
        {"n": 60, "target_vol": 0.10},
        {"n": 60, "target_vol": 0.20},
    ]


def test_gate_runs_for_vol_family(panel):
    g = validate.gate("trend_vol", *panel)
    assert g["params"] in validate.combos(validate.GRIDS["trend_vol"])
    assert g["passed"] == all(g["checks"].values())
