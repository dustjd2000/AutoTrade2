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


def test_body_shows_order_time_when_present_and_works_without():
    timed = [("153130", "buy", 5, 113580.0, "1", 5, 113247.0, "2026-11-20 09:10:31"),
             ("069500", "sell", 3, None, "2", 3, 40000.0, None)]
    text = mailer.body("mock", "2026-11-20", "done", timed)
    assert f"- 09:10:31 매수 {ETFS['153130']} 5주" in text
    assert f"- 매도 {ETFS['069500']} 3주 / 시장가" in text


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


def test_send_logs_in_as_sender_and_sets_headers():
    mailer.send("me@gmail.com", "you@x.com", "S", "B\n", "pw-123", smtp=FakeSMTP)
    server = FakeSMTP.last
    assert server.args == ("smtp.gmail.com", 465, 30)
    assert server.logins == [("me@gmail.com", "pw-123")]
    (msg,) = server.sent
    assert msg["From"] == "me@gmail.com" and msg["To"] == "you@x.com"
    assert msg["Subject"] == "S"
    assert msg.get_content() == "B\n"


class RejectingSMTP(FakeSMTP):
    def login(self, user, password):
        raise smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")


def test_send_error_hides_password():
    with pytest.raises(mailer.MailError) as info:
        mailer.send("me@gmail.com", "me@gmail.com", "S", "B\n", "pw-123", smtp=RejectingSMTP)
    assert str(info.value) == "auth rejected 535"
    assert "pw-123" not in str(info.value)


class DroppingSMTP(FakeSMTP):
    def login(self, user, password):
        raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")


def test_disconnect_during_login_is_reported_as_auth_rejected():
    with pytest.raises(mailer.MailError, match="auth rejected"):
        mailer.send("me@gmail.com", "me@gmail.com", "S", "B\n", "pw-123", smtp=DroppingSMTP)


def test_deliver_reads_the_password_file(tmp_path):
    (tmp_path / mailer.PASSWORD_FILE).write_text("abcd efgh ijkl mnop", encoding="utf-8")
    mailer.deliver("me@gmail.com", "you@x.com", "S", "B\n", key_dir=tmp_path, smtp=FakeSMTP)
    assert FakeSMTP.last.logins == [("me@gmail.com", "abcdefghijklmnop")]


def test_save_password_strips_spaces(tmp_path):
    mailer.save_password(" abcd efgh\nijkl mnop ", tmp_path / "env")
    path = tmp_path / "env" / mailer.PASSWORD_FILE
    assert path.read_text(encoding="utf-8") == "abcdefghijklmnop"
    assert mailer.read_password(tmp_path / "env") == "abcdefghijklmnop"


@pytest.mark.parametrize("value", ["", "   ", "\n"])
def test_save_password_rejects_empty(tmp_path, value):
    with pytest.raises(ValueError):
        mailer.save_password(value, tmp_path)
    assert not (tmp_path / mailer.PASSWORD_FILE).exists()


def test_password_present(tmp_path):
    assert mailer.password_present(tmp_path) is False
    (tmp_path / mailer.PASSWORD_FILE).write_text("  \n", encoding="utf-8")
    assert mailer.password_present(tmp_path) is False
    mailer.save_password("abcd", tmp_path)
    assert mailer.password_present(tmp_path) is True
