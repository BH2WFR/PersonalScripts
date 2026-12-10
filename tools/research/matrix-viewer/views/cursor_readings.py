"""Source samples under an aligned overlay cursor and their compact sidebar table."""

from dataclasses import dataclass
from math import floor

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from utils.qt_widgets import on_layout_metrics_change

from ..core.data_model import format_sample
from ..core.workspace import RenderLayer


@dataclass(frozen=True)
class CursorSample:
    """Coordinates and original value for one visible matrix/channel."""

    uid: int
    position: str
    value: str


def raster_sample(layer: RenderLayer, x: float, y: float) -> CursorSample | None:
    """Read the nearest original pixel at aligned XY, including its clipping status."""
    frame = layer.frame
    column = floor(frame.x_mapping.inverse(layer.x.inverse(x)) + 0.5)
    row = floor(frame.y_mapping.inverse(layer.y.inverse(y)) + 0.5)
    i, j = row - frame.y_start, column - frame.x_start
    if not (0 <= i < frame.scalar.shape[0] and 0 <= j < frame.scalar.shape[1]):
        return None
    value = format_sample(frame.scalar, i, j)
    if frame.clip_kind[i, j]:
        value += f" → {format_sample(frame.display_scalar, i, j)}"
    elif not frame.valid[i, j] and np.isfinite(frame.scalar[i, j]):
        value += " (hidden)"
    return CursorSample(layer.uid, f"{column}, {row}", value)


class CursorPanel(QtWidgets.QWidget):
    """Display the latest cursor samples without expanding the canvas or changing focus."""

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.toggle = QtWidgets.QToolButton(self)
        self.toggle.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.toggle.setText("Cursor values")
        self.toggle.setCheckable(True)
        self.toggle.setAutoRaise(True)
        self.table = QtWidgets.QTreeWidget(self)
        self.table.setRootIsDecorated(False)
        self.table.setUniformRowHeights(True)
        self.table.setHeaderLabels(["Matrix / channel", "Source", "Value"])
        self.table.setTextElideMode(QtCore.Qt.TextElideMode.ElideMiddle)
        header = self.table.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        self.table.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._manual_widths: tuple[int, ...] = ()
        self._spatial = False
        self._fitting_widths = False
        header.sectionResized.connect(self._column_resized)
        header.viewport().installEventFilter(self)
        self.table.horizontalScrollBar().rangeChanged.connect(self._update_table_height)
        on_layout_metrics_change(self.table, self._update_table_height)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.toggle)
        layout.addWidget(self.table)
        self._rows: dict[int, QtWidgets.QTreeWidgetItem] = {}
        self._entries: tuple[tuple[int, str, str | None], ...] = ()
        self.toggle.toggled.connect(self._expand)
        self.toggle.setChecked(True)
        self.hide()

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """Refit columns when the header gains or loses horizontal space."""
        if (event.type() == QtCore.QEvent.Type.Resize and isinstance(event, QtGui.QResizeEvent)
                and watched is self.table.header().viewport()
                and event.size().width() != event.oldSize().width()):
            self._fit_columns()
        return super().eventFilter(watched, event)

    def set_spatial(self, spatial: bool) -> None:
        """Reserve room for coordinate pairs throughout a 2D or 3D view."""
        if self._spatial != spatial:
            self._spatial = spatial
            if not self._manual_widths:
                self._fit_columns()

    def _fit_columns(self) -> None:
        if self._fitting_widths:
            return
        header = self.table.header()
        width = header.viewport().width()
        if width <= 0:
            return
        weights = self._manual_widths or ((7, 8, 5) if self._spatial else (2, 1, 1))
        total = sum(weights)
        minimum = header.minimumSectionSize()
        sizes = [max(minimum, width * weight // total) for weight in weights]
        difference = width - sum(sizes)
        if difference >= 0:
            sizes[0] += difference
        else:
            # Keep the header filled down to Qt's minimum width for each column.
            for column in sorted(range(len(sizes)), key=sizes.__getitem__, reverse=True):
                shrink = min(-difference, sizes[column] - minimum)
                sizes[column] -= shrink
                difference += shrink
        self._fitting_widths = True
        try:
            for column, size in enumerate(sizes):
                self.table.setColumnWidth(column, size)
        finally:
            self._fitting_widths = False

    def _column_resized(self) -> None:
        if not self._fitting_widths:
            self._manual_widths = tuple(self.table.columnWidth(i) for i in range(self.table.columnCount()))

    def _update_table_height(self) -> None:
        """Keep up to four rows visible even when manual widths require a scrollbar."""
        bar = self.table.horizontalScrollBar()
        scroll_height = bar.sizeHint().height() if bar.maximum() > bar.minimum() else 0
        rows = min(self.table.topLevelItemCount(), 4)
        self.table.setFixedHeight(self.table.header().sizeHint().height() + 2 * self.table.frameWidth()
                                  + rows * max(1, self.table.sizeHintForRow(0)) + scroll_height)

    def _expand(self, expanded: bool) -> None:
        self.toggle.setArrowType(QtCore.Qt.ArrowType.DownArrow if expanded else QtCore.Qt.ArrowType.RightArrow)
        self.table.setVisible(expanded)

    def set_entries(self, entries: tuple[tuple[int, str, str | None], ...]) -> None:
        """List checked numeric channels, even while their render data is loading."""
        if entries != self._entries:
            self.table.clear()
            self._rows.clear()
            for uid, label, color in entries:
                row = QtWidgets.QTreeWidgetItem(self.table, [label, "—", "—"])
                row.setToolTip(0, label)
                if color is not None:
                    row.setData(0, QtCore.Qt.ItemDataRole.DecorationRole, QtGui.QColor(color))
                self._rows[uid] = row
            self._entries = entries
            self._update_table_height()

    def show_single_sample(self, coordinate_label: str, value_label: str, position: str, value: str) -> None:
        """Fill the only row when the ordinary single-layer renderer is in use."""
        if len(self._rows) == 1:
            uid = next(iter(self._rows))
            self.show_samples(coordinate_label, value_label, (CursorSample(uid, position, value),))

    def show_samples(self, coordinate_label: str, value_label: str, samples: tuple[CursorSample, ...]) -> None:
        """Update existing cells in place. A dash denotes no corresponding sample."""
        header = self.table.headerItem()
        for column, title in ((1, coordinate_label), (2, value_label)):
            if header.text(column) != title:
                header.setText(column, title)
        readings = {sample.uid: sample for sample in samples}
        for uid, row in self._rows.items():
            sample = readings.get(uid)
            for column, value in ((1, sample.position if sample else "—"), (2, sample.value if sample else "—")):
                if row.text(column) != value:
                    row.setText(column, value)
                    row.setToolTip(column, value if sample is not None else "")

    def clear_samples(self) -> None:
        """Invalidate readings when the plotted data or active tab changes."""
        self.show_samples("Source", "Value", ())
