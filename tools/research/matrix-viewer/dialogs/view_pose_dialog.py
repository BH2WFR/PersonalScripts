"""Numeric viewport and camera editor shared by all Matrix Viewer canvases."""

from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING

from PySide6 import QtCore, QtWidgets
from utils.qt_button_icons import ButtonIcon
from utils.qt_widgets import show_cursor_tooltip

from ..core.view_pose import CameraAngles, Vector, ViewPose
from ..forms.ui_view_pose_dialog import Ui_ViewPoseDialog
from ..views.figure_export import FigureView

if TYPE_CHECKING:
    from ..application.view_positions import ViewPositions


class ViewPoseDialog(QtWidgets.QDialog, Ui_ViewPoseDialog):
    """Keep edits local until Apply or OK, including pasted parameters."""

    def __init__(self, controller: "ViewPositions", view: FigureView, initial: ViewPose) -> None:
        super().__init__(controller.window)
        self.setupUi(self)
        self.setWindowTitle(f"View parameters — {view.value}")
        self.controller = controller
        self.view = view
        self.reference = initial.reference
        spatial = initial.camera is not None
        self._center = (self.center_x, self.center_y, self.center_z) if spatial else (self.center_x, self.center_y)
        self._zoom = (self.zoom_x,) if spatial else (self.zoom_x, self.zoom_y)
        self._eye = self.eye_x, self.eye_y, self.eye_z
        self._angles = self.azimuth, self.elevation, self.distance
        for widget in (self.z_label, self.center_z, self.camera_box, self.parallel):
            widget.setVisible(spatial)
        self.zoom_y.setVisible(not spatial)
        if spatial:
            self.center_label.setText("Target")
            self.zoom_x.setAccessibleName("Camera zoom")
            self.hint.setText("At 1× the view height at the target equals the scaled scene diagonal. "
                              "Azimuth runs from +X toward +Y. Elevation is measured from XY. "
                              "Positive roll rotates the camera counterclockwise as seen from behind it.")
        else:
            lock = "the X/Y aspect lock" if view == FigureView.IMAGE else "X/Y and Y range locks and slice Auto Y"
            self.hint.setText(f"At 1× the full data span fills that axis. At 2× half is visible. "
                              f"Applying explicit ranges releases {lock}.")
        self.by_position.toggled.connect(self._switch_input)
        for field in (*self._center, *self._zoom, *self._eye, *self._angles, self.roll):
            field.textChanged.connect(self._update_fields)
        self.copy_button.clicked.connect(self._copy)
        self.paste_button.clicked.connect(partial(self._paste, False))
        self.relative_button.clicked.connect(partial(self._paste, True))
        self.current_button.clicked.connect(self._current)
        standard = QtWidgets.QDialogButtonBox.StandardButton
        self.buttons.button(standard.Ok).setDefault(True)
        apply = self.buttons.button(standard.Apply)
        for button, icon in ((self.copy_button, ButtonIcon.COPY), (self.paste_button, ButtonIcon.PASTE),
                             (apply, ButtonIcon.APPLY), (self.buttons.button(standard.Cancel), ButtonIcon.CANCEL)):
            icon.apply_to(button)
        apply.clicked.connect(partial(self._apply, False))
        self.buttons.accepted.connect(partial(self._apply, True))
        self.buttons.rejected.connect(self.reject)
        self._switch_input(False)
        self._load(initial)

    def sizeHint(self) -> QtCore.QSize:
        """Reserve enough room for round-trip decimal values in the current UI font."""
        size = super().sizeHint()
        width = self.center_x.fontMetrics().horizontalAdvance("−0.00000000000000000e+00  ")
        size.setWidth(size.width() + len(self._center) * max(0, width - self.center_x.sizeHint().width()))
        return size

    @staticmethod
    def _write(fields: tuple[QtWidgets.QLineEdit, ...], values: Vector) -> None:
        for field, value in zip(fields, values, strict=True):
            with QtCore.QSignalBlocker(field):
                field.setText(str(float(value)) if value else "0")
                field.setCursorPosition(0)

    def _load(self, pose: ViewPose) -> None:
        self.reference = pose.reference
        self._write(self._center, pose.center)
        self._write(self._zoom, pose.zoom)
        if cam := pose.camera:
            self._azimuth = cam.azimuth
            self._write(self._angles, (cam.azimuth, cam.elevation, cam.distance))
            self._write(self._eye, cam.vectors(pose.center)[0])
            self._write((self.roll,), (cam.roll,))
            self.parallel.setChecked(cam.parallel)
        self._update_fields()

    def values(self) -> ViewPose:
        """Read the active coordinate representation without rounding displayed values."""
        try:
            center = tuple(float(field.text()) for field in self._center)
            zoom = tuple(float(field.text()) for field in self._zoom)
            camera = None
            if self.view == FigureView.SURFACE:
                parallel = self.parallel.isChecked()
                roll = float(self.roll.text())
                if self.by_position.isChecked():
                    eye = float(self.eye_x.text()), float(self.eye_y.text()), float(self.eye_z.text())
                    camera = CameraAngles.from_eye(center, eye, parallel, roll=roll)
                    # At a pole, the eye alone cannot encode the plane's rotation.
                    if eye[:2] == center[:2]:
                        camera = replace(camera, azimuth=self._azimuth)
                else:
                    camera = CameraAngles(float(self.azimuth.text()), float(self.elevation.text()), roll,
                                          float(self.distance.text()), parallel)
        except ValueError as exc:
            raise ValueError("Enter numeric values. The camera position must differ from the target."
                             if self.view == FigureView.SURFACE else "Enter numeric coordinates and zoom factors.") from exc
        return ViewPose(self.reference, center, zoom, camera)

    def _switch_input(self, by_eye: bool) -> None:
        for field, label in zip(self._angles, (self.azimuth_label, self.elevation_label, self.distance_label)):
            field.setReadOnly(by_eye)
            label.setEnabled(not by_eye)
        for field, label in zip(self._eye, (self.eye_x_label, self.eye_y_label, self.eye_z_label)):
            field.setReadOnly(not by_eye)
            label.setEnabled(by_eye)
        self._update_fields()

    def _update_fields(self) -> None:
        try:
            pose = self.values()
        except ValueError:
            self.readout.clear()
            return
        if cam := pose.camera:
            self._azimuth = cam.azimuth
            if self.by_position.isChecked():
                self._write(self._angles, (cam.azimuth, cam.elevation, cam.distance))
            else:
                self._write(self._eye, cam.vectors(pose.center)[0])
            self.readout.setText(f"Visible height at target   {pose.spans[0]:.12g}")
        else:
            self.readout.setText("      ".join(f"{axis}   {lo:.10g} … {hi:.10g}"
                                               for axis, (lo, hi) in zip("XY", pose.ranges())))

    def _copy(self) -> None:
        try:
            QtWidgets.QApplication.clipboard().setText(self.values().text())
            show_cursor_tooltip("View copied", duration_ms=900, parent=self)
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "Copy view", str(exc))

    def _paste(self, relative: bool) -> None:
        try:
            pose = ViewPose.parse(QtWidgets.QApplication.clipboard().text())
            self._load(pose.transfer(self.reference, relative=relative))
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "Paste view", str(exc))

    def _current(self) -> None:
        try:
            self._load(self.controller.capture(self.view))
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "View parameters", str(exc))

    def _apply(self, close: bool) -> None:
        try:
            self.controller.apply(self.view, self.values())
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "Invalid view parameters", str(exc))
            return
        if close:
            self.accept()
        else:
            self._current()
