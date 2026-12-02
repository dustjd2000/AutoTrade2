from autotrade2 import rebalance


def test_sells_everything_when_target_is_zero():
    assert rebalance.sells({}, {"A": 10}, {"A": 100.0}, 1000.0, 0.05) == {"A": 10}


def test_sells_down_to_target():
    assert rebalance.sells({"A": 0.5}, {"A": 100}, {"A": 10.0}, 1000.0, 0.05) == {"A": 50}


def test_no_sell_within_band():
    assert rebalance.sells({"A": 0.97}, {"A": 100}, {"A": 10.0}, 1000.0, 0.05) == {}


def test_no_sell_when_nothing_held():
    assert rebalance.sells({"A": 1.0}, {}, {"A": 10.0}, 1000.0, 0.05) == {}


def test_buys_integer_quantity_within_cash():
    out = rebalance.buys({"A": 1.0}, {}, {"A": 33.0165}, 1000.0, 1000.0, 0.05, 0.00015)
    assert out == {"A": 30}


def test_no_buy_within_band():
    assert rebalance.buys({"A": 1.0}, {"A": 97}, {"A": 10.0}, 1000.0, 30.0, 0.05, 0.0) == {}


def test_buys_share_the_cash_in_order():
    out = rebalance.buys({"A": 0.5, "B": 0.5}, {}, {"A": 10.0, "B": 10.0}, 1000.0, 700.0, 0.05, 0.0)
    assert out == {"A": 50, "B": 20}


def test_buy_is_skipped_when_cash_is_too_small():
    assert rebalance.buys({"A": 1.0}, {}, {"A": 10.0}, 1000.0, 5.0, 0.05, 0.0) == {}
