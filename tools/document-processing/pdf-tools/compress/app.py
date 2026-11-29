"""Batch file list and sequential jobs for the PDF compressor."""

from collections import deque
from enum import IntEnum
import os
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from utils import *
from utils.qt_styles import set_button_style
from utils.qt_widgets import configure_qt_application
from ..common.file_actions import select_pdf_path
from ..common.file_drop import FileDropFilter
from ..common.jobs import JobRunner
from ..common.preferences import dialog_directory, remember_directory
from ..common.protocol import Json
from .destinations import ConflictAction, ask_conflict, choose_destinations, renamed_output
from .ui_mainwindow import Ui_CompressorWindow


class Column(IntEnum):
    FILE = 0
    ORIGINAL = 1
    OUTPUT = 2
    RATIO = 3
    DPI = 4
    STATUS = 5


class CompressorWindow(QtWidgets.QWidget):
    """Keep only paths and display results in the GUI; isolate PDF work per request."""

    def __init__(self, entry: Path) -> None:
        super().__init__()
        self.ui = ui = Ui_CompressorWindow()
        ui.setupUi(self)
        self.runner = JobRunner(entry, self)
        self.rows: dict[Path, QtWidgets.QTreeWidgetItem] = {}
        self.queue: deque[Path] = deque()
        self.destinations: dict[Path, Path] = {}
        self.conflict_action: ConflictAction | None = None
        self.overwrite = False
        self.current: Path | None = None
        self.operation = ""
        self.passwords: dict[Path, str] = {}
        self.last_directory: Path | None = None
        set_button_style(ui.compress_selected, "blue", tone="dark")
        ui.controls.bind_runner(self.runner, progress_bar=ui.progress)
        ui.controls.stop_button.clicked.connect(lambda: self.queue.clear())
        self.runner.progress.connect(self._progress)
        self.runner.controlStatus.connect(ui.activity.setText)
        self.runner.completed.connect(self._completed)
        ui.dpi.setRange(1, 9600)
        ui.dpi.setValue(200)
        ui.quality.setRange(1, 100)
        ui.quality.setValue(80)
        ui.deduplicate.setChecked(True)
        header = ui.files.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(Column.FILE, QtWidgets.QHeaderView.ResizeMode.Stretch)
        ui.files.itemChanged.connect(self._item_changed)
        ui.files.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        ui.files.customContextMenuRequested.connect(self._context_menu)
        ui.add.clicked.connect(self._choose)
        ui.select_all.clicked.connect(lambda: self._check_all(QtCore.Qt.CheckState.Checked))
        ui.deselect_all.clicked.connect(lambda: self._check_all(QtCore.Qt.CheckState.Unchecked))
        ui.remove.clicked.connect(lambda: self._remove(self._selected()))
        ui.remove_all.clicked.connect(lambda: self._remove(list(self.rows)))
        ui.scan.clicked.connect(lambda: self._start("scan"))
        ui.compress_selected.clicked.connect(lambda: self._start("export", self._selected()))
        ui.compress.clicked.connect(lambda: self._start("export"))
        self.drop_filter = FileDropFilter(self, self.add_path, lambda: self.current is None,
                                          suffixes=(".pdf",), multiple=True)
        self._refresh()

    def _choose(self) -> None:
        files, _ = QtWidgets.QFileDialog.getOpenFileNames(self, "Add PDFs", dialog_directory(self, "open-pdf"),
                                                         "PDF files (*.pdf *.PDF)")
        for name in files:
            self.add_path(Path(name))

    def add_path(self, path: Path) -> None:
        """Queue a file without opening it or scanning its images."""
        try:
            path = path.resolve(strict=True)
            if path in self.rows:
                return
            if path.suffix.lower() != ".pdf" or not path.is_file():
                raise ValueError(f"Expected a PDF file: {path}")
            size = path.stat().st_size
        except (OSError, ValueError) as exc:
            QtWidgets.QMessageBox.warning(self, "Cannot add PDF", str(exc))
            return
        row = QtWidgets.QTreeWidgetItem([path.name, Console.format_size(size), "", "", "Not checked", "Ready"])
        row.setCheckState(Column.FILE, QtCore.Qt.CheckState.Unchecked)
        row.setToolTip(Column.FILE, str(path))
        self.rows[path] = row
        self.ui.files.addTopLevelItem(row)
        if path.parent != self.last_directory:
            remember_directory(self, "open-pdf", path)
            self.last_directory = path.parent
        self._refresh()

    def _selected(self) -> list[Path]:
        return [path for path, row in self.rows.items() if row.checkState(Column.FILE) == QtCore.Qt.CheckState.Checked]

    def _item_changed(self, _item: QtWidgets.QTreeWidgetItem, column: int) -> None:
        if column == Column.FILE:
            self._refresh()

    def _check_all(self, state: QtCore.Qt.CheckState) -> None:
        with QtCore.QSignalBlocker(self.ui.files):
            for row in self.rows.values():
                row.setCheckState(Column.FILE, state)
        self._refresh()

    def _remove(self, paths: list[Path]) -> None:
        for path in paths:
            item = self.rows.pop(path)
            self.passwords.pop(path, None)
            self.ui.files.takeTopLevelItem(self.ui.files.indexOfTopLevelItem(item))
        self._refresh()

    def _context_menu(self, point: QtCore.QPoint) -> None:
        if self.current is not None or not self.rows:
            return
        files = self.ui.files
        item = files.itemAt(point)
        source = next((path for path, row in self.rows.items() if row is item), None)
        output = item.toolTip(Column.OUTPUT) if item is not None else ""
        selected = self._selected()
        targets = selected or ([source] if source is not None else [])
        menu = QtWidgets.QMenu(self)
        this_file = len(targets) == 1 and self.rows[targets[0]] is item
        compress = menu.addAction("Compress this" if this_file else "Compress selected")
        remove = menu.addAction("Remove")
        remove_all = menu.addAction("Remove all")
        menu.addSeparator()
        original = menu.addAction("Open original")
        compressed = menu.addAction("Open compressed")
        original.setEnabled(source is not None and QtCore.QFileInfo(str(source)).isFile())
        compressed.setEnabled(bool(output) and QtCore.QFileInfo(output).isFile())
        menu.addSeparator()
        copy_original = menu.addAction("Copy original path")
        copy_compressed = menu.addAction("Copy compressed path")
        saved_paths = [self.rows[path].toolTip(Column.OUTPUT) for path in targets]
        saved_paths = [path for path in saved_paths if path and QtCore.QFileInfo(path).isFile()]
        copy_original.setEnabled(bool(targets))
        copy_compressed.setEnabled(bool(saved_paths))
        compress.setEnabled(bool(targets))
        remove.setEnabled(bool(selected))
        action = menu.exec(files.viewport().mapToGlobal(point))
        menu.deleteLater()
        if action is compress:
            self._start("export", targets)
        elif action is remove:
            self._remove(selected)
        elif action is remove_all:
            self._remove(list(self.rows))
        elif action is copy_original:
            QtWidgets.QApplication.clipboard().setText("\n".join(map(str, targets)))
        elif action is copy_compressed:
            QtWidgets.QApplication.clipboard().setText("\n".join(saved_paths))
        elif action is original or action is compressed:
            filename = str(source) if action is original else output
            if not QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(filename)):
                QtWidgets.QMessageBox.warning(self, "Cannot open PDF", f"Could not open {filename} in the default viewer.")

    def _refresh(self) -> None:
        idle = self.current is None
        ui = self.ui
        ui.add.setEnabled(idle)
        selected_count = len(self._selected())
        has_selection = idle and selected_count > 0
        ui.select_all.setEnabled(idle and selected_count < len(self.rows))
        ui.deselect_all.setEnabled(has_selection)
        ui.remove.setEnabled(has_selection)
        ui.compress_selected.setEnabled(has_selection)
        for widget in (ui.scan, ui.compress, ui.remove_all):
            widget.setEnabled(idle and bool(self.rows))
        for widget in (ui.dpi, ui.quality, ui.jpeg_for_lossless, ui.compress_non_images, ui.deduplicate):
            widget.setEnabled(idle)

    def _start(self, operation: str, paths: list[Path] | None = None) -> None:
        if self.current is not None:
            return
        if paths is None:
            paths = (self._selected() if operation == "scan" else []) or list(self.rows)
        if not paths:
            return
        self.destinations = choose_destinations(self, paths) if operation == "export" else {}
        if operation == "export" and not self.destinations:
            return
        self.conflict_action = None
        self.operation = operation
        self.queue = deque(paths)
        self._next()

    def _prepare_output(self, path: Path) -> bool:
        output = self.destinations[path]
        self.overwrite = False
        multiple = len(self.destinations) > 1
        while os.path.lexists(output):
            action = self.conflict_action
            if action not in (ConflictAction.RENAME, ConflictAction.SKIP):
                can_replace = output.is_file() and not any(source.exists() and source.samefile(output)
                                                           for source in self.rows)
                if action is None or not can_replace:
                    action, remember = ask_conflict(self, path, output, can_replace=can_replace, multiple=multiple)
                    if remember:
                        self.conflict_action = action
            if action == ConflictAction.SKIP:
                return False
            if action == ConflictAction.REPLACE:
                self.overwrite = True
                break
            output = renamed_output(output)
            if not multiple:
                chosen = select_pdf_path(self, output)
                if chosen is None:
                    return False
                output = chosen
                remember_directory(self, "save-pdf", output)
        self.destinations[path] = output
        return True

    def _next(self) -> None:
        while self.queue:
            self.current = path = self.queue.popleft()
            self._refresh()
            if self.operation == "export":
                row = self.rows[path]
                row.setToolTip(Column.STATUS, "")
                try:
                    if not self._prepare_output(path):
                        row.setText(Column.STATUS, "Skipped")
                        continue
                except (OSError, ValueError) as exc:
                    row.setText(Column.STATUS, "Failed")
                    row.setToolTip(Column.STATUS, str(exc))
                    continue
            self._submit()
            return
        self.current = None
        self._refresh()
        self.ui.activity.clear()

    def _submit(self) -> None:
        path = self.current
        if path is None:
            return
        self.rows[path].setText(Column.STATUS, "Scanning…" if self.operation == "scan" else "Compressing…")
        self.rows[path].setToolTip(Column.STATUS, "")
        self.ui.activity.setText("Starting…")
        self.runner.start({"operation": self.operation, "path": str(path), "password": self.passwords.get(path, ""),
                           "output": str(self.destinations.get(path, "")), "overwrite": self.overwrite,
                           "dpi": self.ui.dpi.value(),
                           "quality": self.ui.quality.value(), "deduplicate": self.ui.deduplicate.isChecked(),
                           "jpeg_for_lossless": self.ui.jpeg_for_lossless.isChecked(),
                           "compress_non_images": self.ui.compress_non_images.isChecked()})

    def _progress(self, message: dict[str, Json]) -> None:
        stage = str(message.get("stage", ""))
        if isinstance(message.get("total"), int):
            stage += f" {message['done']}/{message['total']}"
        self.ui.activity.setText(stage)

    def _completed(self, reply: dict[str, Json]) -> None:
        path = self.current
        if path is None:
            return
        row = self.rows[path]
        kind = reply["kind"]
        size = reply.get("size")
        if isinstance(size, int):
            row.setText(Column.ORIGINAL, Console.format_size(size))
        if kind == "collision":
            self.queue.appendleft(path)
            self._next()
            return
        if kind == "password":
            prompt = "Try the opening password again" if path in self.passwords else "Opening password"
            password, accepted = QtWidgets.QInputDialog.getText(self, "Protected PDF", f"{prompt} for {path.name}",
                                                                 QtWidgets.QLineEdit.EchoMode.Password)
            if accepted:
                self.passwords[path] = password
                self._submit()
                return
            self.passwords.pop(path, None)
            status = "Skipped"
        elif kind == "scanned":
            dpi = reply["dpi"]
            row.setText(Column.DPI, f"{dpi:,.1f}" if isinstance(dpi, (float, int)) else "No images")
            status = "Scanned"
        elif kind == "exported":
            compressed = reply["compressed"]
            assert isinstance(compressed, int) and isinstance(size, int)
            output = str(reply["output"])
            if self.overwrite:
                for previous in self.rows.values():
                    prior_output = previous.toolTip(Column.OUTPUT)
                    if previous is not row and prior_output and Path(prior_output) == Path(output):
                        previous.setText(Column.STATUS, "Output replaced")
                        previous.setToolTip(Column.STATUS, output)
                        for column in (Column.OUTPUT, Column.RATIO):
                            previous.setText(column, "")
                            previous.setToolTip(column, "")
            row.setText(Column.OUTPUT, Console.format_size(compressed))
            row.setToolTip(Column.OUTPUT, output)
            row.setText(Column.RATIO, f"{compressed / size:.1%}")
            status = "Saved"
            row.setToolTip(Column.STATUS, f"{output}\nImages rewritten: {reply['rewritten']} · Duplicates merged: {reply['merged']}")
        elif kind == "unchanged":
            status = "No size reduction"
        elif kind == "cancelled":
            self.queue.clear()
            status = "Stopped"
        else:
            status = "Failed"
            row.setToolTip(Column.STATUS, str(reply.get("message", "Unknown error")))
        row.setText(Column.STATUS, status)
        self._next()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        """Keep staged output under worker control until an active job stops."""
        if self.current is not None:
            self.ui.activity.setText("Stop the batch before closing.")
            event.ignore()
            return
        self.runner.shutdown()
        event.accept()


def main(entry: Path, sources: list[Path]) -> int:
    """Open a batch window and add optional command-line paths."""
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    assert isinstance(application, QtWidgets.QApplication)
    configure_qt_application(application)
    window = CompressorWindow(entry)
    window.show()
    for path in sources:
        window.add_path(path)
    return application.exec()
