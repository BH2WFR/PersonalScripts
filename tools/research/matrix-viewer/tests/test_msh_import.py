"""Geometry-only Gmsh imports, including sparse nodes and volume boundaries."""

from importlib import import_module
from importlib.util import find_spec
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import patch

import numpy as np

from fixture_store import fixture_directory
from test_data_model import PACKAGE, loader, model

backend = import_module("personal_matrix_viewer.formats.gmsh_loader")


@unittest.skipUnless(find_spec("gmsh"), "Gmsh is optional")
class MeshImportTests(unittest.TestCase):
    def ascii_mesh(self, nodes: list[str], elements: list[str]) -> Path:
        path = fixture_directory("unit-files/msh") / f"{self._testMethodName}.msh"
        path.write_text("\n".join(["$MeshFormat", "2.2 0 8", "$EndMeshFormat", "$Nodes", str(len(nodes)),
                                   *nodes, "$EndNodes", "$Elements", str(len(elements)), *elements,
                                   "$EndElements", ""]), encoding="ascii")
        return path

    def test_sparse_tags_lines_and_quads(self) -> None:
        path = self.ascii_mesh(["30 1 1 0", "10 0 0 0", "40 0 1 0", "20 1 0 0"],
                               ["1 1 2 0 1 10 30", "2 3 2 0 2 10 20 30 40"])
        doc = loader.load_document(path)
        np.testing.assert_array_equal(doc.array, [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]])
        np.testing.assert_array_equal(doc.topology.edges, [[0, 2]])
        np.testing.assert_array_equal(doc.topology.face_groups[0], [[0, 1, 2, 3]])
        selection = model.default_selection(doc)
        self.assertEqual(selection.mode, model.ViewMode.POINTS)
        frame = model.prepare_frame(doc, selection, model.Limits(), 0)
        np.testing.assert_array_equal(frame.surface.faces, [4, 0, 1, 2, 3])

    def test_two_tetrahedra_with_explicit_boundary(self) -> None:
        path = self.ascii_mesh(["1 0 0 0", "2 1 0 0", "3 0 1 0", "4 0 0 1", "5 0 0 -1"],
                               ["1 2 2 0 1 2 1 4", "2 4 2 0 2 1 2 3 4", "3 4 2 0 2 1 3 2 5"])
        doc = loader.load_document(path)
        faces = np.vstack(doc.topology.face_groups)
        self.assertEqual(faces.shape, (6, 3))
        self.assertEqual(len(np.unique(np.sort(faces, axis=1), axis=0)), 6)
        self.assertFalse(np.any(np.all(np.sort(faces, axis=1) == [0, 1, 2], axis=1)))
        np.testing.assert_array_equal(faces[0], [1, 0, 3])

    def test_volume_only_hexahedron(self) -> None:
        path = self.ascii_mesh(["1 0 0 0", "2 1 0 0", "3 1 1 0", "4 0 1 0",
                                "5 0 0 1", "6 1 0 1", "7 1 1 1", "8 0 1 1"],
                               ["1 5 2 0 1 1 2 3 4 5 6 7 8"])
        doc = loader.load_document(path)
        self.assertEqual(doc.topology.face_groups[0].shape, (6, 4))

    def test_prism_pyramid_and_higher_order_curve(self) -> None:
        nodes = ["1 0 0 0", "2 1 0 0", "3 1 1 0", "4 0 1 0", "5 0 0 1", "6 1 0 1",
                 "7 1 1 1", "8 0 1 1", "9 0.5 0.5 2", "10 0.5 0 0"]
        path = self.ascii_mesh(nodes, ["1 8 2 0 1 1 2 10", "2 5 2 0 2 1 2 3 4 5 6 7 8",
                                       "3 7 2 0 3 5 6 7 8 9"])
        doc = loader.load_document(path)
        self.assertEqual(doc.array.shape, (10, 3))
        np.testing.assert_array_equal(doc.topology.edges, [[0, 1]])
        self.assertEqual([group.shape for group in doc.topology.face_groups], [(4, 3), (5, 4)])
        path = self.ascii_mesh(nodes[:3] + nodes[4:7], ["1 6 2 0 1 1 2 3 5 6 7"])
        doc = loader.load_document(path)
        self.assertEqual([group.shape for group in doc.topology.face_groups], [(2, 3), (3, 4)])

    def test_binary_v4_and_step_share_runtime(self) -> None:
        path = fixture_directory("unit-files/msh") / "surface-binary.msh"
        with backend.gmsh_session("MSH") as gmsh:
            gmsh.model.add("surface")
            tag = gmsh.model.addDiscreteEntity(2)
            gmsh.model.mesh.addNodes(2, tag, [1, 2, 3], [0, 0, 0, 1, 0, 0, 0, 1, 0])
            gmsh.model.mesh.addElementsByType(tag, 2, [1], [1, 2, 3])
            gmsh.option.setNumber("Mesh.MshFileVersion", 4.1)
            gmsh.option.setNumber("Mesh.Binary", 1)
            gmsh.write(str(path))
        doc = loader.load_document(path)
        np.testing.assert_array_equal(doc.topology.face_groups[0], [[0, 1, 2]])
        step = loader.load_document(PACKAGE / "test-matrixes" / "cad_block.step")
        self.assertTrue(step.topology.face_groups)
        self.assertGreater(len(step.topology.edges), 0)

    def test_points_and_invalid_mesh(self) -> None:
        path = self.ascii_mesh(["1 1 2 3", "2 4 5 6"], ["1 15 2 0 1 1", "2 15 2 0 2 2"])
        doc = loader.load_document(path)
        self.assertIsNone(doc.topology)
        np.testing.assert_array_equal(doc.array, [[1, 2, 3], [4, 5, 6]])
        path.write_text("unrelated file", encoding="ascii")
        with self.assertRaisesRegex(ValueError, "Gmsh MSH"):
            loader.load_document(path)

    def test_open_volume_in_workspace(self) -> None:
        from PySide6 import QtCore, QtTest, QtWidgets
        from utils.config import ConfigStore
        from utils.qt_widgets import configure_qt_application

        path = self.ascii_mesh(["1 0 0 0", "2 1 0 0", "3 0 1 0", "4 0 0 1"], ["1 4 2 0 1 1 2 3 4"])
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)
        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)):
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            try:
                self.assertIn(".msh", module.DROP_SUFFIXES)
                self.assertIn("*.msh", module.FILE_FILTER)
                window.open_path(path)
                deadline = monotonic() + 10
                while monotonic() < deadline and (window.frame is None or window._jobs or window._rebuild.isActive()):
                    QtTest.QTest.qWait(20)
                self.assertEqual(window.frame_selection.mode, model.ViewMode.POINTS)
                self.assertEqual(window.frame.surface.faces.size, 16)
                self.assertEqual(window.surface_view._surface_actor.mapper.dataset.n_cells, 4)
                window.export_format.setCurrentText("PLY")
                self.assertTrue(window.export_form.isRowVisible(window.export_ply_precision))
                self.assertFalse(window.export_form.isRowVisible(window.export_ply_colors))
                for label in ("STP", "STEP", "MSH"):
                    self.assertEqual(window.export_format.findText(label), -1)
            finally:
                window.close()
                app.processEvents()
