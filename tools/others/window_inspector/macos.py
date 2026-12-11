"""macOS inspector properties, controls and window actions."""

import subprocess
import time
from typing import Any
from urllib.parse import unquote, urlsplit

from utils import System
from utils._window_target_macos import (
    A, AX, CG, _attribute, _ax_window, _ax_windows, _geometry, _record, _rect, _window_id,
    application_target as application_target, at_pointer as at_pointer, checked as checked,
    foreground as foreground, frame as frame, windows as windows,
)
from utils.macos_input import frontmost_target
from utils.macos_permissions import MacAccess, check_automation_result, has_access
from .model import Properties, PropertyGroup, Rows, Snapshot, Window


def _application_details(w: Window) -> tuple[Properties, dict[str, str]]:
    app = A.NSRunningApplication.runningApplicationWithProcessIdentifier_(w.pid)
    rows: Properties = [(PropertyGroup.PROCESS, "Process ID", str(w.pid)),
                        (PropertyGroup.PROCESS, "Application name", w.kind)]
    paths: dict[str, str] = {}
    if app is not None:
        rows.append((PropertyGroup.BUNDLE, "Bundle ID", str(app.bundleIdentifier() or "")))
        if url := app.executableURL():
            paths["Executable"] = str(url.path())
            rows.append((PropertyGroup.PROCESS, "Executable", paths["Executable"]))
            try:
                binary = subprocess.run(["/usr/bin/file", "-b", paths["Executable"]], timeout=3,
                                        capture_output=True, text=True, check=True)
            except (OSError, subprocess.SubprocessError):
                pass
            else:
                rows.append((PropertyGroup.FILE, "Binary type", binary.stdout.strip()))
        if url := app.bundleURL():
            bundle_path = str(url.path())
            paths["App Bundle"] = bundle_path
            rows.append((PropertyGroup.BUNDLE, "Bundle path", bundle_path))
            bundle = A.NSBundle.bundleWithPath_(bundle_path)
            if bundle:
                for label, key in (("Display name", "CFBundleDisplayName"), ("Name", "CFBundleName"),
                                   ("Identifier", "CFBundleIdentifier"), ("Short version", "CFBundleShortVersionString"),
                                   ("Bundle version", "CFBundleVersion"), ("Package type", "CFBundlePackageType"),
                                   ("Minimum system", "LSMinimumSystemVersion")):
                    rows.append((PropertyGroup.BUNDLE, label, str(bundle.objectForInfoDictionaryKey_(key) or "")))
                languages = bundle.localizations() or []
                rows.append((PropertyGroup.BUNDLE, "Available localizations", ", ".join(languages) or "None listed"))
                rows.append((PropertyGroup.BUNDLE, "Development language", str(bundle.developmentLocalization() or "Not specified")))
    return rows, paths


def snapshot(target: Window) -> Snapshot:
    w = checked(target)
    rows, paths = _application_details(w)
    if w.id == 0:
        rows.append((PropertyGroup.WINDOW, "Status", "No window exposed by the application."))
        return Snapshot(w, rows, paths=paths)
    rect = None
    if w.id > 0:
        rows.append((PropertyGroup.WINDOW, "Window ID", str(w.id)))
        # A minimized AX window may not have a WindowServer record.
        try:
            record = _record(w)
        except RuntimeError:
            if w.ax_window is None:
                raise
        else:
            rect = _rect(record)
            rows.extend(((PropertyGroup.WINDOW, "On screen", "Yes" if record.get(CG.kCGWindowIsOnscreen) else "No"),
                         (PropertyGroup.STYLES, "Window layer", str(record[CG.kCGWindowLayer]))))
    if has_access(MacAccess.ACCESSIBILITY):
        candidates = _ax_windows(w.pid)
        rows.append((PropertyGroup.WINDOW, "Window count", str(len(candidates))))
        window = w.ax_window
        if window is None:
            window = next((candidate for candidate in candidates if _window_id(candidate) == w.id), None)
        if window is not None:
            w = Window(w.id, w.pid, str(_attribute(window, "AXTitle", w.title)), w.kind, window)
            for label, attr in (("Role", "AXRole"), ("Subrole", "AXSubrole"), ("Minimized", "AXMinimized"),
                                ("Fullscreen", "AXFullScreen"), ("Modal", "AXModal"), ("Document", "AXDocument")):
                value = _attribute(window, attr, "")
                if attr == "AXDocument":
                    document = urlsplit(str(value))
                    if document.scheme == "file" and document.netloc in ("", "localhost") and document.path:
                        paths["Document"] = unquote(document.path)
                elif value != "" and attr in ("AXMinimized", "AXFullScreen", "AXModal"):
                    value = "Yes" if value else "No"
                rows.append((PropertyGroup.WINDOW, label, str(value)))
            try:
                rect = _geometry(window)
            except RuntimeError:
                pass
        else:
            rows.append((PropertyGroup.WINDOW, "Accessibility", "This window is unavailable through Accessibility."))
    else:
        rows.append((PropertyGroup.WINDOW, "Accessibility", "Grant Accessibility permission for window details and actions."))
    if rect is not None:
        x, y, width, height = rect
        rows.extend(((PropertyGroup.GEOMETRY, "Position (points)", f"{x}, {y}"),
                     (PropertyGroup.GEOMETRY, "Size (points)", f"{width} × {height}")))
    rows.append((PropertyGroup.WINDOW, "Title", w.title))
    return Snapshot(w, rows, paths=paths)


