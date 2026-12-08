import urllib.error

import pytest

from autotrade2 import kiwoom
from autotrade2.kiwoom import Kiwoom, KiwoomError, RateLimited, ServerUnavailable

OK = {"return_code": 0, "return_msg": "ok"}


class FakePost:
    """api-id별로 준비한 응답을 돌려주고 호출을 기록한다."""

    def __init__(self, responses=None, token=None):
        self.responses = responses or {}
        self.token = {"token": "TOKEN", **OK} if token is None else token
        self.calls = []

    def __call__(self, url, headers, body):
        self.calls.append((url, headers, body))
        if url.endswith("/oauth2/token"):
            return self.token
        return self.responses[headers["api-id"]]

    def last(self, api_id):
        return [c for c in self.calls if c[1].get("api-id") == api_id][-1]


def client(responses=None, token=None):
    post = FakePost(responses, token)
    return Kiwoom("APPKEY", "SECRET", post=post, sleep=lambda s: None), post


def test_num():
    assert kiwoom.num("000000010000000") == 10_000_000.0
    assert kiwoom.num("-79900") == -79900.0
    assert kiwoom.num("") == 0.0
    assert kiwoom.num(None) == 0.0


def test_token_is_issued_once_and_sent_as_bearer():
    k, post = client({"ka10001": {"cur_prc": "+79900", **OK}})
    k.price("069500")
    k.price("069500")
    token_calls = [c for c in post.calls if c[0].endswith("/oauth2/token")]
    assert len(token_calls) == 1
    assert token_calls[0][2] == {
        "grant_type": "client_credentials", "appkey": "APPKEY", "secretkey": "SECRET"}
    assert post.last("ka10001")[1]["authorization"] == "Bearer TOKEN"


def test_every_request_goes_to_the_mock_server():
    k, post = client({"ka10001": {"cur_prc": "79900", **OK}, "kt00001": {
        "d2_entra": "1", "100stk_ord_alow_amt": "1", **OK}})
    k.price("069500")
    k.cash()
    assert all(url.startswith("https://mockapi.kiwoom.com/") for url, _, _ in post.calls)


def test_token_failure_raises_without_leaking_keys():
    k, _ = client(token={"return_code": 3, "return_msg": "bad key"})
    with pytest.raises(KiwoomError) as e:
        k.price("069500")
    assert "APPKEY" not in str(e.value)
    assert "SECRET" not in str(e.value)


def test_error_return_code_raises():
    k, _ = client({"ka10001": {"return_code": 1700, "return_msg": "rate limit"}})
    with pytest.raises(KiwoomError, match="ka10001"):
        k.price("069500")


def test_price_drops_the_sign():
    k, post = client({"ka10001": {"cur_prc": "-79900", **OK}})
    assert k.price("069500") == 79900.0
    url, _, body = post.last("ka10001")
    assert url.endswith("/api/dostk/stkinfo")
    assert body == {"stk_cd": "069500"}


def test_cash():
    k, post = client({"kt00001": {
        "d2_entra": "000000009500000", "100stk_ord_alow_amt": "000000009000000", **OK}})
    assert k.cash() == {"deposit": 9_500_000.0, "orderable": 9_000_000.0}
    assert post.last("kt00001")[2] == {"qry_tp": "3"}


def test_holdings_strip_prefix_and_skip_empty_rows():
    rows = [
        {"stk_cd": "A069500", "rmnd_qty": "000000000100", "trde_able_qty": "000000000090",
         "pur_pric": "000000080000"},
        {"stk_cd": "A153130", "rmnd_qty": "0", "trde_able_qty": "0", "pur_pric": "0"},
        {"stk_cd": "", "rmnd_qty": "", "trde_able_qty": "", "pur_pric": ""},
    ]
    k, post = client({"kt00018": {"acnt_evlt_remn_indv_tot": rows, **OK}})
    assert k.holdings() == {"069500": {"qty": 100, "sellable": 90, "avg_price": 80000.0}}
    assert post.last("kt00018")[2] == {"qry_tp": "1", "dmst_stex_tp": "KRX"}


def test_sell_market_order_body():
    k, post = client({"kt10001": {"ord_no": "0000123", **OK}})
    assert k.sell_market("069500", 10) == "0000123"
    url, _, body = post.last("kt10001")
    assert url.endswith("/api/dostk/ordr")
    assert body == {"dmst_stex_tp": "KRX", "stk_cd": "069500", "ord_qty": "10",
                    "ord_uv": "", "trde_tp": "3", "cond_uv": ""}


