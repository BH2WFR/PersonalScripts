"""Batch input, OCR subprocess and language availability checks."""

import json
import pymupdf
import socket
import tempfile
import subprocess
import sys
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

from test_pdf_ocr_gui import QtCore, QtGui, QtWidgets, ROOT, wait_for
from utils.qt_styles import button_stylesheet, theme_text_color
from personal_pdf_tools.ocr.image_app import ImageWindow
from personal_pdf_tools.ocr.model import Settings
from personal_pdf_tools.ocr.panel import SettingsPanel


class ImageOcrTests(unittest.TestCase):
    def test_cold_start_uses_only_pyside(self) -> None:
        # The other GUI tests preload PySide6 and cannot reproduce binding-order failures.
        script = """
from pathlib import Path
import sys
sys.path.insert(0, str(Path.cwd().parents[1]))
from _pdf_tools import load_pdf_module
app = load_pdf_module("ocr.image_app")
from PySide6 import QtCore, QtWidgets
application = QtWidgets.QApplication([])
assert not any(name.startswith("PyQt6.") for name in sys.modules)
"""
        subprocess.run([sys.executable, "-c", script], cwd=ROOT / "tools/document-processing",
                       check=True, timeout=30)

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self) -> None:
        self.alert = self.enterContext(patch.object(QtWidgets.QApplication, "alert"))
        self.notice = self.enterContext(patch.object(QtWidgets.QMessageBox, "information"))
        self.warning = self.enterContext(patch.object(QtWidgets.QMessageBox, "warning"))

    def test_missing_language_fallback_and_refresh(self) -> None:
        with patch("personal_pdf_tools.ocr.panel.inventory", return_value=[]) as inventory:
            panel = SettingsPanel(Settings(languages=("korean",)))
            korean = panel.language_list.item(3)
            self.assertFalse(korean.flags() & QtCore.Qt.ItemFlag.ItemIsEnabled)
            self.assertIn("separately", korean.text())
            self.assertEqual(panel.selected_languages(), ("chinese", "english"))
            inventory.return_value = [{"key": "korean", "size": 100}]
            panel.refresh_languages()
            self.assertTrue(korean.flags() & QtCore.Qt.ItemFlag.ItemIsEnabled)
            self.assertEqual(korean.text(), "Korean")
            panel.deleteLater()

    def test_drop_clipboard_and_batch_text(self) -> None:
        with tempfile.TemporaryDirectory() as directory, patch("personal_pdf_tools.ocr.image_app.read_preferences", return_value={}):
            window = ImageWindow(ROOT / "tools/document-processing/image-to-text-and-formula.py")
            try:
                with pymupdf.open() as fixture:
                    page = fixture.new_page(width=480, height=100)
                    page.insert_text((20, 65), "Sample image", fontsize=32)
                    image = QtGui.QImage.fromData(page.get_pixmap().tobytes("png"))
                files = [Path(directory) / f"sample-{i}.png" for i in (1, 2)]
                for path in files:
                    self.assertTrue(image.save(str(path)))
                mime = QtCore.QMimeData()
                mime.setUrls([QtCore.QUrl.fromLocalFile(str(path)) for path in files])
                event = QtGui.QDropEvent(QtCore.QPointF(), QtCore.Qt.DropAction.CopyAction, mime,
                    QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier)
                self.assertTrue(window.drop_filter.eventFilter(window.list.viewport(), event))
                QtWidgets.QApplication.clipboard().setText(f'"{files[0]}"')
                with patch.object(window, "add_file", wraps=window.add_file) as add_file:
                    window._paste()
                    add_file.assert_called_once_with(files[0])
                with patch.object(QtWidgets.QApplication, "clipboard") as clipboard:
                    clipboard.return_value.image.return_value = image
                    window._paste()
                self.assertEqual(len(window.rows), 3)
                self.assertIs(window.tabs.currentWidget(), window.viewer)
                self.assertEqual(window.list.topLevelItem(0).text(1), "480 × 100")
                self.assertTrue(window.list.topLevelItem(0).text(2))
                window.tabs.setCurrentWidget(window.viewer)
                window.select_all.trigger()
                window.recognize_selected.trigger()
                wait_for(lambda: not window.runner.busy, timeout=60)
                self.assertEqual(len(window.results), 3, window.status.text())
                self.alert.assert_called_once_with(window)
                self.notice.assert_called_once_with(window, "Recognition complete",
                    "Total: 3\nSucceeded: 3\nNo text found: 0\nSkipped (already completed): 0\nFailed: 0")
                toolbar = window.image_toolbar
                for button in (toolbar.widgetForAction(window.recognize_selected), window.copy):
                    self.assertEqual(button.styleSheet(), button_stylesheet("blue", button))
                for button in (toolbar.widgetForAction(window.rerecognize_selected), window.copy_all):
                    self.assertTrue(button.isEnabled())
                    self.assertEqual(button.styleSheet(), "")
                for item in window.rows.values():
                    self.assertTrue(item.font(3).bold())
                    self.assertEqual(item.foreground(3).color(), theme_text_color("green"))
                self.assertIs(window.tabs.currentWidget(), window.text)
                self.assertEqual(window.text.toPlainText(), window.results[window._current_key()])
                self.assertEqual(window._all_text().lower().count("sample"), 3, window.results)
                with patch("personal_pdf_tools.ocr.image_app.choose_save_file", return_value=str(Path(directory) / "out.txt")):
                    window._save()
                self.assertEqual((Path(directory) / "out.txt").read_text(encoding="utf-8"), window._all_text())
                window.list.clearSelection()
                window.rows[window._current_key()].setSelected(True)
                window.rerecognize_selected.trigger()
                wait_for(lambda: not window.runner.busy)
                self.assertEqual(window.queue, [window._current_key()])
                self.assertEqual(len(window.results), 3)
                self.assertEqual(self.alert.call_count, 2)
                self.assertIn("Total: 1\nSucceeded: 1", self.notice.call_args.args[2])
                self.assertEqual(window.text.toPlainText().lower().count("sample"), 1)
            finally:
                wait_for(lambda: not window.runner.busy)
                window.close()
                window.deleteLater()

    def test_selection_actions_skip_completed_and_retry_failed_images(self) -> None:
        from PySide6 import QtTest

        with tempfile.TemporaryDirectory() as folder, patch("utils.config.ConfigStore.directory", return_value=Path(folder)):
            window = ImageWindow(ROOT / "tools/document-processing/image-to-text-and-formula.py")
            self.addCleanup(window.close)
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating)
            window.show()
            self.assertFalse(window.select_all.isEnabled())
            toolbar = window.image_toolbar
            self.assertEqual([a.text() if not a.isSeparator() else "|" for a in toolbar.actions()], [
                "Add images...", "Paste image", "Remove selected", "Select all", "|",
                "Recognize selected", "Re-recognize selected"])
            image = QtGui.QImage(16, 16, QtGui.QImage.Format.Format_RGB32)
            image.fill(QtCore.Qt.GlobalColor.white)
            for i in range(6):
                path = Path(folder) / f"{i}.png"
                self.assertTrue(image.save(str(path)))
                window.add_file(path)
            keys = list(window.rows)
            window.tabs.setCurrentWidget(window.text)
            self.app.processEvents()
            window.list.clearSelection()
            for action in (window.remove_selected, window.recognize_selected, window.rerecognize_selected):
                self.assertFalse(action.isEnabled())
            self.assertTrue(window.select_all.isEnabled())

            def center(i: int) -> QtCore.QPoint:
                return window.list.visualItemRect(window.rows[keys[i]]).center()

            modifiers = QtCore.Qt.KeyboardModifier
            for i, modifier in ((4, modifiers.NoModifier), (5, modifiers.ShiftModifier),
                                (2, modifiers.ControlModifier), (0, modifiers.ControlModifier)):
                QtTest.QTest.mouseClick(window.list.viewport(), QtCore.Qt.MouseButton.LeftButton, modifier, center(i))
            selected = [keys[i] for i in (0, 2, 4, 5)]
            self.assertEqual(window._selection()[1], selected)
            for i, result in ((0, {"text": "keep"}), (1, {"text": "outside"}),
                              (2, {"error": "failed"}), (5, {"text": ""})):
                window._progress({"image": keys[i], "done": i + 1, "total": 6, **result})

            with patch.object(window.runner, "start", return_value=True) as start:
                window.recognize_selected.trigger()
                self.assertEqual(start.call_args.args[0]["images"], [keys[2], keys[4]])
                self.assertEqual(window.results, {keys[0]: "keep", keys[1]: "outside", keys[5]: ""})
                for done, i in enumerate((2, 4), 1):
                    window._progress({"image": keys[i], "text": str(i), "done": done, "total": 2})
                self.alert.assert_not_called()
                window.list.clearSelection()
                window._completed({"kind": "images-complete", "total": 2, "failed": 0})
                self.alert.assert_called_once_with(window)
                self.notice.assert_called_once_with(window, "Recognition complete",
                    "Total: 4\nSucceeded: 2\nNo text found: 0\nSkipped (already completed): 2\nFailed: 0")
                self.assertEqual(window._all_text(), "keep\n\noutside\n\n2\n\n4")
                for key in selected:
                    window.rows[key].setSelected(True)
                window.recognize_selected.trigger()
                start.assert_called_once()
                self.assertIn("complete", window.status.text())
                self.assertEqual(self.alert.call_count, 2)
                self.assertEqual(self.notice.call_count, 2)
                self.assertIn("Total: 4\nSucceeded: 0\nNo text found: 0\nSkipped (already completed): 4\nFailed: 0",
                              self.notice.call_args.args[2])
                window.rerecognize_selected.trigger()
                self.assertEqual(start.call_args.args[0]["images"], selected)
                self.assertEqual(window.results, {keys[1]: "outside"})
                window._completed({"kind": "cancelled", "message": "Stopped."})
                self.assertEqual(self.alert.call_count, 2)
                self.assertEqual(self.notice.call_count, 2)
                self.warning.assert_not_called()

            menu_actions: list[QtGui.QAction] = []

            def inspect_menu() -> None:
                menu = QtWidgets.QApplication.activePopupWidget()
                if isinstance(menu, QtWidgets.QMenu):
                    menu_actions.extend(menu.actions())
                    menu.close()

            QtCore.QTimer.singleShot(0, inspect_menu)
            window._list_menu(center(4))
            self.assertEqual(window._selection()[1], selected)
            self.assertIn(window.recognize_selected, menu_actions)
            self.assertIn(window.rerecognize_selected, menu_actions)
            next(action for action in menu_actions if action.text() == "Select all").trigger()
            self.assertEqual(window._selection()[1], keys)
            window.rows[keys[1]].setSelected(False)
            window.rows[keys[3]].setSelected(False)
            window.remove_selected.trigger()
            self.assertEqual(list(window.rows), [keys[1], keys[3]])
            self.assertEqual(window.list.topLevelItemCount(), 2)
            self.assertEqual(window._all_text(), "outside")
            window.select_all.trigger()
            window.remove_selected.trigger()
            self.assertFalse(window.rows)
            self.assertFalse(window.select_all.isEnabled())

    def test_formula_request_and_empty_result(self) -> None:
        from test_pdf_bookmarks_gui import BookmarksTests, wait_for as wait_for_api
        server = BookmarksTests()
        self.addCleanup(server.doCleanups)
        endpoint, requests = server.api_server(replies=[r"Vector: $$\textcolor{red}{\mathbf{x}}$$",
                                                       r"\frac{a}{b}", "[NO_TEXT]", '["first image","second image"]'])
        with tempfile.TemporaryDirectory() as folder, patch("utils.config.ConfigStore.directory", return_value=Path(folder)):
            window = ImageWindow(ROOT / "tools/document-processing/image-to-text-and-formula.py")
            try:
                path = Path(folder) / "equation.png"
                image = QtGui.QImage(100, 100, QtGui.QImage.Format.Format_RGB32)
                image.fill(QtGui.QColor("white"))
                image.save(str(path))
                window.add_file(path)
                window.mode.setCurrentIndex(2)
                panel = window.vision_options
                self.assertIs(window.api_tabs.currentWidget(), panel)
                self.assertIs(panel.currentWidget(), panel.formula_page)
                window.api_tabs.setCurrentWidget(window.api_form)
                window.api_url.setEditText(endpoint)
                window.api_model.setEditText("vision-test")
                window.api_tabs.setCurrentWidget(panel)
                formula = panel.formula_page
                formula.content.setCurrentIndex(formula.content.findData("mixed"))
                formula.delimiter.setCurrentIndex(formula.delimiter.findData("brackets"))
                formula.custom.setPlainText("保留公式编号\nKeep equation tags.")
                with patch.object(QtWidgets.QMessageBox, "information") as notice:
                    window.recognize_selected.trigger()
                    wait_for_api(lambda: not window._running and not window.runner.busy, timeout=45)
                    self.assertEqual(window.text.toPlainText(), "Vector: " + "\\\u005b\n" + r"\textcolor{red}{\mathbf{x}}" + "\n\\]")
                    self.assertTrue(requests[0]["messages"][-1]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,"))
                    prompt = requests[0]["messages"][-1]["content"][0]["text"]
                    self.assertIn("all surrounding prose", prompt)
                    self.assertIn("保留公式编号\nKeep equation tags.", prompt)
                    self.assertIn(r"\[ and \]", prompt)
                    self.assertIs(window.tabs.currentWidget(), window.text)
                    formula.content.setCurrentIndex(formula.content.findData("formula"))
                    formula.features["Colors"].setChecked(False)
                    window.rerecognize_selected.trigger()
                    wait_for_api(lambda: not window._running and not window.runner.busy)
                    self.assertEqual(window.text.toPlainText(), "\\[\n" + r"\frac{a}{b}" + "\n\\]")
                    prompt = requests[1]["messages"][-1]["content"][0]["text"]
                    self.assertIn("only the equations", prompt)
                    self.assertIn("Omit colors", prompt)
                    self.assertEqual(requests[1]["messages"][-2]["role"], "assistant")
                    window.rerecognize_selected.trigger()
                    wait_for_api(lambda: not window._running and not window.runner.busy)
                    self.assertEqual(notice.call_count, 3)
                    self.assertIn("Total: 1\nSucceeded: 0\nNo text found: 1", notice.call_args.args[2])
                    self.assertIn("equation.png", notice.call_args.args[2])
                    self.assertEqual(window.text.toPlainText(), "")
                    second = Path(folder) / "another.png"
                    image.save(str(second))
                    window.add_file(second)
                    window.mode.setCurrentIndex(1)
                    self.assertIs(panel.currentWidget(), panel.text_page)
                    text_page = panel.text_page
                    text_page.layout_choice.setCurrentIndex(text_page.layout_choice.findData("columns"))
                    text_page.keep_lines.setChecked(False)
                    text_page.custom.setPlainText("Preserve footnote numbers.")
                    window.select_all.trigger()
                    window.rerecognize_selected.trigger()
                    self.assertFalse(panel.isEnabled())
                    wait_for_api(lambda: not window._running and not window.runner.busy)
                    self.assertEqual(window.text.toPlainText(), "second image")
                    self.assertEqual(window._all_text(), "first image\n\nsecond image")
                    window.list.setCurrentItem(window.rows[str(path)])
                    self.assertEqual(window.text.toPlainText(), "first image")
                    window.show()
                    log = window.api_log
                    window.tabs.setCurrentWidget(log)
                    self.assertIn("another.png", log.request_name.text())
                    self.assertIn("base64 characters", log.body.toPlainText())
                    self.assertIn("POST " + endpoint, log.status.text())
                    with patch.object(QtWidgets.QApplication, "clipboard") as clipboard:
                        log.copy.click()
                        raw = clipboard.return_value.setText.call_args.args[0]
                        self.assertEqual(json.loads(raw), requests[-1])
                    log.direction.setCurrentIndex(1)
                    self.assertIn("HTTP 200", log.status.text())
                    response = json.loads(log.body.toPlainText())
                    self.assertEqual(json.loads(response["choices"][0]["message"]["content"]), ["first image","second image"])
                    self.assertEqual(response["usage"]["prompt_tokens"], 321)
                    fresh = Path(folder) / "unrecognized.png"
                    self.assertTrue(image.scaled(75, 25).save(str(fresh)))
                    window.add_file(fresh)
                    self.assertEqual(window.viewer.sceneRect().width(), 75)
                    window.tabs.setCurrentWidget(log)
                    self.assertEqual(log.request_name.text(), "")
                    self.assertEqual(log.body.toPlainText(), "")
                    self.assertEqual(log.status.text(), "")
                    self.assertFalse(log.copy.isEnabled())
                    self.assertEqual(window.text.toPlainText(), "")
                    window.list.setCurrentItem(window.rows[str(second)])
                    self.assertEqual(window.text.toPlainText(), "second image")
                    self.assertEqual(json.loads(log.body.toPlainText()), response)
                    self.assertEqual(len(requests[-1]["messages"]), 2)
                    prompt = requests[-1]["messages"][-1]["content"][0]["text"]
                    self.assertIn("each column", prompt)
                    self.assertIn("Join lines", prompt)
                    self.assertIn("Preserve footnote numbers.", prompt)
                    self.assertNotIn("Keep equation tags.", prompt)
                    window.mode.setCurrentIndex(2)
                    self.assertEqual(formula.custom.toPlainText(), "保留公式编号\nKeep equation tags.")
                    saved = panel.to_data()
                    rejected, other_requests = server.api_server(status=401)
                    window.api_url.setEditText(rejected)
                    window.api_model.setEditText("vision-test")
                    window.api_key.setText("test-key")
                    log.direction.setCurrentIndex(log.direction.findData("request"))
                    window.tabs.setCurrentWidget(window.viewer)
                    window.rerecognize_selected.trigger()
                    wait_for_api(lambda: not window._running and not window.runner.busy)
                    self.assertIs(window.tabs.currentWidget(), log)
                    self.assertEqual(log.direction.currentData(), "response")
                    self.assertIs(window.focusWidget(), log.body)
                    self.assertEqual(log.request_name.text(), "another.png")
                    self.assertIn("HTTP 401", log.status.text())
                    self.assertTrue(window.rows[str(second)].font(3).bold())
                    self.assertEqual(window.rows[str(second)].foreground(3).color(), theme_text_color("red"))
                    self.assertIn("[redacted]", log.body.toPlainText())
                    self.assertNotIn("test-key", log.body.toPlainText())
                    self.assertEqual(len(other_requests[0]["messages"]), 2)
                    window.list.setCurrentItem(window.rows[str(path)])
                    self.assertEqual(window.text.toPlainText(), "first image")
                    self.assertEqual(json.loads(log.body.toPlainText()), response)
                    with socket.socket() as unavailable:
                        unavailable.bind(("127.0.0.1", 0))
                        port = unavailable.getsockname()[1]
                        window.api_url.setEditText(f"http://127.0.0.1:{port}/v1")
                        window.api_model.setEditText("vision-test")
                        window.tabs.setCurrentWidget(window.text)
                        window.test_button.click()
                        wait_for_api(lambda: not window._testing)
                        self.assertIs(window.tabs.currentWidget(), log)
                        self.assertEqual(log.request_name.text(), "Vision API test")
                        self.assertEqual(log.direction.currentData(), "response")
                        self.assertIn("No HTTP response captured.", log.status.text())
                        self.assertIn("Transport failed", log.status.text())
                        self.assertFalse(log.copy.isEnabled())
                    self.assertEqual(notice.call_count, 4)
                    self.assertEqual(self.alert.call_count, 5)
                    self.warning.assert_called_once()
                    self.assertIn("Total: 1\nSucceeded: 0\nNo text found: 0\nSkipped (already completed): 0\nFailed: 1",
                                  self.warning.call_args.args[2])
            finally:
                window.close()
                window.deleteLater()
            reopened = ImageWindow(ROOT / "tools/document-processing/image-to-text-and-formula.py")
            try:
                self.assertEqual(reopened.vision_options.to_data(), saved)
            finally:
                reopened.close()
                reopened.deleteLater()

    def test_context_cap_reset_and_document_export(self) -> None:
        from test_pdf_bookmarks_gui import BookmarksTests, wait_for as wait_for_api
        from utils import Llm
        server = BookmarksTests()
        self.addCleanup(server.doCleanups)
        fragments = [f"Page {n} with $x$." for n in range(7)]
        endpoint, requests = server.api_server(replies=[
            json.dumps(fragments[:5]), json.dumps(fragments[5:]), "single", "again", "fresh", "independent",
            "markdown", "fragment", json.dumps(fragments), "next", "invalid batch", json.dumps(fragments[5:])])
        with tempfile.TemporaryDirectory() as folder, patch("utils.config.ConfigStore.directory", return_value=Path(folder)):
            window = ImageWindow(ROOT / "tools/document-processing/image-to-text-and-formula.py")
            try:
                page = window.vision_options.formula_page
                window.mode.setCurrentIndex(2)
                page.output.setCurrentIndex(page.output.findData("document"))
                window.api_url.setEditText(endpoint)
                window.api_model.setEditText("vision-test")
                for n in range(7):
                    img = QtGui.QImage(16, 16, QtGui.QImage.Format.Format_RGB32)
                    img.fill(QtGui.QColor(30*n, 0, 0))
                    path = Path(folder) / f"{n}.png"
                    img.save(str(path))
                    window.add_file(path)
                def finish() -> None:
                    wait_for_api(lambda: not window._running and not window.runner.busy, timeout=45)
                window.select_all.trigger()
                window.recognize_selected.trigger()
                finish()
                if window.rendered is not None:
                    self.assertFalse(window.tabs.isTabVisible(window.tabs.indexOf(window.rendered)))
                self.assertEqual(len(requests), 2)
                self.alert.assert_called_once_with(window)
                self.notice.assert_called_once_with(window, "Recognition complete",
                    "Total: 7\nSucceeded: 7\nNo text found: 0\nSkipped (already completed): 0\nFailed: 0")
                a, b = (req["messages"] for req in requests)
                self.assertEqual([Llm.image_count(m) for m in (a, b)], [5, 5])
                self.assertEqual(b[1]["content"][-3:], a[1]["content"][-3:])
                self.assertEqual(b[-2]["content"], json.dumps(fragments[:5]))
                self.assertEqual(Llm.image_count(b[-1:]), 2)
                self.assertIn("isolated single Latin or Greek letter", b[-1]["content"][0]["text"])
                self.assertEqual(window.text.toPlainText().count(r"\(x\)"), 1)
                source = window._all_text()
                self.assertEqual(source.count(r"\documentclass"), 1)
                self.assertEqual(source.count(r"\end{document}"), 1)
                self.assertEqual(source.count(r"\(x\)"), 7)
                self.assertEqual(list(window.results.values()), [s.replace("$x$", r"\(x\)") for s in fragments])
                out = Path(folder) / "book.tex"
                with patch("personal_pdf_tools.ocr.image_app.choose_save_file", return_value=str(out)) as chooser:
                    window._save()
                    self.assertEqual(chooser.call_args.args[2].suffix, ".tex")
                self.assertEqual(out.read_text(encoding="utf-8"), source)
                window.list.clearSelection()
                window.rows[window._current_key()].setSelected(True)
                window.rerecognize_selected.trigger()
                finish()
                self.assertEqual(len(requests[-1]["messages"]), 6)
                self.assertEqual(Llm.image_count(requests[-1]["messages"]), 5)
                page.clear.click()
                window.rerecognize_selected.trigger()
                finish()
                self.assertEqual(len(requests[-1]["messages"]), 2)
                page.reset_each.setChecked(True)
                for _ in range(2):
                    window.rerecognize_selected.trigger()
                    finish()
                    self.assertEqual(len(requests[-1]["messages"]), 2)
                self.assertFalse(page.clear.isEnabled())
                for format_name in ("markdown", "fragment"):
                    page.output.setCurrentIndex(page.output.findData(format_name))
                    window.rerecognize_selected.trigger()
                    finish()
                    if window.rendered is not None:
                        self.assertTrue(window.tabs.isTabVisible(window.tabs.indexOf(window.rendered)))
                    self.assertNotIn(r"\documentclass", window.text.toPlainText())
                page.reset_each.setChecked(False)
                window.context_images.setValue(0)
                before = len(requests)
                window.select_all.trigger()
                window.rerecognize_selected.trigger()
                finish()
                self.assertEqual(len(requests), before + 1)
                unlimited = requests[-1]["messages"]
                self.assertEqual(Llm.image_count(unlimited), len(fragments))
                window.list.clearSelection()
                window.rows[window._current_key()].setSelected(True)
                window.rerecognize_selected.trigger()
                finish()
                self.assertEqual(len(requests), before + 2)
                next_turn = requests[-1]["messages"]
                self.assertEqual(next_turn[:-2], unlimited)
                self.assertEqual(next_turn[-2]["content"], json.dumps(fragments))
                self.assertEqual(Llm.image_count(next_turn), len(fragments) + 1)
                window.context_images.setValue(5)
                window.select_all.trigger()
                window.rerecognize_selected.trigger()
                finish()
                self.assertIs(window.tabs.currentWidget(), window.api_log)
                self.assertEqual(len(window.list.selectedItems()), 7)
                self.assertEqual(window._current_key(), str(Path(folder) / "0.png"))
                self.assertIn("0.png", window.api_log.request_name.text())
                self.assertEqual(window.api_log.direction.currentData(), "response")
                self.assertEqual(len(window.results), 2)
                self.warning.assert_called_once()
                self.assertIn("Total: 7\nSucceeded: 2\nNo text found: 0\nSkipped (already completed): 0\nFailed: 5",
                              self.warning.call_args.args[2])
                window.list.setCurrentItem(window.rows[str(Path(folder) / "6.png")])
                self.assertEqual(window.api_log.request_name.text(), "5.png, 6.png")
                self.assertIn("Page 6", window.text.toPlainText())
            finally:
                window.close()
                window.deleteLater()

    def test_document_formatting_and_batch_alignment(self) -> None:
        from personal_pdf_tools.ocr.vision import VisionTask, batch_results, transcription
        task = VisionTask("markdown", features=("Tables",), inline_parens=True, multiline="group", numbers=False)
        prompt = task.prompt(1)
        for instruction in ("Preserve tables", "Omit bold prose", "Preserve mathematical bold", "Omit displayed equation numbers",
                            "one display block with aligned rows", r"其中 \(x\) 为半径"):
            self.assertIn(instruction, prompt)
        fence = chr(96) * 3
        code = f"{fence}\n$x$ example\n{fence}"
        self.assertEqual(transcription(code, task), code)
        self.assertEqual(transcription("变量 $x$。\n" + code, task), "变量 " + r"\(x\)。" + "\n" + code)
        for bad in ('["only one"]', '["one", {}]', 'unstructured text'):
            with self.assertRaises(ValueError):
                batch_results(bad, 2, task)

    def test_offline_formula_controls(self) -> None:
        from personal_pdf_tools.ocr import local_formula
        from personal_pdf_tools.ocr.worker import Worker
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("utils.config.ConfigStore.directory", return_value=Path(folder) / "config"),
            patch.object(local_formula.models, "cache_directory", return_value=Path(folder) / "ocr-models"),
        ):
            window = ImageWindow(ROOT / "tools/document-processing/image-to-text-and-formula.py")
            self.addCleanup(window.close)
            image = QtGui.QImage(10, 10, QtGui.QImage.Format.Format_RGB32)
            image.fill(QtGui.QColor("white"))
            path = Path(folder) / "blank.png"
            image.save(str(path))
            window.add_file(path)
            with patch.object(local_formula, "runtime_hint", return_value="Install paddlepaddle"), \
                    patch.object(QtWidgets.QMessageBox, "warning") as warning:
                window.mode.setCurrentIndex(3)
                warning.assert_called_once()
                self.assertTrue(window.formula_install.isEnabled())
                self.assertFalse(window.recognize_selected.isEnabled())
            worker = Worker()
            self.addCleanup(worker.close)

            def submit(request: dict) -> bool:
                window._completed(worker.run(request))
                return True

            def download(asset, _control) -> None:
                target = local_formula.models.model_path(asset)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"x")

            with patch.object(local_formula, "runtime_hint", return_value=""), \
                    patch.object(local_formula, "FILES", {"config.json": (1, "0" * 64)}), \
                    patch.object(local_formula.models, "download", side_effect=download), \
                    patch.object(window.runner, "start", side_effect=submit), \
                    patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.StandardButton.Yes):
                window.mode.setCurrentIndex(0)
                window.mode.setCurrentIndex(3)
                self.assertFalse(window.rerecognize_selected.isEnabled())
                window.formula_install.click()
                self.assertTrue(window.rerecognize_selected.isEnabled())
                self.assertTrue(window.recognize_selected.isEnabled())
                window.formula_remove.click()
                self.assertFalse(window.rerecognize_selected.isEnabled())
                self.assertFalse(window.recognize_selected.isEnabled())
                window.mode.setCurrentIndex(0)
                self.assertTrue(window.rerecognize_selected.isEnabled())

    def test_markdown_and_math_preview(self) -> None:
        from personal_pdf_tools.ocr.formula_preview import markdown_html
        source = "# Formula\n\n" + r"**Vector**: \[\textcolor{red}{\mathbf{x}}\] plus $$a_b$$." + "\n\n"
        source += "$$\na^2\n$$\n\n" + chr(96) + "$code$" + chr(96) + " <script>"
        html = markdown_html(source)
        for expected in ("<h1>Formula</h1>", "<strong>Vector</strong>", r"\[\textcolor{red}{\mathbf{x}}\]",
                         r"\[a_b\]", r"\[a^2\]", "<code>$code$</code>", "&lt;script&gt;"):
            self.assertIn(expected, html)

    def test_numbered_aligned_ocr_preview(self) -> None:
        from personal_pdf_tools.ocr.formula_preview import FormulaPreview, preview_resources
        assets, hint = preview_resources()
        if assets is None:
            self.skipTest(hint)
        preview = FormulaPreview(assets)
        self.addCleanup(preview.close)
        preview.show()
        source = r"""In the active branch, $\sigma < a\sigma_{\text{int}}$, the update is

$$
\begin{aligned}
\widetilde{X}_0 &= \frac{X_t-\sqrt{1-\bar{a}_t}\,\tilde{\epsilon}_t}{\sqrt{\bar{a}_t}},\\
\lambda &= \frac{\sigma\sqrt{1-\eta^2}}{\max(a\sigma_{int},\,10^{-12})}, \tag{6}\\
X_s &= a[(1-\lambda)\widetilde{X}_0+\lambda Y]+\sigma\eta\xi.
\end{aligned}
$$

Otherwise, the identity correction eliminates the model-dependent term, giving

$$
X_s = aY+\sqrt{\max[\sigma^2-(a\sigma_{int})^2,0]}\;\xi. \tag{7}
$$"""
        preview.display("")
        wait_for(lambda: preview.ready)
        assert preview.browser is not None
        page = preview.browser.page()

        def js(expression: str) -> str | int | bool:
            result = []
            page.runJavaScript(expression, 0, result.append)
            wait_for(lambda: bool(result))
            return result[0]

        js("""window.parseErrors = [];
            MathJax.Hub.Register.MessageHook('TeX Jax - parse error', msg => {parseErrors.push(msg[1])}); true""")
        for fragment in (False, True):
            preview.display(source, fragment=fragment)
            wait_for(lambda: js(f"Number(sheet.dataset.rendered) === {preview.revision}") is True)
            self.assertEqual(js("parseErrors.join(', ')"), "")
            self.assertEqual(js("document.querySelectorAll('#output svg').length"), 3)
            self.assertEqual(js(r"""
                (() => {
                    const formulas = MathJax.Hub.getAllJax('output').slice(1);
                    return formulas.map(jax => {
                        const table = jax.root.data[0].data[0];
                        return table.data.map(row => row.type === 'mlabeledtr'
                            ? row.data[0].toString().match(/\([0-9]+\)/)?.[0] : '-').join('|');
                    }).join(';');
                })()
            """), "-|(6)|-;(7)")
            self.assertEqual(preview.value, source)

    def test_formula_preview_preserves_native_window(self) -> None:
        if self.app.platformName() != "windows":
            self.skipTest("Requires the native Windows Qt platform")
        with tempfile.TemporaryDirectory() as folder, patch("utils.config.ConfigStore.directory", return_value=Path(folder)):
            window = ImageWindow(ROOT / "tools/document-processing/image-to-text-and-formula.py")
            self.addCleanup(window.close)
            preview = window.rendered
            if preview is None:
                self.skipTest("Requires local MathJax and Qt WebEngine")
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating)
            window.show()
            self.app.processEvents()
            handle = window.winId()
            surface = window.windowHandle()

            tab = window.tabs.indexOf(preview)
            self.assertFalse(window.tabs.isTabVisible(tab))
            window.mode.setCurrentIndex(2)
            options = window.vision_options.formula_page.output
            for output in ("markdown", "text", "fragment", "document", "markdown"):
                options.setCurrentIndex(options.findData(output))
                self.assertEqual(window.tabs.isTabVisible(tab), output in ("markdown", "fragment"))
            window.output_format = window.vision_options.active().task().output
            item = QtWidgets.QTreeWidgetItem(window.list)
            item.setData(0, QtCore.Qt.ItemDataRole.UserRole, "equation")
            window.rows["equation"] = item
            window.list.setCurrentItem(item)
            window._progress({"image": "equation", "done": 1, "total": 1, "text": "$$x^2$$"})
            window._completed({"kind": "images-complete", "total": 1, "failed": 0})
            self.assertIs(window.tabs.currentWidget(), window.text)
            def typeset() -> bool:
                if not preview.ready or preview.browser is None:
                    return False
                count = []
                preview.browser.page().runJavaScript("document.querySelectorAll('#output svg').length", 0, count.append)
                wait_for(lambda: bool(count))
                return count[0] == 1

            for _ in range(3):
                window.tabs.setCurrentWidget(preview)
                wait_for(typeset)
                self.assertEqual(window.winId(), handle)
                self.assertIs(window.windowHandle(), surface)
                window.tabs.setCurrentWidget(window.text)
                self.assertEqual(window.winId(), handle)

            options.setCurrentIndex(options.findData("fragment"))
            window.output_format = "fragment"
            fragment = r"Speed \(v\) follows. \[\frac{d}{t}\] **literal**"
            window._progress({"image": "equation", "done": 1, "total": 1, "text": fragment})
            window.tabs.setCurrentWidget(preview)

            def fragment_typeset() -> bool:
                assert preview.browser is not None
                result = []
                preview.browser.page().runJavaScript(
                    "document.querySelectorAll('#output svg').length === 2 && "
                    "document.querySelector('#output').textContent.includes('**literal**')", 0, result.append)
                wait_for(lambda: bool(result))
                return result[0] is True

            wait_for(fragment_typeset)
            self.assertEqual(window.text.toPlainText(), fragment)

            from PySide6 import QtTest
            assert preview.browser is not None
            page = preview.browser.page()

            def transform(action: str = "") -> list[float]:
                result = []
                page.runJavaScript(action + """
                    ;(() => {
                        const m = new DOMMatrix(getComputedStyle(document.querySelector('#sheet')).transform);
                        return JSON.stringify([m.a, m.e, m.f]);
                    })()
                """, 0, result.append)
                wait_for(lambda: bool(result))
                return json.loads(result[0])

            self.assertEqual(transform(), [1, 0, 0])
            zoom, x, y = transform("window.dispatchEvent(new WheelEvent('wheel', "
                                   "{deltaY:-100, clientX:100, clientY:50, cancelable:true}))")
            self.assertAlmostEqual(zoom, 1.2)
            self.assertAlmostEqual(x, -20)
            self.assertAlmostEqual(y, -10)
            target = preview.browser.focusProxy()
            assert target is not None
            button = QtCore.Qt.MouseButton.LeftButton
            QtTest.QTest.mousePress(target, button, pos=QtCore.QPoint(90, 50))
            QtTest.QTest.mouseMove(target, QtCore.QPoint(130, 80))
            QtTest.QTest.mouseRelease(target, button, pos=QtCore.QPoint(130, 80))
            wait_for(lambda: transform() == [zoom, x + 40, y + 30])
            window.tabs.setCurrentWidget(window.text)
            window.tabs.setCurrentWidget(preview)
            self.assertEqual(transform(), [zoom, x + 40, y + 30])
            def popup_labels(open_menu: Callable[[], object]) -> list[str]:
                labels: list[str] = []
                timer = QtCore.QTimer()

                def inspect() -> None:
                    popup = QtWidgets.QApplication.activePopupWidget()
                    if isinstance(popup, QtWidgets.QMenu):
                        labels.extend(action.text() for action in popup.actions())
                        popup.close()

                timer.timeout.connect(inspect)
                timer.start(15)
                try:
                    open_menu()
                    wait_for(lambda: bool(labels), timeout=4)
                finally:
                    timer.stop()
                return labels

            required = {"Reset view", "Fit to window", "Original size (100%)", "Copy image", "Save image..."}
            self.assertTrue(required.issubset(popup_labels(lambda: QtTest.QTest.mouseClick(
                target, QtCore.Qt.MouseButton.RightButton, pos=QtCore.QPoint(75, 40)))))
            menu = {action.text(): action for action in preview.browser.actions()}
            menu["Original size (100%)"].trigger()
            wait_for(lambda: transform()[0] == 1)
            menu["Fit to window"].trigger()
            wait_for(lambda: transform()[0] > 1)
            menu["Reset view"].trigger()
            wait_for(lambda: transform() == [1, 0, 0])

            preview.display(r"Valid \(x^2\), incomplete \(\frac{a}\), unknown \(\unknowncommand\).", fragment=True)

            def shows_formula_errors() -> bool:
                result = []
                page.runJavaScript("""
                    (() => {
                        const errors = Array.from(document.querySelectorAll('#output .noError'));
                        return errors.length === 2 &&
                            errors.every(node => getComputedStyle(node).color === 'rgb(176, 0, 32)') &&
                            errors[0].textContent.includes('frac') && errors[1].textContent.includes('unknowncommand') &&
                            document.querySelectorAll('#output svg').length === 1;
                    })()
                """, 0, result.append)
                wait_for(lambda: bool(result))
                return result[0] is True

            wait_for(shows_formula_errors)

            # The green tail is outside the viewport and must survive zoom and export.
            long_text = ("Line of text\n\n" * 65) + r"\[\textcolor{lime}{\blacksquare}\]"
            preview.display(long_text)
            def tail_typeset() -> bool:
                result = []
                page.runJavaScript(f"Number(sheet.dataset.rendered) === {preview.revision}", 0, result.append)
                wait_for(lambda: bool(result))
                return result[0] is True
            wait_for(tail_typeset)
            menu["Fit to window"].trigger()
            with patch.object(QtWidgets.QApplication, "clipboard") as clipboard:
                menu["Copy image"].trigger()
                wait_for(lambda: clipboard.return_value.setImage.called)
                rendered_image = clipboard.return_value.setImage.call_args.args[0]
            self.assertGreater(rendered_image.height(), preview.height())
            import numpy as np
            rgba = rendered_image.convertToFormat(QtGui.QImage.Format.Format_RGBA8888)
            pixels = np.frombuffer(rgba.bits(), dtype=np.uint8).reshape(rgba.height(), rgba.width(), 4)
            tail = pixels[preview.height():]
            self.assertTrue(((tail[:, :, 1] > 200) & (tail[:, :, 0] < 80) & (tail[:, :, 2] < 80)).any())
            formula_png = Path(folder) / "formula.png"
            with patch("personal_pdf_tools.ocr.image_app.choose_save_file", return_value=str(formula_png)):
                menu["Save image..."].trigger()
                wait_for(formula_png.exists)
            self.assertEqual(QtGui.QImage(str(formula_png)).size(), rendered_image.size())

            wide = QtGui.QImage(3000, 300, QtGui.QImage.Format.Format_RGB32)
            wide.fill(QtCore.Qt.GlobalColor.white)
            path = Path(folder) / "wide.png"
            self.assertTrue(wide.save(str(path)))
            window.add_file(path)
            view = window.viewer
            point = QtCore.QPoint(50, 40)
            event = QtGui.QContextMenuEvent(QtGui.QContextMenuEvent.Reason.Mouse,
                                            point, view.viewport().mapToGlobal(point))
            self.assertTrue(required.issubset(popup_labels(lambda: self.app.sendEvent(view.viewport(), event))))
            image_menu = {action.text(): action for action in view.actions()}
            with patch.object(QtWidgets.QApplication, "clipboard") as clipboard:
                image_menu["Copy image"].trigger()
                self.assertEqual(clipboard.return_value.setImage.call_args.args[0].size(), wide.size())
            source_png = Path(folder) / "copy.png"
            with patch("personal_pdf_tools.ocr.image_app.choose_save_file", return_value=str(source_png)):
                image_menu["Save image..."].trigger()
            self.assertEqual(QtGui.QImage(str(source_png)).size(), wide.size())
            pos = window.list.visualItemRect(window.rows[str(path)]).center()
            self.assertEqual(popup_labels(lambda: window.list.customContextMenuRequested.emit(pos)), [
                "Add images...", "Paste image", "", "Remove selected", "Select all", "Rename image...", "Copy image",
                "Save image...", "", "Recognize selected", "Re-recognize selected"])
            image_menu["Original size (100%)"].trigger()
            self.assertEqual(view.sceneRect().width(), wide.width())
            self.assertEqual(view.transform().m11(), 1)
            image_menu["Fit to window"].trigger()
            fit = view.transform().m11()
            self.assertLess(fit, 1)
            view.set_zoom(200)
            image_menu["Reset view"].trigger()
            self.assertAlmostEqual(view.transform().m11(), fit)
            with patch.object(QtWidgets.QInputDialog, "getText", return_value=("Renamed image", True)):
                window._rename_image()
            self.assertEqual(window.list.currentItem().text(0), "Renamed image")
            self.assertEqual(window._current_key(), str(path))
            window.add_file(source_png)
            window.rows[str(path)].setSelected(True)
            self.assertEqual(len(window.list.selectedItems()), 2)
            popup_labels(lambda: window.list.customContextMenuRequested.emit(pos))
            self.assertEqual(window._current_key(), str(path))
            self.assertEqual(len(window.list.selectedItems()), 2)
            window._remove()
            self.assertNotIn(str(path), window.rows)
            self.assertNotIn(str(source_png), window.rows)
            self.assertTrue(path.exists() and source_png.exists())
