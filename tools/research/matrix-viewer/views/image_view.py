"""Interactive matrix image with source-pixel readout and profile marker.

Requirements: PySide6, pyqtgraph, numpy and matplotlib colormaps.
Usage: embedded in the viewer's matrix tab.
Laplace sigma/omega planes fit their axes independently for readable contours.
An explicit X:Y aspect choice overrides that default across matrix switches.
Optional opaque pixel annotations distinguish Inf, -Inf and NaN; clipping
outlines can be hidden independently of actual value clamping.
Discrete points reuse the sampled grid used by 3D, with screen-pixel diameters
and original scalar/image colors. Overlay layers keep their own style/size.
Nonfinite annotations remain filled pixels; clipped points use the clip color.
Color bounds share a compact top information strip with the cursor readout.
Calculated data extrema sit beside the X-axis title, also in exported figures.
"""

import math
from dataclasses import replace
import numpy as np

from PySide6 import QtCore, QtGui, QtWidgets
import pyqtgraph as pg
from pyqtgraph.graphicsItems.PlotItem.PlotItem import PlotItem
from pyqtgraph.graphicsItems.ViewBox.ViewBox import ViewBox

from ..core.data_model import DEFAULT_CLIP_COLOR, ColorArray, Frame, IndexArray, format_sample
from ..core.grid_sampling import REFINE_DELAY_MS, GridPlan
from .plot_support import (AxisFooterLabel, EndpointAxis, LinearAxis, NavigationViewBox, RangeLabel,
                           compact_axis, graphics_scene, pyside_graphics_view)
from ..core.workspace import RenderLayer
from .cursor_readings import raster_sample
from ..core.value_markers import MarkerStyle, nonfinite_mask
from ..core.coordinates import AxisMap
from ..core.render_style import DEFAULT_POINT_SIZE, ImageStyle
from ..forms.ui_image_view import Ui_ImageView

PLOT_CONTENT_MARGIN = 2
IMAGE_FIT_PADDING = 0.02
# Qt's raster engine uses signed 16-bit coordinates for large image draws.
QT_RASTER_MAX_EDGE = 32767


class MatrixImageItem(pg.ImageItem):
    """Let Qt shrink display-ready color pixels while keeping magnified samples sharp."""

    def paint(self, painter: QtGui.QPainter, *args: object) -> None:
        if self.image is not None and self.image.ndim == 3 and not self.autoDownsample:
            transform = painter.deviceTransform()
            shrink = max(abs(transform.m11()), abs(transform.m22())) < 1
            painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, shrink)
        super().paint(painter, *args)


def _color_map(name: str, *, source: str | None = None) -> pg.ColorMap:
    color_map = pg.colormap.get(name, source=source)
    if color_map is None:
        raise ValueError(f"Unavailable colormap: {name}")
    return color_map


