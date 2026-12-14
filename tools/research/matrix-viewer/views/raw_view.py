"""Virtual, read-only array spreadsheet with exact source-value formatting.

8-bit integer image data optionally uses channel-ordered hexadecimal labels.
String cells retain original storage and display left-aligned; byte strings use
UTF-8 with invalid bytes escaped. Unicode surrogate code units are escaped too.
The matrix tree selects the source. Only meshes with multiple tables expose
a geometry selector. Point records and cell connectivity retain source point IDs.
Requirements: PySide6 and numpy. Usage: embedded as the Raw data tab.
"""

from bisect import bisect_right
from enum import StrEnum
from itertools import accumulate
from typing import cast

from PySide6 import QtCore, QtGui, QtWidgets
from utils.qt_button_icons import ButtonIcon
from utils.qt_widgets import set_compact_table_rows

from ..core.array_types import ColorArray, IndexArray, SourceArray
from ..core.data_model import Document, Frame, ImageMember, ImageSource
from ..forms.ui_raw_data_view import Ui_RawDataView

MAX_COPY_CELLS = 1_000_000
DEFAULT_COLUMN_WIDTH = 48
MIN_COLUMN_WIDTH = 16
MAX_COLUMN_WIDTH = 1024
HEX_DIGITS_PER_BYTE = 2


class Geometry(StrEnum):
    """Raw tables available for imported geometry."""

    POINTS = "Points"
    EDGES = "Edges"
    FACES = "Faces"


