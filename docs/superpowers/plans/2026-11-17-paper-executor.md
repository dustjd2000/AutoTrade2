# Paper Executor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 검증을 통과한 전략을 키움 모의투자 서버에서 하루 한 번 실행하고 주문·체결·순자산을 장부에 남기는 실행기를 만든다.

**Architecture:** `rebalance`(순수 수량 계산) → `kiwoom`(모의투자 전용 REST 클라이언트) → `ledger`(SQLite 장부) → `trader`(하루 흐름) 순으로 쌓는다. 브로커와 시간(sleep)은 주입받아 테스트에서 가짜로 바꾼다.

**Tech Stack:** Python 3.14, pandas, pytest, 표준 라이브러리 `urllib`·`sqlite3`.

설계서: `docs/superpowers/specs/2026-11-17-paper-executor-design.md`

## Global Constraints

- 작업 폴더는 `c:\Users\dustjd1990\Desktop\Project\AutoTrade2` 이다. 이 폴더 밖의 파일은 읽지도 고치지도 않는다. `Desktop\Project\AutoTrade` 와 `Desktop\Project\AutoTrade Env` 폴더는 열지 않는다.
- **실제 키움 서버를 호출하지 않는다.** `scripts/check_kiwoom.py` 와 `scripts/trade_day.py` 는 작성만 하고 **실행하지 않는다**. 실행하면 접근 토큰이 발급되어 다른 프로그램에 영향을 준다. 검증은 pytest와 import 확인까지만 한다.
- 기존 파일(`autotrade2/backtest.py`, `costs.py`, `data.py`, `strategies.py`, `validate.py`, `universe.py`, 기존 테스트)은 고치지 않는다.
- 셸은 Windows PowerShell 5.1 이다. `&&`, `||` 는 쓸 수 없다. `;` 를 쓴다. Python은 `.\.venv\Scripts\python.exe` 로 실행한다.
- git 명령을 쓰지 않는다. 의존성을 추가하지 않는다.
- 코드·식별자·로그 문자열은 영어, docstring과 주석은 한국어로 짧게 쓴다.
- 앱키·시크릿키·토큰을 출력하거나 예외 메시지·장부에 넣지 않는다.
- 서버 주소는 `https://mockapi.kiwoom.com` 고정이다. 실전 주소(`api.kiwoom.com`)는 코드 어디에도 쓰지 않는다.
- 계획의 코드를 그대로 쓴다. 테스트가 통과하지 않으면 먼저 옮겨 적은 것을 확인한다. 그래도 실패하면: 손계산 기대값의 반올림 같은 오타 수준은 최소로 고치고 전후를 정확히 보고한다. 주문 로직이나 테스트의 검증 의도를 바꿔야 하면 고치지 말고 pytest 출력 전문과 함께 보고한다.

## File Structure

```
autotrade2/config.py        실행할 전략과 실행 상수
autotrade2/rebalance.py     목표 비중 → 매도·매수 수량
autotrade2/kiwoom.py        키움 REST 클라이언트 (모의투자 전용)
autotrade2/ledger.py        SQLite 장부
autotrade2/trader.py        하루 흐름
scripts/check_kiwoom.py     조회만 하는 연결 점검 (실행하지 않는다)
scripts/trade_day.py        하루 실행 (실행하지 않는다)
tests/test_rebalance.py
tests/test_kiwoom.py
tests/test_ledger.py
tests/test_trader.py
```

---

### Task 1: 설정과 수량 계산

**Files:**
- Create: `autotrade2/config.py`, `autotrade2/rebalance.py`
- Test: `tests/test_rebalance.py`

**Interfaces:**
- Produces: `config.STRATEGY = ("trend_vol", {"n": 120, "target_vol": 0.15})`, `config.BAND = 0.05`, `config.FILL_POLLS = 30`, `config.FILL_POLL_SECONDS = 2`, `config.COMMISSION = 0.00015`
- Produces: `rebalance.sells(target, shares, prices, total, band) -> dict[str, int]`, `rebalance.buys(target, shares, prices, total, cash, band, fee) -> dict[str, int]`
  - `target`: `{code: weight}` (비중 0인 종목은 키가 없어도 된다), `shares`: `{code: qty}`, `prices`: `{code: price}`, `total`: 순자산

