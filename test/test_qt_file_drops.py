"""Exercise file-manager drag negotiation and desktop MIME formats through Qt."""

import os
import unittest
from unittest.mock import patch

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

from utils.qt_file_drops import FileDropTarget


class FileDropTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with patch.dict(os.environ, QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen")):
            cls.app = W.QApplication.instance() or W.QApplication([])

    def setUp(self) -> None:
        self.widget = W.QWidget()
        self.addCleanup(self.widget.close)
        self.received: list[list[str]] = []
        self.target = FileDropTarget(self.widget, self.received.append)

    def send(self, mime: C.QMimeData, action: C.Qt.DropAction = C.Qt.DropAction.CopyAction) -> bool:
        args = (action, mime, C.Qt.MouseButton.LeftButton, C.Qt.KeyboardModifier.NoModifier)
        enter = G.QDragEnterEvent(C.QPoint(), *args)
        W.QApplication.sendEvent(self.widget, enter)
        if not enter.isAccepted():
            return False
        drop = G.QDropEvent(C.QPointF(), *args)
        W.QApplication.sendEvent(self.widget, drop)
        self.assertEqual(drop.dropAction(), C.Qt.DropAction.CopyAction)
        return drop.isAccepted()

    def test_linux_file_manager_formats(self) -> None:
        urls = b"file://localhost/tmp/a%20b%23%2520\r\nfile:///tmp/%E4%B8%AD\r\n"
        expected = ["/tmp/a b#%20", "/tmp/中"]
        with patch("utils.qt_clipboard.sys", platform="linux"):
            for kind, payload in (
                ("text/uri-list", urls),
                ("application/x-kde4-urilist", b"# file selection\r\n" + urls),
                ("x-special/gnome-copied-files", b"cut\n" + urls + b"\0"),
                ("text/plain", b"x-special/nautilus-clipboard\ncopy\n" + urls),
            ):
                with self.subTest(kind=kind):
                    mime = C.QMimeData()
                    mime.setData(kind, payload)
                    if kind == "text/uri-list":
                        mime.setData("x-special/gnome-copied-files", b"copy\nfile:///tmp/other")
                    self.received.clear()
                    self.assertTrue(self.send(mime, C.Qt.DropAction.CopyAction | C.Qt.DropAction.MoveAction))
                    self.assertEqual(self.received, [expected])

    def test_reject_move_only_and_preserve_text_and_internal_drags(self) -> None:
        mime = C.QMimeData()
        mime.setUrls([C.QUrl("file:///tmp/sample")])
        self.assertFalse(self.send(mime, C.Qt.DropAction.MoveAction))
        for kind in ("text/plain", "application/x-qabstractitemmodeldatalist"):
            mime.clear()
            mime.setData(kind, b"/tmp/sample")
            self.assertFalse(self.send(mime))
        self.assertEqual(self.received, [])

    def test_busy_state_and_mixed_selection_are_rechecked(self) -> None:
        mime = C.QMimeData()
        local = C.QUrl("file:///tmp/report.pdf")
        self.target.all_local = True
        mime.setUrls([local, C.QUrl("https://example.org/report.pdf")])
        self.assertFalse(self.send(mime))
        mime.setUrls([local])
        args = (C.Qt.DropAction.CopyAction, mime, C.Qt.MouseButton.LeftButton, C.Qt.KeyboardModifier.NoModifier)
        enter = G.QDragEnterEvent(C.QPoint(), *args)
        W.QApplication.sendEvent(self.widget, enter)
        self.assertTrue(enter.isAccepted())
        self.target.enabled = lambda: False
        drop = G.QDropEvent(C.QPointF(), *args)
        W.QApplication.sendEvent(self.widget, drop)
        self.assertFalse(drop.isAccepted())
        self.assertEqual(self.received, [])
