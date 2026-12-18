"""Exercise PDF protection inspection, password retries and batch publication through Qt."""

import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pymupdf
from pymupdf.mupdf import PDF_ENCRYPT_AES_256, PDF_ENCRYPT_NONE, PDF_PERM_PRINT
from PySide6 import QtCore, QtGui, QtTest, QtWidgets

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools/document-processing"
sys.path[:0] = [str(TOOLS), str(ROOT)]
from _pdf_tools import load_pdf_module

decrypt = load_pdf_module("decryptor.app")
FileColumn = load_pdf_module("common.batch_window").Column
ConflictAction = load_pdf_module("common.batch_destinations").ConflictAction
Column = decrypt.Column
from utils import Pdf
from utils.qt_styles import set_window_theme_palette, theme_text_color
from utils.qt_widgets import configure_qt_application


class DecryptorGuiTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="decrypt-gui-")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        assert isinstance(self.app, QtWidgets.QApplication)
        configure_qt_application(self.app)
        self.completion = self.enterContext(patch.object(QtWidgets.QMessageBox, "information"))
        self.window = decrypt.DecryptorWindow(TOOLS / "pdf-decryptor.py")
        self.window.show()
        self.addCleanup(self.window.close)
        for module in ("batch_window", "batch_destinations"):
            self.enterContext(patch(f"personal_pdf_tools.common.{module}.remember_directory"))

    def make_source(self, name: str, password: str | None = None, pdfa: bool = False) -> Path:
        path = self.folder / name
        with pymupdf.open() as doc:
            doc.new_page().insert_text((25, 50), "Retain this text")
            doc.set_metadata({"title": "Retained title"})
            if pdfa:
                doc.set_xml_metadata('<meta xmlns:id="http://www.aiim.org/pdfa/ns/id/" id:part="2" other="keep"/>')
            doc.save(path, encryption=PDF_ENCRYPT_NONE if password is None else PDF_ENCRYPT_AES_256,
                     user_pw=password or "", owner_pw="owner", permissions=PDF_PERM_PRINT)
        return path

    def wait_idle(self) -> None:
        deadline = time.monotonic() + 15
        while self.window.current is not None and time.monotonic() < deadline:
            QtTest.QTest.qWait(15)
        self.assertIsNone(self.window.current)

    def test_inspect_retry_skip_and_export_mixed_batch(self) -> None:
        w = self.window
        alert = self.enterContext(patch.object(QtWidgets.QApplication, "alert"))
        plain = self.make_source("plain.pdf")
        locked = self.make_source("取消.pdf", "first")
        secure = self.make_source("加密.pdf", "second", pdfa=True)
        owner = self.make_source("permissions.pdf", "")
        marked = self.make_source("archival.pdf", pdfa=True)
        originals = {p: p.read_bytes() for p in (plain, locked, secure, owner, marked)}
        insertions = []
        tree = w.ui.files
        tree.model().rowsInserted.connect(lambda _, first, last: insertions.append((first, last)))
        with (patch.object(QtWidgets.QInputDialog, "getText") as prompt,
              patch.object(QtWidgets.QFileDialog, "getOpenFileNames", return_value=([*map(str, originals), str(plain)], ""))):
            w.ui.add.click()
            self.assertEqual(tree.topLevelItemCount(), 0)
            self.wait_idle()
            prompt.assert_not_called()
        self.assertEqual(insertions, [(0, len(originals) - 1)])
        self.assertEqual([tree.topLevelItem(i).text(FileColumn.FILE) for i in range(len(originals))],
                         [path.name for path in originals])
        self.assertFalse(w.ui.options_slot.isVisible() or w.ui.scan.isVisible())
        self.assertEqual(w.ui.export_selected.text(), "Decrypt selected")
        self.assertEqual(w.ui.export_all.text(), "Decrypt all")
        self.assertEqual(w.ui.files.headerItem().text(w.status_column), "Status")

        def state(path: Path) -> list[str]:
            return [w.rows[path].text(c) for c in (Column.PDFA, Column.PROTECTED, Column.PASSWORD)]

        self.assertEqual(state(plain), ["No", "No", "No"])
        self.assertEqual(state(secure), ["Unknown", "Yes", "Yes"])
        self.assertEqual(state(owner), ["No", "Yes", "No"])
        self.assertEqual(state(marked), ["Yes", "No", "No"])
        self.assertTrue(w.ui.files.isColumnHidden(FileColumn.OUTPUT))
        self.assertEqual(w.rows[secure].foreground(Column.PDFA).style(), QtCore.Qt.BrushStyle.NoBrush)
        for background in ("black", "white"):
            palette = w.palette()
            palette.setColor(QtGui.QPalette.ColorRole.Window, QtGui.QColor(background))
            set_window_theme_palette(w, palette)
            self.app.processEvents()
            self.assertEqual(w.rows[owner].foreground(Column.PROTECTED).color(), theme_text_color("green", w.ui.files))
            self.assertEqual(w.rows[owner].foreground(Column.PASSWORD).color(), theme_text_color("red", w.ui.files))
            self.assertEqual(w.rows[plain].foreground(w.status_column).color(), theme_text_color("gray", w.ui.files))
        w.rows[plain].setCheckState(FileColumn.FILE, QtCore.Qt.CheckState.Checked)
        self.completion.assert_not_called()
        alert.assert_not_called()
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName") as save:
            w.ui.export_selected.click()
            save.assert_not_called()
        self.completion.assert_called_once_with(w, "Decryption complete", "Saved: 0\nUnchanged: 1\nSkipped: 0\nFailed: 0")
        alert.assert_called_once_with(w)
        alert.reset_mock()
        self.completion.reset_mock()

        with (patch.object(QtWidgets.QFileDialog, "getExistingDirectory", return_value=str(self.folder)),
              patch.object(QtWidgets.QInputDialog, "getText", side_effect=[
                  ("", False), ("wrong", True), ("second", True)]) as prompt):
            w.ui.export_all.click()
            self.wait_idle()
        alert.assert_called_once_with(w)
        self.completion.assert_called_once_with(w, "Decryption complete", "Saved: 3\nUnchanged: 1\nSkipped: 1\nFailed: 0")
        self.assertEqual(prompt.call_count, 3)
        self.assertIn("Incorrect password", prompt.call_args.args[2])
        self.assertTrue(all(c.args[3] == QtWidgets.QLineEdit.EchoMode.Password for c in prompt.call_args_list))
        self.assertEqual(state(secure), ["Yes", "Yes", "Yes"])
        self.assertEqual(w.rows[locked].text(w.status_column), "Skipped")
        self.assertEqual(w.rows[locked].foreground(w.status_column).color(), theme_text_color("gray", w.ui.files))
        self.assertFalse((self.folder / "取消_decrypted.pdf").exists())
        self.assertFalse((self.folder / "plain_decrypted.pdf").exists())
        self.assertEqual(w._selected(), [plain])
        for source in (secure, owner, marked):
            row = w.rows[source]
            self.assertEqual(row.text(w.status_column), "Saved", row.toolTip(w.status_column))
            self.assertEqual(row.foreground(w.status_column).color(), theme_text_color("green", w.ui.files))
            target = Path(row.toolTip(FileColumn.OUTPUT))
            self.assertEqual(target, source.with_stem(source.stem + "_decrypted"))
            with Pdf.open_document(target, interactive=False) as (doc, _):
                self.assertEqual(doc.xref_get_key(-1, "Encrypt")[0], "null")
                self.assertFalse(Pdf.has_pdfa_identification(doc))
                self.assertEqual((doc.metadata or {}).get("title"), "Retained title")
                self.assertIn("Retain this text", doc[0].get_text())
                if source != owner:
                    self.assertIn('other="keep"', doc.get_xml_metadata())
        self.assertTrue(all(p.read_bytes() == data for p, data in originals.items()))

    def test_stop_after_first_file_does_not_report_a_finished_batch(self) -> None:
        w = self.window
        inputs = [self.make_source(f"protected-{index}.pdf", "") for index in range(3)]
        w.add_paths(inputs)
        self.wait_idle()
        with patch.object(QtWidgets.QApplication, "alert") as alert, \
                patch.object(QtWidgets.QFileDialog, "getExistingDirectory", return_value=str(self.folder)), \
                patch.object(w.runner, "start") as start:
            w.ui.export_all.click()
            w._completed({"kind": "exported", "output": str(self.folder / "first.pdf"), "output_size": 128})
            self.assertEqual(start.call_count, 2)
            self.assertEqual(w.ui.controls.taskbar._percent, 33)
            w._completed({"kind": "cancelled"})
            self.assertIsNone(w.current)
            self.assertFalse(w.queue)
            self.assertIsNone(w.ui.controls.taskbar._percent)
            self.completion.assert_not_called()
            alert.assert_not_called()

    def test_single_rename_offers_editable_numbered_name(self) -> None:
        w = self.window
        src = self.make_source("report.pdf", "")
        w.add_path(src)
        self.wait_idle()
        requested = self.folder / "report_decrypted.pdf"
        requested.write_bytes(b"keep")
        chosen = self.folder / "chosen.pdf"
        with (patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                           side_effect=[(str(requested), ""), (str(chosen), "")]) as save,
              patch("personal_pdf_tools.common.batch_window.ask_conflict", return_value=(ConflictAction.RENAME, False))):
            w.ui.export_all.click()
            self.wait_idle()
        self.assertEqual([Path(c.args[2]) for c in save.call_args_list],
                         [self.folder / "report_decrypted_2.pdf"] * 2)
        self.assertEqual(requested.read_bytes(), b"keep")
        self.assertEqual(w.rows[src].toolTip(FileColumn.OUTPUT), str(chosen))

    def test_single_source_overwrite_requires_its_own_confirmation(self) -> None:
        w = self.window
        src = self.make_source("locked.pdf", "reader")
        w.add_path(src)
        self.wait_idle()
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(src), "")), \
                patch.object(QtWidgets.QInputDialog, "getText", return_value=("reader", True)), \
                patch("personal_pdf_tools.common.batch_window.ask_conflict",
                      return_value=(ConflictAction.REPLACE, False)) as conflict:
            w.ui.export_all.click()
            self.wait_idle()
            self.assertTrue(conflict.call_args.kwargs["original"])
        with Pdf.open_document(src, interactive=False) as (doc, _):
            self.assertFalse(Pdf.is_protected(doc))
        self.assertEqual(w.rows[src].text(Column.PROTECTED), "No")

    def test_replaced_source_is_checked_again_after_initial_scan(self) -> None:
        w = self.window
        src = self.make_source("source.pdf")
        w.add_path(src)
        self.wait_idle()
        self.assertEqual(w.rows[src].text(w.status_column), "No changes needed")
        src.write_bytes(b"Invalid PDF")
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(self.folder / "out.pdf"), "")), \
                patch.object(QtWidgets.QMessageBox, "warning") as warning:
            w.ui.export_all.click()
            self.wait_idle()
        warning.assert_called_once()
        self.assertIn("Failed: 1", warning.call_args.args[2])
        self.assertEqual(w.rows[src].text(w.status_column), "Failed")
        self.assertEqual(w.rows[src].foreground(w.status_column).color(), theme_text_color("red", w.ui.files))
        self.make_source("replacement.pdf", "").replace(src)
        output = self.folder / "out.pdf"
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(output), "")):
            w.ui.export_all.click()
            self.wait_idle()
        self.assertEqual(w.rows[src].text(Column.PROTECTED), "Yes")
        self.assertEqual(w.rows[src].text(w.status_column), "Saved")
        self.assertTrue(output.exists())
