"""Per-window status for patch generation and the sequential file queue."""

from PySide6 import QtCore, QtGui, QtWidgets

from ..core.cloud_patches import PatchStage


class TaskProgress(QtWidgets.QWidget):
    """Show patch stages first and resume the current file count when idle."""

    def __init__(self, window: QtWidgets.QMainWindow) -> None:
        super().__init__(window)
        self._window = window
        self._saved_cursor: QtGui.QCursor | None = None
        self._building = False
        self._total = self._completed = 0
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QtWidgets.QLabel()
        self.bar = QtWidgets.QProgressBar()
        self.bar.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        self.bar.setTextVisible(False)
        layout.addWidget(self.label)
        layout.addWidget(self.bar)
        window.statusBar().addPermanentWidget(self)
        self.hide()

    def start_files(self, count: int) -> None:
        """Replace the queue, suppressing progress for single-file imports."""
        self._total = count if count > 1 else 0
        self._completed = 0
        self._show_files()

    def file_finished(self) -> None:
        """Count files once, whether loaded, skipped, canceled or failed."""
        if self._completed < self._total:
            self._completed += 1
            self._show_files()

    def _show_files(self) -> None:
        if self._building:
            return
        if self._completed >= self._total:
            self.hide()
            return
        self.label.setText(f"Loading file {self._completed + 1:,} of {self._total:,}")
        self.bar.setRange(0, self._total)
        self.bar.setValue(self._completed)
        self.show()

    @QtCore.Slot(bool)
    def set_building(self, building: bool) -> None:
        """Scope the busy cursor to this viewer, leaving other windows usable."""
        if self._building == building:
            return
        self._building = building
        if building:
            if self._window.testAttribute(QtCore.Qt.WidgetAttribute.WA_SetCursor):
                self._saved_cursor = self._window.cursor()
            self._window.setCursor(QtCore.Qt.CursorShape.BusyCursor)
            self.bar.setRange(0, 100 * len(PatchStage))
            self.patch_stage(PatchStage.NEIGHBORHOODS, 0.0)
            self.show()
        else:
            if self._saved_cursor is None:
                self._window.unsetCursor()
            else:
                self._window.setCursor(self._saved_cursor)
                self._saved_cursor = None
            self._show_files()

    @QtCore.Slot(object, float)
    def patch_stage(self, stage: PatchStage, fraction: float) -> None:
        """Advance by completed stages and fractions of measured batches."""
        if self._building:
            self.label.setText(f"Surface patches {stage + 1}/{len(PatchStage)} · {stage.name.capitalize()}")
            self.bar.setValue(round(100 * (stage + fraction)))
