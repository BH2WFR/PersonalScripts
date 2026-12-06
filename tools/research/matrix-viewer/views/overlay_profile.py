"""Shared signal/slice curves with lazy, per-matrix derivative caches.

Requirements: numpy, PySide6 and pyqtgraph. Usage: embedded in the workspace;
uses the ordinary profile's controls, zoom behavior and compact numeric axes.
Each layer keeps independent nonfinite colors and clipping emphasis.
Render snapshots carry shared multi-mode line widths/sample diameters and
per-channel rendering modes, line patterns, point shapes and colors. All style
changes reuse numerical derivative caches. Clipping caps remain solid emphasis.
The header shows aligned X; the workspace cursor table reports each source sample.
Derivative omission/jump totals share the header; explanations stay in tooltips.
"""

from bisect import bisect_left
from time import perf_counter

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
import pyqtgraph as pg

from ..core.clipping import clip_curve
from .cursor_readings import CursorSample
from ..core.data_model import FloatArray, RealArray
from ..processing.derivatives import DerivativeResult, differentiate
from .profile_view import CurvePane, ProfileView, _compact_sample, profile_pen
from ..core.workspace import ProfileSeries, RenderLayer
from ..core.value_markers import curve_markers
from ..core.render_style import CurveStyle, PointShape


