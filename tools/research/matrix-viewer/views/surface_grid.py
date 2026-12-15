"""One world-space wire grid with screen-aligned annotations for the 3D view."""

import math

import numpy as np
from numpy.typing import NDArray
import pyvista as pv
from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper, vtkRenderer, vtkTextActor

from ..core.axis_ticks import GridAxis, SurfaceTicks, tick_text

type Points = NDArray[np.float64]
type RGB = tuple[float, float, float]
type Label = tuple[str, float, float, float]

# The zero corner is the far corner. Each set bit selects the nearer end
# of that axis. Every rear face uses the same eight world-space vertices.
_CORNERS = (np.arange(8)[:, None] & (1 << np.arange(3))) != 0
_TEXT_SIZE = 12


def _segments(corners: Points, positions: tuple[Points, ...]) -> Points:
    """Trace the nine box edges and both legs of every interior grid line."""
    parts = []
    for axis, values in enumerate(positions):
        a, b, c = (1 << ((axis + i) % 3) for i in range(3))
        parts.append(corners[[[0, a], [b, b | a], [c, c | a]]])
        # Both segments meet on the same rear edge. Never truncate a line
        # at the first or last tick of a different axis, even outside the view.
        low, high = sorted((corners[0, axis], corners[a, axis]))
        interior = values[(values > low) & (values < high)]
        if interior.size:
            lines = np.tile(corners[[[b, 0], [0, c]]], (len(interior), 1, 1))
            lines[:, :, axis] = np.repeat(interior, 2)[:, None]
            parts.append(lines)
    return np.concatenate(parts)


def _label_edge(axis: int, screen: Points, size: Points) -> tuple[int, Points] | None:
    """Choose a projected silhouette edge, preferring lower X/Y and left Z labels."""
    a, b, c = (1 << ((axis + i) % 3) for i in range(3))
    best, score = None, -math.inf
    for start in (b, c, 0):
        p, q = screen[start], screen[start | a]
        dx, dy = q - p
        length = math.hypot(dx, dy)
        if length < 16 or not math.isfinite(length):
            continue
        normal = np.array([-dy, dx]) / length
        distances = (screen - p) @ normal
        if distances.sum() > 0:
            normal = -normal
            distances = -distances
        # Exclude an interior ridge even if it lies nearer the screen center.
        if distances.max() > .5 or np.any(np.maximum(p, q) < 0) or np.any(np.minimum(p, q) > size):
            continue
        preference = -normal[0 if axis == 2 else 1]
        if preference > score:
            best, score = (start, normal), preference
    return best


