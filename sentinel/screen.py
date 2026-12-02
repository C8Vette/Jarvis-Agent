"""Monitors, cursor and Windows full-screen detection for the Sentinel.

Monitors and cursor come from Qt (logical pixels). Full-screen detection uses Win32 in
physical pixels and maps back to Qt screens through each screen's HMONITOR.
"""
from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes

from PySide6.QtGui import QCursor, QGuiApplication

from sentinel.behavior import FullscreenInfo
from sentinel.geometry import Monitor, Point, Rect

SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
QUNS_RUNNING_D3D_FULL_SCREEN = 3
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
HWND_TOPMOST = -1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010

_HMONITORS: dict[int, int] = {}  # monitor index -> HMONITOR


def is_fullscreen_rect(window: Rect, monitor: Rect, window_class: str) -> bool:
    if window_class in SHELL_CLASSES:
        return False
    return (
        window.x <= monitor.x + 1
        and window.y <= monitor.y + 1
        and window.right >= monitor.right - 1
        and window.bottom >= monitor.bottom - 1
    )


def physical_to_logical(r: Rect, monitor_physical: Rect, monitor_logical: Rect) -> Rect:
    sx = monitor_logical.w / monitor_physical.w if monitor_physical.w else 1.0
    sy = monitor_logical.h / monitor_physical.h if monitor_physical.h else 1.0
    return Rect(
        round(monitor_logical.x + (r.x - monitor_physical.x) * sx),
        round(monitor_logical.y + (r.y - monitor_physical.y) * sy),
        round(r.w * sx),
        round(r.h * sy),
    )


def _qrect(r) -> Rect:
    return Rect(r.x(), r.y(), r.width(), r.height())


def list_monitors() -> list[Monitor]:
    app = QGuiApplication.instance()
    primary = app.primaryScreen()
    monitors = []
    _HMONITORS.clear()
    for index, screen in enumerate(app.screens()):
        monitors.append(Monitor(index, screen.name(), _qrect(screen.geometry()),
                                _qrect(screen.availableGeometry()), screen is primary))
        try:
            _HMONITORS[index] = int(screen.nativeInterface().handle())
        except Exception:
            pass
    return monitors


def cursor_pos() -> Point:
    p = QCursor.pos()
    return Point(p.x(), p.y())


# ----- Win32 -----------------------------------------------------------------
if sys.platform == "win32":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _shell32 = ctypes.WinDLL("shell32")

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.MonitorFromWindow.restype = wintypes.HMONITOR
    _user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    _user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    _user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    _user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    _user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_int, wintypes.UINT]
else:  # pragma: no cover - the Sentinel is Windows-only
    _user32 = _shell32 = None


def _rect(r) -> Rect:
    return Rect(r.left, r.top, r.right - r.left, r.bottom - r.top)


def _foreground(own_hwnds: set[int]):
    """(hwnd, class, physical rect, hmonitor, physical monitor rect) of the foreground window, or None."""
    if _user32 is None:
        return None
    hwnd = _user32.GetForegroundWindow()
    if not hwnd or int(hwnd) in own_hwnds:
        return None
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid() or _user32.IsIconic(hwnd) or not _user32.IsWindowVisible(hwnd):
        return None
    buf = ctypes.create_unicode_buffer(256)
    _user32.GetClassNameW(hwnd, buf, 256)
    rect = wintypes.RECT()
    if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    hmon = _user32.MonitorFromWindow(hwnd, 0)
    if not hmon:
        return None
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(_MONITORINFO)
    if not _user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
        return None
    return hwnd, buf.value, _rect(rect), int(hmon), _rect(info.rcMonitor)


def _index_for(hmon: int) -> int | None:
    for index, handle in _HMONITORS.items():
        if handle == hmon:
            return index
    return None


def detect_fullscreen(monitors: list[Monitor], own_hwnds: set[int]) -> FullscreenInfo:
    try:
        fg = _foreground(own_hwnds)
        if fg is None:
            return FullscreenInfo()
        _, cls, rect, hmon, mon_rect = fg
        if not is_fullscreen_rect(rect, mon_rect, cls):
            return FullscreenInfo()
        index = _index_for(hmon)
        if index is None:
            return FullscreenInfo()
        state = ctypes.c_int(0)
        exclusive = (_shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0
                     and state.value == QUNS_RUNNING_D3D_FULL_SCREEN)
        return FullscreenInfo(monitors=(index,), exclusive=exclusive)
    except Exception:
        return FullscreenInfo()


def foreground_window_rect(monitors: list[Monitor], own_hwnds: set[int]) -> Rect | None:
    try:
        fg = _foreground(own_hwnds)
        if fg is None:
            return None
        _, cls, rect, hmon, mon_rect = fg
        if cls in SHELL_CLASSES:
            return None
        index = _index_for(hmon)
        monitor = next((m for m in monitors if m.index == index), None)
        if monitor is None:
            return None
        return physical_to_logical(rect, mon_rect, monitor.bounds)
    except Exception:
        return None


def set_click_through(hwnd: int, on: bool) -> None:
    """Toggle WS_EX_TRANSPARENT only; Qt owns the window's other styles (layered, tool window)."""
    if _user32 is None:
        return
    style = _user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    new = style | WS_EX_TRANSPARENT if on else style & ~WS_EX_TRANSPARENT
    if new != style:
        _user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, new)


def keep_topmost(hwnd: int) -> None:
    if _user32 is None:
        return
    _user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
