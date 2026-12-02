"""스크립트와 UI가 함께 쓰는 실행 함수."""
import time
from datetime import date, datetime
from datetime import time as clock
from pathlib import Path

from autotrade2 import config, data, kiwoom, trader
from autotrade2.ledger import Ledger, path_for
from autotrade2.universe import ETFS

OPEN_READY = clock(9, 5)  # 이 시각 전에는 오늘 봉이 없어 휴장으로 잘못 판단한다


def _key_dir(key_dir) -> Path:
    return Path(key_dir) if key_dir is not None else Path(kiwoom.KEY_DIR)


def keys_present(key_dir=None, mode="mock") -> bool:
    return all((_key_dir(key_dir) / name).is_file() for name in kiwoom.KEY_FILES[mode])


def save_keys(appkey: str, secretkey: str, key_dir=None, mode="mock") -> None:
    """앱키·시크릿키를 모드별 파일로 저장한다. 값은 어디에도 출력하지 않는다."""
    values = (appkey.strip(), secretkey.strip())
    if not all(values):
        raise ValueError("appkey and secretkey must not be empty")
    folder = _key_dir(key_dir)
    folder.mkdir(parents=True, exist_ok=True)
    for name, value in zip(kiwoom.KEY_FILES[mode], values):
        (folder / name).write_text(value, encoding="utf-8")


def _broker(mode: str, key_dir):
    return kiwoom.Kiwoom(*kiwoom.read_keys(_key_dir(key_dir), mode), mode=mode)


def snapshot(broker) -> dict:
    """계좌 현황. 대상 ETF만 센다."""
    cash = broker.cash()
    rows = []
    for code, held in broker.holdings().items():
        if code not in ETFS:
            continue
        price = broker.price(code)
        rows.append({
            "code": code, "name": ETFS[code], "qty": held["qty"],
            "avg_price": held["avg_price"], "price": price, "value": held["qty"] * price,
        })
    return {
        "deposit": cash["deposit"],
        "orderable": cash["orderable"],
        "equity": cash["deposit"] + sum(r["value"] for r in rows),
        "holdings": rows,
    }


def connect(mode="mock", key_dir=None):
    """키움 접속 객체를 만든다. 토큰은 첫 호출 때 발급된다."""
    return _broker(mode, key_dir)


def check(log=print, mode="mock", key_dir=None, broker=None) -> dict:
    """선택한 모드의 서버에서 계좌 현황을 조회한다. 주문하지 않는다. broker를 주면 그걸 쓴다."""
    snap = snapshot(broker or _broker(mode, key_dir))
    log(f"check ok ({mode}): equity={snap['equity']:,.0f} deposit={snap['deposit']:,.0f} "
        f"orderable={snap['orderable']:,.0f} holdings={len(snap['holdings'])}")
    return snap


def load_closes(today, now, log, fetch=data.fetch, save=data.save,
                load_panel=data.load_panel, sleep=time.sleep):
    """신호 계산에 쓸 어제까지의 종가 표. 오늘 매매할 수 없으면 None."""
    if today.weekday() >= 5:
        log("weekend: nothing to do")
        return None
    if now < OPEN_READY:
        log("too early: run after 09:05")
        return None
    for code in ETFS:
        save(code, fetch(code))
        sleep(0.3)
    _, closes = load_panel(list(ETFS))
    if closes.index[-1].date() != today:
        log("market closed today: no bar for today")
        return None
    return closes.iloc[:-1]  # 오늘 봉은 미확정이라 신호에 쓰지 않는다


def run_today(dry_run: bool, log=print, mode="mock", budget=None, key_dir=None) -> str:
    """오늘 한 번 실행한다. 실투자는 운용 한도가 있어야 한다."""
    if mode == "live" and not budget:
        raise ValueError("live mode needs a positive budget")
    today = date.today()
    closes = load_closes(today, datetime.now().time(), log)
    if closes is None:
        return "no-run"
    broker = _broker(mode, key_dir)
    ledger = Ledger(path_for(mode))
    try:
        return trader.run_day(today.isoformat(), closes, broker, ledger,
                              dry_run=dry_run, log=log, budget=budget,
                              commission=config.COMMISSIONS[mode])
    finally:
        ledger.close()