class OverlayProfile(ProfileView):
    """Overlay independent matrices while retaining the normal profile controls."""

    settings_changed = QtCore.Signal()
    cursor_samples = QtCore.Signal(str, str, object)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        self._series: tuple[ProfileSeries, ...] = ()
        self._cache: dict[tuple[object, ...], DerivativeResult] = {}
        self._cursor_indices: dict[tuple[object, ...], np.ndarray] = {}
        self._drawn: list[tuple[object, ...] | None] = [None, None]
        self._items: list[list[pg.PlotDataItem]] = [[], []]
        super().__init__(parent)
        self.appearance_form.setRowVisible(self.color_button, False)
        self.title.setText("Overlay")
        self.jump_mode.setToolTip(f"{self.jump_mode.toolTip()}\nSettings apply to the selected matrix only.")
        self.jump_threshold.setToolTip("Jump threshold for the selected matrix only.")
        self.point_size.setToolTip("Signal/slice and derivative point size for all open matrices/channels in multiple mode.")
        self.point_size.valueChanged.connect(lambda _size: self.settings_changed.emit())
        self.line_width.setToolTip("Signal/slice and derivative line width for all open matrices/channels in multiple mode.")
        self.line_width.valueChanged.connect(lambda _width: self.settings_changed.emit())
        self.dash_scale.valueChanged.connect(lambda _scale: self.settings_changed.emit())
        for control in (self.style_selector, self.line_style, self.point_shape):
            control.setToolTip(f"{control.toolTip()}\nApplies only to the selected matrix/channel in multiple mode.")
            control.currentIndexChanged.connect(lambda _index: self.settings_changed.emit())

    def set_series(self, series: tuple[ProfileSeries, ...], reset: bool = False) -> None:
        """Update visible series without calculating derivatives on hidden pages.

        Args:
            series: Original samples and their display-only alignment.
            reset: Fit the currently visible curve canvas.
        """
        if tuple(item.key for item in series) != tuple(item.key for item in self._series):
            self.cursor_samples.emit("Source X", "dy/dx" if self.tabs.currentIndex() == 1 else "Y", ())
            self.signal_pane.invalidate_extrema()
            self.derivative_pane.invalidate_extrema()
            self.derivative_note.setText("Not calculated" if series else "No selection")
            self.derivative_note.setToolTip("")
        self._series = series
        self.title.setText("Overlay")
        self.legend_bar.set_entries(tuple((item.label, item.layer.color) for item in series))
        physical = bool(series and (series[0].layer.frame.x_grid is not None or series[0].layer.frame.y_grid is not None))
        for pane in (self.signal_pane, self.derivative_pane):
            pane.plot_item.getAxis("bottom").enableAutoSIPrefix(not physical)
        active = {item.key for item in series}
        self._cursor_indices = {key: order for key, order in self._cursor_indices.items() if key in active}
        self._cache = {key: value for key, value in self._cache.items() if key in active}
        self._draw_signal()
        self.signal_pane.range_notes.setVisible(bool(series))
        self.derivative_pane.range_notes.setVisible(bool(series))
        if self.isVisible() and self.tabs.currentIndex() == 1:
            self._derivative_timer.start()
        if reset:
            self.reset_view()

    def clear_selection(self) -> None:
        """Clear overlay curves and derivative caches after deselection."""
        self._derivative_timer.stop()
        self._cache.clear()
        self.set_series(())
        self._draw_derivatives()

    def _signature(self) -> tuple[object, ...]:
        return tuple(
            (series.key, series.mapping, series.layer.color, series.layer.clip_color, series.layer.markers,
             series.layer.profile_point_size, series.layer.profile_line_width, series.layer.profile_curve_style,
             series.layer.profile_line_style, series.layer.profile_dash_scale, series.layer.profile_point_shape, series.label)
            for series in self._series)

    def _clear_pane(self, pane: CurvePane, index: int) -> None:
        for item in self._items[index]:
            pane.plot_item.removeItem(item)
        self._items[index].clear()
        pane.curve.hide()

    def _curve(self, pane: CurvePane, index: int, x: FloatArray, y: RealArray,
               color: str, name: str | None = None, *, layer: RenderLayer, cap: bool = False) -> None:
        mode, line_width = layer.profile_curve_style, layer.profile_line_width
        points = mode != CurveStyle.LINE or len(x) == 1
        pen = None
        if cap:
            pen = pg.mkPen(color, width=max(3, line_width + 2))
        elif mode != CurveStyle.POINTS:
            pen = profile_pen(color, line_width, layer.profile_line_style, layer.profile_dash_scale)
        curve = pg.PlotDataItem(x=x, y=y, name=name, connect="finite",
            pen=pen,
            symbol=layer.profile_point_shape.value if points else None, symbolSize=layer.profile_point_size,
            symbolBrush=color, symbolPen=color if layer.profile_point_shape == PointShape.CROSSHAIR else None)
        pane.plot_item.addItem(curve)
        self._items[index].append(curve)

    def _draw_signal(self) -> None:
        signature = self._signature()
        if signature == self._drawn[0]:
            return
        pane = self.signal_pane
        self._clear_pane(pane, 0)
        pane.plot_item.setLabel("bottom", self._axis_label())
        for series in self._series:
            x = series.mapping.array(series.source_x)
            y = np.where(series.valid, series.shown, np.nan)
            if np.any(series.clipped):
                capped = clip_curve(series.values, series.valid, series.layer.frame.value_limits, 0)
                indices = np.arange(len(series.values), dtype=np.float64)
                x = series.mapping.array(np.interp(capped.x, indices, series.source_x))
                y = capped.y
                self._curve(pane, 0, x, y, series.layer.color, series.label, layer=series.layer)
                cap_x = series.mapping.array(np.interp(capped.cap_x, indices, series.source_x))
                if series.layer.markers.highlight_clipped:
                    self._curve(pane, 0, cap_x, capped.cap_y, series.layer.clip_color, cap=True,
                                layer=series.layer)
                    marked = series.clipped & np.isfinite(series.source_x)
                    dots = pg.PlotDataItem(series.mapping.array(series.source_x[marked]), series.shown[marked],
                                          pen=None, symbol=series.layer.profile_point_shape.value,
                                          symbolSize=series.layer.profile_point_size, symbolPen=None,
                                          symbolBrush=series.layer.clip_color)
                    pane.plot_item.addItem(dots)
                    self._items[0].append(dots)
            else:
                self._curve(pane, 0, x, y, series.layer.color, series.label, layer=series.layer)
            for group in curve_markers(series.values, series.shown, series.valid, series.layer.markers):
                coordinates = series.mapping.array(series.source_x[group.indices])
                finite_x = np.isfinite(coordinates)
                dots = pg.PlotDataItem(coordinates[finite_x], group.heights[finite_x], pen=None, symbol="o",
                                      symbolSize=series.layer.markers.size, symbolPen=None, symbolBrush=group.color)
                dots.setZValue(2)
                pane.plot_item.addItem(dots)
                self._items[0].append(dots)
        self._drawn[0] = signature

    def _redraw(self) -> None:
        self._draw_signal()
        if self.isVisible() and self.tabs.currentIndex() == 1:
            self._draw_derivatives()

    def _invalidate_derivative(self) -> None:
        # Settings belong to the selected entry; its owner supplies an updated
        # snapshot. Unaffected matrices retain their numeric derivative caches.
        self.settings_changed.emit()

    def _tab_changed(self) -> None:
        self._derivative_timer.stop()
        self.readout.setText("Move over a curve to inspect its matrix and source coordinates")
        if self.tabs.currentIndex() == 1:
            self._ensure_derivative()

    def showEvent(self, event: QtGui.QShowEvent) -> None:
        """Resume pending derivative work only when this profile is visible."""
        super().showEvent(event)
        if self.tabs.currentIndex() == 1:
            self._derivative_timer.start()

    def _ensure_derivative(self) -> None:
        if not self.isVisible() or self.tabs.currentIndex() != 1 or not self.tabs.isTabEnabled(1):
            return
        for series in self._series:
            if series.key in self._cache:
                continue
            started = perf_counter()
            print(f"[Derivative] Computing: {series.label}; samples={len(series.values):,}; "
                  f"spacing=original X; jump threshold={series.layer.threshold}", flush=True)
            result = differentiate(series.values, series.valid & ~series.clipped,
                                   series.layer.threshold, x_values=series.source_x)
            self._cache[series.key] = result
            print(f"[Derivative] Finished: {series.label}; undefined={len(result.undefined_indices):,}; "
                  f"calculation time={(perf_counter() - started) * 1000:.3f} ms", flush=True)
        self._draw_derivatives()

    def _draw_derivatives(self) -> None:
        signature = self._signature()
        if signature == self._drawn[1] or any(series.key not in self._cache for series in self._series):
            return
        pane = self.derivative_pane
        self._clear_pane(pane, 1)
        pane.plot_item.setLabel("bottom", self._axis_label())
        markers: list[FloatArray] = []
        for series in self._series:
            result = self._cache[series.key]
            order = np.argsort(series.source_x, kind="stable")
            x = series.mapping.array(series.source_x)
            y = np.where(result.valid, result.values, np.nan)
            self._curve(pane, 1, x[order], y[order], series.layer.color, series.label,
                        layer=series.layer)
            markers.append(x[result.undefined_indices])
        points = np.concatenate(markers) if markers else np.empty(0)
        self.undefined_markers.setData(points, np.zeros(len(points)))
        self._set_derivative_summary(len(points), sum(self._cache[series.key].jump_count for series in self._series),
            "Each curve uses its original X coordinates and its own jump threshold. "
            "Clipped samples are omitted; display alignment does not affect differentiation.")
        self._drawn[1] = signature

    def _axis_label(self) -> str:
        if self._series:
            first = self._series[0]
            grid = first.layer.frame.x_grid if first.row else first.layer.frame.y_grid
            if grid is not None:
                return f"{grid.label('X' if first.row else 'Y')} (aligned; derivative uses source coordinates)"
        return "Display X (aligned; derivative uses source X)"

    def _hover_series(self, position: QtCore.QPointF, derivative: bool) -> None:
        pane = self.derivative_pane if derivative else self.signal_pane
        if not pane.view_box.sceneBoundingRect().contains(position.x(), position.y()):
            return
        point = pane.view_box.mapSceneToView(position)
        pane.crosshair.setValue(point.x())
        pane.crosshair.show()
        self.readout.setText(f"Display X={point.x():.6g}")
        samples: list[CursorSample] = []
        for series in self._series:
            source_x = series.source_x
            order = self._cursor_indices.get(series.key)
            if order is None:
                finite = np.flatnonzero(np.isfinite(source_x))
                order = finite[np.argsort(source_x[finite], kind="stable")]
                self._cursor_indices[series.key] = order
            if not len(order):
                continue
            target = series.mapping.inverse(point.x())
            if target < source_x[order[0]] or target > source_x[order[-1]]:
                continue
            # Search only finite samples, including for unsorted XY input.
            right = bisect_left(order, target, key=source_x.__getitem__)
            index = int(order[right])
            if right and target - source_x[order[right - 1]] < source_x[index] - target:
                index = int(order[right - 1])
            if derivative:
                result = self._cache.get(series.key)
                value = ("pending" if result is None else
                         _compact_sample(result.values, index) if result.valid[index] else "undefined")
            else:
                value = _compact_sample(series.values, index)
                if series.clipped[index]:
                    value += f" → {_compact_sample(series.shown, index)}"
                elif not series.valid[index] and np.isfinite(series.values[index]):
                    value += " (hidden)"
            samples.append(CursorSample(series.layer.uid, _compact_sample(source_x, index), value))
        self.cursor_samples.emit("Source X", "dy/dx" if derivative else "Y", tuple(samples))

    def _hover(self, position: QtCore.QPointF) -> None:
        self._hover_series(position, False)

    def _hover_derivative(self, position: QtCore.QPointF) -> None:
        self._hover_series(position, True)
