"""Exercise channel switching and a real worker result across two Qt windows."""

from collections.abc import Callable
from importlib import import_module
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import patch

import numpy as np
from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from fixture_store import fixture_directory
from test_data_model import PACKAGE  # Register the private viewer package for source-mode imports.
from utils.config import ConfigStore
from utils.qt_widgets import configure_qt_application


class WindowWorkflowTests(unittest.TestCase):
    def test_switch_overlay_and_process_from_comparison(self) -> None:
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            views = import_module("personal_matrix_viewer.views.figure_export")
            operations = import_module("personal_matrix_viewer.processing.data_conversion")
            dialogs = import_module("personal_matrix_viewer.dialogs.data_conversion_dialog")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)

        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)):
            fixtures = fixture_directory("gui/window_workflow")
            first_path, second_path = (fixtures / name for name in ("first.npy", "second.npy"))
            samples = np.arange(-40., 40.).reshape(8, 10)
            np.save(first_path, samples)
            np.save(second_path, samples * 2)
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            try:
                def main_ready() -> bool:
                    return window.frame is not None and not window._jobs and not window._rebuild.isActive()

                mime = QtCore.QMimeData()
                mime.setUrls([QtCore.QUrl.fromLocalFile(str(path)) for path in (first_path, second_path)])
                args = (QtCore.Qt.DropAction.CopyAction, mime, QtCore.Qt.MouseButton.LeftButton,
                        QtCore.Qt.KeyboardModifier.NoModifier)
                for event in (QtGui.QDragEnterEvent(QtCore.QPoint(), *args), QtGui.QDropEvent(QtCore.QPointF(), *args)):
                    QtWidgets.QApplication.sendEvent(window.matrix_list.viewport(), event)
                    self.assertTrue(event.isAccepted())
                self._wait_until(main_ready)
                first, second = window.entries
                window._show_only(first)
                self._wait_until(main_ready)
                window.profile_index.setValue(3)
                window._show_only(second)
                self._wait_until(main_ready)
                window._show_only(first)
                self._wait_until(main_ready)
                self.assertEqual(window.profile_index.value(), 3)

                # Navigation snapshots copy the camera rather than sharing its mutable VTK state.
                view = window._current_channel_view()
                self.assertIsNot(view.navigation.camera, window.surface_view.canvas.camera)
                self.assertEqual(view.navigation.camera.GetPosition(), window.surface_view.canvas.camera.GetPosition())
                window.multiple_matrix_mode.setChecked(True)
                window._set_entry_visible(second, True)
                self._wait_until(main_ready)
                window.open_comparisons((first,))
                child, = window.comparisons
                self._wait_until(lambda: child.frame is not None and not child._jobs and not child._rebuild.isActive())
                self.assertIsNone(child.findChild(type(window.matrix_list)))
                self.assertIs(child._entry().document.array, first.document.array)
                self.assertIsNot(child._entry().settings, first.settings)
                self.assertTrue(first.visible and second.visible)

                # A tree-only merge action still shares its QAction with the Transform menu.
                tree_menu = window.context_menus.matrix_menu(first)
                merge = next(action for action in tree_menu.actions() if action.text().startswith("Image merge"))
                self.assertIn(merge, window.fourier_button.menu().actions())

                # Use the actual canvas action. Its nested dialog submits to the Qt worker pool.
                menu = child.context_menus.view_menu(views.FigureView.IMAGE)
                processing = next(action.menu() for action in menu.actions() if action.text() == "Process active matrix")
                assert processing is not None
                action = next(item for item in processing.actions() if item.text() == f"{operations.Conversion.ABSOLUTE.value}…")
                generated = []

                def submit() -> None:
                    dialog = app.activeModalWidget()
                    if isinstance(dialog, dialogs.DataConversionDialog):
                        QtCore.QTimer.singleShot(8000, dialog, dialog.reject)
                        dialog.result_name.setText("abs result")
                        generated.append(True)
                        dialog.generate.click()
                    elif isinstance(dialog, QtWidgets.QDialog):
                        dialog.reject()

                QtCore.QTimer.singleShot(0, submit)
                with patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.StandardButton.No):
                    action.trigger()
                self.assertTrue(generated)
                self.assertEqual(len(child.entries), 1)
                self.assertEqual(len(window.entries), 3)
                self.assertEqual(window.entries[-1].name, "abs result")
                np.testing.assert_array_equal(window.entries[-1].document.array, np.abs(samples))
                controller = import_module("personal_matrix_viewer.application.processing_controller")
                errors: list[str] = []

                def dismiss_error(dialog: QtWidgets.QDialog, _title: str, message: str) -> QtWidgets.QMessageBox.StandardButton:
                    errors.append(message)
                    dialog.reject()
                    return QtWidgets.QMessageBox.StandardButton.Ok

                with (patch.object(controller, "run_conversions", side_effect=ValueError("simulated conversion failure")),
                      patch.object(QtWidgets.QMessageBox, "warning", side_effect=dismiss_error)):
                    QtCore.QTimer.singleShot(0, submit)
                    action.trigger()
                self.assertEqual(len(errors), 1)
                self.assertIn("simulated conversion failure", errors[0])
                self.assertEqual(len(window.entries), 3)
                child.open_in_main()
                self.assertFalse(window.comparisons)
                self.assertIs(window._entry(), first)
            finally:
                window.close()
                window.deleteLater()
                QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
                app.processEvents()

    def _wait_until(self, ready: Callable[[], bool]) -> None:
        deadline = monotonic() + 10
        while monotonic() < deadline:
            QtTest.QTest.qWait(20)
            if ready():
                return
        self.fail("Timed out while loading the current channel")
