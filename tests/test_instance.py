import ctypes
import os
from ctypes import wintypes

from autotrade2 import instance


def run(wins):
    closed = []
    result = instance.close_existing(
        find=lambda: wins, close=lambda hwnd, pid: closed.append((hwnd, pid)), log=lambda *a: None)
    return result, closed


def test_none_found_closes_nothing():
    assert run([]) == ("none", [])


def test_existing_windows_are_closed():
    wins = [(1, 10, "AutoTrade2 - 모의투자"), (2, 20, "AutoTrade2 - 실투자")]
    assert run(wins) == ("closed", [(1, 10), (2, 20)])


def test_trading_window_is_left_alone():
    wins = [(1, 10, "AutoTrade2 - 모의투자"), (2, 20, "AutoTrade2 - 실투자" + instance.TRADING_SUFFIX)]
    assert run(wins) == ("busy", [])


def test_find_windows_is_read_only():
    assert isinstance(instance.find_windows(frozenset({"zz-no-such-title-zz"})), list)


def test_titles_match_only_our_windows():
    assert "AutoTrade2 - 모의투자" in instance.TITLES
    assert "AutoTrade2 - 실투자" + instance.TRADING_SUFFIX in instance.TITLES
    assert "AutoTrade2 - 파일 탐색기" not in instance.TITLES
    assert "AutoTrade2 - Visual Studio Code" not in instance.TITLES


def test_exe_name_of_own_process_is_python():
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(instance.PROCESS_QUERY_LIMITED_INFORMATION, False, os.getpid())
    try:
        assert instance._exe_name(handle) in instance.PYTHON_EXES
    finally:
        kernel32.CloseHandle(handle)
