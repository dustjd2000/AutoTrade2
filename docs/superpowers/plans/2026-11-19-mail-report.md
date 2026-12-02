# Mail Report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 주문이 나간 날, 일부 체결, 오류, 15:00까지 미실행인 날에 앱이 Gmail로 결과를 보낸다.

**Architecture:** 새 `autotrade2/mailer.py`가 제목·본문 생성(순수 함수)과 Gmail 발송을 맡는다. `settings.py`에 `mail_to`를 더한다. `ui.py`는 주문 작업 결과를 처리하는 `_drain`과 30초 주기 `_tick`에서 메일을 별도 스레드로 보내고, 설정 탭에 주소 입력·테스트 메일 버튼을 둔다.

**Tech Stack:** Python 3.14 표준 라이브러리(`smtplib`, `email.message`), tkinter, pytest.

설계서: `docs/superpowers/specs/2026-11-19-mail-report-design.md`

## Global Constraints

- 작업 폴더는 `c:\Users\dustjd1990\Desktop\Project\AutoTrade2` 이다. 이 폴더 밖의 파일은 읽지도 고치지도 않는다. `Desktop\Project\AutoTrade` 와 `Desktop\Project\AutoTrade Env` 폴더는 열지 않는다.
- **실제 메일을 보내지 않는다. 실제 키움 서버를 호출하지 않는다. UI를 띄우지 않는다.** `scripts/*.py`, `AutoTrade2.bat`, 어떤 `main()` 도 실행하지 않는다. 사용자가 지금 앱을 켜 두고 있다. 검증은 pytest와 import 확인까지다.
- **테스트가 실제 `data/settings.json`, `data/ledger.db` 를 만들거나 쓰면 안 된다.** 테스트는 항상 `tmp_path` 를 쓴다.
- 고치는 파일: `autotrade2/settings.py`, `autotrade2/ui.py`, `tests/test_settings.py`, `tests/test_ui.py`. 새 파일: `autotrade2/mailer.py`, `tests/test_mailer.py`. 그 밖의 파일은 고치지 않는다.
- 셸은 Windows PowerShell 5.1 이다. `&&`, `||` 는 쓸 수 없다. Python은 `.\.venv\Scripts\python.exe` 로 실행한다(시스템 `python` 은 스토어 stub이라 동작하지 않는다).
- git 명령을 쓰지 않는다(git 저장소가 아니다). 의존성을 추가하지 않는다. 파일은 UTF-8 로 쓴다.
- 코드·식별자·로그 문자열은 영어, docstring과 주석은 한국어로 짧게, 화면과 메일에 보이는 글자는 한국어로 쓴다.
- 앱 비밀번호를 화면, 로그, 예외 메시지에 넣지 않는다.
- 계획의 코드를 그대로 쓴다. 테스트가 통과하지 않으면 먼저 옮겨 적은 것을 확인한다. 그래도 실패하면 오타 수준은 최소로 고치고 전후를 정확히 보고하며, 동작이나 테스트의 검증 의도를 바꿔야 하면 고치지 말고 pytest 출력 전문과 함께 보고한다.

---

### Task 1: 설정에 메일 주소

**Files:**
- Modify: `autotrade2/settings.py`
- Test: `tests/test_settings.py`

**Interfaces:**
- Produces: `settings.load(path)["mail_to"]` (str, 기본 `""`), `settings.save({"mail_to": str}, path)` (빈 문자열이거나 `@`가 정확히 하나여야 함, 아니면 `ValueError`), `settings.valid_mail(text) -> bool`.

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_settings.py` 맨 위의 `D` 를 다음으로 바꾼다:

```python
D = {"mode": "mock", "live_budget": 0, "auto_trade_mock": True, "auto_trade_live": False,
     "mail_to": ""}
```

파일 끝에 추가:

```python
def test_mail_to_round_trip(tmp_path):
    path = tmp_path / "s.json"
    settings.save({"mail_to": "me@gmail.com"}, path)
    assert settings.load(path)["mail_to"] == "me@gmail.com"
    settings.save({"mail_to": ""}, path)
    assert settings.load(path)["mail_to"] == ""


