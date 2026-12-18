"""Optional Windows taskbar progress for Qt top-level windows."""

from __future__ import annotations

from enum import IntEnum
import sys
from typing import TYPE_CHECKING

from PySide6 import QtCore, QtGui, QtWidgets

if TYPE_CHECKING:
    from ._win_subclass import WindowSubclass


class _State(IntEnum):
    NONE = 0
    INDETERMINATE = 1
    NORMAL = 2
    PAUSED = 8


class TaskbarProgress(QtCore.QObject):
    """Track one window's latest progress, including when Explorer recreates its button.

    Create on the GUI thread before showing the window. Other Qt platforms and
    Windows sessions without a shell keep using the application's own progress UI.
    """

    @classmethod
    def for_window(cls, window: QtWidgets.QWidget) -> TaskbarProgress:
        """Reuse the native binding when a window rebuilds its central widget."""
        existing = window.findChild(cls, options=QtCore.Qt.FindChildOption.FindDirectChildrenOnly)
        return existing if existing is not None else cls(window)

    def __init__(self, window: QtWidgets.QWidget) -> None:
        super().__init__(window)
        self._hook: WindowSubclass | None = None
        self._button_created = 0
        self._api: _WindowsTaskbar | None = None
        self._ready = False
        self._state = _State.NONE
        self._percent: int | None = None
        if sys.platform == "win32" and QtGui.QGuiApplication.platformName() == "windows":
            import ctypes

            register = ctypes.WinDLL("user32").RegisterWindowMessageW
            register.argtypes = [ctypes.c_wchar_p]
            register.restype = ctypes.c_uint
            self._button_created = register("TaskbarButtonCreated")
            if self._button_created:
                window.installEventFilter(self)
                window.destroyed.connect(self._detach)

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """Attach before the shell creates the taskbar button for a new HWND."""
        if event.type() == QtCore.QEvent.Type.WinIdChange and isinstance(watched, QtWidgets.QWidget):
            self._detach()
            hwnd = watched.effectiveWinId()
            if hwnd:
                from ._win_subclass import WindowSubclass
                try:
                    self._hook = WindowSubclass(int(hwnd), self._message, sys.excepthook)
                except OSError:
                    pass
        return False

    def _detach(self) -> None:
        self._ready = False
        self._release()
        if self._hook is not None:
            self._hook.close()
            self._hook = None

    def _release(self) -> None:
        if self._api is not None:
            self._api.close()
            self._api = None

    def _message(self, hwnd: int, message: int, wparam: int, lparam: int) -> None:
        if message == self._button_created:
            self._release()
            self._ready = True
            if self._state != _State.NONE:
                self._apply()

    def set_progress(self, done: int = 0, total: int = 0, *, paused: bool = False) -> None:
        """Show a bounded fraction, or indeterminate progress for an unknown total."""
        percent = max(0, min(100, done * 100 // total)) if total > 0 else None
        state = _State.PAUSED if paused else _State.NORMAL if percent is not None else _State.INDETERMINATE
        self._set(state, percent)

    def clear(self) -> None:
        """Remove the indicator after completion, failure or cancellation."""
        self._set(_State.NONE, None)

    def _set(self, state: _State, percent: int | None) -> None:
        if self._state == state and self._percent == percent:
            return
        self._state, self._percent = state, percent
        if self._ready:
            self._apply()

    def _apply(self) -> None:
        from _ctypes import COMError

        assert self._hook is not None
        try:
            if self._api is None:
                self._api = _WindowsTaskbar()
            self._api.update(self._hook.hwnd, self._state, self._percent)
        except (OSError, COMError):
            # Explorer may have exited. Wait for its next button-created message.
            self._ready = False
        if not self._ready or self._state == _State.NONE:
            self._release()


class _WindowsTaskbar:
    """Hold one ITaskbarList3 reference per active task on Qt's Windows GUI thread."""

    def __init__(self) -> None:
        import ctypes as ct
        from uuid import UUID

        clsid = UUID("56fdf344-fd6d-11d0-958a-006097c9a090").bytes_le
        iid = UUID("ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf").bytes_le
        # Slots in the Windows SDK's ITaskbarList3Vtbl, including inherited methods.
        self._release = ct.WINFUNCTYPE(ct.c_ulong)(2, "Release")
        initialize = ct.WINFUNCTYPE(ct.HRESULT)(3, "HrInit")
        self._value = ct.WINFUNCTYPE(ct.HRESULT, ct.c_void_p, ct.c_uint64, ct.c_uint64)(9, "SetProgressValue")
        self._state = ct.WINFUNCTYPE(ct.HRESULT, ct.c_void_p, ct.c_uint)(10, "SetProgressState")
        self._pointer = ct.c_void_p()
        ct.OleDLL("ole32").CoCreateInstance(clsid, None, 1, iid, ct.byref(self._pointer))
        try:
            initialize(self._pointer)
        except BaseException:
            self.close()
            raise

    def update(self, hwnd: int, state: _State, percent: int | None) -> None:
        self._state(self._pointer, hwnd, state)
        if percent is not None:
            self._value(self._pointer, hwnd, percent, 100)

    def close(self) -> None:
        self._release(self._pointer)
