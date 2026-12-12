"""Exercise the link utility tabs through their Qt controls and real filesystem operations."""

import os
from pathlib import Path
import sys
import tempfile
from threading import Event
from time import monotonic
import unittest
from unittest.mock import patch

from PySide6 import QtCore as C, QtGui as G, QtTest, QtWidgets as W

ROOT = Path(__file__).resolve().parents[1]
FS = ROOT / "tools/filesystem"
sys.path[:0] = [str(FS / "link-utils"), str(FS)]
from app import MainWindow
from gui_tasks import Job
from link_creation import ConflictAction, CreationMode, TargetPathMode
from link_inspection import LinkInfo, LinkType, ScanCounts
from retarget_dialog import RetargetDialog
from utils.gui_colors import TextColor
from utils.qt_widgets import configure_qt_application
from utils.qt_styles import button_stylesheet, theme_text_color


class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with patch.dict(os.environ, QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen")):
            application = W.QApplication.instance() or W.QApplication([])
        assert isinstance(application, W.QApplication)
        cls.application = application
        configure_qt_application(application)

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.window = MainWindow()
        self.ui = self.window.ui
        self.window.show()
        self.addCleanup(self.window.close)
        self.addCleanup(self.wait)
        self.warnings = []
        self.window.warn = lambda message, details="": self.warnings.append((message, details))
        self.window.confirm = lambda message: True
        self.summaries: list[G.QTextDocument] = []
        show_summary = self.window.scan_page.show_summary

        def capture_summary(root: str, counts: ScanCounts) -> None:
            def dismiss(box: W.QMessageBox) -> int:
                document = G.QTextDocument()
                document.setHtml(box.text())
                self.summaries.append(document)
                return 0
            with patch.object(W.QMessageBox, "exec", dismiss):
                show_summary(root, counts)

        self.window.scan_page.show_summary = capture_summary
        self.application.processEvents()

    def wait(self) -> None:
        deadline = monotonic() + 10
        while self.window.job is not None or self.window.clipboard_retry.isActive():
            self.assertLess(monotonic(), deadline, "GUI worker did not finish")
            QtTest.QTest.qWait(5)
        self.application.processEvents()

    def make_symlink(self, target: str, path: Path) -> None:
        try:
            os.symlink(target, path)
        except OSError as exc:
            if os.name == "nt" and exc.winerror == 1314:
                self.skipTest("Creating symbolic links requires Developer Mode or elevation.")
            raise

    def drop_urls(self, widget: W.QWidget, paths: list[Path]) -> bool:
        mime = C.QMimeData()
        mime.setUrls([C.QUrl.fromLocalFile(str(path)) for path in paths])
        position = widget.rect().center()
        args = (C.Qt.DropAction.CopyAction, mime, C.Qt.MouseButton.LeftButton, C.Qt.KeyboardModifier.NoModifier)
        enter = G.QDragEnterEvent(position, *args)
        W.QApplication.sendEvent(widget, enter)
        if not enter.isAccepted():
            return False
        drop = G.QDropEvent(C.QPointF(position), *args)
        W.QApplication.sendEvent(widget, drop)
        self.wait()
        return drop.isAccepted()

    def assert_target_color(self, row: int, color: TextColor) -> None:
        view = self.window.scan_page.ui.results
        index = view.model().index(row, 2)
        delegate = view.itemDelegateForColumn(2)
        assert isinstance(delegate, W.QStyledItemDelegate)
        option = W.QStyleOptionViewItem()
        option.initFrom(view)
        delegate.initStyleOption(option, index)
        self.assertEqual(option.palette.color(G.QPalette.ColorRole.Text), theme_text_color(color, view))

    def test_mixed_drops_and_empty_hints_on_either_list(self) -> None:
        for name in ("fileList", "folderList"):
            view = getattr(self.ui, name)
            folder = self.root / (name + " 目录")
            folder.mkdir()
            file = self.root / (name + " file.txt")
            file.touch()
            view.setFocus()
            self.application.processEvents()
            viewport = view.viewport()
            empty = viewport.grab().toImage()
            ink = {empty.pixel(x, y) for y in range(min(empty.height(), 32))
                   for x in range(min(empty.width(), 200))}
            self.assertGreater(len(ink), 1, "The empty viewport should contain the painted hint.")
            self.assertFalse(view.indexAt(C.QPoint(10, 10)).isValid())
            self.assertTrue(self.drop_urls(viewport, [folder, file]))
            self.assertEqual(self.ui.folderList.items.paths, [str(folder)])
            self.assertEqual(self.ui.fileList.items.paths, [str(file)])
            self.assertNotEqual(empty, viewport.grab().toImage())
            for source_list in (self.ui.folderList, self.ui.fileList):
                source_list.selectAll()
            self.ui.removeSources.click()
            self.application.processEvents()
            self.assertEqual(viewport.grab().toImage(), empty)

    def test_directory_field_drops_and_action_colors(self) -> None:
        file = self.root / "文件.txt"
        file.touch()
        page = self.window.scan_page
        self.ui.tabs.setCurrentWidget(page)
        edit = page.ui.root.edit
        self.assertTrue(self.drop_urls(edit, [self.root]))
        self.assertEqual(edit.text(), str(self.root))
        self.assertFalse(self.drop_urls(edit, [file, self.root]))
        edit.clear()
        self.assertTrue(self.drop_urls(edit, [file]))
        self.assertEqual(edit.text(), str(self.root))
        self.assertEqual(page.ui.scan.styleSheet(), button_stylesheet("blue", page.ui.scan))
        self.assertEqual(page.ui.repair.styleSheet(), button_stylesheet("green", page.ui.repair, tone="light"))
        self.ui.create.setEnabled(True)
        self.assertEqual(self.ui.create.styleSheet(), button_stylesheet("blue", self.ui.create))

    def test_source_menu_removes_only_selected_rows_in_its_list(self) -> None:
        files = [self.root / f"{n}.txt" for n in range(3)]
        for file in files:
            file.touch()
        self.window.creation.add([str(self.root), *map(str, files)])
        self.wait()
        file_list, folders = self.ui.fileList, self.ui.folderList
        folders.selectAll()
        for row in (0, 2):
            file_list.selectionModel().select(file_list.items.index(row), C.QItemSelectionModel.SelectionFlag.Select)
        def choose_remove() -> None:
            menu = self.application.activePopupWidget()
            assert isinstance(menu, W.QMenu)
            menu.setActiveAction(next(a for a in menu.actions() if a.text() == "Remove selected from list"))
            QtTest.QTest.keyClick(menu, C.Qt.Key.Key_Return)

        C.QTimer.singleShot(0, choose_remove)
        file_list.customContextMenuRequested.emit(file_list.visualRect(file_list.items.index(2)).center())
        self.assertEqual(file_list.items.paths, [str(files[1])])
        self.assertEqual(folders.items.paths, [str(self.root)])
        C.QTimer.singleShot(0, choose_remove)
        folders.customContextMenuRequested.emit(folders.visualRect(folders.items.index(0)).center())
        self.assertFalse(folders.items.paths)
        self.assertEqual(self.window.creation.prepared.files, [str(files[1])])
        self.assertTrue(all(file.is_file() for file in files))

    def test_administrator_task_results_return_to_the_original_window(self) -> None:
        import admin_worker
        file = self.root / "file.txt"
        file.touch()
        folder = self.root / "out"
        self.window.admin_tasks.setChecked(True)
        self.window.creation.add([str(file)])
        self.wait()
        self.ui.destination.edit.setText(str(folder))
        self.ui.fileType.setCurrentIndex(self.ui.fileType.findData(LinkType.HARDLINK))
        with patch.object(admin_worker, "run_admin", side_effect=admin_worker._execute) as worker:
            self.ui.create.click()
            self.wait()
            self.assertEqual(worker.call_args.args[0]["action"], "create")
            self.assertTrue((folder / file.name).samefile(file))
            page = self.window.scan_page
            self.ui.tabs.setCurrentWidget(page)
            page.ui.root.edit.setText(str(folder))
            page.ui.scan.click()
            self.wait()
            self.assertEqual(worker.call_args.args[0]["action"], "scan")
            self.assertEqual(page.table.rowCount(), 1)
            page.delete_selected([next(iter(page.links.values()))[1]])
            self.wait()
            self.assertEqual(worker.call_args.args[0]["action"], "delete")
            self.assertEqual(page.table.rows[0][-1], "Removed")
        self.assertTrue(file.exists())
        self.assertFalse(self.warnings)

    @unittest.skipUnless(os.name == "nt", "Windows shell drops")
    def test_elevated_native_shell_drop(self) -> None:
        if not self.window.explorer_hwnd:
            self.skipTest("Requires elevated Windows Qt platform")
        import ctypes
        import struct
        from ctypes import wintypes as wt
        import win32gui
        import win32con
        from utils.qt_windows_drops import WM_DROPFILES

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
        kernel.GlobalAlloc.restype = wt.HGLOBAL
        kernel.GlobalLock.argtypes = [wt.HGLOBAL]
        kernel.GlobalLock.restype = wt.LPVOID
        kernel.GlobalUnlock.argtypes = [wt.HGLOBAL]
        file = self.root / "测试 file.txt"
        file.touch()
        self.assertTrue(win32gui.GetWindowLong(self.window.explorer_hwnd, win32con.GWL_EXSTYLE)
                        & win32con.WS_EX_ACCEPTFILES)

        def deliver(widget: W.QWidget, paths: list[Path]) -> None:
            point = widget.mapTo(self.window, widget.rect().center()) * self.window.devicePixelRatioF()
            names = "\0".join(map(str, paths)) + "\0\0"
            payload = struct.pack("<IiiII", 20, point.x(), point.y(), 0, 1) + names.encode("utf-16-le")
            handle = kernel.GlobalAlloc(2, len(payload))
            pointer = kernel.GlobalLock(handle)
            self.assertTrue(pointer)
            ctypes.memmove(pointer, payload, len(payload))
            kernel.GlobalUnlock(handle)
            win32gui.SendMessage(self.window.explorer_hwnd, WM_DROPFILES, handle, 0)
            self.wait()

        deliver(self.ui.folderList.viewport(), [file, self.root])
        self.assertEqual(self.ui.folderList.items.paths, [str(self.root)])
        self.assertEqual(self.ui.fileList.items.paths, [str(file)])
        page = self.window.scan_page
        self.ui.tabs.setCurrentWidget(page)
        self.application.processEvents()
        deliver(page.ui.root.edit, [self.root])
        self.assertEqual(page.ui.root.path(), str(self.root))

    def test_paste_path_text_urls_and_patterns_together(self) -> None:
        folder = self.root / "资料 #1"
        folder.mkdir()
        file = self.root / "100%20.txt"
        file.touch()
        matched = self.root / "wild-1.txt"
        matched.touch()
        self.application.clipboard().setText(
            f'"{folder}"\n{file.as_uri()}\n{self.root / "wild-*.txt"}'
        )
        self.ui.pastePaths.click()
        self.wait()
        self.assertEqual(self.ui.folderList.items.paths, [str(folder)])
        self.assertEqual(self.ui.fileList.items.paths, [str(file), str(matched)])
        self.assertFalse(self.warnings)

    def test_paste_expands_only_text_patterns(self) -> None:
        from contextlib import chdir

        file = self.root / "source-1.txt"
        file.touch()
        pattern = self.root / "source-[12].txt"
        clipboard = self.application.clipboard()
        mime = C.QMimeData()
        mime.setUrls([C.QUrl.fromLocalFile(str(pattern))])
        mime.setText(str(file))
        clipboard.setMimeData(mime)
        self.ui.pastePaths.click()
        self.wait()
        self.assertEqual(self.ui.fileList.items.paths, [])
        with chdir(self.root), patch.dict(os.environ, LINK_TEST_DIR=str(self.root)):
            first_match = os.path.abspath(file.name)
            clipboard.setText('"source-[12].txt"\n${LINK_TEST_DIR}/source-1.txt')
            self.ui.pastePaths.click()
            self.wait()
        self.assertEqual(self.ui.fileList.items.paths, [first_match, str(file)])

    @unittest.skipUnless(os.name == "posix", "POSIX directory aliases")
    def test_drop_and_paste_preserve_repeats_and_parent_aliases(self) -> None:
        folder = self.root / "folder"
        folder.mkdir()
        alias = self.root / "alias"
        alias.symlink_to(folder, target_is_directory=True)
        source = folder / "file"
        source.touch()
        other = folder / "hardlink"
        other.hardlink_to(source)
        first = str(alias / source.name)
        self.assertTrue(self.drop_urls(self.ui.fileList.viewport(), [Path(first)]))
        self.application.clipboard().setText(f"{source}\n{first}\n{other}")
        self.ui.pastePaths.click()
        self.wait()
        self.assertEqual(self.ui.fileList.items.paths, [first, str(source), first, str(other)])
        self.ui.fileList.setCurrentIndex(self.ui.fileList.items.index(2))
        self.ui.removeSources.click()
        self.assertEqual(self.ui.fileList.items.paths, [first, str(source), str(other)])

    def test_duplicate_sources_are_counted_and_retried_by_row(self) -> None:
        source = self.root / "sample.txt"
        source.touch()
        self.assertFalse(self.ui.deduplicateSources.isChecked())
        with patch("create_view.Paths.entry_comparison_keys", side_effect=AssertionError("Unexpected path comparison")):
            self.window.creation.add([str(source)] * 3)
            self.wait()
        out = self.root / "out"
        self.ui.destination.edit.setText(str(out))
        self.ui.fileType.setCurrentIndex(self.ui.fileType.findData(LinkType.HARDLINK))
        with patch.object(Job, "choose_conflict", return_value=ConflictAction.SKIP_ALL):
            self.ui.create.click()
            self.wait()
        self.assertTrue((out / source.name).samefile(source))
        self.assertEqual([row[0] for row in self.window.creation.results.rows], ["Created", "Skipped", "Skipped"])
        self.assertEqual(self.ui.fileList.items.paths, [str(source)] * 2)
        self.assertIn("Created: 1. Skipped: 2. Failed: 0.", self.ui.statusbar.currentMessage())

    def test_deduplication_switch_updates_current_and_future_batches(self) -> None:
        folder = self.root / "folder"
        folder.mkdir()
        file = folder / "sample.txt"
        file.touch()
        batch = [str(folder), str(file)] * 2
        self.window.creation.add(batch)
        self.wait()
        switch = self.ui.deduplicateSources
        switch.click()
        self.wait()
        self.assertTrue(switch.isChecked())
        self.window.creation.add(batch)
        self.wait()
        self.assertEqual(self.ui.folderList.items.paths, [str(folder)])
        self.assertEqual(self.ui.fileList.items.paths, [str(file)])
        self.ui.fileList.selectAll()
        self.ui.removeSources.click()
        self.window.creation.add(batch)
        self.wait()
        self.assertEqual(self.ui.fileList.items.paths, [str(file)])
        switch.click()
        self.window.creation.add(batch)
        self.wait()
        self.assertEqual(self.ui.fileList.items.paths, [str(file)] * 3)
        self.assertEqual(self.ui.folderList.items.paths, [str(folder)] * 3)

    @unittest.skipUnless(os.name == "posix", "POSIX directory aliases")
    def test_deduplication_keeps_first_parent_spelling_and_separate_hardlink_names(self) -> None:
        folder = self.root / "folder"
        folder.mkdir()
        alias = self.root / "alias"
        alias.symlink_to(folder, target_is_directory=True)
        file = folder / "source"
        file.touch()
        hardlink = folder / "other"
        hardlink.hardlink_to(file)
        self.ui.deduplicateSources.click()
        first = alias / file.name
        self.assertTrue(self.drop_urls(self.ui.fileList.viewport(), [first]))
        self.window.creation.add([str(file), str(hardlink)])
        self.wait()
        self.assertEqual(self.ui.fileList.items.paths, [str(first), str(hardlink)])

    def test_paste_custom_name_and_conflict_dialog(self) -> None:
        page = self.window.single_page
        self.ui.tabs.setCurrentWidget(page)
        ui = page.ui
        source = self.root / "原始.txt"
        source.touch()
        out = self.root / "result"
        ui.destination.edit.setText(str(out))
        self.application.clipboard().setText(f'"{source}"')
        ui.paste.click()
        self.wait()
        self.assertEqual(ui.source.text(), str(source))
        ui.linkName.setText("alias.txt")
        ui.linkType.setCurrentIndex(ui.linkType.findData(LinkType.HARDLINK))
        self.assertFalse(ui.pathMode.isEnabled())
        ui.create.click()
        self.wait()
        alias = out / "alias.txt"
        self.assertTrue(alias.samefile(source))
        alias.unlink()
        alias.write_bytes(b"keep")
        timer = C.QTimer(self.window)
        def choose_overwrite() -> None:
            dialog = self.application.activeModalWidget()
            if isinstance(dialog, W.QMessageBox):
                for button in dialog.buttons():
                    if button.text() == "Overwrite":
                        button.click()
                        timer.stop()
                        return
        timer.timeout.connect(choose_overwrite)
        timer.start(10)
        ui.create.click()
        self.wait()
        self.assertFalse(timer.isActive())
        self.assertTrue(alias.samefile(source))
        self.assertEqual(ui.result.text(), f"Created: {alias}")
        self.assertFalse(self.warnings)

    def test_single_folder_drop_and_batch_state_are_independent(self) -> None:
        folder = self.root / "folder"
        folder.mkdir()
        self.window.creation.add([str(folder)] * 2)
        self.wait()
        page = self.window.single_page
        ui = page.ui
        self.ui.tabs.setCurrentWidget(page)
        self.assertFalse(self.drop_urls(ui.source, [folder, self.root]))
        self.assertTrue(self.drop_urls(ui.source, [folder]))
        self.assertEqual(ui.linkName.placeholderText(), folder.name)
        out = self.root / "output"
        ui.destination.edit.setText(str(out))
        ui.pathMode.setCurrentIndex(ui.pathMode.findData(TargetPathMode.RELATIVE))
        ui.linkName.setText("../invalid")
        ui.create.click()
        self.assertFalse(out.exists())
        self.assertIn("Invalid link name", self.warnings.pop()[0])
        ui.linkName.clear()
        ui.create.click()
        self.wait()
        self.assertTrue((out / folder.name).samefile(folder))
        self.assertEqual(os.readlink(out / folder.name), os.path.relpath(folder, out))
        self.assertTrue(ui.creationResults.isVisible())
        self.assertEqual(page.results.rows, [("Created", str(out / folder.name), f"Relative: {os.path.relpath(folder, out)}")])
        self.assertEqual(ui.creationResults.geometry().bottom(), ui.pageLayout.contentsRect().bottom())
        self.ui.tabs.setCurrentWidget(self.ui.createPage)
        self.assertEqual(self.ui.folderList.items.paths, [str(folder)] * 2)
        self.assertTrue(self.ui.folderType.isVisible())
        if os.name != "nt":
            self.assertEqual(self.ui.folderType.currentText(), "Symbolic link")
            self.assertFalse(self.ui.folderType.isEnabled())
        for layout, controls in ((self.ui.createActions, self.ui), (ui.actions, ui)):
            for control in (controls.pathMode, controls.pathModeLabel, controls.create):
                self.assertGreaterEqual(layout.indexOf(control), 0)
        self.assertFalse(self.ui.deduplicateSources.isChecked())
        self.assertFalse(self.ui.destination.path())

    def test_flat_and_recursive_previews_use_actual_contents(self) -> None:
        folder = self.root / "source"
        nested = folder / "nested"
        nested.mkdir(parents=True)
        original = nested / "sample.txt"
        original.touch()
        self.make_symlink("nested/sample.txt", folder / "skip")
        page = self.window.single_page
        self.ui.tabs.setCurrentWidget(page)
        ui = page.ui
        page.select_source(str(folder))
        self.wait()
        ui.mode.setCurrentIndex(ui.mode.findData(CreationMode.FLAT))
        self.wait()
        self.assertEqual(page.prepared.directories, [str(nested)])
        self.assertEqual(len(self.warnings), 1)
        ui.mode.setCurrentIndex(ui.mode.findData(CreationMode.RECURSIVE))
        self.wait()
        self.assertFalse(ui.folderType.isEnabled())
        self.assertTrue(ui.linkType.isEnabled())
        ui.linkType.setCurrentIndex(ui.linkType.findData(LinkType.HARDLINK))
        self.assertFalse(ui.pathMode.isEnabled())
        ui.linkType.setCurrentIndex(ui.linkType.findData(LinkType.SYMLINK))
        self.assertEqual(ui.pathModeLabel.text(), "Target path")
        ui.pathMode.setCurrentIndex(ui.pathMode.findData(TargetPathMode.RELATIVE))
        output = self.root / "mirror"
        ui.destination.edit.setText(str(output))
        ui.create.click()
        self.wait()
        linked = output / "nested/sample.txt"
        self.assertEqual(os.readlink(linked), os.path.relpath(original, linked.parent))
        self.assertEqual(page.results.rows[0][2], f"Relative: {os.readlink(linked)}")
        self.assertTrue(linked.samefile(original))
        self.assertFalse(os.path.lexists(output / "skip"))

    @unittest.skipUnless(os.name == "nt", "Windows drive-root symlink targets")
    def test_drive_root_targets_for_mixed_sources(self) -> None:
        file = self.root / "sample.txt"
        file.write_bytes(b"sample")
        folder = self.root / "folder"
        folder.mkdir()
        output = self.root / "links"
        self.window.creation.add([str(file), str(folder)])
        self.wait()
        self.assertIsNone(self.ui.createPage.findChild(W.QComboBox, "mode"))
        self.ui.fileType.setCurrentIndex(self.ui.fileType.findData(LinkType.HARDLINK))
        self.assertEqual(self.ui.pathModeLabel.text(), "Target path (folders)")
        self.ui.fileType.setCurrentIndex(self.ui.fileType.findData(LinkType.SYMLINK))
        self.assertEqual(self.ui.pathModeLabel.text(), "Target path (files and folders)")
        self.ui.pathMode.setCurrentIndex(self.ui.pathMode.findData(TargetPathMode.WIN_DRIVE_ROOT))
        self.ui.destination.edit.setText(str(output))
        self.ui.create.click()
        self.wait()
        for row, source in zip(self.window.creation.results.rows, (file, folder), strict=True):
            link = output / source.name
            self.assertEqual(os.readlink(link), os.path.splitdrive(str(source))[1])
            self.assertTrue(link.samefile(source))
            self.assertEqual(row, ("Created", str(link), f"Relative: {os.readlink(link)}"))

    def test_scan_remove_and_repair_selection(self) -> None:
        scan = self.window.scan_page
        self.ui.tabs.setCurrentWidget(scan)
        self.make_symlink("missing", self.root / "dangling")
        if os.name == "nt":
            self.make_symlink("folder", self.root / "wrong")
            (self.root / "folder").mkdir()
        scan.ui.root.edit.setText(str(self.root))
        scan.ui.scan.click()
        self.wait()
        scan.ui.filter.setCurrentIndex(scan.ui.filter.findData("Broken"))
        windows = os.name == "nt"
        broken = 2 if windows else 1
        self.assertEqual(scan.proxy.rowCount(), broken)
        self.assertEqual([self.ui.tabs.tabText(i) for i in range(self.ui.tabs.count())],
                         ["Create Links (Multiple)", "Create Links (Single)", "Scan and Repair Links"])
        document, = self.summaries
        summary = document.toPlainText()
        for field in (str(self.root), f"Files scanned: {broken}", f"Folders scanned: {int(windows)}",
                      f"Links found: {broken}", f"Broken targets: {broken}"):
            self.assertIn(field, summary)
        caption = "Repairable link type errors: 1"
        self.assertEqual(caption in summary, windows)
        counter = self.window.repairable_count
        self.assertEqual(counter.isVisible(), windows)
        if windows:
            self.assertEqual(counter.text(), caption)
            self.assertEqual(document.find(caption).charFormat().foreground().color(), theme_text_color("orange", scan))
            self.assertIn(theme_text_color("orange", counter).name(), counter.styleSheet())
        scan.ui.removeBroken.click()
        self.wait()
        self.assertFalse(os.path.lexists(self.root / "dangling"))
        self.assertEqual(scan.proxy.rowCount(), int(windows))
        if windows:
            scan.ui.repair.click()
            self.wait()
            self.assertFalse(scan.repairable)
            self.assertEqual(counter.text(), "Repairable link type errors: 0")
            self.assertTrue((self.root / "wrong").is_dir())
            self.assertEqual(os.readlink(self.root / "wrong"), "folder")
        self.assertTrue(scan.ui.repair.isHidden())
        self.assertEqual(scan.proxy.rowCount(), 0)
        self.assertFalse(self.warnings)

    def test_delete_all_confirms_full_scan_even_with_filter_and_selection(self) -> None:
        scan = self.window.scan_page
        self.ui.tabs.setCurrentWidget(scan)
        target = self.root / "keep.txt"
        target.touch()
        for name, dest in (("alias", target.name), ("chain", "alias"), ("broken", "missing")):
            self.make_symlink(dest, self.root / name)
        scan.ui.root.edit.setText(str(self.root))
        scan.ui.scan.click()
        self.wait()
        scan.ui.filter.setCurrentIndex(scan.ui.filter.findData("Broken"))
        scan.ui.results.selectRow(0)
        self.assertEqual(scan.ui.removeBroken.styleSheet(), button_stylesheet("red", scan.ui.removeBroken, tone="light"))
        with patch.object(self.window, "confirm", return_value=False) as confirm:
            scan.ui.deleteAll.click()
            self.assertIn("all 3 scanned", confirm.call_args.args[0])
            self.assertIn(str(self.root), confirm.call_args.args[0])
        self.assertEqual(len(scan.links), 3)
        scan.ui.deleteAll.click()
        self.wait()
        self.assertFalse(self.warnings)
        self.assertEqual(list(self.root.iterdir()), [target])
        self.assertFalse(scan.links)
        self.assertFalse(scan.ui.deleteAll.isVisible())

    def test_creation_result_text_styles(self) -> None:
        view = self.ui.creationResults
        model = self.window.creation.results
        model.replace([("Created", "link", "Relative: ../file"), ("Failed", "link", "Error")])
        delegate = view.itemDelegate()
        assert isinstance(delegate, W.QStyledItemDelegate)
        expected: tuple[tuple[int, TextColor, bool], ...] = ((0, "green", False), (1, "red", True))
        for row, color, bold in expected:
            option = W.QStyleOptionViewItem()
            option.initFrom(view)
            option.widget = view
            delegate.initStyleOption(option, model.index(row, 0))
            self.assertEqual(option.palette.color(G.QPalette.ColorRole.Text), theme_text_color(color, view))
            self.assertEqual(option.font.bold(), bold)
        option = W.QStyleOptionViewItem()
        option.initFrom(view)
        option.widget = view
        option.rect = C.QRect(0, 0, 200, 40)
        canvas = G.QImage(option.rect.size(), G.QImage.Format.Format_RGB32)
        for selected in (False, True):
            if selected:
                option.state |= W.QStyle.StateFlag.State_Selected
            canvas.fill(view.palette().base().color())
            painter = G.QPainter(canvas)
            delegate.paint(painter, option, model.index(0, 2))
            painter.end()
            blue = theme_text_color("blue", view).rgb()
            blue_pixels = [x for x in range(canvas.width()) if any(
                canvas.pixel(x, y) == blue for y in range(canvas.height()))]
            self.assertEqual(bool(blue_pixels), not selected)
            if blue_pixels:
                font = G.QFont(view.font())
                font.setBold(True)
                self.assertLess(max(blue_pixels), G.QFontMetrics(font).horizontalAdvance("Relative:") + 8)

    def test_scan_widths_fit_once_and_keep_dragged_widths_on_reload(self) -> None:
        scan = self.window.scan_page
        self.ui.tabs.setCurrentWidget(scan)
        self.application.processEvents()
        view = scan.ui.results
        header = view.horizontalHeader()
        links = [LinkInfo(str(self.root / "alias"), LinkType.SYMLINK, "missing", broken=True)]
        with patch.object(view, "resizeColumnToContents", wraps=view.resizeColumnToContents) as measure:
            scan.load(links)
            self.application.processEvents()
            self.assertEqual(measure.call_count, 3)
            self.assertTrue(all(header.sectionResizeMode(i) == W.QHeaderView.ResizeMode.Interactive for i in range(5)))
            edge = C.QPoint(header.sectionViewportPosition(1) + header.sectionSize(1) - 1, header.height() // 2)
            before = header.sectionSize(1)
            QtTest.QTest.mousePress(header.viewport(), C.Qt.MouseButton.LeftButton, pos=edge)
            QtTest.QTest.mouseMove(header.viewport(), edge + C.QPoint(30, 0))
            QtTest.QTest.mouseRelease(header.viewport(), C.Qt.MouseButton.LeftButton, pos=edge + C.QPoint(30, 0))
            self.assertGreater(header.sectionSize(1), before)
            widths = [header.sectionSize(i) for i in range(5)]
            scan.clear()
            scan.load(links)
            self.application.processEvents()
            self.assertEqual([header.sectionSize(i) for i in range(5)], widths)
            self.window.resize(self.window.width() + 150, self.window.height())
            QtTest.QTest.qWait(25)
            self.assertGreater(header.sectionSize(0), widths[0])
            self.assertEqual(header.sectionSize(1), widths[1])
            self.assertEqual(measure.call_count, 3)

    def test_result_menu_copy_reveal_and_confirmed_batch_delete(self) -> None:
        scan = self.window.scan_page
        self.ui.tabs.setCurrentWidget(scan)
        target = self.root / "target file"
        target.touch()
        alias = self.root / "alias"
        missing = self.root / "dangling"
        self.make_symlink(target.name, alias)
        self.make_symlink("missing", missing)
        scan.ui.root.edit.setText(str(self.root))
        scan.ui.scan.click()
        self.wait()
        self.assertEqual(self.window.broken_count.text(), "Broken targets: 1")
        rows = sorted(scan.table.rows)
        for index in range(scan.proxy.rowCount()):
            self.assert_target_color(index, "blue" if scan.proxy.index(index, 0).data() == str(alias) else "red")
        with patch.object(scan, "file_manager_available", True):
            actions = {a.text(): a for a in scan.result_menu(rows[:1]).actions() if not a.isSeparator()}
        actions["Copy source path"].trigger()
        self.wait()
        self.assertEqual(self.application.clipboard().text(), str(alias))
        actions["Copy relative dest path"].trigger()
        self.wait()
        self.assertEqual(self.application.clipboard().text(), target.name)
        actions["Copy absolute dest path"].trigger()
        self.wait()
        self.assertEqual(self.application.clipboard().text(), str(target))
        with patch("scan_view.System.reveal_file") as reveal:
            for key, path in (("Open source path", alias), ("Open dest path", target)):
                actions[key].trigger()
                reveal.assert_called_with(str(path), require_selection=True)
        scan.ui.results.selectAll()
        position = scan.ui.results.visualRect(scan.proxy.index(0, 2)).center()
        result_menu = scan.result_menu

        def close_after_opening(selected: list[tuple[str, ...]]) -> W.QMenu:
            menu = result_menu(selected)
            C.QTimer.singleShot(0, menu.close)
            return menu

        with patch.object(scan, "result_menu", side_effect=close_after_opening) as build:
            scan.show_menu(position)
            self.assertEqual(set(build.call_args.args[0]), set(rows))
        self.application.processEvents()
        multiple = {a.text(): a for a in scan.result_menu(rows).actions() if not a.isSeparator()}
        self.assertEqual({key for key, a in multiple.items() if a.isEnabled()}, {"Copy info", "Delete"})
        multiple["Copy info"].trigger()
        self.wait()
        for path in (alias, missing, target):
            self.assertIn(str(path), self.application.clipboard().text())
        with patch.object(self.window, "confirm", return_value=False) as confirm:
            multiple["Delete"].trigger()
            self.assertIn(str(missing), confirm.call_args.args[0])
        self.assertTrue(os.path.lexists(missing))
        multiple["Delete"].trigger()
        self.wait()
        self.assertFalse(os.path.lexists(alias))
        self.assertFalse(os.path.lexists(missing))
        self.assertTrue(target.is_file())
        self.assertEqual(self.window.broken_count.text(), "Broken targets: 0")

    @unittest.skipUnless(os.name == "nt", "Windows directory symlink and junction attributes")
    def test_directory_links_to_file_have_special_broken_status(self) -> None:
        import _winapi
        scan = self.window.scan_page
        self.ui.tabs.setCurrentWidget(scan)
        target = self.root / "retargeted"
        target.mkdir()
        folder_link = self.root / "dirlink"
        try:
            folder_link.symlink_to(target, target_is_directory=True)
        except OSError as exc:
            if exc.winerror == 1314:
                self.skipTest("Creating symbolic links requires Developer Mode or elevation.")
            raise
        _winapi.CreateJunction(str(target), str(self.root / "junction"))
        extra = self.root / "extra junction"
        _winapi.CreateJunction(str(target), str(extra))
        target.rmdir()
        target.write_bytes(b"keep")
        scan.ui.root.edit.setText(str(self.root))
        scan.ui.scan.click()
        self.wait()
        scan.ui.filter.setCurrentIndex(scan.ui.filter.findData("Broken"))
        self.assertEqual(self.window.repairable_count.text(), "Repairable link type errors: 3")
        scan.delete_selected([scan.links[str(extra)][1]])
        self.wait()
        self.assertEqual(self.window.repairable_count.text(), "Repairable link type errors: 2")
        self.assertEqual(scan.proxy.rowCount(), 2)
        self.assertEqual(self.window.broken_count.text(), "Broken targets: 2")
        for row in range(2):
            index = scan.proxy.index(row, 4)
            self.assertEqual(index.data(), "Broken (directory link to file, auto-repairable)")
            delegate = scan.ui.results.itemDelegateForColumn(4)
            assert isinstance(delegate, W.QStyledItemDelegate)
            option = W.QStyleOptionViewItem()
            option.initFrom(scan.ui.results)
            delegate.initStyleOption(option, index)
            self.assertTrue(option.font.bold())
            self.assertEqual(option.palette.color(G.QPalette.ColorRole.Text), theme_text_color("orange", scan.ui.results))
            self.assert_target_color(row, "orange")
        scan.ui.repair.click()
        self.wait()
        self.assertEqual(target.read_bytes(), b"keep")
        self.assertTrue(folder_link.samefile(target))
        self.assertTrue((self.root / "junction").samefile(target))
        self.assertEqual(scan.proxy.rowCount(), 0)
        self.assertEqual(self.window.broken_count.text(), "Broken targets: 0")

    def test_hardlink_delete_updates_other_names(self) -> None:
        scan = self.window.scan_page
        self.ui.tabs.setCurrentWidget(scan)
        original = self.root / "original"
        original.write_bytes(b"keep")
        for name in ("a", "b"):
            os.link(original, self.root / name)
        scan.ui.root.edit.setText(str(self.root))
        scan.ui.scan.click()
        self.wait()
        for name, count in (("a", "2"), ("b", "1")):
            chosen = [row for row in scan.table.rows if row[0] == str(self.root / name)]
            actions = {a.text(): a for a in scan.result_menu(chosen).actions()}
            self.assertNotIn("Copy dest path", actions)
            actions["Delete"].trigger()
            self.wait()
            row = next(row for row in scan.table.rows if row[0] == str(original))
            self.assertEqual(row[3], count)
        self.assertEqual(row[-1], "No longer hard-linked")
        self.assertEqual(original.read_bytes(), b"keep")

    def test_cycle_status_and_counts_after_fixing_one_member(self) -> None:
        page = self.window.scan_page
        self.ui.tabs.setCurrentWidget(page)
        self.make_symlink("b", self.root / "a")
        self.make_symlink("a", self.root / "b")
        target = self.root / "target"
        target.touch()
        page.ui.root.edit.setText(str(self.root))
        page.ui.scan.click()
        self.wait()
        self.assertEqual([row[-1] for row in page.table.rows], ["Broken (link cycle)"] * 2)
        self.assertEqual(page.broken_count, 2)
        link = page.links[str(self.root / "a")][1]
        page.change_links([link], "retarget", destination=str(target), relative=True)
        self.wait()
        self.assertFalse(self.warnings)
        self.assertEqual(page.broken_count, 0)
        self.assertEqual({row[-1] for row in page.table.rows}, {"Repaired", "Found"})

    def test_try_fix_selects_file_or_folder_and_controls_target_spelling(self) -> None:
        page = self.window.scan_page
        self.ui.tabs.setCurrentWidget(page)
        alias = self.root / "alias"
        file = self.root / "real file"
        folder = self.root / "real folder"
        file.touch()
        folder.mkdir()
        for destination, relative in ((file, True), (folder, False)):
            self.make_symlink("missing", alias)
            page.ui.root.edit.setText(str(self.root))
            page.ui.scan.click()
            self.wait()
            menu = page.result_menu(page.table.rows)
            action = next(a for a in menu.actions() if a.text() == "Try fix…")
            def choose() -> None:
                dialog = self.application.activeModalWidget()
                assert isinstance(dialog, RetargetDialog)
                if destination.is_dir():
                    with patch.object(W.QFileDialog, "getExistingDirectory", return_value=str(destination)):
                        dialog.browse(True)
                else:
                    with patch.object(W.QFileDialog, "getOpenFileName", return_value=(str(destination), "")):
                        dialog.browse(False)
                dialog.relative.setChecked(relative)
                dialog.accept()
            C.QTimer.singleShot(0, choose)
            action.trigger()
            self.wait()
            self.assertEqual(page.table.rows[0][-1], "Repaired")
            self.assertEqual(self.window.broken_count.text(), "Broken targets: 0")
            self.assertTrue(alias.samefile(destination))
            self.assertEqual(os.path.isabs(os.readlink(alias)), not relative)
            if relative:
                self.assertEqual(os.readlink(alias), destination.name)
            if os.name == "nt" and destination.is_dir():
                os.rmdir(alias)
            else:
                alias.unlink()
        self.assertFalse(self.warnings)

    def test_posix_scan_hides_windows_options_and_unavailable_file_manager(self) -> None:
        from scan_view import ScanPage
        with patch("scan_view.os", wraps=os) as platform_os:
            platform_os.name = "posix"
            page = ScanPage(self.window)
            self.assertEqual(page.ui.filter.count(), 2)
            self.assertTrue(page.ui.repair.isHidden())
            summaries = []
            with patch.object(W.QMessageBox, "exec", lambda box: summaries.append(box.text())):
                page.show_summary(str(self.root), ScanCounts())
            self.assertNotIn("Repairable link type errors", summaries[0])
            path = str(self.root / "dangling")
            page.load([LinkInfo(path, LinkType.SYMLINK, "../missing", broken=True)])
            actions = {action.text() for action in page.result_menu(page.table.rows).actions()}
            self.assertIn("Try fix…", actions)
            self.assertIn("Copy relative dest path", actions)
            self.assertNotIn("Open source path", actions)
            self.assertNotIn("Open dest path", actions)

    def test_flat_creation_and_failed_source_retry(self) -> None:
        folder = self.root / "source"
        (folder / "subdir").mkdir(parents=True)
        (folder / "file.txt").touch()
        page = self.window.single_page
        self.ui.tabs.setCurrentWidget(page)
        page.select_source(str(folder))
        self.wait()
        page.ui.mode.setCurrentIndex(page.ui.mode.findData(CreationMode.FLAT))
        self.wait()
        page.ui.linkType.setCurrentIndex(page.ui.linkType.findData(LinkType.HARDLINK))
        if os.name == "nt":
            page.ui.folderType.setCurrentIndex(page.ui.folderType.findData(LinkType.JUNCTION))
        out = self.root / "flat"
        page.ui.destination.edit.setText(str(out))
        page.ui.create.click()
        self.wait()
        self.assertTrue((out / "file.txt").samefile(folder / "file.txt"))
        self.assertTrue((out / "subdir").samefile(folder / "subdir"))
        self.ui.tabs.setCurrentWidget(self.ui.createPage)
        self.ui.destination.edit.setText(str(out))
        files = [self.root / name for name in ("first.txt", "second.txt")]
        for file in files:
            file.touch()
        self.window.creation.add([str(self.root / "*.txt")], patterns=True)
        self.wait()
        self.ui.fileType.setCurrentIndex(self.ui.fileType.findData(LinkType.HARDLINK))
        files[0].unlink()
        self.ui.create.click()
        self.wait()
        self.assertEqual(self.ui.fileList.items.paths, [str(files[0])])
        self.assertTrue((out / files[1].name).samefile(files[1]))
        self.assertEqual([row[0] for row in self.window.creation.results.rows], ["Failed", "Created"])

    def test_stopping_a_job_restores_controls(self) -> None:
        started = Event()
        done = []

        def work(job: Job) -> str:
            started.set()
            deadline = monotonic() + 3
            while not job.isInterruptionRequested() and monotonic() < deadline:
                C.QThread.msleep(2)
            return "partial"

        self.window.start_job("Working", work, done.append, keep_partial=True)
        self.assertTrue(started.wait(2))
        self.assertFalse(self.ui.tabs.isEnabled())
        self.window.stop_button.click()
        self.wait()
        self.assertEqual(done, ["partial"])
        self.assertTrue(self.ui.tabs.isEnabled())
        self.assertIn("Stopped", self.ui.statusbar.currentMessage())

    def test_close_cancels_pending_overwrite(self) -> None:
        decisions = []
        prompts_still_open = []
        timer = C.QTimer(self.window)

        def close_at_prompt() -> None:
            dialog = self.window.conflict_dialog
            if dialog is not None:
                timer.stop()
                self.window.close()
                prompts_still_open.append(dialog.isVisible())
                if dialog.isVisible():
                    dialog.reject()

        timer.timeout.connect(close_at_prompt)
        timer.start(10)
        self.window.start_job("Creating", lambda job: decisions.append(job.choose_conflict("existing")), lambda _: None)
        self.wait()
        self.assertFalse(self.window.isVisible())
        self.assertEqual(prompts_still_open, [False])
        self.assertEqual(decisions, [ConflictAction.SKIP_ALL])
