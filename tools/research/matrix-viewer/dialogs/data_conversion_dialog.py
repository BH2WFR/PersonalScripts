"""Collect the source settings and lazily mount one conversion editor at a time.

Visited editors belong to the dialog so switching operations restores their
unfinished inputs. Generate passes only the active editor's options to the worker.
"""

from PySide6 import QtCore, QtGui, QtWidgets
from utils.qt_widgets import on_layout_metrics_change

from ..processing.conversion_batch import ConversionSource
from .conversion_widgets import OPERATION_PANELS, ConversionPanel
from ..processing.data_conversion import COMPLEX_CONVERSIONS, UNIT_CONVERSIONS, Conversion, ConversionOptions, can_clip_values, can_convert_unit_phase
from ..core.data_model import Component, Document, Selection, ViewMode, is_phase_view
from ..processing.results import TransformRange
from ..forms.ui_data_conversion_dialog import Ui_DataConversionDialog


class DataConversionDialog(QtWidgets.QDialog, Ui_DataConversionDialog):
    """Choose a conversion for the full input, its current crop or a selected slice.

    Complex sources can use the active scalar channel or the full complex values.
    The generate_requested signal carries the validated options and result name.
    """

    generate_requested = QtCore.Signal(object, str)

    def __init__(self, document: Document, selection: Selection, source_name: str,
                 row: bool = True, index: int | None = None,
                 parent: QtWidgets.QWidget | None = None, *, full_complex: bool | None = None,
                 initial_operation: Conversion | None = None, sources: tuple[ConversionSource, ...] = ()) -> None:
        super().__init__(parent)
        self.setupUi(self)
        self.setModal(True)
        self._busy = False
        self._panels: dict[Conversion, ConversionPanel] = {}
        self._active_panel: ConversionPanel | None = None
        self.document, self.selection = document, selection
        self.row, self.index = row, index
        batch = len(sources) > 1
        self._can_clip_values = (all(can_clip_values(s.document, s.selection) for s in sources) if sources
                                 else can_clip_values(document, selection))
        can_crop = all(s.document.supports_crop for s in sources) if sources else document.supports_crop
        self._allow_bounds = can_crop and (any(not is_phase_view(s.document, s.selection) for s in sources)
                                           if sources else not is_phase_view(document, selection))
        has_slice = (all(s.selection.mode == ViewMode.MATRIX and s.index is not None for s in sources)
                     if sources else selection.mode == ViewMode.MATRIX and index is not None)

        details = f"{source_name} · {document.array.shape} · {document.array.dtype}"
        if document.is_complex:
            details += f" · Active channel: {selection.component.value}"
        elif selection.mode == ViewMode.XY:
            details += "\nConverts Y at the original X coordinates."
        elif selection.mode == ViewMode.POINTS:
            details += "\nConverts Z at the original X/Y coordinates."
        elif selection.channel_axis is not None and selection.channel == -1:
            details += "\nConverts the composite's grayscale values."
        if batch:
            self.setWindowTitle("Batch data conversion")
            details = f"{len(sources)} selected rows · {sources[0].kind}. Settings apply to every row."
            source_list = QtWidgets.QPlainTextEdit(self.settings)
            source_list.setReadOnly(True)
            source_list.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
            source_list.setPlainText("\n".join(s.label for s in sources))
            on_layout_metrics_change(source_list, lambda: source_list.setMaximumHeight(
                source_list.fontMetrics().lineSpacing() * 5 + 12))
            self.form.insertRow(2, "Selected rows", source_list)
            self.name_label.setText("Result name / prefix")
        if document.is_complex and sources and selection.component != Component.MAGNITUDE_DB:
            details += "\nComponent conversions create a linked complex result. Phase uses radians and magnitude must stay nonnegative."
        self.form_source.setText(details)
        self.range_selector.addItem(TransformRange.FULL.value, TransformRange.FULL)
        if can_crop:
            self.range_selector.addItem(TransformRange.CROP.value, TransformRange.CROP)
        if has_slice:
            self.range_selector.addItem(TransformRange.SLICE.value, TransformRange.SLICE)

        complex_input = not is_phase_view(document, selection) if full_complex is None else full_complex
        self.full_complex.setChecked(document.is_complex and complex_input and not batch
                                     and (initial_operation is None or initial_operation in COMPLEX_CONVERSIONS))
        one_channel_each = len({(s.group, s.selection.channel) for s in sources}) == len(sources)
        self._show_complex_choice = document.is_complex and one_channel_each
        inputs = [(s.document, s.selection) for s in sources] or [(document, selection)]
        self._unit_operations = {op for op in UNIT_CONVERSIONS if all(can_convert_unit_phase(op, d, s) for d, s in inputs)}
        if not one_channel_each:
            self._unit_operations.discard(Conversion.UNIT_TO_PHASE)
        self._inverse_only = Conversion.UNIT_TO_PHASE in self._unit_operations and any(
            s.component == Component.MAGNITUDE_DB for _, s in inputs)
        self._generate_label = "Run batch conversion" if batch else "Generate matrix"
        self.generate = self.buttons.addButton(self._generate_label, QtWidgets.QDialogButtonBox.ButtonRole.ActionRole)
        self.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setDefault(True)
        self.generate.clicked.connect(self._generate)
        self.buttons.rejected.connect(self.reject)
        self.operation.currentIndexChanged.connect(self._show_operation)
        self.full_complex.toggled.connect(lambda: self._update_operations())
        self._update_operations(initial_operation)

    def _update_operations(self, preferred: Conversion | None = None) -> None:
        full_complex = self.full_complex.isChecked()
        phase = is_phase_view(self.document, self.selection)
        preferred = preferred or self.operation.currentData() or (Conversion.RAD2DEG if phase else Conversion.AMPLITUDE_DB)
        with QtCore.QSignalBlocker(self.operation):
            self.operation.clear()
            for operation in Conversion:
                if self._inverse_only and operation != Conversion.UNIT_TO_PHASE:
                    continue
                if operation in UNIT_CONVERSIONS and operation not in self._unit_operations:
                    continue
                if operation == Conversion.VALUE_CLIP and not self._can_clip_values:
                    continue
                if not full_complex or operation in COMPLEX_CONVERSIONS:
                    self.operation.addItem(operation.value, operation)
            self.operation.setCurrentIndex(max(0, self.operation.findData(preferred)))
        self._show_operation()

    def _show_operation(self) -> None:
        operation = Conversion(self.operation.currentData())
        self.form.setRowVisible(self.full_complex, self._show_complex_choice and operation not in UNIT_CONVERSIONS)
        self.bounds.setEnabled(self._allow_bounds and not self.full_complex.isChecked() and operation not in UNIT_CONVERSIONS)
        panel = self._panels.get(operation)
        if panel is None:
            panel = OPERATION_PANELS[operation](self.settings)
            self._panels[operation] = panel
        if panel is self._active_panel:
            return
        if self._active_panel is not None:
            self._active_panel.hide()
            self.panel_layout.removeWidget(self._active_panel)
        self.panel_layout.addWidget(panel)
        panel.show()
        self._active_panel = panel

    def _generate(self) -> None:
        operation = Conversion(self.operation.currentData())
        source = ConversionOptions(operation=operation, range=TransformRange(self.range_selector.currentData()),
                                   full_complex=self.full_complex.isChecked() or operation == Conversion.UNIT_TO_PHASE,
                                   apply_bounds=self.bounds.isEnabled() and self.bounds.isChecked(),
                                   row=self.row, index=self.index if self.index is not None else 0)
        try:
            options = self._panels[operation].options(source)
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "Invalid conversion settings", str(exc))
            return
        self.generate_requested.emit(options, self.result_name.text().strip())

    def set_busy(self, busy: bool) -> None:
        """Disable editing and closing while the captured worker is running."""
        self._busy = busy
        self.settings.setEnabled(not busy)
        self.buttons.setEnabled(not busy)
        self.generate.setText("Converting…" if busy else self._generate_label)

    def reject(self) -> None:
        """Allow cancellation only before or after a conversion job."""
        if not self._busy:
            super().reject()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if self._busy:
            event.ignore()
        else:
            super().closeEvent(event)
