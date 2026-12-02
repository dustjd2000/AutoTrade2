"""후보 전략. 모두 그날 종가까지의 가격만 써서 날짜별 목표 비중을 낸다."""
import numpy as np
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


def vol_scaled(
    weights: pd.DataFrame, closes: pd.DataFrame, target_vol: float, window: int = 20
) -> pd.DataFrame:
    """최근 window일 포트폴리오 변동성(연환산)이 target_vol을 넘으면 비중을 비례해 줄인다.

    그날의 목표 비중으로 최근 window일을 보유했다고 가정해 변동성을 잰다.
    줄인 만큼은 현금이고, 비중을 1보다 키우지는 않는다.
    """
    rets = closes.ffill().pct_change().fillna(0.0).to_numpy()
    w = weights.to_numpy()
    scale = np.ones(len(w))
    for t in range(window, len(w)):
        vol = (rets[t - window + 1 : t + 1] @ w[t]).std() * np.sqrt(252)
        if vol > target_vol:
            scale[t] = target_vol / vol
    return weights.mul(scale, axis=0)
