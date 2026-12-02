"""모의투자 장부 (SQLite). 날짜는 'YYYY-MM-DD' 문자열이다."""
import json
import sqlite3
from pathlib import Path

LEDGER_PATH = Path(__file__).resolve().parent.parent / "data" / "ledger.db"
LIVE_LEDGER_PATH = LEDGER_PATH.with_name("ledger_live.db")


def path_for(mode: str) -> Path:
    """모의투자와 실투자 기록이 섞이지 않게 장부 파일을 나눈다."""
    return LIVE_LEDGER_PATH if mode == "live" else LEDGER_PATH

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

    def add_order(self, day, code, side, qty, price, ord_no, filled_qty, fill_price) -> int:
        """주문 한 줄을 적고 그 줄 번호를 돌려준다."""
        cursor = self.db.execute(
            "INSERT INTO orders (day, code, side, qty, price, ord_no, filled_qty, fill_price)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (day, code, side, qty, price, ord_no, filled_qty, fill_price),
        )
        self.db.commit()
        return cursor.lastrowid

    def set_fill(self, order_id: int, filled_qty: int, fill_price: float) -> None:
        self.db.execute(
            "UPDATE orders SET filled_qty = ?, fill_price = ? WHERE id = ?",
            (filled_qty, fill_price, order_id),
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

    def last_run(self):
        """(날짜, 상태, 순자산). 실행 기록이 없으면 None."""
        return self.db.execute(
            "SELECT day, status, equity FROM runs ORDER BY day DESC LIMIT 1"
        ).fetchone()

    def all_orders(self) -> list:
        return self.db.execute(
            "SELECT day, code, side, qty, price, filled_qty, fill_price"
            " FROM orders ORDER BY id DESC"
        ).fetchall()