def test_mail_to_must_be_empty_or_one_at(tmp_path):
    path = tmp_path / "s.json"
    path.write_text('{"mail_to": "a@b@c"}', encoding="utf-8")
    assert settings.load(path)["mail_to"] == ""
    path.write_text('{"mail_to": 5}', encoding="utf-8")
    assert settings.load(path)["mail_to"] == ""
    with pytest.raises(ValueError):
        settings.save({"mail_to": "nope"}, path)
    with pytest.raises(ValueError):
        settings.save({"mail_to": None}, path)


def test_valid_mail():
    assert settings.valid_mail("") is True
    assert settings.valid_mail("me@gmail.com") is True
    assert settings.valid_mail("nope") is False
    assert settings.valid_mail("a@b@c") is False
```

- [ ] **Step 2: 실패 확인** — `.\.venv\Scripts\python.exe -m pytest tests/test_settings.py -q` → 새 테스트와 `D` 를 쓰는 기존 테스트가 실패

- [ ] **Step 3: `autotrade2/settings.py` 수정**

모듈 docstring 첫 줄을 다음으로 바꾼다:

```python
"""사용 모드(모의투자/실투자), 실투자 운용 한도, 모드별 자동 매매 켜기/끄기, 메일 보고 주소. data/settings.json에 저장한다."""
```

`DEFAULTS` 를 다음으로 바꾼다:

```python
DEFAULTS = {"mode": "mock", "live_budget": 0, "auto_trade_mock": True, "auto_trade_live": False,
            "mail_to": ""}
```

`DEFAULTS` 아래에 함수를 추가한다:

```python
def valid_mail(text: str) -> bool:
    """빈 문자열(메일 끔)이거나 @가 하나 있는 주소."""
    return text == "" or text.count("@") == 1
```

`load` 의 `for key in AUTO_KEYS:` 반복문 다음, `return out` 앞에 추가:

```python
    mail = saved.get("mail_to")
    if isinstance(mail, str) and valid_mail(mail):
        out["mail_to"] = mail
```

`save` 의 `for key in AUTO_KEYS:` 검사 반복문 다음, `Path(path).parent.mkdir(...)` 앞에 추가:

```python
    if not isinstance(out["mail_to"], str) or not valid_mail(out["mail_to"]):
        raise ValueError("mail_to must be empty or an email address")
```

- [ ] **Step 4: 통과 확인** — `.\.venv\Scripts\python.exe -m pytest tests/test_settings.py -q` → 전부 통과(9개)

---

### Task 2: 메일 모듈

**Files:**
- Create: `autotrade2/mailer.py`
- Test: `tests/test_mailer.py`

**Interfaces:**
- Consumes: `autotrade2.kiwoom.KEY_DIR` (키 폴더 Path), `autotrade2.universe.ETFS` (코드 → 종목명).
- Produces:
  - `mailer.subject(mode, day, kind, orders=(), detail="") -> str`
  - `mailer.body(mode, day, kind, orders=(), equity=None, detail="") -> str`
  - `kind` 는 `"done"`, `"partial"`, `"error"`, `"missed"` 중 하나. `orders` 행은 `Ledger.orders(day)` 형식 `(code, side, qty, price, ord_no, filled_qty, fill_price)`, 시장가 주문은 `price` 가 `None`.
  - `mailer.read_password(key_dir=None) -> str`
  - `mailer.send(to, subject_text, body_text, password, smtp=smtplib.SMTP_SSL) -> None`
  - `mailer.deliver(to, subject_text, body_text, key_dir=None, smtp=smtplib.SMTP_SSL) -> None`
  - `mailer.MailError` (RuntimeError)

- [ ] **Step 1: 실패하는 테스트 작성** — `tests/test_mailer.py`:

```python
import smtplib

import pytest

from autotrade2 import mailer
from autotrade2.universe import ETFS

ORDERS = [
    ("153130", "buy", 5, 113580.0, "0012064", 5, 113247.0),
    ("069500", "sell", 3, None, "0012065", 3, 40000.0),
]


