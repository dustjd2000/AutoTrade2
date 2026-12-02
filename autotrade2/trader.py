"""하루 한 번의 리밸런싱: 목표 비중 → 매도 → 체결 확인 → 매수 → 장부 기록."""
import math
import time

from autotrade2 import config, rebalance
from autotrade2.kiwoom import KiwoomError
from autotrade2.universe import ETFS
from autotrade2.validate import BUILDERS

TICK = 5               # 2,000원 이상 ETF의 호가 단위
LIMIT_PREMIUM = 0.003  # 매수 지정가를 현재가보다 이만큼 높게 낸다


def limit_price(price: float) -> int:
    # round: 부동소수점 오차로 한 틱 더 올라가는 것을 막는다
    return math.ceil(round(price * (1 + LIMIT_PREMIUM) / TICK, 6)) * TICK


def target_weights(closes) -> dict:
    """closes의 마지막 날 종가 기준 목표 비중. 비중 0인 종목은 뺀다."""
    name, params = config.STRATEGY
    row = BUILDERS[name](closes, **params).iloc[-1]
    return {code: float(w) for code, w in row.items() if w > 0}


def _wait_fill(broker, ord_no: str, qty: int, sleep) -> dict:
    fill = {"qty": 0, "price": 0.0}
    for _ in range(config.FILL_POLLS):
        sleep(config.FILL_POLL_SECONDS)
        fill = broker.fill(ord_no)
        if fill["qty"] >= qty:
            break
    return fill


def _settle(broker, ledger, day, code, side, qty, price, ord_no, sleep, log) -> int:
    """주문을 장부에 적고 체결을 기다려 갱신한다. 체결 수량을 돌려주고 남은 수량은 취소한다."""
    # 체결 확인이 실패해도 낸 주문이 장부에 남도록 먼저 적는다
    order_id = ledger.add_order(day, code, side, qty, price, ord_no, 0, 0.0)
    fill = _wait_fill(broker, ord_no, qty, sleep)
    ledger.set_fill(order_id, fill["qty"], fill["price"])
    if fill["qty"] < qty:
        log(f"{side.upper()} {code}: filled {fill['qty']}/{qty}, cancelling the rest")
        try:
            broker.cancel(ord_no, code)
        except KiwoomError as e:
            log(f"cancel failed: {e}")
    return fill["qty"]


def run_day(day: str, closes, broker, ledger, dry_run=False, sleep=time.sleep, log=print,
            budget=None, commission=config.COMMISSION) -> str:
    if ledger.status(day) == "done":
        log(f"{day}: already done")
        return "skipped"

    target = target_weights(closes)
    held = {c: h for c, h in broker.holdings().items() if c in ETFS}
    shares = {c: h["qty"] for c, h in held.items()}
    prices = {c: broker.price(c) for c in sorted(set(target) | set(shares))}
    cash = broker.cash()
    equity = cash["deposit"] + sum(q * prices[c] for c, q in shares.items())
    # 운용 한도: 순자산이 한도보다 크면 한도만큼만 투입한다. 장부의 순자산은 계좌 전체다
    total = min(equity, budget) if budget else equity
    log(f"{day}: target={target} holdings={shares} equity={equity:,.0f}"
        + (f" budget={total:,.0f}" if budget else ""))

    if target == ledger.last_target():
        log("target unchanged: no orders")
        if dry_run:
            return "dry-run"
        ledger.save_run(day, target, "done", equity)
        return "unchanged"

    complete = True
    orderable = cash["orderable"]

    for code, qty in rebalance.sells(target, shares, prices, total, config.BAND).items():
        qty = min(qty, held[code]["sellable"])
        if qty <= 0:
            complete = False
            continue
        log(f"SELL {code} x{qty} market")
        if dry_run:
            shares[code] -= qty
            orderable += qty * prices[code]
            continue
        ord_no = broker.sell_market(code, qty)
        filled = _settle(broker, ledger, day, code, "sell", qty, None, ord_no, sleep, log)
        shares[code] -= filled
        complete = complete and filled == qty

    if not dry_run:
        orderable = broker.cash()["orderable"]

    limits = {c: limit_price(prices[c]) for c in target}
    plan = rebalance.buys(target, shares, limits, total, orderable, config.BAND, commission)
    for code, qty in plan.items():
        log(f"BUY {code} x{qty} limit {limits[code]}")
        if dry_run:
            continue
        ord_no = broker.buy_limit(code, qty, limits[code])
        filled = _settle(broker, ledger, day, code, "buy", qty, limits[code], ord_no, sleep, log)
        complete = complete and filled == qty

    if dry_run:
        return "dry-run"

    after = {c: h["qty"] for c, h in broker.holdings().items() if c in ETFS}
    equity = broker.cash()["deposit"] + sum(q * prices.get(c, 0.0) for c, q in after.items())
    status = "done" if complete else "partial"
    ledger.save_run(day, target, status, equity)
    log(f"{day}: {status}, equity={equity:,.0f}")
    return status
