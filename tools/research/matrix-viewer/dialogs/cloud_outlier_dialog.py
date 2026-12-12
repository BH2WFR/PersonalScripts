"""Preview source-space point classifications before publishing a new workspace cloud."""

from functools import partial
from threading import Event

from PySide6 import QtCore, QtWidgets
from pyvistaqt import QtInteractor

from utils.qt_button_icons import ButtonIcon
from ..application.jobs import Job, JobKind
from ..processing.cloud_outliers import OutlierMethod, OutlierOptions, OutlierPreview, filter_cloud
from ..core.data_model import Crop, Document, Limits, Selection
from ..forms.ui_cloud_outlier_dialog import Ui_CloudOutlierDialog


class CloudOutlierDialog(QtWidgets.QDialog, Ui_CloudOutlierDialog):
    """Classify the captured point cloud in a worker and inspect its red outliers in 3D."""

    def __init__(self, document: Document, selection: Selection, crop: Crop, limits: Limits, label: str,
                 parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.setupUi(self)
        ButtonIcon.CANCEL.apply_to(self.cancel_button)
        self.setWindowTitle(f"Remove point cloud outliers — {label}")
        self._calculate = partial(filter_cloud, document, selection, crop, limits, label)
        self._cancel = Event()
        self._job: Job | None = None
        self.classification: OutlierPreview | None = None
        self.scope.addItems(["Full point cloud", "Current crop (sample and XYZ bounds)"])
        for method in OutlierMethod:
            self.method.addItem(method.value, method)
        maximum = max(1, min(2**31 - 1, document.array.shape[selection.x_axis] - 1))
        for widget, default in ((self.neighbors, 20), (self.minimum_neighbors, 6)):
            widget.setRange(1, maximum)
            widget.setValue(min(default, maximum))
        self.deviation.setRange(0, 1000)
        self.deviation.setDecimals(3)
        self.deviation.setSingleStep(.1)
        self.deviation.setValue(2)
        self.radius.setText("1")
        self.canvas = QtInteractor(parent=self, auto_update=False, multi_samples=0)
        self.canvas.set_background("#242833")
        self.preview_layout.addWidget(self.canvas)
        self._has_camera = False
        for combo in (self.scope, self.method):
            combo.currentIndexChanged.connect(self._invalidate)
        for spin in (self.neighbors, self.minimum_neighbors, self.deviation):
            spin.valueChanged.connect(self._invalidate)
        self.radius.textChanged.connect(self._invalidate)
        self.preview.clicked.connect(self._start)
        self.create_cloud.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        self.finished.connect(self._finish)
        self._invalidate()

    def _invalidate(self) -> None:
        statistical = self.method.currentData() == OutlierMethod.STATISTICAL
        for widget in (self.neighbors, self.deviation):
            self.parameters.setRowVisible(widget, statistical)
        for widget in (self.radius, self.minimum_neighbors):
            self.parameters.setRowVisible(widget, not statistical)
        if self.classification is not None:
            self.canvas.clear()
            self.canvas.render()
        self.classification = None
        self.create_cloud.setEnabled(False)
        self.status.setText("Preview to classify the selected range. Red points will be removed.")

    def _start(self) -> None:
        if self._job is not None:
            return
        method = OutlierMethod(self.method.currentData())
        try:
            radius = float(self.radius.text()) if method == OutlierMethod.RADIUS else 1.
        except ValueError:
            QtWidgets.QMessageBox.warning(self, "Invalid radius", "Enter a positive radius in XYZ coordinate units.")
            return
        options = OutlierOptions(method, self.neighbors.value() if method == OutlierMethod.STATISTICAL
                                 else self.minimum_neighbors.value(), self.deviation.value(), radius,
                                 self.scope.currentIndex() == 1)
        self._invalidate()
        self._set_busy(True)
        self.status.setText("Classifying full-resolution points…")
        self._job = Job(0, JobKind.CLOUD_OUTLIERS, partial(self._calculate, options, self._cancel))
        self._job.signals.done.connect(self._ready)
        self._job.signals.failed.connect(self._failed)
        QtCore.QThreadPool.globalInstance().start(self._job)

    def _set_busy(self, busy: bool) -> None:
        for widget in (self.method, self.scope, self.neighbors, self.radius, self.deviation,
                       self.minimum_neighbors, self.preview):
            widget.setEnabled(not busy)

    def _ready(self, number: int, kind: str, result: object) -> None:
        self._job = None
        if self._cancel.is_set() or not isinstance(result, OutlierPreview):
            return
        self._set_busy(False)
        self.classification = result
        for points, color, size in ((result.kept_points, "#b8c6d4", 2), (result.rejected_points, "#ff3030", 4)):
            if len(points):
                self.canvas.add_points(points, color=color, point_size=size, reset_camera=False, render=False)
        if not self._has_camera:
            self.canvas.reset_camera(render=False)
            self._has_camera = True
        self.canvas.render()
        count = result.rejected + result.kept
        preview_count = len(result.kept_points) + len(result.rejected_points)
        self.status.setText(f"Kept {result.kept:,} · Outliers (red) {result.rejected:,} ({result.rejected/count:.2%})"
                            f" · Nonfinite XYZ skipped: {result.invalid:,} · Preview: {preview_count:,}/{count:,} points")
        self.create_cloud.setEnabled(result.result is not None)

    def _failed(self, number: int, kind: str, message: str) -> None:
        self._job = None
        if not self._cancel.is_set():
            self._set_busy(False)
            self._invalidate()
            QtWidgets.QMessageBox.warning(self, "Cannot filter point cloud", message)

    def _finish(self) -> None:
        self._cancel.set()
        self.canvas.close()
