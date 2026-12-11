"""Background filesystem work and table updates for the link utility window."""

from collections.abc import Callable, Iterable
from itertools import groupby
from time import monotonic
from typing import Any

from PySide6 import QtCore as C, QtWidgets as W

from link_creation import ConflictAction
from utils.qt_widgets import set_compact_table_rows


class Job(C.QThread):
    """One operation, including synchronous conflict decisions on the GUI thread."""

    conflict = C.Signal(str, object)
    progress = C.Signal(int, int)

    def __init__(self, task: Callable[["Job"], Any], parent: C.QObject) -> None:
        super().__init__(parent)
        self.task = task
        self.result: Any = None
        self.error = ""
        self.stopped = False
        self.closing = False
        self.last_update = 0.0

    def run(self) -> None:
        try:
            self.result = self.task(self)
        except Exception as exc:
            if not (isinstance(exc, InterruptedError) and self.isInterruptionRequested()):
                self.error = str(exc) or type(exc).__name__
        finally:
            self.stopped = self.isInterruptionRequested()

    def choose_conflict(self, path: str) -> ConflictAction:
        answer = [ConflictAction.SKIP]
        self.conflict.emit(path, answer)
        return answer[0]

    def advance(self, value: int, total: int) -> None:
        now = monotonic()
        if value == total or now - self.last_update >= 0.1:
            self.progress.emit(value, total)
            self.last_update = now


class Rows(C.QAbstractTableModel):
    """Read-only text rows with bulk replacement and targeted status updates."""

    def __init__(self, view: W.QTableView, headers: tuple[str, ...]) -> None:
        super().__init__(view)
        self.headers = headers
        self.rows: list[tuple[str, ...]] = []
        view.setModel(self)
        view.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
        view.setSelectionMode(W.QAbstractItemView.SelectionMode.ExtendedSelection)
        view.setWordWrap(False)
        view.verticalHeader().hide()
        view.horizontalHeader().setStretchLastSection(True)
        set_compact_table_rows(view)

    def rowCount(self, parent: C.QModelIndex | C.QPersistentModelIndex = C.QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: C.QModelIndex | C.QPersistentModelIndex = C.QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section: int, orientation: C.Qt.Orientation, role: int = C.Qt.ItemDataRole.DisplayRole) -> str | None:
        if orientation == C.Qt.Orientation.Horizontal and role == C.Qt.ItemDataRole.DisplayRole:
            return self.headers[section]
        return None

    def data(self, index: C.QModelIndex | C.QPersistentModelIndex, role: int = C.Qt.ItemDataRole.DisplayRole) -> str | None:
        if index.isValid() and role in (C.Qt.ItemDataRole.DisplayRole, C.Qt.ItemDataRole.ToolTipRole):
            return self.rows[index.row()][index.column()]
        return None

    def replace(self, rows: list[tuple[str, ...]]) -> None:
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def update_rows(self, changes: Iterable[tuple[int, tuple[str, ...]]]) -> None:
        changed = []
        for row, values in changes:
            self.rows[row] = values
            changed.append(row)
        for _, group in groupby(enumerate(sorted(changed)), key=lambda pair: pair[1] - pair[0]):
            rows = [row for _, row in group]
            self.dataChanged.emit(self.index(rows[0], 0), self.index(rows[-1], len(self.headers) - 1))
