"""이미 실행 중인 AutoTrade2 창을 찾아 닫는다 (Windows 전용). 새로 켤 때 옛 창이 남지 않게 한다.

주문 중인 창(제목 끝에 TRADING_SUFFIX)은 건드리지 않는다.
제목이 정확히 일치하는 창만 대상으로 하고, 강제 종료는 python 프로세스에만 한다 (탐색기 등 다른 프로그램을 죽이지 않게).
"""
import ctypes
import os
from ctypes import wintypes

TRADING_SUFFIX = " (주문 중)"
BASE_TITLES = ("AutoTrade2 - 모의투자", "AutoTrade2 - 실투자")
TITLES = frozenset(BASE_TITLES + tuple(t + TRADING_SUFFIX for t in BASE_TITLES))
PYTHON_EXES = ("python.exe", "pythonw.exe")
WM_CLOSE = 0x0010
SYNCHRONIZE = 0x00100000
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
WAIT_TIMEOUT = 0x102


def find_windows(titles=TITLES) -> list:
    """제목이 titles 중 하나와 정확히 같은 보이는 최상위 창의 (hwnd, pid, 제목). 내 프로세스는 뺀다."""
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if buf.value in titles and pid.value != os.getpid():
                    found.append((hwnd, pid.value, buf.value))
        return True

    user32.EnumWindows(visit, 0)
    return found


def _exe_name(handle) -> str:
    """프로세스 핸들의 실행 파일 이름(소문자). 못 읽으면 빈 문자열."""
    kernel32 = ctypes.windll.kernel32
    size = wintypes.DWORD(1024)
    buf = ctypes.create_unicode_buffer(size.value)
    if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
        return ""
    return os.path.basename(buf.value).lower()


def _close_window(hwnd, pid, timeout=5.0) -> None:
    """WM_CLOSE로 정상 종료를 요청하고, timeout 안에 안 끝나면 그 프로세스가 python일 때만 강제 종료한다."""
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    kernel32.OpenProcess.restype = wintypes.HANDLE
    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    handle = kernel32.OpenProcess(SYNCHRONIZE | PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return
    try:
        if kernel32.WaitForSingleObject(handle, int(timeout * 1000)) == WAIT_TIMEOUT:
            if _exe_name(handle) in PYTHON_EXES:
                kernel32.TerminateProcess(handle, 1)
    finally:
        kernel32.CloseHandle(handle)


def close_existing(find=find_windows, close=_close_window, log=print) -> str:
    """"none"(없음) / "busy"(주문 중이라 그대로 둠) / "closed"(닫음)."""
    wins = find()
    if not wins:
        return "none"
    if any(title.endswith(TRADING_SUFFIX) for _, _, title in wins):
        log("existing instance is trading; leaving it open")
        return "busy"
    for hwnd, pid, title in wins:
        log(f"closing existing instance (pid {pid})")
        close(hwnd, pid)
    return "closed"
