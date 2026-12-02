"""네이버 금융 공개 일봉 다운로드와 CSV 저장·읽기."""
import ast
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "daily"
URL = (
    "https://api.finance.naver.com/siseJson.naver?symbol={code}"
    "&requestType=1&startTime=20000101&endTime={end}&timeframe=day"
)
COLUMNS = ["open", "high", "low", "close", "volume"]


def parse(text: str) -> pd.DataFrame:
    """응답 본문을 일봉 표로 바꾼다. 이상한 데이터는 ValueError로 중단한다."""
    rows = ast.literal_eval(text.strip())
    if len(rows) < 2:
        raise ValueError("empty response")
    df = pd.DataFrame([r[:6] for r in rows[1:]], columns=["date"] + COLUMNS)
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
    df = df.set_index("date").astype(float)
    df = df[df["volume"] > 0]  # 거래량 0 = 그날 거래 없음
    if df.empty:
        raise ValueError("no traded rows")
    if df.index.has_duplicates:
        raise ValueError("duplicate dates")
    if not df.index.is_monotonic_increasing:
        raise ValueError("dates not sorted")
    if (df[["open", "close"]] <= 0).any().any():
        raise ValueError("non-positive price")
    return df


def fetch(code: str, end: str | None = None) -> pd.DataFrame:
    end = end or date.today().strftime("%Y%m%d")
    req = urllib.request.Request(
        URL.format(code=code, end=end), headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return parse(resp.read().decode("utf-8", errors="replace"))


def save(code: str, df: pd.DataFrame, data_dir: Path = DATA_DIR) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(data_dir / f"{code}.csv")


def load(code: str, data_dir: Path = DATA_DIR) -> pd.DataFrame:
    return pd.read_csv(data_dir / f"{code}.csv", index_col="date", parse_dates=True)


def load_panel(codes: list[str], data_dir: Path = DATA_DIR) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(시가 표, 종가 표). index는 날짜 합집합, 종목이 거래되지 않은 날은 NaN."""
    frames = {c: load(c, data_dir) for c in codes}
    opens = pd.DataFrame({c: f["open"] for c, f in frames.items()}).sort_index()
    closes = pd.DataFrame({c: f["close"] for c, f in frames.items()}).sort_index()
    return opens, closes
