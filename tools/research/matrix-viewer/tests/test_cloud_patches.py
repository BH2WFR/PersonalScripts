"""Check local connectivity and preservation of the original scan."""

from importlib import import_module
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

from test_data_model import model

patches = import_module("personal_matrix_viewer.core.cloud_patches")


class CloudPatchTests(unittest.TestCase):
    @staticmethod
    def _grid() -> np.ndarray:
        y, x = np.mgrid[:20, :20]
        return np.column_stack((x.ravel(), y.ravel(), np.zeros(x.size)))

    def test_rotated_scan_with_hole_step_and_isolated_point(self) -> None:
        xyz = self._grid()
        xyz = xyz[np.max(abs(xyz[:, :2] - [5, 10]), axis=1) > 1]
        xyz[xyz[:, 0] >= 12, 2] = 4
        xyz = np.vstack((xyz, [5, 10, 9], [40, 40, 0]))
        colors = np.arange(xyz.size, dtype=np.uint8).reshape(-1, 3)
        doc = model.Document(Path("test.ply"), xyz[:, [2, 0, 1]], vertex_colors=colors)
        frame = model.prepare_frame(doc, model.default_selection(doc, model.ViewMode.POINTS),
                                    model.Limits(), 0, max_points=10)
        surface = patches.patch_surface(frame)
        np.testing.assert_array_equal(surface.colors, colors)
        np.testing.assert_array_equal(surface.points, doc.array)
        np.testing.assert_array_equal(surface.rows, np.arange(len(xyz)))
        self.assertEqual(len(frame.surface.points), 10)
        self.assertEqual(frame.surface.faces.size, 0)
        triangles = surface.faces.reshape(-1, 4)[:, 1:]
        self.assertGreater(len(triangles), 600)
        vertices = xyz[triangles]
        self.assertFalse(np.ptp(vertices[:, :, 2], axis=1).any())
        self.assertLessEqual(np.ptp(vertices[:, :, :2], axis=1).max(), 1)
        isolated = surface.verts.reshape(-1, 2)[:, 1]
        np.testing.assert_array_equal(isolated, np.setdiff1d(np.arange(len(xyz)), triangles))
        self.assertTrue({len(xyz) - 2, len(xyz) - 1}.issubset(isolated))

    def test_clamped_and_invalid_samples_cannot_form_faces(self) -> None:
        xyz = self._grid()
        xyz[84, 2] = 0.1
        xyz[90, 2] = np.nan
        doc = model.Document(Path("test.npy"), xyz)
        selection = model.default_selection(doc, model.ViewMode.POINTS)
        for mode in (model.FilterMode.CLAMP, model.FilterMode.HIDE):
            frame = model.prepare_frame(doc, selection, model.Limits(None, 0, mode), 0)
            surface = patches.patch_surface(frame)
            ids = surface.rows[surface.faces.reshape(-1, 4)[:, 1:]]
            self.assertNotIn(84, ids)
            self.assertNotIn(90, surface.rows)
            self.assertEqual(84 in surface.rows[surface.verts[1::2]], mode == model.FilterMode.CLAMP)
            self.assertLessEqual(np.ptp(xyz[ids], axis=1).max(), 1)

    def test_curved_flanks_and_projection(self) -> None:
        # Uniform projected spacing with steep flanks at either end.
        y, x = np.mgrid[:30, -18:19]
        xyz = np.column_stack((x.ravel(), y.ravel(), (x.ravel() ** 2) / 14.))
        doc = model.Document(Path("scan.npy"), xyz)
        frame = model.prepare_frame(doc, model.default_selection(doc, model.ViewMode.POINTS), model.Limits(), 0)
        with self.assertRaisesRegex(ValueError, "Crop"):
            model.sample_cloud(frame, None, max_count=100)
        surface = patches.patch_surface(frame, patches.PatchSettings(projection=patches.PatchPlane.XY))
        faces = surface.faces.reshape(-1, 4)[:, 1:]
        self.assertTrue(np.any(xyz[faces, 0] == 17))
        self.assertLessEqual(np.ptp(xyz[faces, :2], axis=1).max(), 1)
        self.assertGreater(len(faces), 1900)

    def test_collinear_cloud_stays_points(self) -> None:
        xyz = np.repeat(np.arange(30.)[:, None], 3, axis=1)
        doc = model.Document(Path("line.npy"), xyz)
        frame = model.prepare_frame(doc, model.default_selection(doc, model.ViewMode.POINTS), model.Limits(), 0)
        surface = patches.patch_surface(frame)
        self.assertFalse(surface.faces.size)
        np.testing.assert_array_equal(surface.verts[1::2], np.arange(len(xyz)))

    def test_patch_progress_advances_with_each_batch(self) -> None:
        doc = model.Document(Path("scan.npy"), self._grid())
        frame = model.prepare_frame(doc, model.default_selection(doc, model.ViewMode.POINTS), model.Limits(), 0)
        steps: list[float] = []
        with patch.object(patches, "_BATCH", 128):
            patches.patch_surface(frame, progress=lambda stage, fraction: steps.append(stage + fraction))
        self.assertEqual(steps, sorted(steps))
        self.assertEqual(steps[-1], patches.PatchStage.DISPLAY)
        self.assertTrue(any(0 < step < 1 for step in steps))
        self.assertTrue(any(3 < step < 4 for step in steps))
