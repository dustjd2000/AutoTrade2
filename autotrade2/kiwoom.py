"""키움 REST API 클라이언트. 모의투자와 실투자 서버를 지원하고, 모드는 만들 때 고른다.

필드명은 공식 문서가 아니라 공개된 실운영 코드에서 확인한 것이다
(docs/superpowers/specs/2026-11-17-paper-executor-design.md 4절).
"""
import json
import os
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

SERVERS = {"mock": "https://mockapi.kiwoom.com", "live": "https://api.kiwoom.com"}
MOCK_URL = SERVERS["mock"]
KEY_DIR = Path(
    os.environ.get("AUTOTRADE2_KEY_DIR", Path(__file__).resolve().parents[2] / "AutoTrade Env")
)
KEY_FILES = {
    "mock": ("모의투자_appkey.txt", "모의투자_secretkey.txt"),
    "live": ("kiwoom_appkey.txt", "kiwoom_secretkey.txt"),
}
# 0.25초 간격이면 1초 안의 4번째 호출이 HTTP 429로 거부됐다 (2026-11-18 모의투자 서버에서 확인)
CALL_INTERVAL = 1.0
RETRY_WAIT = 1.0                     # 호출 제한에 걸린 조회를 다시 보내기 전 대기(초)
SERVER_ERRORS = {502, 503, 504}      # 키움 서버의 일시적 오류
SERVER_RETRY_WAITS = (2.0, 5.0)      # 일시적 서버 오류 뒤 다시 보내기 전 대기(초)
RATE_LIMIT_CODES = {"1687", "1700"}  # 응답 본문으로 오는 호출 제한 코드
ORDER_APIS = {"kt10000", "kt10001", "kt10002", "kt10003"}  # 다시 보내면 이중 주문이 될 수 있다

ACNT = "/api/dostk/acnt"
ORDR = "/api/dostk/ordr"
STKINFO = "/api/dostk/stkinfo"


class KiwoomError(RuntimeError):
    pass


class RateLimited(KiwoomError):
    """호출 횟수 제한에 걸렸다."""


class ServerUnavailable(KiwoomError):
    """키움 서버가 일시적으로 응답하지 못했다(HTTP 502/503/504)."""


def read_keys(key_dir: Path = KEY_DIR, mode: str = "mock") -> tuple[str, str]:
    """(앱키, 시크릿키). 값은 어디에도 출력하지 않는다."""
    if mode not in KEY_FILES:
        raise KiwoomError(f"unknown mode: {mode}")

    def read(name: str) -> str:
        return (Path(key_dir) / name).read_text(encoding="utf-8-sig").strip()

    appkey_file, secret_file = KEY_FILES[mode]
    return read(appkey_file), read(secret_file)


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
        if e.code == 429:
            raise RateLimited("HTTP 429") from None
        if e.code in SERVER_ERRORS:
            raise ServerUnavailable(f"HTTP {e.code}") from None
        raise KiwoomError(f"HTTP {e.code}") from None
    try:
        return json.loads(text)
    except ValueError:
        # 점검 중에는 JSON이 아니라 HTML이 온다
        raise KiwoomError("non-JSON response") from None


class Kiwoom:
    def __init__(self, appkey: str, secretkey: str, mode: str = "mock", post=post,
                 sleep=time.sleep):
        if mode not in SERVERS:
            raise KiwoomError(f"unknown mode: {mode}")
        self.mode = mode
        self._base = SERVERS[mode]
        self._appkey = appkey
        self._secretkey = secretkey
        self._post = post
        self._sleep = sleep
        self._token = None

    def _post_retry(self, url, headers, body) -> dict:
        """토큰 발급과 조회용. 일시적 서버 오류면 다시 보낸다. 주문에는 쓰지 않는다."""
        for wait in SERVER_RETRY_WAITS:
            try:
                return self._post(url, headers, body)
            except ServerUnavailable:
                self._sleep(wait)
        return self._post(url, headers, body)

    def _issue_token(self) -> None:
        r = self._post_retry(
            self._base + "/oauth2/token",
            {},
            {"grant_type": "client_credentials", "appkey": self._appkey, "secretkey": self._secretkey},
        )
        if not r.get("token"):
            raise KiwoomError(f"token issue failed: {r.get('return_code')} {r.get('return_msg')}")
        self._token = r["token"]

    def call(self, api_id: str, path: str, body: dict) -> dict:
        if self._token is None:
            self._issue_token()
        # 조회는 호출 제한에 걸리면 한 번 더 보낸다. 주문은 다시 보내지 않는다
        attempts = 1 if api_id in ORDER_APIS else 2
        send = self._post if api_id in ORDER_APIS else self._post_retry
        for attempt in range(attempts):
            self._sleep(CALL_INTERVAL)
            try:
                r = send(
                    self._base + path,
                    {"api-id": api_id, "authorization": f"Bearer {self._token}"},
                    body,
                )
                if str(r.get("return_code")) in RATE_LIMIT_CODES:
                    raise RateLimited(
                        f"{api_id} rate limited: {r.get('return_code')} {r.get('return_msg')}"
                    )
                break
            except RateLimited:
                if attempt == attempts - 1:
                    raise
                self._sleep(RETRY_WAIT)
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

    def fill(self, ord_no: str, day: str = None) -> dict:
        # ord_dt를 빼면 장 마감 뒤에는 빈 결과가 온다 (2026-11-18 21시 모의투자 서버에서 확인)
        r = self.call("kt00007", ACNT, {
            "ord_dt": day or date.today().strftime("%Y%m%d"),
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
