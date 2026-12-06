"""Verify overlay coordinates, source fidelity and archive expansion.

Requirements: viewer dependencies. Usage: unittest discovery; generated files
belong to the ignored automated fixture directory, not manual test-matrixes.
"""

from dataclasses import replace
import importlib
from pathlib import Path
import unittest

import numpy as np
from scipy.io import savemat

from fixture_store import fixture_directory
from test_data_model import model

workspace = importlib.import_module("personal_matrix_viewer.core.workspace")
loader = importlib.import_module("personal_matrix_viewer.formats.document_loader")


class WorkspaceTests(unittest.TestCase):
    """Check physical coordinates independently of GUI widgets and renderers."""

    def test_duplicate_names_continue_existing_series_and_reserve_batch_names(self) -> None:
        self.assertEqual(workspace.duplicate_names(["A", "B", "A"], []), ["A_dup", "B_dup", "A_dup_2"])
        self.assertEqual(workspace.duplicate_names(["A_dup", "A_dup_3", "A", "B"],
                         ["A", "A_dup", "A_dup_3", "B_dup"]), ["A_dup_4", "A_dup_5", "A_dup_6", "B_dup_2"])

    def test_duplicate_image_keeps_one_independent_pixel_buffer(self) -> None:
        rgba = np.arange(80, dtype=np.uint8).reshape(4, 5, 4)
        channels = tuple(model.ImageMember(key) for key in "RGBA")
        source = model.ImageSource(rgba, channels, model.ImageMetadata("PNG", "RGBA", "8-bit", False))
        base = model.Document(Path("image.png"), rgba, keys=source.keys, is_image=True, image_source=source)
        image = model.select_image_member(base, model.ImageMember.RGB_GRAY.value)
        # A cached channel's exact rounding must survive duplication.
        image.array[0, 0] = np.nextafter(image.array[0, 0], np.inf)
        red = model.select_image_member(image, "R")
        entry = workspace.MatrixEntry(1, image, model.default_selection(image), "red", image_key=image.key)
        members = (entry, replace(entry, uid=2, document=red, image_key="R"), replace(entry, uid=3, image_key="G"))
        copies = workspace.duplicate_matrix(members)
        pixels = copies[0].document.image_source.pixels
        self.assertTrue(all(item.document.image_source.pixels is pixels for item in copies))
        self.assertFalse(np.shares_memory(pixels, image.image_source.pixels))
        self.assertTrue(np.shares_memory(copies[1].document.array, pixels))
        for original, copy in zip(members, copies, strict=True):
            np.testing.assert_array_equal(copy.document.array, original.document.array)
            self.assertEqual(copy.image_key, original.image_key)

    def test_duplicate_model_owns_vertices_faces_and_edges(self) -> None:
        vertices = np.arange(12).reshape(4, 3)
        topology = model.MeshTopology((np.array([[0, 1, 2]]),), np.array([[2, 3]]))
        doc = model.Document(Path("model.ply"), vertices, is_xyz_source=True, topology=topology)
        entry = workspace.MatrixEntry(1, doc, model.default_selection(doc), "blue")
        duplicate, = workspace.duplicate_matrix((entry,))
        self.assertEqual(duplicate.opening_mode, model.OpeningMode.MODEL)
        for original, copy in ((vertices, duplicate.document.array),
                               (topology.edges, duplicate.document.topology.edges),
                               (topology.face_groups[0], duplicate.document.topology.face_groups[0])):
            np.testing.assert_array_equal(copy, original)
            self.assertFalse(np.shares_memory(copy, original))

    def test_overlay_layers_preserve_signal_samples_and_individual_jump_settings(self) -> None:
        overlays = importlib.import_module("personal_matrix_viewer.core.overlay_layers")
        styles = importlib.import_module("personal_matrix_viewer.core.render_style")
        first = model.Document(Path("a.npy"), np.array([1., 8., 2.]))
        second = model.Document(Path("b.npy"), np.array([3., 4.]))
        entries = []
        for uid, doc in enumerate((first, second), 1):
            selection = model.default_selection(doc)
            frame = model.prepare_frame(doc, selection, model.Limits(), max_edge=0)
            entries.append(workspace.MatrixEntry(uid, doc, selection, "blue", frame=frame))
        entries[1].align_x = workspace.Alignment.STRETCH
        entries[1].settings = {"jump_mode": styles.JumpMode.CUSTOM, "jump_threshold": 2.5}
        a, b = overlays.build_overlay_layers(entries, entries[0])
        self.assertIsNone(a.threshold)
        self.assertEqual(b.threshold, 2.5)
        self.assertEqual((b.x.forward(0), b.x.forward(1)), (0, 2))
        self.assertIs(b.frame, entries[1].frame)
        np.testing.assert_array_equal(b.frame.scalar, second.array)

    def test_alignment_uses_actual_ranges(self) -> None:
        """Translations retain spacing; stretching maps both range endpoints."""
        align = workspace.align_axis
        modes = workspace.Alignment
        for mode, expected in ((modes.ORIGINAL, (20, 60)), (modes.START, (5, 45)),
                               (modes.END, (-25, 15)), (modes.CENTER, (-10, 30)),
                               (modes.STRETCH, (5, 15))):
            with self.subTest(mode=mode):
                mapping = align((20, 60), (5, 15), mode)
                self.assertAlmostEqual(mapping.forward(20), expected[0])
                self.assertAlmostEqual(mapping.forward(60), expected[1])
                self.assertAlmostEqual(mapping.inverse(mapping.forward(31)), 31)

    def test_singleton_stretch_is_invertible(self) -> None:
        """One sample stays at the center rather than losing inverse coordinates."""
        mapping = workspace.align_axis((7, 7), (0, 10), workspace.Alignment.STRETCH)
        self.assertEqual(mapping.forward(7), 5)
        self.assertEqual(mapping.inverse(5), 7)
        mapping = workspace.align_axis((0, 10), (7, 7), workspace.Alignment.STRETCH)
        self.assertEqual(mapping.forward(5), 7)
        self.assertEqual(mapping.scale, 1)

    def test_indexed_and_xy_are_same_family(self) -> None:
        self.assertEqual(workspace.family(model.ViewMode.SIGNAL), workspace.family(model.ViewMode.XY))
        self.assertNotEqual(workspace.family(model.ViewMode.SIGNAL), workspace.family(model.ViewMode.MATRIX))
        self.assertNotEqual(workspace.family(model.ViewMode.MATRIX), workspace.family(model.ViewMode.POINTS))

    def test_opening_mode_uses_saved_selection_and_loaded_connectivity(self) -> None:
        """Independent instances of one source can have different interpretations."""
        samples = np.zeros((8, 3))
        topology = model.MeshTopology((), np.array([[0, 1]], dtype=np.int64))
        mesh = model.Document(Path("same.ply"), samples, is_xyz_source=True, topology=topology)
        points = replace(mesh, topology=None)
        matrix = model.default_selection(mesh, model.ViewMode.MATRIX)
        entries = [workspace.MatrixEntry(1, mesh, model.default_selection(mesh), "red"),
                   workspace.MatrixEntry(2, points, model.default_selection(points), "blue"),
                   workspace.MatrixEntry(3, mesh, matrix, "green")]
        self.assertEqual([entry.opening_mode for entry in entries],
                         [model.OpeningMode.MODEL, model.OpeningMode.CLOUD, model.OpeningMode.MATRIX])
        entries[0].selection = matrix
        self.assertEqual(entries[0].opening_mode, model.OpeningMode.MATRIX)
        self.assertEqual(entries[1].opening_mode, model.OpeningMode.CLOUD)

    def test_height_bounds_use_crop_and_bounds_without_color_padding(self) -> None:
        source = np.array([[np.nan, -50, 3, 100], [np.inf, -20, 8, 200]])
        document = model.Document(Path("matrix.npy"), source)
        selection = model.default_selection(document)
        frame = model.prepare_frame(document, selection, model.Limits(0, 10, model.FilterMode.CLAMP), 2,
                                    model.Crop(1, 2, 0, 1))
        self.assertEqual(workspace.height_bounds(frame, 3), (0, 24))
        hidden = model.prepare_frame(document, selection, model.Limits(0, 10), 2)
        self.assertEqual(workspace.height_bounds(hidden, 3), (9, 24))
        empty = model.prepare_frame(document, selection, model.Limits(500, 600), 2)
        self.assertEqual(workspace.height_bounds(empty, 3), (0, 0))
        constant = model.Document(Path("constant.npy"), np.full((4, 5), 7, dtype=np.int16))
        frame = model.prepare_frame(constant, model.default_selection(constant), model.Limits(), 2)
        self.assertNotEqual(frame.limits, (7, 7))
        self.assertEqual(workspace.height_bounds(frame, 2), (14, 14))

    def test_z_alignment_follows_height_without_changing_slice_data(self) -> None:
        document = model.Document(Path("matrix.npy"), np.arange(20.).reshape(4, 5))
        frame = model.prepare_frame(document, model.default_selection(document), model.Limits(), 2)
        layer = workspace.RenderLayer(1, "matrix", frame, "red", 0.5, height=3)
        mapping = workspace.align_axis(workspace.height_bounds(frame, 3), (10, 20), workspace.Alignment.STRETCH)
        aligned = replace(layer, z=mapping)
        self.assertAlmostEqual(aligned.z_mapping.forward(0), 10)
        self.assertAlmostEqual(aligned.z_mapping.forward(19), 20)
        self.assertNotEqual(layer.signature, aligned.signature)
        original, moved = workspace.profile_series(layer, True, 2), workspace.profile_series(aligned, True, 2)
        self.assertEqual(original.key, moved.key)
        np.testing.assert_array_equal(moved.shown, document.array[2])
        np.testing.assert_array_equal(moved.values, original.values)

    def test_point_height_bounds_ignore_invalid_coordinates(self) -> None:
        document = model.Document(Path("points.npy"), np.array([[1., 2, -100], [np.nan, 2, 500],
                                                               [3, 4, 100], [5, 6, 50]]))
        frame = model.prepare_frame(document, model.default_selection(document, model.ViewMode.POINTS),
                                    model.Limits(-20, 30, model.FilterMode.CLAMP), 2)
        self.assertEqual(workspace.height_bounds(frame, 2), (-40, 60))

    def test_overlay_auto_height_includes_unbounded_nonreference(self) -> None:
        entries = []
        for uid, (low, high) in enumerate(((-5000, 5000), (-13_000_000, 13_000_000)), 1):
            document = model.Document(Path(f"channel-{uid}.npy"), np.linspace(low, high, 20).reshape(4, 5))
            selection = model.default_selection(document)
            frame = model.prepare_frame(document, selection, model.Limits(), 2)
            entries.append(workspace.MatrixEntry(uid, document, selection, "red", frame=frame))
        scale = workspace.overlay_auto_height(entries, entries[0])
        self.assertAlmostEqual(scale * 26_000_000, 1.5)
        self.assertEqual(scale, workspace.overlay_auto_height(entries, entries[1]))
        entries[1].align_z = workspace.Alignment.STRETCH
        self.assertAlmostEqual(workspace.overlay_auto_height(entries, entries[0]) * 10_000, 1.5)
        entries[1].settings["auto_height"] = False
        self.assertAlmostEqual(workspace.overlay_auto_height(entries, entries[0]) * 10_000, 1.5)

    def test_aligned_slice_keeps_source_values_and_indices(self) -> None:
        source = np.arange(20.).reshape(4, 5)
        document = model.Document(Path("matrix.npy"), source)
        frame = model.prepare_frame(document, model.default_selection(document), model.Limits(), 2, model.Crop(1, 4, 1, 3))
        layer = workspace.RenderLayer(1, "matrix.npy", frame, "#ff0000", 0.5,
                                      workspace.AxisMap(2, 10), workspace.AxisMap(3, 20))
        row = workspace.profile_series(layer, True, 25.8)
        self.assertIsNotNone(row)
        self.assertEqual(row.index, 2)
        np.testing.assert_array_equal(row.values, source[2, 1:5])
        np.testing.assert_array_equal(row.source_x, [1, 2, 3, 4])
        np.testing.assert_array_equal(row.mapping.array(row.source_x), [12, 14, 16, 18])
        column = workspace.profile_series(layer, False, 16)
        self.assertEqual(column.index, 3)
        np.testing.assert_array_equal(column.values, source[1:4, 3])
        self.assertIsNone(workspace.profile_series(layer, True, -100))
        self.assertTrue(np.shares_memory(row.values, source))

    def test_xy_coordinates_and_cache_ignore_alignment(self) -> None:
        source = np.array([[30., 9], [10, 1], [20, 4], [20, 5]])
        document = model.Document(Path("xy.csv"), source)
        frame = model.prepare_frame(document, model.default_selection(document, model.ViewMode.XY), model.Limits(), 0)
        self.assertEqual(workspace.coordinate_bounds(frame), ((10, 30), (0, 0)))
        layer = workspace.RenderLayer(1, "xy.csv", frame, "#ff0000", 0.5)
        original = workspace.profile_series(layer)
        moved = workspace.profile_series(replace(layer, x=workspace.AxisMap(3, -10), color="#00ff00"))
        self.assertEqual(original.key, moved.key)
        np.testing.assert_array_equal(moved.source_x, source[:, 0])
        np.testing.assert_array_equal(moved.values, source[:, 1])

    def test_npz_and_mat_expand_with_errors(self) -> None:
        folder = fixture_directory("unit-files/workspace")
        archive = folder / "bundle.npz"
        np.savez(archive, unsupported=np.zeros((2, 3, 4)), signal=np.arange(8), matrix=np.eye(4))
        loaded = loader.load_file(archive)
        self.assertEqual([doc.key for doc in loaded.documents], ["signal", "matrix"])
        self.assertEqual(len(loaded.errors), 1)
        self.assertIn("unsupported", loaded.errors[0])
        with self.assertRaisesRegex(ValueError, "unsupported"):
            loader.load_file(archive, "unsupported")
        selected = loader.load_file(archive, "matrix")
        self.assertEqual(selected.documents[0].key, "matrix")
        mat = folder / "bundle.mat"
        savemat(mat, {"curve": np.arange(5), "surface": np.eye(3)})
        loaded = loader.load_file(mat)
        self.assertEqual({doc.key for doc in loaded.documents}, {"curve", "surface"})


if __name__ == "__main__":
    unittest.main()
