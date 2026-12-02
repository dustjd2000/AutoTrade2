import sqlite3
from datetime import datetime

import pytest

from autotrade2.ledger import Ledger


@pytest.fixture
def ledger(tmp_path):
    led = Ledger(tmp_path / "sub" / "ledger.db")
    yield led
    led.close()


def test_empty_ledger(ledger):
    assert ledger.status("2026-11-18") is None
    assert ledger.last_target() is None
    assert ledger.equity_curve() == []


def test_save_and_read_run(ledger):
    ledger.save_run("2026-11-18", {"069500": 0.4}, "done", 10_000_000.0)
    assert ledger.status("2026-11-18") == "done"
    assert ledger.last_target() == {"069500": 0.4}
    assert ledger.equity_curve() == [("2026-11-18", 10_000_000.0)]


def test_last_target_is_none_after_partial_run(ledger):
    ledger.save_run("2026-11-18", {"069500": 1.0}, "done", 1.0)
    ledger.save_run("2026-11-19", {"153130": 1.0}, "partial", 1.0)
    assert ledger.last_target() is None


def test_same_day_is_overwritten(ledger):
    ledger.save_run("2026-11-18", {"069500": 1.0}, "partial", 1.0)
    ledger.save_run("2026-11-18", {"069500": 1.0}, "done", 2.0)
    assert ledger.equity_curve() == [("2026-11-18", 2.0)]


def test_orders(ledger):
    ledger.add_order("2026-11-18", "069500", "sell", 10, None, "0000123", 10, 79950.0)
    ledger.add_order("2026-11-18", "153130", "buy", 7, 113340.0, "0000124", 5, 113300.0)
    rows = ledger.orders("2026-11-18")
    assert [r[:7] for r in rows] == [
        ("069500", "sell", 10, None, "0000123", 10, 79950.0),
        ("153130", "buy", 7, 113340.0, "0000124", 5, 113300.0),
    ]
    assert ledger.orders("2026-11-19") == []


def test_data_survives_reopen(tmp_path):
    path = tmp_path / "ledger.db"
    first = Ledger(path)
    first.save_run("2026-11-18", {"069500": 1.0}, "done", 5.0)
    first.close()
    second = Ledger(path)
    assert second.last_target() == {"069500": 1.0}
    second.close()


def test_last_run(ledger):
    assert ledger.last_run() is None
    ledger.save_run("2026-11-18", {"069500": 1.0}, "done", 5.0)
    ledger.save_run("2026-11-19", {"069500": 1.0}, "partial", 6.0)
    assert ledger.last_run() == ("2026-11-19", "partial", 6.0)


def test_all_orders_newest_first(ledger):
    ledger.add_order("2026-11-18", "069500", "sell", 10, None, "0000123", 10, 79950.0)
    ledger.add_order("2026-11-19", "153130", "buy", 7, 113340.0, "0000124", 5, 113300.0)
    assert [r[:7] for r in ledger.all_orders()] == [
        ("2026-11-19", "153130", "buy", 7, 113340.0, 5, 113300.0),
        ("2026-11-18", "069500", "sell", 10, None, 10, 79950.0),
    ]


def test_order_is_recorded_first_and_filled_later(ledger):
    order_id = ledger.add_order("2026-11-18", "069500", "buy", 10, 80240.0, "0000123", 0, 0.0)
    assert ledger.orders("2026-11-18")[0][:7] == ("069500", "buy", 10, 80240.0, "0000123", 0, 0.0)
    ledger.set_fill(order_id, 10, 80200.0)
    assert ledger.orders("2026-11-18")[0][:7] == ("069500", "buy", 10, 80240.0, "0000123", 10, 80200.0)


def test_set_fill_touches_only_its_own_row(ledger):
    first = ledger.add_order("2026-11-18", "069500", "sell", 10, None, "0000123", 0, 0.0)
    second = ledger.add_order("2026-11-18", "153130", "buy", 7, 113340.0, "0000124", 0, 0.0)
    assert first != second
    ledger.set_fill(second, 7, 113300.0)
    assert [r[:7] for r in ledger.orders("2026-11-18")] == [
        ("069500", "sell", 10, None, "0000123", 0, 0.0),
        ("153130", "buy", 7, 113340.0, "0000124", 7, 113300.0),
    ]


def test_ledger_paths_are_split_by_mode():
    from autotrade2 import ledger as ledger_module

    assert ledger_module.path_for("mock") == ledger_module.LEDGER_PATH
    assert ledger_module.path_for("live").name == "ledger_live.db"
    assert ledger_module.path_for("live").parent == ledger_module.LEDGER_PATH.parent


def test_add_order_records_time(ledger):
    ledger.add_order("2026-11-18", "069500", "buy", 1, None, "1", 0, 0.0)
    ts = ledger.orders("2026-11-18")[0][7]
    assert datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
    assert ledger.all_orders()[0][7] == ts


def test_logs_round_trip_and_day_filter(ledger):
    ledger.add_log("first", "2026-11-18 09:10:01")
    ledger.add_log("second", "2026-11-18 09:10:02")
    ledger.add_log("next day", "2026-11-19 09:10:03")
    assert ledger.logs("2026-11-18") == [
        ("2026-11-18 09:10:01", "first"), ("2026-11-18 09:10:02", "second")]
    assert ledger.logs("2026-11-20") == []
    ledger.add_log("now")
    assert ledger.logs(datetime.now().date().isoformat())[-1][1] == "now"


def test_old_ledger_without_ts_is_migrated(tmp_path):
    path = tmp_path / "old.db"
    raw = sqlite3.connect(path)
    raw.executescript("""
        CREATE TABLE orders (id INTEGER PRIMARY KEY, day TEXT NOT NULL, code TEXT NOT NULL,
            side TEXT NOT NULL, qty INTEGER NOT NULL, price REAL, ord_no TEXT NOT NULL,
            filled_qty INTEGER NOT NULL, fill_price REAL NOT NULL);
        INSERT INTO orders (day, code, side, qty, price, ord_no, filled_qty, fill_price)
            VALUES ('2026-11-18', '069500', 'buy', 3, NULL, '9', 3, 80000.0);
    """)
    raw.commit()
    raw.close()
    led = Ledger(path)
    try:
        assert "ts" in [c[1] for c in led.db.execute("PRAGMA table_info(orders)")]
        assert led.orders("2026-11-18") == [("069500", "buy", 3, None, "9", 3, 80000.0, None)]
        assert led.all_orders() == [("2026-11-18", "069500", "buy", 3, None, 3, 80000.0, None)]
        led.add_log("works")
    finally:
        led.close()