def test_subject_variants():
    assert (mailer.subject("mock", "2026-11-20", "done", ORDERS)
            == "[AutoTrade2 모의투자] 2026-11-20 완료 — 체결 8/8주")
    partial = [("153130", "buy", 44, 113570.0, "1", 38, 113230.0)]
    assert (mailer.subject("live", "2026-11-20", "partial", partial)
            == "[AutoTrade2 실투자] 2026-11-20 일부 체결 — 체결 38/44주")
    assert mailer.subject("mock", "2026-11-20", "error") == "[AutoTrade2 모의투자] 2026-11-20 오류"
    assert (mailer.subject("mock", "2026-11-20", "missed", detail="앱키 없음")
            == "[AutoTrade2 모의투자] 2026-11-20 실행 안 됨 — 앱키 없음")


def test_body_lists_orders_and_equity():
    text = mailer.body("mock", "2026-11-20", "done", ORDERS, 4_983_315.0)
    assert text.startswith("모드: 모의투자\n날짜: 2026-11-20\n결과: 완료\n순자산: 4,983,315원\n")
    assert f"- 매수 {ETFS['153130']} 5주 / 지정가 113,580원 / 체결 5주 @ 113,247원" in text
    assert f"- 매도 {ETFS['069500']} 3주 / 시장가 / 체결 3주 @ 40,000원" in text


def test_body_without_ledger_record():
    text = mailer.body("mock", "2026-11-20", "error", detail="KiwoomError: boom")
    assert "순자산" not in text and "주문" not in text
    assert text.endswith("\n오류: KiwoomError: boom\n")


def test_missed_body_has_reason():
    text = mailer.body("live", "2026-11-20", "missed", detail="앱키 없음")
    assert "결과: 실행 안 됨" in text and text.endswith("\n사유: 앱키 없음\n")


def test_read_password_strips_spaces(tmp_path):
    (tmp_path / mailer.PASSWORD_FILE).write_text("abcd efgh ijkl mnop\n", encoding="utf-8")
    assert mailer.read_password(tmp_path) == "abcdefghijklmnop"


def test_read_password_missing_file(tmp_path):
    with pytest.raises(mailer.MailError, match="password file missing"):
        mailer.read_password(tmp_path)


class FakeSMTP:
    last = None

    def __init__(self, host, port, timeout):
        self.args = (host, port, timeout)
        self.logins = []
        self.sent = []
        FakeSMTP.last = self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def login(self, user, password):
        self.logins.append((user, password))

    def send_message(self, msg):
        self.sent.append(msg)


def test_send_uses_gmail_ssl_and_same_address():
    mailer.send("me@gmail.com", "S", "B\n", "pw-123", smtp=FakeSMTP)
    server = FakeSMTP.last
    assert server.args == ("smtp.gmail.com", 465, 30)
    assert server.logins == [("me@gmail.com", "pw-123")]
    (msg,) = server.sent
    assert msg["From"] == msg["To"] == "me@gmail.com"
    assert msg["Subject"] == "S"
    assert msg.get_content() == "B\n"


class RejectingSMTP(FakeSMTP):
    def login(self, user, password):
        raise smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")


def test_send_error_hides_password():
    with pytest.raises(mailer.MailError) as info:
        mailer.send("me@gmail.com", "S", "B\n", "pw-123", smtp=RejectingSMTP)
    assert str(info.value) == "SMTPAuthenticationError 535"
    assert "pw-123" not in str(info.value)


def test_deliver_reads_the_password_file(tmp_path):
    (tmp_path / mailer.PASSWORD_FILE).write_text("abcd efgh ijkl mnop", encoding="utf-8")
    mailer.deliver("me@gmail.com", "S", "B\n", key_dir=tmp_path, smtp=FakeSMTP)
    assert FakeSMTP.last.logins == [("me@gmail.com", "abcdefghijklmnop")]
```

- [ ] **Step 2: 실패 확인** — `.\.venv\Scripts\python.exe -m pytest tests/test_mailer.py -q` → `ImportError` (`mailer` 없음)

- [ ] **Step 3: `autotrade2/mailer.py` 작성**

```python
"""Gmail로 매매 결과를 보낸다. 보내는 주소와 받는 주소는 같다.

설계서: docs/superpowers/specs/2026-11-19-mail-report-design.md
앱 비밀번호는 화면, 로그, 예외 메시지에 넣지 않는다.
"""
import smtplib
from email.message import EmailMessage
from pathlib import Path

