"""Rendering preferences independent of a Qt application or native render window."""

from dataclasses import replace
from importlib import import_module
from pathlib import Path
import unittest

import numpy as np

from test_data_model import PACKAGE  # Register the private package.

profiles = import_module("personal_matrix_viewer.core.surface_profiles")
styles = import_module("personal_matrix_viewer.core.render_style")
state = import_module("personal_matrix_viewer.core.surface_state")
model = import_module("personal_matrix_viewer.core.data_model")
Mode = profiles.ViewMode


class SurfaceProfileTests(unittest.TestCase):
    def test_reinterpretation_and_independent_copy(self) -> None:
        session = state.SurfaceState()
        document = model.Document(Path("table.csv"), np.arange(30).reshape(10, 3))
        entry = state.MatrixEntry(1, document, model.default_selection(document), "blue")
        entry.selection = replace(entry.selection, mode=Mode.MATRIX)
        matrix = session.bind(entry, [entry], overlay=False)
        self.assertEqual(matrix.background, "#ffffff")
        session.edit(lambda p: replace(p, light_source=styles.LightSource.HEADLIGHT))
        entry.selection = replace(entry.selection, mode=Mode.POINTS)
        cloud = session.bind(entry, [entry], overlay=False)
        self.assertEqual(cloud.light_source, styles.LightSource.POINT)
        self.assertEqual(cloud.background, "#333366")
        duplicate = replace(entry, uid=2)
        session.edit(lambda p: replace(p, light_source=styles.LightSource.CAMERA_POINT))
        self.assertEqual(duplicate.surface_profile, cloud)
        entry.selection = replace(entry.selection, mode=Mode.MATRIX)
        self.assertEqual(session.bind(entry, [entry], overlay=False).light_source, styles.LightSource.HEADLIGHT)
        self.assertEqual(session.bind(duplicate, [duplicate], overlay=False).light_source, styles.LightSource.CAMERA_POINT)
        self.assertEqual(session.defaults[Mode.POINTS].light_source, styles.LightSource.CAMERA_POINT)

    def test_defaults_and_legacy_background(self) -> None:
        defaults = profiles.load_profiles({"surface_background": "#C0C0C0"})
        self.assertEqual(defaults[Mode.MATRIX].background, "#ffffff")
        self.assertEqual(defaults[Mode.MATRIX].coloring, styles.SurfaceColoring.SCALAR)
        self.assertEqual(defaults[Mode.POINTS].background, "#333366")
        self.assertEqual(defaults[Mode.POINTS].coloring, styles.SurfaceColoring.GLOSSY)
        self.assertIsNone(defaults[Mode.POINTS].material_color)
        migrated = profiles.load_profiles({"surface_background": "#123ABC",
                                           "surface_points": {"background": "#333366"}})
        self.assertEqual(migrated[Mode.MATRIX].background, "#123abc")
        self.assertEqual(migrated[Mode.POINTS].background, "#333366")

    def test_bad_fields_and_unsupported_modes(self) -> None:
        saved = {"surface_matrix": {"background": "red", "coloring": "ORIGINAL", "parallel": "False",
                                    "light_offset": [0, 0, 0], "light_source": 17},
                 "surface_points": {"material_color": "#ab3401", "point_size": float("nan"),
                                    "light_offset": [0, 1, float("inf")], "coloring": "ORIGINAL",
                                    "material_properties": {"ambient": .3, "shininess": 0, "diffuse": True}}}
        loaded = profiles.load_profiles(saved)
        self.assertEqual(loaded[Mode.MATRIX], profiles.SURFACE_DEFAULTS[Mode.MATRIX])
        cloud = loaded[Mode.POINTS]
        self.assertEqual(cloud.material_properties, styles.MaterialProperties())
        self.assertEqual(cloud.point_size, styles.DEFAULT_POINT_SIZE)
        self.assertEqual(cloud.light_offset, profiles.DEFAULT_LIGHT_OFFSET)
        self.assertIsNone(cloud.material_color)
        self.assertEqual(cloud.effective_coloring(colored=False, overlay=False), styles.SurfaceColoring.GLOSSY)
        self.assertEqual(cloud.effective_coloring(colored=True, overlay=False), styles.SurfaceColoring.ORIGINAL)

    def test_independent_light_levels_and_legacy_migration(self) -> None:
        for gain in (0., .7, 1., 2.):
            cloud = profiles.load_profiles({"surface_points": {"light_intensity": gain}})[Mode.POINTS]
            self.assertEqual(cloud.light_levels, styles.LightLevels(gain, gain, gain, 1.))
            self.assertNotIn("light_intensity", cloud.to_settings())
        saved = {"light_levels": {"diffuse": 2.1, "ambient": False, "fill": .3, "specular": 3.8}}
        self.assertEqual(profiles.SurfaceProfile().restored(saved).light_levels,
                         styles.LightLevels(fill=.3, specular=3.8))

    def test_full_round_trip(self) -> None:
        profile = replace(profiles.SURFACE_DEFAULTS[Mode.MATRIX], background="#ddccaa",
                          coloring=styles.SurfaceColoring.SCALAR_GLOSSY, material_color="#00bb44",
                          material_properties=styles.MaterialProperties(.16, .9, .3, 80, .9),
                          light_source=styles.LightSource.CAMERA_POINT, light_offset=(.3, -.8, .4),
                          light_levels=styles.LightLevels(1.25, 3., .4, .8),
                          lines_unlit=False, lines_glossy=True, face_edges=styles.FaceEdges.INVERTED,
                          parallel=True, style=styles.SurfaceStyle.POINTS, point_size=4.5)
        settings = profile.to_settings()
        self.assertFalse({"material_color", "material_properties"}.intersection(settings))
        self.assertEqual(profiles.load_profiles({"surface_matrix": settings})[Mode.MATRIX],
                         replace(profile, material_color=None, material_properties=styles.MaterialProperties()))
