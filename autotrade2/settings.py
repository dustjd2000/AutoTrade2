"""사용 모드(모의투자/실투자), 실투자 운용 한도, 모드별 자동 매매 켜기/끄기, 메일 보고 보내는 주소/받는 주소. data/settings.json에 저장한다."""
import json
from pathlib import Path

SETTINGS_PATH = Path(__file__).resolve().parent.parent / "data" / "settings.json"
MODES = ("mock", "live")
AUTO_KEYS = ("auto_trade_mock", "auto_trade_live")
DEFAULTS = {"mode": "mock", "live_budget": 0, "auto_trade_mock": True, "auto_trade_live": False,
            "mail_from": "", "mail_to": ""}


def valid_mail(text: str) -> bool:
    """빈 문자열(메일 끔)이거나 @가 하나 있는 주소."""
    return text == "" or text.count("@") == 1


def load(path=SETTINGS_PATH) -> dict:
    """파일이 없거나 값이 이상하면 모의투자, 한도 0으로 시작한다."""
    try:
        saved = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    out = dict(DEFAULTS)
    if saved.get("mode") in MODES:
        out["mode"] = saved["mode"]
    budget = saved.get("live_budget")
    if isinstance(budget, int) and not isinstance(budget, bool) and budget >= 0:
        out["live_budget"] = budget
    for key in AUTO_KEYS:
        if isinstance(saved.get(key), bool):
            out[key] = saved[key]
    mail = saved.get("mail_to")
    if isinstance(mail, str) and valid_mail(mail):
        out["mail_to"] = mail
    sender = saved.get("mail_from")
    if isinstance(sender, str) and valid_mail(sender):
        out["mail_from"] = sender
    elif "mail_from" not in saved and out["mail_to"]:
        out["mail_from"] = out["mail_to"]  # 예전 파일: mail_to가 Gmail 계정이었다
    return out


def save(values: dict, path=SETTINGS_PATH) -> None:
    out = load(path)
    out.update(values)
    if out["mode"] not in MODES:
        raise ValueError(f"unknown mode: {out['mode']}")
    budget = out["live_budget"]
    if not isinstance(budget, int) or isinstance(budget, bool) or budget < 0:
        raise ValueError("live_budget must be a non-negative integer")
    for key in AUTO_KEYS:
        if not isinstance(out[key], bool):
            raise ValueError(f"{key} must be a bool")
    if not isinstance(out["mail_to"], str) or not valid_mail(out["mail_to"]):
        raise ValueError("mail_to must be empty or an email address")
    if not isinstance(out["mail_from"], str) or not valid_mail(out["mail_from"]):
        raise ValueError("mail_from must be empty or an email address")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
