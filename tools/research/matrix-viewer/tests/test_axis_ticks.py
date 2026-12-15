"""Check linear ticks in data units and their mapping onto the VTK box."""

from importlib import import_module
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from vtkmodules.vtkRenderingCore import vtkPolyDataMapper
from vtkmodules.util.numpy_support import vtk_to_numpy

from test_data_model import PACKAGE, loader, model
from utils.qt_widgets import configure_qt_application

ticks = import_module("personal_matrix_viewer.core.axis_ticks")


class AxisTickTests(unittest.TestCase):
    def test_preferred_intervals(self) -> None:
        for minimum, expected in ((.011, .02), (.029, .03), (.07, .08), (.09, .1), (.31, .4),
                                  (1.2, 2), (2.1, 3), (6.1, 8), (11, 15), (21, 25),
                                  (59, 60), (61, 80), (101, 150), (210, 250)):
            self.assertEqual(ticks.tick_step(minimum), expected)
            self.assertEqual(ticks.tick_step(expected), expected)

    def test_outward_rounding_and_explicit_bounds(self) -> None:
        self.assertEqual(ticks.axis_ticks(-53, 102, 8, cover=True), (-60, -30, 0, 30, 60, 90, 120))
        explicit = ticks.GridAxis.create((-3.12, 4.53), (-6.24, 9.06), exact=True)
        for zoom in (.2, 1., 3.5):
            values = explicit.ticks(zoom)
            self.assertEqual((values[0], values[-1]), explicit.source)
            np.testing.assert_allclose([explicit.position(v) for v in values], np.array(values) * 2.)
        for upper in (0, np.inf, np.nan):
            self.assertEqual(ticks.axis_ticks(0, upper, 8), ())

    def test_decimal_boundaries_and_label_precision(self) -> None:
        values = ticks.axis_ticks(-.3, .3, 7)
        self.assertEqual([ticks.tick_text(v, .1) for v in values],
                         ["-0.3", "-0.2", "-0.1", "0", "0.1", "0.2", "0.3"])
        self.assertNotEqual(ticks.tick_text(1e12, .01), ticks.tick_text(1e12 + .01, .01))
        self.assertEqual(ticks.tick_text(-0., .01), "0")
        self.assertEqual(ticks.tick_text(1e-15, 1.), "1e-15")

    def test_ticks_cover_the_entire_axis_when_zoomed(self) -> None:
        axis = ticks.GridAxis.create((-73., 58.), (-73., 58.), exact=False)
        for zoom in (.4, 1., 1.75, 4., 17., 1e8):
            values = axis.ticks(zoom)
            step = values[1] - values[0]
            self.assertLessEqual(len(values), ticks.MAX_GRID_INTERVALS + 1)
            self.assertLess(values[0] - axis.source[0], step)
            self.assertLess(axis.source[1] - values[-1], step)
            np.testing.assert_allclose(np.diff(values), step)

    def test_locked_step_preserves_origin_and_bounds_allocations(self) -> None:
        self.assertEqual(ticks.locked_ticks(-31, 46, 15, 650), (-30, -15, 0, 15, 30, 45))
        self.assertLessEqual(len(ticks.locked_ticks(-1e12, 1e12, .01, 650)), 651)


class ViewTickTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            cls.views = import_module("personal_matrix_viewer.views.surface_view")
            cls.plots = import_module("personal_matrix_viewer.views.plot_support")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)
            cls.app = app

    def test_curve_and_image_axes_keep_origin_when_panned(self) -> None:
        for axis, size in ((self.plots.LinearAxis("bottom"), 510), (self.plots.EndpointAxis("left"), 312)):
            for start in (-.3, -.29):
                step, values = axis.tickValues(start, start + .6, size)[0]
                self.assertAlmostEqual(step, .1)
                labels = axis.tickStrings(values, 1., step)
                self.assertEqual(labels[-6:], ["-0.2", "-0.1", "0", "0.1", "0.2", "0.3"])
            axis.setTickSpacing(major=5., minor=1.)
            self.assertEqual(axis.tickValues(0., 20., size)[0][0], 5.)

    def test_locked_flat_ticks_survive_zoom(self) -> None:
        for axis in (self.plots.LinearAxis("bottom"), self.plots.EndpointAxis("left")):
            axis.set_locked_step(15.)
            for span in (30., 120., 300.):
                step, values = axis.tickValues(-span, span, 640)[0]
                self.assertEqual(step, 15.)
                np.testing.assert_allclose(np.diff(values), step)
            axis.set_locked_step(None)
            self.assertNotEqual(axis.tickValues(-30., 30., 640)[0][0], 15.)

    def test_scaled_cloud_labels_correspond_to_grid_positions(self) -> None:
        xyz = np.array([[-53., 12., -21.], [102., 111., 57.], [50., 35., 16.], [0., 100., 30.]])
        doc = model.Document(Path("cloud.npy"), xyz)
        frame = model.prepare_frame(doc, model.default_selection(doc, model.ViewMode.POINTS), model.Limits(), 0)
        view = self.views.SurfaceView()
        try:
            view.set_frame(frame, "viridis", frame.color_limits(model.Axis.Z), 2., True)
            original = np.array(view.canvas.grid_bounds).reshape(3, 2)
            np.testing.assert_allclose(original[0], (-60, 120))
            view._update_axes()
            np.testing.assert_allclose(view.canvas.grid_bounds, original.ravel())
            view.set_axis_scale((2., 2., .5))
            bounds = np.array(view.canvas.grid_bounds).reshape(3, 2)
            np.testing.assert_allclose(bounds, original * [[2.], [2.], [.5]])
            for axis, scale in enumerate((2., 2., 1.)):
                for value in view.current_ticks()[axis]:
                    self.assertAlmostEqual(view._grid_axes[axis].position(value), value * scale)
            view.set_z_view_range((-3.12, 4.53))
            np.testing.assert_allclose(view.canvas.grid_bounds[4:], (-1.56, 2.265))
        finally:
            view.shutdown()
            view.close()

    def _check_segments(self, mapper: vtkPolyDataMapper, full: tuple[float, ...]) -> None:
        """Verify the actual lines sent to VTK, not just the camera limits."""
        segments = vtk_to_numpy(mapper.GetInput().GetPoints().GetData()).reshape(-1, 2, 3)
        bounds = np.array(full).reshape(3, 2)
        sides = (segments == bounds[:, 0]) | (segments == bounds[:, 1])
        self.assertTrue(np.all(sides.sum(axis=2) >= 2))
        # Every line runs the full length of exactly one dimension.
        lengths = np.abs(segments[:, 1] - segments[:, 0])
        self.assertTrue(np.all(np.count_nonzero(lengths, axis=1) == 1))
        self.assertTrue(np.all((lengths == 0) | (lengths == bounds[:, 1] - bounds[:, 0])))
        # Internal tick lines meet in pairs at the common far edge.
        for axis in range(3):
            positions = segments[~sides[:, 0, axis], 0, axis]
            values, counts = np.unique(positions, return_counts=True)
            self.assertTrue(np.all(counts == 2))
            if len(values) >= 2:
                step = values[1] - values[0]
                np.testing.assert_allclose(np.diff(values), step)
                self.assertLessEqual(values[0] - bounds[axis, 0], step * 1.000001)
                self.assertLessEqual(bounds[axis, 1] - values[-1], step * 1.000001)

    def test_wheel_updates_only_unlocked_grid_in_both_projections(self) -> None:
        path = PACKAGE / "test-matrixes" / "arrays_a.npz"
        with np.load(path) as archive:
            doc = model.Document(path, archive["surface"])
        frame = model.prepare_frame(doc, model.default_selection(doc), model.Limits(), 0)
        view = self.views.SurfaceView()
        canvas = view.canvas

        def wheel(steps: int) -> None:
            pos = QtCore.QPointF(130., 90.)
            event = QtGui.QWheelEvent(pos, pos, QtCore.QPoint(), QtCore.QPoint(0, 120 * steps),
                                      QtCore.Qt.MouseButton.NoButton, QtCore.Qt.KeyboardModifier.NoModifier,
                                      QtCore.Qt.ScrollPhase.NoScrollPhase, False)
            canvas.wheelEvent(event)
            self.assertTrue(event.isAccepted())

        try:
            canvas.render_window.SetSize(640, 480)
            view.set_frame(frame, "viridis", frame.color_limits(model.Axis.Z), 4.16168, True)
            grid = view._surface_grid
            self.assertFalse(grid.actor.GetUseBounds())
            self.assertFalse(grid.actor.GetPickable())
            full = canvas.grid_bounds
            self.assertEqual(full[:4], (0., 28., 0., 21.))
            for parallel in (False, True):
                canvas.set_parallel_projection(parallel)
                view.fit_camera()
                original = view.current_ticks()
                bounds = canvas._navigation_box()
                wheel(8)
                zoomed = view._ticks
                self.assertNotEqual(zoomed, original)
                np.testing.assert_allclose(canvas._navigation_box(), bounds)
                self.assertEqual(grid.actor.GetBounds(), full)
                self._check_segments(grid.mapper, full)
                view.set_locked_ticks(zoomed)
                wheel(-8)
                self.assertEqual(view._ticks, zoomed)
                self.assertEqual(grid.actor.GetBounds(), full)
                view.set_locked_ticks(None)
                self.assertEqual(view._ticks, original)
                self._check_segments(grid.mapper, full)
        finally:
            view.shutdown()
            view.close()

    def test_cloud_grid_tracks_camera_with_fixed_ticks(self) -> None:
        path = PACKAGE / "test-matrixes" / "cloud_ball_hue.ply"
        doc = loader.load_document(path)
        frame = model.prepare_frame(doc, model.default_selection(doc, model.ViewMode.POINTS), model.Limits(), 0)
        view = self.views.SurfaceView()
        try:
            canvas = view.canvas
            camera = canvas.camera
            canvas.render_window.SetSize(1000, 670)
            view.set_frame(frame, "viridis", frame.color_limits(model.Axis.Z), 1., True)
            grid = view._surface_grid
            full = canvas.grid_bounds
            center = np.mean(np.array(full).reshape(3, 2), axis=1)
            camera.Zoom(3.4)
            ticks_at_zoom = view.current_ticks()
            view.set_locked_ticks(ticks_at_zoom)
            for parallel in (False, True):
                canvas.set_parallel_projection(parallel)
                for sign in (1, -1):
                    offset = np.array([20., 15., -10.])
                    camera.SetFocalPoint(*(center + offset))
                    camera.SetPosition(*(center + offset + sign * np.array([160., -365., -195.])))
                    camera.Roll(17.)
                    canvas.refresh_clipping()
                    self.assertEqual(view.current_ticks(), ticks_at_zoom)
                    self.assertEqual(grid.actor.GetBounds(), full)
                    self._check_segments(grid.mapper, full)
                    far = np.array(full).reshape(3, 2)[np.arange(3), (0, 1, 1) if sign > 0 else (1, 0, 0)]
                    np.testing.assert_array_equal(grid.mapper.GetInput().GetPoint(0), far)
        finally:
            view.shutdown()
            view.close()

    def test_export_tiles_preserve_full_frame_labels(self) -> None:
        doc = model.Document(Path("surface.npy"), np.arange(100.).reshape(10, 10))
        frame = model.prepare_frame(doc, model.default_selection(doc), model.Limits(), 0)
        view = self.views.SurfaceView()
        canvas = view.canvas

        def labels() -> list[tuple[str, tuple[float, float]]]:
            return [(label.GetInput(), label.GetPosition()) for label in view._surface_grid.labels
                    if label.GetVisibility()]

        try:
            canvas.render_window.SetSize(800, 600)
            view.set_frame(frame, "viridis", frame.color_limits(model.Axis.Z), .1, True)
            original = view.current_ticks()
            positions = labels()
            self.assertTrue(positions)
            canvas.render_window.SetTileScale(2, 2)
            canvas.camera.Zoom(2.)
            self.assertEqual(view.current_ticks(), original)
            self.assertEqual(labels(), positions)
            canvas.render_window.SetTileScale(1, 1)
            self.assertNotEqual(view.current_ticks(), original)
            self.assertNotEqual(labels(), positions)
        finally:
            canvas.render_window.SetTileScale(1, 1)
            view.shutdown()
            view.close()

    def test_matrix_color_bar_and_scientific_height_labels(self) -> None:
        doc = model.Document(Path("grid.npy"), np.linspace(-.02231, .0552, 120).reshape(10, 12))
        frame = model.prepare_frame(doc, model.default_selection(doc), model.Limits(), 0)
        view = self.views.SurfaceView()
        try:
            view.set_frame(frame, "viridis", (-.02231, .0552), 100., True)
            self.assertIn("10^-2", view._surface_grid.titles[2])
            for value in view.current_ticks()[2]:
                self.assertAlmostEqual(view._grid_axes[2].position(value), value * 100.)
            bar = view.canvas.scalar_bar
            self.assertTrue(bar.GetUseCustomLabels())
            np.testing.assert_allclose(np.asarray(bar.GetCustomLabels()), [-.02, 0., .02, .04])
            view.set_endpoint_ticks(True)
            np.testing.assert_allclose(np.asarray(bar.GetCustomLabels()), [-.02231, 0., .02, .04, .0552])
            np.testing.assert_allclose(view.canvas.grid_bounds[4:], [-2.231, 5.52])
        finally:
            view.shutdown()
            view.close()
