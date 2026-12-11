"""WindowServer discovery remains available when an application's AX thread is hung."""

import ctypes
import os
from functools import cache
from typing import Any, cast

import AppKit  # pyright: ignore[reportMissingImports]
import ApplicationServices  # pyright: ignore[reportMissingImports]
import Quartz  # pyright: ignore[reportMissingImports]
import objc  # pyright: ignore[reportMissingImports]

from utils.macos_input import frontmost_target
from .macos_permissions import MacAccess, has_access, require_access
from .window_target import Rect, WindowTarget as Window

# PyObjC exposes native framework members dynamically.
A = cast(Any, AppKit)
AX = cast(Any, ApplicationServices)
CG = cast(Any, Quartz)
ObjC = cast(Any, objc)


def _records(hidden: bool) -> list[Any]:
    mode = CG.kCGWindowListOptionAll if hidden else CG.kCGWindowListOptionOnScreenOnly
    return CG.CGWindowListCopyWindowInfo(mode | CG.kCGWindowListExcludeDesktopElements, 0) or []


def _rect(record: Any) -> Rect:
    bounds = record[CG.kCGWindowBounds]
    return round(bounds["X"]), round(bounds["Y"]), round(bounds["Width"]), round(bounds["Height"])


def _entry(record: Any) -> Window:
    return Window(int(record[CG.kCGWindowNumber]), int(record[CG.kCGWindowOwnerPID]),
                  str(record.get(CG.kCGWindowName, "")), str(record.get(CG.kCGWindowOwnerName, "")))


def _system_overlay(record: Any) -> bool:
    return record.get(CG.kCGWindowOwnerName) in ("Dock", "Window Server", "WindowServer")


def windows(hidden: bool) -> list[Window]:
    """Include floating panels and untitled windows as well as ordinary app windows."""
    records = [_entry(r) for r in _records(hidden) if int(r[CG.kCGWindowOwnerPID]) != os.getpid()
               and int(r[CG.kCGWindowLayer]) >= 0 and not _system_overlay(r)
               and (hidden or r.get(CG.kCGWindowAlpha, 1) > 0)]
    if not has_access(MacAccess.ACCESSIBILITY):
        return records
    # Replace a WindowServer record with the richer AX target at the same Z position.
    targets = {w: w for w in records}
    for app in A.NSWorkspace.sharedWorkspace().runningApplications():
        pid = int(app.processIdentifier())
        if pid == os.getpid() or app.isTerminated() or (app.isHidden() and not hidden):
            continue
        for element in _ax_windows(pid):
            target = _ax_entry(app, element)
            if not hidden and _attribute(element, "AXMinimized", False):
                targets.pop(target, None)
            else:
                targets[target] = target
    return list(targets.values())


def _attribute(element: Any, name: str, default: Any = None) -> Any:
    error, value = AX.AXUIElementCopyAttributeValue(element, name, None)
    return default if error else value


@cache
def _number_function() -> Any:
    # Accessibility has no public window-number attribute. Join by the WindowServer
    # number, never by a title shared by several windows of the same application.
    framework = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
    get_number = getattr(framework, "_AXUIElementGetWindow", None)
    if get_number is not None:
        get_number.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        get_number.restype = ctypes.c_int32
    return get_number


def _window_id(element: Any) -> int:
    get_number = _number_function()
    if get_number is None:
        return 0
    number = ctypes.c_uint32()
    return number.value if get_number(ObjC.pyobjc_id(element), ctypes.byref(number)) == 0 else 0


def _ax_entry(app: Any, window: Any) -> Window:
    # Retain the actual AX reference, including windows absent from WindowServer.
    number = _window_id(window) or -(abs(hash(window)) + 1)
    return Window(number, int(app.processIdentifier()), str(_attribute(window, "AXTitle", "")),
                  str(app.localizedName() or ""), window)


def application_target(pid: int) -> Window | None:
    """Capture the focused window, retaining the process even if it has no windows."""
    app = A.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if app is None:
        return None
    if has_access(MacAccess.ACCESSIBILITY):
        ref = AX.AXUIElementCreateApplication(pid)
        AX.AXUIElementSetMessagingTimeout(ref, 0.25)
        focused = _attribute(ref, "AXFocusedWindow")
        if focused is not None:
            return _ax_entry(app, focused)
        candidates = _ax_windows(pid)
        if candidates:
            return _ax_entry(app, candidates[0])
    for record in _records(False):
        if int(record[CG.kCGWindowOwnerPID]) == pid:
            return _entry(record)
    return Window(0, pid, "", str(app.localizedName() or ""))


def foreground() -> Window | None:
    pid = frontmost_target()
    return application_target(pid) if pid else None