def test_buy_limit_order_body():
    k, post = client({"kt10000": {"ord_no": "0000124", **OK}})
    assert k.buy_limit("069500", 10, 80240) == "0000124"
    assert post.last("kt10000")[2] == {
        "dmst_stex_tp": "KRX", "stk_cd": "069500", "ord_qty": "10",
        "ord_uv": "80240", "trde_tp": "0", "cond_uv": ""}


def test_order_without_order_number_raises():
    k, _ = client({"kt10000": {"ord_no": "", **OK}})
    with pytest.raises(KiwoomError):
        k.buy_limit("069500", 10, 80240)


def test_order_rejects_bad_quantity_before_calling():
    k, post = client()
    with pytest.raises(KiwoomError):
        k.sell_market("069500", 0)
    assert post.calls == []


def test_fill_matches_order_number_ignoring_zero_padding():
    rows = [
        {"ord_no": "0000122", "cntr_qty": "5", "cntr_uv": "100"},
        {"ord_no": "0000123", "cntr_qty": "000000000010", "cntr_uv": "000000079950"},
    ]
    k, post = client({"kt00007": {"acnt_ord_cntr_prps_dtl": rows, **OK}})
    assert k.fill("123", day="20261118") == {"qty": 10, "price": 79950.0}
    assert post.last("kt00007")[2] == {
        "ord_dt": "20261118", "qry_tp": "4", "stk_bond_tp": "0", "sell_tp": "0",
        "fr_ord_no": "123", "dmst_stex_tp": "KRX"}


def test_fill_defaults_to_today():
    from datetime import date
    k, post = client({"kt00007": {"acnt_ord_cntr_prps_dtl": [], **OK}})
    k.fill("123")
    assert post.last("kt00007")[2]["ord_dt"] == date.today().strftime("%Y%m%d")


def test_fill_of_unknown_order_is_zero():
    k, _ = client({"kt00007": {"acnt_ord_cntr_prps_dtl": [], **OK}})
    assert k.fill("0000999") == {"qty": 0, "price": 0.0}


def test_cancel_body():
    k, post = client({"kt10003": {"ord_no": "0000125", **OK}})
    k.cancel("0000123", "069500")
    assert post.last("kt10003")[2] == {
        "dmst_stex_tp": "KRX", "orig_ord_no": "0000123", "stk_cd": "069500", "cncl_qty": "0"}


def test_read_keys(tmp_path):
    (tmp_path / "모의투자_appkey.txt").write_text("﻿abc\n", encoding="utf-8")
    (tmp_path / "모의투자_secretkey.txt").write_text(" xyz \n", encoding="utf-8")
    assert kiwoom.read_keys(tmp_path) == ("abc", "xyz")


def test_live_mode_uses_the_live_server():
    post = FakePost({"ka10001": {"cur_prc": "79900", **OK}})
    k = Kiwoom("APPKEY", "SECRET", mode="live", post=post, sleep=lambda s: None)
    k.price("069500")
    assert all(url.startswith("https://api.kiwoom.com/") for url, _, _ in post.calls)


def test_unknown_mode_is_refused():
    with pytest.raises(KiwoomError):
        Kiwoom("APPKEY", "SECRET", mode="paper")


def test_read_keys_by_mode(tmp_path):
    (tmp_path / "kiwoom_appkey.txt").write_text("live-app", encoding="utf-8")
    (tmp_path / "kiwoom_secretkey.txt").write_text("live-secret", encoding="utf-8")
    assert kiwoom.read_keys(tmp_path, "live") == ("live-app", "live-secret")


class Script:
    """api-id별로 차례대로 돌려줄 응답을 준비한 가짜 post. 예외면 던진다."""

    def __init__(self, plan):
        self.plan = {api_id: list(items) for api_id, items in plan.items()}
        self.calls = []

    def __call__(self, url, headers, body):
        if url.endswith("/oauth2/token"):
            return {"token": "TOKEN", **OK}
        api_id = headers["api-id"]
        self.calls.append(api_id)
        item = self.plan[api_id].pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def scripted(plan):
    post = Script(plan)
    sleeps = []
    return Kiwoom("APPKEY", "SECRET", post=post, sleep=sleeps.append), post, sleeps


