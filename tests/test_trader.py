import pandas as pd
import pytest

from autotrade2 import trader
from autotrade2.ledger import Ledger
from autotrade2.universe import CASH, ETFS, KODEX200

PRICES = {KODEX200: 80_000.0, CASH: 113_000.0}


class FakeBroker:
    """주문을 fill_ratio 만큼 즉시 체결하는 가짜 브로커."""

    def __init__(self, cash, holdings=None, fill_ratio=1.0):
        self._cash = float(cash)
        self._held = dict(holdings or {})
        self.fill_ratio = fill_ratio
        self.orders = []
        self.cancelled = []
        self._fills = {}

    def cash(self):
        return {"deposit": self._cash, "orderable": self._cash}

    def holdings(self):
        return {c: {"qty": q, "sellable": q, "avg_price": 0.0} for c, q in self._held.items() if q}

    def price(self, code):
        return PRICES[code]

    def _record(self, side, code, qty, price, fill_price):
        filled = int(qty * self.fill_ratio)
        ord_no = str(len(self.orders) + 1)
        self.orders.append((side, code, qty, price))
        self._fills[ord_no] = {"qty": filled, "price": fill_price}
        return ord_no, filled

    def sell_market(self, code, qty):
        ord_no, filled = self._record("sell", code, qty, None, PRICES[code])
        self._held[code] -= filled
        self._cash += filled * PRICES[code]
        return ord_no

    def buy_limit(self, code, qty, price):
        ord_no, filled = self._record("buy", code, qty, price, price)
        self._held[code] = self._held.get(code, 0) + filled
        self._cash -= filled * price
        return ord_no

    def fill(self, ord_no):
        return self._fills[ord_no]

    def cancel(self, ord_no, code):
        self.cancelled.append(ord_no)


@pytest.fixture
def ledger(tmp_path):
    led = Ledger(tmp_path / "ledger.db")
    yield led
    led.close()


def run(monkeypatch, target, broker, ledger, day="2026-11-18", dry_run=False):
    monkeypatch.setattr(trader, "target_weights", lambda closes: target)
    return trader.run_day(day, None, broker, ledger, dry_run=dry_run,
                          sleep=lambda s: None, log=lambda *a: None)


def test_limit_price_rounds_up_to_tick():
    assert trader.limit_price(80_000) == 80_240
    assert trader.limit_price(113_000) == 113_340


def test_target_weights_drops_zero_weights():
    idx = pd.bdate_range("2025-01-01", periods=200)
    closes = pd.DataFrame({c: 100.0 for c in ETFS}, index=idx)
    closes[KODEX200] = [100.0 + i for i in range(200)]
    assert trader.target_weights(closes) == {KODEX200: 1.0}


def test_first_run_buys_the_target(monkeypatch, ledger):
    broker = FakeBroker(10_000_000)
    assert run(monkeypatch, {KODEX200: 1.0}, broker, ledger) == "done"
    assert broker.orders == [("buy", KODEX200, 124, 80_240)]
    assert ledger.status("2026-11-18") == "done"
    assert ledger.last_target() == {KODEX200: 1.0}
    assert [r[:7] for r in ledger.orders("2026-11-18")] == [(KODEX200, "buy", 124, 80_240.0, "1", 124, 80_240.0)]


def test_unchanged_target_places_no_orders(monkeypatch, ledger):
    ledger.save_run("2026-11-17", {KODEX200: 1.0}, "done", 1.0)
    broker = FakeBroker(50_000, {KODEX200: 124})
    assert run(monkeypatch, {KODEX200: 1.0}, broker, ledger) == "unchanged"
    assert broker.orders == []
    assert ledger.status("2026-11-18") == "done"


def test_switch_sells_first_then_buys_with_the_proceeds(monkeypatch, ledger):
    ledger.save_run("2026-11-17", {KODEX200: 1.0}, "done", 1.0)
    broker = FakeBroker(0, {KODEX200: 100})
    assert run(monkeypatch, {CASH: 1.0}, broker, ledger) == "done"
    assert broker.orders == [("sell", KODEX200, 100, None), ("buy", CASH, 70, 113_340)]
    assert ledger.last_target() == {CASH: 1.0}


def test_partial_fill_cancels_and_marks_partial(monkeypatch, ledger):
    broker = FakeBroker(10_000_000, fill_ratio=0.5)
    assert run(monkeypatch, {KODEX200: 1.0}, broker, ledger) == "partial"
    assert broker.cancelled == ["1"]
    assert ledger.status("2026-11-18") == "partial"
    assert ledger.last_target() is None
    assert ledger.orders("2026-11-18")[0][5] == 62


