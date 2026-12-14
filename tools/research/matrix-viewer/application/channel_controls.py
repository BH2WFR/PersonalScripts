"""Read and apply channel values on the Qt controls shared by both viewer windows."""

from typing import TYPE_CHECKING

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from ..core.coordinates import Axis
from ..core.data_model import ViewMode
from ..core.render_style import (DEFAULT_DASH_SCALE, DEFAULT_LINE_COLOR, DEFAULT_LINE_WIDTH,
                                 DEFAULT_POINT_SIZE, JumpMode, LineStyle, PointShape)
from ..core.value_markers import MarkerStyle
from ..core.workspace import PlotPresentation, Setting
from ..views.profile_view import ProfileView
from ..views.surface_view import ProfileStyle

if TYPE_CHECKING:
    from .app import ViewerWindow


SETTINGS: tuple[str, ...] = (
    "filter_low", "filter_high", "filter_mode", "color_axis", "colormap",
    "max_edge", "max_points", "point_size", "auto_height", "height_scale", "db_floor",
    "image_style", "image_point_size", "surface_style",
    "crop_x_start", "crop_x_end", "crop_y_start", "crop_y_end",
    "crop_point_x_min", "crop_point_x_max", "crop_point_y_min", "crop_point_y_max",
    "show_nonfinite", "highlight_clipped", "nonfinite_size",
)


# Z shares the original scalar fields with ordinary matrix values.
COLOR_RANGE_FIELDS = {
    Axis.X: ("color_x_low", "color_x_high"),
    Axis.Y: ("color_y_low", "color_y_high"),
    Axis.Z: ("color_low", "color_high"),
}


