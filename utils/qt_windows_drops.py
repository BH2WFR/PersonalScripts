"""Receive Explorer's shell file drops in an elevated Qt window on Windows."""

import ctypes
from ctypes import wintypes as wt

from PySide6 import QtCore, QtWidgets

from .qt_file_drops import FileDropTarget


WM_DROPFILES = 0x0233
WM_COPYGLOBALDATA = 0x0049  # The shell marshals the HDROP storage with this message.
MSGFLT_ALLOW = 1

_shell = ctypes.WinDLL("shell32", use_last_error=True)
_user = ctypes.WinDLL("user32", use_last_error=True)
_ole = ctypes.WinDLL("ole32", use_last_error=True)
_shell.DragAcceptFiles.argtypes = [wt.HWND, wt.BOOL]
_shell.DragAcceptFiles.restype = None
_shell.DragQueryPoint.argtypes = [wt.HANDLE, ctypes.POINTER(wt.POINT)]
_shell.DragQueryPoint.restype = wt.BOOL
_shell.DragQueryFileW.argtypes = [wt.HANDLE, wt.UINT, wt.LPWSTR, wt.UINT]
_shell.DragQueryFileW.restype = wt.UINT
_shell.DragFinish.argtypes = [wt.HANDLE]
_shell.DragFinish.restype = None
_user.ChangeWindowMessageFilterEx.argtypes = [wt.HWND, wt.UINT, wt.DWORD, wt.LPVOID]
_user.ChangeWindowMessageFilterEx.restype = wt.BOOL
_ole.RevokeDragDrop.argtypes = [wt.HWND]
_ole.RevokeDragDrop.restype = wt.LONG


def register_explorer_drops(hwnd: int) -> None:
    """Select shell file drops for this window, including drops from ordinary Explorer."""
    for message in (WM_DROPFILES, WM_COPYGLOBALDATA):
        if not _user.ChangeWindowMessageFilterEx(hwnd, message, MSGFLT_ALLOW, None):
            raise ctypes.WinError(ctypes.get_last_error())
    # Explorer prefers the OLE target, even when the integrity levels prevent
    # reaching it. Use the shell file-drop target for this particular HWND.
    _ole.RevokeDragDrop(hwnd)
    _shell.DragAcceptFiles(hwnd, True)


def handle_explorer_drop(window: QtWidgets.QWidget, address: int) -> bool:
    """Dispatch a client-area drop to the enabled path input under the pointer."""
    message = wt.MSG.from_address(address)
    if message.message != WM_DROPFILES:
        return False
    drop = message.wParam
    try:
        point = wt.POINT()
        if not _shell.DragQueryPoint(drop, ctypes.byref(point)) or QtWidgets.QApplication.activeModalWidget():
            return True
        position = (QtCore.QPointF(point.x, point.y) / window.devicePixelRatioF()).toPoint()
        widget = window.childAt(position) or window
        while True:
            target = widget.findChild(FileDropTarget, options=QtCore.Qt.FindChildOption.FindDirectChildrenOnly)
            if target is not None:
                break
            parent = widget.parentWidget()
            if widget is window or parent is None:
                return True
            widget = parent
        if not widget.isEnabled():
            return True
        count = _shell.DragQueryFileW(drop, 0xFFFFFFFF, None, 0)
        paths = []
        name = ctypes.create_unicode_buffer(260)
        for index in range(count):
            size = _shell.DragQueryFileW(drop, index, None, 0) + 1
            if size > len(name):
                name = ctypes.create_unicode_buffer(size)
            if _shell.DragQueryFileW(drop, index, name, len(name)):
                paths.append(name.value)
    finally:
        _shell.DragFinish(drop)
    target.deliver(paths)
    return True