def test_run_after_partial_trades_again_even_if_target_is_same(monkeypatch, ledger):
    ledger.save_run("2026-11-17", {KODEX200: 1.0}, "partial", 1.0)
    broker = FakeBroker(10_000_000)
    assert run(monkeypatch, {KODEX200: 1.0}, broker, ledger) == "done"
    assert len(broker.orders) == 1


def test_dry_run_places_no_orders_and_writes_nothing(monkeypatch, ledger):
    broker = FakeBroker(0, {KODEX200: 100})
    logged = []
    monkeypatch.setattr(trader, "target_weights", lambda closes: {CASH: 1.0})
    status = trader.run_day("2026-11-18", None, broker, ledger, dry_run=True,
                            sleep=lambda s: None, log=logged.append)
    assert status == "dry-run"
    assert broker.orders == []
    assert ledger.status("2026-11-18") is None
    text = "\n".join(logged)
    assert f"SELL {KODEX200} x100" in text
    assert f"BUY {CASH} x70" in text


def test_second_run_on_a_done_day_is_skipped(monkeypatch, ledger):
    broker = FakeBroker(10_000_000)
    run(monkeypatch, {KODEX200: 1.0}, broker, ledger)
    assert run(monkeypatch, {CASH: 1.0}, broker, ledger) == "skipped"
    assert len(broker.orders) == 1


def test_holdings_outside_the_universe_are_ignored(monkeypatch, ledger):
    broker = FakeBroker(10_000_000, {"005930": 10})
    assert run(monkeypatch, {KODEX200: 1.0}, broker, ledger) == "done"
    assert broker.orders == [("buy", KODEX200, 124, 80_240)]


def test_failed_cancel_does_not_abort_the_run(monkeypatch, ledger):
    from autotrade2.kiwoom import KiwoomError

    broker = FakeBroker(10_000_000, fill_ratio=0.5)

    def boom(ord_no, code):
        raise KiwoomError("already filled")

    broker.cancel = boom
    assert run(monkeypatch, {KODEX200: 1.0}, broker, ledger) == "partial"


def test_placed_order_is_in_the_ledger_even_if_the_fill_check_fails(monkeypatch, ledger):
    from autotrade2.kiwoom import KiwoomError

    broker = FakeBroker(10_000_000)

    def boom(ord_no):
        raise KiwoomError("fill check failed")

    broker.fill = boom
    with pytest.raises(KiwoomError):
        run(monkeypatch, {KODEX200: 1.0}, broker, ledger)
    assert broker.orders == [("buy", KODEX200, 124, 80_240)]
    assert [r[:7] for r in ledger.orders("2026-11-18")] == [(KODEX200, "buy", 124, 80_240.0, "1", 0, 0.0)]
    assert ledger.status("2026-11-18") is None


def test_budget_caps_what_is_invested(monkeypatch, ledger):
    broker = FakeBroker(10_000_000)
    monkeypatch.setattr(trader, "target_weights", lambda closes: {KODEX200: 1.0})
    status = trader.run_day("2026-11-18", None, broker, ledger, budget=3_000_000,
                            sleep=lambda s: None, log=lambda *a: None)
    assert status == "done"
    assert broker.orders == [("buy", KODEX200, 37, 80_240)]
    # 장부의 순자산은 한도가 아니라 계좌 전체다
    assert ledger.equity_curve() == [("2026-11-18", 9_991_120.0)]


def test_no_budget_means_the_whole_account(monkeypatch, ledger):
    broker = FakeBroker(10_000_000)
    monkeypatch.setattr(trader, "target_weights", lambda closes: {KODEX200: 1.0})
    trader.run_day("2026-11-18", None, broker, ledger, budget=None,
                   sleep=lambda s: None, log=lambda *a: None)
    assert broker.orders == [("buy", KODEX200, 124, 80_240)]


def test_commission_rate_changes_the_buy_quantity(monkeypatch, ledger):
    monkeypatch.setattr(trader, "target_weights", lambda closes: {CASH: 1.0})
    broker = FakeBroker(5_000_000)
    trader.run_day("2026-11-18", None, broker, ledger, commission=0.0035,
                   sleep=lambda s: None, log=lambda *a: None)
    assert broker.orders == [("buy", CASH, 43, 113_340)]


def test_default_commission_is_the_live_rate(monkeypatch, ledger):
    monkeypatch.setattr(trader, "target_weights", lambda closes: {CASH: 1.0})
    broker = FakeBroker(5_000_000)
    trader.run_day("2026-11-18", None, broker, ledger,
                   sleep=lambda s: None, log=lambda *a: None)
    assert broker.orders == [("buy", CASH, 44, 113_340)]