class ChannelControls:
    """Translate between viewer widgets and plain values at the UI boundary."""

    def __init__(self, window: "ViewerWindow") -> None:
        self.window = window

    def read_profile(self, profile: ProfileView) -> dict[str, Setting]:
        """Read curve controls from the visible single/overlay profile widget."""
        return {"jump_mode": profile.jump_mode.currentIndex(),
                "jump_threshold": profile.jump_threshold.value(),
                "curve_style": profile.style_selector.currentIndex(),
                "profile_point_size": profile.point_size.value(),
                "profile_line_width": profile.line_width.value(),
                "profile_line_style": int(profile.line_style.currentData()),
                "profile_dash_scale": profile.dash_scale.value(),
                "profile_point_shape": str(profile.point_shape.currentData()),
                "curve_color": self.window.profile_view.color.name()}

    def read_presentation(self, profile: ProfileView) -> PlotPresentation:
        """Snapshot controls owned by the displayed plot, independently of the editing row."""
        surface = self.window.surface_view
        material = surface.canvas.material
        dx, dy, dz = material.offset
        return PlotPresentation(
            slice_direction=self.window.profile_direction.currentIndex(),
            slice_index=self.window.profile_index.value(), slice_selected=self.window._profile_selected,
            slice_auto_y=self.window._profile_auto_y, slice_style=self.window.profile_style.currentText(),
            slice_lift=self.window.profile_lift.value(), slice_opacity=self.window.profile_opacity.value(),
            slice_colors=(self.window._profile_color_2d.name(), self.window._profile_color_3d.name()),
            signal_grid=bool(profile.signal_pane.plot_item.getAxis("bottom").grid),
            derivative_grid=bool(profile.derivative_pane.plot_item.getAxis("bottom").grid),
            image_equal_xy=self.window.image_view.equal_xy_override,
            signal_equal_xy=profile.signal_pane.view_box.state["aspectLocked"] is not False,
            derivative_equal_xy=profile.derivative_pane.view_box.state["aspectLocked"] is not False,
            material_color=material.color, material_properties=material.properties,
            light_offset=(float(dx), float(dy), float(dz)), light_source=material.source,
            mesh_lines=surface.mesh_line_preferences, face_edges=surface.face_edges,
            parallel=self.window.parallel.isChecked(),
            axis_scale=surface.canvas.axis_scale, equal_xy=surface.equal_xy_locked, z_range=surface.z_view_range)

    def apply_presentation(self, state: PlotPresentation, profile: ProfileView, *, y_locked: bool) -> None:
        """Restore plot settings with signals blocked while controls change owner."""
        window = self.window
        surface = window.surface_view
        material = surface.canvas.material
        material.color = state.material_color
        material.properties = state.material_properties
        material.offset = np.array(state.light_offset)
        material.source = state.light_source
        surface.mesh_line_preferences = state.mesh_lines
        surface.set_face_edges(state.face_edges)
        surface.canvas.axis_scale = state.axis_scale
        surface.equal_xy_locked = state.equal_xy
        surface.z_view_range = state.z_range
        with QtCore.QSignalBlocker(window.parallel):
            window.parallel.setChecked(state.parallel)
        surface.canvas.set_parallel_projection(state.parallel)
        window._profile_color_2d, window._profile_color_3d = map(QtGui.QColor, state.slice_colors)
        window._set_color_icon(window.profile_color_2d_button, window._profile_color_2d)
        window._set_color_icon(window.profile_color_3d_button, window._profile_color_3d)
        window.image_view.set_profile_color(window._profile_color_2d)
        with (QtCore.QSignalBlocker(window.profile_direction), QtCore.QSignalBlocker(window.profile_index),
              QtCore.QSignalBlocker(window.profile_style), QtCore.QSignalBlocker(window.profile_lift),
              QtCore.QSignalBlocker(window.profile_opacity)):
            window.profile_direction.setCurrentIndex(state.slice_direction)
            # The incoming crop may lie outside the previous spin box range.
            window.profile_index.setRange(min(window.profile_index.minimum(), state.slice_index),
                                        max(window.profile_index.maximum(), state.slice_index))
            window.profile_index.setValue(state.slice_index)
            window.profile_style.setCurrentText(state.slice_style)
            window.profile_lift.setValue(state.slice_lift)
            window.profile_opacity.setValue(state.slice_opacity)
        window._profile_selected = state.slice_selected
        surface.profile_style = ProfileStyle(state.slice_style)
        window.profile_style_options.setCurrentIndex(0 if surface.profile_style == ProfileStyle.RAISED_CURVE else 1)
        surface.profile_color = window._profile_color_3d.name()
        surface.profile_lift = state.slice_lift / 100
        surface.section_opacity = state.slice_opacity / 100
        if state.slice_auto_y != window._profile_auto_y:
            window._set_profile_auto_y(state.slice_auto_y)
        window.image_view.set_equal_xy(state.image_equal_xy)
        for pane, grid, equal_xy in ((profile.signal_pane, state.signal_grid, state.signal_equal_xy),
                                      (profile.derivative_pane, state.derivative_grid, state.derivative_equal_xy)):
            pane.view_box.setAspectLocked(equal_xy and not y_locked, ratio=1)
            pane.plot_item.showGrid(x=grid, y=grid, alpha=.2)

    def read_settings(self, profile: ProfileView) -> dict[str, Setting]:
        """Capture the current values, including drafts in text fields."""
        window = self.window
        settings: dict[str, Setting] = {}
        for name in SETTINGS:
            widget = getattr(window, name)
            if isinstance(widget, QtWidgets.QLineEdit):
                settings[name] = widget.text()
            elif isinstance(widget, QtWidgets.QComboBox):
                settings[name] = widget.currentText()
            elif isinstance(widget, QtWidgets.QCheckBox):
                settings[name] = widget.isChecked()
            elif isinstance(widget, (QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox)):
                settings[name] = widget.value()
        ranges = window.color_ranges.copy()
        ranges[window.active_color_axis] = window.color_low.text(), window.color_high.text()
        for axis, (low, high) in COLOR_RANGE_FIELDS.items():
            settings[low], settings[high] = ranges.get(axis, ("", ""))
        settings.update(self.read_profile(profile))
        settings["clip_color"] = window._clip_color.name()
        settings.update({f"nonfinite_{kind.name.lower()}_color": color.name()
                         for kind, color in window._nonfinite_colors.items()})
        return settings

    def apply_settings(self, settings: dict[str, Setting], mode: ViewMode, *, restore_views: bool) -> None:
        """Restore an effective settings snapshot, optionally leaving the visible plot alone."""
        window = self.window
        for name in SETTINGS:
            if name not in settings:
                continue
            value = settings[name]
            widget = getattr(window, name)
            with QtCore.QSignalBlocker(widget):
                if isinstance(widget, QtWidgets.QLineEdit):
                    widget.setText(str(value))
                elif isinstance(widget, QtWidgets.QComboBox):
                    widget.setCurrentText(str(value))
                elif isinstance(widget, QtWidgets.QCheckBox):
                    widget.setChecked(bool(value))
                elif isinstance(widget, QtWidgets.QSpinBox):
                    widget.setValue(int(value))
                elif isinstance(widget, QtWidgets.QDoubleSpinBox):
                    widget.setValue(float(value))
        window.color_ranges = {axis: (str(settings.get(low, "")), str(settings.get(high, "")))
                               for axis, (low, high) in COLOR_RANGE_FIELDS.items()}
        window.sync_color_axis(mode, restoring=True)
        for profile in (window.profile_view, window.overlay_profile) if restore_views else ():
            previous_jump = (profile.jump_mode.currentIndex(), profile.jump_threshold.value())
            with (QtCore.QSignalBlocker(profile.jump_mode), QtCore.QSignalBlocker(profile.jump_threshold),
                  QtCore.QSignalBlocker(profile.style_selector), QtCore.QSignalBlocker(profile.point_size),
                  QtCore.QSignalBlocker(profile.line_width), QtCore.QSignalBlocker(profile.line_style),
                  QtCore.QSignalBlocker(profile.point_shape), QtCore.QSignalBlocker(profile.dash_scale)):
                profile.jump_mode.setCurrentIndex(int(settings.get("jump_mode", JumpMode.GAPS_ONLY)))
                profile.jump_threshold.setValue(float(settings.get("jump_threshold", 1.0)))
                profile.style_selector.setCurrentIndex(int(settings.get("curve_style", 0)))
                profile.point_size.setValue(float(settings.get("profile_point_size", DEFAULT_POINT_SIZE)))
                profile.line_width.setValue(float(settings.get("profile_line_width", DEFAULT_LINE_WIDTH)))
                profile.line_style.setCurrentIndex(profile.line_style.findData(int(settings.get("profile_line_style", LineStyle.SOLID.value))))
                profile.dash_scale.setValue(float(settings.get("profile_dash_scale", DEFAULT_DASH_SCALE)))
                profile.sync_dash_control()
                profile.point_shape.setCurrentIndex(profile.point_shape.findData(str(settings.get("profile_point_shape", PointShape.CIRCLE.value))))
                profile.sync_jump_controls()
            if profile is window.profile_view and previous_jump != (profile.jump_mode.currentIndex(), profile.jump_threshold.value()):
                profile._invalidate_derivative()
        window._clip_color = QtGui.QColor(str(settings.get("clip_color", "#ff0000")))
        window._set_color_icon(window.clip_color_button, window._clip_color)
        for kind, default in MarkerStyle().colors():
            color = QtGui.QColor(str(settings.get(f"nonfinite_{kind.name.lower()}_color", default)))
            window._nonfinite_colors[kind] = color
            window._set_color_icon(window.nonfinite_color_buttons[kind], color)
        window._sync_marker_controls()
        if restore_views:
            window.profile_view.color = QtGui.QColor(str(settings.get("curve_color", DEFAULT_LINE_COLOR)))
            window.image_view.set_marker_style(window._marker_style())
            window.profile_view.set_marker_style(window._marker_style())
            window.image_view.set_clip_color(window._clip_color)
            window.profile_view.set_clip_color(window._clip_color)
            window.surface_view.set_clip_color(window._clip_color.name())
        window._sync_height_slider()
        window.height_scale.setEnabled(not window.auto_height.isChecked())
        window.height_slider.setEnabled(not window.auto_height.isChecked())