class ArrayTableModel(QtCore.QAbstractTableModel):
    """Read only requested cells, retaining the original NumPy buffer and dtype.

    Args:
        parent: Qt owner. No per-cell Qt items or formatted array copies are made.
    """

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.array: SourceArray | None = None
        self.colors: ColorArray | None = None
        self._groups: tuple[IndexArray, ...] = ()
        self._ends: tuple[int, ...] = ()
        self._width = 0
        self.row_start = 0
        self.source_rows: IndexArray | None = None
        self.column_start = 0
        self.column_labels: tuple[str, ...] = ()
        self.hexadecimal = False
        self.hex_available = False
        self.hex_description = ""
        self._hex_digits = HEX_DIGITS_PER_BYTE
        self._hex_channels: tuple[int, ...] = ()

    def set_frame(self, frame: Frame, labels: tuple[str, ...] = (), *, image_source: ImageSource | None = None) -> None:
        """Reset the table to unfiltered, unclamped source cells for a frame.

        Args:
            frame: Prepared selection retaining its raw, possibly complex values.
            labels: Optional source column headers for a CSV matrix.
            image_source: Original image metadata enabling 8-bit integer hex display.
                Gray+alpha color views pack gray and alpha without repeating RGB.
        """
        self.beginResetModel()
        raw = frame.raw if frame.raw is not None else frame.scalar
        self.array = raw[:, None] if raw.ndim == 1 else raw
        self._groups = self._ends = ()
        self._width = self.array.shape[1]
        self.colors = frame.vertex_colors if frame.point_coordinates is not None else None
        coordinates = frame.point_coordinates is not None or frame.xy
        self.row_start = frame.x_start if raw.ndim == 1 or coordinates else frame.y_start
        self.source_rows = frame.point_source_indices
        self.column_start = 0 if raw.ndim == 1 or coordinates else frame.x_start
        self.column_labels = (("X", "Y", "Z") if frame.point_coordinates is not None else
                              ("X", "Y") if frame.xy else labels)
        self.hex_available = (image_source is not None and self.array.dtype.kind in "bu"
                              and self.array.dtype.itemsize == 1)
        self.hexadecimal &= self.hex_available
        self._hex_digits = max(HEX_DIGITS_PER_BYTE, self.array.dtype.itemsize * HEX_DIGITS_PER_BYTE)
        self._hex_channels = ()
        self.hex_description = "Hex display is available only for 8-bit integer image values; floating-point and 16-bit data remain decimal."
        if self.hex_available:
            letters = "V"
            channel_text = "single channel"
            if self.array.ndim == 3:
                count = self.array.shape[-1]
                self._hex_channels = tuple(range(count))
                if image_source is not None and ImageMember.MONO in image_source.channels and count == 4:
                    self._hex_channels = (0, 3)
                    letters, channel_text = "GA", "gray then alpha; repeated RGB components omitted"
                elif count == 2:
                    letters, channel_text = "GA", "gray then alpha"
                else:
                    letters = "RGBA"[:count]
                    channel_text = "RGB; alpha last" if count == 4 else "RGB"
            pattern = f"#{''.join(letter * self._hex_digits for letter in letters)}"
            self.hex_description = f"{pattern}: {channel_text}; {self.array.dtype.itemsize * 8}-bit values, no scaling."
        self.endResetModel()

    def set_cells(self, groups: tuple[IndexArray, ...], colors: ColorArray | None) -> None:
        """Index groups of polygons or segments without allocating a padded table."""
        self.beginResetModel()
        self._groups = groups
        self._ends = tuple(accumulate(map(len, groups)))
        self._width = max(group.shape[1] for group in groups)
        self.array = None
        self.colors = colors
        self.source_rows = None
        self.row_start = self.column_start = 0
        self.column_labels = ()
        self.hexadecimal = self.hex_available = False
        self.endResetModel()

    def set_hexadecimal(self, enabled: bool) -> None:
        """Toggle image cell formatting without resetting the data or selection.

        Args:
            enabled: Use uppercase, fixed-width hex for 8-bit integer images.
                Floating-point, 16-bit and non-image arrays remain decimal.

        Side effects:
            Notifies views that display and tooltip text changed; values and
            full-precision buffers are retained without conversion or copying.
        """
        enabled = enabled and self.hex_available
        if enabled == self.hexadecimal:
            return
        self.hexadecimal = enabled
        if self.rowCount() and self.columnCount():
            self.dataChanged.emit(self.index(0, 0), self.index(self.rowCount() - 1, self.columnCount() - 1),
                                  [QtCore.Qt.ItemDataRole.DisplayRole, QtCore.Qt.ItemDataRole.ToolTipRole])

    def clear(self) -> None:
        """Release source data when the last matrix leaves the workspace."""
        self.beginResetModel()
        self.array = None
        self.colors = None
        self._groups = self._ends = ()
        self._width = 0
        self.source_rows = None
        self.column_labels = ()
        self.hexadecimal = self.hex_available = False
        self.endResetModel()

    def rowCount(self, parent: QtCore.QModelIndex | QtCore.QPersistentModelIndex = QtCore.QModelIndex()) -> int:
        """Return source rows for the root; table cells have no children."""
        if parent.isValid():
            return 0
        if self._ends:
            return self._ends[-1]
        return 0 if self.array is None else self.array.shape[0]

    def columnCount(self, parent: QtCore.QModelIndex | QtCore.QPersistentModelIndex = QtCore.QModelIndex()) -> int:
        """Return source columns without allocating column items."""
        return 0 if parent.isValid() else self._width + (3 if self.colors is not None else 0)

    def data(self, index: QtCore.QModelIndex | QtCore.QPersistentModelIndex,
             role: int = QtCore.Qt.ItemDataRole.DisplayRole) -> str | int | None:
        """Format a source value or pixel tuple, optionally as 8-bit image hex."""
        if not index.isValid():
            return None
        if role == QtCore.Qt.ItemDataRole.TextAlignmentRole:
            text = self.array is not None and self.array.dtype.kind in "US"
            horizontal = QtCore.Qt.AlignmentFlag.AlignLeft if text else QtCore.Qt.AlignmentFlag.AlignRight
            return int(horizontal | QtCore.Qt.AlignmentFlag.AlignVCenter)
        if role in (QtCore.Qt.ItemDataRole.DisplayRole, QtCore.Qt.ItemDataRole.ToolTipRole):
            row, column = index.row(), index.column()
            if self.colors is not None and column >= self._width:
                rgb = self.colors[self.source_row(row)]
                # Gmsh uses a zero fourth byte for an unassigned CAD color.
                return "" if len(rgb) == 4 and not rgb[3] else str(rgb[column - self._width])
            if self._groups:
                block = bisect_right(self._ends, row)
                cells = self._groups[block]
                local = row - (self._ends[block - 1] if block else 0)
                return str(cells[local, column]) if column < cells.shape[1] else ""
            if self.array is None:
                return None
            if self.hexadecimal:
                # The unsigned/bool dtype guard makes item() return Python int/bool.
                if self._hex_channels:
                    channels = (cast(int, self.array.item(index.row(), index.column(), channel))
                                for channel in self._hex_channels)
                    return f"#{''.join(f'{channel:0{self._hex_digits}X}' for channel in channels)}"
                scalar = cast(int, self.array.item(index.row(), index.column()))
                return f"#{scalar:0{self._hex_digits}X}"
            value = self.array[index.row(), index.column()]
            if self.array.dtype.kind == "S":
                return cast(bytes, self.array.item(index.row(), index.column())).decode("utf-8", errors="backslashreplace")
            if self.array.dtype.kind == "U":
                return str(value).encode("utf-8", errors="backslashreplace").decode("utf-8")
            if self.array.ndim == 3:
                return f"({', '.join(str(channel) for channel in value)})"
            return str(value)
        return None

    def headerData(self, section: int, orientation: QtCore.Qt.Orientation,
                   role: int = QtCore.Qt.ItemDataRole.DisplayRole) -> str | None:
        """Show zero-based original indices and available column labels."""
        if role != QtCore.Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == QtCore.Qt.Orientation.Vertical:
            return str(self.source_row(section)) if 0 <= section < self.rowCount() else None
        if self.colors is not None and self._width <= section < self._width + 3:
            return "RGB"[section - self._width]
        if self._groups:
            return f"V{section}"
        source_column = self.column_start + section
        if source_column < len(self.column_labels):
            return f"{source_column}: {self.column_labels[source_column]}"
        return str(source_column)

    def source_row(self, row: int) -> int:
        """Return the original record number for a visible table row."""
        return self.row_start + row if self.source_rows is None else int(self.source_rows[row])


