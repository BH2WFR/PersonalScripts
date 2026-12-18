"""Real worker preview/OCR checks and GUI state tests using generated scans."""

from collections.abc import Callable
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtPdf, QtTest, QtWidgets
import pymupdf
from test_pdf_ocr import ROOT, RESULT, Result, Settings, TextLayer, Token
from personal_pdf_tools.ocr.app import OcrWindow
from personal_pdf_tools.common.navigation import PAGE_ROLE
from personal_pdf_tools.common.page_toolbar import PageToolbar
from utils.qt_styles import button_stylesheet
from utils import Pdf

ENTRY = ROOT / "tools/document-processing/pdf-ocr.py"


def wait_for(predicate: Callable[[], bool], timeout: float = 25) -> None:
    """Pump Qt through process I/O and debounce intervals without a fixed long sleep."""
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("Timed out waiting for OCR GUI.")
        QtWidgets.QApplication.processEvents()
        QtTest.QTest.qWait(10)


class OcrGuiTests(unittest.TestCase):
    def test_model_manager_uses_serial_worker_and_protects_bundled_files(self) -> None:
        from personal_pdf_tools.ocr.model_dialog import ModelDialog
        window = self.window
        dialog = ModelDialog(window.runner, window._start, window)
        window.model_dialog = dialog
        try:
            dialog.show()
            dialog.refresh()
            wait_for(lambda: not window.runner.busy)
            self.assertEqual(dialog.tree.topLevelItemCount(), 13)
            self.assertFalse(dialog.download_button.isEnabled())
            self.assertFalse(dialog.delete_button.isEnabled())
            self.assertTrue(dialog.verify_button.isEnabled())
            dialog._action("verify")
            self.assertFalse(dialog.close_button.isEnabled())
            dialog.reject()
            self.assertTrue(dialog.isVisible())
            wait_for(lambda: not window.runner.busy)
            self.assertEqual(dialog.status.text(), "SHA-256 verified.")
            dialog.tree.setCurrentItem(dialog.tree.topLevelItem(3))
            self.assertTrue(dialog.download_button.isEnabled())
            self.assertIn("Korean", dialog._row()["title"])
            self.assertIn("MiB", dialog.summary.text())
            # Refresh preserves selection and does not start a network download.
            dialog.refresh()
            wait_for(lambda: not window.runner.busy)
            self.assertEqual(dialog._row()["key"], "korean")
        finally:
            wait_for(lambda: not window.runner.busy)
            window.model_dialog = None
            dialog.close()
            dialog.deleteLater()

    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.application.setStyle("Fusion")

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="ocr-gui-", dir=ROOT / "tmp")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.enterContext(patch("utils.config.ConfigStore.directory", return_value=self.folder / "preferences"))
        self.source = self.folder / "source.pdf"
        with pymupdf.open() as scan, pymupdf.open() as doc:
            p = scan.new_page(width=400, height=200)
            p.insert_text((30, 90), "Highlight this text", fontsize=24)
            png = p.get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")
            for _ in range(3):
                page = doc.new_page(width=400, height=200)
                page.insert_image(page.rect, stream=png)
            doc.set_toc([[1, "First", 1], [2, "Third", 3]])
            Pdf.save_new(doc, self.source)
        self.completion = self.enterContext(patch.object(QtWidgets.QMessageBox, "information"))
        self.window = OcrWindow(ENTRY)
        self.window.show()

        def cleanup() -> None:
            wait_for(lambda: not self.window.runner.busy)
            self.window.close()
            self.window.deleteLater()
            QtWidgets.QApplication.processEvents()

        self.addCleanup(cleanup)
        self.window.open_path(self.source)
        self.settled()
        self.assertEqual(self.window.page_count, 3)

    def settled(self) -> None:
        wait_for(lambda: not self.window.runner.busy and not self.window.timer.isActive())

    def test_page_toolbar_separates_original_control_and_navigates(self) -> None:
        window = self.window
        toolbar = window.toolbar
        self.assertIsInstance(toolbar, PageToolbar)
        options = window.tool_toolbar
        self.assertIs(toolbar.parentWidget(), options.parentWidget())
        self.assertEqual(toolbar.y(), options.y())
        self.assertLess(toolbar.geometry().right(), options.x())
        self.assertFalse(toolbar.isAncestorOf(window.original))
        self.assertIs(options.widgetForAction(options.actions()[0]), window.original)
        self.assertFalse(toolbar.previous.isEnabled())
        self.assertEqual(toolbar.page_total.text(), "/ 3")
        toolbar.next.click()
        self.settled()
        self.assertEqual(window.current_page, 2)
        self.assertEqual(toolbar.page_number.value(), 2)
        self.assertTrue(toolbar.previous.isEnabled())
        self.assertFalse(window.export_button.isEnabled())

    def test_keypad_navigation_in_pages_and_preview(self) -> None:
        window = self.window
        key = QtCore.Qt.Key
        modifier = QtCore.Qt.KeyboardModifier
        for widget in (window.navigation.pages, window.viewer):
            widget.setFocus()
            for forward, back in ((key.Key_Down, key.Key_Up), (key.Key_Right, key.Key_Left),
                                  (key.Key_PageDown, key.Key_PageUp)):
                for pressed, expected_page in ((forward, 2), (back, 1)):
                    with self.subTest(widget=widget, key=pressed):
                        event = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, pressed, modifier.KeypadModifier)
                        QtWidgets.QApplication.sendEvent(widget, event)
                        self.settled()
                        self.assertEqual(window.current_page, expected_page)
                        self.assertEqual(window.navigation.pages.displayed_page, expected_page - 1)
            for held in (modifier.ShiftModifier, modifier.ControlModifier, modifier.AltModifier, modifier.MetaModifier):
                event = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, key.Key_Down, modifier.KeypadModifier | held)
                QtWidgets.QApplication.sendEvent(widget, event)
                self.assertEqual(window.current_page, 1)

    def test_debounce_original_text_tab_and_cache_invalidation(self) -> None:
        window = self.window
        self.assertFalse(window.results)
        with patch.object(window.runner, "start", wraps=window.runner.start) as start:
            window.go_page(2)
            window.go_page(3)
            self.settled()
            self.assertEqual(start.call_count, 1)
            self.assertEqual(start.call_args.args[0]["operation"], "preview")
            self.assertEqual(start.call_args.args[0]["page"], 3)
        window.results[3] = RESULT
        window.original.setChecked(True)
        window.go_page(2)
        self.assertTrue(window.original.isChecked())
        self.settled()
        window.go_page(3)
        self.settled()
        window._update_text()
        self.assertTrue(window.text.isReadOnly())
        self.assertEqual(window.text.toPlainText(), RESULT.text)
        window.panel.color = QtGui.QColor("blue")
        window._appearance_changed()
        self.assertEqual(window.results[3], RESULT)
        window.panel.angle.setCurrentIndex(window.panel.angle.findData("full"))
        self.assertEqual(window.settings.angle, "full")
        self.assertFalse(window.results)
        window.results[3] = RESULT
        window.panel.controls["dpi"].setValue(200)
        window._settings_changed()
        self.assertFalse(window.results)
        self.assertEqual(window.text.toPlainText(), "")

    def test_preview_outlines_follow_export_groups_and_text_direction(self) -> None:
        window = self.window
        tokens = (
            Token("First", ((.16, .1), (.4, .1), (.4, .16), (.16, .16)), 1.),
            Token("Next", ((.1, .22), (.4, .22), (.4, .28), (.1, .28)), 1.),
            Token("Last", ((.1, .34), (.28, .34), (.28, .4), (.1, .4)), 1.),
            Token("Axis", ((.6, .6), (.7, .4), (.72, .44), (.62, .64)), 1.),
        )
        window.results[1] = Result("\n".join(t.text for t in tokens), tokens, (1,) * len(tokens))
        window._show_cached()

        def blue_at(x: float, y: float) -> bool:
            image = window.viewer._original.toImage()
            cx, cy = round(x * image.width()), round(y * image.height())
            for px in range(cx - 2, cx + 3):
                for py in range(cy - 2, cy + 3):
                    color = image.pixelColor(px, py)
                    if color.blue() - color.red() > 80:
                        return True
            return False

        self.assertTrue(blue_at(.16, .13))  # Follow the first line's indent.
        self.assertFalse(blue_at(.1, .13))
        self.assertTrue(blue_at(.13, .19))  # Step out to the full-width middle line.
        self.assertTrue(blue_at(.34, .31))  # Step back in to the short last line.
        self.assertTrue(blue_at(.28, .37))
        self.assertFalse(blue_at(.4, .37))
        self.assertFalse(blue_at(.25, .19))  # No seam across the paragraph.
        self.assertFalse(blue_at(.25, .16))
        self.assertTrue(blue_at(.65, .5))  # Midpoint of the slanted label's upper edge.
        self.assertFalse(blue_at(.6, .4))  # Corner of an axis-aligned bounding box.
        for mode in ("paragraph", "line"):
            combo = window.panel.text_grouping
            combo.setCurrentIndex(combo.findData(mode))
            self.assertFalse(blue_at(.13, .19))
            self.assertTrue(blue_at(.25, .16))
        window.original.setChecked(True)
        self.assertFalse(blue_at(.25, .16))
        window.original.setChecked(False)
        self.assertTrue(blue_at(.25, .16))

    def test_selected_page_and_bookmark_exclusions(self) -> None:
        window = self.window
        tree = window.navigation.pages
        tree.clearSelection()
        tree.topLevelItem(0).setSelected(True)
        tree.topLevelItem(2).setSelected(True)
        menu = QtWidgets.QMenu()
        point = tree.visualItemRect(tree.topLevelItem(0)).center()
        window._context_actions(menu, tree, point)
        menu.actions()[0].trigger()
        self.assertEqual(window.ignored, {0, 2})
        self.assertFalse(window.scan_button.isEnabled())
        self.assertEqual(window.navigation.page_items[1].text(2), "Not run")
        window._set_ignored([2], False)
        self.assertEqual(window.ignored, {0})
        tree = window.navigation.bookmarks
        window.navigation.setCurrentWidget(tree)
        tree.clearSelection()
        parent = tree.topLevelItem(0)
        parent.setSelected(True)
        menu = QtWidgets.QMenu()
        window._context_actions(menu, tree, tree.visualItemRect(parent).center())
        menu.actions()[1].trigger()
        self.assertFalse(window.ignored)  # Not the parent's descendant chapter range.
        self.assertEqual(window.panel.ignored_list.topLevelItemCount(), 0)

    def test_ignore_list_add_remove_and_invalid_batch(self) -> None:
        window = self.window
        window.panel.add_current.click()
        self.assertEqual(window.ignored, {0})
        with patch("personal_pdf_tools.ocr.app.PageRangeDialog.get_text", side_effect=[("999", True), ("1,3", True)]), \
             patch("PySide6.QtWidgets.QMessageBox.warning") as warning:
            window.panel.add_pages.click()
            warning.assert_called_once()
        self.assertEqual(window.ignored, {0, 2})
        self.assertEqual(window.panel.ignored_list.topLevelItemCount(), 2)
        self.assertEqual(window.panel.ignored_list.topLevelItem(1).text(1), "Third")
        window.panel.ignored_list.topLevelItem(0).setSelected(True)
        window.panel.remove_pages.click()
        self.assertEqual(window.ignored, {2})
        window.panel.clear_pages.click()
        self.assertFalse(window.ignored)
        self.assertTrue(window.scan_button.isEnabled())

    def test_language_checkboxes_default_and_last_language_guard(self) -> None:
        panel = self.window.panel
        self.assertEqual(panel.selected_languages(), ("chinese", "english"))
        panel.language_list.item(0).setCheckState(QtCore.Qt.CheckState.Unchecked)
        self.assertEqual(self.window.settings.languages, ("english",))
        panel.language_list.item(1).setCheckState(QtCore.Qt.CheckState.Unchecked)
        self.assertEqual(panel.selected_languages(), ("english",))
        panel.language_list.item(3).setCheckState(QtCore.Qt.CheckState.Checked)
        self.assertEqual(self.window.settings.recognition_models(), ("korean",))
        panel.language_list.item(2).setCheckState(QtCore.Qt.CheckState.Checked)
        self.assertEqual(self.window.settings.recognition_models(), ("cjk", "korean"))

    def test_language_list_keeps_six_rows_when_the_font_changes(self) -> None:
        panel = self.window.panel
        view = panel.language_list
        panel.setCurrentIndex(next(i for i in range(panel.count()) if panel.widget(i).isAncestorOf(view)))
        original = view.font()
        larger = QtGui.QFont(original)
        larger.setPointSizeF(original.pointSizeF() * 1.5)
        for font in (larger, original):
            view.setFont(font)
            wait_for(lambda: view.viewport().height() == sum(view.sizeHintForRow(i) for i in range(6)))
            self.assertEqual(panel.selected_languages(), ("chinese", "english"))

    def test_grouped_processing_settings_and_margin_cache(self) -> None:
        window = self.window
        panel = window.panel
        self.assertEqual([panel.tabText(i) for i in range(panel.count())], ["OCR", "Layout", "Preprocess", "Preview"])
        window.results[1] = RESULT
        panel.controls["margin_y"].setValue(10)
        window._settings_changed()
        self.assertEqual(window.results[1], RESULT)
        self.assertEqual(window.settings.margin_y, 10)
        for control, value in ((panel.text_grouping, "paragraph"), (panel.text_spacing, "precise")):
            control.setCurrentIndex(control.findData(value))
        self.assertEqual(window.settings.text_grouping, "paragraph")
        self.assertEqual(window.settings.text_spacing, "precise")
        self.assertEqual(window.results[1], RESULT)
        panel.grayscale.setChecked(True)
        self.assertFalse(window.results)
        panel.tiling_group.setChecked(True)
        panel.contrast.setCurrentIndex(panel.contrast.findData("local"))
        self.assertTrue(panel.controls["contrast_clip"].isEnabled())
        self.assertTrue(window.settings.tiled)
        self.assertTrue(window.settings.grayscale)
        self.assertEqual(window.settings.contrast, "local")

    def test_copy_paragraph_and_page_from_rotated_scan(self) -> None:
        lines = ("春夏秋冬", "甲乙丙丁", "English text", "𠀀文")
        tokens = []
        lengths = []
        for i, text in enumerate(lines):
            y = .1 + .06 * i
            words = text.split() if " " in text else list(text)
            lengths.append(len(words))
            for j, word in enumerate(words):
                x = .1 + j * .1
                tokens.append(Token(word, ((x, y), (x + .1, y), (x + .1, y + .04), (x, y + .04)), 1.))
        result = Result("\n".join(lines), tuple(tokens), tuple(lengths))
        for mode in ("minimum", "adaptive", "precise"):
            with self.subTest(mode=mode), pymupdf.open() as doc:
                page = doc.new_page(width=600, height=400)
                page.set_rotation(270)
                layer = TextLayer([result], Settings(text_spacing=mode))
                self.assertEqual(layer.write(page, result), len(tokens))
                path = self.folder / f"{mode}.pdf"
                Pdf.save_new(doc, path)
                reader = QtPdf.QPdfDocument()
                reader.load(str(path))
                try:
                    self.assertEqual(reader.getAllText(0).text().splitlines(), list(lines))
                    selection = reader.getSelection(0, QtCore.QPointF(44, 72), QtCore.QPointF(196, 108))
                    self.assertEqual(selection.text().splitlines(), list(lines[:2]))
                    self.assertEqual(len(selection.bounds()), 2)
                finally:
                    reader.close()

    def test_normalize_reports_no_changes_without_creating_a_draft(self) -> None:
        with patch.object(QtWidgets.QApplication, "alert") as alert:
            self.window.panel.normalize_rotation.click()
            self.settled()
            alert.assert_called_once_with(self.window)
        self.completion.assert_called_once()
        self.assertEqual(self.completion.call_args.args[1], "No changes needed")
        self.assertIsNone(self.window.draft)
        self.assertFalse(self.window.export_button.isEnabled())

    def test_real_process_recognition_and_blocked_navigation(self) -> None:
        window = self.window
        window._scan()
        self.assertTrue(window.runner.busy)
        window.go_page(2)
        self.assertEqual(window.current_page, 1)
        self.settled()
        self.assertIn("Highlight", window.results[1].text)
        self.assertIn("Highlight", window.text.toPlainText())
        self.assertFalse(window.original.isChecked())
        word_count = len(window.results[1].tokens)
        window.panel.english.setCurrentIndex(1)
        window._scan()
        self.settled()
        self.assertGreater(len(window.results[1].tokens), word_count)
        self.completion.assert_not_called()
        output = self.folder / "ocr.pdf"
        with patch("personal_pdf_tools.ocr.app.show_pdf_output"), patch(
                "personal_pdf_tools.ocr.app.choose_pdf_output", return_value=(output, False)):
            window._set_ignored([1, 2], True)
            window.ocr_button.click()
            self.settled()
            self.assertFalse(output.exists())
            self.completion.assert_called_once()
            self.assertEqual(self.completion.call_args.args[1], "OCR complete")
            self.assertTrue(window.dirty)
            self.assertEqual(window.export_button.styleSheet(), button_stylesheet("blue", window.export_button))
            # Changing Layout after an edit keeps the preview on the PDF that Save will publish.
            window.panel.deskew.setChecked(True)
            self.settled()
            self.assertEqual(window._preview_key(), ())
            self.assertNotIn("matrix", window.cache.get(1)[3])
            window.export_button.click()
            self.settled()
        with Pdf.open_document(output, interactive=False) as (doc, _):
            self.assertIn("Highlight", doc[0].get_text())
            self.assertEqual(doc[1].get_text(), "")
        self.assertIsNone(QtWidgets.QApplication.overrideCursor())

    def test_import_keep_clear_save_and_reopen(self) -> None:
        window = self.window
        imported = self.folder / "existing.pdf"
        saved = self.folder / "clean.pdf"
        with Pdf.open_document(self.source, interactive=False) as (doc, _):
            for page in doc:
                page.insert_text((20, 30), "Hidden OCR", render_mode=3)
                page.insert_text((20, 50), "Native caption")
            Pdf.save_new(doc, imported)
        with patch.object(window, "_choose_layer", return_value="keep"):
            window.open_path(imported)
            self.settled()
        self.assertFalse(window.ocr_button.isEnabled())
        self.assertTrue(window.panel.add_pages.isEnabled())
        self.assertFalse(window.export_button.isEnabled())
        window._set_ignored([1], True)
        window.clear_ocr_button.click()
        self.settled()
        self.completion.assert_called_once()
        self.assertEqual(self.completion.call_args.args[1], "OCR layer cleared")
        self.assertTrue(window.ocr_button.isEnabled())
        self.assertTrue(window.export_button.isEnabled())
        with patch("personal_pdf_tools.ocr.app.show_pdf_output"), patch(
                "personal_pdf_tools.ocr.app.choose_pdf_output", return_value=(saved, False)):
            window.export_button.click()
            self.settled()
        with Pdf.open_document(saved, interactive=False) as (clean, _), Pdf.open_document(imported, interactive=False) as (old, _):
            for index, page in enumerate(clean):
                self.assertEqual(page.get_text().strip(), "Native caption")
                self.assertIn("Hidden OCR", old[index].get_text())
                self.assertEqual(page.get_pixmap().digest, old[index].get_pixmap().digest)
        with patch.object(window, "_choose_layer", return_value="clear"):
            window.open_path(imported)
            self.settled()
        self.assertTrue(window.dirty)
        self.assertTrue(window.scan_button.isEnabled())
        window._set_ignored([1, 2], True)
        window.ocr_button.click()
        self.settled()
        self.assertTrue(window.clear_ocr_button.isEnabled())
        self.assertIsNotNone(window.draft)
        with Pdf.open_document(window.draft, interactive=False) as (recognized, _):
            self.assertIn("Highlight", recognized[0].get_text())
            self.assertNotIn("Hidden OCR", recognized[0].get_text())
            self.assertEqual(recognized[1].get_text().strip(), "Native caption")
        with patch.object(window, "_can_discard", return_value=True):
            window._close_pdf()
        window.open_path(self.source)
        self.settled()
        self.assertTrue(window.ocr_button.isEnabled())
        self.assertFalse(window.export_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
