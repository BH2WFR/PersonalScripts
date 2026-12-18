"""Exercise taskbar state transitions offscreen or with QT_QPA_PLATFORM=windows."""

import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtTest, QtWidgets

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.qt_taskbar import TaskbarProgress, _State
from utils.qt_widgets import configure_qt_application


class TaskbarTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        assert isinstance(self.app, QtWidgets.QApplication)
        configure_qt_application(self.app)
        self.window = QtWidgets.QWidget()
        self.addCleanup(self.window.close)
        self.progress = TaskbarProgress.for_window(self.window)

    def test_progress_replay_pause_and_clear(self) -> None:
        progress = self.progress
        self.assertIs(progress, TaskbarProgress.for_window(self.window))
        with patch.object(progress, "_apply") as send:
            progress.set_progress()
            send.assert_not_called()
            progress._button_created = 1234
            progress._message(42, 1234, 0, 0)
            self.assertEqual(progress._state, _State.INDETERMINATE)
            progress.set_progress(10, 1000)
            progress.set_progress(11, 1000)
            self.assertEqual(send.call_count, 2)
            self.assertEqual(progress._percent, 1)
            progress.set_progress(11, 1000, paused=True)
            self.assertEqual(progress._state, _State.PAUSED)
            progress.set_progress(11, 1000)
            self.assertEqual(progress._state, _State.NORMAL)
            progress._message(42, 1234, 0, 0)
            self.assertEqual(send.call_count, 5)
            progress.clear()
            progress.clear()
            self.assertEqual(send.call_count, 6)
            self.assertEqual(progress._state, _State.NONE)

    def test_windows_shell(self) -> None:
        if QtWidgets.QApplication.platformName() != "windows":
            self.skipTest("Requires an interactive Windows desktop")
        self.window.setWindowTitle("PDF taskbar progress test")
        self.window.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.window.showMinimized()
        for _ in range(60):
            if self.progress._ready:
                break
            QtTest.QTest.qWait(50)
        self.assertTrue(self.progress._ready, "Explorer did not announce the taskbar button")
        self.progress.set_progress()
        self.progress.set_progress(1, 3)
        self.assertIsNotNone(self.progress._api)
        self.progress.set_progress(1, 3, paused=True)
        self.progress.set_progress(2, 3)
        self.progress.clear()
        self.assertIsNone(self.progress._api)
        self.assertTrue(self.progress._ready)
        self.window.destroy()
        self.assertFalse(self.progress._ready)
        self.assertIsNone(self.progress._hook)
