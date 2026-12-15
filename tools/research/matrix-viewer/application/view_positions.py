"""Transfer numeric view parameters between prepared canvases and comparison windows."""

from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6 import QtCore, QtWidgets
from utils.qt_widgets import show_cursor_tooltip

from ..core.view_pose import Reference, ViewPose
from ..dialogs.view_pose_dialog import ViewPoseDialog
from ..views.figure_export import FigureView

if TYPE_CHECKING:
    from .channel_window import ChannelWindow


class ViewPositions:
    """Edit only the requested view, without fitting or activating other tabs."""

    def __init__(self, window: "ChannelWindow") -> None:
        self.window = window

    def available(self, view: FigureView) -> bool:
        """Check readiness without computing geometry, curves or bounds."""
        return self.window.scaling.available(view) and (view != FigureView.SURFACE or not self.window._surface_dirty)

    def capture(self, view: FigureView) -> ViewPose:
        """Capture actual ranges or camera in the current displayed coordinates."""
        if not self.available(view):
            raise ValueError("Wait for the selected view to finish rendering.")
        if view == FigureView.SURFACE:
            return self.window.surface_view.canvas.view_pose()
        box = self.window.scaling.box(view)
        bounds = box.data_bounds()
        if bounds is None:
            raise ValueError("No plotted data is available.")
        visible = tuple((float(lo), float(hi)) for lo, hi in box.viewRange())
        return ViewPose.from_plot(Reference.from_bounds(bounds), visible)

    def apply(self, view: FigureView, pose: ViewPose) -> None:
        """Apply exact framing after validation, keeping the user's default projection."""
        window = self.window
        if not self.available(view):
            raise ValueError("The selected view is no longer ready.")
        if (view == FigureView.SURFACE) != (pose.camera is not None):
            raise ValueError("A 3D camera and a flat plot cannot exchange view parameters.")
        if pose.camera is not None:
            window.surface_view.canvas.apply_view_pose(pose)
            parallel = pose.camera.parallel
            with QtCore.QSignalBlocker(window.parallel):
                window.parallel.setChecked(parallel)
            window.surface_state.edit(lambda profile: replace(profile, parallel=parallel), remember=False)
            window._surface_reset = False
        else:
            x, y = pose.ranges()
            if view != FigureView.IMAGE and window.scaling.y_range_lock:
                window.scaling.set_y_range_lock(False)
            window.scaling.set_ranges(view, x, y)
        window.view_settings.refresh()

    def copy(self, view: FigureView) -> None:
        """Copy a portable text snapshot to the system clipboard."""
        try:
            text = self.capture(view).text()
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self.window, "Copy view", str(exc))
            return
        QtWidgets.QApplication.clipboard().setText(text)
        show_cursor_tooltip("View copied", duration_ms=900, parent=self.window)

    def paste(self, view: FigureView, *, relative: bool = False) -> None:
        """Apply the clipboard snapshot using absolute or data-relative framing."""
        try:
            source = ViewPose.parse(QtWidgets.QApplication.clipboard().text())
            target = self.capture(view).reference
            self.apply(view, source.transfer(target, relative=relative))
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self.window, "Paste view", str(exc))

    def show(self, view: FigureView) -> None:
        """Open the editor with an independent draft of the current parameters."""
        try:
            dialog = ViewPoseDialog(self, view, self.capture(view))
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self.window, "View parameters", str(exc))
            return
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()