def check_active(target: Window) -> None:
    """Verify the selected window was actually raised before previewing it."""
    if frontmost_target() != target.pid:
        raise RuntimeError("The application did not come to the foreground.")
    ref = AX.AXUIElementCreateApplication(target.pid)
    AX.AXUIElementSetMessagingTimeout(ref, 0.25)
    focused = _attribute(ref, "AXFocusedWindow")
    if focused is not None and focused != _ax_window(target):
        raise RuntimeError("The application activated a different window.")


def controls(target: Window) -> Rows:
    window = _ax_window(checked(target), request=True)
    return [(str(i), str(_attribute(child, "AXRole", "")), str(_attribute(child, "AXSubrole", "")),
             str(_attribute(child, "AXTitle", "") or _attribute(child, "AXDescription", "")))
            for i, child in enumerate(_attribute(window, "AXChildren", [])[:500], 1)]


def enable_controls(target: Window) -> tuple[int, int]:
    raise NotImplementedError("Enable Controls requires Windows.")


def enable_menu(target: Window) -> tuple[int, int]:
    raise NotImplementedError("Enable Menus requires Windows.")


def show_controls(target: Window) -> tuple[int, int]:
    raise NotImplementedError("Show Controls requires Windows.")


def _check_ax(error: int) -> None:
    if error:
        raise RuntimeError(f"The window did not respond or does not support this action (AX error {error}).")


def act(target: Window, action: str, value: int = 0) -> None:
    window = _ax_window(checked(target), request=True)
    AX.AXUIElementSetMessagingTimeout(window, 1.0)
    if action == "Activate":
        app = A.NSRunningApplication.runningApplicationWithProcessIdentifier_(target.pid)
        if app is None:
            raise RuntimeError("The process has exited.")
        restoring = app.isHidden() or bool(_attribute(window, "AXMinimized", False))
        app.unhide()
        if _attribute(window, "AXMinimized", False):
            _check_ax(AX.AXUIElementSetAttributeValue(window, "AXMinimized", False))
        app.activateWithOptions_(A.NSApplicationActivateIgnoringOtherApps)
        error = AX.AXUIElementPerformAction(window, "AXRaise")
        if restoring and error == AX.kAXErrorCannotComplete:
            # Some toolkits cannot raise a window until its restore animation finishes.
            time.sleep(0.25)
            error = AX.AXUIElementPerformAction(window, "AXRaise")
        _check_ax(error)
    elif action == "Minimize":
        _check_ax(AX.AXUIElementSetAttributeValue(window, "AXMinimized", True))
    elif action == "Close Window":
        button = _attribute(window, "AXCloseButton")
        if button is None:
            raise RuntimeError("This window has no close button.")
        _check_ax(AX.AXUIElementPerformAction(button, "AXPress"))
    elif action in ("Center", "Reset Size"):
        x, y, width, height = _geometry(window)
        screens = A.NSScreen.screens()
        top = screens[0].frame().size.height
        areas = []
        for screen in screens:
            r = screen.frame()
            areas.append((r.origin.x, top - r.origin.y - r.size.height, r.size.width, r.size.height))
        cx, cy = x + width / 2, y + height / 2
        area = next((a for a in areas if a[0] <= cx < a[0] + a[2] and a[1] <= cy < a[1] + a[3]), None)
        if area is None:
            def overlap(a: tuple[float, ...]) -> float:
                return (max(0, min(x + width, a[0] + a[2]) - max(x, a[0]))
                        * max(0, min(y + height, a[1] + a[3]) - max(y, a[1])))
            area = max(areas, key=overlap)
        if action == "Reset Size":
            size = AX.AXValueCreate(AX.kAXValueCGSizeType, (1024, 768))
            _check_ax(AX.AXUIElementSetAttributeValue(window, "AXSize", size))
            deadline = time.monotonic() + 0.25
            while True:
                _, _, width, height = _geometry(window)
                if (width, height) == (1024, 768) or time.monotonic() >= deadline:
                    break
                time.sleep(0.025)
        center = (area[0] + (area[2] - width) / 2, area[1] + (area[3] - height) / 2)
        position = AX.AXValueCreate(AX.kAXValueCGPointType, center)
        _check_ax(AX.AXUIElementSetAttributeValue(window, "AXPosition", position))
        if action == "Reset Size" and (width, height) != (1024, 768):
            raise RuntimeError(f"Application limited the size to {width} × {height}. Window centered.")
    else:
        raise ValueError(action)


def file_action(path: str, properties: bool) -> None:
    if properties:
        script = '''on run argv
tell application "Finder"
    open information window of (POSIX file (item 1 of argv) as alias)
    activate
end tell
end run'''
        result = subprocess.run(["/usr/bin/osascript", "-e", script, path], capture_output=True, text=True, timeout=15)
        check_automation_result(result, "Finder")
    else:
        System.reveal_file(path)
