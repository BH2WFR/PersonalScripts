"""Win32 hit testing, visible frames and physical-pixel outline placement."""

import ctypes as C
import os
from ctypes import wintypes as W
from typing import Any

from .window_target import Rect, WindowTarget as Window


U = C.WinDLL("user32", use_last_error=True)
DWM = C.WinDLL("dwmapi")
SHCORE = C.WinDLL("shcore")
ENUM = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
PTR = C.c_void_p
NO_ACTIVATE = 0x10


class MonitorInfo(C.Structure):
    _fields_ = [("size", W.DWORD), ("monitor", W.RECT), ("work", W.RECT), ("flags", W.DWORD)]


def _bind(dll: Any, name: str, result: Any, *args: Any) -> None:
    proc = getattr(dll, name)
    proc.restype, proc.argtypes = result, args


for _name in ("IsWindowVisible", "IsIconic", "IsZoomed", "IsHungAppWindow"):
    _bind(U, _name, W.BOOL, W.HWND)
for _name in ("GetWindowTextW", "GetClassNameW"):
    _bind(U, _name, C.c_int, W.HWND, W.LPWSTR, C.c_int)
_bind(U, "EnumWindows", W.BOOL, ENUM, W.LPARAM)
_bind(U, "EnumChildWindows", W.BOOL, W.HWND, ENUM, W.LPARAM)
_bind(U, "GetWindowThreadProcessId", W.DWORD, W.HWND, C.POINTER(W.DWORD))
_bind(U, "GetForegroundWindow", W.HWND)
_bind(U, "GetPhysicalCursorPos", W.BOOL, C.POINTER(W.POINT))
_bind(U, "WindowFromPhysicalPoint", W.HWND, W.POINT)
_bind(U, "GetAncestor", W.HWND, W.HWND, W.UINT)
_bind(U, "GetWindowRect", W.BOOL, W.HWND, C.POINTER(W.RECT))
_bind(U, "MonitorFromWindow", W.HANDLE, W.HWND, W.DWORD)
_bind(U, "GetMonitorInfoW", W.BOOL, W.HANDLE, C.POINTER(MonitorInfo))
_bind(U, "SetWindowPos", W.BOOL, W.HWND, W.HWND, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT)
_bind(DWM, "DwmGetWindowAttribute", W.LONG, W.HWND, W.DWORD, PTR, W.DWORD)
_bind(SHCORE, "GetScaleFactorForMonitor", W.LONG, W.HANDLE, C.POINTER(C.c_int))
if hasattr(U, "HungWindowFromGhostWindow"):
    _bind(U, "HungWindowFromGhostWindow", W.HWND, W.HWND)
if hasattr(U, "GhostWindowFromHungWindow"):
    _bind(U, "GhostWindowFromHungWindow", W.HWND, W.HWND)


def _require(result: int) -> None:
    if not result:
        raise C.WinError(C.get_last_error())


def _text(hwnd: int, *, kind: bool = False) -> str:
    buffer = C.create_unicode_buffer(256 if kind else 4096)
    (U.GetClassNameW if kind else U.GetWindowTextW)(hwnd, buffer, len(buffer))
    return buffer.value


def _entry(hwnd: int) -> Window | None:
    if not hwnd:
        return None
    kind = _text(hwnd, kind=True)
    if kind == "Ghost" and hasattr(U, "HungWindowFromGhostWindow"):
        hwnd = U.HungWindowFromGhostWindow(hwnd) or hwnd
        kind = _text(hwnd, kind=True)
    pid = W.DWORD()
    if not U.GetWindowThreadProcessId(hwnd, C.byref(pid)) or pid.value == os.getpid():
        return None
    return Window(hwnd, pid.value, _text(hwnd), kind)


def _handles(parent: int = 0) -> list[int]:
    handles: list[int] = []
    @ENUM
    def append(hwnd: int, _: int) -> bool:
        handles.append(hwnd)
        return True
    if parent:
        U.EnumChildWindows(parent, append, 0)
    else:
        _require(U.EnumWindows(append, 0))
    return handles


def windows(hidden: bool) -> list[Window]:
    """Enumerate top-level windows in native Z order, including owned popups."""
    return list(dict.fromkeys(w for hwnd in _handles() if hidden or U.IsWindowVisible(hwnd)
                              if (w := _entry(hwnd)) is not None))


def foreground() -> Window | None:
    return _entry(U.GetForegroundWindow())


def at_pointer() -> Window | None:
    point = W.POINT()
    _require(U.GetPhysicalCursorPos(C.byref(point)))
    hwnd = U.WindowFromPhysicalPoint(point)
    return _entry(U.GetAncestor(hwnd, 2)) if hwnd else None  # GA_ROOT preserves owned popups.


def checked(target: Window) -> Window:
    current = _entry(target.id)
    if current != target or current is None:
        raise RuntimeError("The window has closed. Select another window.")
    return current


def _rect(hwnd: int, visible_frame: bool = False) -> Rect:
    r = W.RECT()
    if not visible_frame or DWM.DwmGetWindowAttribute(hwnd, 9, C.byref(r), C.sizeof(r)) != 0:
        _require(U.GetWindowRect(hwnd, C.byref(r)))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def _scale(hwnd: int) -> float:
    factor = C.c_int()
    monitor = U.MonitorFromWindow(hwnd, 2)
    return factor.value / 100 if SHCORE.GetScaleFactorForMonitor(monitor, C.byref(factor)) == 0 else 1.0


def _work_area(hwnd: int) -> W.RECT:
    monitor = MonitorInfo()
    monitor.size = C.sizeof(monitor)
    _require(U.GetMonitorInfoW(U.MonitorFromWindow(hwnd, 2), C.byref(monitor)))
    return monitor.work


def frame(target: Window) -> tuple[Rect, int]:
    original = checked(target).id
    hwnd = original
    if hasattr(U, "GhostWindowFromHungWindow") and U.IsHungAppWindow(hwnd):
        hwnd = U.GhostWindowFromHungWindow(hwnd) or hwnd
    cloaked = W.DWORD()
    DWM.DwmGetWindowAttribute(hwnd, 14, C.byref(cloaked), C.sizeof(cloaked))
    if U.IsIconic(hwnd) or not U.IsWindowVisible(hwnd) or cloaked.value:
        raise RuntimeError("The window is not visible. Activate it first.")
    bounds = _rect(hwnd, True)
    if U.IsZoomed(original):
        # A maximized frame can include resize borders outside the work area.
        area = _work_area(hwnd)
        x, y, width, height = bounds
        left, top = max(x, area.left), max(y, area.top)
        bounds = (left, top, min(x + width, area.right) - left, min(y + height, area.bottom) - top)
    return bounds, max(1, round(4 * _scale(hwnd)))


def position_edge(hwnd: int, rect: Rect) -> None:
    """Place overlay edges using DWM physical coordinates, including across mixed-DPI screens."""
    _require(U.SetWindowPos(hwnd, -1, *rect, NO_ACTIVATE | 0x40))
