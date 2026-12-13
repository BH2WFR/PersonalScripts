"""Check outlier classification against independent source-space neighborhoods."""

from dataclasses import replace
import importlib
from pathlib import Path
import unittest

import numpy as np

from test_data_model import model

cloud = importlib.import_module("personal_matrix_viewer.processing.cloud_outliers")


class CloudOutlierTests(unittest.TestCase):
    def test_full_cloud_statistical_matches_exact_neighbors(self):
        points = np.random.default_rng(19).normal(size=(50, 3)).astype(np.float32)
        points[-1] += 50
        colors = np.arange(points.size, dtype=np.uint8).reshape(points.shape)
        doc = model.Document(Path("cloud.npy"), points, vertex_colors=colors)
        selection = model.default_selection(doc, model.ViewMode.POINTS)
        options = cloud.OutlierOptions(neighbors=5, deviation=1.5)
        distances = np.linalg.norm(points[:, None].astype(np.float64) - points[None], axis=2)
        mean = np.sort(distances, axis=1)[:, 1:6].mean(axis=1)
        keep = mean <= mean.mean() + 1.5 * mean.std()
        preview = cloud.filter_cloud(doc, selection, model.Crop(0, 4), model.Limits(0, 1), "original", options)
        self.assertEqual(preview.rejected, int((~keep).sum()))
        self.assertFalse(keep[-1])
        output = preview.result.document.array
        np.testing.assert_array_equal(output, points[keep])
        np.testing.assert_array_equal(preview.result.document.vertex_colors, colors[keep])
        self.assertFalse(np.shares_memory(output, points))
        self.assertEqual(output.dtype, points.dtype)
        self.assertEqual(preview.result.selection.mode, model.ViewMode.POINTS)

    def test_radius_duplicates_boundary_crop_permutation_and_nonfinite(self):
        points = np.array([[0, 7, 2], [0, 7, 2], [1, 7, 2], [4, 7, 2], [0, 7, 9],
                           [0, 8, 2], [0, 7, np.inf], [0, 7, 2]])
        doc = model.Document(Path("cloud.txt"), points[:, [1, 2, 0]].T)
        sel = replace(model.default_selection(doc, model.ViewMode.POINTS), coordinate_order=(2, 0, 1))
        crop = model.Crop(0, 6, point_x=(0, 5), point_y=(7, 7))
        limits = model.Limits(None, 2, model.FilterMode.CLAMP)
        options = cloud.OutlierOptions(cloud.OutlierMethod.RADIUS, neighbors=2, radius=1, cropped=True)
        preview = cloud.filter_cloud(doc, sel, crop, limits, "original", options)
        self.assertEqual((preview.kept, preview.rejected, preview.invalid), (3, 1, 1))
        np.testing.assert_array_equal(preview.result.document.array, points[:3])
        np.testing.assert_array_equal(preview.rejected_points, points[3:4])
        rejected = cloud.filter_cloud(doc, sel, crop, limits, "original", replace(options, neighbors=3))
        self.assertIsNone(rejected.result)
        self.assertEqual(rejected.rejected, 4)
        mesh = replace(doc, topology=model.MeshTopology((), np.array([[0, 1]])))
        with self.assertRaisesRegex(ValueError, "without edges"):
            cloud.filter_cloud(mesh, sel, crop, limits, "mesh", options)
