import sys

from autotrade2.ledger import Ledger
from scripts import trade_day


def run_main(monkeypatch, argv, mode, budget=0, ledger_path=None):
    calls = []
    monkeypatch.setattr(trade_day, "path_for", lambda mode: ledger_path)
    monkeypatch.setattr(trade_day.settings, "load", lambda: {"mode": mode, "live_budget": budget})
    monkeypatch.setattr(trade_day.runner, "run_today",
                        lambda dry_run, log=None, **kw: calls.append((dry_run, kw)) or "dry-run")
    monkeypatch.setattr(sys, "argv", ["trade_day"] + argv)
    trade_day.main()
    return calls


def test_live_settings_without_flag_place_no_orders(monkeypatch, tmp_path):
    assert run_main(monkeypatch, [], "live", 3_000_000, tmp_path / "l.db") == []


def test_live_dry_run_needs_no_flag(monkeypatch, tmp_path):
    assert run_main(monkeypatch, ["--dry-run"], "live", 3_000_000, tmp_path / "l.db") == [
        (True, {"mode": "live", "budget": 3_000_000})]


def test_live_flag_with_mock_settings_is_refused(monkeypatch, tmp_path):
    assert run_main(monkeypatch, ["--live"], "mock", 0, tmp_path / "l.db") == []


def test_live_flag_with_live_settings_runs(monkeypatch, tmp_path):
    assert run_main(monkeypatch, ["--live"], "live", 3_000_000, tmp_path / "l.db") == [
        (False, {"mode": "live", "budget": 3_000_000})]


def test_mock_runs_without_flag_and_without_budget(monkeypatch, tmp_path):
    assert run_main(monkeypatch, [], "mock", 3_000_000, tmp_path / "l.db") == [
        (False, {"mode": "mock", "budget": None})]


def test_log_lines_are_saved_to_the_ledger(monkeypatch, tmp_path):
    path = tmp_path / "l.db"
    run_main(monkeypatch, ["--dry-run"], "mock", 0, path)
    led = Ledger(path)
    try:
        texts = [t for _, t in led.logs(led.db.execute("SELECT date('now','localtime')").fetchone()[0])]
    finally:
        led.close()
    assert texts == ["mode: mock", "result: dry-run"]