- [ ] **Step 1: `autotrade2/config.py` 작성**

```python
"""모의투자 실행 설정."""

# 1단계 2차 검증을 통과한 후보 (reports/research-2026-11-17.md)
STRATEGY = ("trend_vol", {"n": 120, "target_vol": 0.15})

BAND = 0.05             # 목표와 현재의 차이가 순자산의 5% 미만이면 주문하지 않는다
FILL_POLLS = 30         # 체결 확인 횟수
FILL_POLL_SECONDS = 2   # 체결 확인 간격 → 최대 60초 대기
COMMISSION = 0.00015    # 매수 수량을 정할 때 남겨 둘 수수료 비율
```

- [ ] **Step 2: 실패하는 테스트 작성**

`tests/test_rebalance.py`:
```python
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
```

- [ ] **Step 3: 테스트가 실패하는지 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_rebalance.py -q`
Expected: FAIL — `ImportError` (`rebalance` 모듈 없음)

- [ ] **Step 4: `autotrade2/rebalance.py` 작성**

```python
"""목표 비중을 매도·매수 수량으로 바꾼다. 규칙은 백테스터(backtest.run)와 같다."""
import math


def sells(target: dict, shares: dict, prices: dict, total: float, band: float) -> dict[str, int]:
    """목표 비중 0인 종목은 전량, 나머지는 차이가 band 이상일 때만 판다."""
    out = {}
    for code, held in shares.items():
        if held == 0:
            continue
        weight = target.get(code, 0.0)
        diff = weight * total - held * prices[code]
        if weight == 0:
            qty = held
        elif diff <= -band * total:
            qty = min(held, math.floor(-diff / prices[code]))
        else:
            continue
        if qty > 0:
            out[code] = qty
    return out


def buys(
    target: dict, shares: dict, prices: dict, total: float, cash: float, band: float, fee: float
) -> dict[str, int]:
    """차이가 band 이상인 종목을 남은 현금 안에서 정수 수량으로 산다."""
    out = {}
    for code, weight in target.items():
        diff = weight * total - shares.get(code, 0) * prices[code]
        if diff < band * total:
            continue
        unit = prices[code] * (1 + fee)
        qty = math.floor(min(diff, cash) / unit)
        if qty > 0:
            out[code] = qty
            cash -= qty * unit
    return out
```

- [ ] **Step 5: 테스트 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_rebalance.py -q`
Expected: 8개 모두 통과

---

### Task 2: 키움 REST 클라이언트

**Files:**
- Create: `autotrade2/kiwoom.py`
- Test: `tests/test_kiwoom.py`

**Interfaces:**
- Produces:
  - `kiwoom.MOCK_URL = "https://mockapi.kiwoom.com"`, `kiwoom.KiwoomError(RuntimeError)`
  - `kiwoom.read_keys(key_dir=KEY_DIR) -> (appkey, secretkey)`
  - `kiwoom.num(x) -> float`
  - `kiwoom.Kiwoom(appkey, secretkey, post=post, sleep=time.sleep)` — `post(url, headers, body) -> dict`
    - `.call(api_id, path, body) -> dict`
    - `.cash() -> {"deposit": float, "orderable": float}`
    - `.holdings() -> {code: {"qty": int, "sellable": int, "avg_price": float}}`
    - `.price(code) -> float`
    - `.sell_market(code, qty) -> ord_no`, `.buy_limit(code, qty, price) -> ord_no`
    - `.fill(ord_no) -> {"qty": int, "price": float}`
    - `.cancel(ord_no, code) -> None`

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_kiwoom.py`:
```python
import pytest

from autotrade2 import kiwoom
from autotrade2.kiwoom import Kiwoom, KiwoomError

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
    assert k.fill("123") == {"qty": 10, "price": 79950.0}
    assert post.last("kt00007")[2] == {
        "qry_tp": "4", "stk_bond_tp": "0", "sell_tp": "0",
        "fr_ord_no": "123", "dmst_stex_tp": "KRX"}


def test_fill_of_unknown_order_is_zero():
    k, _ = client({"kt00007": {"acnt_ord_cntr_prps_dtl": [], **OK}})
    assert k.fill("0000999") == {"qty": 0, "price": 0.0}


