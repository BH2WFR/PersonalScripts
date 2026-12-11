"""macOS privacy checks and requests for the process that owns an operation."""

import ctypes
import hashlib
import importlib
import os
import plistlib
import subprocess
import sys
import tempfile
from collections.abc import Callable
from enum import Enum
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

from .config import ConfigStore

if TYPE_CHECKING:
    from PySide6.QtCore import QObject


class MacAccess(Enum):
    """Native checks for AX operations and CoreGraphics capture or event access."""

    ACCESSIBILITY = "Accessibility"
    POST_EVENTS = "PostEvent"
    INPUT_MONITORING = "ListenEvent"
    SCREEN_RECORDING = "ScreenCapture"

    @property
    def pane(self) -> str:
        """Return the corresponding Privacy & Security settings label."""
        if self == MacAccess.INPUT_MONITORING:
            return "Input Monitoring"
        if self == MacAccess.SCREEN_RECORDING:
            return "Screen Recording"
        return "Accessibility"


@cache
def _framework(name: str) -> ctypes.CDLL:
    return ctypes.CDLL(f"/System/Library/Frameworks/{name}.framework/{name}")


def has_access(access: MacAccess, *, request: bool = False) -> bool:
    """Check current access, optionally asking macOS. Other platforms return True."""
    if sys.platform != "darwin":
        return True
    try:
        if access == MacAccess.ACCESSIBILITY:
            if request:
                try:
                    ax = importlib.import_module("ApplicationServices")
                    return bool(ax.AXIsProcessTrustedWithOptions({ax.kAXTrustedCheckOptionPrompt: True}))
                except (ImportError, AttributeError, OSError):
                    pass  # A passive native check still works without PyObjC.
            check = _framework("ApplicationServices").AXIsProcessTrusted
        else:
            verb = "Request" if request else "Preflight"
            check = getattr(_framework("CoreGraphics"), f"CG{verb}{access.value}Access")
        check.argtypes = []
        check.restype = ctypes.c_bool
        return bool(check())
    except (AttributeError, OSError):
        return False


def require_access(access: MacAccess, *, request: bool = True) -> None:
    """Raise PermissionError with the relevant Settings pane if access is unavailable."""
    if not has_access(access, request=request):
        raise PermissionError(f"Allow access for this app or its launcher in System Settings → Privacy & Security → {access.pane}.")


def check_automation_result(result: subprocess.CompletedProcess[str], target: str) -> None:
    """Report a target-specific Apple Events denial or the original osascript error."""
    if result.returncode:
        detail = result.stderr.strip()
        if "(-1743)" in detail:  # errAEEventNotPermitted
            raise PermissionError(f"Allow control of {target} in System Settings → Privacy & Security → Automation.")
        raise OSError(detail or f"Could not send the Apple event to {target}.")


def request_microphone(context: "QObject", finished: Callable[[str | None], None]) -> None:
    """Deliver None on grant or an actionable error, synchronously or after Qt's reply."""
    from PySide6.QtCore import QCoreApplication, QMicrophonePermission, QPermission, Qt

    app = QCoreApplication.instance()
    assert app is not None
    perm = QMicrophonePermission()
    status = Qt.PermissionStatus

    def deliver(result: Qt.PermissionStatus) -> None:
        if result == status.Granted:
            finished(None)
        elif result == status.Denied:
            finished("Allow microphone access in System Settings → Privacy & Security → Microphone.")
        else:
            finished("Microphone permission is unresolved. Check Microphone in System Settings, then try again.")

    state = app.checkPermission(perm)
    if state == status.Undetermined:
        def on_reply(reply: object = None) -> None:
            deliver(reply.status() if isinstance(reply, QPermission) else app.checkPermission(perm))

        app.requestPermission(perm, context, on_reply)
    else:
        deliver(state)


def _bundle_executable(cache: Path, interpreter: Path, name: str, info: bytes) -> Path:
    """Publish a complete bundle atomically, shared by launches of this interpreter."""
    version = hashlib.sha256(os.fsencode(interpreter) + info).hexdigest()[:16]
    bundle = cache / version / f"{name}.app"
    entry = Path("Contents/MacOS") / name
    if not bundle.exists():
        bundle.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=bundle.parent) as directory:
            staged = Path(directory) / bundle.name
            binary = staged / entry
            binary.parent.mkdir(parents=True)
            binary.symlink_to(interpreter)
            (staged / "Contents/Info.plist").write_bytes(info)
            try:
                staged.rename(bundle)
            except OSError:
                if not (bundle / entry).is_file():
                    raise
    return bundle / entry


def ensure_usage_descriptions(script: str, *, name: str, bundle_id: str, descriptions: dict[str, str]) -> None:
    """Re-exec the script if the main bundle lacks a required privacy usage string.

    Call on macOS after parsing arguments and before initializing the GUI.
    Supply the entry's __file__, a filesystem-safe app name, a stable bundle
    identifier and the Info.plist usage keys required by that process.
    """
    from Foundation import NSBundle  # pyright: ignore[reportAttributeAccessIssue]

    current = NSBundle.mainBundle()
    if all(current.objectForInfoDictionaryKey_(key) for key in descriptions):
        return
    info = plistlib.dumps({
        "CFBundleExecutable": name, "CFBundleIdentifier": bundle_id,
        "CFBundleName": name, "CFBundlePackageType": "APPL", "CFBundleVersion": "1",
        **descriptions,
    })
    cache = ConfigStore.user_home() / "Library/Caches/PersonalScripts" / bundle_id
    binary = _bundle_executable(cache, Path(current.executablePath()).resolve(), name, info)
    if sys.orig_argv[0] == str(binary):
        raise OSError(f"macOS could not load the privacy usage descriptions for {name}.")
    # Keep the original Python environment (including venv packages) while Cocoa
    # discovers Info.plist from the executable path passed to execve.
    env = dict(os.environ, __PYVENV_LAUNCHER__=sys.executable)
    os.execve(binary, [str(binary), script, *sys.argv[1:]], env)
