"""Embedded VTK height field with explicit mouse bindings and source picking.

Requirements: PySide6, numpy, pyvista, pyvistaqt and vtk.
Usage: SurfaceView is the matrix viewer's 3D tab.
Single and overlaid slice markers use the shared 3D selection color.
Clipping caps retain their geometry when optional highlight coloring is off.
Point rendering uses sampled source vertices without interpolated mesh edges;
its pixel size applies to matrices and XYZ clouds, including overlay layers.
Z tick labels show source Value, undoing both height and scene scaling. Small
or large ranges use an explicit power-of-ten suffix. Overlays use the alignment
reference's value coordinates (first visible layer if the reference is hidden).
Scene axis multipliers are a separate display transform shared by meshes,
clipping caps and slice markers. Picking and tick ranges undo that transform;
per-matrix height/alignment remains independent and numeric exports are untouched.
The default-on XY scene lock keeps X/Y multipliers equal; either axis's scale
edits/reset apply to both, while Z remains independent. Unlock allows stretching.
Optional view-wide Z bounds clip only rendering and set the axis/camera box.
They use displayed height/alignment coordinates before scene multipliers, are
independent of scalar color bounds, and survive geometry and slice updates.
Rounded XYZ ticks run across their axes; precise color/Z ranges use compact Qt
information strips above/below the scene, with the normal application font.
Tick density follows scaled axis lengths: compressed axes use fewer labels at
correct source coordinates; long axes keep VTK's rounded automatic steps.
Automatic Z axes round the annotation box with a fixed four-tick budget, so
scene scaling cannot change its source-value extent. Strongly compressed Z axes
omit intermediate labels; enlarged axes use denser native rounded ticks.
Manual/locked Z boxes retain their exact bounds.
Optional endpoint-inclusive Z/color ticks survive scene rebuilds, default off.
An independent expand-only Z range lock accumulates the geometry box across
matrices, overlays and height changes. Turning it off restores manual/auto Z
bounds; scalar color locking remains shared by 2D/3D and entirely separate.
Orbit and roll keep the picked world point at its original screen position.
Dragging on the background uses the press position at the camera's focal depth.
"""

import math
from dataclasses import replace
from enum import StrEnum
from itertools import product

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
import pyvista as pv
from pyvistaqt import QtInteractor
from vtkmodules.vtkRenderingCore import vtkActor, vtkCellPicker
from vtkmodules.vtkCommonMath import vtkMatrix4x4
from vtkmodules.vtkCommonDataModel import vtkPlane
from vtkmodules.vtkCommonCore import vtkDataArray, vtkDoubleArray, vtkStringArray

from utils.qt_widgets import on_layout_metrics_change
from ..core.data_model import (DEFAULT_CLIP_COLOR, LUMINANCE_WEIGHTS, ColorArray, FilterMode, FloatArray,
                               Frame, SurfaceData, format_sample, sample_cloud, sample_grid)
from ..core.coordinates import Axis, AxisMap
from ..core.cloud_patches import PatchProgress, PatchSettings, patch_surface
from ..core.cloud_sampling import CloudPlan
from ..core.grid_sampling import OVERVIEW_EDGE, REFINE_DELAY_MS, GridPlan
from ..core.workspace import RenderLayer, profile_series
from ..core.surface_profiles import SurfaceProfile
from ..core.view_pose import CameraAngles, Reference, ViewPose
from .cursor_readings import CursorSample, raster_sample
from ..core.render_style import DEFAULT_POINT_SIZE, FaceEdges, LightLevels, LightSource, MaterialProperties, SurfaceColoring, SurfaceStyle
from .surface_lighting import (SurfaceLighting, apply_face_edges, apply_glossy_material, apply_light_levels, apply_light_source,
                               apply_material_properties, apply_original_colors, attach_model_colors, set_material_color)
from .plot_support import PAN_MARGIN_PIXELS, NavigationLimits, RangeLabel, minimum_axis_pixels
from ..forms.ui_surface_view import Ui_SurfaceView

HOVER_INTERVAL_MS = 35
ROTATION_DEGREES_PER_PIXEL = 0.45
ZOOM_FACTOR = 1.15
DEFAULT_PROFILE_COLOR = "#ff1111"
DEFAULT_PROFILE_LIFT = 0.01
DEFAULT_SECTION_OPACITY = 0.65
SECTION_HEIGHT_PADDING = 0.05
SOURCE_COLOR_FIELD = "SourceColor"
SOURCE_INDEX_FIELD = "SourceIndex"
AXIS_LABEL_FORMAT = "%.6g"
Z_SCIENTIFIC_MIN = 0.1
Z_SCIENTIFIC_MAX = 10_000.0
MIN_LABEL_EXPONENT = -308
MIN_AXIS_SCALE = 1e-12
MAX_AXIS_SCALE = 1e12
FULL_AXIS_TICK_BUDGET = 8
AUTO_Z_TICK_BUDGET = 4
COMPRESSED_Z_AXIS_RATIO = 0.1
type SamplingPlan = GridPlan | CloudPlan | PatchSettings


def _build_sample(frame: Frame, plan: SamplingPlan, progress: PatchProgress) -> SurfaceData:
    if isinstance(plan, CloudPlan):
        return sample_cloud(frame, plan)
    if isinstance(plan, GridPlan):
        return sample_grid(frame, plan)
    return patch_surface(frame, plan, progress)


def _rounded_axis_ticks(lower: float, upper: float, count: int) -> tuple[float, ...]:
    """Cover a finite range with at most four evenly spaced, rounded labels.

    Annotation bounds may expand, but data and clipping bounds never change.
    Two-label budgets use rounded endpoints; other budgets use 1/2/5 steps.
    Empty output leaves extreme/unrepresentable ranges to VTK's automatic path.
    """
    span = upper - lower
    if not math.isfinite(span) or span <= 0:
        return ()
    desired = span / (count - 1)
    decade = 10.0 ** math.floor(math.log10(desired)) if desired > 0 else 0.0
    if not decade:
        return ()
    for _ in range(4):
        for factor in (1.0, 2.0, 5.0):
            step = factor * decade
            if (step < desired and not math.isclose(step, desired, rel_tol=1e-12)) or not math.isfinite(step) or step == 0:
                continue
            if not all(math.isfinite(value / step) for value in (lower, upper)):
                return ()
            endpoints: list[float] = []
            for value in (lower / step, upper / step):
                nearest = round(value)
                endpoints.append(float(nearest) if abs(value - nearest) <= 8 * math.ulp(value) else value)
            first, last = math.floor(endpoints[0]), math.ceil(endpoints[1])
            if last <= first:
                return ()
            if count == 2:
                values = (first * step, last * step)
            elif last - first + 1 <= count:
                values = tuple((first + index) * step for index in range(last - first + 1))
            else:
                continue
            return values if all(math.isfinite(value) for value in values) else ()
        decade *= 10
    return ()


class ProfileStyle(StrEnum):
    """Geometry used to mark a selected row or column in the 3D view."""

    RAISED_CURVE = "Raised curve"
    SECTION_PLANE = "Translucent section"


class Gesture(StrEnum):
    """Camera operation captured when a mouse button is pressed."""

    PAN = "pan"
    ORBIT = "orbit"
    ROLL = "roll"
    LIGHT = "light"
    MOVE_LIGHT = "move_light"


