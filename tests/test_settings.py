import pytest

from autotrade2 import settings

D = {"mode": "mock", "live_budget": 0, "auto_trade_mock": True, "auto_trade_live": False,
     "mail_from": "", "mail_to": ""}


def test_defaults_when_file_is_missing(tmp_path):
    assert settings.load(tmp_path / "s.json") == D


def test_save_and_load(tmp_path):
    path = tmp_path / "sub" / "s.json"
    settings.save({"mode": "live", "live_budget": 3_000_000}, path)
    assert settings.load(path) == {**D, "mode": "live", "live_budget": 3_000_000}
    settings.save({"mode": "mock"}, path)
    assert settings.load(path) == {**D, "live_budget": 3_000_000}


def test_broken_or_odd_values_fall_back_to_defaults(tmp_path):
    path = tmp_path / "s.json"
    path.write_text('{"mode": "paper", "live_budget": -5}', encoding="utf-8")
    assert settings.load(path) == D
    path.write_text("not json", encoding="utf-8")
    assert settings.load(path) == D


def test_save_rejects_bad_values(tmp_path):
    path = tmp_path / "s.json"
    with pytest.raises(ValueError):
        settings.save({"mode": "paper"}, path)
    with pytest.raises(ValueError):
        settings.save({"live_budget": -1}, path)
    assert not path.exists()


def test_auto_trade_flags_round_trip(tmp_path):
    path = tmp_path / "s.json"
    settings.save({"auto_trade_mock": False, "auto_trade_live": True}, path)
    got = settings.load(path)
    assert got["auto_trade_mock"] is False and got["auto_trade_live"] is True


def test_auto_trade_flags_must_be_bools(tmp_path):
    path = tmp_path / "s.json"
    path.write_text('{"auto_trade_mock": 0, "auto_trade_live": "yes"}', encoding="utf-8")
    got = settings.load(path)
    assert got["auto_trade_mock"] is True and got["auto_trade_live"] is False
    with pytest.raises(ValueError):
        settings.save({"auto_trade_live": 1}, path)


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


def test_mail_from_default_and_round_trip(tmp_path):
    path = tmp_path / "s.json"
    assert settings.load(path)["mail_from"] == ""
    settings.save({"mail_from": "me@gmail.com", "mail_to": "you@x.com"}, path)
    assert settings.load(path)["mail_from"] == "me@gmail.com"
    assert settings.load(path)["mail_to"] == "you@x.com"


def test_old_file_with_only_mail_to_uses_it_as_sender(tmp_path):
    path = tmp_path / "s.json"
    path.write_text('{"mail_to": "me@gmail.com"}', encoding="utf-8")
    assert settings.load(path)["mail_from"] == "me@gmail.com"


def test_explicit_empty_mail_from_is_respected(tmp_path):
    path = tmp_path / "s.json"
    path.write_text('{"mail_to": "me@gmail.com", "mail_from": ""}', encoding="utf-8")
    assert settings.load(path)["mail_from"] == ""


def test_invalid_mail_from_is_rejected(tmp_path):
    path = tmp_path / "s.json"
    with pytest.raises(ValueError):
        settings.save({"mail_from": "nope"}, path)
    with pytest.raises(ValueError):
        settings.save({"mail_from": None}, path)
