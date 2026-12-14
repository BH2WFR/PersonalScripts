"""Choose a coordinate interpretation before adding a numeric table to the workspace."""

from dataclasses import replace

from PySide6 import QtWidgets

from ..core.data_model import Document, Selection, ViewMode, default_selection
from ..core.point_table import COLOR_RANGE_HINT, PointColorRange
from ..forms.ui_interpretation_dialog import Ui_InterpretationDialog


type LayoutKey = tuple[int, int, bool]


def table_layouts(document: Document) -> LayoutKey | None:
    """Identify the column and row choices that can share an import decision."""
    if (document.is_image or document.is_xyz_source or document.is_text
            or document.split_axis is not None or document.array.ndim != 2):
        return None
    rows, columns = document.array.shape
    # Keep existing XY and transposed XYZ layouts when both directions fit.
    column_width = columns if columns == 3 or document.point_color_columns or (columns == 2 and rows > 2) else 0
    row_width = rows if rows in (2, 3) and columns > rows else 0
    if not column_width and not row_width:
        return None
    return column_width, row_width, document.is_complex


class InterpretationDialog(QtWidgets.QDialog, Ui_InterpretationDialog):
    """Present available coordinate layouts and an optional per-table color scale."""

    def __init__(self, parent: QtWidgets.QWidget, document: Document, layouts: LayoutKey) -> None:
        super().__init__(parent)
        self.setupUi(self)
        self.document = document
        source = document.path.name
        if document.key is not None:
            source += f" :: {document.key}"
        height, width = document.array.shape
        self.source.setText(f"{source}\n{height:,} × {width:,}  ·  {document.array.dtype}")
        columns, rows, is_complex = layouts
        labels = {2: "1D XY samples", 3: "Point cloud (XYZ)",
                  4: "Point cloud (XYZ + grayscale M)", 6: "Point cloud (XYZ + RGB)"}
        for button, count, direction in ((self.columns, columns, "columns"), (self.rows, rows, "rows")):
            button.setVisible(bool(count))
            if count:
                button.setText(f"{labels[count]} — {count} {direction}")
                button.setEnabled(not is_complex)
        if columns == 3 and not is_complex:
            self.columns.setChecked(True)
        colored = bool(document.point_color_columns)
        self.color_form.setRowVisible(self.color_range, colored)
        self.color_range.addItems([scale.value for scale in PointColorRange])
        self.color_range.setToolTip(COLOR_RANGE_HINT)
        self.color_range.setEnabled(self.columns.isChecked())
        self.columns.toggled.connect(self.color_range.setEnabled)
        if colored:
            description = ("Column 4 supplies the same gray level to R, G and B." if columns == 4 else
                           "Columns 4–6 supply red, green and blue, in that order.")
            self.note.setText(f"{description} Auto detects 0–1 or 0–255 across all points.")
        elif is_complex:
            self.note.setText("XY and XYZ coordinates require real values.")
        else:
            self.note.hide()
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Open).setDefault(True)

    def selection(self) -> Selection:
        """Return the chosen layout without transforming or copying the source table."""
        if self.matrix.isChecked():
            return default_selection(self.document, ViewMode.MATRIX)
        axis = 1 if self.columns.isChecked() else 0
        mode = ViewMode.XY if self.document.array.shape[axis] == 2 else ViewMode.POINTS
        selected = default_selection(self.document, mode)
        scale = PointColorRange(self.color_range.currentText()) if axis == 1 else PointColorRange.AUTO
        return replace(selected, x_axis=1 - axis, coordinate_axis=axis, point_color_range=scale)
