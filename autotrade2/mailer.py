"""Gmail로 매매 결과를 보낸다. 보내는 주소(Gmail 계정)와 받는 주소는 설정에서 따로 정한다.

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
    """orders 행은 Ledger.orders(day) 형식: (code, side, qty, price, ord_no, filled_qty, fill_price[, ts])."""
    lines = [f"모드: {MODE_TEXT[mode]}", f"날짜: {day}", f"결과: {KIND_TEXT[kind]}"]
    if equity is not None:
        lines.append(f"순자산: {won(equity)}원")
    if orders:
        lines += ["", "주문"]
        for code, side, qty, price, _, filled, fill_price, *rest in orders:
            at = f"{rest[0][11:]} " if rest and rest[0] else ""  # ts 'YYYY-MM-DD HH:MM:SS' 의 시각 부분
            limit = "시장가" if price is None else f"지정가 {won(price)}원"
            lines.append(f"- {at}{SIDE_TEXT.get(side, side)} {ETFS.get(code, code)} {qty}주 / {limit} / "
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


def save_password(value: str, key_dir=None) -> None:
    """앱 비밀번호를 파일로 저장한다(공백은 모두 지운다). 값은 어디에도 출력하지 않는다."""
    text = "".join(value.split())
    if not text:
        raise ValueError("password must not be empty")
    folder = Path(key_dir or kiwoom.KEY_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / PASSWORD_FILE).write_text(text, encoding="utf-8")


def password_present(key_dir=None) -> bool:
    try:
        return bool(read_password(key_dir))
    except MailError:
        return False


def send(sender, to, subject_text, body_text, password, smtp=smtplib.SMTP_SSL) -> None:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    msg["Subject"] = subject_text
    msg.set_content(body_text)
    try:
        with smtp(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT) as server:
            try:
                server.login(sender, password)
            except smtplib.SMTPAuthenticationError as e:
                raise MailError(f"auth rejected {e.smtp_code}") from None
            except smtplib.SMTPServerDisconnected:
                # Gmail은 첫 인증 방식에 535를 답하고, smtplib이 다음 방식을 시도하면 연결을 끊는다.
                # 그래서 진짜 원인(인증 거부)이 SMTPServerDisconnected로 보인다.
                raise MailError("auth rejected (disconnected during login)") from None
            server.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        # 예외 종류와 응답 코드만 남긴다
        raise MailError(f"{type(e).__name__} {getattr(e, 'smtp_code', '')}".strip()) from None


def deliver(sender, to, subject_text, body_text, key_dir=None, smtp=smtplib.SMTP_SSL) -> None:
    send(sender, to, subject_text, body_text, read_password(key_dir), smtp=smtp)
