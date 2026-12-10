import time
import tkinter as tk
from datetime import date, datetime

import pytest

from autotrade2 import kiwoom, mailer, runner, settings, ui
from autotrade2.ledger import Ledger


def test_chart_points_scale_into_the_canvas():
    pts = ui.chart_points([100.0, 200.0, 150.0], width=220, height=120, pad=10)
    assert pts == [(10.0, 110.0), (110.0, 10.0), (210.0, 60.0)]


def test_chart_points_need_two_values():
    assert ui.chart_points([100.0], 220, 120) == []
    assert ui.chart_points([], 220, 120) == []


def test_chart_points_flat_series_does_not_divide_by_zero():
    pts = ui.chart_points([5.0, 5.0], width=220, height=120, pad=10)
    assert pts == [(10.0, 110.0), (210.0, 110.0)]


def test_pnl_lines_profit():
    hist = [("2026-12-02", 4508420.0), ("2026-12-09", 4510110.0), ("2026-12-10", 4510890.0)]
    assert ui.pnl_lines(hist) == [
        ("누적 +2,470원 (+0.05%)  · 2026-12-02 4,508,420원 → 2026-12-10 4,510,890원", ui.PROFIT_COLOR),
        ("전일 대비 +780원 (+0.02%)", ui.PROFIT_COLOR),
    ]


def test_pnl_lines_loss():
    hist = [("2026-12-01", 1000000.0), ("2026-12-02", 990000.0)]
    lines = ui.pnl_lines(hist)
    assert lines[0] == ("누적 -10,000원 (-1.00%)  · 2026-12-01 1,000,000원 → 2026-12-02 990,000원", ui.LOSS_COLOR)
    assert lines[1] == ("전일 대비 -10,000원 (-1.00%)", ui.LOSS_COLOR)


def test_pnl_lines_flat():
    lines = ui.pnl_lines([("2026-12-01", 1000000.0), ("2026-12-02", 1000000.0)])
    assert lines[0][0].startswith("누적 0원 (0.00%)")
    assert lines[1] == ("전일 대비 0원 (0.00%)", ui.FLAT_COLOR)
    assert lines[0][1] == ui.FLAT_COLOR


def test_pnl_lines_need_two_days():
    assert ui.pnl_lines([]) == []
    assert ui.pnl_lines([("2026-12-01", 1000000.0)]) == []


def test_pnl_lines_colors_are_independent():
    hist = [("2026-12-01", 1000.0), ("2026-12-02", 1200.0), ("2026-12-03", 1100.0)]
    lines = ui.pnl_lines(hist)
    assert lines[0][1] == ui.PROFIT_COLOR
    assert lines[1][1] == ui.LOSS_COLOR


@pytest.fixture
def root():
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("no display available")
    r.withdraw()
    yield r
    r.destroy()


def make_app(root, tmp_path, auto_refresh=False):
    return ui.App(root, ledger_path=tmp_path / "ledger.db", key_dir=tmp_path / "env",
                  settings_path=tmp_path / "settings.json", auto_refresh=auto_refresh)


def save_keys(tmp_path, mode):
    runner.save_keys("app", "secret", tmp_path / "env", mode)


def capture(monkeypatch, name):
    shown = []
    monkeypatch.setattr(ui.messagebox, name, lambda *a, **k: shown.append(a))
    return shown


def wait_idle(root, app):
    end = time.time() + 5
    while app.busy and time.time() < end:
        root.update()
        time.sleep(0.02)
    root.update()