class SurfaceCanvas(QtInteractor):
    """VTK canvas whose Qt events implement the viewer's exact mouse bindings.

    Args:
        parent: Owning Qt widget.

    Signals:
        coordinate_changed: Source sample text, or an explicit no-hit message.
    """

    coordinate_changed = QtCore.Signal(str)
    cursor_samples = QtCore.Signal(str, str, object)
    single_cursor_sample = QtCore.Signal(str, str, str, str)
    fit_requested = QtCore.Signal()
    gesture_finished = QtCore.Signal()
    light_moved = QtCore.Signal()

    @property
    def annotation_color(self) -> str:
        """Use whichever of black or white gives higher contrast on the 3D background."""
        luminance = np.dot(self.background_color.srgb_to_linear().float_rgb, LUMINANCE_WEIGHTS)
        return "#ffffff" if luminance < math.sqrt(0.05 * 1.05) - 0.05 else "#000000"

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent=parent, auto_update=False, multi_samples=0)
        self.set_background(SurfaceProfile().background)
        self.frame: Frame | None = None
        self.layers: list[tuple[vtkActor, RenderLayer]] = []
        self.axis_scale = (1.0, 1.0, 1.0)
        self.navigation = NavigationLimits()
        self.material = SurfaceLighting()
        on_layout_metrics_change(self, self._sync_marker_width)
        # Only intersect the handle mesh. A depth-buffer pick misses the hidden
        # interior of the outlined sphere and can select the foreground model.
        self._light_picker = vtkCellPicker()
        self._light_picker.SetTolerance(0.)
        self._light_picker.PickFromListOn()
        self._light_picker.AddPickList(self.material.marker)
        self._light_wheel_anchor: QtCore.QPointF | None = None
        self.fit_view_angle = self.camera.GetViewAngle()
        self._last = QtCore.QPointF()
        self._press_position = QtCore.QPointF()
        self._action: Gesture | None = None
        self._pivot: tuple[float, float, float] | None = None
        self._pending_hover: QtCore.QPointF | None = None
        self._hover_timer = QtCore.QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(HOVER_INTERVAL_MS)
        self._hover_timer.timeout.connect(self._pick_pending)
        self.picker = vtkCellPicker()
        self.picker.SetTolerance(0.008)
        self.picker.PickFromListOn()
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setAcceptDrops(False)

    def _sync_marker_width(self) -> None:
        self.material.set_marker_pixel_ratio(self.devicePixelRatioF())
        if self.material.movable:
            self.render()

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        """Start pan, orbit or roll according to button and modifier state.

        Args:
            event: Native Qt mouse press; handled without VTK default bindings.
        """
        self._last = event.position()
        self._light_wheel_anchor = None
        self._press_position = self._last
        self._hover_timer.stop()
        modifiers = event.modifiers()
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._action = (Gesture.MOVE_LIGHT if modifiers == QtCore.Qt.KeyboardModifier.NoModifier and self._over_light(self._last) else
                            Gesture.LIGHT if self.material.movable and modifiers == QtCore.Qt.KeyboardModifier.ShiftModifier else
                            Gesture.ROLL if modifiers & QtCore.Qt.KeyboardModifier.AltModifier else
                            Gesture.ORBIT if modifiers & QtCore.Qt.KeyboardModifier.ControlModifier
                            else Gesture.PAN)
        elif event.button() == QtCore.Qt.MouseButton.RightButton:
            self._action = Gesture.ROLL
        elif event.button() == QtCore.Qt.MouseButton.MiddleButton:
            if modifiers & QtCore.Qt.KeyboardModifier.ControlModifier:
                self._action = Gesture.PAN
            elif modifiers & QtCore.Qt.KeyboardModifier.AltModifier:
                self._action = Gesture.ROLL
            else:
                self._action = Gesture.ORBIT
        else:
            self._action = None
        if self._action in (Gesture.ORBIT, Gesture.ROLL):
            self._pivot = self._rotation_pivot(self._last)
        event.accept()

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        """End the active camera gesture and schedule a coordinate readout.

        Args:
            event: Native Qt release event.
        """
        self._action = None
        self._pivot = None
        self._pending_hover = event.position()
        self._hover_timer.start()
        self.gesture_finished.emit()
        event.accept()

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        """Move the camera during a drag, or throttle continuous hover picking.

        Args:
            event: Native Qt movement event in logical widget pixels.
        """
        position = event.position()
        self._release_light_wheel_if_moved(position)
        delta = position - self._last
        if self._action in (Gesture.LIGHT, Gesture.MOVE_LIGHT):
            bounds = self._navigation_box()
            if self.material.movable and bounds is not None:
                if self._action == Gesture.MOVE_LIGHT:
                    shift = self._screen_shift(self._last, position, self.material.light.position)
                    self.material.translate(shift, bounds)
                else:
                    self.material.orbit(delta.x(), delta.y(), self._camera_basis())
                    self.material.position(bounds)
                self.render_light()
            self._last = position
            event.accept()
            return
        if self._action == Gesture.PAN:
            self._pan(self._last, position)
        elif self._pivot is not None and self._action in (Gesture.ORBIT, Gesture.ROLL):
            camera = self.camera
            anchor = camera.GetViewTransformObject().TransformPoint(self._pivot)
            if self._action == Gesture.ORBIT:
                camera.Azimuth(-delta.x() * ROTATION_DEGREES_PER_PIXEL)
                camera.Elevation(delta.y() * ROTATION_DEGREES_PER_PIXEL)
            else:
                camera.Roll(-self._roll_angle(position))
            camera.OrthogonalizeViewUp()
            # Preserve both screen position and depth, including in perspective.
            moved = camera.GetViewTransformObject().TransformPoint(self._pivot)
            shift = np.subtract(moved, anchor) @ self._camera_basis()
            eye, focus = np.asarray(camera.GetPosition()), np.asarray(camera.GetFocalPoint())
            camera.SetPosition(*(eye + shift))
            camera.SetFocalPoint(*(focus + shift))
        else:
            self._pending_hover = position
            if not self._hover_timer.isActive():
                self._hover_timer.start()
        if self._action is not None:
            self.refresh_clipping()
            self.render()
        self._last = position
        event.accept()

    def _roll_angle(self, position: QtCore.QPointF) -> float:
        """Follow arcs around the press point; radial horizontal drags also turn the view."""
        old, new = self._last - self._press_position, position - self._press_position
        r0, r1 = math.hypot(old.x(), old.y()), math.hypot(new.x(), new.y())
        # An arc through the pivot has no defined angle. Use linear motion
        # there to avoid a half-turn when the cursor crosses the press point.
        threshold = QtWidgets.QApplication.startDragDistance()
        dot = old.x() * new.x() + old.y() * new.y()
        cross = old.x() * new.y() - old.y() * new.x()
        crosses_center = dot < 0 and abs(cross) <= threshold * math.hypot(new.x() - old.x(), new.y() - old.y())
        if min(r0, r1) <= threshold or crosses_center:
            return (new.x() - old.x()) * ROTATION_DEGREES_PER_PIXEL
        radial_x = (r1 - r0) * new.x() / r1
        return math.degrees(math.atan2(cross, dot)) + radial_x * ROTATION_DEGREES_PER_PIXEL

    def _camera_basis(self) -> FloatArray:
        """Return the camera's world-to-eye rotation without its translation."""
        matrix = self.camera.GetViewTransformMatrix()
        return np.array([[matrix.GetElement(i, j) for j in range(3)] for i in range(3)])

    def _release_light_wheel_if_moved(self, position: QtCore.QPointF) -> None:
        """Keep a wheel gesture on the light even if its marker shrinks or becomes occluded."""
        anchor = self._light_wheel_anchor
        if anchor is not None and (position - anchor).manhattanLength() >= QtWidgets.QApplication.startDragDistance():
            self._light_wheel_anchor = None

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:
        """Zoom using wheel steps, supporting perspective and parallel cameras.

        Args:
            event: Qt wheel event; trackpad pixel deltas are also accepted.
        """
        steps = event.angleDelta().y() / 120
        if not steps:
            steps = event.pixelDelta().y() / 120
        if not steps:
            event.accept()
            return
        bounds = self._navigation_box()
        if self.material.movable and bounds is not None:
            position = event.position()
            self._release_light_wheel_if_moved(position)
            explicit = self._action == Gesture.MOVE_LIGHT or event.modifiers() == QtCore.Qt.KeyboardModifier.ShiftModifier
            if not explicit and self._light_wheel_anchor is None and self._over_light(position):
                self._light_wheel_anchor = position
            if explicit or self._light_wheel_anchor is not None:
                self.material.move_in_depth(steps, self.camera, bounds)
                self.render_light()
                event.accept()
                return
        factor = ZOOM_FACTOR ** max(-100, min(100, steps))
        if self.camera.GetParallelProjection():
            scale = self.camera.GetParallelScale()
            if bounds is not None and self.navigation.zoom_out and factor < 1:
                factor = max(factor, scale / self._zoom_out_limit(bounds))
            self.camera.SetParallelScale(scale / factor)
        else:
            self._perspective_zoom(factor, bounds)
        self.refresh_clipping()
        self.render()
        event.accept()

    def _perspective_zoom(self, factor: float, bounds: FloatArray | None) -> None:
        """Use the lens for close inspection and camera travel for distant views.

        Dolly alone converges on the focal plane, so points at other depths stop
        growing and a focal-plane pan becomes imperceptible. Split a wheel step
        at the fitted viewing distance, reversing the lens change first on zoom out.
        """
        camera = self.camera
        distance = camera.GetDistance()
        tangent = math.tan(math.radians(camera.GetViewAngle()) / 2)
        if factor > 1:
            fit = self._fit_distance(bounds) if bounds is not None else distance
            travel = min(factor, max(1.0, distance / fit))
            lens = factor / travel
        else:
            normal = math.tan(math.radians(self.fit_view_angle) / 2)
            lens = max(factor, min(1.0, tangent / normal))
            travel = factor / lens
        if lens != 1:
            camera.SetViewAngle(math.degrees(2 * math.atan(tangent / lens)))
        if bounds is not None and self.navigation.zoom_out and travel < 1:
            travel = max(travel, distance / self._zoom_out_limit(bounds))
        if travel != 1:
            camera.Dolly(travel)

    def _fit_distance(self, bounds: FloatArray) -> float:
        """Perspective distance fitting the bounds at the normal lens angle."""
        radius = math.hypot(*(bounds[:, 1] - bounds[:, 0])) / 2 or 1.0
        aspect = max(self.renderer.GetTiledAspectRatio(), 1e-9)
        tangent = math.tan(math.radians(self.fit_view_angle) / 2)
        dimension = 1 / aspect if self.camera.GetUseHorizontalViewAngle() else aspect
        return radius / math.sin(math.atan(tangent * min(1.0, dimension)))

    def view_pose(self) -> ViewPose:
        """Capture framing in displayed world units, excluding the light handle."""
        bounds = self._navigation_box()
        if bounds is None:
            raise ValueError("A 3D view needs visible geometry.")
        reference = Reference.from_bounds(tuple((float(lo), float(hi)) for lo, hi in bounds))
        camera = self.camera
        focus = camera.GetFocalPoint()
        angles = CameraAngles.from_eye(focus, camera.GetPosition(), bool(camera.GetParallelProjection()),
                                       up=camera.GetViewUp())
        if angles.parallel:
            height = 2 * camera.GetParallelScale()
        else:
            height = 2 * angles.distance * math.tan(math.radians(camera.GetViewAngle()) / 2)
            if camera.GetUseHorizontalViewAngle():
                height /= max(self.renderer.GetTiledAspectRatio(), 1e-9)
        return ViewPose(reference, focus, (reference.size[0] / height,), angles)

    def apply_view_pose(self, pose: ViewPose) -> None:
        """Validate on a private camera before updating the existing observed camera once."""
        angles = pose.camera
        if angles is None:
            raise ValueError("A 3D camera is required.")
        eye, up = angles.vectors(pose.center)
        camera = self.camera.copy()
        camera.SetFocalPoint(*pose.center)
        camera.SetPosition(*eye)
        camera.SetViewUp(*up)
        camera.OrthogonalizeViewUp()
        camera.SetParallelProjection(angles.parallel)
        half_height = pose.spans[0] / 2
        if half_height <= 0 or not math.isfinite(1 / half_height):
            raise ValueError("Zoom is outside the supported camera range.")
        if angles.parallel:
            camera.SetParallelScale(half_height)
        else:
            if camera.GetUseHorizontalViewAngle():
                half_height *= self.renderer.GetTiledAspectRatio()
            angle = math.degrees(2 * math.atan2(half_height, angles.distance))
            camera.SetViewAngle(angle)
            if not math.isclose(camera.GetViewAngle(), angle, rel_tol=1e-10):
                raise ValueError("Zoom and distance produce an unsupported perspective angle.")
        if not math.isclose(camera.GetDistance(), angles.distance, rel_tol=1e-7):
            raise ValueError("Camera distance is outside the supported range.")
        self.camera.DeepCopy(camera)
        self.refresh_clipping()
        self.render()

    def set_parallel_projection(self, parallel: bool) -> None:
        """Switch projection while preserving the visible size at the focal plane."""
        camera = self.camera
        if bool(camera.GetParallelProjection()) == parallel:
            return
        aspect = self.renderer.GetTiledAspectRatio() if camera.GetUseHorizontalViewAngle() else 1.0
        distance = camera.GetDistance()
        if parallel:
            tangent = math.tan(math.radians(camera.GetViewAngle()) / 2)
            camera.SetParallelScale(distance * tangent / aspect)
        else:
            tangent = camera.GetParallelScale() * aspect / distance
            normal = math.tan(math.radians(self.fit_view_angle) / 2)
            if tangent > normal:
                camera.Dolly(normal / tangent)
                tangent = normal
            camera.SetViewAngle(math.degrees(2 * math.atan(tangent)))
        camera.SetParallelProjection(parallel)
        self.refresh_clipping()
        self.render()

    def _zoom_out_limit(self, bounds: FloatArray) -> float:
        """Largest camera distance (parallel scale in orthographic mode) allowed by all visible axes.

        Measure each axis through the center of a fitted box with the current
        orientation, so panning does not change its reference length.
        """
        spans = bounds[:, 1] - bounds[:, 0]
        radius = math.hypot(*spans) / 2 or 1.0
        aspect = max(self.renderer.GetTiledAspectRatio(), 1e-9)
        parallel = self.camera.GetParallelProjection()
        height = max(1, self.height())
        if parallel:
            fit = radius / min(1.0, aspect)
            pixel_factor = height / 2
        else:
            tangent = math.tan(math.radians(self.camera.GetViewAngle()) / 2)
            horizontal = self.camera.GetUseHorizontalViewAngle()
            fit = self._fit_distance(bounds)
            pixel_factor = (max(1, self.width()) if horizontal else height) / (2 * tangent)

        rotation = self.camera.GetViewTransformMatrix()
        limit = math.inf
        for axis, span in enumerate(spans):
            transverse = math.hypot(rotation.GetElement(0, axis), rotation.GetElement(1, axis))
            if span <= 0 or transverse <= 1e-12:
                continue
            projected = span * transverse * pixel_factor
            half_depth = 0.0 if parallel else span * rotation.GetElement(2, axis) / 2
            # Perspective endpoints have depths d ± half_depth, giving a
            # projected length of projected / (d - half_depth²/d).
            fitted_px = projected / (fit - half_depth * (half_depth / fit))
            ratio = projected / minimum_axis_pixels(fitted_px)
            distance = ratio / 2 + math.hypot(ratio / 2, half_depth)
            limit = min(limit, distance)
        return limit if math.isfinite(limit) else 2 * fit

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        """Keep VTK shortcuts from changing interaction or closing the canvas.

        Args:
            event: Native key press. F resets the camera; other keys propagate.
        """
        if event.key() == QtCore.Qt.Key.Key_F:
            self.fit_requested.emit()
            event.accept()
        else:
            event.ignore()

    def keyReleaseEvent(self, event: QtGui.QKeyEvent) -> None:
        """Release keys without forwarding them to VTK's default shortcut map.

        Args:
            event: Native Qt key release.
        """
        event.ignore()

    def leaveEvent(self, event: QtCore.QEvent) -> None:
        """Clear stale hover text when the cursor leaves the canvas.

        Args:
            event: Qt widget leave notification.
        """
        self._light_wheel_anchor = None
        self._hover_timer.stop()
        self.coordinate_changed.emit("Outside surface")
        event.accept()

    def _display_point(self, position: QtCore.QPointF) -> tuple[float, float]:
        width, height = self.render_window.GetSize()
        return (position.x() * width / max(self.width(), 1),
                (self.height() - position.y() - 1) * height / max(self.height(), 1))

    def _over_light(self, position: QtCore.QPointF) -> bool:
        """Hit the entire sphere in either projection, even through opaque geometry."""
        if not self.material.movable:
            return False
        x, y = self._display_point(position)
        return bool(self._light_picker.Pick(x, y, 0., self.renderer))

    def refresh_clipping(self) -> None:
        """Include the light handle in clipping, but exclude it from data bounds and fitting."""
        marker = self.material.marker
        marker.SetUseBounds(self.material.movable)
        try:
            self.reset_camera_clipping_range()
        finally:
            marker.UseBoundsOff()

    def render_light(self, *, moved: bool = True) -> None:
        """Update clipping and report interactive edits to the scene light."""
        if moved:
            self.light_moved.emit()
        self.refresh_clipping()
        self.render()

    def _rotation_pivot(self, position: QtCore.QPointF) -> tuple[float, float, float]:
        """Pick visible geometry once, or unproject the cursor onto the focal plane."""
        x, y = self._display_point(position)
        if self.picker.Pick(x, y, 0, self.renderer):
            return self.picker.GetPickPosition()
        self.renderer.SetWorldPoint(*self.camera.GetFocalPoint(), 1)
        self.renderer.WorldToDisplay()
        self.renderer.SetDisplayPoint(x, y, self.renderer.GetDisplayPoint()[2])
        self.renderer.DisplayToWorld()
        wx, wy, wz, w = self.renderer.GetWorldPoint()
        return wx / w, wy / w, wz / w

    def _navigation_box(self, *, include_light: bool = False) -> FloatArray | None:
        """Return the scaled axes box, optionally extended to the glossy light for panning."""
        axes = self.renderer.cube_axes_actor
        if axes is None:
            return None
        box = np.asarray(axes.bounds, dtype=np.float64).reshape(3, 2)
        if not np.isfinite(box).all() or (box[:, 1] < box[:, 0]).any():
            return None
        if include_light and self.material.movable:
            light = np.asarray(self.material.marker.GetBounds(), dtype=np.float64).reshape(3, 2)
            return np.column_stack((np.minimum(box[:, 0], light[:, 0]), np.maximum(box[:, 1], light[:, 1])))
        return box

    def _screen_shift(self, old: QtCore.QPointF, new: QtCore.QPointF,
                      anchor: tuple[float, float, float]) -> FloatArray:
        """Unproject a screen displacement at the anchor's depth in either projection."""
        renderer = self.renderer
        renderer.SetWorldPoint(*anchor, 1)
        renderer.WorldToDisplay()
        depth = renderer.GetDisplayPoint()[2]
        coordinates: list[FloatArray] = []
        for position in (old, new):
            x, y = self._display_point(position)
            renderer.SetDisplayPoint(x, y, depth)
            renderer.DisplayToWorld()
            world = renderer.GetWorldPoint()
            coordinates.append(np.asarray(world[:3]) / world[3])
        return coordinates[1] - coordinates[0]

    def _pan(self, old: QtCore.QPointF, new: QtCore.QPointF) -> None:
        focal = self.camera.GetFocalPoint()
        shift = -self._screen_shift(old, new, focal)
        bounds = self._navigation_box(include_light=True) if self.navigation.pan else None
        if bounds is not None:
            shift = self._limit_pan(shift, bounds)
        self.camera.SetFocalPoint(*(np.asarray(focal) + shift))
        self.camera.SetPosition(*(np.asarray(self.camera.GetPosition()) + shift))

    def _limit_pan(self, shift: FloatArray, bounds: FloatArray) -> FloatArray:
        """Keep the supplied navigation box reachable in the current projection."""
        basis = self._camera_basis()
        corners = (np.asarray(list(product(*bounds))) - self.camera.GetPosition()) @ basis.T
        points = corners
        pixels = np.array([self.width(), self.height()], dtype=float)
        if self.camera.GetParallelProjection():
            units = np.full((len(points), 1), 2 * self.camera.GetParallelScale() / pixels[1])
        else:
            # Intersect box edges with the near plane when zoomed into a surface.
            near = self.camera.GetClippingRange()[0]
            front = -points[:, 2] >= near
            if not np.all(front):
                clipped = [points[front]]
                for bit in (1, 2, 4):
                    starts = [i for i in range(8) if not i & bit]
                    a = corners[starts]
                    b = corners[[i | bit for i in starts]]
                    crosses = (a[:, 2] <= -near) != (b[:, 2] <= -near)
                    a, b = a[crosses], b[crosses]
                    t = (-near - a[:, 2:3]) / (b[:, 2:3] - a[:, 2:3])
                    clipped.append(a + t * (b - a))
                points = np.concatenate(clipped)
                if not points.size:
                    return shift
            dimension = pixels[0] if self.camera.GetUseHorizontalViewAngle() else pixels[1]
            units = (-points[:, 2:3]) * (2 * math.tan(math.radians(self.camera.GetViewAngle()) / 2) / dimension)

        xy = points[:, :2]
        half = pixels / 2
        margin = np.minimum(PAN_MARGIN_PIXELS, np.minimum(half, np.ptp(xy / units, axis=0) / 2))
        # Small boxes can travel to the viewport edge. At high zoom allow
        # every corner to reach the center: translating by its eye-space XY
        # centers that corner regardless of its perspective depth.
        edge = (half + margin) * units
        lower = np.minimum((xy - edge).max(axis=0), xy.min(axis=0))
        upper = np.maximum((xy + edge).min(axis=0), xy.max(axis=0))
        return np.clip(basis[:2] @ shift, lower, upper) @ basis[:2]

    def _pick_pending(self) -> None:
        frame = self.frame
        if frame is None or frame.surface is None or self._pending_hover is None:
            return
        x, y = self._display_point(self._pending_hover)
        hit = self.picker.Pick(x, y, 0, self.renderer)
        if not hit:
            self.coordinate_changed.emit("No visible surface under cursor")
            self.cursor_samples.emit("Source", "Value", ())
            return
        layer = next((layer for actor, layer in self.layers if actor == self.picker.GetActor()), None)
        if layer is not None:
            frame = layer.frame
            if frame.point_coordinates is None:
                world = self.display_position(self.picker.GetPickPosition())
                self.coordinate_changed.emit(f"Display X={world[0]:.6g}  Y={world[1]:.6g}")
                layers = {item.uid: item for _, item in self.layers}
                self.cursor_samples.emit("Col, row", "Value", tuple(
                    sample for item in layers.values()
                    if (sample := raster_sample(item, world[0], world[1])) is not None))
                return
        if frame.point_coordinates is not None:
            if frame.surface is not None and frame.surface.lines is not None:
                x, y, z = self.picker.GetMapperPosition()
                self.coordinate_changed.emit(f"Mesh cell {self.picker.GetCellId()}")
                if layer is None:
                    self.single_cursor_sample.emit("X, Y", "Z", f"{x:.8g}, {y:.8g}", f"{z:.8g}")
                else:
                    self.cursor_samples.emit("X, Y", "Z", (CursorSample(layer.uid, f"{x:.8g}, {y:.8g}", f"{z:.8g}"),))
                return
            dataset = self.picker.GetDataSet()
            point_id = self.picker.GetPointId()
            indices = dataset.GetPointData().GetArray(SOURCE_INDEX_FIELD) if dataset is not None else None
            if indices is None or not 0 <= point_id < indices.GetNumberOfTuples():
                self.coordinate_changed.emit("No point under cursor")
                self.cursor_samples.emit("X, Y", "Z", ())
                return
            source_index = int(indices.GetTuple1(point_id))
            index = (source_index - frame.x_start if frame.point_source_indices is None
                     else int(frame.point_source_indices.searchsorted(source_index)))
            values = frame.point_coordinates
            suffix = f" [Z clamped to {format_sample(frame.display_scalar, index)}]" if frame.clip_kind[index] else ""
            source_x, source_y, source_z = (format_sample(values, index, axis) for axis in range(3))
            self.coordinate_changed.emit(f"Point {source_index}")
            if layer is None:
                self.single_cursor_sample.emit("X, Y", "Z", f"{source_x}, {source_y}", source_z + suffix)
            else:
                self.cursor_samples.emit("X, Y", "Z", (CursorSample(layer.uid, f"{source_x}, {source_y}", source_z + suffix),))
            return
        # Clipping inserts vertices, so recover the nearest original pixel from
        # world X/Y rather than interpreting an actor-local point ID as a source ID.
        world = self.display_position(self.picker.GetPickPosition())
        column = int(math.floor(frame.x_mapping.inverse(world[0]) + 0.5))
        row = int(math.floor(frame.y_mapping.inverse(world[1]) + 0.5))
        local_y, local_x = row - frame.y_start, column - frame.x_start
        if not (0 <= local_y < frame.scalar.shape[0] and 0 <= local_x < frame.scalar.shape[1]):
            self.coordinate_changed.emit("Outside source region")
            self.cursor_samples.emit("Col, row", "Value", ())
            return
        value = format_sample(frame.scalar, local_y, local_x)
        suffix = ""
        if frame.clip_kind[local_y, local_x]:
            suffix = f" [clamped to {format_sample(frame.display_scalar, local_y, local_x)}]"
        self.coordinate_changed.emit(f"Display X={world[0]:.6g}  Y={world[1]:.6g}")
        self.single_cursor_sample.emit("Col, row", "Value", f"{column}, {row}", value + suffix)

    def display_position(self, world: tuple[float, float, float]) -> tuple[float, float, float]:
        """Undo scene stretching on a picked world point, retaining alignment.

        Args:
            world: VTK pick position after the scene display transformation.

        Returns:
            Coordinates before scene scaling, for source index lookup/readout.
        """
        return (world[0] / self.axis_scale[0], world[1] / self.axis_scale[1], world[2] / self.axis_scale[2])