from autotrade2 import kiwoom
from autotrade2.universe import ETFS

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
TIMEOUT = 30
PASSWORD_FILE = "구글 이메일 STMP 앱비밀번호.txt"  # 실제 파일명 철자 그대로
MODE_TEXT = {"mock": "모의투자", "live": "실투자"}
KIND_TEXT = {"done": "완료", "partial": "일부 체결", "error": "오류", "missed": "실행 안 됨"}
SIDE_TEXT = {"buy": "매수", "sell": "매도"}


class MailError(RuntimeError):
    pass


def won(x) -> str:
    return f"{x:,.0f}"


def subject(mode, day, kind, orders=(), detail="") -> str:
    head = f"[AutoTrade2 {MODE_TEXT[mode]}] {day} {KIND_TEXT[kind]}"
    if kind in ("done", "partial") and orders:
        filled = sum(o[5] for o in orders)
        qty = sum(o[2] for o in orders)
        return f"{head} — 체결 {filled}/{qty}주"
    if kind == "missed" and detail:
        return f"{head} — {detail}"
    return head


def body(mode, day, kind, orders=(), equity=None, detail="") -> str:
    """orders 행은 Ledger.orders(day) 형식: (code, side, qty, price, ord_no, filled_qty, fill_price)."""
    lines = [f"모드: {MODE_TEXT[mode]}", f"날짜: {day}", f"결과: {KIND_TEXT[kind]}"]
    if equity is not None:
        lines.append(f"순자산: {won(equity)}원")
    if orders:
        lines += ["", "주문"]
        for code, side, qty, price, _, filled, fill_price in orders:
            limit = "시장가" if price is None else f"지정가 {won(price)}원"
            lines.append(f"- {SIDE_TEXT.get(side, side)} {ETFS.get(code, code)} {qty}주 / {limit} / "
                         f"체결 {filled}주 @ {won(fill_price)}원")
    if detail:
        lines += ["", ("사유: " if kind == "missed" else "오류: ") + detail]
    return "\n".join(lines) + "\n"


def read_password(key_dir=None) -> str:
    """앱 비밀번호. Gmail이 보여 주는 4글자 묶음 사이의 공백은 지운다."""
    path = Path(key_dir or kiwoom.KEY_DIR) / PASSWORD_FILE
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        raise MailError("password file missing") from None
    return "".join(text.split())


def send(to, subject_text, body_text, password, smtp=smtplib.SMTP_SSL) -> None:
    msg = EmailMessage()
    msg["From"] = to
    msg["To"] = to
    msg["Subject"] = subject_text
    msg.set_content(body_text)
    try:
        with smtp(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT) as server:
            server.login(to, password)
            server.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        # 예외 종류와 응답 코드만 남긴다
        raise MailError(f"{type(e).__name__} {getattr(e, 'smtp_code', '')}".strip()) from None


def deliver(to, subject_text, body_text, key_dir=None, smtp=smtplib.SMTP_SSL) -> None:
    send(to, subject_text, body_text, read_password(key_dir), smtp=smtp)
```

- [ ] **Step 4: 통과 확인** — `.\.venv\Scripts\python.exe -m pytest tests/test_mailer.py -q` → 9개 통과

---

### Task 3: 주문 결과와 미실행 메일 (UI 동작)

**Files:**
- Modify: `autotrade2/ui.py`
- Test: `tests/test_ui.py`

**Interfaces:**
- Consumes: Task 1의 `settings.load(path)["mail_to"]`, Task 2의 `mailer.subject`, `mailer.body`, `mailer.deliver`, `mailer.MailError`. 기존 `Ledger.orders(day)`, `Ledger.last_run()`, `Ledger.status(day)`.
- Produces (Task 4가 씀): `App.mail_to() -> str`, `App._send_mail(subject_text, body_text)`, `App.mail_thread` (마지막 발송 스레드 또는 None), `App.maybe_mail_missed(now=None) -> bool`, `App.missed_reason(now) -> str`, 주문 버튼의 작업 종류 `"order"`.

- [ ] **Step 1: 실패하는 테스트 작성** — `tests/test_ui.py` 맨 위 import 를 다음으로 바꾼다:

```python
import time
import tkinter as tk
from datetime import date, datetime

import pytest