def test_cancel_body():
    k, post = client({"kt10003": {"ord_no": "0000125", **OK}})
    k.cancel("0000123", "069500")
    assert post.last("kt10003")[2] == {
        "dmst_stex_tp": "KRX", "orig_ord_no": "0000123", "stk_cd": "069500", "cncl_qty": "0"}


def test_read_keys(tmp_path):
    (tmp_path / "kiwoom_appkey.txt").write_text("\ufeffabc\n", encoding="utf-8")
    (tmp_path / "kiwoom_secretkey.txt").write_text(" xyz \n", encoding="utf-8")
    assert kiwoom.read_keys(tmp_path) == ("abc", "xyz")
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_kiwoom.py -q`
Expected: FAIL — `ImportError` (`kiwoom` 모듈 없음)

- [ ] **Step 3: `autotrade2/kiwoom.py` 작성**

```python
"""키움 REST API 클라이언트. 모의투자 서버만 지원한다.

필드명은 공식 문서가 아니라 공개된 실운영 코드에서 확인한 것이다
(docs/superpowers/specs/2026-11-17-paper-executor-design.md 4절).
"""
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

MOCK_URL = "https://mockapi.kiwoom.com"
KEY_DIR = Path(
    os.environ.get("AUTOTRADE2_KEY_DIR", Path(__file__).resolve().parents[2] / "AutoTrade Env")
)
CALL_INTERVAL = 0.25  # 호출 사이 간격(초)

ACNT = "/api/dostk/acnt"
ORDR = "/api/dostk/ordr"
STKINFO = "/api/dostk/stkinfo"


class KiwoomError(RuntimeError):
    pass


def read_keys(key_dir: Path = KEY_DIR) -> tuple[str, str]:
    """(앱키, 시크릿키). 값은 어디에도 출력하지 않는다."""

    def read(name: str) -> str:
        return (Path(key_dir) / name).read_text(encoding="utf-8-sig").strip()

    return read("kiwoom_appkey.txt"), read("kiwoom_secretkey.txt")


def num(x) -> float:
    """'000000012345', '-79900', '' 같은 문자열을 숫자로. 읽을 수 없으면 ValueError."""
    s = str(x if x is not None else "").strip().replace(",", "")
    return float(s) if s else 0.0


