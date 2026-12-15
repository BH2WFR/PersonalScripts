"""Check clamped height-field geometry without creating a GUI window.

Requirements: numpy, opencv-python, PySide6, pyvista, pyvistaqt, vtk.
Usage: unittest discovery in this directory.
"""

import importlib
import importlib.util
import os
from pathlib import Path
import sys
import unittest

import numpy as np
from fixture_store import preserve_document
import pyvista as pv
from vtkmodules.vtkRenderingCore import vtkPropPicker

os.environ["QT_API"] = "pyside6"
PACKAGE = Path(__file__).resolve().parents[1]
if "personal_matrix_viewer" not in sys.modules:
    spec = importlib.util.spec_from_file_location("personal_matrix_viewer", PACKAGE / "__init__.py",
                                                submodule_search_locations=[str(PACKAGE)])
    assert spec is not None and spec.loader is not None
    package = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = package
    spec.loader.exec_module(package)
model = importlib.import_module("personal_matrix_viewer.core.data_model")
surface = importlib.import_module("personal_matrix_viewer.views.surface_view")
lighting = importlib.import_module("personal_matrix_viewer.views.surface_lighting")


class SurfaceClippingTests(unittest.TestCase):
    """Threshold caps preserve footprint and strictly bound displayed heights."""

    def test_occluded_light_outline(self) -> None:
        """Keep a pickable rim through points and faces without covering their centers."""
        plot = pv.Plotter(off_screen=True, lighting="none", window_size=(241, 241))
        try:
            plot.render_window.SetMultiSamples(0)
            material = lighting.SurfaceLighting()
            material.enabled = True
            plot.add_light(material.light)
            plot.renderer.AddActor(material.marker)
            bounds = np.array([[-1., 1.]] * 3)
            plane = pv.Plane(i_resolution=96, j_resolution=96)
            blocker = plot.add_mesh(plane, color="green", lighting=False, point_size=4)
            plot.camera_position = [(0., 0., 2.5), (0., 0., 0.), (0., 1., 0.)]
            plot.camera.SetParallelScale(.5)
            plot.camera.SetClippingRange(.01, 6.)
            plot.show(auto_close=False)
            picker = vtkPropPicker()

            def marker_row() -> np.ndarray:
                plot.render()
                pixels = plot.screenshot()[120, :, :3]
                # Both strokes are neutral. The amber body also differs from the green plane.
                return (pixels[:, 0] >= pixels[:, 1]) & (np.abs(np.arange(len(pixels)) - 120) < 32)

            for parallel in (False, True):
                plot.camera.SetParallelProjection(parallel)
                material.set_position((0., 0., .4), bounds)
                self.assertTrue(marker_row()[120])
                amber = plot.screenshot()[120, 120, :3]
                self.assertGreater(int(amber[0]), int(amber[1]) + 30)
                self.assertGreater(int(amber[1]), int(amber[2]) + 80)
                material.set_marker_contrast(dark_background=True)
                material.set_marker_pixel_ratio(2.)
                plot.render()
                white = plot.screenshot()[:, :, :3]
                np.testing.assert_array_equal(white[120, 120], np.full(3, white[120, 120, 0]))
                self.assertGreater(white[120, 120, 0], 190)
                self.assertGreater(int(white[116, 116, 0]), int(white[124, 124, 0]) + 40)
                stroke = white[120, 96:120]
                self.assertTrue(np.any(np.all(stroke < 30, axis=1)))
                self.assertTrue(np.any(np.all(stroke > 245, axis=1)))
                material.set_marker_pixel_ratio(1.)
                material.set_marker_contrast(dark_background=False)
                material.set_position((0., 0., -.4), bounds)
                for style in ("surface", "points"):
                    blocker.prop.style = style
                    row = marker_row()
                    self.assertFalse(row[120])
                    self.assertTrue(row[:120].any() and row[121:].any())
                    picker.PickProp(int(np.flatnonzero(row)[0]), 120, plot.renderer)
                    self.assertEqual(picker.GetViewProp(), material.marker)
                    picker.PickProp(120, 120, plot.renderer)
                    self.assertEqual(picker.GetViewProp(), blocker)
                    blocker.SetPosition(-.5, 0., 0.)
                    partial = marker_row()
                    self.assertTrue(partial[:120].any())
                    self.assertFalse(partial[116])
                    self.assertTrue(partial[124])
                    blocker.SetPosition(0., 0., 0.)
        finally:
            plot.close()

    def test_intensity_scales_all_sources_and_preserves_ambient(self) -> None:
        plot = pv.Plotter(off_screen=True, lighting="none", window_size=(101, 101))
        try:
            plane = pv.Plane(i_resolution=1, j_resolution=1)
            actor = plot.add_mesh(plane, show_scalar_bar=False)
            material = lighting.SurfaceLighting()
            material.light.position = (0., 0., 2.)
            plot.add_light(material.light)
            plot.camera_position = [(0., 0., 2.), (0., 0., 0.), (0., 1., 0.)]
            lighting.apply_glossy_material(actor, plane, "#806040",
                properties=lighting.MaterialProperties(ambient=.1, diffuse=.6, specular=.15, fill=.25))
            plot.show(auto_close=False)
            for source, light in ((lighting.LightSource.POINT, material.light),
                                  (lighting.LightSource.HEADLIGHT, material.headlight),
                                  (lighting.LightSource.CAMERA_POINT, material.camera_point)):
                plot.remove_all_lights()
                plot.add_light(light)
                lighting.apply_light_source(actor, source)
                pixels = []
                for intensity in (0., .5, 1., 2.):
                    lighting.apply_light_levels(actor, lighting.LightLevels(intensity, intensity, intensity))
                    plot.render()
                    pixels.append(plot.screenshot()[50, 50, :3].astype(int))
                np.testing.assert_allclose(pixels[0], (13, 10, 6), atol=1)
                self.assertTrue(np.all(np.diff(pixels, axis=0) > 0), (source, pixels))
        finally:
            plot.close()

    def test_independent_lighting_components(self) -> None:
        """Isolate each gain and locate the specular lobe for all three light types."""
        plot = pv.Plotter(off_screen=True, lighting="none", window_size=(151, 151))
        try:
            plot.render_window.SetMultiSamples(0)
            mesh = pv.Sphere(theta_resolution=64, phi_resolution=64)
            actor = plot.add_mesh(mesh, show_scalar_bar=False)
            lights = lighting.SurfaceLighting()
            lights.light.position = (1., 0., 2.)
            plot.add_light(lights.light)
            plot.camera_position = [(0., 0., 2.), (0., 0., 0.), (0., 1., 0.)]
            plot.set_background("black")
            lighting.apply_glossy_material(actor, mesh, "#806040",
                properties=lighting.MaterialProperties(ambient=.35, diffuse=.65, specular=.25, fill=.4))
            plot.show(auto_close=False)

            def render(diffuse: float, specular: float, fill: float, ambient: float) -> np.ndarray:
                lighting.apply_light_levels(actor, lighting.LightLevels(diffuse, specular, fill, ambient))
                plot.render()
                return plot.screenshot()[:, :, :3].astype(int)

            for source, light in ((lighting.LightSource.POINT, lights.light),
                                  (lighting.LightSource.HEADLIGHT, lights.headlight),
                                  (lighting.LightSource.CAMERA_POINT, lights.camera_point)):
                plot.remove_all_lights()
                plot.add_light(light)
                lighting.apply_light_source(actor, source)
                self.assertEqual(render(0, 0, 0, 0).max(), 0)
                ambient = render(0, 0, 0, 1)
                diffuse = render(1, 0, 0, 0)
                fill = render(0, 0, 1, 0)
                self.assertGreater(min(ambient.max(), diffuse.max(), fill.max()), 10)
                base = render(1, 0, 1, 1)
                np.testing.assert_allclose(base, np.maximum(ambient, diffuse + fill), atol=1)
                highlight = render(0, 1, 0, 0)
                normal = render(1, 1, 1, 1)
                brighter = render(1, 2, 1, 1)
                self.assertGreater((brighter - normal).max(), 8, source)
                self.assertLessEqual(np.abs((brighter - normal)[highlight == 0]).max(), 1)
                np.testing.assert_allclose(brighter, base + (255 - base) * 2 * highlight / 255, atol=2)
        finally:
            plot.close()

    def test_parallel_headlight_uniformity_and_rotation(self) -> None:
        """Both projections give a flat plane one shade that follows camera tilt."""
        plot = pv.Plotter(off_screen=True, lighting="none", window_size=(161, 161))
        try:
            plot.render_window.SetMultiSamples(0)
            plane = pv.Plane(i_resolution=1, j_resolution=1)
            actor = plot.add_mesh(plane, show_scalar_bar=False)
            material = lighting.SurfaceLighting()
            plot.add_light(material.headlight)
            self.assertFalse(material.headlight.positional)
            lighting.apply_glossy_material(actor, plane, "#c89664")
            lighting.apply_face_edges(actor, lighting.FaceEdges.INVERTED)
            lighting.apply_light_source(actor, lighting.LightSource.HEADLIGHT)
            plot.view_xy()
            plot.show(auto_close=False)
            for parallel in (False, True):
                plot.camera.SetParallelProjection(parallel)
                plot.render()
                pixels = plot.screenshot()[55:106, 55:106, :3]
                self.assertLessEqual(np.ptp(pixels, axis=(0, 1)).max(), 1)
                # Leave visible headroom in the brightest channel and keep
                # the darker channels from washing out in the frontal view.
                np.testing.assert_allclose(pixels[25, 25], [217, 171, 125], atol=2)
                lighting.apply_material_properties(actor, lighting.MaterialProperties(specular=0, fill=0))
                plot.camera.Elevation(60)
                plot.render()
                np.testing.assert_allclose(plot.screenshot()[80, 80, :3], np.array([200, 150, 100]) * .39, atol=2)
                plot.camera.Elevation(-60)
                lighting.apply_material_properties(actor, lighting.MaterialProperties())
            plot.remove_all_lights()
            plot.add_light(material.light)
            material.light.position = (0., 0., 2.)
            lighting.apply_light_source(actor, lighting.LightSource.POINT)
            lighting.apply_material_properties(actor, lighting.MaterialProperties(specular=0, fill=0))
            plot.render()
            np.testing.assert_allclose(plot.screenshot()[80, 80, :3], np.array([200, 150, 100]) * .78, atol=2)
        finally:
            plot.close()

    def test_camera_point_light_follows_view_and_diverges(self) -> None:
        """The top of a plane stays brighter as the camera rolls in either projection."""
        plot = pv.Plotter(off_screen=True, lighting="none", window_size=(161, 161))
        try:
            plot.render_window.SetMultiSamples(0)
            plane = pv.Plane(i_size=2., j_size=2., i_resolution=1, j_resolution=1)
            actor = plot.add_mesh(plane, show_scalar_bar=False)
            material = lighting.SurfaceLighting()
            plot.add_light(material.camera_point)
            self.assertTrue(material.camera_point.positional)
            lighting.apply_glossy_material(
                actor, plane, "#c89664", source=lighting.LightSource.CAMERA_POINT,
                properties=lighting.MaterialProperties(ambient=0, diffuse=1, specular=0, fill=0))
            lighting.apply_face_edges(actor, lighting.FaceEdges.INVERTED)
            plot.camera_position = [(0., 0., 2.), (0., 0., 0.), (0., 1., 0.)]
            plot.camera.SetParallelScale(1.)
            plot.show(auto_close=False)
            for parallel in (True, False):
                plot.camera.SetParallelProjection(parallel)
                for roll in (0., 90.):
                    plot.camera.SetRoll(roll)
                    plot.render()
                    np.testing.assert_allclose(
                        material.camera_point.GetTransformedPosition(),
                        np.array(plot.camera.position) + 1.5 * np.array(plot.camera.up), atol=1e-6)
                    pixels = plot.screenshot()
                    np.testing.assert_allclose(pixels[80, 80, :3], [160, 120, 80], atol=2)
                    self.assertGreater(pixels[30, 80, 0], pixels[80, 80, 0])
                    self.assertGreater(pixels[80, 80, 0], pixels[130, 80, 0])
        finally:
            plot.close()

    def test_headlight_preserves_source_hues_and_low_intensities(self) -> None:
        """Direct light should compress bright RGB uniformly and leave darker colors alone."""
        plot = pv.Plotter(off_screen=True, lighting="none", window_size=(101, 101))
        try:
            rgb = np.array([250, 150, 50], dtype=np.uint8)
            plane = pv.Plane(i_resolution=1, j_resolution=1)
            plane.point_data[lighting.MODEL_RGB] = np.tile(rgb, (plane.n_points, 1))
            actor = plot.add_mesh(plane, show_scalar_bar=False)
            plot.add_light(lighting.SurfaceLighting().headlight)
            lighting.apply_glossy_material(actor, plane, None, source=lighting.LightSource.HEADLIGHT)
            plot.view_xy()
            plot.show(auto_close=False)
            self.assertLess(plot.screenshot()[50, 50, 0], 230)
            lighting.apply_material_properties(actor, lighting.MaterialProperties(specular=0))
            plot.render()
            matte = plot.screenshot()[50, 50, :3].astype(float)
            self.assertGreater(matte[0], 210)
            np.testing.assert_allclose(matte / matte[0], rgb / rgb[0], atol=.01)
            lighting.set_material_color(actor, "#503020")
            plot.render()
            np.testing.assert_allclose(plot.screenshot()[50, 50, :3], np.array([80, 48, 32]) * .78 * 1.72, atol=2)
        finally:
            plot.close()

    def test_glossy_ambient_floor_before_highlights(self) -> None:
        """Check the rendered shader for both RGB and uniform material colors."""
        plot = pv.Plotter(off_screen=True, lighting="none", window_size=(101, 101))
        try:
            plot.render_window.SetMultiSamples(0)
            plane = pv.Plane(i_resolution=1, j_resolution=1)
            rgb = np.array([200, 150, 100], dtype=np.uint8)
            plane.point_data[lighting.MODEL_RGB] = np.tile(rgb, (plane.n_points, 1))
            actor = plot.add_mesh(plane, show_scalar_bar=False)
            lighting.apply_glossy_material(actor, plane, None)
            lighting.apply_face_edges(actor, lighting.FaceEdges.INVERTED)
            light = pv.Light(position=(0, 0, 2), focal_point=(0, 0, 0), positional=True, cone_angle=180)
            plot.add_light(light)
            plot.view_xy()
            plot.show(auto_close=False)
            for override in (None, "#c89664", "#ffffff"):
                lighting.set_material_color(actor, override)
                color = np.full(3, 255) if override == "#ffffff" else rgb
                for intensity, specular, expected in ((0., .55, .38), (.25, 0., .38), (1., 0., .78),
                                                      (1., .1, .78), (1., .55, .78), (1., .85, .78)):
                    light.intensity = intensity
                    lighting.apply_material_properties(actor, lighting.MaterialProperties(specular=specular, fill=0))
                    plot.render()
                    pixel = plot.screenshot()[50, 50, :3]
                    base = color * expected
                    np.testing.assert_allclose(pixel, base + (255 - base) * intensity * specular, atol=2)
                    self.assertLess(pixel.max(), 255)
                # Fill lifts a front-facing shadow without changing fully lit pixels
                # or adding a second highlight. The same actor receives live edits.
                for intensity, expected in ((0., .78 * .80), (1., .78)):
                    light.intensity = intensity
                    lighting.apply_material_properties(actor, lighting.MaterialProperties())
                    plot.render()
                    pixel = plot.screenshot()[50, 50, :3]
                    base = color * expected
                    np.testing.assert_allclose(pixel, base + (255 - base) * intensity * .55, atol=2)
                    self.assertLess(pixel.max(), 255)
        finally:
            plot.close()

    def test_glossy_crease_normals_ignore_wires_and_preserve_source_ids(self) -> None:
        """A perpendicular wall stays flat while a shallow bend stays smooth."""
        points = np.array([[0., 0., 0.], [1., 0., 0.], [1., 1., 0.], [0., 1., 0.],
                           [0., 0., 1.], [0., 1., 1.], [2., 0., .2], [2., 1., .2], [3., 1., 0.]])
        mesh = pv.PolyData(points, faces=[4, 0, 1, 2, 3, 4, 0, 3, 5, 4, 4, 1, 6, 7, 2],
                           lines=[2, 0, 3], verts=[1, 8])
        mesh.point_data[surface.SOURCE_INDEX_FIELD] = np.arange(len(points))
        colors = np.array([[10, 20, 30, 255], [40, 50, 60, 255], [255, 0, 0, 255],
                           [0, 255, 0, 255], [0, 0, 255, 255]], dtype=np.uint8)
        mesh.cell_data[lighting.CELL_COLORS] = colors
        actor = pv.Actor(mapper=pv.DataSetMapper(dataset=mesh))
        lighting.apply_glossy_material(actor, mesh, None)
        shaded = pv.wrap(actor.mapper.GetInput())
        ids = shaded.point_data[surface.SOURCE_INDEX_FIELD]
        np.testing.assert_array_equal(shaded.points, points[ids])
        np.testing.assert_array_equal(shaded.cell_data[lighting.MODEL_RGB], colors[:, :3])
        np.testing.assert_array_equal(shaded.lines, mesh.lines)
        np.testing.assert_array_equal(shaded.verts, mesh.verts)
        self.assertEqual(mesh.n_points, len(points))
        floor, wall, ramp = shaded.faces.reshape(-1, 5)[:, 1:]
        normals = np.asarray(shaded.point_data["Normals"])
        np.testing.assert_allclose(normals[wall], [[1., 0., 0.]] * 4, atol=1e-6)
        np.testing.assert_allclose(normals[floor[[0, 3]]], [[0., 0., 1.]] * 2, atol=1e-6)
        np.testing.assert_array_equal(floor[[1, 2]], ramp[[0, 3]])
        self.assertTrue(-.2 < normals[floor[1], 0] < 0.)

    def test_entity_colors_and_interpolated_vertex_colors_share_a_mesh(self) -> None:
        points = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [1., 1., 0.]])
        rgb = np.array([[255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 255, 0]], dtype=np.uint8)
        topology = model.MeshTopology((np.array([[0, 1, 2], [2, 1, 3]]),), np.array([[0, 1]]),
                                      np.array([[40, 50, 60, 255], [0, 0, 255, 0]], dtype=np.uint8),
                                      np.array([[1, 2, 3]], dtype=np.uint8))
        doc = model.Document(Path("entity.ply"), points, topology=topology, vertex_colors=rgb, is_xyz_source=True)
        grid = model.prepare_frame(doc, model.default_selection(doc), model.Limits(), 0).surface
        mesh = pv.PolyData(grid.points, faces=grid.faces, lines=grid.lines)
        mesh.point_data["Row"] = grid.rows
        lighting.attach_model_colors(mesh, grid)
        actor = pv.Actor(mapper=pv.DataSetMapper(dataset=mesh))
        lighting.apply_glossy_material(actor, mesh, None)
        split = pv.wrap(actor.mapper.GetInput())
        self.assertIsNotNone(split.GetPointData().GetNormals())
        np.testing.assert_array_equal(split.point_data["Row"], [0, 1, 0, 1, 2, 2, 1, 3])
        np.testing.assert_array_equal(split.point_data["ModelRGB"],
                                      [[1, 2, 3]] * 2 + [[40, 50, 60]] * 3 + rgb[[2, 1, 3]].tolist())

    def test_isolated_samples_survive_grid_mesh_preparation(self) -> None:
        """A valid point beside gaps must survive even when other cells form faces."""
        source = np.full((5, 6), np.nan)
        source[:2, :2] = ((1, 2), (3, 4))
        source[4, 5] = 99
        document = model.Document(Path("isolated.npy"), source)
        frame = model.prepare_frame(document, model.default_selection(document), model.Limits(), 0)
        grid = frame.surface
        assert grid is not None
        self.assertEqual(len(grid.points), 5)
        self.assertEqual(grid.faces.size, 5)
        np.testing.assert_array_equal(grid.points[-1], (5, 4, 99))
        np.testing.assert_array_equal(grid.points[:, 2], source[grid.rows, grid.columns])

    def test_discrete_clipping_retains_only_source_positions(self) -> None:
        """Clamped points stay at source XY coordinates with no edge interpolation."""
        source = np.arange(-6, 6, dtype=np.float64).reshape(3, 4)
        document = model.Document(Path("point-caps.npy"), source)
        frame = model.prepare_frame(document, model.default_selection(document),
                                    model.Limits(-2, 2, model.FilterMode.CLAMP), 0)
        grid = frame.surface
        assert grid is not None
        mesh = pv.PolyData(grid.points)
        mesh.point_data["Value"] = grid.points[:, 2]
        remaining, caps = surface.SurfaceView._partition_surface(mesh, frame)
        points = np.vstack([part.points for part in (remaining, *caps)])
        order = np.lexsort((points[:, 0], points[:, 1]))
        np.testing.assert_array_equal(points[order, :2], grid.points[:, :2])
        np.testing.assert_array_equal(points[order, 2], np.clip(source.ravel(), -2, 2))
        np.testing.assert_array_equal(frame.scalar, source)

    def test_caps_cover_exact_threshold_regions(self) -> None:
        """A ramp crossing both limits splits at the interpolated X positions."""
        source = np.array([[-4.0, 4.0], [-4.0, 4.0]])
        document = preserve_document(model.Document(Path("ramp.npy"), source), "unit-inputs/test_surface_clipping")
        frame = model.prepare_frame(document, model.default_selection(document),
                                    model.Limits(-2, 2, model.FilterMode.CLAMP), 0)
        mesh = pv.PolyData(frame.surface.points, frame.surface.faces)
        mesh.point_data["Value"] = mesh.points[:, 2]
        middle, caps = surface.SurfaceView._partition_surface(mesh, frame)
        self.assertEqual(len(caps), 2)
        np.testing.assert_allclose(middle.bounds[:2], [0.25, 0.75])
        for cap, expected_x, height in zip(caps, ((0, 0.25), (0.75, 1)), (-2, 2)):
            np.testing.assert_allclose(cap.bounds[:2], expected_x)
            np.testing.assert_array_equal(cap.points[:, 2], height)
            self.assertAlmostEqual(cap.area, 0.25)
        np.testing.assert_array_equal(frame.scalar, source)
        np.testing.assert_array_equal(mesh.points[:, 2], [-4, 4, -4, 4])

    def test_interpolated_vertices_cannot_overshoot(self) -> None:
        """VTK interpolation roundoff cannot leave normal vertices past a bound."""
        yy, xx = np.mgrid[:90, :140]
        source = 5 * np.sin(xx / 15) * np.cos(yy / 30)
        document = preserve_document(model.Document(Path("wave.npy"), source), "unit-inputs/test_surface_clipping")
        frame = model.prepare_frame(document, model.default_selection(document),
                                    model.Limits(-2, 2, model.FilterMode.CLAMP), 0)
        mesh = pv.PolyData(frame.surface.points, frame.surface.faces)
        mesh.point_data["Value"] = mesh.points[:, 2]
        middle, caps = surface.SurfaceView._partition_surface(mesh, frame)
        self.assertEqual(len(caps), 2)
        self.assertGreaterEqual(middle.points[:, 2].min(), -2)
        self.assertLessEqual(middle.points[:, 2].max(), 2)
        np.testing.assert_array_equal(middle.point_data["Value"], middle.points[:, 2])
        np.testing.assert_array_equal(frame.scalar, source)

    def test_clipping_interpolates_color_and_alpha(self) -> None:
        """Inserted threshold vertices carry interpolated colors and opacity."""
        source = np.array([[-4.0, 4.0], [-4.0, 4.0]])
        document = preserve_document(model.Document(Path("color-ramp.npy"), source), "unit-inputs/test_surface_clipping")
        frame = model.prepare_frame(document, model.default_selection(document),
                                    model.Limits(-2, 2, model.FilterMode.CLAMP), 0)
        mesh = pv.PolyData(frame.surface.points, frame.surface.faces)
        mesh.point_data["Value"] = np.asarray(mesh.points)[:, 2]
        mesh.point_data[surface.SOURCE_COLOR_FIELD] = np.array([[0, 0, 255, 0], [255, 0, 0, 255]] * 2, dtype=np.uint8)
        middle, caps = surface.SurfaceView._partition_surface(mesh, frame)
        for part in (middle, *caps):
            colors = np.asarray(part.point_data[surface.SOURCE_COLOR_FIELD])
            np.testing.assert_allclose(colors[:, 3], np.asarray(part.points)[:, 0] * 255, atol=1)
            self.assertEqual(colors.dtype, np.uint8)

    def test_point_cloud_clipping_keeps_colors(self) -> None:
        """Singleton image dimensions retain RGB(A) values on both clip outputs."""
        source = np.array([[-4.0, 0.0, 4.0]])
        document = preserve_document(model.Document(Path("color-points.npy"), source), "unit-inputs/test_surface_clipping")
        frame = model.prepare_frame(document, model.default_selection(document),
                                    model.Limits(-2, 2, model.FilterMode.CLAMP), 0)
        mesh = pv.PolyData(frame.surface.points)
        mesh.point_data["Value"] = source.ravel()
        colors = np.array([[10, 20, 30, 0], [40, 50, 60, 128], [70, 80, 90, 255]], dtype=np.uint8)
        mesh.point_data[surface.SOURCE_COLOR_FIELD] = colors
        middle, caps = surface.SurfaceView._partition_surface(mesh, frame)
        np.testing.assert_array_equal(middle.point_data[surface.SOURCE_COLOR_FIELD], colors[1:2])
        for part, index in zip(caps, (0, 2)):
            np.testing.assert_array_equal(part.point_data[surface.SOURCE_COLOR_FIELD], colors[index:index + 1])


if __name__ == "__main__":
    unittest.main()