class SurfaceView(QtWidgets.QWidget, Ui_SurfaceView):
    """Height field and linked profile marker with source-value coordinates.

    Args:
        parent: Optional owner.
    """

    _samples_ready = QtCore.Signal(object, str, object)
    cloud_patches_changed = QtCore.Signal(bool)
    patch_busy_changed = QtCore.Signal(bool)
    patch_progress = QtCore.Signal(object, float)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setupUi(self)
        self._mesh_lines_by_glossy = {False: True, True: False}
        self.coloring = SurfaceColoring.SCALAR
        self.face_edges = FaceEdges.OFF
        self.z_scale = 1.0
        self.equal_xy_locked = True
        self.z_view_range: tuple[float, float] | None = None
        self.z_range_lock = False
        self._locked_z_range: tuple[float, float] | None = None
        self.endpoint_ticks = False
        self._color_limits: tuple[float, float] | None = None
        self.extrema_generation = 0
        self._extrema_key: tuple[int, ...] = ()
        self._by_row = True
        self._index: int | None = 0
        self.profile_color = DEFAULT_PROFILE_COLOR
        self.profile_style = ProfileStyle.RAISED_CURVE
        self.profile_lift = DEFAULT_PROFILE_LIFT
        self.section_opacity = DEFAULT_SECTION_OPACITY
        self._surface_actor: vtkActor | None = None
        self._profile_actor: vtkActor | None = None
        self._clip_actors: list[vtkActor] = []
        self._material_actors: dict[int | None, list[vtkActor]] = {}
        # Only the active frame needs VTK objects. Keep point and patch
        # normals separately so switching geometry does not evict either.
        self._normals: dict[SurfaceStyle, tuple[SurfaceData, vtkDataArray]] = {}
        self._material_preview: dict[int | None, tuple[MaterialProperties, str | None]] = {}
        self._colored_caps: list[pv.PolyData] = []
        self.clip_color = DEFAULT_CLIP_COLOR
        self.highlight_clipped = True
        self._layers: tuple[RenderLayer, ...] = ()
        self._z_reference_uid: int | None = None
        self._layer_signature: tuple[tuple[object, ...], ...] = ()
        self._layer_profiles: list[vtkActor] = []
        layout = self.form_layout
        self.readout.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        header = self.form_header
        self.color_range_label = RangeLabel("Color range")
        header.insertWidget(header.count() - 1, self.color_range_label)
        self.canvas = SurfaceCanvas(self)
        self._sample_cache: dict[int, tuple[Frame, SamplingPlan, SurfaceData]] = {}
        self.cloud_patches = False
        self._patch_busy = False
        self.patch_options = PatchSettings()
        self._single_style: tuple[str, tuple[float, float], float, SurfaceStyle, Axis] | None = None
        self._overlay_slice: tuple[bool, float | None] = (True, None)
        self._sampling_busy = False
        self._sampling_closed = False
        self._sample_pool = QtCore.QThreadPool(self)
        self._sample_timer = QtCore.QTimer(self, singleShot=True, interval=REFINE_DELAY_MS)
        self._sample_timer.timeout.connect(self._refine_sampling)
        self._samples_ready.connect(self._apply_samples, QtCore.Qt.ConnectionType.QueuedConnection)
        self._camera_observer = self.canvas.camera.AddObserver("ModifiedEvent", self._schedule_sampling)
        self.canvas.gesture_finished.connect(self._schedule_sampling)
        self.canvas.coordinate_changed.connect(self.readout.setText)
        self.canvas.fit_requested.connect(self.fit_camera)
        layout.insertWidget(layout.count() - 1, self.canvas)
        footer = self.form_footer
        self.z_range_label = RangeLabel("Value range")
        self.z_range_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        self.extrema_label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        self.extrema_label.hide()
        footer.addSpacing(8)
        footer.addWidget(self.z_range_label)

    def _adaptive_views(self) -> list[tuple[int, Frame, AxisMap, AxisMap, AxisMap, float]]:
        if self._layers:
            return [(layer.uid, layer.frame, layer.x, layer.y, layer.z_mapping, layer.point_size) for layer in self._layers
                    if layer.frame.grid_tiles is not None or layer.frame.cloud_index is not None]
        frame = self.canvas.frame
        if frame is None or (frame.grid_tiles is None and frame.cloud_index is None) or self._single_style is None:
            return []
        return [(-1, frame, AxisMap(), AxisMap(), AxisMap(self.z_scale), self._single_style[2])]

    @property
    def can_patch_cloud(self) -> bool:
        """Only a single XYZ scan without explicit connectivity can be patched."""
        frame = self.canvas.frame
        return (not self._layers and self._single_style is not None and frame is not None
                and frame.point_coordinates is not None and frame.raw_topology is None)

    def _reset_patches(self) -> None:
        if self.cloud_patches:
            self.cloud_patches = False
            self.cloud_patches_changed.emit(False)

    def set_patch_options(self, settings: PatchSettings) -> None:
        """Rebuild only after accepting changed options for an enabled preview."""
        if self.patch_options == settings:
            return
        self.patch_options = settings
        if self.cloud_patches:
            self._show_patches()

    def set_cloud_patches(self, enabled: bool) -> None:
        """Switch between the original point sampling and a temporary surface."""
        if not self.can_patch_cloud or self.cloud_patches == enabled:
            return
        self.cloud_patches = enabled
        self.cloud_patches_changed.emit(enabled)
        if enabled:
            self._show_patches()
        elif self.canvas.frame is not None and self.canvas.frame.patch_cache:
            self._redraw_sample()
        else:
            self._update_resolution()
            self._schedule_sampling()

    def _show_patches(self) -> None:
        if self._patches_ready():
            self._redraw_sample()
        else:
            self._update_resolution()
            self._refine_sampling()

    def _patches_ready(self) -> bool:
        frame = self.canvas.frame
        return frame is not None and self.patch_options in frame.patch_cache

    def _schedule_sampling(self, *_args: object) -> None:
        if self.cloud_patches and self._patches_ready():
            return
        if not self._sampling_closed and self.isVisible() and (self.cloud_patches or self._adaptive_views()):
            self._sample_timer.start()

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_sample_timer"):
            self._schedule_sampling()

    def showEvent(self, event: QtGui.QShowEvent) -> None:
        super().showEvent(event)
        self._schedule_sampling()

    def _sampling_plans(self) -> dict[int, tuple[Frame, SamplingPlan]]:
        if self.cloud_patches and self.canvas.frame is not None:
            return {} if self._patches_ready() else {-1: (self.canvas.frame, self.patch_options)}
        plans: dict[int, tuple[Frame, SamplingPlan]] = {}
        views = self._adaptive_views()
        if not views:
            return plans
        coefficients = [0.0] * 24
        self.canvas.camera.GetFrustumPlanes(self.canvas.renderer.GetTiledAspectRatio(), coefficients)
        planes = np.asarray(coefficients).reshape(6, 4)
        sx, sy, sz = self.canvas.axis_scale
        width, height = self.canvas.render_window.GetSize()
        edge = max(96, min(384, round(max(width, height) / (2 * math.sqrt(len(views))))))
        for uid, frame, x, y, z, point_size in views:
            if frame.cloud_index is not None:
                area = width * height / max(4.0, point_size ** 2)
                budget = max(4096, round(min(200_000, max(16_384, area)) / len(views)))
                limits = self.effective_z_range
                local_z = (z.inverse(limits[0]), z.inverse(limits[1])) if limits is not None else None
                maps = x.then(AxisMap(sx)), y.then(AxisMap(sy)), z.then(AxisMap(sz))
                plans[uid] = frame, CloudPlan.for_view(planes, maps, budget, len(frame.cloud_index.rows), local_z)
                continue
            tiles = frame.grid_tiles
            h, w = frame.scalar.shape
            if tiles is None or max(h, w) <= min(OVERVIEW_EDGE, edge):
                continue
            xm = AxisMap(offset=frame.x_start).then(frame.x_mapping).then(x).then(AxisMap(sx))
            ym = AxisMap(offset=frame.y_start).then(frame.y_mapping).then(y).then(AxisMap(sy))
            bounds = tiles.visible_bounds(planes, (h, w), xm, ym, z.then(AxisMap(sz)))
            if bounds is not None:
                plans[uid] = frame, GridPlan.for_view(bounds, edge)
        return plans

    def _refine_sampling(self) -> None:
        if self._sampling_busy or self._sampling_closed or self.canvas._action is not None or not self.isVisible():
            return
        jobs = [(uid, frame, plan) for uid, (frame, plan) in self._sampling_plans().items()
                if (cached := self._sample_cache.get(uid)) is None or cached[0] is not frame or cached[1] != plan]
        if not jobs:
            return
        self._sampling_busy = True
        self._patch_busy = isinstance(jobs[0][2], PatchSettings)
        if self._patch_busy:
            self.patch_busy_changed.emit(True)
        def build() -> None:
            try:
                result = [(uid, frame, plan, _build_sample(frame, plan, self.patch_progress.emit))
                          for uid, frame, plan in jobs]
            except Exception as exc:
                failed_patch = jobs[0] if isinstance(jobs[0][2], PatchSettings) else None
                self._samples_ready.emit([], str(exc) or type(exc).__name__, failed_patch)
            else:
                self._samples_ready.emit(result, "", None)
        self._sample_pool.start(build)

    def _apply_samples(self, samples: list[tuple[int, Frame, SamplingPlan, SurfaceData]],
                       error: str, failed_patch: tuple[int, Frame, SamplingPlan] | None) -> None:
        try:
            if not self._sampling_closed:
                self._display_samples(samples, error, failed_patch)
        finally:
            self._sampling_busy = False
            if self._patch_busy:
                self._patch_busy = False
                self.patch_busy_changed.emit(False)

    def _display_samples(self, samples: list[tuple[int, Frame, SamplingPlan, SurfaceData]],
                         error: str, failed_patch: tuple[int, Frame, SamplingPlan] | None) -> None:
        if error:
            if (failed_patch is not None and self.cloud_patches and failed_patch[1] is self.canvas.frame
                    and failed_patch[2] == self.patch_options):
                self.set_cloud_patches(False)
                self.resolution.setText(f"Surface patches: {error}")
            elif failed_patch is None and not self.cloud_patches:
                self.resolution.setText(f"Automatic sampling: {error}")
                return
            self._schedule_sampling()
            return
        if not self._patch_busy and not self.cloud_patches and (self.canvas._action is not None or not self.isVisible()):
            return
        wanted = self._sampling_plans()
        changed = False
        for uid, frame, plan, surface in samples:
            if isinstance(plan, PatchSettings):
                # The originating frame can still be open in a different row.
                # Publish only on the GUI thread, even for a now-hidden cloud.
                frame.patch_cache.clear()
                frame.patch_cache[plan] = surface
                changed = self.cloud_patches and self.canvas.frame is frame and self.patch_options == plan
                continue
            if uid in wanted and wanted[uid][0] is frame and wanted[uid][1] == plan:
                previous = self._sampled_surface(frame, uid)
                if isinstance(plan, CloudPlan) and previous is not None and np.array_equal(previous.rows, surface.rows):
                    surface = previous
                else:
                    changed = True
                self._sample_cache[uid] = (frame, plan, surface)
        if changed:
            self._redraw_sample()
        self._schedule_sampling()

    def _redraw_sample(self) -> None:
        readout = self.readout.text()
        if self._layers:
            self._layer_signature = ()
            self.set_layers(self._layers, reference_uid=self._z_reference_uid)
            self.set_layer_profiles(*self._overlay_slice)
        elif self._single_style is not None and self.canvas.frame is not None:
            cmap, levels, size, style, color_axis = self._single_style
            self.set_frame(self.canvas.frame, cmap, levels, self.z_scale, False, size,
                           highlight_clipped=self.highlight_clipped, style=style, color_axis=color_axis)
        self.readout.setText(readout)

    def _sampled_surface(self, frame: Frame, uid: int = -1) -> SurfaceData | None:
        if uid == -1 and self.cloud_patches and (surface := frame.patch_cache.get(self.patch_options)) is not None:
            return surface
        cached = self._sample_cache.get(uid)
        return cached[2] if cached is not None and cached[0] is frame else frame.surface

    def apply_profile(self, profile: SurfaceProfile, *, colored_lines: bool) -> None:
        """Stage a new scene's rendering state before building any actors."""
        material = self.canvas.material
        material.color = profile.material_color
        material.properties = profile.material_properties
        material.offset = np.array(profile.light_offset)
        material.source = profile.light_source
        material.levels = profile.light_levels
        self.mesh_line_preferences = (profile.lines_unlit,
                                      colored_lines if profile.lines_glossy is None else profile.lines_glossy)
        self.set_face_edges(profile.face_edges)
        self.set_coloring(profile.coloring)
        self.canvas.set_parallel_projection(profile.parallel)
        self.set_background_color(profile.background, render=False)

    def set_coloring(self, coloring: SurfaceColoring) -> None:
        """Select coloring for the scene; the caller refreshes the active 3D tab."""
        self.coloring = coloring
        self._layer_signature = ()

    def set_face_edges(self, style: FaceEdges) -> None:
        """Set polygon outlines shared by all model coloring modes."""
        self.face_edges = style
        self._layer_signature = ()

    @property
    def mesh_line_preferences(self) -> tuple[bool, bool]:
        """Return line visibility for scalar coloring and glossy lighting, respectively."""
        return self._mesh_lines_by_glossy[False], self._mesh_lines_by_glossy[True]

    @mesh_line_preferences.setter
    def mesh_line_preferences(self, values: tuple[bool, bool]) -> None:
        self._mesh_lines_by_glossy[False], self._mesh_lines_by_glossy[True] = values
        self._layer_signature = ()

    @property
    def show_mesh_lines(self) -> bool:
        """Line visibility for the current 3D coloring mode."""
        return self._mesh_lines_by_glossy[self.coloring.glossy]

    def set_mesh_lines(self, visible: bool) -> None:
        self._mesh_lines_by_glossy[self.coloring.glossy] = visible
        self._layer_signature = ()

    @staticmethod
    def _material_color(color: str | None, layer: RenderLayer | None) -> str | None:
        if color is None and layer is not None and layer.frame.point_coordinates is None:
            return layer.color
        return color

    def preview_material(self, properties: MaterialProperties, color: str | None, uid: int | None) -> None:
        """Preview color and reflection on one layer, including after resampling."""
        layer = next((item for item in self._layers if item.uid == uid), None) if uid is not None else None
        stored_color = layer.material_color if layer else self.canvas.material.color
        previous = self._material_preview.get(uid)
        recolor = not self.coloring.uses_color_map and color != (previous[1] if previous else stored_color)
        self._material_preview[uid] = properties, color
        if actors := self._material_actors.get(uid):
            for actor in actors:
                if recolor:
                    set_material_color(actor, self._material_color(color, layer))
                if actor.GetProperty().GetLighting():
                    apply_material_properties(actor, properties)
            self.canvas.render()

    def finish_material_preview(self, properties: MaterialProperties, color: str | None, uid: int | None) -> None:
        """Commit the material or restore the initial values after cancellation."""
        if self._material_preview.get(uid) != (properties, color):
            self.preview_material(properties, color, uid)
        self._material_preview.pop(uid)
        if uid is None:
            self.canvas.material.properties = properties
            self.canvas.material.color = color
            return
        layer = next((item for item in self._layers if item.uid == uid), None)
        if layer is None or (layer.material_properties == properties and layer.material_color == color):
            return
        updated = replace(layer, material_properties=properties, material_color=color)
        self._layers = tuple(updated if item is layer else item for item in self._layers)
        if self._layer_signature:
            self._layer_signature = tuple(item.signature for item in self._layers)
        for index, (actor, item) in enumerate(self.canvas.layers):
            if item is layer:
                self.canvas.layers[index] = (actor, updated)

    def set_light_levels(self, levels: LightLevels) -> None:
        """Relight the entire scene in place, including all visible overlay layers."""
        material = self.canvas.material
        if levels == material.levels:
            return
        material.levels = levels
        if material.enabled:
            for actors in self._material_actors.values():
                for actor in actors:
                    if actor.GetProperty().GetLighting():
                        apply_light_levels(actor, levels)
            self.canvas.render()

    def set_light_source(self, source: LightSource) -> None:
        """Relight all visible layers in place and keep the current camera."""
        material = self.canvas.material
        if source == material.source:
            return
        material.source = source
        if not material.enabled:
            return
        self.canvas.renderer.remove_all_lights()
        self.canvas.renderer.RemoveActor(material.marker)
        self._add_scene_light()
        if material.movable:
            material.position(self.canvas._navigation_box())
        for actors in self._material_actors.values():
            for actor in actors:
                if actor.GetProperty().GetLighting():
                    apply_light_source(actor, source)
        self.canvas.render_light(moved=False)

    def _add_scene_light(self) -> None:
        material = self.canvas.material
        self.canvas._light_wheel_anchor = None
        renderer = self.canvas.renderer
        if material.movable:
            renderer.add_light(material.light)
            renderer.AddActor(material.marker)
        elif material.enabled:
            renderer.add_light(material.camera_point if material.source == LightSource.CAMERA_POINT
                               else material.headlight)


    def _clear_scene(self, glossy_eligible: bool) -> None:
        self._material_actors.clear()
        self.canvas.clear()
        self.canvas.material.enabled = self.coloring.glossy and glossy_eligible
        self._add_scene_light()

    def set_frame(self, frame: Frame, cmap: str, levels: tuple[float, float],
                  z_scale: float, reset: bool, point_size: float = DEFAULT_POINT_SIZE, *,
                  highlight_clipped: bool = True, style: SurfaceStyle = SurfaceStyle.SURFACE,
                  color_axis: Axis = Axis.Z) -> None:
        """Replace surface geometry while optionally retaining the camera.

        Args:
            frame: Prepared matrix frame with original-index mesh mappings.
            cmap: Matplotlib colormap name.
            levels: Scalar color limits, independent of the visibility mask.
            z_scale: Positive visual height multiplier; readouts stay unscaled.
            reset: Fit a new isometric view when True.
            point_size: Pixel diameter for matrix/cloud samples.
            color_axis: Coordinate used to color XYZ data before scene scaling.
            style: Connected surface or unconnected sampled points.
            highlight_clipped: Paint caps in the clipping color; False keeps
                normal scalar/image colors without removing clamping.
        """
        if frame is not self.canvas.frame:
            self._reset_patches()
            self._normals.clear()
        self._sample_cache = {k: v for k, v in self._sample_cache.items() if k == -1 and v[0] is frame}
        self._single_style = cmap, levels, point_size, style, color_axis
        surface = self._sampled_surface(frame)
        if surface is None:
            return
        self._invalidate_extrema((id(frame),))
        camera = self.canvas.camera.copy()
        self._layers = ()
        self._layer_signature = ()
        self._layer_profiles.clear()
        self.canvas.layers.clear()
        self._clear_scene(surface.glossy_eligible and len(surface.points) > 0)
        self.z_range_label.set_limits(None)
        material = self.canvas.material
        original = self.coloring == SurfaceColoring.ORIGINAL and surface.has_model_colors
        self._color_limits = levels if self.coloring.uses_color_map and not frame.composite else None
        cloud = frame.point_coordinates is not None
        self.color_range_label.title = f"Color range ({color_axis.name})" if cloud else "Color range"
        self.color_range_label.set_limits(self._color_limits)
        self._surface_actor = None
        self._profile_actor = None
        self._clip_actors.clear()
        self._colored_caps.clear()
        self.canvas.picker.InitializePickList()
        self.canvas.frame = frame
        self.z_scale = z_scale
        self.highlight_clipped = highlight_clipped
        self.readout.setText("Move over the surface to inspect a source sample")
        if len(surface.points):
            mesh, points = self._render_mesh(surface, SurfaceStyle.SURFACE if self.cloud_patches else style)
            mesh.point_data["Value"] = surface.points[:, 2]
            if cloud:
                mesh.point_data[SOURCE_INDEX_FIELD] = surface.rows
            remaining, caps = self._partition_surface(mesh, frame)
            # Partition by Z first, then color interpolated vertices and projected caps.
            color_field = "Value"
            if cloud and color_axis != Axis.Z and self._color_limits is not None:
                color_field = color_axis.name
                for part in (remaining, *caps):
                    if part.n_points:
                        part.point_data[color_field] = np.asarray(part.points)[:, color_axis]
                        part.set_active_scalars(color_field, preference="point")
            color_title = color_axis.name if cloud else "Value"
            bar_args = {"title": "Luminance" if frame.composite else color_title,
                        "color": self.canvas.annotation_color,
                        "vertical": True, "position_x": 0.88, "position_y": 0.18,
                        "width": 0.07, "height": 0.65, "title_font_size": 12,
                        "label_font_size": 10, "n_labels": 5, "fmt": "%.3g"}
            if remaining.n_points:
                actor = self.canvas.add_mesh(
                    remaining, scalars=SOURCE_COLOR_FIELD if frame.composite else color_field,
                    rgb=frame.composite, cmap=cmap, clim=levels,
                    style="points" if points else "surface", point_size=point_size,
                    lighting=surface.lines is not None and not points and not original,
                    show_scalar_bar=self._color_limits is not None, reset_camera=False, render=False,
                    scalar_bar_args=bar_args,
                )
                # Clipping can split or reorder vertices. Reuse normals only
                # for the exact same unmodified point or patch geometry.
                kind = SurfaceStyle.POINTS if points else SurfaceStyle.SURFACE
                cache_normals = material.enabled and (points or self.cloud_patches) and remaining is mesh and not caps
                saved = self._normals.get(kind)
                if saved is not None and saved[0] is not surface:
                    del self._normals[kind]
                elif cache_normals and saved is not None:
                    remaining.GetPointData().SetNormals(saved[1])
                self._apply_model_style(actor, remaining, surface, material.color)
                if cache_normals and (normals := remaining.GetPointData().GetNormals()) is not None:
                    self._normals[kind] = (surface, normals)
                actor.SetScale(1, 1, z_scale)
                self._surface_actor = actor
                self.canvas.picker.AddPickList(actor)
            for cap in caps:
                colored = SOURCE_COLOR_FIELD in cap.point_data
                if colored and highlight_clipped:
                    self._paint_cap(cap)
                    self._colored_caps.append(cap)
                cap.point_data["Value"] = np.asarray(cap.points)[:, 2]
                show_bar = self._surface_actor is None and not highlight_clipped and self._color_limits is not None
                actor = self.canvas.add_mesh(cap, color=self.clip_color if highlight_clipped and not colored else None,
                                             scalars=SOURCE_COLOR_FIELD if colored else None if highlight_clipped else color_field,
                                             rgb=colored, cmap=cmap, clim=levels, lighting=False,
                                             style="points" if points else "surface", point_size=point_size,
                                             show_scalar_bar=show_bar, scalar_bar_args=bar_args,
                                             reset_camera=False, render=False)
                if not highlight_clipped:
                    self._apply_model_style(actor, cap, surface, material.color)
                actor.SetScale(1, 1, z_scale)
                self._clip_actors.append(actor)
                self.canvas.picker.AddPickList(actor)
                if self._surface_actor is None:
                    self._surface_actor = actor
            if self._color_limits is not None and self.canvas.scalar_bars:
                self.canvas.scalar_bar.SetVerticalTitleSeparation(12)
        if len(surface.points) or (frame.grid_tiles is not None and frame.visible_bounds is not None):
            self.canvas.show_grid(xtitle=frame.x_grid.label() if frame.x_grid else "X" if cloud else "Column (x)",
                                  ytitle=frame.y_grid.label("Y") if frame.y_grid else "Y" if cloud else "Row (y)",
                                  ztitle="Value",
                                  color=self.canvas.annotation_color, font_size=10,
                                  fmt=AXIS_LABEL_FORMAT, render=False)
            self._update_axes()
            if reset:
                self.canvas.view_isometric()
                self.fit_camera()
            else:
                self.canvas.camera.DeepCopy(camera)
        self._render_profile()
        self._update_resolution()
        if not len(surface.points):
            self.readout.setText("No samples at this grid density" if frame.visible_bounds is not None
                                 else "No finite samples within the filter interval")
        self.canvas.refresh_clipping()
        self.canvas.render()
        self._schedule_sampling()

    def set_layers(self, layers: tuple[RenderLayer, ...], reset: bool = False, *, reference_uid: int | None = None) -> None:
        """Render aligned layers with independent colors, materials and opacity.

        Args:
            layers: Compatible snapshots; XYZ alignment only affects actors.
            reset: Fit all geometry instead of retaining the shared camera.
            reference_uid: Visible alignment reference supplying Z value units;
                defaults to the first visible layer when absent or hidden.
        """
        self._reset_patches()
        self._normals.clear()
        self._invalidate_extrema(tuple(id(layer.frame) for layer in layers))
        signature = tuple(layer.signature for layer in layers)
        same_reference = self._z_reference_uid == reference_uid
        self._z_reference_uid = reference_uid
        if signature == self._layer_signature and layers and same_reference:
            if reset:
                self.reset_view()
            return
        # A lazily opened 3D tab may never have fitted a camera to any data.
        # Preserve an existing data view, but fit the first nonempty overlay.
        reset = reset or self.canvas.renderer.cube_axes_actor is None
        live = {layer.uid: layer.frame for layer in layers}
        self._sample_cache = {k: v for k, v in self._sample_cache.items() if live.get(k) is v[0]}
        self._single_style = None
        camera = self.canvas.camera.copy()
        self._clear_scene(any(layer.frame.surface is not None and layer.frame.surface.glossy_eligible
                              and len(layer.frame.surface.points) > 0 for layer in layers))
        self.z_range_label.set_limits(None)
        self._color_limits = None
        self.color_range_label.set_limits(None)
        self.canvas.picker.InitializePickList()
        self.canvas.layers.clear()
        self._layer_profiles.clear()
        self._surface_actor = self._profile_actor = None
        self._clip_actors.clear()
        self._colored_caps.clear()
        self._layers = layers
        self._layer_signature = signature
        self.canvas.frame = layers[0].frame if layers else None
        for layer in layers:
            frame, surface = layer.frame, self._sampled_surface(layer.frame, layer.uid)
            if surface is None or not len(surface.points):
                continue
            mesh, points = self._render_mesh(surface, layer.surface_style)
            mesh.point_data["Value"] = surface.points[:, 2]
            if frame.point_coordinates is not None:
                mesh.point_data[SOURCE_INDEX_FIELD] = surface.rows
            remaining, caps = self._partition_surface(mesh, frame)
            cap_color = layer.clip_color if layer.markers.highlight_clipped else layer.color
            for part, color in ((remaining, layer.color), *((cap, cap_color) for cap in caps)):
                if not part.n_points:
                    continue
                original = frame.composite and (part is remaining or not layer.markers.highlight_clipped)
                actor = self.canvas.add_mesh(part, color=None if original else color,
                    scalars=SOURCE_COLOR_FIELD if original else None, rgb=original,
                    lighting=surface.lines is not None and not points,
                    opacity=layer.opacity, show_scalar_bar=False, reset_camera=False, render=False,
                    style="points" if points else "surface", point_size=layer.point_size)
                if part is remaining or not layer.markers.highlight_clipped:
                    self._apply_model_style(actor, part, surface, layer.material_color, layer)
                actor.SetScale(layer.x.scale, layer.y.scale, layer.z_mapping.scale)
                actor.SetPosition(layer.x.offset, layer.y.offset, layer.z_mapping.offset)
                self.canvas.layers.append((actor, layer))
                self.canvas.picker.AddPickList(actor)
        first_frame = (self.canvas.layers[0][1].frame if self.canvas.layers else
                       next((layer.frame for layer in layers if layer.frame.grid_tiles is not None
                             and layer.frame.visible_bounds is not None), None))
        if first_frame is not None:
            self.canvas.show_grid(xtitle=first_frame.x_grid.label() if first_frame.x_grid else "Display X",
                                  ytitle=first_frame.y_grid.label("Y") if first_frame.y_grid else "Display Y", ztitle="Value",
                                  color=self.canvas.annotation_color, font_size=10,
                                  fmt=AXIS_LABEL_FORMAT, render=False)
            self._update_axes()
            if reset:
                self.canvas.view_isometric()
                self.fit_camera()
            else:
                self.canvas.camera.DeepCopy(camera)
        self.readout.setText("Move over a surface to inspect its matrix and original value")
        point_count = sum(len(surface.points) for layer in layers
                          if (surface := self._sampled_surface(layer.frame, layer.uid)) is not None)
        self.resolution.setText(f"{len(layers)} layers · {point_count:,} sampled points" if layers else "")
        self.canvas.refresh_clipping()
        self.canvas.render()
        self._schedule_sampling()

    def set_layer_profiles(self, row: bool, position: float | None) -> None:
        """Mark the nearest source slice using the shared 3D selection color.

        Args:
            row: True selects rows, False columns.
            position: Shared display coordinate; None clears the selection.
        """
        self._overlay_slice = row, position
        for actor in self._layer_profiles:
            self.canvas.remove_actor(actor, reset_camera=False, render=False)
        self._layer_profiles.clear()
        if position is None:
            self._update_axes()
            self.canvas.render()
            return
        for layer in self._layers:
            series = profile_series(layer, row, position)
            if series is None or series.index is None:
                continue
            frame = layer.frame
            along = series.mapping.array(series.source_x)
            across = (frame.y_mapping.then(layer.y) if row else frame.x_mapping.then(layer.x)).forward(series.index)
            low, high = frame.limits
            if self.profile_style == ProfileStyle.SECTION_PLANE:
                ends = [float(along[0]), float(along[-1])]
                z0 = layer.z_mapping.forward(low - (high - low) * SECTION_HEIGHT_PADDING)
                z1 = layer.z_mapping.forward(high + (high - low) * SECTION_HEIGHT_PADDING)
                vertices = np.array([[ends[0], across, z0], [ends[1], across, z0],
                                     [ends[1], across, z1], [ends[0], across, z1]])
                if not row:
                    vertices[:, [0, 1]] = vertices[:, [1, 0]]
                mesh = pv.PolyData(vertices, np.array([4, 0, 1, 2, 3]))
                actor = self.canvas.add_mesh(mesh, color=self.profile_color, opacity=self.section_opacity,
                                            lighting=False, reset_camera=False, render=False)
            else:
                z = np.where(series.valid, series.shown, 0).astype(np.float64)
                z = layer.z_mapping.array(z + (high - low) * self.profile_lift)
                vertices = np.column_stack((along, np.full(len(along), across), z))
                if not row:
                    vertices[:, [0, 1]] = vertices[:, [1, 0]]
                indices = np.flatnonzero(series.valid[:-1] & series.valid[1:])
                if not len(indices):
                    continue
                mesh = pv.PolyData(vertices)
                mesh.lines = np.column_stack((np.full(len(indices), 2), indices, indices + 1)).ravel()
                actor = self.canvas.add_mesh(mesh, color=self.profile_color, line_width=3, lighting=False,
                                            reset_camera=False, render=False)
            self._layer_profiles.append(actor)
        self._update_axes()
        self.canvas.render()

    def _apply_model_style(self, actor: vtkActor, mesh: pv.PolyData, surface: SurfaceData,
                           color: str | None, layer: RenderLayer | None = None) -> None:
        model = surface.lines is not None
        if self.canvas.material.enabled and surface.glossy_eligible:
            uid = layer.uid if layer else None
            stored = layer.material_properties if layer else self.canvas.material.properties
            properties, color = self._material_preview.get(uid, (stored, color))
            color = self._material_color(color, layer)
            apply_glossy_material(actor, mesh, color, properties=properties, preserve_creases=model,
                                  use_color_map=self.coloring.uses_color_map, source=self.canvas.material.source,
                                  levels=self.canvas.material.levels)
            self._material_actors.setdefault(uid, []).append(actor)
        elif self.coloring == SurfaceColoring.ORIGINAL and surface.has_model_colors:
            apply_original_colors(actor, mesh)
        if surface.glossy_eligible and mesh.GetNumberOfPolys() and not self.cloud_patches:
            apply_face_edges(actor, self.face_edges)

    def _render_mesh(self, surface: SurfaceData, style: SurfaceStyle) -> tuple[pv.PolyData, bool]:
        """Build display geometry and attach colors before clipping."""
        mesh, points = self._geometry(surface, style)
        if not surface.glossy_eligible and surface.colors is not None:
            colors = surface.colors
            # Opaque images can skip VTK's per-frame opacity check.
            if colors.shape[1] == 4 and np.all(colors[:, 3] == 255):
                colors = np.ascontiguousarray(colors[:, :3])
            mesh.point_data[SOURCE_COLOR_FIELD] = colors
        elif not self.coloring.uses_color_map and surface.has_model_colors:
            attach_model_colors(mesh, surface)
        return mesh, points

    def _geometry(self, surface: SurfaceData, style: SurfaceStyle) -> tuple[pv.PolyData, bool]:
        if style == SurfaceStyle.POINTS:
            return pv.PolyData(surface.points), True
        if surface.lines is not None:
            if self.show_mesh_lines:
                mesh = pv.PolyData(surface.points, faces=surface.faces, lines=surface.lines, verts=surface.verts)
                return mesh, False
            if not surface.faces.size:
                return pv.PolyData(surface.points), True
            mesh = pv.PolyData(surface.points, faces=surface.faces, verts=surface.verts)
            if surface.lines.size:
                # Preserve points belonging only to hidden wires, alongside the original isolated vertices.
                isolated = np.ones(mesh.n_points, dtype=bool)
                isolated[np.asarray(mesh.GetPolys().GetConnectivityArray())] = False
                ids = np.flatnonzero(isolated)
                mesh.verts = np.column_stack((np.ones_like(ids), ids)).ravel()
            return mesh, False
        if surface.faces.size:
            return pv.PolyData(surface.points, faces=surface.faces, verts=surface.verts), False
        return pv.PolyData(surface.points), True

    @staticmethod
    def _partition_surface(mesh: pv.PolyData, frame: Frame) -> tuple[pv.PolyData, list[pv.PolyData]]:
        """Split threshold-crossing faces, projecting excess geometry onto caps."""
        if frame.value_limits.mode != FilterMode.CLAMP:
            return mesh, []
        remaining = mesh
        caps: list[pv.PolyData] = []
        for bound, lower in ((frame.value_limits.lower, True), (frame.value_limits.upper, False)):
            if bound is None or not remaining.n_points:
                continue
            values = np.asarray(remaining.point_data["Value"])
            outside = values < bound if lower else values > bound
            if not np.any(outside):
                continue
            if np.all(outside):
                cap, kept = remaining.copy(deep=True), pv.PolyData()
            elif not remaining.faces.size and not remaining.lines.size:
                points: FloatArray = np.asarray(remaining.points, dtype=np.float64)
                cap = pv.PolyData(points[outside].copy())
                kept = pv.PolyData(points[~outside].copy())
                for name in remaining.point_data.keys():
                    data = np.asarray(remaining.point_data[name])
                    cap.point_data[name] = data[outside]
                    kept.point_data[name] = data[~outside]
            else:
                parts = remaining.clip_scalar(scalars="Value", value=bound, invert=lower, both=True)
                if not isinstance(parts, tuple):
                    raise RuntimeError("Surface clipping did not return polygonal geometry.")
                cap, kept = parts
                if not isinstance(cap, pv.PolyData) or not isinstance(kept, pv.PolyData):
                    raise RuntimeError("Surface clipping did not return polygonal geometry.")
                # Complementary VTK outputs can share point storage.
                cap = cap.clean().copy(deep=True)
                kept = kept.clean()
            # PyVista's clean/copy return annotations also include other datasets.
            if not isinstance(cap, pv.PolyData) or not isinstance(kept, pv.PolyData):
                raise RuntimeError("Surface clipping did not return polygonal geometry.")
            if cap.n_points:
                cap_points: FloatArray = np.array(cap.points, dtype=np.float64, copy=True)
                cap_points[:, 2] = bound
                cap.points = cap_points
                caps.append(cap)
            remaining = kept
        if caps and remaining.n_points:
            # VTK's interpolated boundary vertices can overshoot by roundoff.
            # Keep both geometry and color values inside the exact user bounds.
            kept_points: FloatArray = np.array(remaining.points, dtype=np.float64, copy=True)
            heights = np.clip(kept_points[:, 2], frame.value_limits.lower,
                              frame.value_limits.upper)
            kept_points[:, 2] = heights
            remaining.points = kept_points
            remaining.point_data["Value"] = heights
        return remaining, caps

    def set_clip_color(self, color: str) -> None:
        """Recolor solid clipping caps without rebuilding the surface.

        Args:
            color: Hex RGB color selected in the shared clipping controls.
        """
        self.clip_color = color
        if not self.highlight_clipped:
            return
        chosen = QtGui.QColor(color)
        rgb = (chosen.redF(), chosen.greenF(), chosen.blueF())
        for actor in self._clip_actors:
            actor.GetProperty().SetColor(*rgb)
        for cap in self._colored_caps:
            self._paint_cap(cap)
        self.canvas.render()

    def _paint_cap(self, cap: pv.PolyData) -> None:
        """Replace a clipped region's RGB while retaining per-vertex opacity."""
        colors: ColorArray = np.array(cap.point_data[SOURCE_COLOR_FIELD], dtype=np.uint8, copy=True)
        color = QtGui.QColor(self.clip_color)
        colors[:, :3] = (color.red(), color.green(), color.blue())
        cap.point_data[SOURCE_COLOR_FIELD] = colors

    def set_profile(self, by_row: bool, index: int | None) -> None:
        """Mark a selected full-resolution row/column, or clear the selection.

        Args:
            by_row: True selects a row; False a column.
            index: Source row/column index, or None to remove the marker.
        """
        self._by_row, self._index = by_row, index
        self._render_profile()

    def set_profile_style(self, style: ProfileStyle, color: str,
                          lift: float, opacity: float) -> None:
        """Configure the 3D selection marker without modifying source samples.

        Args:
            style: Raised source curve or vertical translucent section plane.
            color: Hex RGB marker color.
            lift: Nonnegative curve offset as a fraction of the visible Z span.
            opacity: Section opacity between zero and one, inclusive.

        Raises:
            ValueError: If lift or opacity is nonfinite or out of range.
        """
        if not math.isfinite(lift) or lift < 0:
            raise ValueError("Profile lift must be finite and nonnegative.")
        if not math.isfinite(opacity) or not 0 <= opacity <= 1:
            raise ValueError("Section opacity must be between zero and one.")
        self.profile_style, self.profile_color = style, color
        self.profile_lift, self.section_opacity = lift, opacity
        self._render_profile()

    def _render_profile(self) -> None:
        frame = self.canvas.frame
        self.canvas.remove_actor("profile", reset_camera=False, render=False)
        self._profile_actor = None
        index, by_row = self._index, self._by_row
        if frame is None or index is None or frame.scalar.ndim != 2:
            self._update_axes()
            self.canvas.render()
            return
        h, w = frame.scalar.shape
        local_index = index - (frame.y_start if by_row else frame.x_start)
        if not 0 <= local_index < (h if by_row else w):
            self._update_axes()
            self.canvas.render()
            return
        valid = frame.valid[local_index, :] if by_row else frame.valid[:, local_index]
        visible = np.any(frame.valid) if self.profile_style == ProfileStyle.SECTION_PLANE else np.any(valid)
        if not visible:
            self._update_axes()
            self.canvas.render()
            return

        # ── vertical section through the selected source coordinates ──
        if self.profile_style == ProfileStyle.SECTION_PLANE:
            lower, upper = frame.limits
            padding = (upper - lower) * SECTION_HEIGHT_PADDING
            low, high = lower - padding, upper + padding
            start = (frame.x_start if by_row else frame.y_start) - 0.5
            end = start + (w if by_row else h)
            points = np.array(
                [[start, index, low], [end, index, low], [end, index, high], [start, index, high]]
                if by_row else
                [[index, start, low], [index, end, low], [index, end, high], [index, start, high]],
                dtype=np.float64,
            )
            points[:, 0] = frame.x_mapping.array(points[:, 0])
            points[:, 1] = frame.y_mapping.array(points[:, 1])
            mesh = pv.PolyData(points, np.array([4, 0, 1, 2, 3], dtype=np.int64))
            self._profile_actor = self.canvas.add_mesh(
                mesh, color=self.profile_color, opacity=self.section_opacity,
                lighting=False, name="profile", pickable=False,
                reset_camera=False, render=False,
            )
        else:
            self._add_profile_curve(frame, by_row, index)
        self._position_profile()
        # add_mesh updates the axes before actor scaling/translation; refresh
        # them again so a small crop is not framed using unscaled Z bounds.
        self._update_axes()
        self.canvas.refresh_clipping()
        self.canvas.render()

    def _add_profile_curve(self, frame: Frame, by_row: bool, index: int) -> None:
        local_index = index - (frame.y_start if by_row else frame.x_start)
        values = frame.display_scalar[local_index, :] if by_row else frame.display_scalar[:, local_index]
        valid = frame.valid[local_index, :] if by_row else frame.valid[:, local_index]
        visible = np.flatnonzero(valid)
        varying = visible + (frame.x_start if by_row else frame.y_start)
        fixed = np.full(len(varying), index)
        points = np.asarray(np.column_stack((varying if by_row else fixed, fixed if by_row else varying,
                                             values[valid])), dtype=np.float64)
        points[:, 0] = frame.x_mapping.array(points[:, 0])
        points[:, 1] = frame.y_mapping.array(points[:, 1])
        starts = np.flatnonzero(valid[:-1] & valid[1:])
        point_indices = np.full(len(values), -1, dtype=np.int64)
        point_indices[visible] = np.arange(len(visible))
        lines = np.column_stack((np.full(len(starts), 2), point_indices[starts], point_indices[starts + 1])).ravel()
        vertices = np.column_stack((np.ones(len(varying), dtype=np.int64), np.arange(len(varying)))).ravel()
        # Vertices retain isolated valid samples without joining across gaps.
        mesh = pv.PolyData(points, lines=lines, verts=vertices)
        self._profile_actor = self.canvas.add_mesh(
            mesh, color=self.profile_color, line_width=3, point_size=3,
            lighting=False, name="profile", pickable=False, reset_camera=False, render=False,
        )

    def _position_profile(self) -> None:
        actor, frame = self._profile_actor, self.canvas.frame
        if actor is None or frame is None:
            return
        actor.SetScale(1, 1, self.z_scale)
        lift = (frame.limits[1] - frame.limits[0]) * self.profile_lift if self.profile_style == ProfileStyle.RAISED_CURVE else 0.0
        actor.SetPosition(0, 0, lift * self.z_scale)

    def set_height_scale(self, value: float) -> None:
        """Rescale existing actors in place, keeping geometry and source values.

        Args:
            value: Positive finite visual height multiplier.

        Raises:
            ValueError: If the multiplier is nonfinite or nonpositive.
        """
        if not math.isfinite(value) or value <= 0:
            raise ValueError("Height multiplier must be positive and finite.")
        self.z_scale = value
        for actor in (self._surface_actor, self._profile_actor, *self._clip_actors):
            if actor is not None:
                actor.SetScale(1, 1, value)
        self._position_profile()
        self._update_axes()
        self.canvas.refresh_clipping()
        self._update_resolution()
        self.canvas.render()

    @property
    def value_z_mapping(self) -> AxisMap:
        """Map the Z axis's source values to geometry before scene stretching.

        Independently aligned overlays cannot share every layer's source scale.
        The visible alignment reference defines the common annotation units.
        Geometry clipping remains explicitly in height/alignment coordinates.
        """
        if self._layers:
            layer = next((item for item in self._layers if item.uid == self._z_reference_uid), self._layers[0])
            return layer.z_mapping
        return AxisMap(self.z_scale)

    def _update_axes(self) -> None:
        """Refresh geometry bounds and keep Z tick magnitudes explicit.

        Axis annotations undo height/alignment and the scientific multiplier;
        actor coordinates, camera proportions and source samples stay intact.
        Recompute after geometry changes because PyVista resets annotation
        ranges when bounds are updated. Disable VTK's additional automatic
        scaling to avoid a second, potentially hidden exponent.
        """
        self._apply_axis_scale()
        self.canvas.renderer.update_bounds_axes()
        axes = self.canvas.renderer.cube_axes_actor
        if axes is None:
            return
        sx, sy, sz = self.canvas.axis_scale
        # A change of sample density must not shrink the navigation box or
        # shift the light. Include full-resolution grid extents before fitting.
        if views := self._adaptive_views():
            bounds = list(axes.bounds)
            for _, frame, x, y, z, _ in views:
                if frame.grid_tiles is None or frame.visible_bounds is None:
                    continue
                h, w = frame.scalar.shape
                xm, ym = frame.x_mapping.then(x), frame.y_mapping.then(y)
                spans = ((xm.forward(frame.x_start), xm.forward(frame.x_start + w - 1), sx),
                         (ym.forward(frame.y_start), ym.forward(frame.y_start + h - 1), sy),
                         (z.forward(frame.visible_bounds[0]), z.forward(frame.visible_bounds[1]), sz))
                for axis, (a, b, scale) in enumerate(spans):
                    bounds[2 * axis] = min(bounds[2 * axis], min(a, b) * scale)
                    bounds[2 * axis + 1] = max(bounds[2 * axis + 1], max(a, b) * scale)
            axes.SetBounds(*bounds)
        if self.z_range_lock:
            candidate = self.z_view_range or (axes.bounds[4] / sz, axes.bounds[5] / sz)
            if all(math.isfinite(value) for value in candidate) and candidate[0] <= candidate[1]:
                previous = self._locked_z_range
                self._locked_z_range = (candidate if previous is None else
                                        (min(previous[0], candidate[0]), max(previous[1], candidate[1])))
        limits = self.effective_z_range
        self._apply_z_clipping()
        if limits is not None:
            bounds = axes.bounds
            axes.bounds = (bounds[0], bounds[1], bounds[2], bounds[3],
                           limits[0] * sz, limits[1] * sz)
        bounds = axes.bounds
        axes.x_axis_range = (bounds[0] / sx, bounds[1] / sx)
        axes.y_axis_range = (bounds[2] / sy, bounds[3] / sy)
        mapping = self.value_z_mapping
        lower, upper = mapping.inverse(bounds[4] / sz), mapping.inverse(bounds[5] / sz)
        if not math.isfinite(lower) or not math.isfinite(upper) or lower > upper:
            return
        peak = max(abs(lower), abs(upper))
        exponent = (max(MIN_LABEL_EXPONENT, math.floor(math.log10(peak)))
                    if peak and (peak < Z_SCIENTIFIC_MIN or peak >= Z_SCIENTIFIC_MAX) else 0)
        multiplier = 10.0 ** exponent
        title = "Value"
        reference = next((item for item in self._layers if item.uid == self._z_reference_uid),
                         self._layers[0] if self._layers else None)
        self.z_range_label.setToolTip(
            f"Z values use the alignment reference: {reference.label}" if reference is not None
            else "Source values before height and XYZ scaling.")
        axes.SetLabelScaling(False, 0, 0, 0)
        # Bounds updates regenerate PyVista's X/Y labels and scaled Z range.
        # X/Y always use native rounded ticks; optional endpoint labels apply
        # only to Z/color. This preserves fractional coordinates when needed.
        axes.x_label_format = AXIS_LABEL_FORMAT
        axes.y_label_format = AXIS_LABEL_FORMAT
        axes.SetAxisLabels(0, None)
        axes.SetAxisLabels(1, None)
        axes.SetXLabelFormat("%.4g")
        axes.SetYLabelFormat("%.4g")
        axes.z_label_format = AXIS_LABEL_FORMAT
        axes.z_axis_range = (lower / multiplier, upper / multiplier)
        axes.z_title = f"{title} (x 10^{exponent})" if exponent else title
        # PyVista otherwise supplies evenly spaced strings, often with awkward
        # decimals. Let VTK choose rounded ticks; turn Z labels across the axis
        # so adjacent labels do not run into one another along its length.
        axes.SetUse2DMode(False)
        for axis in range(3):
            axes.GetLabelTextProperty(axis).SetOrientation(90)
        if not self.endpoint_ticks:
            axes.SetAxisLabels(2, None)
            axes.SetZLabelFormat("%.4g")
        self._space_axis_labels()
        if self.canvas.material.movable:
            self.canvas.material.position(self.canvas._navigation_box())
        self._update_color_ticks()
        self._update_range_notes(lower, upper)

    def _space_axis_labels(self) -> None:
        """Thin labels on short scaled axes without changing coordinate ranges.

        VTK's automatic step depends only on the numeric range. On compressed
        axes use two to four evenly spaced labels instead; the longest axes
        retain its rounded automatic ticks. Keeping the custom count below five
        makes VTK place these labels at exactly uniform positions across the
        original range. Automatic Z boxes round with a scale-independent budget;
        above one tenth of the longest axis they retain intermediate labels.
        manual/locked Z boxes use native ticks unless endpoint ticks are enabled.
        Integer X/Y endpoints prefer integer intermediate labels.
        Endpoint-inclusive Z remains explicit, including when the axis is long.
        """
        axes = self.canvas.renderer.cube_axes_actor
        if axes is None:
            return
        bounds = axes.bounds
        lengths = tuple(max(0.0, bounds[2 * axis + 1] - bounds[2 * axis]) for axis in range(3))
        longest = max(lengths)
        if not math.isfinite(longest) or longest <= 0:
            return
        ranges = (axes.GetXAxisRange(), axes.GetYAxisRange(), axes.GetZAxisRange())
        for axis, (length, limits) in enumerate(zip(lengths, ranges)):
            lower, upper = limits
            count = max(2, math.ceil(FULL_AXIS_TICK_BUDGET * length / longest))
            if not all(math.isfinite(value) for value in (lower, upper, upper - lower)) or upper <= lower:
                continue
            if axis == 2 and not self.endpoint_ticks:
                if self.effective_z_range is not None:
                    continue
                # Tick density must not feed back into the annotation bounds:
                # changing Z scale should stretch the same box, not re-round it.
                values = _rounded_axis_ticks(lower, upper, AUTO_Z_TICK_BUDGET)
                if not values:
                    continue
                # Expand only the annotation box, mapping label units (including
                # the explicit Z exponent) back to stretched world coordinates.
                scale = length / (upper - lower)
                z_low = bounds[4] + (values[0] - lower) * scale
                z_high = bounds[5] + (values[-1] - upper) * scale
                if not all(math.isfinite(value) for value in (z_low, z_high)):
                    continue
                axes.SetBounds(*bounds[:4], z_low, z_high)
                axes.SetZAxisRange(values[0], values[-1])
                if count >= 5:
                    axes.SetAxisLabels(axis, None)
                    continue
                if length / longest < COMPRESSED_Z_AXIS_RATIO:
                    values = (values[0], values[-1])
                labels = vtkStringArray()
                for value in values:
                    labels.InsertNextValue(f"{value:.4g}")
                axes.SetAxisLabels(axis, labels)
                continue
            if count >= 5 and not (axis == 2 and self.endpoint_ticks):
                continue
            count = min(count, 4)
            if float(lower).is_integer() and float(upper).is_integer():
                while count > 2 and (upper - lower) % (count - 1):
                    count -= 1
            labels = vtkStringArray()
            for index in range(count):
                value = lower + (upper - lower) * index / (count - 1)
                labels.InsertNextValue(f"{value:.4g}")
            axes.SetAxisLabels(axis, labels)

    def set_endpoint_ticks(self, enabled: bool) -> None:
        """Toggle explicit Z/color endpoints without changing ranges or camera."""
        self.endpoint_ticks = enabled
        self._update_axes()
        self.canvas.render()

    def _update_color_ticks(self) -> None:
        """Use endpoint-inclusive color ticks only when explicitly requested."""
        for bar in self.canvas.scalar_bars.values():
            enabled = self.endpoint_ticks and self._color_limits is not None
            bar.SetUseCustomLabels(enabled)
            bar.SetLabelFormat("%.8g" if enabled else "%.3g")
            if enabled and self._color_limits is not None:
                labels = vtkDoubleArray()
                for value in np.linspace(*self._color_limits, 5):
                    labels.InsertNextValue(float(value))
                bar.SetCustomLabels(labels)

    def _update_range_notes(self, lower: float, upper: float) -> None:
        """Keep precise ranges outside the scene, independent of VTK font scaling."""
        self.color_range_label.set_limits(self._color_limits)
        self.z_range_label.set_limits((lower, upper))

    def _invalidate_extrema(self, key: tuple[int, ...]) -> None:
        """Invalidate source-value statistics without scanning geometry or arrays."""
        if key != self._extrema_key:
            self._extrema_key = key
            self.extrema_generation += 1
            self.extrema_label.clear()
            self.extrema_label.hide()

    def _apply_z_clipping(self) -> None:
        """Clip mapper output in world coordinates; actor input arrays stay intact."""
        planes: list[vtkPlane] = []
        limits = self.effective_z_range
        if limits is not None and limits[0] < limits[1]:
            for value, normal in zip(limits, (1.0, -1.0)):
                plane = vtkPlane()
                plane.SetOrigin(0, 0, value * self.canvas.axis_scale[2])
                plane.SetNormal(0, 0, normal)
                planes.append(plane)
        for actor in (self._surface_actor, self._profile_actor, *self._clip_actors,
                      *(actor for actor, _layer in self.canvas.layers), *self._layer_profiles):
            if actor is not None and (mapper := actor.GetMapper()) is not None:
                mapper.RemoveAllClippingPlanes()
                for plane in planes:
                    mapper.AddClippingPlane(plane)

    @property
    def effective_z_range(self) -> tuple[float, float] | None:
        """Current full-unit Z override, with lock history taking precedence."""
        return self._locked_z_range if self.z_range_lock and self._locked_z_range is not None else self.z_view_range

    def set_z_range_lock(self, enabled: bool) -> None:
        """Start/end expand-only geometry bounds independently of scalar colors.

        History uses height/alignment coordinates before scene multipliers and
        survives matrix, overlay and slice rebuilds. Unlock restores the saved
        manual Z range (or automatic bounds); toggling on starts fresh history.
        """
        if enabled == self.z_range_lock:
            return
        self.z_range_lock = enabled
        self._locked_z_range = None
        self.fit_camera()

    def set_z_view_range(self, limits: tuple[float, float] | None) -> None:
        """Set exact displayed Z bounds, or restore automatic bounds with None.

        Bounds use full displayed Z coordinates after height/alignment but before
        scene axis multipliers. All meshes, points and slice markers are clipped
        for display only. Color levels and numerical exports are unchanged.
        Raises ValueError for reversed, empty, nonfinite or overflowing ranges.
        """
        if limits is not None:
            low, high = limits
            scale = self.canvas.axis_scale[2]
            if low >= high or not all(math.isfinite(value) for value in
                                     (low, high, high - low, low * scale, high * scale, (high - low) * scale)):
                raise ValueError("Geometry Z range needs finite Minimum < Maximum values within the scene scale.")
        self.z_view_range = limits
        self.fit_camera()

    def fit_camera(self) -> None:
        """Fit the current camera direction to the geometry display box."""
        self._update_axes()
        axes = self.canvas.renderer.cube_axes_actor
        bounds = axes.bounds if axes is not None else None
        self.canvas.camera.SetViewAngle(self.canvas.fit_view_angle)
        self.canvas.reset_camera(bounds=bounds, render=False)
        self.canvas.refresh_clipping()
        self.canvas.render()

    def _apply_axis_scale(self) -> None:
        """Compose scene stretching after each actor's height and alignment."""
        matrix = vtkMatrix4x4()
        for axis, value in enumerate(self.canvas.axis_scale):
            matrix.SetElement(axis, axis, value)
        for actor in (self._surface_actor, self._profile_actor, *self._clip_actors,
                      *(actor for actor, _layer in self.canvas.layers), *self._layer_profiles):
            if actor is not None:
                actor.SetUserMatrix(matrix)

    def set_equal_xy_locked(self, enabled: bool) -> None:
        """Lock scene X/Y units together, using the current X scale on enabling.

        Args:
            enabled: True matches Y to X immediately; False retains both current
                scales and permits subsequent independent edits. Z is unchanged.

        Side effects:
            Updates geometry and the camera focal point without resetting its
            direction. Source arrays and per-layer alignment are unaffected.
        """
        self.equal_xy_locked = enabled
        if enabled:
            x, _y, z = self.canvas.axis_scale
            self.set_axis_scale((x, x, z))

    def set_axis_scale(self, values: tuple[float, float, float], *, fit: bool = False) -> None:
        """Stretch each scene axis without changing samples or actor-local data.

        Args:
            values: Positive X/Y/Z multipliers in [1e-12, 1e12]. Applied after
                per-matrix height and alignment to every visible layer/marker.
                With XY locked, an isolated Y edit drives X; otherwise X drives
                Y. The scaling editor mirrors text edits so the last edit wins.
            fit: Fit the camera after applying; otherwise keep its distance
                and orientation, moving its focus with the stretched scene.

        Raises:
            ValueError: A multiplier is nonfinite or outside the allowed range.

        Side effects:
            Updates geometry transforms, coordinate labels, picking and render.
        """
        if any(not math.isfinite(value) or not MIN_AXIS_SCALE <= value <= MAX_AXIS_SCALE for value in values):
            raise ValueError(f"Axis multipliers must be between {MIN_AXIS_SCALE:g} and {MAX_AXIS_SCALE:g}.")
        limits = self.effective_z_range
        if limits is not None and not all(math.isfinite(value * values[2])
                for value in (*limits, limits[1] - limits[0])):
            raise ValueError("Z multiplier overflows the manual geometry range.")
        previous = self.canvas.axis_scale
        if self.equal_xy_locked:
            xy = values[1] if values[0] == previous[0] and values[1] != previous[1] else values[0]
            values = (xy, xy, values[2])
        camera = self.canvas.camera
        focus, position = camera.GetFocalPoint(), camera.GetPosition()
        shift = tuple(focus[axis] * (values[axis] / previous[axis] - 1) for axis in range(3))
        self.canvas.axis_scale = values
        self._update_axes()
        camera.SetFocalPoint(*(focus[axis] + shift[axis] for axis in range(3)))
        camera.SetPosition(*(position[axis] + shift[axis] for axis in range(3)))
        if fit:
            self.fit_camera()
        self.canvas.refresh_clipping()
        self.canvas.render()

    def _update_resolution(self) -> None:
        frame = self.canvas.frame
        if frame is None or frame.surface is None:
            return
        surface = self._sampled_surface(frame)
        assert surface is not None
        if self.cloud_patches:
            if surface.verts is None or not self._patches_ready():
                self.resolution.setText("Building surface patches from all valid points…")
            else:
                self.resolution.setText(f"Surface patches: {surface.faces.size // 4:,} triangles | "
                                        f"{surface.verts.size // 2:,} unconnected points | Z multiplier: {self.z_scale:g}")
            return
        if frame.point_coordinates is not None:
            label = "Mesh vertices" if frame.surface.lines is not None else "Point cloud"
            valid_count = len(frame.cloud_index.rows) if frame.cloud_index is not None else np.count_nonzero(frame.valid)
            self.resolution.setText(
                f"{label}: {len(surface.points):,} rendered / {valid_count:,} valid "
                f"/ {len(frame.scalar):,} source points | Z multiplier: {self.z_scale:g} | Value bounds apply to Z"
            )
            return
        ny, nx = surface.sampled_shape
        h, w = frame.scalar.shape
        self.resolution.setText(
            f"3D grid: {nx} x {ny} | Region: {w} x {h} | "
            f"X: {frame.x_start}..{frame.x_start + w - 1}, Y: {frame.y_start}..{frame.y_start + h - 1} | "
            f"Visible cells: {surface.faces.size // 5:,} | Height scale: {self.z_scale:g}"
            + (" | Image colors; grayscale height" if frame.composite else "")
        )

    def reset_view(self) -> None:
        """Restore an isometric camera fitted to the current surface."""
        self.canvas.view_isometric()
        self.fit_camera()

    def set_background_color(self, color: str, *, render: bool = True) -> None:
        """Recolor the canvas and annotations in place, preserving geometry and camera."""
        if color == self.canvas.background_color.hex_rgb:
            return
        self.canvas.set_background(color)
        self.canvas.material.set_marker_contrast(dark_background=self.canvas.annotation_color == "#ffffff")
        rgb = pv.Color(self.canvas.annotation_color).float_rgb
        axes = self.canvas.renderer.cube_axes_actor
        if axes is not None:
            for axis in range(3):
                axes.GetTitleTextProperty(axis).SetColor(*rgb)
                axes.GetLabelTextProperty(axis).SetColor(*rgb)
            for prop in (axes.GetXAxesLinesProperty(), axes.GetYAxesLinesProperty(), axes.GetZAxesLinesProperty(),
                         axes.GetXAxesGridlinesProperty(), axes.GetYAxesGridlinesProperty(), axes.GetZAxesGridlinesProperty()):
                prop.SetColor(*rgb)
        for bar in self.canvas.scalar_bars.values():
            bar.GetTitleTextProperty().SetColor(*rgb)
            bar.GetLabelTextProperty().SetColor(*rgb)
            bar.GetAnnotationTextProperty().SetColor(*rgb)
        if render:
            self.canvas.render()

    def shutdown(self) -> None:
        """Stop cursor timers and release the native VTK render window."""
        self._sampling_closed = True
        self._sample_timer.stop()
        self.canvas.camera.RemoveObserver(self._camera_observer)
        self._sample_pool.waitForDone()
        if self._patch_busy:
            self._patch_busy = False
            self.patch_busy_changed.emit(False)
        self.canvas._hover_timer.stop()
        self.canvas.close()
