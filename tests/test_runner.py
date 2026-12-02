from datetime import date
from datetime import time as clock

import pandas as pd
import pytest

from autotrade2 import runner
from autotrade2.universe import ETFS, KODEX200

TUESDAY = date(2026, 11, 17)
SATURDAY = date(2026, 11, 14)


class Source:
    """가짜 데이터 소스. 마지막 봉 날짜를 정할 수 있다."""

    def __init__(self, last_day):
        self.fetched = []
        idx = pd.bdate_range(end=last_day, periods=5)
        self.closes = pd.DataFrame({c: 100.0 for c in ETFS}, index=idx)

    def fetch(self, code):
        self.fetched.append(code)
        return "frame"

    def save(self, code, df):
        pass

    def load_panel(self, codes):
        return None, self.closes


def load(today, now, source):
    logs = []
    closes = runner.load_closes(today, now, logs.append, fetch=source.fetch, save=source.save,
                                load_panel=source.load_panel, sleep=lambda s: None)
    return closes, logs


def test_weekend_does_nothing():
    source = Source(TUESDAY)
    closes, logs = load(SATURDAY, clock(10, 0), source)
    assert closes is None
    assert source.fetched == []
    assert "weekend" in logs[0]


def test_too_early_does_nothing():
    source = Source(TUESDAY)
    closes, logs = load(TUESDAY, clock(9, 4), source)
    assert closes is None
    assert source.fetched == []
    assert "too early" in logs[0]


def test_no_bar_for_today_means_market_closed():
    source = Source(date(2026, 11, 16))
    closes, logs = load(TUESDAY, clock(10, 0), source)
    assert closes is None
    assert source.fetched == list(ETFS)
    assert "market closed" in logs[0]


def test_todays_bar_is_dropped_from_the_signal_data():
    source = Source(TUESDAY)
    closes, logs = load(TUESDAY, clock(10, 0), source)
    assert closes.index[-1].date() == date(2026, 11, 16)
    assert len(closes) == 4
    assert logs == []


def test_keys_present_and_save(tmp_path):
    key_dir = tmp_path / "env"
    assert runner.keys_present(key_dir) is False
    runner.save_keys(" app ", "secret\n", key_dir)
    assert runner.keys_present(key_dir) is True
    assert (key_dir / "모의투자_appkey.txt").read_text(encoding="utf-8") == "app"
    assert (key_dir / "모의투자_secretkey.txt").read_text(encoding="utf-8") == "secret"


def test_save_keys_rejects_empty_values(tmp_path):
    with pytest.raises(ValueError):
        runner.save_keys("app", "   ", tmp_path)
    assert runner.keys_present(tmp_path) is False


class Broker:
    def cash(self):
        return {"deposit": 1_000_000.0, "orderable": 900_000.0}

    def holdings(self):
        return {
            KODEX200: {"qty": 10, "sellable": 10, "avg_price": 78_000.0},
            "005930": {"qty": 5, "sellable": 5, "avg_price": 70_000.0},
        }

    def price(self, code):
        assert code == KODEX200  # 대상 밖 종목은 조회하지 않는다
        return 80_000.0


def test_snapshot_values_universe_holdings_only():
    snap = runner.snapshot(Broker())
    assert snap["deposit"] == 1_000_000.0
    assert snap["orderable"] == 900_000.0
    assert snap["equity"] == 1_800_000.0
    assert snap["holdings"] == [{
        "code": KODEX200, "name": "KODEX 200", "qty": 10,
        "avg_price": 78_000.0, "price": 80_000.0, "value": 800_000.0,
    }]


def test_keys_are_kept_per_mode(tmp_path):
    runner.save_keys("live-app", "live-secret", tmp_path, "live")
    assert runner.keys_present(tmp_path, "live") is True
    assert runner.keys_present(tmp_path, "mock") is False
    assert (tmp_path / "kiwoom_appkey.txt").read_text(encoding="utf-8") == "live-app"


def test_live_run_without_budget_stops_before_any_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("must not fetch data or connect")

    monkeypatch.setattr(runner, "load_closes", forbidden)
    monkeypatch.setattr(runner.kiwoom, "Kiwoom", forbidden)
    for budget in (0, None):
        with pytest.raises(ValueError):
            runner.run_today(True, log=lambda *a: None, mode="live", budget=budget)


class FakeKiwoom(Broker):
    made = []

    def __init__(self, appkey, secretkey, mode="mock"):
        FakeKiwoom.made.append((appkey, secretkey, mode))


def test_check_uses_the_chosen_mode(tmp_path, monkeypatch):
    runner.save_keys("live-app", "live-secret", tmp_path, "live")
    FakeKiwoom.made.clear()
    monkeypatch.setattr(runner.kiwoom, "Kiwoom", FakeKiwoom)
    snap = runner.check(lambda *a: None, mode="live", key_dir=tmp_path)
    assert FakeKiwoom.made == [("live-app", "live-secret", "live")]
    assert snap["equity"] == 1_800_000.0


def test_check_uses_the_given_broker_without_reading_keys(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("must not read keys or build a broker")

    monkeypatch.setattr(runner.kiwoom, "Kiwoom", forbidden)
    snap = runner.check(lambda *a: None, mode="live", key_dir=tmp_path, broker=Broker())
    assert snap["equity"] == 1_800_000.0


def test_run_today_wires_mode_budget_and_ledger(tmp_path, monkeypatch):
    runner.save_keys("live-app", "live-secret", tmp_path, "live")
    FakeKiwoom.made.clear()
    seen = {}

    class FakeLedger:
        def __init__(self, path):
            seen["ledger"] = path

        def close(self):
            seen["closed"] = True

    def fake_run_day(day, closes, broker, ledger, dry_run, log, budget, commission):
        seen.update(closes=closes, dry_run=dry_run, budget=budget, commission=commission)
        return "dry-run"

    monkeypatch.setattr(runner, "load_closes", lambda today, now, log: "CLOSES")
    monkeypatch.setattr(runner.kiwoom, "Kiwoom", FakeKiwoom)
    monkeypatch.setattr(runner, "Ledger", FakeLedger)
    monkeypatch.setattr(runner.trader, "run_day", fake_run_day)

    result = runner.run_today(True, log=lambda *a: None, mode="live", budget=3_000_000,
                              key_dir=tmp_path)
    assert result == "dry-run"
    assert FakeKiwoom.made == [("live-app", "live-secret", "live")]
    assert seen["ledger"].name == "ledger_live.db"
    assert seen["closes"] == "CLOSES"
    assert seen["dry_run"] is True
    assert seen["budget"] == 3_000_000
    assert seen["commission"] == 0.00015
    assert seen["closed"] is True


def test_mock_run_uses_the_mock_commission(tmp_path, monkeypatch):
    runner.save_keys("app", "secret", tmp_path, "mock")
    FakeKiwoom.made.clear()
    seen = {}

    class FakeLedger:
        def __init__(self, path):
            pass

        def close(self):
            pass

    def fake_run_day(day, closes, broker, ledger, dry_run, log, budget, commission):
        seen.update(budget=budget, commission=commission)
        return "dry-run"

    monkeypatch.setattr(runner, "load_closes", lambda today, now, log: "CLOSES")
    monkeypatch.setattr(runner.kiwoom, "Kiwoom", FakeKiwoom)
    monkeypatch.setattr(runner, "Ledger", FakeLedger)
    monkeypatch.setattr(runner.trader, "run_day", fake_run_day)

    runner.run_today(True, log=lambda *a: None, mode="mock", key_dir=tmp_path)
    assert seen == {"budget": None, "commission": 0.0035}
