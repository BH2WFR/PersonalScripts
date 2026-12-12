"""Shared file list, destination dialogs and sequential jobs for PDF batch tools."""

from collections import deque
from collections.abc import Iterable
from enum import IntEnum
import os
from pathlib import Path
from stat import S_ISREG

from PySide6 import QtCore, QtGui, QtWidgets

from utils import *
from utils.qt_button_icons import ButtonIcon
from utils.gui_colors import TextColor
from utils.qt_styles import on_theme_change, set_button_style, theme_text_color
from utils.qt_widgets import configure_qt_application
from .batch_destinations import ConflictAction, ask_conflict, choose_destinations, renamed_output
from .file_actions import select_pdf_path
from utils.qt_file_drops import FileDropFilter
from .jobs import JobRunner
from .preferences import dialog_directory, remember_directory
from .protocol import Json, Overwrite, REPLACE_SOURCE
from .ui_batch_window import Ui_BatchWindow


class Column(IntEnum):
    FILE = 0
    ORIGINAL = 1
    OUTPUT = 2


class BatchWindow(QtWidgets.QWidget):
    """Own common batch actions. Subclasses bind tool-specific columns and worker results."""

    verb: str
    suffix: str
    working: str
    status_column: int
    extra_output_columns: tuple[int, ...] = ()
    inspect_on_add = False

    def __init__(self, entry: Path) -> None:
        super().__init__()
        self.ui = ui = Ui_BatchWindow()
        ui.setupUi(self)
        ButtonIcon.ADD.apply_to(ui.add)
        ButtonIcon.REMOVE.apply_to(ui.remove, ui.remove_all)
        ButtonIcon.SELECT_ALL.apply_to(ui.select_all)
        self.runner = JobRunner(entry, self)
        self.rows: dict[Path, QtWidgets.QTreeWidgetItem] = {}
        self.pending_items: list[QtWidgets.QTreeWidgetItem] = []
        self.queue: deque[Path] = deque()
        self.destinations: dict[Path, Path] = {}
        self.conflict_action: ConflictAction | None = None
        self.overwrite: Overwrite = False
        self._processed_output = False
        self.current: Path | None = None
        self.operation = ""
        self.passwords: dict[Path, str] = {}
        self.last_directory: Path | None = None
        self.text_colors: dict[int, dict[str, TextColor]] = {
            self.status_column: {"Saved": "green", "Scanned": "green", "Failed": "red", "Skipped": "gray",
                                 "No changes needed": "gray", "No size reduction": "gray"},
        }
        self._configure()
        on_theme_change(ui.files, self._refresh_text_colors)
        set_button_style(ui.export_selected, "blue", tone="dark")
        ui.controls.bind_runner(self.runner, progress_bar=ui.progress)
        ui.controls.stop_button.clicked.connect(lambda: self.queue.clear())
        self.runner.progress.connect(self._progress)
        self.runner.controlStatus.connect(ui.activity.setText)
        self.runner.completed.connect(self._completed)
        header = ui.files.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        for column in range(1, header.count()):
            if not header.isSectionHidden(column):
                header.resizeSection(column, max(header.sectionSizeHint(column), header.defaultSectionSize()))
        header.installEventFilter(self)
        header.sectionResized.connect(self._keep_file_widest)
        ui.files.itemChanged.connect(self._item_changed)
        ui.files.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        ui.files.customContextMenuRequested.connect(self._context_menu)
        ui.add.clicked.connect(self._choose)
        ui.select_all.clicked.connect(lambda: self._check_all(QtCore.Qt.CheckState.Checked))
        ui.deselect_all.clicked.connect(lambda: self._check_all(QtCore.Qt.CheckState.Unchecked))
        ui.remove.clicked.connect(lambda: self._remove(self._selected()))
        ui.remove_all.clicked.connect(lambda: self._remove(list(self.rows)))
        ui.scan.clicked.connect(lambda: self._start("scan"))
        ui.export_selected.clicked.connect(lambda: self._start("export", self._selected()))
        ui.export_all.clicked.connect(lambda: self._start("export"))
        self.drop_filter = FileDropFilter(self, self.add_path, lambda: self.current is None,
                                          suffixes=(".pdf",), open_batch=self.add_paths)
        self._refresh()

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """Give the File column the remaining width when the list grows or shrinks."""
        if (isinstance(event, QtGui.QResizeEvent) and watched is self.ui.files.header()
                and event.size().width() != event.oldSize().width()):
            header = self.ui.files.header()
            others = [header.sectionSize(i) for i in range(1, header.count())]
            header.resizeSection(Column.FILE, max(event.size().width() - sum(others), max(others) + 1))
        return super().eventFilter(watched, event)

    def _keep_file_widest(self) -> None:
        header = self.ui.files.header()
        widest = max(header.sectionSize(column) for column in range(1, header.count()))
        if header.sectionSize(Column.FILE) <= widest:
            header.resizeSection(Column.FILE, widest + 1)

    def _choose(self) -> None:
        files, _ = QtWidgets.QFileDialog.getOpenFileNames(self, "Add PDFs", dialog_directory(self, "open-pdf"),
                                                         "PDF files (*.pdf *.PDF)")
        self.add_paths(Path(name) for name in files)

    def add_path(self, path: Path) -> None:
        """Add a single PDF through the batch import path."""
        self.add_paths([path])

    def add_paths(self, paths: Iterable[Path]) -> None:
        """Prepare detached rows and insert them together after any initial inspection."""
        if self.current is not None and not self.pending_items:
            return
        added: list[Path] = []
        errors: list[str] = []
        for path in paths:
            try:
                path = path.resolve(strict=True)
                if path in self.rows:
                    continue
                stat = path.stat()
                if path.suffix.lower() != ".pdf" or not S_ISREG(stat.st_mode):
                    raise ValueError(f"Expected a PDF file: {path}")
            except (OSError, ValueError) as exc:
                errors.append(str(exc))
                continue
            row = QtWidgets.QTreeWidgetItem([path.name, Console.format_size(stat.st_size)])
            row.setText(self.status_column, "Ready")
            row.setCheckState(Column.FILE, QtCore.Qt.CheckState.Unchecked)
            row.setToolTip(Column.FILE, str(path))
            self._initialize_row(row)
            self.rows[path] = row
            self.pending_items.append(row)
            added.append(path)
        if added:
            last = added[-1]
            if last.parent != self.last_directory:
                remember_directory(self, "open-pdf", last)
                self.last_directory = last.parent
            if self.inspect_on_add:
                if self.current is None:
                    self._start("scan", added)
                else:
                    self.queue.extend(added)
            else:
                self._insert_pending_items()
                self._refresh()
        if errors:
            QtWidgets.QMessageBox.warning(self, "Cannot add PDF", "\n".join(errors))

    def _insert_pending_items(self) -> None:
        if self.pending_items:
            self.ui.files.addTopLevelItems(self.pending_items)
            self.pending_items.clear()

    def _selected(self) -> list[Path]:
        return [path for path, row in self.rows.items() if row.checkState(Column.FILE) == QtCore.Qt.CheckState.Checked]

    def _item_changed(self, _item: QtWidgets.QTreeWidgetItem, column: int) -> None:
        if column == Column.FILE:
            self._refresh()

    def _apply_text_color(self, row: QtWidgets.QTreeWidgetItem, column: int) -> None:
        color = self.text_colors[column].get(row.text(column))
        brush = QtGui.QBrush(theme_text_color(color, self.ui.files)) if color else QtGui.QBrush()
        row.setForeground(column, brush)

    def _set_cell_text(self, row: QtWidgets.QTreeWidgetItem, column: int, text: str) -> None:
        """Update a color-coded cell and restore its native brush for neutral states."""
        row.setText(column, text)
        self._apply_text_color(row, column)

    def _refresh_text_colors(self) -> None:
        for row in self.rows.values():
            for column in self.text_colors:
                self._apply_text_color(row, column)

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
        process = menu.addAction(f"{self.verb} this" if this_file else f"{self.verb} selected")
        remove = menu.addAction("Remove")
        remove_all = menu.addAction("Remove all")
        menu.addSeparator()
        original = menu.addAction("Open original")
        saved = menu.addAction(f"Open {self.suffix}")
        original.setEnabled(source is not None and QtCore.QFileInfo(str(source)).isFile())
        saved.setEnabled(bool(output) and QtCore.QFileInfo(output).isFile())
        menu.addSeparator()
        copy_original = menu.addAction("Copy original path")
        copy_saved = menu.addAction(f"Copy {self.suffix} path")
        saved_paths = [self.rows[path].toolTip(Column.OUTPUT) for path in targets]
        saved_paths = [path for path in saved_paths if path and QtCore.QFileInfo(path).isFile()]
        copy_original.setEnabled(bool(targets))
        copy_saved.setEnabled(bool(saved_paths))
        process.setEnabled(bool(targets))
        remove.setEnabled(bool(selected))
        action = menu.exec(files.viewport().mapToGlobal(point))
        menu.deleteLater()
        if action is process:
            self._start("export", targets)
        elif action is remove:
            self._remove(selected)
        elif action is remove_all:
            self._remove(list(self.rows))
        elif action is copy_original:
            QtWidgets.QApplication.clipboard().setText("\n".join(map(str, targets)))
        elif action is copy_saved:
            QtWidgets.QApplication.clipboard().setText("\n".join(saved_paths))
        elif action is original or action is saved:
            filename = str(source) if action is original else output
            if not QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(filename)):
                QtWidgets.QMessageBox.warning(self, "Cannot open PDF", f"Could not open {filename} in the default viewer.")

    def _refresh(self) -> None:
        idle = self.current is None
        ui = self.ui
        ui.add.setEnabled(idle)
        selected_count = len(self._selected()) if idle else 0
        has_selection = idle and selected_count > 0
        ui.select_all.setEnabled(idle and selected_count < len(self.rows))
        ui.deselect_all.setEnabled(has_selection)
        ui.remove.setEnabled(has_selection)
        ui.export_selected.setEnabled(has_selection)
        for widget in (ui.scan, ui.export_all, ui.remove_all):
            widget.setEnabled(idle and bool(self.rows))
        ui.settingsToolbar.setEnabled(idle)
        ui.optionsToolbar.setEnabled(idle)

    def _start(self, operation: str, paths: list[Path] | None = None) -> None:
        if self.current is not None:
            return
        if paths is None:
            paths = (self._selected() if operation == "scan" else []) or list(self.rows)
        if not paths:
            return
        pending = self._export_paths(paths) if operation == "export" else paths
        if not pending:
            return
        self.destinations = choose_destinations(self, paths, self.suffix) if operation == "export" else {}
        if operation == "export" and not self.destinations:
            return
        self.conflict_action = None
        self._processed_output = False
        self.operation = operation
        self.queue = deque(pending)
        self._next()

    def _prepare_output(self, path: Path) -> bool:
        output = self.destinations[path]
        self.overwrite = False
        multiple = len(self.destinations) > 1
        while os.path.lexists(output):
            action = self.conflict_action
            if action not in (ConflictAction.RENAME, ConflictAction.SKIP):
                original = output.is_file() and path.samefile(output)
                can_replace = output.is_file() and not any(source != path and source.exists() and source.samefile(output)
                                                           for source in self.rows)
                if multiple and can_replace:
                    can_replace = not any(other != path and dest.is_file() and dest.samefile(output)
                                          for other, dest in self.destinations.items())
                if action is None or not can_replace or original:
                    action, remember = ask_conflict(self, path, output, can_replace=can_replace, multiple=multiple,
                                                   original=original)
                    if remember:
                        self.conflict_action = action
            if action == ConflictAction.SKIP:
                return False
            if action == ConflictAction.REPLACE:
                self.overwrite = REPLACE_SOURCE if path.samefile(output) else True
                break
            reserved = tuple(dest for other, dest in self.destinations.items() if other != path)
            output = renamed_output(output, self.suffix, reserved)
            if not multiple:
                chosen = select_pdf_path(self, output)
                if chosen is None:
                    return False
                output = chosen
                remember_directory(self, "save-pdf", output)
        self.destinations[path] = output
        return True

    def _next(self) -> None:
        starting = self.current is None
        while self.queue:
            self.current = path = self.queue.popleft()
            if starting:
                self._refresh()
                starting = False
            if self.operation == "export":
                row = self.rows[path]
                row.setToolTip(self.status_column, "")
                try:
                    if not self._prepare_output(path):
                        self._set_cell_text(row, self.status_column, "Skipped")
                        continue
                except (OSError, ValueError) as exc:
                    self._set_cell_text(row, self.status_column, "Failed")
                    row.setToolTip(self.status_column, str(exc))
                    continue
            self._submit()
            return
        self.current = None
        self._insert_pending_items()
        self._refresh()
        self.ui.activity.clear()
        if self._processed_output:
            QtWidgets.QApplication.alert(self)

    def _submit(self) -> None:
        path = self.current
        if path is None:
            return
        self._set_cell_text(self.rows[path], self.status_column, "Checking…" if self.operation == "scan" else self.working)
        self.rows[path].setToolTip(self.status_column, "")
        if self.pending_items:
            total = len(self.pending_items)
            self.ui.activity.setText(f"Checking PDFs… {total - len(self.queue)}/{total}")
        else:
            self.ui.activity.setText("Starting…")
        self.runner.start({"operation": self.operation, "path": str(path), "password": self.passwords.get(path, ""),
                           "output": str(self.destinations.get(path, "")), "overwrite": self.overwrite,
                           **self._options()})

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
        if kind in ("exported", "unchanged"):
            self._processed_output = True
        self._update_details(row, reply)
        size = reply.get("size")
        if isinstance(size, int):
            row.setText(Column.ORIGINAL, Console.format_size(size))
        if kind == "collision":
            self.queue.appendleft(path)
            self._next()
            return
        if kind == "password":
            prompt = "Incorrect password. Re-enter the opening password" if path in self.passwords else "Opening password"
            password, accepted = QtWidgets.QInputDialog.getText(self, "Protected PDF", f"{prompt} for {path.name}",
                                                                 QtWidgets.QLineEdit.EchoMode.Password)
            if accepted:
                self.passwords[path] = password
                self._submit()
                return
            self.passwords.pop(path, None)
            status = "Skipped"
        elif kind == "scanned":
            status = self._scan_status(reply)
        elif kind == "exported":
            output_size = reply["output_size"]
            assert isinstance(output_size, int)
            output = str(reply["output"])
            if self.overwrite:
                for previous in self.rows.values():
                    prior_output = previous.toolTip(Column.OUTPUT)
                    if previous is not row and prior_output and Path(prior_output) == Path(output):
                        self._set_cell_text(previous, self.status_column, "Output replaced")
                        previous.setToolTip(self.status_column, output)
                        for column in (Column.OUTPUT, *self.extra_output_columns):
                            previous.setText(column, "")
                            previous.setToolTip(column, "")
            row.setText(Column.OUTPUT, Console.format_size(output_size))
            row.setToolTip(Column.OUTPUT, output)
            status = "Saved"
            row.setToolTip(self.status_column, self._output_tip(reply))
        elif kind == "unchanged":
            status = str(reply["reason"])
        elif kind == "cancelled":
            self._processed_output = False
            self.queue.clear()
            status = "Stopped"
        else:
            status = "Failed"
            row.setToolTip(self.status_column, str(reply.get("message", "Unknown error")))
        self._set_cell_text(row, self.status_column, status)
        self._next()

    def _configure(self) -> None:
        raise NotImplementedError

    def _initialize_row(self, row: QtWidgets.QTreeWidgetItem) -> None:
        raise NotImplementedError

    def _update_details(self, row: QtWidgets.QTreeWidgetItem, reply: dict[str, Json]) -> None:
        raise NotImplementedError

    def _export_paths(self, paths: list[Path]) -> list[Path]:
        return paths

    def _options(self) -> dict[str, Json]:
        return {}

    def _scan_status(self, reply: dict[str, Json]) -> str:
        return "Scanned"

    def _output_tip(self, reply: dict[str, Json]) -> str:
        return str(reply["output"])

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        """Keep staged output under worker control until an active job stops."""
        if self.current is not None:
            self.ui.activity.setText("Stop the batch before closing.")
            event.ignore()
            return
        self.runner.shutdown()
        event.accept()


def show_batch(window_type: type[BatchWindow], entry: Path, sources: list[Path]) -> int:
    """Open a batch window and add optional command-line paths."""
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    assert isinstance(application, QtWidgets.QApplication)
    configure_qt_application(application)
    window = window_type(entry)
    window.show()
    window.add_paths(sources)
    return application.exec()
