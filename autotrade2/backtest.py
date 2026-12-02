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