from autotrade2 import kiwoom, mailer, runner, settings, ui
from autotrade2.ledger import Ledger
```

파일 끝에 추가:

```python
# ── 메일 보고 ────────────────────────────────────────────────

REAL_TODAY = date.today().isoformat()


def mail_app(root, tmp_path, monkeypatch, address="me@gmail.com"):
    """메일 주소가 저장된 앱 + 가짜 발송 기록."""
    app = make_app(root, tmp_path)
    settings.save({"mail_to": address}, tmp_path / "settings.json")
    sent = []
    monkeypatch.setattr(ui.mailer, "deliver",
                        lambda to, s, b, key_dir=None: sent.append((to, s, b)))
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
```

- [ ] **Step 2: 실패 확인** — `.\.venv\Scripts\python.exe -m pytest tests/test_ui.py -q` → 새 테스트들이 실패(`mail_thread`, `maybe_mail_missed` 없음 등)

- [ ] **Step 3: `autotrade2/ui.py` 수정**

(a) 모듈 docstring 마지막 문장(`...10분마다 다시 시도한다.`) 뒤에 한 줄 추가:

```
주문이 나간 날, 일부 체결, 오류, 15:00까지 미실행이면 설정의 Gmail 주소로 메일을 보낸다.
```

(b) import 줄 `from autotrade2 import config, kiwoom, runner, settings` 를 다음으로 바꾼다:

```python
from autotrade2 import config, kiwoom, mailer, runner, settings
```

(c) 상수 `RESULT_TEXT` 정의 아래에 추가:

```python
ORDER_JOBS = ("trade", "order")  # 메일을 보내는 작업: 자동 매매, 주문 버튼
```

(d) `App.__init__` 의 속성들:

```python
        self.job_kind = "manual"  # manual(버튼) / refresh(자동 조회) / trade(자동 매매)
```
를
```python
        self.job_kind = "manual"  # manual(점검·연습) / order(주문 버튼) / refresh(자동 조회) / trade(자동 매매)
```
로 바꾸고, `self.auto_error = None ...` 줄 아래에 추가:

```python
        self.missed_mailed = None  # "실행 안 됨" 메일을 보낸 날짜
        self.mail_thread = None  # 마지막 메일 발송 스레드
```

(e) `_tick` 을 다음으로 바꾼다:

```python
    def _tick(self) -> None:
        if not self.maybe_auto_trade() and market_hours(datetime.now()):
            self.refresh_account()
        self.maybe_mail_missed()
        self.show_auto_status()
        self.root.after(REFRESH_MS, self._tick)
```

(f) `on_trade` 마지막 줄을 다음으로 바꾼다:

```python
        self._start(lambda log: ("status", runner.run_today(False, log, **args)),
                    kind="order", trading=True)
```

(g) `# ── 백그라운드 작업 ──` 구분 주석 바로 앞에 새 구역을 추가한다:

```python
    # ── 메일 ─────────────────────────────────────────────────

    def mail_to(self) -> str:
        return settings.load(self.settings_path)["mail_to"]

    def _send_mail(self, subject_text, body_text) -> None:
        """별도 스레드에서 보낸다. 결과는 로그 한 줄로만 남긴다. 주소가 없으면 보내지 않는다."""
        to, key_dir = self.mail_to(), self.key_dir
        if not to:
            return

        def work() -> None:
            try:
                mailer.deliver(to, subject_text, body_text, key_dir)
                self.events.put(("log", "mail sent: " + subject_text))
            except mailer.MailError as e:
                self.events.put(("log", f"mail failed: {e}"))
            except Exception as e:  # 메시지에 비밀번호가 섞일 수 있어 종류만 남긴다
                self.events.put(("log", f"mail failed: {type(e).__name__}"))

        self.mail_thread = threading.Thread(target=work, daemon=True)
        self.mail_thread.start()

    def _mail_result(self, kind, detail="") -> None:
        """주문 작업 결과 메일. done은 주문이 있었을 때만 보낸다."""
        day = datetime.now().date().isoformat()
        book = Ledger(self.ledger_path())
        try:
            orders = book.orders(day)
            last = book.last_run()
        finally:
            book.close()
        if kind == "done" and not orders:
            return
        equity = last[2] if last and last[0] == day else None
        self._send_mail(mailer.subject(self.mode, day, kind, orders, detail),
                        mailer.body(self.mode, day, kind, orders, equity, detail))

    def missed_reason(self, now) -> str:
        today = now.date().isoformat()
        if self.auto_error and self.auto_error[0] == today:
            return "오류 — " + self.auto_error[1]
        if self.retry_at is not None and self.retry_at.date() == now.date():
            return "장이 열리지 않은 것으로 보임 (휴장일?)"
        if not runner.keys_present(self.key_dir, self.mode):
            return "앱키 없음"
        return "자동 매매가 시작되지 않음"

    def maybe_mail_missed(self, now=None) -> bool:
        """평일 15:00이 지나도 오늘 장부 기록이 없으면 하루 한 번 알린다."""
        now = now or datetime.now()
        today = now.date().isoformat()
        if (not self.mail_to() or now.weekday() >= 5 or now.time() <= AUTO_TRADE_UNTIL
                or self.missed_mailed == today
                or not settings.load(self.settings_path)[f"auto_trade_{self.mode}"]
                or (self.busy and self.job_kind in ORDER_JOBS)):
            return False
        book = Ledger(self.ledger_path())
        try:
            status = book.status(today)
        finally:
            book.close()
        if status is not None:
            return False
        self.missed_mailed = today
        reason = self.missed_reason(now)
        self._send_mail(mailer.subject(self.mode, today, "missed", detail=reason),
                        mailer.body(self.mode, today, "missed", detail=reason))
        return True

```

