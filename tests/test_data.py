import pandas as pd
import pytest

from autotrade2 import data

HEADER = "[['날짜', '시가', '고가', '저가', '종가', '거래량', '외국인소진율'],\n"
SAMPLE = (
    " " + HEADER
    + '["20030102", 5313, 5313, 5186, 5263, 2473916, 14.04],\n'
    + '["20030103", 5407, 5498, 5371, 5489, 2710224, 13.08]\n]'
)


def test_parse():
    df = data.parse(SAMPLE)
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert df.index.name == "date"
    assert df.index[0] == pd.Timestamp("2003-01-02")
    assert df["close"].tolist() == [5263.0, 5489.0]


def test_parse_drops_untraded_rows():
    text = HEADER + '["20030102", 0, 0, 0, 5263, 0, 0],\n["20030103", 5407, 5498, 5371, 5489, 10, 0]\n]'
    df = data.parse(text)
    assert df.index.tolist() == [pd.Timestamp("2003-01-03")]


def test_parse_rejects_empty():
    with pytest.raises(ValueError):
        data.parse(HEADER + "]")


def test_parse_rejects_duplicate_dates():
    row = '["20030102", 5313, 5313, 5186, 5263, 10, 0]'
    with pytest.raises(ValueError):
        data.parse(HEADER + row + ",\n" + row + "\n]")


def test_parse_rejects_non_positive_price():
    with pytest.raises(ValueError):
        data.parse(HEADER + '["20030102", 0, 5313, 5186, 5263, 10, 0]\n]')


def test_save_load_roundtrip(tmp_path):
    df = data.parse(SAMPLE)
    data.save("069500", df, tmp_path)
    pd.testing.assert_frame_equal(data.load("069500", tmp_path), df)


def test_load_panel_aligns_dates(tmp_path):
    a = data.parse(SAMPLE)
    data.save("A", a, tmp_path)
    data.save("B", a.iloc[1:], tmp_path)
    opens, closes = data.load_panel(["A", "B"], tmp_path)
    assert list(closes.columns) == ["A", "B"]
    assert pd.isna(closes["B"].iloc[0])
    assert closes["B"].iloc[1] == 5489.0
    assert opens["A"].iloc[0] == 5313.0
