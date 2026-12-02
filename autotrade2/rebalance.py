"""목표 비중을 매도·매수 수량으로 바꾼다. 규칙은 백테스터(backtest.run)와 같다."""
import math


def sells(target: dict, shares: dict, prices: dict, total: float, band: float) -> dict[str, int]:
    """목표 비중 0인 종목은 전량, 나머지는 차이가 band 이상일 때만 판다."""
    out = {}
    for code, held in shares.items():
        if held == 0:
            continue
        weight = target.get(code, 0.0)
        diff = weight * total - held * prices[code]
        if weight == 0:
            qty = held
        elif diff <= -band * total:
            qty = min(held, math.floor(-diff / prices[code]))
        else:
            continue
        if qty > 0:
            out[code] = qty
    return out


def buys(
    target: dict, shares: dict, prices: dict, total: float, cash: float, band: float, fee: float
) -> dict[str, int]:
    """차이가 band 이상인 종목을 남은 현금 안에서 정수 수량으로 산다."""
    out = {}
    for code, weight in target.items():
        diff = weight * total - shares.get(code, 0) * prices[code]
        if diff < band * total:
            continue
        unit = prices[code] * (1 + fee)
        qty = math.floor(min(diff, cash) / unit)
        if qty > 0:
            out[code] = qty
            cash -= qty * unit
    return out
