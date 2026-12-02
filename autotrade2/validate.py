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

# 2차 검증: 같은 전략에 변동성 기준 비중 조절을 씌운 후보
VOL_TARGETS = [0.10, 0.15, 0.20]


def _vol(builder):
    def build(closes, target_vol, **params):
        return strategies.vol_scaled(builder(closes, **params), closes, target_vol)

    return build


for _family in ("trend", "momentum", "rebound"):
    GRIDS[f"{_family}_vol"] = {**GRIDS[_family], "target_vol": VOL_TARGETS}
    BUILDERS[f"{_family}_vol"] = _vol(BUILDERS[_family])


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