def post(url: str, headers: dict, body: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json;charset=UTF-8", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            text = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        raise KiwoomError(f"HTTP {e.code}") from None
    try:
        return json.loads(text)
    except ValueError:
        # 점검 중에는 JSON이 아니라 HTML이 온다
        raise KiwoomError("non-JSON response") from None


class Kiwoom:
    def __init__(self, appkey: str, secretkey: str, post=post, sleep=time.sleep):
        self._appkey = appkey
        self._secretkey = secretkey
        self._post = post
        self._sleep = sleep
        self._token = None

    def _issue_token(self) -> None:
        r = self._post(
            MOCK_URL + "/oauth2/token",
            {},
            {"grant_type": "client_credentials", "appkey": self._appkey, "secretkey": self._secretkey},
        )
        if not r.get("token"):
            raise KiwoomError(f"token issue failed: {r.get('return_code')} {r.get('return_msg')}")
        self._token = r["token"]

    def call(self, api_id: str, path: str, body: dict) -> dict:
        if self._token is None:
            self._issue_token()
        self._sleep(CALL_INTERVAL)
        r = self._post(
            MOCK_URL + path, {"api-id": api_id, "authorization": f"Bearer {self._token}"}, body
        )
        if str(r.get("return_code")) != "0":
            raise KiwoomError(f"{api_id} failed: {r.get('return_code')} {r.get('return_msg')}")
        return r

    def cash(self) -> dict:
        """deposit = D+2 추정예수금, orderable = 증거금 100% 기준 주문가능금액(미수 없음)."""
        r = self.call("kt00001", ACNT, {"qry_tp": "3"})
        return {"deposit": num(r["d2_entra"]), "orderable": num(r["100stk_ord_alow_amt"])}

    def holdings(self) -> dict:
        r = self.call("kt00018", ACNT, {"qry_tp": "1", "dmst_stex_tp": "KRX"})
        out = {}
        for row in r.get("acnt_evlt_remn_indv_tot", []):
            code = str(row.get("stk_cd", "")).strip()
            if code.startswith("A"):
                code = code[1:]
            qty = int(num(row.get("rmnd_qty")))
            if not code or qty == 0:
                continue
            out[code] = {
                "qty": qty,
                "sellable": int(num(row.get("trde_able_qty"))),
                "avg_price": num(row.get("pur_pric")),
            }
        return out

    def price(self, code: str) -> float:
        # 가격의 부호는 등락 방향이다
        return abs(num(self.call("ka10001", STKINFO, {"stk_cd": code})["cur_prc"]))

    def _order(self, api_id: str, code: str, qty: int, price) -> str:
        """주문 요청은 실패해도 다시 보내지 않는다(이중 주문 방지)."""
        if qty <= 0:
            raise KiwoomError(f"bad order quantity: {qty}")
        r = self.call(api_id, ORDR, {
            "dmst_stex_tp": "KRX",
            "stk_cd": code,
            "ord_qty": str(int(qty)),
            "ord_uv": "" if price is None else str(int(price)),
            "trde_tp": "3" if price is None else "0",  # 3=시장가, 0=지정가
            "cond_uv": "",
        })
        if not r.get("ord_no"):
            raise KiwoomError(f"{api_id} returned no order number: {r.get('return_msg')}")
        return str(r["ord_no"])

    def sell_market(self, code: str, qty: int) -> str:
        return self._order("kt10001", code, qty, None)

    def buy_limit(self, code: str, qty: int, price: float) -> str:
        return self._order("kt10000", code, qty, price)

    def fill(self, ord_no: str) -> dict:
        r = self.call("kt00007", ACNT, {
            "qry_tp": "4", "stk_bond_tp": "0", "sell_tp": "0",
            "fr_ord_no": ord_no, "dmst_stex_tp": "KRX",
        })
        want = str(ord_no).lstrip("0")
        for row in r.get("acnt_ord_cntr_prps_dtl", []):
            if str(row.get("ord_no", "")).lstrip("0") == want:
                return {"qty": int(num(row.get("cntr_qty"))), "price": abs(num(row.get("cntr_uv")))}
        return {"qty": 0, "price": 0.0}

    def cancel(self, ord_no: str, code: str) -> None:
        self.call("kt10003", ORDR, {
            "dmst_stex_tp": "KRX", "orig_ord_no": ord_no, "stk_cd": code, "cncl_qty": "0",
        })
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_kiwoom.py -q`
Expected: 16개 모두 통과

---

### Task 3: 장부

**Files:**
- Create: `autotrade2/ledger.py`
- Test: `tests/test_ledger.py`

**Interfaces:**
- Produces: `ledger.Ledger(path=LEDGER_PATH)`
  - `.status(day: str) -> str | None`
  - `.last_target() -> dict | None` — 가장 최근 실행이 `done` 일 때만 그 목표 비중, 아니면 `None`
  - `.save_run(day, target: dict, status: str, equity: float)` — 같은 날은 덮어쓴다
  - `.add_order(day, code, side, qty, price, ord_no, filled_qty, fill_price)`
  - `.orders(day) -> list[tuple]` — `(code, side, qty, price, ord_no, filled_qty, fill_price)`
  - `.equity_curve() -> list[tuple[str, float]]`
  - `.close()`

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_ledger.py`:
```python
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
    assert ledger.orders("2026-11-18") == [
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
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_ledger.py -q`
Expected: FAIL — `ImportError` (`ledger` 모듈 없음)

- [ ] **Step 3: `autotrade2/ledger.py` 작성**

```python
"""모의투자 장부 (SQLite). 날짜는 'YYYY-MM-DD' 문자열이다."""
import json
import sqlite3
from pathlib import Path

LEDGER_PATH = Path(__file__).resolve().parent.parent / "data" / "ledger.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    day TEXT PRIMARY KEY,
    target TEXT NOT NULL,
    status TEXT NOT NULL,
    equity REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    code TEXT NOT NULL,
    side TEXT NOT NULL,
    qty INTEGER NOT NULL,
    price REAL,
    ord_no TEXT NOT NULL,
    filled_qty INTEGER NOT NULL,
    fill_price REAL NOT NULL
);
"""


class Ledger:
    def __init__(self, path: Path = LEDGER_PATH):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def status(self, day: str):
        row = self.db.execute("SELECT status FROM runs WHERE day = ?", (day,)).fetchone()
        return row[0] if row else None

    def last_target(self):
        """가장 최근 실행이 done일 때만 그 목표. partial 뒤에는 다시 맞춰야 하므로 None."""
        row = self.db.execute(
            "SELECT target, status FROM runs ORDER BY day DESC LIMIT 1"
        ).fetchone()
        if row is None or row[1] != "done":
            return None
        return json.loads(row[0])

    def save_run(self, day: str, target: dict, status: str, equity: float) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO runs (day, target, status, equity) VALUES (?, ?, ?, ?)",
            (day, json.dumps(target, sort_keys=True), status, equity),
        )
        self.db.commit()

    def add_order(self, day, code, side, qty, price, ord_no, filled_qty, fill_price) -> None:
        self.db.execute(
            "INSERT INTO orders (day, code, side, qty, price, ord_no, filled_qty, fill_price)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (day, code, side, qty, price, ord_no, filled_qty, fill_price),
        )
        self.db.commit()

    def orders(self, day: str) -> list:
        return self.db.execute(
            "SELECT code, side, qty, price, ord_no, filled_qty, fill_price"
            " FROM orders WHERE day = ? ORDER BY id",
            (day,),
        ).fetchall()

    def equity_curve(self) -> list:
        return self.db.execute("SELECT day, equity FROM runs ORDER BY day").fetchall()
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_ledger.py -q`
Expected: 6개 모두 통과

---

### Task 4: 하루 흐름

**Files:**
- Create: `autotrade2/trader.py`
- Test: `tests/test_trader.py`

**Interfaces:**
- Consumes: `config`, `rebalance.sells/buys`, `ledger.Ledger`, `kiwoom.KiwoomError`, `universe.ETFS`, `validate.BUILDERS`. 브로커는 `Kiwoom` 과 같은 메서드(`cash, holdings, price, sell_market, buy_limit, fill, cancel`)를 가진 객체다.
- Produces:
  - `trader.limit_price(price) -> int`
  - `trader.target_weights(closes) -> dict[str, float]`
  - `trader.run_day(day, closes, broker, ledger, dry_run=False, sleep=time.sleep, log=print) -> str` — 반환값은 `"skipped" | "unchanged" | "dry-run" | "done" | "partial"`

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_trader.py`:
```python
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
    assert ledger.orders("2026-11-18") == [(KODEX200, "buy", 124, 80_240.0, "1", 124, 80_240.0)]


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
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_trader.py -q`
Expected: FAIL — `ImportError` (`trader` 모듈 없음)

- [ ] **Step 3: `autotrade2/trader.py` 작성**

```python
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
    """체결을 기다려 장부에 적고 체결 수량을 돌려준다. 남은 수량은 취소한다."""
    fill = _wait_fill(broker, ord_no, qty, sleep)
    ledger.add_order(day, code, side, qty, price, ord_no, fill["qty"], fill["price"])
    if fill["qty"] < qty:
        log(f"{side.upper()} {code}: filled {fill['qty']}/{qty}, cancelling the rest")
        try:
            broker.cancel(ord_no, code)
        except KiwoomError as e:
            log(f"cancel failed: {e}")
    return fill["qty"]


def run_day(day: str, closes, broker, ledger, dry_run=False, sleep=time.sleep, log=print) -> str:
    if ledger.status(day) == "done":
        log(f"{day}: already done")
        return "skipped"

    target = target_weights(closes)
    held = {c: h for c, h in broker.holdings().items() if c in ETFS}
    shares = {c: h["qty"] for c, h in held.items()}
    prices = {c: broker.price(c) for c in sorted(set(target) | set(shares))}
    cash = broker.cash()
    total = cash["deposit"] + sum(q * prices[c] for c, q in shares.items())
    log(f"{day}: target={target} holdings={shares} equity={total:,.0f}")

    if target == ledger.last_target():
        log("target unchanged: no orders")
        if dry_run:
            return "dry-run"
        ledger.save_run(day, target, "done", total)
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
    plan = rebalance.buys(target, shares, limits, total, orderable, config.BAND, config.COMMISSION)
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
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_trader.py -q`
Expected: 11개 모두 통과

---

### Task 5: 실행 스크립트 (작성만, 실행 금지)

**Files:**
- Create: `scripts/check_kiwoom.py`, `scripts/trade_day.py`

**Interfaces:**
- Consumes: `kiwoom.Kiwoom`, `kiwoom.read_keys`, `ledger.Ledger`, `trader.run_day`, `data.fetch/save/load_panel`, `universe.ETFS/KODEX200`

- [ ] **Step 1: `scripts/check_kiwoom.py` 작성**

```python
"""키움 모의투자 서버 연결 점검. 조회만 하고 주문하지 않는다.

실행: python -m scripts.check_kiwoom
주의: 접근 토큰을 발급하므로 같은 앱키를 쓰는 다른 프로그램의 토큰이 무효가 된다.
"""
from autotrade2 import kiwoom
from autotrade2.universe import KODEX200


def main() -> None:
    broker = kiwoom.Kiwoom(*kiwoom.read_keys())
    print("server:", kiwoom.MOCK_URL)
    print("cash:", broker.cash())
    print("holdings:", broker.holdings())
    print("KODEX 200 price:", broker.price(KODEX200))
    raw = broker.call("kt00007", kiwoom.ACNT, {
        "qry_tp": "4", "stk_bond_tp": "0", "sell_tp": "0",
        "fr_ord_no": "", "dmst_stex_tp": "KRX",
    })
    rows = raw.get("acnt_ord_cntr_prps_dtl", [])
    print("kt00007 response keys:", sorted(raw))
    print("kt00007 rows:", len(rows), "row keys:", sorted(rows[0]) if rows else [])


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: `scripts/trade_day.py` 작성**

```python
"""모의투자 하루 실행. 거래일 09:10 이후에 한 번 돌린다.

실행: python -m scripts.trade_day            (실제 모의투자 주문)
      python -m scripts.trade_day --dry-run  (조회와 계산만)
"""
import argparse
import time
from datetime import date, datetime
from datetime import time as clock

from autotrade2 import data, kiwoom, trader
from autotrade2.ledger import Ledger
from autotrade2.universe import ETFS

OPEN_READY = clock(9, 5)  # 이 시각 전에는 오늘 봉이 없어 휴장으로 잘못 판단한다


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    today = date.today()
    if today.weekday() >= 5:
        print("weekend: nothing to do")
        return
    if datetime.now().time() < OPEN_READY:
        print("too early: run after 09:05")
        return

    for code in ETFS:
        data.save(code, data.fetch(code))
        time.sleep(0.3)
    _, closes = data.load_panel(list(ETFS))
    if closes.index[-1].date() != today:
        print("market closed today: no bar for today")
        return
    closes = closes.iloc[:-1]  # 오늘 봉은 미확정이라 신호에 쓰지 않는다

    broker = kiwoom.Kiwoom(*kiwoom.read_keys())
    ledger = Ledger()
    try:
        status = trader.run_day(today.isoformat(), closes, broker, ledger, dry_run=args.dry_run)
    finally:
        ledger.close()
    print("result:", status)


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: import 확인 (실행하지 않는다)**

Run:
```powershell
.\.venv\Scripts\python.exe -c "import scripts.check_kiwoom, scripts.trade_day; print('import ok')"
```
Expected: `import ok`. `main()` 을 부르지 않으므로 서버 호출이 없다.

- [ ] **Step 4: 실전 주소가 코드에 없는지 확인**

Run:
```powershell
Select-String -Path autotrade2\*.py, scripts\*.py -Pattern "//api\.kiwoom\.com" | Measure-Object | Select-Object -ExpandProperty Count
```
Expected: `0`

- [ ] **Step 5: 전체 테스트**

Run: `.\.venv\Scripts\python.exe -m pytest -q`
Expected: 기존 38개 + 새 41개 = 79개 모두 통과, 실패 0.
