"""Exercise shared task controls, real GUI workers and cancelled staged saves.

Uses generated PDFs and offscreen Qt only. Run with the project's conda Python:
    python -m unittest discover -s test -p test_pdf_task_control.py
"""

import os
from pathlib import Path
import runpy
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtPdf, QtTest, QtWidgets
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from utils import *

TOOLS = ROOT / "tools/document-processing"
load_app = runpy.run_path(str(TOOLS / "pdf-binarizer.py"))["load_app"]
preview_reply = load_app("common.pixel_transfer").preview_reply
preview_buffer = load_app("common.preview_buffer")
from personal_pdf_tools.binarizer.app import BinarizeWindow
from personal_pdf_tools.ocr.app import OcrWindow
from personal_pdf_tools.common.viewer import PageViewer
from personal_pdf_tools.common.preferences import remember_directory
from personal_pdf_tools.common.file_actions import show_pdf_output
from personal_pdf_tools.common.jobs import JobRunner
from personal_pdf_tools.common.navigation import NavigationPane
from personal_pdf_tools.common.task_buttons import TaskButtons
from personal_pdf_tools.common.task_control import Cancelled, TaskControl
from personal_pdf_tools.bookmark_editor.app import BookmarksWindow
from personal_pdf_tools.font_replacer.app import FontReplaceWindow
from personal_pdf_tools.font_replacer.model import ReplacementRule
from personal_pdf_tools.font_replacer.worker import Worker as FontWorker
from personal_pdf_tools.page_splitter.app import SplitWindow


def wait_for(predicate: Callable[[], bool], timeout: float = 20) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("Timed out waiting for task control state.")
        QtWidgets.QApplication.processEvents()
        QtTest.QTest.qWait(10)


def select_preview_action(viewer: PageViewer, name: str) -> list[str]:
    """Open the viewport context menu and activate a named item through Qt."""
    seen: list[str] = []

    def choose() -> None:
        menu = QtWidgets.QApplication.activePopupWidget()
        if isinstance(menu, QtWidgets.QMenu):
            actions = menu.actions()
            seen.extend(action.text() for action in actions)
            action = next((item for item in actions if item.text() == name), None)
            if action is None or not action.isEnabled():
                menu.close()
            else:
                menu.setActiveAction(action)
                QtTest.QTest.keyClick(menu, QtCore.Qt.Key.Key_Return)

    point = viewer.viewport().rect().center()
    event = QtGui.QContextMenuEvent(QtGui.QContextMenuEvent.Reason.Mouse, point,
                                    viewer.viewport().mapToGlobal(point))
    QtCore.QTimer.singleShot(0, choose)
    QtWidgets.QApplication.sendEvent(viewer.viewport(), event)
    return seen


class TaskControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.application.setStyle("Fusion")

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(dir=ROOT / "tmp", prefix="task-control-")
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.enterContext(patch("utils.config.ConfigStore.directory", return_value=self.folder / "user-config"))
        self.source = self.folder / "source.pdf"
        with pymupdf.open() as document:
            for number in range(3):
                page = document.new_page(width=300, height=300)
                page.insert_text((20, 30), f"Page {number + 1}")
            document.save(self.source)

    @staticmethod
    def idle(window: QtWidgets.QMainWindow) -> bool:
        timer = getattr(window, "timer", None)
        return not window.runner.busy and (timer is None or not timer.isActive())

    def close_window(self, window: QtWidgets.QMainWindow) -> None:
        window.runner.stop()
        wait_for(lambda: self.idle(window))
        window.dirty = False
        window.close()
        window.deleteLater()
        self.application.processEvents()

    def test_bookmark_click_keeps_the_exact_row_for_shared_destinations(self) -> None:
        navigation = NavigationPane()
        self.addCleanup(navigation.close)
        navigation.load(["1", "2", "3", "4"], [(1, "2.3", 4), (1, "3.2", 4), (1, "Other bookmark", 2)])
        navigation.select_page(0)
        tree = navigation.bookmarks
        navigation.setCurrentWidget(tree)
        navigation.resize(400, 240)
        navigation.show()
        self.application.processEvents()

        requested: list[int] = []
        navigation.pageRequested.connect(requested.append)
        navigation.pageRequested.connect(navigation.select_page)

        def click(row: int) -> None:
            item = tree.topLevelItem(row)
            assert item is not None
            QtTest.QTest.mouseClick(tree.viewport(), QtCore.Qt.MouseButton.LeftButton,
                                   pos=tree.visualItemRect(item).center())
            self.assertIs(tree.currentItem(), item)
            self.assertEqual(tree.selectedItems(), [item])

        click(1)  # Arrive from another page through the second bookmark.
        self.assertEqual(requested, [3])
        navigation.select_page(3)
        self.assertIs(tree.currentItem(), tree.topLevelItem(1))
        click(0)
        click(1)
        self.assertEqual(requested, [3])  # Same-page bookmarks need no preview work.
        self.assertEqual(navigation.selected_pages(), (3,))

        navigation.select_page(1)
        self.assertIs(tree.currentItem(), tree.topLevelItem(2))
        navigation.select_page(3)
        self.assertIs(tree.currentItem(), tree.topLevelItem(0))
        navigation.select_page(2)
        self.assertFalse(tree.selectedItems())

    def test_taskbar_tracks_jobs_and_queues_without_preview_noise(self) -> None:
        window = QtWidgets.QWidget()
        self.addCleanup(window.close)
        runner = JobRunner(TOOLS / "pdf-binarizer.py", window)
        controls = TaskButtons(runner, window, with_progress=True)
        taskbar = controls.taskbar
        with patch.object(taskbar, "set_progress") as update, patch.object(taskbar, "clear") as clear:
            runner.busy = True
            runner.busyChanged.emit(True)
            update.assert_not_called()
            runner.controllable = True
            runner.busyChanged.emit(True)
            update.assert_called_with(0, 0, paused=False)
            runner.progress.emit({"done": 7, "total": 10})
            update.assert_called_with(7, 10, paused=False)
            runner.paused = True
            runner.controlChanged.emit()
            update.assert_called_with(7, 10, paused=True)
            runner.paused = False
            runner.controlChanged.emit()
            update.assert_called_with(7, 10, paused=False)
            controls.set_queue_progress(2, 5)
            runner.progress.emit({"done": 8, "total": 10})
            update.assert_called_with(2, 5, paused=False)
            clear.reset_mock()
            runner.busy = runner.controllable = False
            runner.busyChanged.emit(False)
            clear.assert_not_called()
            controls.set_queue_progress(2, 5, paused=True)
            update.assert_called_with(2, 5, paused=True)
            controls.set_queue_progress()
            clear.assert_called_once()

    def test_gui_export_pause_stop_resume_and_reuse(self) -> None:
        """All migrated windows use the same controls and keep edits after Stop."""
        for window_class, entry in ((SplitWindow, "pdf-page-splitter.py"),
                                    (FontReplaceWindow, "pdf-font-replacer.py"),
                                    (BookmarksWindow, "pdf-bookmark-editor.py")):
            with self.subTest(tool=entry), patch.object(QtWidgets.QMessageBox, "exec", return_value=0):
                window = window_class(TOOLS / entry)
                self.addCleanup(self.close_window, window)
                window.show()
                window.open_path(self.source)
                wait_for(lambda: self.idle(window))
                controls = window.task_buttons
                self.assertTrue(controls.isVisible())
                self.assertFalse(window.left.isAncestorOf(controls))
                self.assertGreaterEqual(controls.mapTo(window, QtCore.QPoint()).y(),
                                        window.viewer.mapTo(window, window.viewer.rect().bottomLeft()).y())
                self.assertFalse(controls.pause_button.isEnabled())
                self.assertFalse(controls.stop_button.isEnabled())
                self.assertFalse(controls.pause_button.icon().isNull())
                self.assertFalse(controls.stop_button.icon().isNull())
                pause_icon = controls.pause_button.icon().cacheKey()
                if isinstance(window, FontReplaceWindow):
                    window.rules = [ReplacementRule(color_only=True, color="#123456")]
                output = self.folder / f"{entry}.pdf"
                output.write_bytes(b"existing output")
                results: list[dict] = []
                window.runner.completed.connect(results.append)
                for stop in (True, False):
                    # A fresh worker cannot finish before the pause marker is written.
                    window.runner.shutdown()
                    with patch(f"{window.__module__}.choose_pdf_output", return_value=(output, True)):
                        window._export()
                    controls = window.task_buttons
                    controls.pause_button.click()
                    marker = window.runner.pause_marker
                    wait_for(lambda: window.runner.paused)
                    self.assertIsNone(QtWidgets.QApplication.overrideCursor())
                    self.assertTrue(window.runner.busy)
                    self.assertFalse(window.export_button.isEnabled())
                    self.assertEqual(controls.pause_button.text(), "Resume")
                    self.assertNotEqual(controls.pause_button.icon().cacheKey(), pause_icon)
                    progress = window.progress_bar if isinstance(window, BookmarksWindow) else controls.progress_bar
                    self.assertIsNotNone(progress)
                    self.assertTrue(progress.isVisible())
                    self.assertEqual(output.read_bytes(), b"existing output")
                    (controls.stop_button if stop else controls.pause_button).click()
                    wait_for(lambda: self.idle(window))
                    self.assertFalse(marker.exists())
                    self.assertIsNone(QtWidgets.QApplication.overrideCursor())
                    self.assertTrue(window.export_button.isEnabled())
                    self.assertTrue(controls.isVisible())
                    self.assertFalse(controls.pause_button.isEnabled())
                    self.assertFalse(controls.stop_button.isEnabled())
                    self.assertEqual(controls.pause_button.icon().cacheKey(), pause_icon)
                    self.assertEqual(results[-1]["kind"], "cancelled" if stop else "exported")
                    if stop:
                        self.assertEqual(output.read_bytes(), b"existing output")
                with Pdf.open_document(output, interactive=False) as (document, _):
                    self.assertGreaterEqual(document.page_count, 3)

    def test_close_open_different_pdf_and_process_beside_new_source(self) -> None:
        second = self.folder / "other folder" / "第二份.pdf"
        second.parent.mkdir()
        with pymupdf.open() as document:
            document.new_page().insert_text((20, 30), "Second document")
            document.save(second)

        for window_class, entry, suffix, title in (
                (BinarizeWindow, "pdf-binarizer", "_binarized", "PDF Binarizer"),
                (BookmarksWindow, "pdf-bookmark-editor", "_bookmarked", "PDF Bookmark Editor"),
                (FontReplaceWindow, "pdf-font-replacer", "_font_replaced", "PDF Font Replacer"),
                (OcrWindow, "pdf-ocr", "_ocred", "PDF OCR"),
                (SplitWindow, "pdf-page-splitter", "_splitted", "PDF Page Splitter")):
            with self.subTest(tool=entry), patch.object(QtWidgets.QApplication, "alert") as alert, \
                    patch.object(QtWidgets.QMessageBox, "warning") as warning:
                window = window_class(TOOLS / f"{entry}.py")
                self.addCleanup(self.close_window, window)
                window.show()
                self.assertEqual(window.windowTitle(), title)
                self.assertEqual(window.export_button.text(), "Save PDF…")
                self.assertFalse(window.export_button.icon().isNull())
                first, replacement = self.source, second
                if isinstance(window, OcrWindow):
                    # Use inputs without selectable text to skip the existing text prompt.
                    first, replacement = first.with_stem("first scan"), second.with_stem("第二份扫描件")
                    for scan in (first, replacement):
                        with pymupdf.open() as document:
                            document.new_page(width=300, height=300)
                            document.save(scan)
                for source in (first, replacement):
                    with patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(source), "")):
                        opener = window.open_pdf_button if isinstance(window, BinarizeWindow) else window.open_button
                        opener.click()
                    wait_for(lambda: warning.called or (self.idle(window) and window.viewer._token is not None
                             and window.viewer._token[0] == str(source)))
                    self.assertFalse(warning.called, warning.call_args)
                    self.assertEqual(window.windowTitle(), f"{title} - {source.name}")
                    toolbar = window.toolbar
                    self.assertEqual(toolbar.auto_fit.text(), "Auto fit")
                    self.assertTrue(toolbar.auto_fit.isChecked())
                    self.assertFalse(toolbar.zoom.isReadOnly())
                    toolbar.zoom.setFocus()
                    toolbar.zoom.selectAll()
                    QtTest.QTest.keyClicks(toolbar.zoom, "225")
                    QtTest.QTest.keyClick(toolbar.zoom, QtCore.Qt.Key.Key_Return)
                    self.assertAlmostEqual(window.viewer.transform().m11(), 2.25)
                    window.viewer.fit_page()
                    self.assertAlmostEqual(toolbar.zoom.value(), window.viewer.transform().m11() * 100, places=2)
                    if source == first:
                        closer = (window.close_pdf_button if isinstance(window, (BookmarksWindow, BinarizeWindow))
                                  else window.close_button)
                        closer.click()
                        self.assertTrue(window.isVisible())
                        self.assertIsNone(window.viewer._token)
                        self.assertEqual(window.windowTitle(), title)
                        self.assertFalse(window.export_button.isEnabled())
                        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)

                if isinstance(window, FontReplaceWindow):
                    window.rules = [ReplacementRule(color_only=True, color="#123456")]
                    window._enabled()
                elif isinstance(window, (BinarizeWindow, OcrWindow)):
                    alert.assert_not_called()
                    self.assertFalse(window.export_button.isEnabled())
                    button = window.binarize_button if isinstance(window, BinarizeWindow) else window.ocr_button
                    with patch.object(QtWidgets.QMessageBox, "information") as info:
                        button.click()
                        wait_for(lambda: self.idle(window) and window.draft is not None)
                    info.assert_called_once()
                    self.assertIn("Save PDF", info.call_args.args[2])
                    alert.assert_called_once_with(window)
                    alert.reset_mock()
                    self.assertTrue(window.export_button.isEnabled())
                remember_directory(window, "save-pdf", first)
                output = replacement.with_stem(f"{replacement.stem}{suffix}")
                alert.assert_not_called()
                with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(output), "")) as save, \
                        patch.object(QtWidgets.QMessageBox, "exec", return_value=0) as completed:
                    window.export_button.click()
                    self.assertEqual(Path(save.call_args.args[2]), output)
                    wait_for(lambda: warning.called or (output.is_file() and self.idle(window)))
                self.assertFalse(warning.called, warning.call_args)
                completed.assert_called_once()
                alert.assert_called_once_with(window)
                self.assertEqual(window.windowTitle(), f"{title} - {replacement.name}")
                with Pdf.open_document(output, interactive=False) as (result, _):
                    self.assertEqual(result.page_count, 2 if isinstance(window, SplitWindow) else 1)

    def test_completion_dialog_opens_only_the_chosen_output(self) -> None:
        parent = QtWidgets.QWidget()
        output = self.folder / "目录 with spaces" / "result.pdf"
        message = f"Saved:\n{output}"
        for choice in ("OK", "Open path", "Escape"):
            with self.subTest(choice=choice), patch.object(System, "reveal_file") as reveal:
                seen: list[tuple[str, set[str]]] = []

                def choose() -> None:
                    box = QtWidgets.QApplication.activeModalWidget()
                    if isinstance(box, QtWidgets.QMessageBox):
                        actions = {button.text(): button for button in box.buttons()}
                        seen.append((box.text(), set(actions)))
                        if choice in actions:
                            actions[choice].click()
                        else:
                            QtTest.QTest.keyClick(box, QtCore.Qt.Key.Key_Escape)

                QtCore.QTimer.singleShot(0, choose)
                self.assertEqual(show_pdf_output(parent, output), choice == "Open path")
                self.assertEqual(seen, [(message, {"OK", "Open path"})])
                if choice == "Open path":
                    reveal.assert_called_once_with(output)
                else:
                    reveal.assert_not_called()

    def test_confirmed_source_overwrite_reloads_the_processed_pdf(self) -> None:
        for window_class, entry in ((BinarizeWindow, "pdf-binarizer"), (BookmarksWindow, "pdf-bookmark-editor"),
                                    (FontReplaceWindow, "pdf-font-replacer"), (OcrWindow, "pdf-ocr"),
                                    (SplitWindow, "pdf-page-splitter")):
            with self.subTest(tool=entry):
                source = self.folder / f"{entry}.pdf"
                source.write_bytes(self.source.read_bytes())
                window = window_class(TOOLS / f"{entry}.py")
                self.addCleanup(self.close_window, window)
                window.show()
                window.open_path(source)
                wait_for(lambda: self.idle(window) and window.viewer._pdf_page is not None)
                if isinstance(window, FontReplaceWindow):
                    window.rules = [ReplacementRule(color_only=True, color="#123456")]
                    window._enabled()
                elif isinstance(window, OcrWindow):
                    window._set_ignored([1, 2], True)
                    with patch.object(QtWidgets.QMessageBox, "information"):
                        window.ocr_button.click()
                        wait_for(lambda: self.idle(window) and window.draft is not None)
                elif isinstance(window, BinarizeWindow):
                    with patch.object(QtWidgets.QMessageBox, "information"):
                        window.binarize_button.click()
                        wait_for(lambda: self.idle(window) and window.draft is not None)
                replies = []
                window.runner.completed.connect(replies.append)
                with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(source), "")), \
                     patch.object(QtWidgets.QMessageBox, "exec", return_value=0), \
                     patch.object(QtWidgets.QMessageBox, "clickedButton",
                                  new=lambda box: next((b for b in box.buttons() if b.text() == "Overwrite source PDF"), None)), \
                     patch.object(QtWidgets.QMessageBox, "critical") as critical, \
                     patch.object(QtWidgets.QMessageBox, "warning") as warning:
                    window.export_button.click()
                    wait_for(lambda: self.idle(window) and any(reply["kind"] in ("preview", "error") for reply in replies))
                    critical.assert_not_called()
                    warning.assert_not_called()
                self.assertTrue(any(reply.get("source_replaced") for reply in replies), replies)
                self.assertIn("opened", [reply["kind"] for reply in replies])
                with Pdf.open_document(source, interactive=False) as (doc, _):
                    self.assertEqual(doc.page_count, 6 if isinstance(window, SplitWindow) else 3)

    def test_binarization_dialog_reports_decrease_increase_and_unchanged_size(self) -> None:
        window = BinarizeWindow(TOOLS / "pdf-binarizer.py")
        self.addCleanup(self.close_window, window)
        for size, change in ((1024, "-1.00 KB (-50.0%)"), (3072, "+1.00 KB (+50.0%)"), (2048, "0 B (0.0%)")):
            with self.subTest(size=size):
                seen: list[str] = []

                def dismiss() -> None:
                    dialog = QtWidgets.QApplication.activeModalWidget()
                    if isinstance(dialog, QtWidgets.QMessageBox):
                        seen.append(dialog.text())
                        dialog.accept()

                QtCore.QTimer.singleShot(0, dismiss)
                window._completed({"kind": "binarized", "path": str(self.folder / "draft.pdf"),
                                   "source_stamp": "sample", "before_bytes": 2048, "after_bytes": size})
                self.assertEqual(len(seen), 1)
                self.assertIn("Before: 2.00 KB (2,048 bytes)", seen[0])
                self.assertIn(f"({size:,} bytes)", seen[0])
                self.assertIn(f"Size change: {change}", seen[0])
                self.assertIn("Save PDF", seen[0])

    def test_preview_shows_sharp_pixel_edges_at_high_zoom(self) -> None:
        """Check the painted black/white boundary when crossing 100% in both directions."""
        viewer = PageViewer()
        self.addCleanup(viewer.close)
        viewer.resize(320, 320)
        viewer.show()
        page = QtGui.QPixmap(24, 24)
        page.fill(QtCore.Qt.GlobalColor.white)
        with QtGui.QPainter(page) as painter:
            painter.fillRect(0, 0, 12, 24, QtCore.Qt.GlobalColor.black)
        viewer.set_pixmap(page, "page")

        def edge_values() -> set[int]:
            image = viewer.viewport().grab().toImage()
            center = viewer.mapFromScene(12, 12) * image.devicePixelRatioF()
            return {image.pixelColor(center.x() + dx, center.y()).red() for dx in range(-5, 6)}

        mode = QtCore.Qt.TransformationMode
        self.assertEqual(edge_values(), {0, 255})  # Fit enlarges this small image.
        for zoom in (99.99, 100, 125, 150, 775, 75):
            with self.subTest(zoom=zoom):
                viewer.set_zoom(zoom)
                if zoom >= 100:
                    self.assertEqual(viewer._item.transformationMode(), mode.FastTransformation)
                    self.assertEqual(edge_values(), {0, 255})
                else:
                    self.assertEqual(viewer._item.transformationMode(), mode.SmoothTransformation)

        viewer.actual_pixels()
        point = viewer.viewport().rect().center()
        for delta, expected in ((-120, mode.SmoothTransformation), (120, mode.FastTransformation)):
            event = QtGui.QWheelEvent(QtCore.QPointF(point), QtCore.QPointF(viewer.viewport().mapToGlobal(point)),
                                      QtCore.QPoint(), QtCore.QPoint(0, delta), QtCore.Qt.MouseButton.NoButton,
                                      QtCore.Qt.KeyboardModifier.NoModifier, QtCore.Qt.ScrollPhase.NoScrollPhase, False)
            QtWidgets.QApplication.sendEvent(viewer.viewport(), event)
            self.assertEqual(viewer._item.transformationMode(), expected)

    def test_space_reuses_snapshots_and_keeps_position_and_export(self) -> None:
        slot = preview_buffer.PreviewBuffer()
        self.addCleanup(slot.close)
        viewer = PageViewer()
        self.addCleanup(viewer.close)
        viewer.resize(420, 320)
        viewer.show()
        viewer.setFocus()
        self.application.processEvents()

        def sample(x: float) -> QtGui.QColor:
            image = viewer.viewport().grab().toImage()
            return image.pixelColor(round(image.width() * x), image.height() // 2)

        red, blue = QtGui.QColor("red"), QtGui.QColor("blue")
        with patch.object(Pdf, "render_page", side_effect=AssertionError("Unexpected full page raster")):
            with pymupdf.open() as doc:
                for color in ((1, 0, 0), (0, 0, 1)):
                    page = doc.new_page(width=400, height=300)
                    page.draw_rect(page.rect, fill=color, color=color)
                message = preview_reply(doc[1], {"pixel_buffer": slot.name}, {}, original=doc[0])
                frame = slot.read_frame(message)
            self.assertIsInstance(frame, preview_buffer.PdfFrame)
            viewer.set_pixmap(frame, 1)
            viewer.set_zoom(180)
            viewer.centerOn(230, 190)
            transform = viewer.viewportTransform()
            self.assertEqual(sample(.25), blue)
            QtTest.QTest.keyPress(viewer, QtCore.Qt.Key.Key_Space)
            self.assertEqual(sample(.75), red)
            QtTest.QTest.keyRelease(viewer, QtCore.Qt.Key.Key_Space)
            self.assertEqual(sample(.75), blue)
            control = QtWidgets.QCheckBox()
            def refresh() -> None:
                viewer.set_pixmap(frame.comparison() if viewer.showing_original else frame, 1)

            viewer.bind_original(control, refresh)
            control.setChecked(True)
            refresh()
            self.assertEqual(sample(.75), red)
            QtTest.QTest.keyPress(viewer, QtCore.Qt.Key.Key_Space)
            self.assertEqual(sample(.75), blue)
            self.assertTrue(control.isChecked())
            QtTest.QTest.keyRelease(viewer, QtCore.Qt.Key.Key_Space)
            self.assertEqual(sample(.75), red)
            control.setChecked(False)
            refresh()
            QtTest.QTest.keyPress(viewer, QtCore.Qt.Key.Key_Space)
            self.assertEqual(sample(.9), red)
            self.application.sendEvent(viewer, QtGui.QFocusEvent(QtCore.QEvent.Type.FocusOut))
            self.assertEqual(sample(.9), blue)
            self.assertEqual(viewer.viewportTransform(), transform)
        self.assertEqual(viewer._original.toImage().pixelColor(20, 20), blue)
        viewer.clear()
        self.assertIsNone(viewer._peek)

    def test_preview_uses_rgb_only_when_snapshot_unavailable(self) -> None:
        slot = preview_buffer.PreviewBuffer()
        self.addCleanup(slot.close)
        with pymupdf.open() as doc, patch("personal_pdf_tools.common.pixel_transfer._snapshot", return_value=b""):
            page = doc.new_page(width=100, height=200)
            message = preview_reply(page, {"pixel_buffer": slot.name}, {}, dpi=72)
            self.assertNotIn("pdf_bytes", message)
            frame = slot.read_frame(message)
            self.assertIsInstance(frame, QtGui.QPixmap)
            self.assertEqual(frame.size(), QtCore.QSize(100, 200))

    def test_zoom_renders_visible_vector_paths_at_device_resolution(self) -> None:
        source = self.folder / "vector.pdf"
        with pymupdf.open() as document:
            page = document.new_page(width=400, height=400)
            page.draw_line((0, 0), (400, 400), width=2)
            Pdf.save_new(document, source)
        window = BookmarksWindow(TOOLS / "pdf-bookmark-editor.py")
        self.addCleanup(self.close_window, window)
        window.show()
        window.open_path(source)
        viewer = window.viewer
        wait_for(lambda: viewer._pdf_page is not None and self.idle(window))
        base = viewer._original.toImage()
        viewer.set_zoom(1200)
        viewer.centerOn(viewer._bounds.center())
        calls = []
        render = QtPdf.QPdfDocument.render

        def record(doc: QtPdf.QPdfDocument, page: int, size: QtCore.QSize,
                   options: QtPdf.QPdfDocumentRenderOptions) -> QtGui.QImage:
            calls.append((size, options.scaledSize()))
            return render(doc, page, size, options)

        with patch.object(QtPdf.QPdfDocument, "render", record):
            image = viewer.viewport().grab().toImage()
        size, full = calls[-1]
        self.assertLessEqual(size.width(), image.width() + 2)
        self.assertLessEqual(size.height(), image.height() + 2)
        self.assertAlmostEqual(viewer._bounds.width(), 400 * viewer.logicalDpiX() / 72)
        self.assertEqual(full.width(), round(viewer._bounds.width() * 12 * image.devicePixelRatioF()))
        row = [image.pixelColor(x, image.height() // 2).red() for x in range(image.width())]
        self.assertIn(0, row)
        self.assertIn(255, row)
        self.assertLessEqual(sum(0 < value < 255 for value in row), 4)
        self.assertEqual(viewer._original.toImage(), base)
        with patch.object(QtPdf.QPdfDocument, "render", record):
            viewer.set_regions([(.48, .48, .52, .52)])
            viewer.viewport().grab()
        self.assertEqual(len(calls), 1)

    def test_preview_context_menu_outputs_in_all_five_tools(self) -> None:
        """Drive real viewport menus and check the content of each output format."""
        slot_errors = self.enterContext(patch.object(sys, "excepthook"))
        source = self.folder / "预览.pdf"
        with pymupdf.open() as fixture:
            fixture.new_page()
            page = fixture.new_page(width=300, height=200)
            page.draw_rect(pymupdf.Rect(50, 50, 100, 100), color=(0, .5, 1))
            page.insert_text((20, 30), "Page 2")
            page.set_rotation(90)
            fixture.save(source)
        labels = ["Save this page as PDF (source)", "Save this page as PDF (image)", "Save this page as PNG",
                  "", "Copy this page as image"]
        for window_class, entry in ((BinarizeWindow, "pdf-binarizer"), (BookmarksWindow, "pdf-bookmark-editor"),
                                    (FontReplaceWindow, "pdf-font-replacer"), (OcrWindow, "pdf-ocr"),
                                    (SplitWindow, "pdf-page-splitter")):
            with self.subTest(tool=entry):
                window = window_class(TOOLS / f"{entry}.py")
                self.addCleanup(self.close_window, window)
                window.show()
                window.open_path(source)
                wait_for(lambda: window.viewer._pdf_page is not None and self.idle(window))
                window.go_page(1 if isinstance(window, BinarizeWindow) else 2)
                wait_for(lambda: window.viewer._pdf_page is not None and
                         window.viewer._pdf_page.number == 2 and self.idle(window))
                viewer = window.viewer
                self.assertTrue(viewer._item.has_pdf)
                viewer.set_zoom(10)
                viewer.set_regions([(.1, .1, .5, .5)])
                expected = viewer._original.toImage().convertToFormat(QtGui.QImage.Format.Format_RGB888)
                wanted_labels = labels + (["", "Save shown page with binarizer settings"]
                                           if isinstance(window, BinarizeWindow) else [])
                for name in (labels[0], labels[1], labels[2], labels[4]):
                    with self.subTest(action=name):
                        filename = f"{entry}-{labels.index(name)}" + (".png" if name == labels[2] else ".pdf")
                        output = self.folder / filename
                        with patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                                          return_value=(str(output), "")) as select, \
                                patch("personal_pdf_tools.common.page_menu.show_pdf_output") as complete, \
                                patch.object(QtWidgets.QMessageBox, "warning") as warning:
                            seen = select_preview_action(viewer, name)
                        self.assertEqual(seen, wanted_labels)
                        warning.assert_not_called()
                        if name == labels[4]:
                            select.assert_not_called()
                            clipboard = self.application.clipboard().image()
                            self.assertEqual(clipboard.convertToFormat(expected.format()), expected)
                            continue
                        default = Path(select.call_args.args[2])
                        self.assertEqual(default.parent, source.parent)
                        self.assertIn("_p2", default.name)
                        complete.assert_called_once()
                        if name == labels[2]:
                            self.assertEqual(QtGui.QImage(str(output)).convertToFormat(expected.format()), expected)
                            continue
                        with Pdf.open_document(output, interactive=False) as (document, _):
                            self.assertEqual(document.page_count, 1)
                            self.assertEqual(document[0].rect, pymupdf.Rect(0, 0, 200, 300))
                            if name == labels[0]:
                                self.assertEqual(document[0].get_text().strip(), "Page 2")
                                self.assertTrue(document[0].get_drawings())
                            else:
                                self.assertEqual(document[0].get_text(), "")
                                image, = document[0].get_images()
                                self.assertEqual(image[2:4], (expected.width(), expected.height()))
                                raster = pymupdf.Pixmap(document, image[0])
                                actual = QtGui.QImage(raster.samples, raster.width, raster.height, raster.stride,
                                                      QtGui.QImage.Format.Format_RGB888).copy()
                                self.assertEqual(actual, expected)

                if isinstance(window, BinarizeWindow):
                    output = self.folder / "profile-page.pdf"
                    window.open_saved_preview.setChecked(False)
                    with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(output), "")), \
                            patch("personal_pdf_tools.binarizer.app.show_pdf_output") as completed:
                        select_preview_action(viewer, wanted_labels[-1])
                        wait_for(lambda: self.idle(window) and output.exists())
                        completed.assert_called_once()
                    with Pdf.open_document(output, interactive=False) as (document, _):
                        self.assertEqual(document.page_count, 1)
                        self.assertEqual(document[0].get_text().strip(), "Page 2")
                slot_errors.assert_not_called()

    def test_ocr_comparison_does_not_switch_single_page_exports(self) -> None:
        window = OcrWindow(TOOLS / "pdf-ocr.py")
        self.addCleanup(self.close_window, window)
        window.show()
        window.open_path(self.source)
        wait_for(lambda: self.idle(window))
        viewer = window.viewer
        original = viewer._original.toImage()
        window._set_ignored([1, 2], True)
        window.panel.deskew.setChecked(True)
        window.panel.manual_override.click()
        window.panel.manual_angle.setValue(3.)
        with patch("personal_pdf_tools.ocr.app.show_pdf_completion"):
            window.rotate_button.click()
            wait_for(lambda: self.idle(window))
        expected = viewer._original.toImage()
        self.assertNotEqual(original, expected)
        window.original.click()
        wait_for(lambda: self.idle(window))
        self.assertEqual(viewer._original.toImage(), original)
        for label, filename in (("PDF (source)", "vector.pdf"), ("PDF (image)", "raster.pdf"), ("PNG", "page.png")):
            output = self.folder / filename
            with (self.subTest(label=label), patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                    return_value=(str(output), "")), patch("personal_pdf_tools.common.page_menu.show_pdf_output")):
                select_preview_action(viewer, f"Save this page as {label}")
                if label == "PNG":
                    self.assertEqual(QtGui.QImage(str(output)).convertToFormat(expected.format()), expected)
                else:
                    with Pdf.open_document(output, interactive=False) as (doc, _):
                        if label == "PDF (source)":
                            self.assertEqual(doc[0].get_text().strip(), "Page 1")
                            self.assertNotEqual(doc[0].get_text("dict")["blocks"][0]["lines"][0]["dir"][1], 0)
                        else:
                            image, = doc[0].get_images()
                            pix = pymupdf.Pixmap(doc, image[0])
                            actual = QtGui.QImage(pix.samples, pix.width, pix.height, pix.stride,
                                                  QtGui.QImage.Format.Format_RGB888)
                            self.assertEqual(actual.convertToFormat(expected.format()), expected)
                self.assertEqual(viewer._original.toImage(), original)

    def test_source_page_save_keeps_mapping_and_password_while_dialog_is_open(self) -> None:
        source = self.folder / "locked.pdf"
        output = self.folder / "extracted.pdf"
        with Pdf.open_document(self.source, interactive=False) as (document, _):
            document.save(source, encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="reader")
        viewer = PageViewer()
        self.addCleanup(viewer.close)
        pixmap = QtGui.QPixmap(100, 100)
        pixmap.fill(QtCore.Qt.GlobalColor.white)
        viewer.set_pdf_page(pixmap, source, 1, TOOLS / "pdf-bookmark-editor.py", "reader", source_number=3)
        viewer.show()

        def choose_destination(*args: object, **kwargs: object) -> tuple[str, str]:
            viewer.clear()
            return str(output), ""

        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", side_effect=choose_destination), \
                patch("personal_pdf_tools.common.page_menu.show_pdf_output") as complete:
            select_preview_action(viewer, "Save this page as PDF (source)")
            complete.assert_called_once()
        self.assertIsNone(viewer._pdf_page)
        with Pdf.open_document(output, interactive=False) as (document, _):
            self.assertEqual(document[0].get_text().strip(), "Page 3")

    def test_single_page_replaces_open_book_only_after_full_document_warning(self) -> None:
        window = SplitWindow(TOOLS / "pdf-page-splitter.py")
        self.addCleanup(self.close_window, window)
        window.show()
        window.open_path(self.source)
        wait_for(lambda: self.idle(window) and window.viewer._pdf_page is not None)
        window.go_page(2)
        wait_for(lambda: self.idle(window) and window.viewer._pdf_page is not None and window.viewer._pdf_page.number == 2)
        warnings: list[tuple[str, str]] = []

        def confirm(box: QtWidgets.QMessageBox) -> QtWidgets.QAbstractButton:
            warnings.append((box.informativeText(), box.defaultButton().text()))
            return next(button for button in box.buttons() if button.text() == "Overwrite source PDF")

        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(self.source), "")), \
                patch.object(QtWidgets.QMessageBox, "exec", return_value=0), \
                patch.object(QtWidgets.QMessageBox, "clickedButton", new=confirm), \
                patch("personal_pdf_tools.common.page_menu.show_pdf_output"):
            select_preview_action(window.viewer, "Save this page as PDF (source)")
        wait_for(lambda: self.idle(window) and window.page_count == 1)
        self.assertIn("entire document with one page", warnings[0][0])
        self.assertEqual(warnings[0][1], "Rename")
        with Pdf.open_document(self.source, interactive=False) as (doc, _):
            self.assertEqual(doc[0].get_text().strip(), "Page 2")

    def test_cancel_during_save_never_publishes_stage(self) -> None:
        cancel = self.folder / "stop"
        control = TaskControl(cancel)
        save = Pdf.save_new

        def finish_then_cancel(*args: object, **kwargs: object) -> None:
            save(*args, **kwargs)
            cancel.touch()

        for overwrite in (False, True):
            with self.subTest(overwrite=overwrite):
                cancel.unlink(missing_ok=True)
                output = self.folder / f"cancelled-{overwrite}.pdf"
                if overwrite:
                    output.write_bytes(b"keep")
                with Pdf.open_document(self.source, interactive=False) as (document, _):
                    with patch.object(Pdf, "save_new", side_effect=finish_then_cancel), self.assertRaises(Cancelled):
                        control.save(document, output, self.source, overwrite=overwrite)
                self.assertEqual(output.read_bytes() if output.exists() else None, b"keep" if overwrite else None)
                self.assertEqual(list(self.folder.glob(".pdf-tools-*")), [])

    def test_cancelled_source_replacement_preserves_original_after_staging(self) -> None:
        from personal_pdf_tools.common.worker_io import Message, run_output
        marker = self.folder / "stop"
        original = self.source.read_bytes()

        def finish(request: Message) -> Message:
            Path(str(request["output"])).write_bytes(b"replacement")
            marker.touch()
            return {"kind": "exported", "path": request["output"]}

        with self.assertRaises(Cancelled):
            run_output({"path": str(self.source), "output": str(self.source), "overwrite": "replace-open-source",
                        "cancel": str(marker)}, finish)
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(list(self.folder.glob(".pdf-replace-*")), [])

    def test_font_scan_can_stop_and_restart(self) -> None:
        runner = JobRunner(TOOLS / "pdf-font-replacer.py")
        results: list[dict] = []
        runner.completed.connect(results.append)
        try:
            runner.start({"operation": "scan", "path": str(self.source), "pages": "all"})
            runner.toggle_pause()
            wait_for(lambda: runner.paused)
            runner.stop()
            wait_for(lambda: not runner.busy)
            self.assertEqual(results[-1]["kind"], "cancelled")
            runner.start({"operation": "scan", "path": str(self.source), "pages": "all"})
            wait_for(lambda: not runner.busy)
            self.assertEqual(results[-1]["names"], ["Helvetica"])
        finally:
            runner.stop()
            wait_for(lambda: not runner.busy)
            runner.shutdown()

    def test_invalid_request_does_not_allocate_controls(self) -> None:
        runner = JobRunner(TOOLS / "pdf-page-splitter.py")
        with self.assertRaises(ValueError):
            runner.start({"operation": "export", "invalid": float("nan")})
        self.assertFalse(runner.busy)
        self.assertIsNone(runner.pause_marker)
        self.assertIsNone(runner._controls)

    def test_cancelled_catalog_does_not_cache_partial_results(self) -> None:
        cancel = self.folder / "stop"
        paths = [self.folder / "one.ttf", self.folder / "two.ttf"]

        def stop_after_file(message: dict) -> None:
            if message.get("done") == 1:
                cancel.touch()

        worker = FontWorker(stop_after_file)
        try:
            with patch.object(Font, "system_font_paths", return_value=paths), \
                    patch.object(Font, "read_catalog", return_value=[]) as read:
                with self.assertRaises(Cancelled):
                    worker.run({"operation": "catalog", "cancel": str(cancel)})
                self.assertIsNone(worker.catalog)
                self.assertEqual(read.call_count, 1)
                cancel.unlink()
                worker.progress = None
                reply = worker.run({"operation": "catalog"})
                self.assertEqual(reply["kind"], "fonts")
                self.assertEqual(read.call_count, 3)
        finally:
            worker.close()


if __name__ == "__main__":
    unittest.main()