class SurfaceGrid:
    """Draw all faces, edges and labels using one fixed box and one camera."""

    def __init__(self, renderer: vtkRenderer, x_title: str, y_title: str, color: RGB) -> None:
        self.renderer = renderer
        self.titles = (x_title, y_title, "Value")
        self.mapper = vtkPolyDataMapper()
        self.actor = vtkActor()
        self.actor.SetMapper(self.mapper)
        self.actor.GetProperty().LightingOff()
        self.actor.PickableOff()
        self.actor.UseBoundsOff()
        renderer.AddActor(self.actor)
        self.labels: list[vtkTextActor] = []
        self._geometry_key: tuple[object, ...] | None = None
        self._view_key: tuple[object, ...] | None = None
        self.set_color(color)

    def set_color(self, color: RGB) -> None:
        """Keep text and lines in contrast with the scene background."""
        self.actor.GetProperty().SetColor(*color)
        for label in self.labels:
            label.GetTextProperty().SetColor(*color)

    def draw(self, grids: tuple[GridAxis, ...], ticks: SurfaceTicks, z_multiplier: float,
             pixel_ratio: float) -> None:
        """Update geometry only when tick positions or the rear faces change."""
        camera = self.renderer.GetActiveCamera()
        width, height = self.renderer.GetSize()
        if width < 1 or height < 1:
            return
        key = (grids, ticks, z_multiplier, self.titles, width, height, pixel_ratio,
               camera.GetPosition(), camera.GetFocalPoint(), camera.GetViewUp(),
               camera.GetParallelProjection(), camera.GetParallelScale(), camera.GetViewAngle())
        if key == self._view_key:
            return
        self._view_key = key
        bounds = np.array([grid.world for grid in grids])
        if camera.GetParallelProjection():
            direction = np.asarray(camera.GetDirectionOfProjection())
        else:
            direction = bounds.mean(axis=1) - camera.GetPosition()
        far_high = direction > 0
        corners = np.where(_CORNERS ^ far_high, bounds[:, 1], bounds[:, 0])
        shape = (grids, ticks, tuple(far_high))
        if shape != self._geometry_key:
            self._geometry_key = shape
            self._positions = tuple(np.array([grid.position(v) for v in values])
                                    for grid, values in zip(grids, ticks, strict=True))
            lines = _segments(corners, self._positions)
            cells = np.empty((len(lines), 3), dtype=np.int64)
            cells[:, 0] = 2
            cells[:, 1:] = np.arange(2 * len(lines)).reshape(-1, 2)
            self.mapper.SetInputData(pv.PolyData(lines.reshape(-1, 3), lines=cells.ravel()))

        # The same camera matrix projects all corners. Interpolate homogeneous
        # coordinates along each edge *before* perspective division.
        matrix = pv.array_from_vtkmatrix(camera.GetCompositeProjectionTransformMatrix(width / height, 0., 1.))
        clip = corners @ matrix[:, :3].T + matrix[:, 3]
        size = np.array([width, height], dtype=float) / pixel_ratio
        annotations: list[Label] = []
        if (clip[:, 3] > 0).all():
            screen = (clip[:, :2] / clip[:, 3:4] + 1) * (.5 * size)
            for axis, values in enumerate(ticks):
                edge = _label_edge(axis, screen, size)
                if edge is None or not values:
                    continue
                start, normal = edge
                end = start | (1 << axis)
                delta = corners[end, axis] - corners[start, axis]
                if not delta:
                    continue
                fractions = (self._positions[axis] - corners[start, axis]) / delta
                coords = clip[start] + fractions[:, None] * (clip[end] - clip[start])
                anchors = (coords[:, :2] / coords[:, 3:4] + 1) * (.5 * size)
                divisor = z_multiplier if axis == 2 else 1.
                spacing = (values[1] - values[0]) / divisor
                for (x, y), value in zip(anchors, values, strict=True):
                    if 0 <= x < size[0] and 0 <= y < size[1]:
                        text = tick_text(value / divisor, spacing)
                        self._place(annotations, text, np.array([x, y]), normal, size, 6.)
                midpoint = (screen[start] + screen[end]) * .5
                self._place(annotations, self.titles[axis], midpoint, normal, size, 34.)
        self._update_text(annotations, size, pixel_ratio)

    @staticmethod
    def _place(labels: list[Label], text: str, anchor: Points, normal: Points, size: Points, gap: float) -> None:
        half_width = max(5., len(text) * _TEXT_SIZE * .31)
        half_height = _TEXT_SIZE * .65
        x, y = anchor + normal * (gap + abs(normal[0]) * half_width + abs(normal[1]) * half_height)
        if not (half_width < x < size[0] - half_width and half_height < y < size[1] - half_height):
            return
        if any(abs(x - a) < half_width + w + 3 and abs(y - b) < 2 * half_height + 2 for _, a, b, w in labels):
            return
        labels.append((text, x, y, half_width))

    def _update_text(self, annotations: list[Label], size: Points, pixel_ratio: float) -> None:
        """Reuse the text pool. Only on-screen labels need a VTK prop."""
        while len(self.labels) < len(annotations):
            label = vtkTextActor()
            label.PickableOff()
            label.UseBoundsOff()
            label.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
            prop = label.GetTextProperty()
            prop.SetJustificationToCentered()
            prop.SetVerticalJustificationToCentered()
            prop.SetColor(*self.actor.GetProperty().GetColor())
            self.renderer.AddViewProp(label)
            self.labels.append(label)
        for label, (text, x, y, _) in zip(self.labels, annotations):
            label.SetInput(text)
            label.GetTextProperty().SetFontSize(round(_TEXT_SIZE * pixel_ratio))
            label.SetPosition(x / size[0], y / size[1])
            label.VisibilityOn()
        for label in self.labels[len(annotations):]:
            label.VisibilityOff()