def at_pointer() -> Window | None:
    point = CG.CGEventGetLocation(CG.CGEventCreate(None))
    if has_access(MacAccess.ACCESSIBILITY):
        system = AX.AXUIElementCreateSystemWide()
        AX.AXUIElementSetMessagingTimeout(system, 0.2)
        error, element = AX.AXUIElementCopyElementAtPosition(system, point.x, point.y, None)
        if not error and element is not None:
            error, pid = AX.AXUIElementGetPid(element, None)
            if not error:
                if pid == os.getpid():
                    return None
                window = element if _attribute(element, "AXRole") == "AXWindow" else _attribute(element, "AXWindow")
                if window is not None:
                    app = A.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
                    if app is not None:
                        return _ax_entry(app, window)
    # Hung applications and non-AX popups can still expose a WindowServer frame.
    for record in _records(False):
        x, y, width, height = _rect(record)
        if not (x <= point.x < x + width and y <= point.y < y + height):
            continue
        if record.get(CG.kCGWindowAlpha, 1) <= 0 or int(record[CG.kCGWindowLayer]) < 0:
            continue
        if int(record[CG.kCGWindowOwnerPID]) == os.getpid():
            # Four thin, input-transparent inspector edges may overlap the pointer.
            if min(width, height) <= 4:
                continue
            return None
        if _system_overlay(record):
            continue
        return _entry(record)
    return None


def _record(target: Window) -> Any:
    records = CG.CGWindowListCopyWindowInfo(CG.kCGWindowListOptionIncludingWindow, target.id)
    if not records or _entry(records[0]) != target:
        raise RuntimeError("The window has closed. Select another window.")
    return records[0]


def checked(target: Window) -> Window:
    if target.ax_window is not None:
        error, pid = AX.AXUIElementGetPid(target.ax_window, None)
        if error or pid != target.pid or _attribute(target.ax_window, "AXRole") != "AXWindow":
            raise RuntimeError("The window has closed. Select another window.")
        return target
    if target.id == 0:
        if A.NSRunningApplication.runningApplicationWithProcessIdentifier_(target.pid) is None:
            raise RuntimeError("The application has exited.")
        return target
    return _entry(_record(target))


def _ax_windows(pid: int) -> list[Any]:
    ref = AX.AXUIElementCreateApplication(pid)
    AX.AXUIElementSetMessagingTimeout(ref, 0.25)
    candidates = list(_attribute(ref, "AXWindows", []))
    for key in ("AXFocusedWindow", "AXMainWindow"):
        extra = _attribute(ref, key)
        if extra is not None and extra not in candidates:
            candidates.append(extra)
    for candidate in candidates:
        AX.AXUIElementSetMessagingTimeout(candidate, 0.25)
    return candidates


def _ax_window(target: Window, *, request: bool = False) -> Any:
    require_access(MacAccess.ACCESSIBILITY, request=request)
    if target.ax_window is not None:
        return target.ax_window
    for candidate in _ax_windows(target.pid):
        if _window_id(candidate) == target.id:
            return candidate
    raise RuntimeError("The app is unresponsive or does not expose this window through Accessibility.")


def _geometry(window: Any) -> Rect:
    values: list[int] = []
    for attr, kind in (("AXPosition", AX.kAXValueCGPointType), ("AXSize", AX.kAXValueCGSizeType)):
        value = _attribute(window, attr)
        if value is None:
            raise RuntimeError("The window does not expose its bounds.")
        ok, pair = AX.AXValueGetValue(value, kind, None)
        if not ok:
            raise RuntimeError("Could not read the window bounds.")
        values.extend(round(n) for n in pair)
    x, y, width, height = values
    return x, y, width, height


def frame(target: Window) -> tuple[Rect, int]:
    if target.ax_window is not None:
        window = _ax_window(checked(target))
        app = A.NSRunningApplication.runningApplicationWithProcessIdentifier_(target.pid)
        if app is None or app.isHidden() or _attribute(window, "AXMinimized", False):
            raise RuntimeError("The window is not visible. Activate it first.")
        return _geometry(window), 4
    record = _record(target)
    if not record.get(CG.kCGWindowIsOnscreen):
        raise RuntimeError("The window is not visible. Activate it first.")
    return _rect(record), 4


def configure_edge(view_id: int) -> None:
    """Keep the outline visible over floating panels and fullscreen windows in this Space."""
    panel = ObjC.objc_object(c_void_p=view_id).window()
    panel.setLevel_(A.NSStatusWindowLevel)
    panel.setIgnoresMouseEvents_(True)
    panel.setCollectionBehavior_(A.NSWindowCollectionBehaviorFullScreenAuxiliary | A.NSWindowCollectionBehaviorIgnoresCycle)