class ImageView(QtWidgets.QWidget, Ui_ImageView):
    """Zoomable row-major image; x is column and y is row, starting at zero.

    Args:
        parent: Optional owning Qt widget.
    """

    cursor_samples = QtCore.Signal(str, str, object)
    single_cursor_sample = QtCore.Signal(str, str, str, str)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setupUi(self)
        self.frame: Frame | None = None
        self._independent_axes = False
        self._equal_xy_override: bool | None = None
        self._layers: tuple[RenderLayer, ...] = ()
        self._layer_items: dict[int, pg.ImageItem] = {}
        self._layer_annotations: dict[int, pg.ImageItem] = {}
        self._layer_points: dict[int, pg.ScatterPlotItem] = {}
        self._layer_keys: dict[int, tuple[object, ...]] = {}
        self._point_key: tuple[object, ...] = ()
        self._style = ImageStyle.IMAGE
        self._point_size = DEFAULT_POINT_SIZE
        self._cmap = _color_map("viridis")
        self._levels = (0.0, 1.0)
        self.extrema_generation = 0
        self._extrema_key: tuple[int, ...] = ()
        self.clip_color = QtGui.QColor(DEFAULT_CLIP_COLOR)
        self.marker_style = MarkerStyle()
        layout = self.form_layout
        self.readout.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        header = self.form_header
        self.color_range_label = RangeLabel("Color range")
        header.insertWidget(header.count() - 1, self.color_range_label)
        self.graphics = pg.GraphicsLayoutWidget()
        self.graphics.ci.setContentsMargins(*(PLOT_CONTENT_MARGIN,) * 4)
        native_view = pyside_graphics_view(self.graphics)
        # Transparent layers and a moving InfiniteLine need their old pixels
        # repainted together. This is event-driven; cached images are reused.
        native_view.setViewportUpdateMode(QtWidgets.QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        layout.addWidget(native_view)
        self.view_box = NavigationViewBox(self.fit_bounds, fit_padding=IMAGE_FIT_PADDING, constrain_after_zoom=True)
        self.plot = PlotItem(viewBox=self.view_box, axisItems={"left": LinearAxis("left"), "bottom": LinearAxis("bottom")})
        self.extrema_label = AxisFooterLabel(self.plot)
        self.extrema_label.hide()
        self.graphics.ci.addItem(self.plot)
        self.plot.setLabel("bottom", "Column (x)")
        self.plot.setLabel("left", "Row (y)")
        for name in ("bottom", "left"):
            compact_axis(self.plot.getAxis(name))
        self.view_box.invertY(True)
        self.view_box.setAspectLocked(True)
        self.plot.setMenuEnabled(False)
        self.view_box.setMouseMode(ViewBox.PanMode)
        self.item = MatrixImageItem(axisOrder="row-major")
        self.plot.addItem(self.item)
        self.points = pg.ScatterPlotItem()
        self.plot.addItem(self.points)
        self.clip_overlay = pg.ImageItem(axisOrder="row-major")
        self.clip_overlay.setOpts(autoDownsample=False)
        self.plot.addItem(self.clip_overlay)
        self.bar = pg.ColorBarItem(values=(0, 1), colorMap=self._cmap, interactive=False)
        self.bar.setImageItem(self.item, insert_in=self.plot)
        self.color_axis = EndpointAxis("right")
        self.bar.setAxisItems({"right": self.color_axis})
        self.bar.axis = self.color_axis
        self.color_axis.unlinkFromView()
        self.color_axis.setRange(*self.bar.values)
        # ColorBarItem otherwise reserves 45 px even for one-digit labels.
        self.bar.axis.setWidth(None)
        compact_axis(self.bar.axis)
        self.marker = pg.InfiniteLine(angle=0, pen=pg.mkPen("#ff1111", width=2))
        self.plot.addItem(self.marker)
        self.marker.hide()
        graphics_scene(native_view).sigMouseMoved.connect(self._hover)
        self._sample_timer = QtCore.QTimer(self, singleShot=True, interval=REFINE_DELAY_MS)
        self._sample_timer.timeout.connect(self._refresh_sampled_points)
        self.view_box.sigRangeChanged.connect(self._schedule_points)
        self.view_box.sigResized.connect(self._schedule_points)

    def _schedule_points(self) -> None:
        if ((self.frame is not None and self.frame.grid_tiles is not None and self._style == ImageStyle.POINTS)
                or any(layer.frame.grid_tiles is not None and layer.image_style == ImageStyle.POINTS for layer in self._layers)):
            self._sample_timer.start()

    def _refresh_sampled_points(self) -> None:
        if self._layers:
            self.set_layers(self._layers)
        else:
            self._update_points()

    def _point_plan(self, frame: Frame, x: AxisMap = AxisMap(), y: AxisMap = AxisMap()) -> GridPlan | None:
        if frame.grid_tiles is None:
            return None
        height, width = frame.scalar.shape
        xr, yr = self.view_box.viewRange()
        xm, ym = frame.x_mapping.then(x), frame.y_mapping.then(y)
        def extent(bounds: list[float], mapping: AxisMap, start: int, size: int) -> tuple[int, int]:
            low, high = sorted(mapping.inverse(value) - start for value in bounds)
            return max(0, math.floor(low) - 1), min(size - 1, math.ceil(high) + 1)
        left, right = extent(xr, xm, frame.x_start, width)
        top, bottom = extent(yr, ym, frame.y_start, height)
        pixels = max(self.view_box.width(), self.view_box.height()) * self.devicePixelRatioF()
        edge = max(64, min(224, round(pixels / 3)))
        return GridPlan.for_view((left, right, top, bottom), edge)

    @staticmethod
    def _point_indices(frame: Frame, plan: GridPlan | None) -> tuple[IndexArray, IndexArray]:
        if plan is None:
            assert frame.surface is not None
            return frame.surface.rows - frame.y_start, frame.surface.columns - frame.x_start
        h, w = frame.scalar.shape
        left, right, top, bottom = plan.bounds
        if left > right or top > bottom:
            empty = np.empty(0, dtype=np.int64)
            return empty, empty
        ys, xs = plan.indices((h, w))
        rows, columns = np.nonzero(frame.valid[np.ix_(ys, xs)])
        return ys[rows], xs[columns]

    def set_frame(self, frame: Frame, cmap: str, levels: tuple[float, float], reset: bool, *,
                  style: ImageStyle = ImageStyle.IMAGE, point_size: float = DEFAULT_POINT_SIZE) -> None:
        """Display a prepared matrix and optionally fit its complete bounds.

        Args:
            frame: Matrix frame with a display image.
            cmap: Matplotlib colormap name.
            levels: Color mapping minimum and maximum.
            reset: Fit the image if True; otherwise preserve zoom and pan.
            style: Filled image pixels or sampled points.
            point_size: Diameter of points in screen pixels.

        Side effects:
            Updates the image, colorbar and cursor label.
        """
        self._clear_layers()
        self._invalidate_extrema((id(frame),))
        self._style, self._point_size, self._levels = style, point_size, levels
        self.item.setVisible(style == ImageStyle.IMAGE)
        self.points.setVisible(style == ImageStyle.POINTS)
        self.frame = frame
        self._axis_labels(frame)
        self.readout.setText("Move over the image to inspect a pixel")
        # Pixel centers coincide with the integer coordinates of the 3D mesh.
        h, w = frame.scalar.shape
        direct_color = frame.composite and max(h, w) <= QT_RASTER_MAX_EDGE
        color_levels = None if direct_color else (0, 255)
        self.item.setImage(frame.image, autoLevels=False, levels=color_levels if frame.composite else levels,
                           autoDownsample=not direct_color)
        self.item.setRect(frame.x_mapping.forward(frame.x_start - 0.5), frame.y_mapping.forward(frame.y_start - 0.5),
                          w * frame.x_mapping.scale, h * frame.y_mapping.scale)
        self.bar.setVisible(not frame.composite)
        self.color_range_label.set_limits(None if frame.composite else levels)
        if frame.composite:
            # setOpts supports clearing the LUT; setLookupTable's annotation omits None.
            # Override any initial deferred colorbar levels after setImage, so
            # the first RGB(A) image is not saturated into an all-white preview.
            self.item.setOpts(lut=None, levels=color_levels)
        else:
            self._cmap = _color_map(cmap, source="matplotlib")
            self.bar.setColorMap(self._cmap)
            self.bar.setLevels(levels)
        self._update_clip_overlay()
        if reset:
            self.reset_view()

    def _clear_layers(self) -> None:
        for item in (*self._layer_items.values(), *self._layer_annotations.values(), *self._layer_points.values()):
            self.plot.removeItem(item)
        self._layer_items.clear()
        self._layer_annotations.clear()
        self._layer_points.clear()
        self._layer_keys.clear()
        self._layers = ()

    def _invalidate_extrema(self, key: tuple[int, ...]) -> None:
        """Clear manually calculated data bounds only when source data changes."""
        if key != self._extrema_key:
            self._extrema_key = key
            self.extrema_generation += 1
            self.extrema_label.clear()
            self.extrema_label.hide()

    def _axis_labels(self, frame: Frame) -> None:
        independent = bool(frame.x_grid and frame.x_grid.symbol == "ω"
                           and frame.y_grid and frame.y_grid.symbol == "σ")
        if independent != self._independent_axes:
            if self._equal_xy_override is None:
                self.view_box.setAspectLocked(not independent)
            self._independent_axes = independent
        self.plot.setLabel("bottom", frame.x_grid.label() if frame.x_grid else "Column (x)")
        self.plot.setLabel("left", frame.y_grid.label("Y") if frame.y_grid else "Row (y)")
        self.plot.getAxis("bottom").enableAutoSIPrefix(frame.x_grid is None)
        self.plot.getAxis("left").enableAutoSIPrefix(frame.y_grid is None)
        self.view_box.invertY(not (frame.y_grid and frame.y_grid.frequency))

    @property
    def equal_xy_override(self) -> bool | None:
        """An explicit image aspect setting, or None for coordinate-domain defaults."""
        return self._equal_xy_override

    def set_equal_xy(self, enabled: bool | None) -> None:
        """Choose equal data-unit scaling or free axes for this image viewport.

        Args:
            enabled: True locks X:Y to 1:1, False permits independent scales,
                and None follows the source coordinate domain.

        Side effects:
            Retains the explicit choice across data/coordinate-domain changes.
            May expand a visible axis range to maintain equal unit lengths.
        """
        self._equal_xy_override = enabled
        self.view_box.setAspectLocked(not self._independent_axes if enabled is None else enabled, ratio=1)

    def set_layers(self, layers: tuple[RenderLayer, ...], reset: bool = False) -> None:
        """Overlay scalar matrices using fixed RGB colors and value-based opacity.

        Args:
            layers: Compatible matrix snapshots with independent XY transforms.
            reset: Fit all aligned extents when True.
        """
        self.frame = None
        self._invalidate_extrema(tuple(id(layer.frame) for layer in layers))
        self._layers = layers
        if layers:
            self._axis_labels(layers[0].frame)
        self.item.hide()
        self.points.hide()
        self.points.clear()
        self._point_key = ()
        self.clip_overlay.hide()
        self.bar.hide()
        self.color_range_label.set_limits(None)
        wanted = {layer.uid for layer in layers}
        for uid in tuple(self._layer_items):
            if uid not in wanted:
                self.plot.removeItem(self._layer_items.pop(uid))
                self.plot.removeItem(self._layer_annotations.pop(uid))
                self.plot.removeItem(self._layer_points.pop(uid))
                self._layer_keys.pop(uid, None)
        for order, layer in enumerate(layers):
            frame = layer.frame
            item = self._layer_items.get(layer.uid)
            if item is None:
                item = pg.ImageItem(axisOrder="row-major")
                item.setOpts(autoDownsample=True)
                self.plot.addItem(item)
                self._layer_items[layer.uid] = item
                annotations = pg.ImageItem(axisOrder="row-major")
                annotations.setOpts(autoDownsample=False)
                self.plot.addItem(annotations)
                self._layer_annotations[layer.uid] = annotations
                dots = pg.ScatterPlotItem()
                self.plot.addItem(dots)
                self._layer_points[layer.uid] = dots
            annotations = self._layer_annotations[layer.uid]
            dots = self._layer_points[layer.uid]
            point_mode = layer.image_style == ImageStyle.POINTS
            item.setVisible(not point_mode)
            dots.setVisible(point_mode)
            image_key = (id(frame), layer.color, layer.clip_color, layer.markers,
                         layer.image_style, layer.image_point_size, layer.x, layer.y)
            plan = self._point_plan(frame, layer.x, layer.y) if point_mode else None
            previous = self._layer_keys.get(layer.uid, ())
            if previous != (image_key, plan):
                low, high = frame.limits
                color = QtGui.QColor(layer.color)
                if point_mode and frame.surface is not None:
                    rows, columns = self._point_indices(frame, plan)
                    if frame.composite and frame.image is not None:
                        colors = np.asarray(frame.image[rows, columns], dtype=np.uint8).copy()
                    else:
                        values = frame.display_scalar[rows, columns]
                        colors = np.empty((len(rows), 4), dtype=np.uint8)
                        colors[:, :3] = (color.red(), color.green(), color.blue())
                        colors[:, 3] = (0.08 + 0.92 * np.clip((values.astype(np.float64) - low) / (high - low), 0, 1)) * 255
                    self._point_clip_colors(colors, frame, rows, columns, layer.markers, QtGui.QColor(layer.clip_color))
                    self._set_points(dots, frame, rows, columns, colors, layer.image_point_size, layer.x, layer.y)
                elif frame.composite:
                    item.setImage(frame.image, autoLevels=False, levels=(0, 255))
                    dots.clear()
                else:
                    intensity = np.nan_to_num(np.clip((frame.display_scalar.astype(np.float64) - low) / (high - low), 0, 1))
                    rgba = np.empty((*frame.scalar.shape, 4), dtype=np.uint8)
                    rgba[..., :3] = (color.red(), color.green(), color.blue())
                    rgba[..., 3] = (0.08 + 0.92 * intensity) * frame.valid * 255
                    item.setImage(rgba, autoLevels=False, levels=(0, 255))
                    dots.clear()
                self._layer_keys[layer.uid] = (image_key, plan)
            if not previous or previous[0] != image_key:
                marks = self._annotation_image(frame, replace(layer.markers, highlight_clipped=False)
                                               if point_mode else layer.markers, QtGui.QColor(layer.clip_color))
                if marks is None:
                    annotations.clear()
                    annotations.hide()
                else:
                    annotations.setImage(marks, autoLevels=False, levels=(0, 255))
                    annotations.show()
            height, width = frame.scalar.shape
            xm, ym = frame.x_mapping.then(layer.x), frame.y_mapping.then(layer.y)
            item.setRect(xm.forward(frame.x_start - 0.5), ym.forward(frame.y_start - 0.5),
                         width * xm.scale, height * ym.scale)
            item.setOpacity(layer.opacity)
            item.setZValue(order)
            dots.setOpacity(layer.opacity)
            dots.setZValue(order)
            annotations.setRect(xm.forward(frame.x_start - 0.5), ym.forward(frame.y_start - 0.5),
                                width * xm.scale, height * ym.scale)
            annotations.setZValue(len(layers) + order)
        self.marker.setZValue(2 * len(layers) + 1)
        self.readout.setText("Move over the overlay to inspect source and display coordinates")
        if reset:
            self.reset_view()

    def set_profile(self, by_row: bool, index: float | None) -> None:
        """Mark the selected row or column in image coordinates.

        Args:
            by_row: True for a horizontal row, False for a vertical column.
            index: Zero-based source index, or None to clear the marker.
        """
        if index is None:
            self.marker.hide()
            return
        self.marker.setAngle(0 if by_row else 90)
        value = index
        if self.frame is not None:
            value = (self.frame.y_mapping if by_row else self.frame.x_mapping).forward(index)
        self.marker.setValue(value)
        self.marker.show()

    def set_profile_color(self, color: QtGui.QColor) -> None:
        """Change the row/column marker color without changing its visibility.

        Args:
            color: Color selected with Qt's native color dialog.
        """
        self.marker.setPen(pg.mkPen(color, width=2))

    def set_clip_color(self, color: QtGui.QColor) -> None:
        """Recolor the image's clipping-region outlines.

        Args:
            color: Opaque color for threshold-region boundaries.
        """
        self.clip_color = color
        self._update_clip_overlay()

    def _update_clip_overlay(self) -> None:
        frame = self.frame
        style = replace(self.marker_style, highlight_clipped=False) if self._style == ImageStyle.POINTS else self.marker_style
        rgba = self._annotation_image(frame, style, self.clip_color) if frame is not None else None
        self._update_points()
        if frame is None or rgba is None:
            self.clip_overlay.clear()
            self.clip_overlay.hide()
            return
        self.clip_overlay.setImage(rgba, autoLevels=False, levels=(0, 255))
        h, w = frame.scalar.shape
        self.clip_overlay.setRect(frame.x_mapping.forward(frame.x_start - 0.5), frame.y_mapping.forward(frame.y_start - 0.5),
                                  w * frame.x_mapping.scale, h * frame.y_mapping.scale)
        self.clip_overlay.show()

    def _update_points(self) -> None:
        """Recolor sampled points only when their data or appearance changes."""
        frame = self.frame
        if self._style != ImageStyle.POINTS or frame is None or frame.surface is None:
            self.points.clear()
            self._point_key = ()
            return
        plan = self._point_plan(frame)
        key = (id(frame), self._cmap, self._levels, self._point_size, self.clip_color.name(), self.marker_style, plan)
        if key == self._point_key:
            return
        rows, columns = self._point_indices(frame, plan)
        if frame.composite and frame.image is not None:
            colors = np.asarray(frame.image[rows, columns], dtype=np.uint8).copy()
        else:
            low, high = self._levels
            values = np.clip((frame.display_scalar[rows, columns].astype(np.float64) - low) / (high - low), 0, 1)
            table = self._cmap.getLookupTable(0, 1, 256, alpha=True, mode=pg.ColorMap.BYTE)
            palette = np.asarray(table, dtype=np.uint8)
            colors = palette[np.asarray(values * 255, dtype=np.uint8)]
        self._point_clip_colors(colors, frame, rows, columns, self.marker_style, self.clip_color)
        self._set_points(self.points, frame, rows, columns, colors, self._point_size)
        self._point_key = key

    @staticmethod
    def _point_clip_colors(colors: ColorArray, frame: Frame, rows: IndexArray, columns: IndexArray,
                           style: MarkerStyle, color: QtGui.QColor) -> None:
        """Color clamped sampled vertices without changing their coordinates."""
        if style.highlight_clipped:
            clipped = frame.clip_kind[rows, columns] != 0
            colors[clipped, :3] = (color.red(), color.green(), color.blue())

    @staticmethod
    def _set_points(item: pg.ScatterPlotItem, frame: Frame, rows: IndexArray, columns: IndexArray,
                    colors: ColorArray, size: float,
                    x: AxisMap = AxisMap(), y: AxisMap = AxisMap()) -> None:
        """Draw sampled centers with shared brushes; avoid huge RGB texture atlases."""
        if not len(rows):
            item.clear()
            return
        unique, indices = np.unique(colors, axis=0, return_inverse=True)
        brushes = [QtGui.QBrush(QtGui.QColor(int(rgba[0]), int(rgba[1]), int(rgba[2]), int(rgba[3])))
                   for rgba in unique]
        item.setData(x=frame.x_mapping.then(x).array(columns + frame.x_start),
                     y=frame.y_mapping.then(y).array(rows + frame.y_start),
                     size=size, symbol="o", pen=None, brush=[brushes[index] for index in indices],
                     pxMode=True, useCache=not frame.composite)

    @staticmethod
    def _annotation_image(frame: Frame, style: MarkerStyle, clip_color: QtGui.QColor) -> ColorArray | None:
        """Build opaque pixel annotations only when enabled matches exist."""
        rgba: ColorArray | None = None
        if style.highlight_clipped and frame.clip_outline is not None and np.any(frame.clip_outline):
            rgba = np.zeros((*frame.scalar.shape, 4), dtype=np.uint8)
            rgba[frame.clip_outline] = (clip_color.red(), clip_color.green(), clip_color.blue(), 255)
        if style.show_nonfinite:
            for kind, name in style.colors():
                mask = nonfinite_mask(frame.scalar, kind)
                if np.any(mask):
                    if rgba is None:
                        rgba = np.zeros((*frame.scalar.shape, 4), dtype=np.uint8)
                    color = QtGui.QColor(name)
                    rgba[mask] = (color.red(), color.green(), color.blue(), 255)
        return rgba

    def set_marker_style(self, style: MarkerStyle) -> None:
        """Refresh single-matrix annotations without changing data or zoom.

        Args:
            style: Appearance flags and nonfinite colors for the shown channel.
        """
        if self.marker_style != style:
            self.marker_style = style
            self._update_clip_overlay()

    def fit_bounds(self) -> tuple[tuple[float, float], tuple[float, float]] | None:
        """Return displayed matrix X/Y bounds, excluding the infinite profile line.

        Includes aligned overlays and pixel edges. Returns None without data;
        reading these bounds does not change either viewport axis.
        """
        if self._layers:
            xs = [(layer.frame.x_mapping.then(layer.x).forward(layer.frame.x_start - 0.5),
                   layer.frame.x_mapping.then(layer.x).forward(layer.frame.x_start + layer.frame.scalar.shape[1] - 0.5)) for layer in self._layers]
            ys = [(layer.frame.y_mapping.then(layer.y).forward(layer.frame.y_start - 0.5),
                   layer.frame.y_mapping.then(layer.y).forward(layer.frame.y_start + layer.frame.scalar.shape[0] - 0.5)) for layer in self._layers]
            return ((min(x[0] for x in xs), max(x[1] for x in xs)),
                    (min(y[0] for y in ys), max(y[1] for y in ys)))
        if self.frame is not None:
            h, w = self.frame.scalar.shape
            x, y = self.frame.x_start, self.frame.y_start
            xm, ym = self.frame.x_mapping, self.frame.y_mapping
            return ((xm.forward(x - 0.5), xm.forward(x + w - 0.5)),
                    (ym.forward(y - 0.5), ym.forward(y + h - 0.5)))
        return None

    def reset_view(self) -> None:
        """Fit the complete matrix bounds, excluding the infinite profile line."""
        bounds = self.fit_bounds()
        if bounds is not None:
            self.view_box.setRange(xRange=bounds[0], yRange=bounds[1], padding=IMAGE_FIT_PADDING)

    def set_theme(self, dark: bool) -> None:
        """Set plot background and axis colors for the requested UI theme.

        Args:
            dark: True selects a dark background.
        """
        self.graphics.setBackground("#151b25" if dark else "#ffffff")
        for name in ("left", "bottom"):
            axis = self.plot.getAxis(name)
            axis.setPen("#adb9cb" if dark else "#465368")
            axis.setTextPen("#dce5f2" if dark else "#263247")
        self.bar.axis.setPen("#adb9cb" if dark else "#465368")
        self.bar.axis.setTextPen("#dce5f2" if dark else "#263247")

    def _hover(self, position: QtCore.QPointF) -> None:
        if self._layers:
            if not self.view_box.sceneBoundingRect().contains(position.x(), position.y()):
                return
            point = self.view_box.mapSceneToView(position)
            samples = tuple(sample for layer in self._layers
                            if (sample := raster_sample(layer, point.x(), point.y())) is not None)
            self.readout.setText(f"Display X={point.x():.6g}  Y={point.y():.6g}")
            self.cursor_samples.emit("Col, row", "Value", samples)
            return
        if self.frame is None or not self.plot.sceneBoundingRect().contains(position.x(), position.y()):
            self.readout.setText("Outside image")
            self.single_cursor_sample.emit("Col, row", "Value", "—", "—")
            return
        point = self.item.mapFromScene(position.x(), position.y())
        # mapFromScene is in image-local coordinates (pixel edges, not centers).
        x, y = math.floor(point.x()), math.floor(point.y())
        h, w = self.frame.scalar.shape
        if not (0 <= x < w and 0 <= y < h):
            self.readout.setText("Outside image")
            self.single_cursor_sample.emit("Col, row", "Value", "—", "—")
            return
        value = format_sample(self.frame.scalar, y, x)
        suffix = "  [filtered / nonfinite]" if not self.frame.valid[y, x] else ""
        if self.marker_style.show_nonfinite and not np.isfinite(self.frame.scalar[y, x]):
            suffix = "  [nonfinite marker; original value]"
        if self.frame.clip_kind[y, x]:
            suffix = f"  [clamped to {format_sample(self.frame.display_scalar, y, x)}]"
        label = "luminance" if self.frame.composite else "value"
        column, row = x + self.frame.x_start, y + self.frame.y_start
        display = self.view_box.mapSceneToView(position)
        x_label = self.frame.x_grid.label() if self.frame.x_grid is not None else "X"
        y_label = self.frame.y_grid.label("Y") if self.frame.y_grid is not None else "Y"
        self.readout.setText(f"Display {x_label}={display.x():.6g}  {y_label}={display.y():.6g}")
        self.single_cursor_sample.emit("Col, row", label.capitalize(), f"{column}, {row}", value + suffix)