def test_rate_limited_lookup_is_retried_once():
    k, post, sleeps = scripted({"ka10001": [RateLimited("HTTP 429"), {"cur_prc": "79900", **OK}]})
    assert k.price("069500") == 79900.0
    assert post.calls == ["ka10001", "ka10001"]
    assert kiwoom.RETRY_WAIT in sleeps


def test_rate_limit_return_code_is_retried():
    k, post, _ = scripted({"ka10001": [
        {"return_code": 1700, "return_msg": "limit"}, {"cur_prc": "1", **OK}]})
    assert k.price("069500") == 1.0
    assert post.calls == ["ka10001", "ka10001"]


def test_second_rate_limit_raises():
    k, post, _ = scripted({"ka10001": [RateLimited("HTTP 429"), RateLimited("HTTP 429")]})
    with pytest.raises(RateLimited):
        k.price("069500")
    assert post.calls == ["ka10001", "ka10001"]


def test_orders_are_never_retried():
    k, post, _ = scripted({"kt10000": [RateLimited("HTTP 429"), {"ord_no": "1", **OK}]})
    with pytest.raises(RateLimited):
        k.buy_limit("069500", 10, 80240)
    assert post.calls == ["kt10000"]


def test_calls_are_spaced_at_least_one_second():
    k, _, sleeps = scripted({"ka10001": [{"cur_prc": "1", **OK}]})
    k.price("069500")
    assert sleeps[0] >= 1.0


def test_http_429_becomes_rate_limited(monkeypatch):
    def too_many(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", None, None)

    monkeypatch.setattr(kiwoom.urllib.request, "urlopen", too_many)
    with pytest.raises(RateLimited):
        kiwoom.post("https://mockapi.kiwoom.com/x", {}, {})


def test_server_error_lookup_is_retried_with_waits():
    k, post, sleeps = scripted({"ka10001": [
        ServerUnavailable("HTTP 502"), ServerUnavailable("HTTP 502"), {"cur_prc": "79900", **OK}]})
    assert k.price("069500") == 79900.0
    assert post.calls == ["ka10001"] * 3
    assert 2.0 in sleeps and 5.0 in sleeps


def test_server_error_lookup_gives_up_after_three_calls():
    k, post, _ = scripted({"ka10001": [ServerUnavailable("HTTP 502")] * 3})
    with pytest.raises(ServerUnavailable):
        k.price("069500")
    assert post.calls == ["ka10001"] * 3


def test_server_error_on_token_issue_is_retried():
    tokens = []

    def fake(url, headers, body):
        if url.endswith("/oauth2/token"):
            tokens.append(url)
            if len(tokens) == 1:
                raise ServerUnavailable("HTTP 502")
            return {"token": "TOKEN", **OK}
        return {"cur_prc": "79900", **OK}

    k = Kiwoom("APPKEY", "SECRET", post=fake, sleep=lambda s: None)
    assert k.price("069500") == 79900.0
    assert len(tokens) == 2


@pytest.mark.parametrize("api_id", ["kt10000", "kt10001", "kt10002", "kt10003"])
def test_orders_are_not_resent_on_server_error(api_id):
    k, post, _ = scripted({api_id: [ServerUnavailable("HTTP 502"), {"ord_no": "1", **OK}]})
    with pytest.raises(ServerUnavailable):
        k.call(api_id, "/api/dostk/ordr", {})
    assert post.calls == [api_id]


@pytest.mark.parametrize("code", [502, 503, 504])
def test_http_server_errors_become_server_unavailable(monkeypatch, code):
    def fail(req, timeout):
        raise urllib.error.HTTPError(req.full_url, code, "err", None, None)

    monkeypatch.setattr(kiwoom.urllib.request, "urlopen", fail)
    with pytest.raises(ServerUnavailable, match=f"HTTP {code}"):
        kiwoom.post("https://mockapi.kiwoom.com/x", {}, {})


def test_http_500_is_a_plain_error(monkeypatch):
    def fail(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 500, "err", None, None)

    monkeypatch.setattr(kiwoom.urllib.request, "urlopen", fail)
    with pytest.raises(KiwoomError) as e:
        kiwoom.post("https://mockapi.kiwoom.com/x", {}, {})
    assert not isinstance(e.value, ServerUnavailable)
