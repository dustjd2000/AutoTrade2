import sys

from scripts import trade_day


def run_main(monkeypatch, argv, mode, budget=0):
    calls = []
    monkeypatch.setattr(trade_day.settings, "load", lambda: {"mode": mode, "live_budget": budget})
    monkeypatch.setattr(trade_day.runner, "run_today",
                        lambda dry_run, **kw: calls.append((dry_run, kw)) or "dry-run")
    monkeypatch.setattr(sys, "argv", ["trade_day"] + argv)
    trade_day.main()
    return calls


def test_live_settings_without_flag_place_no_orders(monkeypatch):
    assert run_main(monkeypatch, [], "live", 3_000_000) == []


def test_live_dry_run_needs_no_flag(monkeypatch):
    assert run_main(monkeypatch, ["--dry-run"], "live", 3_000_000) == [
        (True, {"mode": "live", "budget": 3_000_000})]


def test_live_flag_with_mock_settings_is_refused(monkeypatch):
    assert run_main(monkeypatch, ["--live"], "mock") == []


def test_live_flag_with_live_settings_runs(monkeypatch):
    assert run_main(monkeypatch, ["--live"], "live", 3_000_000) == [
        (False, {"mode": "live", "budget": 3_000_000})]


def test_mock_runs_without_flag_and_without_budget(monkeypatch):
    assert run_main(monkeypatch, [], "mock", 3_000_000) == [
        (False, {"mode": "mock", "budget": None})]
