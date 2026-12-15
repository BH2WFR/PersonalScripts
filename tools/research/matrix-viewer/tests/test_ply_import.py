"""PLY point-cloud geometry, precision and malformed input regressions."""

from dataclasses import replace
from importlib import import_module
from pathlib import Path
import struct
import unittest

import numpy as np
from fixture_store import fixture_directory
from test_data_model import model

catalog = import_module("personal_matrix_viewer.formats.import_catalog")
loader = import_module("personal_matrix_viewer.formats.document_loader")
exports = import_module("personal_matrix_viewer.formats.exporting")
patches = import_module("personal_matrix_viewer.core.cloud_patches")


class PlyImportTests(unittest.TestCase):
    def fixture(self, encoding: str, header: str, data: bytes) -> Path:
        path = fixture_directory("unit-files/ply") / f"{self._testMethodName}-{encoding}.PLY"
        path.write_bytes(f"ply\nformat {encoding} 1.0\n{header}\nend_header\n".encode() + data)
        return path

    def test_xyz_attributes_and_empty_faces(self) -> None:
        header = ("element vertex 2\nproperty uchar red\nproperty double z\nproperty float y\n"
                  "property double x\nproperty list uchar int neighbors\nelement face 0\n"
                  "property list uchar int vertex_indices")
        precise = 1.000000000001
        for encoding, order in (("ascii", ""), ("binary_little_endian", "<"), ("binary_big_endian", ">")):
            data = (f"255 3 2 {precise} 1 1\n0 6 5 4 0\n".encode() if not order else
                    struct.pack(order + "BdfdBiBdfdB", 255, 3, 2, precise, 1, 1, 0, 6, 5, 4, 0))
            with self.subTest(encoding=encoding):
                doc = loader.load_document(self.fixture(encoding, header, data))
                self.assertEqual(model.default_selection(doc).mode, model.ViewMode.POINTS)
                surface = model.prepare_frame(doc, model.default_selection(doc), model.Limits(), 32).surface
                assert surface is not None
                self.assertTrue(surface.glossy_eligible)
                np.testing.assert_array_equal(doc.array, [[precise, 2, 3], [4, 5, 6]])

    def test_patch_export_preserves_cropped_vertex_order_and_isolated_points(self) -> None:
        y, x = np.mgrid[:16, :16]
        xyz = np.column_stack((x.ravel(), y.ravel(), np.zeros(x.size))).astype(np.float32)
        xyz[54, 2] = np.nan
        xyz[55, 2] = 7
        xyz = np.vstack((xyz, np.array([[9, 50, 1]], dtype=np.float32)))
        rgb = np.arange(xyz.size, dtype=np.uint8).reshape(-1, 3)
        doc = model.Document(Path("patch.ply"), xyz, vertex_colors=rgb)
        selection = model.default_selection(doc, model.ViewMode.POINTS)
        crop = model.Crop(x_start=5, point_x=(3, 12))
        settings = patches.PatchSettings()
        opts = exports.ExportOptions(target=exports.ExportTarget.PATCHES, crop_xy=False, bound_values=False)
        for mode in (model.FilterMode.CLAMP, model.FilterMode.HIDE):
            frame = model.prepare_frame(doc, selection, model.Limits(None, 2, mode), 0, crop, max_points=4)
            with self.assertRaisesRegex(ValueError, "Build surface patches"):
                exports.prepare_export(doc, selection, frame, opts)
            surface = patches.patch_surface(frame)
            frame.patch_cache[settings] = surface
            snapshot = exports.prepare_export(doc, selection, frame, opts)
            self.assertIsNone(exports.prepare_export(doc, selection, frame, exports.ExportOptions(
                layout=exports.ExportLayout.XYZ_COLUMNS)).topology)
            self.assertGreater(len(surface.points), len(frame.surface.points))
            expected = xyz[surface.rows].copy()
            expected[:, 2] = np.minimum(expected[:, 2], 2)
            self.assertEqual(snapshot.values.dtype, xyz.dtype)
            for colored in (True, False):
                precision = exports.PlyPrecision.AUTO if colored else exports.PlyPrecision.FLOAT64
                payload = snapshot.serialize(exports.ExportFormat.PLY, include_colors=colored, ply_precision=precision)
                header = payload.split(b"end_header\n", 1)[0]
                self.assertNotIn(b"comment", header)
                self.assertNotIn(b"element edge", header)
                path = fixture_directory("unit-files/ply") / "patch-roundtrip.ply"
                path.write_bytes(payload)
                saved = loader.load_document(path, ply_vertices_only=False)
                self.assertEqual(saved.array.dtype, np.float32 if colored else np.float64)
                np.testing.assert_array_equal(saved.array, expected)
                if colored:
                    np.testing.assert_array_equal(saved.vertex_colors, rgb[surface.rows])
                else:
                    self.assertIsNone(saved.vertex_colors)
                interpretation = model.default_selection(saved)
                self.assertEqual(interpretation.opening_mode(saved), model.OpeningMode.MODEL)
                result = model.prepare_frame(saved, interpretation, model.Limits(), 0).surface
                self.assertTrue(result.faces.size and result.verts.size)
                np.testing.assert_array_equal(result.faces, surface.faces)
                np.testing.assert_array_equal(result.verts, surface.verts)

    def test_binary_scalar_vertices_and_camera_metadata(self) -> None:
        header = ("element camera 1\nproperty float focal\nelement vertex 1\nproperty short y\n"
                  "property double x\nproperty uint z\nproperty float nx")
        for encoding, order in (("binary_little_endian", "<"), ("binary_big_endian", ">")):
            data = struct.pack(order + "fhdIf", 1.5, -17, 1.000000000001, 4000000000, .25)
            doc = loader.load_document(self.fixture(encoding, header, data))
            np.testing.assert_array_equal(doc.array, [[1.000000000001, -17, 4000000000]])

    def test_mixed_geometry_requires_an_explicit_vertex_choice(self) -> None:
        header = ("element edge 1\nproperty int vertex1\nproperty int vertex2\n"
                  "element vertex 3\nproperty double x\nproperty float y\nproperty float z\n"
                  "element face 1\nproperty list uchar int vertex_indices")
        for encoding, order in (("ascii", ""), ("binary_little_endian", "<"), ("binary_big_endian", ">")):
            data = (b"0 2\n1 2 3\n4 5 6\n7 8 9\n3 0 1 2\n" if not order else
                    struct.pack(order + "iidffdffdffBiii", 0, 2, 1, 2, 3, 4, 5, 6, 7, 8, 9, 3, 0, 1, 2))
            path = self.fixture(encoding, header, data)
            info = catalog.inspect_source(path).ply_geometry
            assert info is not None
            self.assertEqual((info.points, info.edges, info.faces), (3, 1, 1))
            with self.assertRaisesRegex(ValueError, "Open points only"):
                loader.load_document(path)
            np.testing.assert_array_equal(loader.load_document(path, ply_vertices_only=True).array,
                                          [[1, 2, 3], [4, 5, 6], [7, 8, 9]])
            topology = loader.load_document(path, ply_vertices_only=False).topology
            assert topology is not None
            np.testing.assert_array_equal(topology.face_groups[0], [[0, 1, 2]])
            np.testing.assert_array_equal(topology.edges, [[0, 2]])
            faces, lines, verts = topology.render_cells(3, np.array([0, 2], dtype=np.int64))
            np.testing.assert_array_equal(lines, [2, 0, 1])
            self.assertEqual((faces.size, verts.size), (0, 0))

    def test_crop_depends_on_loaded_faces_or_edges(self) -> None:
        vertices = "element vertex 3\nproperty float x\nproperty float y\nproperty float z"
        records = b"0 0 1\n1 1 2\n2 2 3\n"
        crop = model.Crop(x_start=1, point_x=(1.5, None))
        limits = model.Limits(0, 2, model.FilterMode.CLAMP)
        for element, connections in (("element face 1\nproperty list uchar int vertex_indices", b"3 0 1 2\n"),
                                     ("element edge 1\nproperty int vertex1\nproperty int vertex2", b"0 1\n")):
            path = self.fixture("ascii", f"{vertices}\n{element}", records + connections)
            for points_only in (True, False):
                with self.subTest(element=element, points_only=points_only):
                    doc = loader.load_document(path, ply_vertices_only=points_only)
                    self.assertEqual(doc.supports_crop, points_only)
                    frame = model.prepare_frame(doc, model.default_selection(doc), limits, 32, crop)
                    assert frame.surface is not None
                    self.assertTrue(frame.surface.glossy_eligible)
                    np.testing.assert_array_equal(frame.display_scalar, [2] if points_only else [1, 2, 3])
                    self.assertEqual(frame.value_limits, limits if points_only else model.Limits())

    def colored_mesh(self) -> Path:
        rgb = "property uchar red\nproperty uchar green\nproperty uchar blue"
        header = ("element vertex 5\nproperty float x\nproperty float y\nproperty float z\n"
                  f"{rgb}\nelement edge 1\nproperty int vertex1\nproperty int vertex2\n{rgb}\n"
                  f"element face 3\nproperty list uchar int vertex_indices\n{rgb}")
        data = (b"0 0 0 1 2 3\n1 0 0 4 5 6\n1 1 0 7 8 9\n0 1 0 10 11 12\n2 0 1 13 14 15\n"
                b"0 2 21 22 23\n3 0 1 2 255 0 0\n4 0 1 2 3 0 255 0\n3 1 2 4 0 0 255\n")
        return self.fixture("ascii", header, data)

    def test_colors_follow_face_groups_edges_and_cropped_vertices(self) -> None:
        path = self.colored_mesh()
        doc = loader.load_document(path, ply_vertices_only=False)
        assert doc.topology is not None
        np.testing.assert_array_equal(doc.topology.face_colors, [[255, 0, 0], [0, 0, 255], [0, 255, 0]])
        np.testing.assert_array_equal(doc.topology.edge_colors, [[21, 22, 23]])
        _, _, _, faces, edges = doc.topology.render_geometry(5, np.array([1, 2, 4]))
        np.testing.assert_array_equal(faces, [[0, 0, 255]])
        self.assertEqual(len(edges), 0)
        cloud = loader.load_document(path, ply_vertices_only=True)
        frame = model.prepare_frame(cloud, model.default_selection(cloud), model.Limits(), 0,
                                    model.Crop(x_start=1, point_x=(1, None)), max_points=2)
        assert frame.surface is not None
        np.testing.assert_array_equal(frame.surface.colors, [[4, 5, 6], [13, 14, 15]])
        options = exports.ExportOptions(layout=exports.ExportLayout.XYZ_COLUMNS)
        snapshot = exports.prepare_export(cloud, model.default_selection(cloud), frame, options)
        output = path.with_suffix(".cloud.ply")
        output.write_bytes(snapshot.serialize(exports.ExportFormat.PLY))
        saved = loader.load_document(output)
        np.testing.assert_array_equal(saved.array, cloud.array[[1, 2, 4]])
        np.testing.assert_array_equal(saved.vertex_colors, [[4, 5, 6], [7, 8, 9], [13, 14, 15]])

    def test_normalized_rgb_and_byte_alpha_use_independent_scales(self) -> None:
        header = ("element vertex 2\nproperty float x\nproperty float y\nproperty float z\n"
                  "property float red\nproperty float green\nproperty float blue\nproperty uchar alpha")
        path = self.fixture("ascii", header, b"0 0 0 1 0.5 0 255\n1 1 1 0 0 1 0\n")
        np.testing.assert_array_equal(loader.load_document(path).vertex_colors, [[255, 128, 0, 255], [0, 0, 255, 0]])

    def test_export_complete_mesh_with_and_without_colors(self) -> None:
        path = self.colored_mesh()
        source = loader.load_document(path, ply_vertices_only=False)
        mesh = source.topology
        assert mesh is not None
        selection = model.default_selection(source)
        options = exports.ExportOptions(layout=exports.ExportLayout.XYZ_COLUMNS)
        output = path.with_suffix(".saved.ply")
        for doc, include in ((source, True), (source, False), (source.without_model_colors(), True)):
            frame = model.prepare_frame(doc, selection, model.Limits(), 0)
            snapshot = exports.prepare_export(doc, selection, frame, options)
            data = snapshot.serialize(exports.ExportFormat.PLY, include_colors=include)
            output.write_bytes(data)
            saved = loader.load_document(output, ply_vertices_only=False)
            colored = include and doc is source
            self.assertEqual(b"property uchar red" in data.split(b"end_header")[0], colored)
            self.assertEqual(saved.has_model_colors, colored)
            np.testing.assert_array_equal(saved.array, source.array)
            assert saved.topology is not None
            np.testing.assert_array_equal(saved.topology.edges, mesh.edges)
            for actual, expected in zip(saved.topology.face_groups, mesh.face_groups, strict=True):
                np.testing.assert_array_equal(actual, expected)
            if colored:
                np.testing.assert_array_equal(saved.vertex_colors, source.vertex_colors)
                np.testing.assert_array_equal(saved.topology.edge_colors, mesh.edge_colors)
                np.testing.assert_array_equal(saved.topology.face_colors, mesh.face_colors)
        self.assertTrue(source.has_model_colors)

    def test_filtered_step_retains_complete_cells_and_color_validity(self) -> None:
        path = self.colored_mesh()
        doc = loader.load_document(path, ply_vertices_only=False)
        assert doc.topology is not None
        rgba = np.array([[1, 2, 3, 255], [0, 0, 0, 0], [4, 5, 6, 255]], dtype=np.uint8)
        mesh = replace(doc.topology, face_colors=rgba, edges=np.array([[0, 2], [1, 4]]),
                       edge_colors=rgba[[0, 2]])
        doc = replace(doc, path=path.with_suffix(".step"), topology=mesh)
        selection = model.default_selection(doc)
        frame = model.prepare_frame(doc, selection, model.Limits(), 0, model.Crop(point_x=(1, None)))
        options = exports.ExportOptions(layout=exports.ExportLayout.XYZ_COLUMNS)
        snapshot = exports.prepare_export(doc, selection, frame, options)
        output = path.with_suffix(".filtered.ply")
        output.write_bytes(snapshot.serialize(exports.ExportFormat.PLY))
        saved = loader.load_document(output, ply_vertices_only=False)
        np.testing.assert_array_equal(saved.array, doc.array[[1, 2, 4]])
        assert saved.topology is not None
        np.testing.assert_array_equal(saved.topology.edges, [[0, 2]])
        np.testing.assert_array_equal(saved.topology.edge_colors, rgba[[2]])
        np.testing.assert_array_equal(saved.topology.face_groups[0], [[0, 1, 2]])
        np.testing.assert_array_equal(saved.topology.face_colors, rgba[[1]])
        original = exports.prepare_export(doc, selection, frame, replace(options, target=exports.ExportTarget.ORIGINAL))
        np.testing.assert_array_equal(original.values, doc.array)
        self.assertIs(original.topology, mesh)
        hidden = model.prepare_frame(doc, selection, model.Limits(None, 0, model.FilterMode.HIDE), 0,
                                     model.Crop(point_x=(1, None)))
        result = exports.prepare_export(doc, selection, hidden, options)
        output.write_bytes(result.serialize(exports.ExportFormat.PLY))
        saved = loader.load_document(output)
        self.assertIsNone(saved.topology)
        np.testing.assert_array_equal(saved.vertex_colors, [[4, 5, 6], [7, 8, 9]])

    def test_invalid_connectivity_can_still_open_as_points(self) -> None:
        header = ("element vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
                  "element face 1\nproperty list uchar int vertex_index")
        for record in (b"3 0 1 3\n", b"3 -1 0 1\n", b"2 0 1\n"):
            path = self.fixture("ascii", header, b"0 0 0\n1 0 0\n0 1 0\n" + record)
            with self.subTest(record=record), self.assertRaises(ValueError):
                loader.load_document(path, ply_vertices_only=False)
            self.assertEqual(loader.load_document(path, ply_vertices_only=True).array.shape, (3, 3))

    def test_export_binary_ply_roundtrip(self) -> None:
        export = import_module("personal_matrix_viewer.formats.exporting")
        for dtype in (">f8", "f2", ">u4", "i8"):
            xyz = np.arange(15).reshape(5, 3).astype(dtype)
            path = fixture_directory("unit-files/ply") / "roundtrip.ply"
            path.write_bytes(export.serialize_array(xyz, export.ExportFormat.PLY))
            np.testing.assert_array_equal(loader.load_document(path).array, xyz)
        with self.assertRaisesRegex(ValueError, "precision"):
            export.serialize_array(np.array([[2**60 + 1, 0, 1]], dtype=np.int64), export.ExportFormat.PLY)

    def test_ply_explicit_precision_and_overflow(self) -> None:
        values = np.array([[1.000000000001, 2, 3], [4, 5, 6]], dtype=np.float64)
        colors = np.array([[255, 0, 0], [0, 0, 255]], dtype=np.uint8)
        path = fixture_directory("unit-files/ply") / "precision.ply"
        for precision, dtype in ((exports.PlyPrecision.FLOAT32, np.float32), (exports.PlyPrecision.FLOAT64, np.float64)):
            snapshot = exports.ExportSnapshot(values, "points", colors)
            data = snapshot.serialize(exports.ExportFormat.PLY, ply_precision=precision)
            path.write_bytes(data)
            saved = loader.load_document(path)
            self.assertEqual(saved.array.dtype, dtype)
            np.testing.assert_array_equal(saved.array, values.astype(dtype))
            np.testing.assert_array_equal(saved.vertex_colors, colors)
            self.assertEqual(len(data.split(b"end_header\n", 1)[1]), 2 * (3 * np.dtype(dtype).itemsize + 3))
        with self.assertRaisesRegex(ValueError, "finite range"):
            exports.ExportSnapshot(values * 1e50, "overflow").serialize(
                exports.ExportFormat.PLY, ply_precision=exports.PlyPrecision.FLOAT32)

    def test_original_cloud_export_preserves_assigned_coordinate_axes(self) -> None:
        export = import_module("personal_matrix_viewer.formats.exporting")
        xyz = np.arange(15, dtype=np.int32).reshape(5, 3)
        for source in (xyz, xyz.T):
            doc = model.Document(Path("cloud.npy"), source)
            selection = replace(model.default_selection(doc, model.ViewMode.POINTS), coordinate_order=(2, 0, 1))
            frame = model.prepare_frame(doc, selection, model.Limits(), 32, model.Crop(x_start=2))
            for target, expected in ((export.ExportTarget.ORIGINAL, xyz), (export.ExportTarget.RESULT, xyz[2:])):
                options = export.ExportOptions(target=target, layout=export.ExportLayout.XYZ_COLUMNS)
                snapshot = export.prepare_export(doc, selection, frame, options)
                np.testing.assert_array_equal(snapshot.values, expected[:, (2, 0, 1)])

    def test_bad_payload(self) -> None:
        xyz = "element vertex 1\nproperty float x\nproperty float y\nproperty float z"
        no_points = self.fixture("ascii", "element edge 2\nproperty int vertex1\nproperty int vertex2", b"0 1\n1 2\n")
        with self.assertRaisesRegex(ValueError, "Points: 0.*Explicit edges: 2.*Faces: 0"):
            catalog.inspect_source(no_points)
        for header, encoding, data in (
            (xyz.replace("vertex 1", "vertex 0"), "ascii", b""),
            (xyz.replace("float x", "float nx"), "ascii", b"1 2 3\n"),
            (xyz, "ascii", b"1 2 x\n"),
            (xyz, "ascii", b"1 2 3\n1 2 3\n"),
            (xyz, "binary_little_endian", bytes(11)),
        ):
            with self.subTest(header=header, encoding=encoding), self.assertRaises(ValueError):
                loader.load_document(self.fixture(encoding, header, data))