class RawDataView(QtWidgets.QWidget, Ui_RawDataView):
    """Scrollable source table with index navigation and TSV clipboard copying.

    Args:
        parent: Optional owner. Data cannot be edited through this view.
    """

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setupUi(self)
        ButtonIcon.COPY.apply_to(self.form_copy)
        self.frame: Frame | None = None
        self.source_name = ""
        self._geometry_note = ""
        self.hex_checkbox.setVisible(False)
        self.hex_checkbox.toggled.connect(self._hexadecimal_changed)
        self.geometry_combo.currentTextChanged.connect(self._geometry_changed)
        self._set_geometry_choices(None)
        self.model = ArrayTableModel(self)
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.horizontalHeader().setMinimumSectionSize(MIN_COLUMN_WIDTH)
        self.table.horizontalHeader().setDefaultSectionSize(DEFAULT_COLUMN_WIDTH)
        set_compact_table_rows(self.table)
        go = self.form_go
        go.clicked.connect(self._go_to)
        copy = self.form_copy
        copy.clicked.connect(self._copy)
        self.column_width.setRange(MIN_COLUMN_WIDTH, MAX_COLUMN_WIDTH)
        self.column_width.setValue(DEFAULT_COLUMN_WIDTH)
        self.column_width.setSuffix(" px")
        self.column_width.setKeyboardTracking(False)
        self.width_slider.setRange(MIN_COLUMN_WIDTH, MAX_COLUMN_WIDTH)
        self.width_slider.setValue(DEFAULT_COLUMN_WIDTH)
        self.width_slider.valueChanged.connect(self.column_width.setValue)
        self.column_width.valueChanged.connect(self.width_slider.setValue)
        self.column_width.valueChanged.connect(self._set_column_width)
        action = self.copy_action = QtGui.QAction("Copy selection", self.table)
        action.setShortcut(QtGui.QKeySequence.StandardKey.Copy)
        action.setShortcutContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        action.triggered.connect(self._copy)
        self.table.addAction(action)
        self.table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.ActionsContextMenu)

    def _set_geometry_choices(self, frame: Frame | None, *, retain: bool = False) -> None:
        combo = self.geometry_combo
        previous = combo.currentText() if retain else ""
        topology = frame.raw_topology if frame is not None else None
        with QtCore.QSignalBlocker(combo):
            combo.clear()
            if topology is not None:
                combo.addItem(Geometry.POINTS.value)
                if topology.edges.size:
                    combo.addItem(Geometry.EDGES.value)
                if any(group.size for group in topology.face_groups):
                    combo.addItem(Geometry.FACES.value)
                if previous:
                    combo.setCurrentText(previous)
        self.geometry_label.setVisible(combo.count() > 1)
        combo.setVisible(combo.count() > 1)

    def _geometry_changed(self, name: str) -> None:
        frame = self.frame
        if frame is None or frame.raw_topology is None:
            return
        topology = frame.raw_topology
        if name == Geometry.EDGES:
            self.model.set_cells((topology.edges,), topology.edge_colors)
        elif name == Geometry.FACES:
            self.model.set_cells(topology.face_groups, topology.face_colors)
        else:
            self.model.set_frame(frame)
        self._refresh_table()

    def set_frame(self, frame: Frame, labels: tuple[str, ...] = (), *, document: Document | None = None,
                  source_name: str = "") -> None:
        """Display raw selected cells with an optional image-only hex checkbox.

        Args:
            frame: Prepared data preserving dtype, gaps and source indices.
            labels: Optional CSV column names.
            document: Source metadata for image formatting and mesh descriptions.
            source_name: File/member/channel identity shown above the table.
        """
        self._set_geometry_choices(frame, retain=self.source_name == source_name)
        self.frame, self.source_name = frame, source_name
        suffix = document.path.suffix.lower() if document is not None else ""
        self._geometry_note = (" | STEP display mesh (mm)" if suffix in (".step", ".stp") else
                               " | Gmsh MSH (source units, zero-based point IDs)" if suffix == ".msh" else "")
        image_source = document.image_source if document is not None else None
        if frame.raw_topology is not None:
            self._geometry_changed(self.geometry_combo.currentText())
        else:
            self.model.set_frame(frame, labels, image_source=image_source)
            self._refresh_table()
        self.hex_checkbox.setVisible(image_source is not None)
        self.hex_checkbox.setEnabled(self.model.hex_available)
        self.hex_checkbox.setToolTip(self.model.hex_description)
        with QtCore.QSignalBlocker(self.hex_checkbox):
            self.hex_checkbox.setChecked(self.model.hexadecimal)

    def _refresh_table(self) -> None:
        self._update_note()
        count = self.model.rowCount()
        self.row.setRange(self.model.source_row(0) if count else 0, self.model.source_row(count - 1) if count else 0)
        self.column.setRange(self.model.column_start, self.model.column_start + self.model.columnCount() - 1)
        self._set_column_width(self.column_width.value())

    def _hexadecimal_changed(self) -> None:
        self.model.set_hexadecimal(self.hex_checkbox.isChecked())
        self._update_note()

    def clear(self, message: str = "No data loaded") -> None:
        """Clear the table and its image-only formatting controls."""
        self.model.clear()
        self.frame, self.source_name = None, ""
        self._set_geometry_choices(None)
        self.hex_checkbox.hide()
        self.note.setText(message)

    def set_source_name(self, name: str) -> None:
        """Refresh the matrix/channel identity without resetting table selection."""
        if name == self.source_name:
            return
        self.source_name = name
        self._update_note()

    def _update_note(self) -> None:
        if self.frame is not None and self.frame.point_coordinates is not None:
            name = self.geometry_combo.currentText() or Geometry.POINTS.value
            source = (self.source_name or "Raw data") + self._geometry_note
            if name == Geometry.POINTS:
                detail = f"XYZ ({self.frame.point_coordinates.dtype}) · Row numbers are point IDs."
            elif name == Geometry.EDGES:
                detail = "V0 and V1 are the point IDs of the two endpoints."
            else:
                detail = "V0, V1, … reference zero-based point IDs."
            if self.model.colors is not None:
                detail += " RGB (uint8)."
                if self.model.colors.shape[1] == 4:
                    detail += " Blank RGB means no assigned color."
            self.note.setText(f"{source} | {name}: {self.model.rowCount():,}\n{detail}")
            return
        array = self.model.array
        if array is None:
            return
        text = (f"{self.source_name or 'Raw selected data'} | Shape: {array.shape} | Dtype: {array.dtype}\n"
                "Read-only; before value filtering, clamping and complex-component conversion. "
                "Ctrl+C copies the displayed cell text.")
        if self.model.hexadecimal:
            text = f"{text}\nHex: {self.model.hex_description}"
        if array.dtype.kind in "US":
            text = (f"{self.source_name or 'Raw string data'} | Shape: {array.shape} | Dtype: {array.dtype}\n"
                    "String array · Raw data only. Ctrl+C copies cell text. "
                    "Byte strings display as UTF-8; invalid bytes use \\xNN escapes.")
        self.note.setText(text)

    def _set_column_width(self, width: int) -> None:
        header = self.table.horizontalHeader()
        header.setDefaultSectionSize(width)
        # Also reset any columns that the user individually resized by dragging.
        for column in range(self.model.columnCount()):
            if header.sectionSize(column) != width:
                header.resizeSection(column, width)

    def _go_to(self) -> None:
        if not self.model.rowCount():
            return
        row = self.row.value() - self.model.row_start
        if self.model.source_rows is not None:
            row = min(int(self.model.source_rows.searchsorted(self.row.value())), self.model.rowCount() - 1)
            self.row.setValue(self.model.source_row(row))
        index = self.model.index(row, self.column.value() - self.model.column_start)
        self.table.setCurrentIndex(index)
        self.table.scrollTo(index, QtWidgets.QAbstractItemView.ScrollHint.PositionAtCenter)

    def _copy(self) -> None:
        selection = self.table.selectionModel()
        if selection is None or not selection.hasSelection():
            return
        selected_ranges = selection.selection()
        # Use Qt's typed accessors; PySide6 stubs do not declare an iterator.
        ranges = [selected_ranges.at(index) for index in range(selected_ranges.count())]
        top, bottom = min(r.top() for r in ranges), max(r.bottom() for r in ranges)
        left, right = min(r.left() for r in ranges), max(r.right() for r in ranges)
        if (bottom - top + 1) * (right - left + 1) > MAX_COPY_CELLS:
            QtWidgets.QMessageBox.information(self, "Selection too large", f"Select at most {MAX_COPY_CELLS:,} cells to copy.")
            return
        rows: list[str] = []
        for row in range(top, bottom + 1):
            cells: list[str] = []
            for column in range(left, right + 1):
                index = self.model.index(row, column)
                cells.append(str(self.model.data(index)) if selection.isSelected(index) else "")
            rows.append("\t".join(cells))
        QtWidgets.QApplication.clipboard().setText("\n".join(rows))
