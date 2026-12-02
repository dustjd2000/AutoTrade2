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