(h) `_drain` 의 오류 분기:

```python
                else:
                    if trade:
                        self.auto_error = (datetime.now().date().isoformat(), payload)
                    self.log("error: " + payload)
                    messagebox.showerror("오류", payload)
```
를 다음으로 바꾼다(팝업이 메일을 늦추지 않도록 메일을 먼저 보낸다):

```python
                else:
                    if trade:
                        self.auto_error = (datetime.now().date().isoformat(), payload)
                    if self.job_kind in ORDER_JOBS:
                        self._mail_result("error", payload)
                    self.log("error: " + payload)
                    messagebox.showerror("오류", payload)
```

같은 `_drain` 의 결과 분기에서

```python
                    self.log("result: " + RESULT_TEXT.get(value, str(value)))
```
바로 다음 줄에 추가:

```python
                    if self.job_kind in ORDER_JOBS and value in ("done", "partial"):
                        self._mail_result(value)
```

- [ ] **Step 4: 통과 확인** — `.\.venv\Scripts\python.exe -m pytest tests/test_ui.py -q` → 전부 통과

---

### Task 4: 설정 탭의 메일 보고 상자

**Files:**
- Modify: `autotrade2/ui.py`
- Test: `tests/test_ui.py`

**Interfaces:**
- Consumes: Task 1의 `settings.save({"mail_to": ...})`, Task 2의 `mailer.deliver`, `mailer.MailError`, Task 3의 `App.mail_to()`.
- Produces: `App.mail_var` (tk.StringVar), `App.on_mail_save()`, `App.on_mail_test()`.

- [ ] **Step 1: 실패하는 테스트 작성** — `tests/test_ui.py` 끝에 추가:

```python
def test_mail_address_is_saved(root, tmp_path, monkeypatch):
    app = make_app(root, tmp_path)
    infos = capture(monkeypatch, "showinfo")
    app.mail_var.set("  me@gmail.com ")
    app.on_mail_save()
    assert settings.load(tmp_path / "settings.json")["mail_to"] == "me@gmail.com"
    assert app.mail_var.get() == "me@gmail.com" and len(infos) == 1


def test_bad_mail_address_is_refused(root, tmp_path, monkeypatch):
    app = make_app(root, tmp_path)
    errors = capture(monkeypatch, "showerror")
    app.mail_var.set("nope")
    app.on_mail_save()
    assert settings.load(tmp_path / "settings.json")["mail_to"] == ""
    assert len(errors) == 1


def test_mail_box_shows_saved_address(root, tmp_path):
    settings.save({"mail_to": "me@gmail.com"}, tmp_path / "settings.json")
    app = make_app(root, tmp_path)
    assert app.mail_var.get() == "me@gmail.com"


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
```

