"""Linked raw, signal, slice, derivative and spatial canvases for either window."""

from PySide6 import QtWidgets
from vtkmodules.vtkRenderingCore import vtkCamera

from .channel_navigation import ChannelView, SwitchViewState
from .profile_view import ProfileView

from ..forms.ui_viewer_panel import Ui_ViewerPanel


class ViewerPanel(QtWidgets.QWidget, Ui_ViewerPanel):
    """Own a set of plots and their tab/splitter layout independently of file management."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setupUi(self)

    def capture_navigation(self, profile: ProfileView, *, surface_reset: bool) -> ChannelView:
        """Copy the plot ranges and camera without sharing mutable VTK state."""
        boxes = (self.image_view.view_box, profile.view_box, profile.derivative_pane.view_box)
        ranges = tuple(((float(x[0]), float(x[1])), (float(y[0]), float(y[1])))
                       for box in boxes for x, y in (box.viewRange(),))
        camera = vtkCamera()
        camera.DeepCopy(self.surface_view.canvas.camera)
        surface_frame = self.surface_view.canvas.frame
        bounds = surface_frame.visible_bounds if not surface_reset and surface_frame is not None else None
        navigation = SwitchViewState(ranges, camera, not profile._derivative_reset, bounds)
        return ChannelView(self.tabs.currentIndex(), profile.tabs.currentIndex(), navigation)

    def restore_navigation(self, state: SwitchViewState, *, keep_camera: bool, parallel: bool) -> None:
        """Restore visible ranges without computing hidden derivatives or meshes."""
        boxes = (self.image_view.view_box, self.profile_view.view_box, self.profile_view.derivative_pane.view_box)
        for box, (x, y) in zip(boxes, state.ranges):
            box.setRange(xRange=x, yRange=y, padding=0)
        self.profile_view._derivative_reset = not state.derivative_ready
        if keep_camera:
            self.surface_view.canvas.camera.DeepCopy(state.camera)
            self.surface_view.canvas.set_parallel_projection(parallel)
            self.surface_view.canvas.reset_camera_clipping_range()
            self.surface_view.canvas.render()