def test_app_shows_ledger_without_calling_the_server(root, tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("the server must not be called on startup")

    monkeypatch.setattr(ui.runner, "check", forbidden)
    monkeypatch.setattr(ui.runner, "run_today", forbidden)

    led = Ledger(tmp_path / "ledger.db")
    led.save_run("2026-11-18", {"069500": 1.0}, "done", 10_000_000.0)
    led.save_run("2026-11-19", {"069500": 1.0}, "partial", 10_100_000.0)
    led.add_order("2026-11-18", "069500", "buy", 124, 80_240.0, "1", 124, 80_240.0)
    led.close()

    app = make_app(root, tmp_path)
    assert "2026-11-19" in app.run_var.get()
    assert "부분 완료" in app.run_var.get()
    rows = app.orders_table.get_children()
    assert len(rows) == 1
    assert app.orders_table.item(rows[0])["values"][3] == "매수"
    assert app.orders_table.item(rows[0])["values"][1] != ""
    assert app.curve == [10_000_000.0, 10_100_000.0]


def test_log_is_saved_and_reloaded_on_restart(root, tmp_path):
    app = make_app(root, tmp_path)
    app.log("hello ledger")
    assert "hello ledger" in app.log_box.get("1.0", "end")
    book = Ledger(app.ledger_path())
    try:
        assert [t for _, t in book.logs(date.today().isoformat())] == ["hello ledger"]
    finally:
        book.close()
    again = make_app(root, tmp_path)
    shown = again.log_box.get("1.0", "end")
    assert "hello ledger" in shown
    assert shown.count("hello ledger") == 1


def test_order_table_shows_order_time(root, tmp_path):
    led = Ledger(tmp_path / "ledger.db")
    led.add_order("2026-11-18", "069500", "buy", 1, None, "1", 1, 80_000.0)
    led.db.execute("UPDATE orders SET ts = '2026-11-18 09:10:31'")
    led.add_order("2026-11-19", "069500", "buy", 1, None, "2", 1, 80_000.0)
    led.db.execute("UPDATE orders SET ts = NULL WHERE ord_no = '2'")
    led.db.commit()
    led.close()
    app = make_app(root, tmp_path)
    times = [app.orders_table.item(r)["values"][1] for r in app.orders_table.get_children()]
    assert times == ["-", "09:10:31"]


def test_app_shows_snapshot(root, tmp_path):
    app = make_app(root, tmp_path)
    app.show_snapshot({
        "deposit": 2_000_000.0, "orderable": 1_900_000.0, "equity": 10_000_000.0,
        "holdings": [{"code": "069500", "name": "KODEX 200", "qty": 100,
                      "avg_price": 78_000.0, "price": 80_000.0, "value": 8_000_000.0}],
    })
    assert "10,000,000" in app.account_var.get()
    rows = app.holdings_table.get_children()
    assert len(rows) == 1
    assert app.holdings_table.item(rows[0])["values"][-1] == "80.0%"


def test_action_without_keys_does_not_start(root, tmp_path, monkeypatch):
    shown = capture(monkeypatch, "showinfo")
    app = make_app(root, tmp_path)
    app.on_check()
    assert app.busy is False
    assert len(shown) == 1


def test_tabs_and_settings(root, tmp_path):
    app = make_app(root, tmp_path)
    titles = [app.tabs.tab(t, "text") for t in app.tabs.tabs()]
    assert titles == ["주식 정보", "주문 내역", "순자산 추이", "로그", "설정"]
    assert "120일" in app.strategy_text
    assert "목표 15%" in app.strategy_text
    assert "순자산의 5%" in app.strategy_text


def test_settings_show_mock_and_live_keys_separately(root, tmp_path):
    save_keys(tmp_path, "mock")
    app = make_app(root, tmp_path)
    assert "모의투자" in app.key_vars["mock"].get() and "있음" in app.key_vars["mock"].get()
    assert "실투자" in app.key_vars["live"].get() and "없음" in app.key_vars["live"].get()


def test_starts_in_mock_mode(root, tmp_path):
    app = make_app(root, tmp_path)
    assert app.mode == "mock"
    assert root.title() == "AutoTrade2 - 모의투자"
    assert app.trade_button.cget("text") == "지금 매매 실행 (모의)"
    assert app.banner.winfo_manager() == ""


def test_switch_to_live_is_refused_without_live_keys(root, tmp_path, monkeypatch):
    errors = capture(monkeypatch, "showerror")
    settings.save({"live_budget": 3_000_000}, tmp_path / "settings.json")
    app = make_app(root, tmp_path)
    app.mode_var.set("live")
    app.on_mode()
    assert app.mode == "mock"
    assert app.mode_var.get() == "mock"
    assert settings.load(tmp_path / "settings.json")["mode"] == "mock"
    assert len(errors) == 1


def test_switch_to_live_is_refused_without_budget(root, tmp_path, monkeypatch):
    errors = capture(monkeypatch, "showerror")
    save_keys(tmp_path, "live")
    app = make_app(root, tmp_path)
    app.mode_var.set("live")
    app.on_mode()
    assert app.mode == "mock"
    assert len(errors) == 1


def test_switch_to_live_needs_the_typed_word(root, tmp_path, monkeypatch):
    save_keys(tmp_path, "live")
    settings.save({"live_budget": 3_000_000}, tmp_path / "settings.json")
    app = make_app(root, tmp_path)
    answers = iter(["네", "실투자"])
    monkeypatch.setattr(ui.simpledialog, "askstring", lambda *a, **k: next(answers))

    app.mode_var.set("live")
    app.on_mode()
    assert app.mode == "mock"
    assert app.mode_var.get() == "mock"

    app.mode_var.set("live")
    app.on_mode()
    assert app.mode == "live"
    assert settings.load(tmp_path / "settings.json")["mode"] == "live"
    assert root.title() == "AutoTrade2 - 실투자"
    assert app.trade_button.cget("text") == "지금 매매 실행 (실투자)"
    assert app.banner.winfo_manager() == "pack"
    assert "3,000,000" in app.banner.cget("text")


def test_switch_back_to_mock_needs_no_confirmation(root, tmp_path, monkeypatch):
    settings.save({"mode": "live", "live_budget": 1_000_000}, tmp_path / "settings.json")

    def never(*args, **kwargs):
        raise AssertionError("no confirmation expected")

    monkeypatch.setattr(ui.simpledialog, "askstring", never)
    app = make_app(root, tmp_path)
    assert app.mode == "live"
    app.mode_var.set("mock")
    app.on_mode()
    assert app.mode == "mock"
    assert settings.load(tmp_path / "settings.json")["mode"] == "mock"
    assert app.banner.winfo_manager() == ""


def test_budget_is_saved_and_validated(root, tmp_path, monkeypatch):
    errors = capture(monkeypatch, "showerror")
    app = make_app(root, tmp_path)
    app.budget_var.set("3,000,000")
    app.on_budget()
    assert settings.load(tmp_path / "settings.json")["live_budget"] == 3_000_000
    app.budget_var.set("삼백만")
    app.on_budget()
    assert settings.load(tmp_path / "settings.json")["live_budget"] == 3_000_000
    assert len(errors) == 1


def test_live_budget_cannot_be_zeroed_while_live(root, tmp_path, monkeypatch):
    errors = capture(monkeypatch, "showerror")
    settings.save({"mode": "live", "live_budget": 1_000_000}, tmp_path / "settings.json")
    app = make_app(root, tmp_path)
    app.budget_var.set("0")
    app.on_budget()
    assert settings.load(tmp_path / "settings.json")["live_budget"] == 1_000_000
    assert len(errors) == 1


def test_dry_run_passes_the_live_mode_and_budget(root, tmp_path, monkeypatch):
    save_keys(tmp_path, "live")
    settings.save({"mode": "live", "live_budget": 2_000_000}, tmp_path / "settings.json")
    calls = []
    monkeypatch.setattr(ui.runner, "run_today",
                        lambda dry_run, log, **kw: calls.append((dry_run, kw)) or "dry-run")
    app = make_app(root, tmp_path)
    app.on_dry_run()
    wait_idle(root, app)
    assert calls == [(True, {"mode": "live", "budget": 2_000_000, "key_dir": tmp_path / "env"})]
    assert app.busy is False


def test_mock_run_has_no_budget(root, tmp_path, monkeypatch):
    save_keys(tmp_path, "mock")
    settings.save({"live_budget": 2_000_000}, tmp_path / "settings.json")
    calls = []
    monkeypatch.setattr(ui.runner, "run_today",
                        lambda dry_run, log, **kw: calls.append((dry_run, kw)) or "dry-run")
    app = make_app(root, tmp_path)
    app.on_dry_run()
    wait_idle(root, app)
    assert calls == [(True, {"mode": "mock", "budget": None, "key_dir": tmp_path / "env"})]


def test_market_hours():
    assert ui.market_hours(datetime(2026, 11, 18, 10, 0)) is True
    assert ui.market_hours(datetime(2026, 11, 18, 8, 59)) is False
    assert ui.market_hours(datetime(2026, 11, 18, 15, 31)) is False
    assert ui.market_hours(datetime(2026, 11, 21, 10, 0)) is False  # 토요일


SNAP = {
    "deposit": 2_000_000.0, "orderable": 1_900_000.0, "equity": 10_000_000.0,
    "holdings": [{"code": "069500", "name": "KODEX 200", "qty": 100,
                  "avg_price": 78_000.0, "price": 80_000.0, "value": 8_000_000.0}],
}


def fake_account(monkeypatch):
    """connect/check 가짜. 호출 기록을 돌려준다."""
    calls = {"connect": [], "check": []}

    def connect(mode="mock", key_dir=None):
        broker = object()
        calls["connect"].append(broker)
        return broker

    def check(log=print, mode="mock", key_dir=None, broker=None):
        calls["check"].append(broker)
        return SNAP

    monkeypatch.setattr(ui.runner, "connect", connect)
    monkeypatch.setattr(ui.runner, "check", check)
    return calls


def test_auto_refresh_on_startup(root, tmp_path, monkeypatch):
    save_keys(tmp_path, "mock")
    calls = fake_account(monkeypatch)
    app = make_app(root, tmp_path, auto_refresh=True)
    wait_idle(root, app)
    assert len(app.holdings_table.get_children()) == 1
    assert "기준" in app.account_var.get()
    assert calls["check"] == calls["connect"] and len(calls["check"]) == 1


def test_broker_is_reused_until_a_button_job_runs(root, tmp_path, monkeypatch):
    save_keys(tmp_path, "mock")
    calls = fake_account(monkeypatch)
    monkeypatch.setattr(ui.runner, "run_today", lambda dry_run, log, **kw: "dry-run")
    app = make_app(root, tmp_path, auto_refresh=True)
    wait_idle(root, app)
    app.refresh_account()
    wait_idle(root, app)
    assert len(calls["connect"]) == 1 and len(calls["check"]) == 2

    app.on_dry_run()
    wait_idle(root, app)
    wait_idle(root, app)  # 작업이 끝난 뒤 이어지는 자동 조회
    assert len(calls["connect"]) == 2
    assert len(calls["check"]) == 3


def test_auto_refresh_error_is_logged_without_popup(root, tmp_path, monkeypatch):
    save_keys(tmp_path, "mock")
    errors = capture(monkeypatch, "showerror")

    def broken(*args, **kwargs):
        raise kiwoom.KiwoomError("x")

    monkeypatch.setattr(ui.runner, "connect", lambda mode="mock", key_dir=None: object())
    monkeypatch.setattr(ui.runner, "check", broken)
    app = make_app(root, tmp_path, auto_refresh=True)
    wait_idle(root, app)
    assert errors == []
    assert "auto refresh error" in app.log_box.get("1.0", "end")
    assert app.broker is None


def test_auto_refresh_is_skipped_while_busy(root, tmp_path, monkeypatch):
    save_keys(tmp_path, "mock")
    calls = fake_account(monkeypatch)
    app = make_app(root, tmp_path, auto_refresh=True)
    wait_idle(root, app)
    calls["check"].clear()
    app.busy = True
    app.refresh_account()
    assert calls["check"] == []
    app.busy = False


def test_auto_refresh_without_keys_does_nothing(root, tmp_path, monkeypatch):
    shown = capture(monkeypatch, "showinfo")
    calls = fake_account(monkeypatch)
    app = make_app(root, tmp_path, auto_refresh=True)
    wait_idle(root, app)
    assert calls["connect"] == [] and calls["check"] == []
    assert shown == [] and app.busy is False


# ── 자동 매매 ────────────────────────────────────────────────

WED = datetime(2026, 11, 18, 9, 30)
TODAY = "2026-11-18"


def test_auto_trade_time():
    assert ui.auto_trade_time(datetime(2026, 11, 18, 9, 9)) is False
    assert ui.auto_trade_time(datetime(2026, 11, 18, 9, 10)) is True
    assert ui.auto_trade_time(datetime(2026, 11, 18, 15, 0)) is True
    assert ui.auto_trade_time(datetime(2026, 11, 18, 15, 1)) is False
    assert ui.auto_trade_time(datetime(2026, 11, 21, 10, 0)) is False  # 토요일


def auto_app(root, tmp_path, monkeypatch, mode="mock"):
    """자동 매매 켜진 앱 + run_today 기록. 시작 시 조회는 하지 않는다."""
    save_keys(tmp_path, mode)
    calls = []
    monkeypatch.setattr(ui.runner, "run_today",
                        lambda dry_run, log, **kw: calls.append((dry_run, kw)) or "done")
    fake_account(monkeypatch)
    app = make_app(root, tmp_path)
    app.auto = True
    return app, calls


def test_auto_trade_starts_once_a_day(root, tmp_path, monkeypatch):
    app, calls = auto_app(root, tmp_path, monkeypatch)
    assert app.maybe_auto_trade(WED) is True
    wait_idle(root, app)
    assert calls == [(False, {"mode": "mock", "budget": None, "key_dir": tmp_path / "env"})]
    assert "auto trade start (mock)" in app.log_box.get("1.0", "end")
    assert app.maybe_auto_trade(WED) is False
    wait_idle(root, app)
    assert len(calls) == 1


@pytest.mark.parametrize("status", ["done", "partial"])
def test_auto_trade_skips_when_ledger_has_today(root, tmp_path, monkeypatch, status):
    app, calls = auto_app(root, tmp_path, monkeypatch)
    led = Ledger(tmp_path / "ledger.db")
    led.save_run(TODAY, {"069500": 1.0}, status, 10_000_000.0)
    led.close()
    assert app.maybe_auto_trade(WED) is False
    assert calls == [] and app.auto_tried == TODAY
    assert ("not retrying" in app.log_box.get("1.0", "end")) == (status == "partial")


def test_auto_trade_not_started_when_conditions_fail(root, tmp_path, monkeypatch):
    app, calls = auto_app(root, tmp_path, monkeypatch)
    assert app.maybe_auto_trade(datetime(2026, 11, 18, 9, 0)) is False  # 시간 밖
    assert app.maybe_auto_trade(datetime(2026, 11, 21, 10, 0)) is False  # 주말
    app.busy = True
    assert app.maybe_auto_trade(WED) is False
    app.busy = False
    app.auto = False
    assert app.maybe_auto_trade(WED) is False
    app.auto = True
    settings.save({"auto_trade_mock": False}, tmp_path / "settings.json")
    assert app.maybe_auto_trade(WED) is False
    assert calls == []


def test_auto_trade_needs_keys(root, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(ui.runner, "run_today", lambda *a, **k: calls.append(1))
    app = make_app(root, tmp_path)
    app.auto = True
    assert app.maybe_auto_trade(WED) is False and calls == []


def test_live_auto_trade_follows_its_own_setting(root, tmp_path, monkeypatch):
    app, calls = auto_app(root, tmp_path, monkeypatch, mode="live")
    settings.save({"mode": "live", "live_budget": 1_000_000}, tmp_path / "settings.json")
    app.mode = "live"
    assert app.maybe_auto_trade(WED) is False  # auto_trade_live 꺼짐
    settings.save({"auto_trade_live": True}, tmp_path / "settings.json")
    assert app.maybe_auto_trade(WED) is True
    wait_idle(root, app)
    assert calls == [(False, {"mode": "live", "budget": 1_000_000, "key_dir": tmp_path / "env"})]


def test_live_auto_trade_needs_budget(root, tmp_path, monkeypatch):
    app, calls = auto_app(root, tmp_path, monkeypatch, mode="live")
    settings.save({"auto_trade_live": True}, tmp_path / "settings.json")
    app.mode = "live"
    assert app.maybe_auto_trade(WED) is False and calls == []


def test_turning_live_auto_trade_on_needs_the_typed_word(root, tmp_path, monkeypatch):
    app = make_app(root, tmp_path)
    answers = iter(["네", "실투자"])
    monkeypatch.setattr(ui.simpledialog, "askstring", lambda *a, **k: next(answers))
    app.auto_trade_vars["live"].set(True)
    app.on_auto_trade("live")
    assert app.auto_trade_vars["live"].get() is False
    assert settings.load(tmp_path / "settings.json")["auto_trade_live"] is False
    app.auto_trade_vars["live"].set(True)
    app.on_auto_trade("live")
    assert settings.load(tmp_path / "settings.json")["auto_trade_live"] is True


def test_mock_auto_trade_toggle_needs_no_prompt(root, tmp_path, monkeypatch):
    def never(*args, **kwargs):
        raise AssertionError("no prompt expected")

    monkeypatch.setattr(ui.simpledialog, "askstring", never)
    app = make_app(root, tmp_path)
    assert "자동 매매: 켜짐" in app.server_var.get()
    app.auto_trade_vars["mock"].set(False)
    app.on_auto_trade("mock")
    assert settings.load(tmp_path / "settings.json")["auto_trade_mock"] is False
    assert "자동 매매: 꺼짐" in app.server_var.get()


def test_title_shows_trading_only_for_real_orders(root, tmp_path, monkeypatch):
    import threading
    save_keys(tmp_path, "mock")
    fake_account(monkeypatch)
    monkeypatch.setattr(ui.messagebox, "askyesno", lambda *a, **k: True)
    gate, started = threading.Event(), threading.Event()
    titles = []

    def run_today(dry_run, log, **kw):
        started.set()
        if not dry_run:
            gate.wait(5)
        return "done"

    monkeypatch.setattr(ui.runner, "run_today", run_today)
    app = make_app(root, tmp_path)

    app.on_dry_run()
    started.wait(5)
    root.update()
    titles.append(root.title())
    wait_idle(root, app)
    assert titles == ["AutoTrade2 - 모의투자"]

    started.clear()
    app.on_trade()
    started.wait(5)
    root.update()
    assert root.title() == "AutoTrade2 - 모의투자 (주문 중)"
    gate.set()
    wait_idle(root, app)
    assert root.title() == "AutoTrade2 - 모의투자"


def test_auto_trade_no_run_retries_later(root, tmp_path, monkeypatch):
    app, calls = auto_app(root, tmp_path, monkeypatch)
    monkeypatch.setattr(ui.runner, "run_today", lambda dry_run, log, **kw: "no-run")
    assert app.maybe_auto_trade(WED) is True
    wait_idle(root, app)
    now = datetime.now()
    assert app.auto_tried is None
    assert now < app.retry_at <= now + ui.AUTO_RETRY
    assert "retrying at" in app.log_box.get("1.0", "end")


def test_auto_trade_waits_until_retry_time(root, tmp_path, monkeypatch):
    app, calls = auto_app(root, tmp_path, monkeypatch)
    app.retry_at = datetime(2026, 11, 18, 9, 40)
    assert app.maybe_auto_trade(datetime(2026, 11, 18, 9, 39)) is False
    assert app.maybe_auto_trade(datetime(2026, 11, 18, 9, 40)) is True
    wait_idle(root, app)


def test_auto_status_text(root, tmp_path):
    save_keys(tmp_path, "mock")
    app = make_app(root, tmp_path)
    path = tmp_path / "settings.json"
    settings.save({"auto_trade_mock": False}, path)
    assert app.auto_status_text(WED) == "꺼짐"
    settings.save({"auto_trade_mock": True}, path)
    assert app.auto_status_text(datetime(2026, 11, 18, 9, 0)) == "09:10 이후 시작"
    assert app.auto_status_text(datetime(2026, 11, 21, 10, 0)) == "주말 — 쉬는 날"
    assert app.auto_status_text(datetime(2026, 11, 18, 15, 1)).startswith("오늘 시간 지남")
    assert app.auto_status_text(WED) == "곧 시작"
    app.retry_at = datetime(2026, 11, 18, 9, 40)
    assert app.auto_status_text(WED) == "장이 아직 열리지 않음 — 09:40에 다시 확인"
    app.auto_error = (TODAY, "boom")
    assert app.auto_status_text(WED) == "오류 — boom"
    led = Ledger(tmp_path / "ledger.db")
    oid = led.add_order(TODAY, "153130", "buy", 6, 113570.0, "1", 0, 0.0)
    led.set_fill(oid, 5, 113230.0)
    led.save_run(TODAY, {"153130": 1.0}, "partial", 1.0)
    led.close()
    assert app.auto_status_text(WED) == "일부 체결 (체결 5/6주) — 주문 버튼으로 다시 실행"
    app.busy, app.job_kind = True, "trade"
    assert app.auto_status_text(WED) == "실행 중"
    app.busy = False


def test_auto_status_is_shown_on_screen(root, tmp_path):
    app = make_app(root, tmp_path)
    assert app.auto_var.get().startswith("오늘 자동 매매: ")


# ── 메일 보고 ────────────────────────────────────────────────

REAL_TODAY = date.today().isoformat()


def mail_app(root, tmp_path, monkeypatch, address="me@gmail.com"):
    """메일 주소가 저장된 앱 + 가짜 발송 기록."""
    app = make_app(root, tmp_path)
    settings.save({"mail_from": address, "mail_to": address}, tmp_path / "settings.json")
    mailer.save_password("abcd", tmp_path / "env")
    sent = []
    monkeypatch.setattr(ui.mailer, "deliver",
                        lambda sender, to, s, b, key_dir=None: sent.append((to, s, b)))
    return app, sent


def finish_mail(root, app):
    if app.mail_thread is not None:
        app.mail_thread.join(5)
    root.update()
    app._drain()  # 발송 스레드가 남긴 로그를 화면에 옮긴다


def write_today(tmp_path, status, orders):
    """orders: (code, side, qty, price, filled, fill_price) 목록."""
    led = Ledger(tmp_path / "ledger.db")
    for code, side, qty, price, filled, fill_price in orders:
        oid = led.add_order(REAL_TODAY, code, side, qty, price, "1", 0, 0.0)
        led.set_fill(oid, filled, fill_price)
    led.save_run(REAL_TODAY, {"153130": 1.0}, status, 4_983_315.0)
    led.close()


def finish_job(app, kind, outcome):
    """주문 작업 하나가 끝난 것처럼 결과를 넣고 처리한다. outcome: ("result", ...) / ("error", "...")."""
    app.job_kind = kind
    app.busy = True
    app.events.put(outcome)
    app._drain()


def test_done_with_orders_sends_mail(root, tmp_path, monkeypatch):
    app, sent = mail_app(root, tmp_path, monkeypatch)
    write_today(tmp_path, "done", [("153130", "buy", 5, 113580.0, 5, 113247.0)])
    finish_job(app, "trade", ("result", ("status", "done")))
    finish_mail(root, app)
    (to, subj, text), = sent
    assert to == "me@gmail.com"
    assert subj == f"[AutoTrade2 모의투자] {REAL_TODAY} 완료 — 체결 5/5주"
    assert "순자산: 4,983,315원" in text and "체결 5주 @ 113,247원" in text
    assert "mail sent: " in app.log_box.get("1.0", "end")


def test_order_button_partial_sends_mail(root, tmp_path, monkeypatch):
    app, sent = mail_app(root, tmp_path, monkeypatch)
    write_today(tmp_path, "partial", [("153130", "buy", 44, 113570.0, 38, 113230.0)])
    finish_job(app, "order", ("result", ("status", "partial")))
    finish_mail(root, app)
    assert [s for _, s, _ in sent] == [f"[AutoTrade2 모의투자] {REAL_TODAY} 일부 체결 — 체결 38/44주"]


@pytest.mark.parametrize("kind,value", [
    ("trade", "unchanged"), ("trade", "skipped"), ("trade", "no-run"),
    ("manual", "done"), ("manual", "dry-run"),
])
def test_quiet_results_send_nothing(root, tmp_path, monkeypatch, kind, value):
    app, sent = mail_app(root, tmp_path, monkeypatch)
    write_today(tmp_path, "done", [("153130", "buy", 5, 113580.0, 5, 113247.0)])
    finish_job(app, kind, ("result", ("status", value)))
    finish_mail(root, app)
    assert sent == []


def test_done_without_orders_sends_nothing(root, tmp_path, monkeypatch):
    app, sent = mail_app(root, tmp_path, monkeypatch)
    write_today(tmp_path, "done", [])
    finish_job(app, "trade", ("result", ("status", "done")))
    finish_mail(root, app)
    assert sent == []


def test_trade_error_sends_mail(root, tmp_path, monkeypatch):
    app, sent = mail_app(root, tmp_path, monkeypatch)
    errors = capture(monkeypatch, "showerror")
    finish_job(app, "trade", ("error", "KiwoomError: boom"))
    finish_mail(root, app)
    (_, subj, text), = sent
    assert subj == f"[AutoTrade2 모의투자] {REAL_TODAY} 오류"
    assert text.endswith("오류: KiwoomError: boom\n")
    assert len(errors) == 1


def test_no_address_sends_nothing(root, tmp_path, monkeypatch):
    app, sent = mail_app(root, tmp_path, monkeypatch, address="")
    write_today(tmp_path, "partial", [("153130", "buy", 44, 113570.0, 38, 113230.0)])
    finish_job(app, "trade", ("result", ("status", "partial")))
    finish_mail(root, app)
    assert sent == [] and app.mail_thread is None


def test_mail_failure_is_one_log_line(root, tmp_path, monkeypatch):
    app, _ = mail_app(root, tmp_path, monkeypatch)

    def fail(*a, **k):
        raise mailer.MailError("SMTPAuthenticationError 535")

    monkeypatch.setattr(ui.mailer, "deliver", fail)
    write_today(tmp_path, "partial", [("153130", "buy", 44, 113570.0, 38, 113230.0)])
    finish_job(app, "trade", ("result", ("status", "partial")))
    finish_mail(root, app)
    assert "mail failed: SMTPAuthenticationError 535" in app.log_box.get("1.0", "end")


def test_order_button_job_kind_is_order(root, tmp_path, monkeypatch):
    save_keys(tmp_path, "mock")
    fake_account(monkeypatch)
    monkeypatch.setattr(ui.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(ui.runner, "run_today", lambda dry_run, log, **kw: "unchanged")
    app = make_app(root, tmp_path)
    app.on_trade()
    assert app.job_kind == "order"
    wait_idle(root, app)


AFTER_CLOSE = datetime(2026, 11, 18, 15, 1)


def test_missed_mail_once_with_reason(root, tmp_path, monkeypatch):
    app, sent = mail_app(root, tmp_path, monkeypatch)
    save_keys(tmp_path, "mock")
    app.retry_at = datetime(2026, 11, 18, 14, 50)
    assert app.maybe_mail_missed(AFTER_CLOSE) is True
    assert app.maybe_mail_missed(AFTER_CLOSE) is False
    finish_mail(root, app)
    (_, subj, text), = sent
    assert subj == "[AutoTrade2 모의투자] 2026-11-18 실행 안 됨 — 장이 열리지 않은 것으로 보임 (휴장일?)"
    assert "사유: 장이 열리지 않은 것으로 보임 (휴장일?)" in text


def test_missed_reasons(root, tmp_path, monkeypatch):
    app, _ = mail_app(root, tmp_path, monkeypatch)
    assert app.missed_reason(AFTER_CLOSE) == "앱키 없음"
    save_keys(tmp_path, "mock")
    assert app.missed_reason(AFTER_CLOSE) == "자동 매매가 시작되지 않음"
    app.retry_at = datetime(2026, 11, 18, 14, 50)
    assert app.missed_reason(AFTER_CLOSE) == "장이 열리지 않은 것으로 보임 (휴장일?)"
    app.auto_error = ("2026-11-18", "KiwoomError: boom")
    assert app.missed_reason(AFTER_CLOSE) == "오류 — KiwoomError: boom"


def test_missed_mail_conditions(root, tmp_path, monkeypatch):
    app, sent = mail_app(root, tmp_path, monkeypatch)
    assert app.maybe_mail_missed(datetime(2026, 11, 18, 15, 0)) is False  # 15:00까지는 아직
    assert app.maybe_mail_missed(datetime(2026, 11, 21, 15, 1)) is False  # 토요일
    settings.save({"auto_trade_mock": False}, tmp_path / "settings.json")
    assert app.maybe_mail_missed(AFTER_CLOSE) is False  # 자동 매매 꺼짐
    settings.save({"auto_trade_mock": True}, tmp_path / "settings.json")
    led = Ledger(tmp_path / "ledger.db")
    led.save_run("2026-11-18", {"153130": 1.0}, "done", 1.0)
    led.close()
    assert app.maybe_mail_missed(AFTER_CLOSE) is False  # 오늘 기록 있음
    assert sent == []


def test_missed_mail_needs_address(root, tmp_path, monkeypatch):
    app, sent = mail_app(root, tmp_path, monkeypatch, address="")
    assert app.maybe_mail_missed(AFTER_CLOSE) is False
    assert sent == []


def test_mail_address_is_saved(root, tmp_path, monkeypatch):
    app = make_app(root, tmp_path)
    infos = capture(monkeypatch, "showinfo")
    app.mail_from_var.set("  me@gmail.com ")
    app.mail_var.set(" you@x.com ")
    app.on_mail_save()
    saved = settings.load(tmp_path / "settings.json")
    assert saved["mail_from"] == "me@gmail.com" and saved["mail_to"] == "you@x.com"
    assert app.mail_from_var.get() == "me@gmail.com" and app.mail_var.get() == "you@x.com"
    assert len(infos) == 1


def test_bad_mail_address_is_refused(root, tmp_path, monkeypatch):
    app = make_app(root, tmp_path)
    errors = capture(monkeypatch, "showerror")
    app.mail_from_var.set("nope")
    app.on_mail_save()
    assert settings.load(tmp_path / "settings.json")["mail_from"] == ""
    assert len(errors) == 1


def test_mail_box_shows_saved_address(root, tmp_path):
    settings.save({"mail_from": "me@gmail.com", "mail_to": "you@x.com"}, tmp_path / "settings.json")
    app = make_app(root, tmp_path)
    assert app.mail_from_var.get() == "me@gmail.com" and app.mail_var.get() == "you@x.com"


def test_test_mail_needs_address(root, tmp_path, monkeypatch):
    app, sent = mail_app(root, tmp_path, monkeypatch, address="")
    infos = capture(monkeypatch, "showinfo")
    app.on_mail_test()
    assert sent == [] and len(infos) == 1


def test_test_mail_is_sent(root, tmp_path, monkeypatch):
    app, sent = mail_app(root, tmp_path, monkeypatch)
    infos = capture(monkeypatch, "showinfo")
    app.on_mail_test()
    (to, subj, _), = sent
    assert to == "me@gmail.com" and "테스트 메일" in subj
    assert len(infos) == 1


def test_test_mail_failure_shows_error(root, tmp_path, monkeypatch):
    app, _ = mail_app(root, tmp_path, monkeypatch)

    def fail(*a, **k):
        raise mailer.MailError("password file missing")

    monkeypatch.setattr(ui.mailer, "deliver", fail)
    errors = capture(monkeypatch, "showerror")
    app.on_mail_test()
    assert len(errors) == 1 and "password file missing" in errors[0][1]


def test_empty_recipient_mails_the_sender(root, tmp_path, monkeypatch):
    app, sent = mail_app(root, tmp_path, monkeypatch)
    settings.save({"mail_to": ""}, tmp_path / "settings.json")
    assert app.mail_route() == ("me@gmail.com", "me@gmail.com")
    infos = capture(monkeypatch, "showinfo")
    app.on_mail_test()
    (to, _, _), = sent
    assert to == "me@gmail.com" and len(infos) == 1


def test_separate_recipient_is_used(root, tmp_path, monkeypatch):
    app, sent = mail_app(root, tmp_path, monkeypatch)
    settings.save({"mail_to": "you@x.com"}, tmp_path / "settings.json")
    assert app.mail_route() == ("me@gmail.com", "you@x.com")


def test_mail_password_is_saved_and_entry_cleared(root, tmp_path, monkeypatch):
    app = make_app(root, tmp_path)
    infos = capture(monkeypatch, "showinfo")
    assert app.mail_password_status.get() == "앱 비밀번호: 없음"
    app.mail_password_var.set("abcd efgh")
    app.on_mail_password()
    assert (tmp_path / "env" / mailer.PASSWORD_FILE).read_text(encoding="utf-8") == "abcdefgh"
    assert app.mail_password_var.get() == ""
    assert app.mail_password_status.get() == "앱 비밀번호: 저장됨"
    assert len(infos) == 1


def test_empty_mail_password_is_refused(root, tmp_path, monkeypatch):
    app = make_app(root, tmp_path)
    errors = capture(monkeypatch, "showerror")
    app.mail_password_var.set("  ")
    app.on_mail_password()
    assert len(errors) == 1 and not (tmp_path / "env" / mailer.PASSWORD_FILE).exists()


def test_test_mail_without_password_asks_for_it(root, tmp_path, monkeypatch):
    app, sent = mail_app(root, tmp_path, monkeypatch)
    (tmp_path / "env" / mailer.PASSWORD_FILE).unlink()
    infos = capture(monkeypatch, "showinfo")
    app.on_mail_test()
    assert sent == [] and infos[0][1] == "먼저 앱 비밀번호를 저장하세요."