- [ ] **Step 2: 실패 확인** — `.\.venv\Scripts\python.exe -m pytest tests/test_ui.py -q` → 새 테스트들이 실패(`mail_var` 없음)

- [ ] **Step 3: `autotrade2/ui.py` 수정**

(a) `KEY_NOTE` 정의 아래에 상수 추가:

```python
MAIL_NOTE = "앱 비밀번호를 만든 Gmail 주소를 입력하세요. 그 주소로 보내고 받습니다. 비우면 보내지 않습니다."
```

(b) 메일 상자가 들어갈 자리를 위해 창 높이를 늘린다. `root.geometry("920x680")` 를 `root.geometry("920x760")` 으로 바꾼다.

(c) 설정 탭의

```python
        ttk.Label(settings_tab, text=f"키 파일 위치: {self.key_dir or kiwoom.KEY_DIR}").pack(
            anchor="w", pady=(8, 0))
```
바로 다음에 추가:

```python
        mail_box = ttk.LabelFrame(settings_tab, text="메일 보고", padding=8)
        mail_box.pack(fill="x", pady=(8, 0))
        ttk.Label(mail_box, text=MAIL_NOTE, foreground="gray").pack(anchor="w")
        mail_row = ttk.Frame(mail_box)
        mail_row.pack(fill="x", pady=(6, 0))
        ttk.Label(mail_row, text="Gmail 주소").pack(side="left")
        self.mail_var = tk.StringVar(value=saved["mail_to"])
        ttk.Entry(mail_row, textvariable=self.mail_var, width=36).pack(side="left", padx=4)
        ttk.Button(mail_row, text="저장", command=self.on_mail_save).pack(side="left", padx=(8, 0))
        ttk.Button(mail_row, text="테스트 메일 보내기",
                   command=self.on_mail_test).pack(side="left", padx=(8, 0))
```

(d) `on_budget` 메서드 바로 다음에 추가:

```python
    def on_mail_save(self) -> None:
        text = self.mail_var.get().strip()
        try:
            settings.save({"mail_to": text}, self.settings_path)
        except ValueError:
            messagebox.showerror("메일 보고", "Gmail 주소를 확인하세요 (@가 하나 있어야 합니다).")
            return
        self.mail_var.set(text)
        messagebox.showinfo("메일 보고", "저장했습니다." if text else "메일 보고를 껐습니다.")

    def on_mail_test(self) -> None:
        """저장된 주소로 바로 보낸다(보내는 동안 화면이 잠깐 멈출 수 있다). 결과를 팝업으로 알린다."""
        to = self.mail_to()
        if not to:
            messagebox.showinfo("테스트 메일", "먼저 Gmail 주소를 저장하세요.")
            return
        day = datetime.now().date().isoformat()
        try:
            mailer.deliver(to, f"[AutoTrade2] {day} 테스트 메일",
                           "AutoTrade2 메일 보고 설정이 동작합니다.\n", self.key_dir)
        except mailer.MailError as e:
            messagebox.showerror("테스트 메일", f"보내지 못했습니다: {e}")
            return
        except Exception as e:  # 메시지에 비밀번호가 섞일 수 있어 종류만 보인다
            messagebox.showerror("테스트 메일", f"보내지 못했습니다: {type(e).__name__}")
            return
        self.log("mail sent: test")
        messagebox.showinfo("테스트 메일", f"{to} 로 보냈습니다.")
```

- [ ] **Step 4: 통과 확인** — `.\.venv\Scripts\python.exe -m pytest tests/test_ui.py -q` → 전부 통과

---

### Task 5: 전체 확인

- [ ] **Step 1: 전체 테스트와 import**

```powershell
$before = (Get-FileHash data\settings.json).Hash
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -c "import scripts.run_ui, autotrade2.ui, autotrade2.mailer; print('import ok')"
(Get-FileHash data\settings.json).Hash -eq $before
```
Expected: 전부 통과(실패 0), `import ok`, `True` (테스트가 실제 설정 파일을 바꾸지 않았다).

- [ ] **Step 2: 실제 발송 확인 (사람이 한다 — 에이전트는 하지 않는다)**

사용자 확인을 받은 뒤 앱을 다시 켜고, 설정 탭에서 Gmail 주소를 저장하고 "테스트 메일 보내기"를 눌러 메일이 오는지 본다.
