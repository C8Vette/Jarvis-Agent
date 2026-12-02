from sentinel.geometry import Rect
from sentinel.screen import is_fullscreen_rect, physical_to_logical

MON = Rect(0, 0, 2560, 1440)


def test_fullscreen_window_detected():
    assert is_fullscreen_rect(Rect(0, 0, 2560, 1440), MON, "UnrealWindow")
    assert is_fullscreen_rect(Rect(-1, -1, 2562, 1442), MON, "Chrome_WidgetWin_1")


def test_desktop_and_taskbar_never_count():
    assert not is_fullscreen_rect(Rect(0, 0, 2560, 1440), MON, "WorkerW")
    assert not is_fullscreen_rect(Rect(0, 0, 2560, 1440), MON, "Progman")


def test_maximised_window_is_not_fullscreen():
    assert not is_fullscreen_rect(Rect(0, 0, 2560, 1392), MON, "Notepad")


def test_physical_to_logical_at_150_percent():
    logical_mon = Rect(1707, 0, 1707, 960)   # second 2560x1440 monitor at 150 %
    phys_mon = Rect(2560, 0, 2560, 1440)
    assert physical_to_logical(Rect(2560 + 300, 150, 600, 300), phys_mon, logical_mon) == Rect(1907, 100, 400, 200)
