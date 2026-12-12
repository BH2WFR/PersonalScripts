"""Reusable Qt inputs for tools that operate on filesystem paths."""

import os
import stat
from collections.abc import Iterable, Sequence
from itertools import groupby, pairwise

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

from utils.qt_file_drops import FileDropTarget


class DirectoryEdit(W.QLineEdit):
    """Accept a single folder or use the containing folder of a dropped file."""

    def __init__(self, parent: W.QWidget | None = None) -> None:
        super().__init__(parent)
        self.file_drops = FileDropTarget(self, self.accept_paths, accepts=lambda paths: len(paths) == 1, all_local=True)

    def accept_paths(self, paths: list[str]) -> bool:
        """Fill the field from one existing directory or a file's parent directory."""
        if len(paths) != 1:
            return False
        path = os.path.normpath(paths[0])
        try:
            mode = os.stat(path).st_mode
        except (OSError, ValueError):
            return False
        if stat.S_ISREG(mode):
            path = os.path.dirname(path)
        elif not stat.S_ISDIR(mode):
            return False
        self.setText(path)
        return True


class DirectoryPicker(W.QWidget):
    """Editable directory field with a native browse dialog."""

    def __init__(self, parent: W.QWidget | None = None) -> None:
        super().__init__(parent)
        self.edit = DirectoryEdit(self)
        self.edit.setPlaceholderText("Enter, choose or drop a folder")
        button = W.QPushButton("Browse…", self)
        button.setIcon(self.style().standardIcon(W.QStyle.StandardPixmap.SP_DirOpenIcon))
        button.clicked.connect(self.browse)
        layout = W.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.edit, 1)
        layout.addWidget(button)
        self.setFocusProxy(self.edit)

    def browse(self) -> None:
        directory = W.QFileDialog.getExistingDirectory(self, "Choose directory", self.edit.text())
        if directory:
            self.edit.setText(os.path.normpath(directory))

    def path(self) -> str:
        """Return the entered directory with user-home expansion."""
        return os.path.expanduser(self.edit.text().strip().strip('"'))


class PathModel(C.QAbstractListModel):
    """Ordered source rows with batched insertion and removal signals."""

    def __init__(self, parent: C.QObject) -> None:
        super().__init__(parent)
        self.paths: list[str] = []
        self._key_by_path: dict[str, str] = {}
        self._seen_keys: set[str] = set()

    def rowCount(self, parent: C.QModelIndex | C.QPersistentModelIndex = C.QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.paths)

    def data(self, index: C.QModelIndex | C.QPersistentModelIndex, role: int = C.Qt.ItemDataRole.DisplayRole) -> str | None:
        if index.isValid() and role in (C.Qt.ItemDataRole.DisplayRole, C.Qt.ItemDataRole.ToolTipRole):
            return self.paths[index.row()]
        return None

    def append_paths(self, paths: Sequence[str]) -> None:
        """Append the entire batch in input order, including repeated paths."""
        if paths:
            start = len(self.paths)
            self.beginInsertRows(C.QModelIndex(), start, start + len(paths) - 1)
            self.paths.extend(paths)
            self.endInsertRows()

    def clear_comparison_keys(self) -> None:
        """Release the index when the user switches off duplicate filtering."""
        self._key_by_path.clear()
        self._seen_keys.clear()

    def apply_unique_paths(self, entries: Sequence[tuple[str, str]], *, existing: bool = False) -> None:
        """Filter a keyed batch, or index the current rows when enabling the option."""
        by_path = {} if existing else self._key_by_path
        seen = set() if existing else self._seen_keys
        additions: list[str] = []
        duplicates: list[int] = []
        for row, (path, key) in enumerate(entries):
            if key in seen or path in by_path:
                if existing:
                    duplicates.append(row)
                continue
            by_path[path] = key
            seen.add(key)
            if not existing:
                additions.append(path)
        if existing:
            # Many scattered deletions would repeatedly shift a large list.
            if len(duplicates) > 64 and sum(b != a + 1 for a, b in pairwise(duplicates)) >= 64:
                self.beginResetModel()
                self.paths = list(by_path)
                self.endResetModel()
            else:
                self.remove_rows(duplicates)
            self._key_by_path, self._seen_keys = by_path, seen
        else:
            self.append_paths(additions)

    def remove_rows(self, rows: Iterable[int]) -> None:
        """Remove selected rows, coalescing consecutive indexes."""
        indexes = sorted(set(rows))
        runs = [[value for _, value in group] for _, group in
                groupby(enumerate(indexes), key=lambda pair: pair[1] - pair[0])]
        for run in reversed(runs):
            first, last = run[0], run[-1]
            self.beginRemoveRows(C.QModelIndex(), first, last)
            if self._seen_keys:
                self._seen_keys.difference_update(self._key_by_path.pop(path) for path in self.paths[first:last + 1])
            del self.paths[first:last + 1]
            self.endRemoveRows()


class PathList(W.QListView):
    """A multi-select list that sends dropped paths to its owner's input handler."""

    pathsDropped = C.Signal(list)
    pasteRequested = C.Signal()
    removalRequested = C.Signal()

    def __init__(self, parent: W.QWidget | None = None) -> None:
        super().__init__(parent)
        self.items = PathModel(self)
        self.setModel(self.items)
        self.setUniformItemSizes(True)
        self.setSelectionMode(W.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setDragDropMode(W.QAbstractItemView.DragDropMode.DropOnly)
        self.file_drops = FileDropTarget(self.viewport(), self.pathsDropped.emit)
        self.setTextElideMode(C.Qt.TextElideMode.ElideMiddle)

    def paintEvent(self, event: G.QPaintEvent) -> None:
        super().paintEvent(event)
        if self.items.rowCount() == 0:
            viewport = self.viewport()
            painter = G.QPainter(viewport)
            painter.setPen(viewport.palette().color(G.QPalette.ColorRole.PlaceholderText))
            margin = self.style().pixelMetric(W.QStyle.PixelMetric.PM_FocusFrameHMargin, None, self) + 1
            rect = viewport.contentsRect().adjusted(margin, margin, -margin, 0)
            text = "Drop files or folders here\nOr copy items in your file manager, then click “Paste paths”."
            painter.drawText(rect, C.Qt.AlignmentFlag.AlignLeading | C.Qt.AlignmentFlag.AlignTop
                             | C.Qt.TextFlag.TextWordWrap, text)
            painter.end()

    def keyPressEvent(self, event: G.QKeyEvent) -> None:
        if event.matches(G.QKeySequence.StandardKey.Paste):
            self.pasteRequested.emit()
        elif event.key() == C.Qt.Key.Key_Delete:
            self.removalRequested.emit()
        else:
            super().keyPressEvent(event)

    def remove_selected(self) -> None:
        self.items.remove_rows(index.row() for index in self.selectedIndexes())
