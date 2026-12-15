"""Exercise channel switching and a real worker result across two Qt windows."""

from collections.abc import Callable
from importlib import import_module
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import patch

import numpy as np
from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from fixture_store import fixture_directory
from test_data_model import PACKAGE  # Register the private viewer package for source-mode imports.
from utils.config import ConfigStore
from utils.qt_widgets import configure_qt_application


class WindowWorkflowTests(unittest.TestCase):
    def _edit_light(self, button: QtWidgets.QPushButton, source: str, *, diffuse: int | None = None,
                    specular: int | None = None) -> None:
        dialogs = import_module("personal_matrix_viewer.dialogs.light_dialog")

        def edit(dialog: QtWidgets.QDialog) -> int:
            assert isinstance(dialog, dialogs.LightDialog)
            dialog.source.setCurrentText(source)
            if diffuse is not None:
                dialog.diffuse_slider.setValue(diffuse)
                self.assertEqual(dialog.diffuse.value(), diffuse)
            if specular is not None:
                dialog.specular.setValue(specular)
                self.assertEqual(dialog.specular_slider.value(), specular)
            return QtWidgets.QDialog.DialogCode.Accepted

        self.assertTrue(button.isEnabled())
        with patch.object(dialogs.LightDialog, "exec", edit):
            button.click()

    def test_occluded_light_accepts_drag_and_wheel(self) -> None:
        """Start both gestures through an opaque plane with no modifier or prior pick."""
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            views = import_module("personal_matrix_viewer.views.surface_view")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)
        parent = QtWidgets.QWidget()
        canvas = views.SurfaceCanvas(parent)
        try:
            canvas.resize(640, 480)
            canvas.render_window.SetSize(640, 480)
            bounds = np.array([[-1., 1.]] * 3)
            light = canvas.material
            light.enabled = True
            canvas.renderer.AddActor(light.marker)
            canvas.add_mesh(views.pv.Plane(center=(0., 0., 1.)), reset_camera=False, render=False)
            camera = canvas.camera
            camera.SetPosition(0., 0., 5.)
            camera.SetFocalPoint(0., 0., 0.)
            camera.SetViewUp(0., 1., 0.)
            camera.SetClippingRange(.01, 10.)
            center = QtCore.QPointF(320., 239.)
            drag = center + QtCore.QPointF(15., 0.)
            left = QtCore.Qt.MouseButton.LeftButton
            none = QtCore.Qt.MouseButton.NoButton
            mods = QtCore.Qt.KeyboardModifier.NoModifier
            event = QtCore.QEvent.Type
            with patch.object(canvas, "_navigation_box", return_value=bounds), patch.object(canvas, "render_light"):
                for parallel in (False, True):
                    camera.SetParallelProjection(parallel)
                    light.set_position((0., 0., -.5), bounds)
                    self.assertTrue(canvas._over_light(center))
                    self.assertFalse(canvas._over_light(QtCore.QPointF(80., 80.)))
                    zoom = camera.GetViewAngle(), camera.GetParallelScale()
                    canvas.wheelEvent(QtGui.QWheelEvent(center, center, QtCore.QPoint(), QtCore.QPoint(0, 120),
                                                        none, mods, QtCore.Qt.ScrollPhase.NoScrollPhase, False))
                    self.assertNotEqual(light.light.position[2], -.5)
                    self.assertEqual((camera.GetViewAngle(), camera.GetParallelScale()), zoom)
                    canvas.mousePressEvent(QtGui.QMouseEvent(event.MouseButtonPress, center, center, left, left, mods))
                    self.assertEqual(canvas._action, views.Gesture.MOVE_LIGHT)
                    canvas.mouseMoveEvent(QtGui.QMouseEvent(event.MouseMove, drag, drag, none, left, mods))
                    self.assertGreater(light.light.position[0], 0.)
                    self.assertEqual(camera.GetPosition(), (0., 0., 5.))
                    canvas.mouseReleaseEvent(QtGui.QMouseEvent(event.MouseButtonRelease, drag, drag, left, none, mods))
        finally:
            canvas.close()
            parent.close()
            app.processEvents()

    def test_light_wheel_keeps_projection_and_target(self) -> None:
        """Depth scrolling stays on an off-axis light, even after a missed pick."""
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            views = import_module("personal_matrix_viewer.views.surface_view")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)
        parent = QtWidgets.QWidget()
        canvas = views.SurfaceCanvas(parent)
        try:
            canvas.render_window.SetSize(640, 480)
            bounds = np.array([[-1., 1.]] * 3)
            material = canvas.material
            material.enabled = True
            camera = canvas.camera
            camera.SetPosition(3., 2., 6.)
            camera.SetFocalPoint(0., 0., 0.)
            camera.SetViewUp(0., 1., 0.)
            camera.SetClippingRange(.01, 100.)

            def projected() -> tuple[float, float]:
                canvas.renderer.SetWorldPoint(*material.light.position, 1.)
                canvas.renderer.WorldToDisplay()
                return canvas.renderer.GetDisplayPoint()[:2]

            def wheel(x: float, steps: int, *, shift: bool = False) -> None:
                pos = QtCore.QPointF(x, 75.)
                mods = QtCore.Qt.KeyboardModifier
                event = QtGui.QWheelEvent(pos, pos, QtCore.QPoint(), QtCore.QPoint(0, 120 * steps),
                                          QtCore.Qt.MouseButton.NoButton, mods.ShiftModifier if shift else mods.NoModifier,
                                          QtCore.Qt.ScrollPhase.NoScrollPhase, False)
                canvas.wheelEvent(event)
                self.assertTrue(event.isAccepted())

            with patch.object(canvas, "_navigation_box", return_value=bounds), \
                    patch.object(canvas, "render_light"), patch.object(canvas, "render"), \
                    patch.object(canvas, "_over_light", side_effect=[True, False, True, False]):
                for parallel in (False, True):
                    camera.SetParallelProjection(parallel)
                    material.set_position((.8, -.4, .5), bounds)
                    start = projected()
                    initial = material.light.position
                    zoom = camera.GetParallelScale() if parallel else camera.GetViewAngle()
                    for _ in range(10):
                        wheel(100., 1)
                        np.testing.assert_allclose(projected(), start, atol=1e-7)
                    self.assertNotEqual(initial, material.light.position)
                    self.assertEqual(zoom, camera.GetParallelScale() if parallel else camera.GetViewAngle())
                    wheel(100., -10)
                    np.testing.assert_allclose(material.light.position, initial, atol=1e-12)
                    wheel(300., 1)
                    self.assertNotEqual(zoom, camera.GetParallelScale() if parallel else camera.GetViewAngle())
                    np.testing.assert_allclose(material.light.position, initial, atol=1e-12)
                    start = projected()
                    wheel(300., -100 if not parallel else -1, shift=True)
                    np.testing.assert_allclose(projected(), start, atol=1e-7)
                    self.assertGreater(np.subtract(material.light.position, camera.GetPosition())
                                       @ camera.GetDirectionOfProjection(), 0)
                material.source = views.LightSource.HEADLIGHT
                initial = material.light.position
                zoom = camera.GetParallelScale()
                wheel(300., 1, shift=True)
                self.assertLess(camera.GetParallelScale(), zoom)
                self.assertEqual(material.light.position, initial)
        finally:
            canvas.close()
            parent.close()
            app.processEvents()

    def test_live_material_properties_and_channel_isolation(self) -> None:
        """Editing reflection preserves model colors, normals and unrelated layers."""
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            dialogs = import_module("personal_matrix_viewer.dialogs.material_dialog")
            views = import_module("personal_matrix_viewer.views.figure_export")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)

        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)), \
                patch.object(module, "choose_ply_geometry", return_value=(module.PlyAction.GEOMETRY, False)):
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            try:
                def ready() -> bool:
                    return window.frame is not None and not window._jobs and not window._rebuild.isActive()

                window.open_path(PACKAGE / "test-matrixes" / "mesh_torus_hue.ply")
                self._wait_until(ready)
                surface = window.surface_view
                self.assertTrue(window.model_properties_button.isEnabled())
                self.assertTrue(window.model_light_button.isEnabled())
                self.assertEqual(window.model_color_mode.currentText(), "Glossy material")
                window.model_edges.setCurrentText("Black")
                actor = surface._surface_actor
                normals = actor.mapper.dataset.GetPointData().GetNormals()
                material = surface.canvas.material
                renderer = surface.canvas.renderer
                self.assertTrue(material.movable)
                self.assertTrue(renderer.HasViewProp(material.marker))
                position = material.light.position
                self.assertTrue(window.model_light_source.isVisible())
                self.assertTrue(window.model_light_source.isEnabled())
                window.model_light_source.setCurrentText("Parallel headlight")
                self.assertEqual(material.source.value, "Parallel headlight")
                self.assertFalse(material.movable)
                self.assertFalse(renderer.HasViewProp(material.marker))
                self.assertEqual(renderer.GetLights().GetNumberOfItems(), 1)
                self.assertEqual(renderer.GetLights().GetItemAsObject(0), material.headlight)
                menu = window.context_menus.view_menu(views.FigureView.SURFACE)
                actions = {a.text(): a for a in menu.findChildren(QtGui.QAction)}
                self.assertNotIn("Light position…", actions)
                self.assertIn("Light properties…", actions)
                self.assertNotIn("Parallel headlight", actions)
                self.assertNotIn("Light", actions)
                self.assertIn("Material properties…", actions)
                light_dialog = import_module("personal_matrix_viewer.dialogs.light_dialog")
                defaults = material.levels

                def cancel_light(dialog: QtWidgets.QDialog) -> int:
                    assert isinstance(dialog, light_dialog.LightDialog)
                    self.assertEqual(dialog.source.currentText(), "Parallel headlight")
                    self.assertFalse(dialog.position_box.isEnabled())
                    dialog.source.setCurrentText("Movable point light")
                    self.assertEqual(window.model_light_source.currentText(), "Movable point light")
                    self.assertTrue(dialog.position_box.isEnabled())
                    dialog.position_x.setText("nan")
                    self.assertFalse(dialog.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).isEnabled())
                    dialog.position_x.setText("17")
                    self.assertEqual(material.light.position[0], 17.)
                    dialog.reset_position.click()
                    dialog.position_z.setText("18")
                    dialog.diffuse_slider.setValue(78)
                    dialog.specular.setValue(320)
                    dialog.fill_slider.setValue(40)
                    dialog.ambient.setValue(90)
                    self.assertEqual(material.levels, type(defaults)(.78, 3.2, .4, .9))
                    dialog.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.RestoreDefaults).click()
                    self.assertEqual(material.levels, defaults)
                    dialog.specular_slider.setValue(180)
                    return QtWidgets.QDialog.DialogCode.Rejected

                with patch.object(light_dialog.LightDialog, "exec", cancel_light):
                    actions["Light properties…"].trigger()
                self.assertEqual(material.levels, defaults)
                self.assertEqual(material.source.value, "Parallel headlight")
                self.assertEqual(window.model_light_source.currentText(), "Parallel headlight")
                self._edit_light(window.light_properties_button, "Camera point light")
                self.assertEqual(window.model_light_source.currentText(), "Camera point light")
                self.assertFalse(material.movable)
                self.assertFalse(renderer.HasViewProp(material.marker))
                self.assertEqual(renderer.GetLights().GetNumberOfItems(), 1)
                self.assertEqual(renderer.GetLights().GetItemAsObject(0), material.camera_point)
                self.assertIs(surface._surface_actor, actor)
                self.assertIs(actor.mapper.dataset.GetPointData().GetNormals(), normals)
                self._edit_light(window.model_light_button, "Movable point light")
                self.assertTrue(renderer.HasViewProp(material.marker))
                self.assertEqual(material.light.position, position)
                self.assertEqual(material.source.value, "Movable point light")
                prop = actor.GetProperty()
                previews = []

                def edit(dialog: QtWidgets.QDialog) -> int:
                    assert isinstance(dialog, dialogs.MaterialDialog)
                    dialog.ambient.setValue(35)
                    dialog.diffuse_slider.setValue(49)
                    dialog.fill_slider.setValue(25)
                    dialog.specular.setValue(0)
                    dialog.shininess_slider.setValue(128)
                    previews.append((prop.GetAmbient(), prop.GetDiffuse(), prop.GetSpecular(), prop.GetSpecularPower(),
                                     dialog.fill.value()))
                    return QtWidgets.QDialog.DialogCode.Accepted

                def reset_and_cancel(dialog: QtWidgets.QDialog) -> int:
                    assert isinstance(dialog, dialogs.MaterialDialog)
                    dialog.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.RestoreDefaults).click()
                    dialog.set_color("#123456")
                    self.assertFalse(actor.mapper.GetScalarVisibility())
                    dialog.clear_material.click()
                    self.assertTrue(actor.mapper.GetScalarVisibility())
                    dialog.set_color("#456789")
                    previews.append((prop.GetAmbient(), prop.GetDiffuse(), prop.GetSpecular(), prop.GetSpecularPower(),
                                     dialog.fill_slider.value()))
                    return QtWidgets.QDialog.DialogCode.Rejected

                with patch.object(dialogs.MaterialDialog, "exec", edit):
                    window.model_properties_button.click()
                with patch.object(dialogs.MaterialDialog, "exec", reset_and_cancel):
                    menu = window.context_menus.view_menu(views.FigureView.SURFACE)
                    next(a for a in menu.findChildren(QtGui.QAction) if a.text() == "Material properties…").trigger()
                self.assertEqual(previews, [(.35, .49, 0., 128., 25), (.38, .78, .55, 32., 80)])
                self.assertEqual(surface.canvas.material.properties.fill, .25)
                self.assertTrue(actor.mapper.GetScalarVisibility())
                self.assertIsNone(window._entry().surface_profile.material_color)
                self.assertEqual(prop.GetDiffuse(), .49)
                self.assertIs(surface._surface_actor, actor)
                self.assertIs(actor.mapper.dataset.GetPointData().GetNormals(), normals)
                self.assertTrue(prop.GetEdgeVisibility())
                self.assertEqual(actor.mapper.GetArrayName(), "ModelRGB")
                window.model_color_mode.setCurrentText("Original colors (unlit)")
                self.assertFalse(window.material_properties_button.isEnabled())
                self.assertFalse(window.model_light_source.isEnabled())
                window.model_color_mode.setCurrentText("Glossy material")
                self.assertEqual(surface._surface_actor.GetProperty().GetSpecular(), 0.)
                window.open_path(PACKAGE / "test-matrixes" / "cloud_ball_hue.ply", append=True)
                self._wait_until(ready)
                cloud = window._entry()
                window.multiple_matrix_mode.setChecked(True)
                window._set_entry_visible(window.entries[0], True)
                self._wait_until(ready)
                window._activate(cloud)
                self._wait_until(ready)
                self.assertEqual(window.export_scope.itemText(0), "Selected point cloud")
                self.assertIn("point clouds and 3D models", window.export_scope.itemText(window.export_scope.count() - 1))
                window.export_scope.setCurrentIndex(window.export_scope.count() - 1)
                self.assertIn("point clouds and 3D models", window.export_box.title())
                self.assertEqual(window.export_target.currentText(), "Current geometry")
                window.export_scope.setCurrentIndex(0)
                window.model_color_mode.setCurrentText("Glossy material")
                active = window._entry()
                actors = {layer.uid: actor for actor, layer in surface.canvas.layers}
                self.assertEqual(actors[active.uid].GetProperty().GetDiffuse(), .78)
                self.assertEqual(window.model_shininess.value(), 32)
                window.model_shininess_slider.setValue(61)
                self.assertEqual(window.model_shininess.value(), 61)
                self.assertEqual(actors[active.uid].GetProperty().GetSpecularPower(), 61)
                self.assertEqual(actors[window.entries[0].uid].GetProperty().GetSpecularPower(), 128)
                self._edit_light(window.light_properties_button, "Camera point light")

                def edit_cloud(dialog: QtWidgets.QDialog) -> int:
                    assert isinstance(dialog, dialogs.MaterialDialog)
                    with patch.object(QtWidgets.QColorDialog, "getColor", return_value=QtGui.QColor("#c28800")):
                        dialog.material_color_button.click()
                    dialog.diffuse.setValue(12)
                    dialog.fill.setValue(0)
                    return QtWidgets.QDialog.DialogCode.Accepted

                with patch.object(dialogs.MaterialDialog, "exec", edit_cloud):
                    window.material_properties_button.click()
                window._render_workspace()
                for current, layer in surface.canvas.layers:
                    self.assertIs(current, actors[layer.uid])
                    self.assertEqual(bool(current.mapper.GetScalarVisibility()), layer.uid != active.uid)
                    self.assertEqual(current.GetProperty().GetDiffuse(), .12 if layer.uid == active.uid else .49)
                snapshot = window.comparison_snapshot(active)
                self.assertEqual(snapshot.members[0].surface_profile.material_properties.diffuse, .12)
                self.assertEqual(snapshot.members[0].surface_profile.material_properties.fill, 0.)
                self.assertEqual(snapshot.members[0].surface_profile.material_color, "#c28800")
                self.assertEqual(snapshot.members[0].surface_profile.light_source.value, "Camera point light")
                window._show_only(active)
                self._wait_until(ready)
                window.model_color_mode.setCurrentText("Glossy material")
                self.assertTrue(surface.canvas.material.movable)
                self.assertEqual(surface._surface_actor.GetProperty().GetDiffuse(), .12)
                self.assertEqual(surface.canvas.material.properties.fill, 0.)
            finally:
                window.close()
                app.processEvents()

    def test_matrix_and_geometry_profiles_survive_switches_and_restart(self) -> None:
        """Exercise all lights and both profiles through the same window and YAML store."""
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)

        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)):
            for reopened in (False, True):
                window = module.WorkspaceWindow()
                window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
                window.show()

                def ready() -> bool:
                    return window.frame is not None and not window._jobs and not window._rebuild.isActive()

                try:
                    window.open_path(PACKAGE / "test-matrixes" / "matrix_surface_a.npy")
                    self._wait_until(ready)
                    surface = window.surface_view
                    canvas = surface.canvas
                    window.tabs.setCurrentIndex(0)
                    self.assertTrue(window.model_coloring.isHidden())
                    window.tabs.setCurrentIndex(1)
                    self.assertTrue(window.model_coloring.isVisible())
                    self.assertTrue(window.color_axis.isHidden())
                    matrix = window._entry()
                    if not reopened:
                        self.assertEqual(canvas.background_color.hex_rgb, "#ffffff")
                        self.assertEqual(window.model_color_mode.currentText(), "Color map (unlit)")
                        self.assertFalse(surface._surface_actor.GetProperty().GetLighting())
                        window.model_color_mode.setCurrentText("Glossy color map")
                        actor = surface._surface_actor
                        self.assertTrue(actor.GetProperty().GetLighting())
                        self.assertEqual(actor.mapper.GetArrayName(), "Value")
                        self.assertTrue(canvas.material.movable)
                        canvas.material.offset[:] = [.3, .2, .9]
                        canvas.render_light()
                        self._edit_light(window.light_properties_button, "Camera point light")
                        self.assertEqual(canvas.renderer.GetLights().GetItemAsObject(0), canvas.material.camera_point)
                        self._edit_light(window.model_light_button, "Parallel headlight", diffuse=65, specular=263)
                        self.assertIs(surface._surface_actor, actor)
                        window.model_edges.setCurrentText("Black")
                        window.render_controls.set_background("#fef2df")
                        window.point_size.setValue(4.5)
                        window.parallel.setChecked(True)
                    self.assertEqual(canvas.background_color.hex_rgb, "#fef2df")
                    self.assertEqual(canvas.material.levels.diffuse, .65)
                    self.assertEqual(canvas.material.levels.specular, 2.63)
                    self.assertEqual(window.settings_color_mode.currentText(), "Glossy color map")
                    self.assertTrue(surface._surface_actor.GetProperty().GetEdgeVisibility())
                    self.assertEqual(canvas.renderer.GetLights().GetItemAsObject(0), canvas.material.headlight)
                    self.assertTrue(canvas.camera.GetParallelProjection())
                    self.assertEqual(window.point_size.value(), 4.5)
                    np.testing.assert_allclose(canvas.material.offset, [.3, .2, .9])
                    window.open_path(PACKAGE / "test-matrixes" / "cloud_ball_hue.ply", append=True)
                    self._wait_until(ready)
                    self.assertEqual(window.model_color_mode.currentText(), "Glossy material")
                    self.assertFalse(canvas.camera.GetParallelProjection())
                    self.assertEqual(window.point_size.value(), 2.)
                    if not reopened:
                        self.assertEqual(canvas.background_color.hex_rgb, "#333366")
                        self.assertTrue(canvas.material.movable)
                        self.assertEqual(canvas.material.levels.diffuse, 1.)
                        self._edit_light(window.model_light_button, "Camera point light", diffuse=135)
                        window.model_shininess.setValue(95)
                        window.render_controls.set_background("#102030")
                        window.render_controls.set_material_color("#224466")
                    self.assertEqual(canvas.material.color, None if reopened else "#224466")
                    self.assertEqual(window.model_shininess.value(), 32 if reopened else 95)
                    self.assertEqual(canvas.material.levels.diffuse, 1.35)
                    self.assertEqual(canvas.material.levels.specular, 1.)
                    self.assertEqual(canvas.background_color.hex_rgb, "#102030")
                    self.assertEqual(canvas.material.source.value, "Camera point light")
                    snapshot = window.comparison_snapshot(matrix)
                    self.assertEqual(snapshot.members[0].surface_profile.light_source.value, "Parallel headlight")
                    window._show_only(matrix)
                    self._wait_until(ready)
                    window.tabs.setCurrentIndex(1)
                    self.assertIsNone(canvas.material.color)
                    self.assertEqual(canvas.material.levels.diffuse, .65)
                    self.assertEqual(canvas.material.levels.specular, 2.63)
                    self.assertEqual(canvas.material.source.value, "Parallel headlight")
                    self.assertEqual(canvas.background_color.hex_rgb, "#fef2df")
                    if reopened:
                        window.reset_surface_background.click()
                        self.assertEqual(canvas.background_color.hex_rgb, "#ffffff")
                        self.assertEqual(window.surface_state.defaults[module.ViewMode.POINTS].background, "#102030")
                    window._remove_all()
                    self.assertIsNone(window.surface_state.scene)
                    self.assertTrue(window.model_coloring.isHidden())
                finally:
                    window.close()
                    app.processEvents()

    def test_view_pose_editor_and_transfer(self) -> None:
        """Use the toolbar, menu, clipboard and actual plot and VTK cameras."""
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            editor = import_module("personal_matrix_viewer.dialogs.view_pose_dialog")
            view = editor.FigureView
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)

        with (TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)),
              patch.object(QtWidgets.QApplication, "clipboard") as clipboard,
              patch.object(QtWidgets.QMessageBox, "warning") as warning):
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            positions = window.positions

            def ready() -> bool:
                return window.frame is not None and not window._jobs and not window._rebuild.isActive()

            def action(menu: QtWidgets.QMenu, name: str) -> QtGui.QAction:
                return next(a for a in menu.findChildren(QtGui.QAction) if a.text() == name)

            try:
                window.open_path(PACKAGE / "test-matrixes" / "matrix_surface_a.npy")
                self._wait_until(ready)
                window.tabs.setCurrentIndex(0)
                self.assertTrue(window.view_pose_button.isEnabled())
                with patch.object(positions, "show") as show:
                    window.view_pose_button.trigger()
                    show.assert_called_once_with(view.IMAGE)
                box = window.image_view.view_box
                window.scaling.set_ranges(view.IMAGE, (2., 12.), (5., 23.))
                menu = window.context_menus.view_menu(view.IMAGE)
                action(menu, "Copy view").trigger()
                clipboard.return_value.text.return_value = clipboard.return_value.setText.call_args.args[0]
                window.scaling.fit_view(view.IMAGE)
                action(menu, "Paste view").trigger()
                np.testing.assert_allclose(box.viewRange(), ((2., 12.), (5., 23.)))
                dialog = editor.ViewPoseDialog(positions, view.IMAGE, positions.capture(view.IMAGE))
                self.assertTrue(dialog.camera_box.isHidden())
                dialog.center_x.setText("42")
                dialog.zoom_x.setText("2.5")
                expected = dialog.values()
                dialog.copy_button.click()
                clipboard.return_value.text.return_value = clipboard.return_value.setText.call_args.args[0]
                dialog.current_button.click()
                dialog.paste_button.click()
                self.assertEqual(dialog.values(), expected)
                self.assertNotEqual(positions.capture(view.IMAGE), expected)
                apply = QtWidgets.QDialogButtonBox.StandardButton.Apply
                dialog.buttons.button(apply).click()
                np.testing.assert_allclose(box.viewRange(), expected.ranges())
                dialog.reject()
                window.tabs.setCurrentIndex(1)
                self.assertTrue(window.view_pose_button.isEnabled())
                canvas = window.surface_view.canvas
                camera = canvas.camera
                camera.Azimuth(17.)
                camera.Elevation(-9.)
                camera.Roll(32.)
                camera.OrthogonalizeViewUp()
                saved = positions.capture(view.SURFACE)
                eye = camera.GetPosition()
                up = camera.GetViewUp()
                dialog = editor.ViewPoseDialog(positions, view.SURFACE, saved)
                dialog.parallel.setChecked(not saved.camera.parallel)
                dialog.azimuth.setText("60")
                dialog.elevation.setText("90")
                top = dialog.values().camera.vectors(saved.center)
                dialog.by_position.click()
                np.testing.assert_allclose(dialog.values().camera.vectors(saved.center), top, atol=1e-10)
                dialog.by_angle.click()
                dialog.elevation.setText("30")
                dialog.zoom_x.setText("1.7")
                dialog.roll.setText("12")
                dialog.by_position.click()
                self.assertTrue(dialog.distance.isReadOnly())
                dialog.buttons.button(apply).click()
                changed = positions.capture(view.SURFACE)
                self.assertAlmostEqual(changed.camera.azimuth, 60.)
                self.assertAlmostEqual(changed.camera.elevation, 30.)
                self.assertAlmostEqual(changed.camera.roll, 12.)
                self.assertAlmostEqual(changed.zoom[0], 1.7)
                self.assertNotEqual(window.parallel.isChecked(), saved.camera.parallel)
                self.assertEqual(window.surface_state.defaults[window.surface_state.mode].parallel,
                                 saved.camera.parallel)
                dialog.reject()
                positions.apply(view.SURFACE, saved)
                np.testing.assert_allclose(camera.GetPosition(), eye, atol=1e-10)
                np.testing.assert_allclose(camera.GetViewUp(), up, atol=1e-10)
                np.testing.assert_allclose(positions.capture(view.SURFACE).spans, saved.spans)
                self.assertEqual(window.parallel.isChecked(), saved.camera.parallel)
                clipboard.return_value.text.return_value = saved.text()
                window.open_path(PACKAGE / "test-matrixes" / "cloud_ball_hue.ply", append=True)
                self._wait_until(ready)
                cloud = positions.capture(view.SURFACE)
                positions.paste(view.SURFACE)
                np.testing.assert_allclose(camera.GetPosition(), eye, atol=1e-10)
                np.testing.assert_allclose(camera.GetFocalPoint(), saved.center)
                np.testing.assert_allclose(positions.capture(view.SURFACE).spans, saved.spans)
                positions.paste(view.SURFACE, relative=True)
                transferred = positions.capture(view.SURFACE)
                np.testing.assert_allclose(transferred.zoom, saved.zoom)
                np.testing.assert_allclose(transferred.center, saved.transfer(cloud.reference, relative=True).center)
                warning.assert_not_called()
                window.open_path(PACKAGE / "test-matrixes" / "signal_wave_a.npy", append=True)
                self._wait_until(ready)
                for index, pane in enumerate((view.SIGNAL, view.DERIVATIVE)):
                    window.tabs.setCurrentIndex(index)
                    self.assertTrue(window.view_pose_button.isEnabled())
                    self.assertEqual(window.context_menus.view_for_tabs(window.tabs), pane)
                    window.scaling.set_y_range_lock(True)
                    original = positions.capture(pane)
                    positions.paste(pane)
                    warning.assert_called_once()
                    warning.reset_mock()
                    self.assertTrue(window.scaling.y_range_lock)
                    ranges = ((15., 35.), (-.7, .9))
                    positions.apply(pane, editor.ViewPose.from_plot(original.reference, ranges))
                    self.assertFalse(window.scaling.y_range_lock)
                    np.testing.assert_allclose(window.scaling.box(pane).viewRange(), ranges)
                window.tabs.setCurrentWidget(window.raw_view)
                self.assertFalse(window.view_pose_button.isVisible())
            finally:
                window.close()
                app.processEvents()

    def test_independent_surface_background_and_preview(self) -> None:
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            views = import_module("personal_matrix_viewer.views.figure_export")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)

        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)):
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            try:
                window.open_path(PACKAGE / "test-matrixes" / "cloud_terraces_a.ply")
                self._wait_until(lambda: window.frame is not None and not window._jobs and not window._rebuild.isActive())
                surface = window.surface_view
                window.model_color_mode.setCurrentText("Coordinate colors")
                canvas = surface.canvas
                actor, camera = surface._surface_actor, canvas.camera.GetPosition()
                self.assertEqual(canvas.background_color.hex_rgb, "#333366")
                self.assertFalse(window.reset_surface_background.isEnabled())
                self.assertEqual(canvas.material.marker.prop.color.hex_rgb, "#ffffff")
                window.render_controls.set_background("#eeeeee")
                self.assertEqual(canvas.material.marker.prop.color.hex_rgb, "#ffb31a")
                window.reset_surface_background.click()
                self.assertEqual(canvas.material.marker.prop.color.hex_rgb, "#ffffff")
                previews = []

                def cancel(dialog: QtWidgets.QColorDialog) -> int:
                    dialog.setCurrentColor(QtGui.QColor("#002244"))
                    previews.append(canvas.background_color.hex_rgb)
                    return QtWidgets.QDialog.DialogCode.Rejected

                with patch.object(QtWidgets.QColorDialog, "exec", cancel):
                    window.surface_background_button.click()
                self.assertEqual(previews, ["#002244"])
                self.assertEqual(canvas.background_color.hex_rgb, "#333366")
                window.render_controls.set_background("#002244")
                self.assertEqual(window.surface_background_button.text(), "#002244")
                grid = surface._surface_grid
                self.assertEqual(grid.actor.GetProperty().GetColor(), (1., 1., 1.))
                self.assertEqual(canvas.scalar_bar.GetTitleTextProperty().GetColor(), (1., 1., 1.))
                window.theme.setCurrentText("Dark")
                self.assertEqual(canvas.background_color.hex_rgb, "#002244")
                self.assertIs(surface._surface_actor, actor)
                self.assertEqual(canvas.camera.GetPosition(), camera)
                # A hidden Qt test window receives no native resize event.
                canvas.render_window.SetSize(640, 480)
                source = views.surface_source(canvas, "Test", "test", (), "")
                self.assertEqual(source.background.name(), "#002244")
                self.assertEqual(source.foreground.name(), "#ffffff")
                menu = window.context_menus.view_menu(views.FigureView.SURFACE)
                colors = next(item for item in menu.findChildren(QtWidgets.QMenu) if item.title() == "Color / color range")
                next(action for action in colors.actions() if action.text() == "Reset 3D background").trigger()
                self.assertEqual(canvas.background_color.hex_rgb, "#333366")
                self.assertEqual(grid.actor.GetProperty().GetColor(), (1., 1., 1.))
                for label in grid.labels:
                    self.assertEqual(label.GetTextProperty().GetColor(), (1., 1., 1.))
                self.assertEqual(canvas.scalar_bar.GetLabelTextProperty().GetColor(), (1., 1., 1.))
                window.render_controls.set_background("#81cbaa")
                self.assertEqual(window.comparison_snapshot(window._entry()).surface_defaults[module.ViewMode.POINTS].background, "#81cbaa")
            finally:
                window.close()
                app.processEvents()
            reopened = module.WorkspaceWindow()
            try:
                self.assertEqual(reopened.surface_view.canvas.background_color.hex_rgb, "#ffffff")
                reopened.open_path(PACKAGE / "test-matrixes" / "cloud_terraces_a.ply")
                self._wait_until(lambda: reopened.frame is not None and not reopened._jobs)
                self.assertEqual(reopened.surface_view.canvas.background_color.hex_rgb, "#81cbaa")
                self.assertEqual(reopened.theme.currentText(), "Dark")
            finally:
                reopened.close()
                app.processEvents()

    def test_coordinate_coloring_and_independent_ranges(self) -> None:
        """Exercise all three axis selectors and the model-only material controls."""
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            views = import_module("personal_matrix_viewer.views.figure_export")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)

        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)):
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            try:
                def ready() -> bool:
                    return window.frame is not None and not window._jobs and not window._rebuild.isActive()

                window.open_path(PACKAGE / "test-matrixes" / "cloud_terraces_a.ply")
                self._wait_until(ready)
                surface = window.surface_view
                self.assertEqual(window.model_color_mode.currentText(), "Glossy material")
                self.assertEqual(surface._surface_actor.mapper.GetArrayName(), "ModelRGB")
                window.model_color_mode.setCurrentText("Coordinate colors")
                self.assertTrue(window.model_coloring.isVisible())
                self.assertLess(window.viewer_controls_layout.indexOf(window.model_coloring),
                                window.viewer_controls_layout.indexOf(window.coordinate_box))
                self.assertTrue(window.coordinate_axis.isHidden())
                self.assertTrue(window.coordinate_options_row.isEmpty())
                self.assertTrue(window.coord_z.isVisible())
                row = [window.coord_x, window.coord_y, window.coord_z, window.viewer_controls_swap]
                self.assertTrue(all(a.geometry().right() < b.geometry().left() for a, b in zip(row, row[1:])))
                window.viewer_controls_swap.click()
                self._wait_until(ready)
                self.assertEqual(tuple(combo.currentIndex() for combo in window.coordinate_columns), (1, 0, 2))
                window.viewer_controls_swap.click()
                self._wait_until(ready)
                self.assertEqual(window.frame_selection.coordinate_order, (0, 1, 2))
                self.assertTrue(window.model_edges.isHidden())
                self.assertEqual(window.color_axis.currentText(), "Z")
                camera = surface.canvas.camera.GetPosition()
                window.color_range_lock.setChecked(True)
                window.scaling.set_color_range(-1000., 1000.)
                window.color_axis.setCurrentText("X")
                self.assertEqual(window.settings_color_axis.currentText(), "X")
                self.assertEqual(window.color_low.text(), "")
                self.assertEqual(surface._color_limits, window.frame.color_limits(window.active_color_axis))
                window.scaling.set_color_range(-200., 200.)
                window.settings_color_axis.setCurrentText("Y")
                self.assertEqual(window.color_axis.currentText(), "Y")
                window.scaling.set_color_range(-300., 300.)
                self.assertEqual(surface.canvas.scalar_bar.GetTitle(), "Y")
                self.assertEqual(surface._surface_actor.mapper.array_name, "Y")
                mesh = surface._surface_actor.mapper.dataset
                np.testing.assert_allclose(mesh.active_scalars, mesh.points[:, 1])
                menu = window.context_menus.view_menu(views.FigureView.SURFACE)
                axes = next(item for item in menu.findChildren(QtWidgets.QMenu)
                            if item.title() == "Color by which coordinate")
                next(a for a in axes.actions() if a.text() == "X").trigger()
                self.assertEqual(surface._color_limits, (-200., 200.))
                self.assertEqual(window.color_low.text(), "-200.0")
                self.assertEqual(surface.canvas.camera.GetPosition(), camera)
                modes = window.model_color_mode
                self.assertEqual([modes.itemText(i) for i in range(modes.count())],
                                 ["Coordinate colors", "Coordinate colors (glossy)", "Glossy material",
                                  "Original colors (unlit)"])
                modes.setCurrentText("Glossy material")
                self.assertEqual(window.settings_color_mode.currentText(), "Glossy material")
                self.assertFalse(window.color_axis.isEnabled())
                mapper = surface._surface_actor.mapper
                self.assertEqual(mapper.GetArrayName(), "ModelRGB")
                np.testing.assert_array_equal(mapper.dataset.point_data["ModelRGB"], window.document.vertex_colors)
                self.assertIsNone(surface.canvas.material.color)

                def material_action(title: str) -> QtGui.QAction:
                    popup = window.context_menus.view_menu(views.FigureView.SURFACE)
                    material_menu = next(m for m in popup.findChildren(QtWidgets.QMenu) if m.title() == "Material")
                    return next(action for action in material_menu.actions() if action.text() == title)

                self.assertFalse(material_action("Clear material color").isEnabled())
                window.render_controls.set_material_color("#fe3050")
                self.assertFalse(mapper.GetScalarVisibility())
                self.assertTrue(material_action("Clear material color").isEnabled())
                modes.setCurrentText("Coordinate colors (glossy)")
                self.assertEqual(window.settings_color_mode.currentText(), "Coordinate colors (glossy)")
                self.assertTrue(window.color_axis.isEnabled())
                self.assertTrue(window.scaling.color_available())
                self.assertTrue(window.material_properties_button.isEnabled())
                self.assertFalse(material_action("Material color…").isEnabled())
                self.assertFalse(material_action("Clear material color").isEnabled())
                self.assertTrue(surface.canvas.material.enabled)
                self.assertEqual(surface.canvas.material.color, "#fe3050")
                normals = surface._surface_actor.mapper.dataset.GetPointData().GetNormals()
                self.assertIsNotNone(normals)
                self._edit_light(window.model_light_button, "Parallel headlight")
                self.assertFalse(surface.canvas.material.movable)
                for axis, field, limit in (("X", "X", 200.), ("Y", "Y", 300.), ("Z", "Value", 1000.)):
                    window.color_axis.setCurrentText(axis)
                    actor = surface._surface_actor
                    self.assertTrue(actor.GetProperty().GetLighting())
                    self.assertTrue(actor.mapper.GetScalarVisibility())
                    self.assertEqual(actor.mapper.GetArrayName(), field)
                    self.assertEqual(surface.canvas.scalar_bar.GetTitle(), axis)
                    self.assertEqual(actor.mapper.GetScalarRange(), (-limit, limit))
                    self.assertIs(actor.mapper.dataset.GetPointData().GetNormals(), normals)
                    self.assertNotIn("ModelRGB", actor.mapper.dataset.point_data)
                self.assertEqual(surface.canvas.material.source.value, "Parallel headlight")
                self._edit_light(window.light_properties_button, "Movable point light")
                window.color_axis.setCurrentText("X")
                self.assertEqual(surface.canvas.camera.GetPosition(), camera)
                menu = window.context_menus.view_menu(views.FigureView.SURFACE)
                actions = {action.text(): action for action in menu.findChildren(QtGui.QAction)}
                for title in ("Color map", "Color range…", "Color by which coordinate", "Light properties…"):
                    self.assertTrue(actions[title].isEnabled(), title)
                color_modes = next(item for item in menu.findChildren(QtWidgets.QMenu) if item.title() == "Color mode")
                self.assertEqual([a.text() for a in color_modes.actions()],
                                 [modes.itemText(i) for i in range(modes.count())])
                self.assertTrue(actions["Coordinate colors (glossy)"].isChecked())
                actions["Coordinate colors"].trigger()
                self.assertEqual(modes.currentText(), "Coordinate colors")
                modes.setCurrentText("Original colors (unlit)")
                self.assertEqual(window.settings_color_mode.currentText(), "Original colors (unlit)")
                self.assertFalse(window.color_lock_button.isVisible())
                self.assertFalse(surface.coloring.glossy)
                self.assertFalse(window.color_axis.isEnabled())
                self.assertFalse(window.model_properties_button.isEnabled())
                self.assertFalse(surface.canvas.material.enabled)
                self.assertFalse(surface._surface_actor.GetProperty().GetLighting())
                self.assertEqual(surface._surface_actor.mapper.GetArrayName(), "ModelRGB")
                self.assertTrue(surface._surface_actor.mapper.GetScalarVisibility())
                self.assertIsNone(surface._color_limits)
                modes.setCurrentText("Glossy material")
                mapper = surface._surface_actor.mapper
                self.assertFalse(mapper.GetScalarVisibility())
                material_action("Clear material color").trigger()
                self.assertTrue(mapper.GetScalarVisibility())
                self.assertIsNone(surface.canvas.material.color)
                self.assertFalse(material_action("Clear material color").isEnabled())
                window.settings_color_mode.setCurrentText("Coordinate colors")
                self.assertEqual(modes.currentText(), "Coordinate colors")
                self.assertTrue(window.color_axis.isEnabled())
                self.assertEqual(surface.canvas.scalar_bar.GetTitle(), "X")
                window.color_range_lock.setChecked(False)
                for axis, limit in (("Y", 300.), ("Z", 1000.), ("X", 200.)):
                    window.color_axis.setCurrentText(axis)
                    self.assertEqual(surface._color_limits, (-limit, limit))
                window.mode.setCurrentIndex(window.mode.findData("matrix"))
                self._wait_until(ready)
                self.assertTrue(window.model_coloring.isHidden())
                self.assertTrue(window.settings_color_axis.isHidden())
                self.assertEqual(window.color_low.text(), "")
                self.assertEqual(window.color_high.text(), "")

                window.mode.setCurrentIndex(window.mode.findData("points"))
                self._wait_until(ready)
                window.open_path(PACKAGE / "test-matrixes" / "cloud_ball_hue.ply", append=True)
                self._wait_until(ready)
                window.multiple_matrix_mode.setChecked(True)
                window._set_entry_visible(window.entries[0], True)
                self._wait_until(ready)
                self.assertEqual(modes.itemText(0), "Solid colors")
                self.assertFalse(window.color_lock_button.isVisible())
                self.assertLess(modes.findText("Coordinate colors (glossy)"), 0)
                self.assertLess(window.settings_color_mode.findText("Coordinate colors (glossy)"), 0)
                modes.setCurrentText("Glossy material")
                self.assertEqual(len(surface.canvas.layers), 2)
                window.render_controls.set_material_color("#123456")
                active = window._entry()
                for actor, layer in surface.canvas.layers:
                    self.assertEqual(bool(actor.mapper.GetScalarVisibility()), layer.uid != active.uid)
                snapshot = window.comparison_snapshot(active)
                self.assertEqual(snapshot.members[0].surface_profile.coloring, "Glossy material")
                self.assertEqual(snapshot.members[0].surface_profile.material_color, "#123456")
                material_action("Clear material color").trigger()
                for actor, layer in surface.canvas.layers:
                    self.assertTrue(actor.mapper.GetScalarVisibility())
                    self.assertEqual(actor.mapper.GetArrayName(), "ModelRGB")
                modes.setCurrentText("Original colors (unlit)")
                self.assertFalse(surface.canvas.material.enabled)
                for actor, layer in surface.canvas.layers:
                    self.assertFalse(actor.GetProperty().GetLighting())
                    self.assertEqual(actor.mapper.GetArrayName(), "ModelRGB")
            finally:
                window.close()
                app.processEvents()

    def test_surface_patch_preview(self) -> None:
        """Build mixed triangles and vertices once, preserving the camera and source RGB."""
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            views = import_module("personal_matrix_viewer.views.figure_export")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)
        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)):
            path = Path(directory) / "scan.ply"
            path.write_text("ply\nformat ascii 1.0\nelement vertex 101\nproperty float x\nproperty float y\n"
                            "property float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\n"
                            "end_header\n" + "".join(f"{x} {y} 0 30 100 80\n" for x in range(10) for y in range(10))
                            + "12 12 6 255 0 0\n", encoding="ascii")
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            try:
                window.open_path(path)
                self._wait_until(lambda: window.frame is not None and not window._jobs and not window._rebuild.isActive())
                surface = window.surface_view
                menu = window.context_menus.view_menu(views.FigureView.SURFACE)
                appearance = next(m for m in menu.findChildren(QtWidgets.QMenu) if m.title() == "Appearance")
                action = next(a for a in appearance.actions() if a.text().startswith("Surface patches"))
                self.assertFalse(action.isChecked())
                self.assertTrue(window.patch_enabled.isVisible())
                self.assertFalse(window.patch_enabled.isChecked())
                camera = surface.canvas.camera.GetPosition()
                progress = window.task_progress
                previous_cursor = window.cursor().shape()
                advances: list[int] = []
                progress.bar.valueChanged.connect(advances.append)
                self.assertTrue(progress.isHidden())
                action.trigger()
                self.assertTrue(window.patch_enabled.isChecked())
                self.assertFalse(window.patch_enabled.isEnabled())
                self.assertFalse(window.patch_settings.isEnabled())
                self.assertTrue(progress.isVisible())
                self.assertEqual(window.cursor().shape(), QtCore.Qt.CursorShape.BusyCursor)
                self._wait_until(lambda: not surface._sampling_busy)
                self.assertTrue(progress.isHidden())
                self.assertEqual(advances, [0, 100, 200, 300, 400])
                advances.clear()
                self.assertEqual(window.cursor().shape(), previous_cursor)
                self.assertTrue(window.patch_enabled.isEnabled())
                self.assertEqual(surface.canvas.camera.GetPosition(), camera)
                mesh = surface._surface_actor.mapper.dataset
                self.assertEqual(mesh.GetNumberOfPolys(), 162)
                self.assertEqual(mesh.n_verts, 1)
                np.testing.assert_array_equal(mesh.point_data["ModelRGB"], window.document.vertex_colors)
                self.assertFalse(window.frame.surface.faces.size)
                cached = surface._sampled_surface(window.frame)
                normals = mesh.GetPointData().GetNormals()
                self.assertIsNotNone(normals)
                window.patch_enabled.click()
                self.assertIs(surface._sampled_surface(window.frame), window.frame.surface)
                window.patch_enabled.click()
                self.assertIs(surface._sampled_surface(window.frame), cached)
                self.assertFalse(surface._sampling_busy)
                self.assertTrue(progress.isHidden())
                self.assertFalse(advances)
                self.assertIs(surface._surface_actor.mapper.dataset.GetPointData().GetNormals(), normals)
                surface.canvas.camera.Zoom(4)
                surface._refine_sampling()
                self.assertFalse(surface._sampling_busy)
                window.model_color_mode.setCurrentText("Original colors (unlit)")
                self.assertIs(surface._sampled_surface(window.frame), cached)
                dialogs = import_module("personal_matrix_viewer.dialogs.patch_dialog")

                def adjust(dialog: QtWidgets.QDialog) -> int:
                    assert isinstance(dialog, dialogs.PatchDialog)
                    dialog.projected.setValue(1.2)
                    dialog.projection.setCurrentText("XY")
                    return QtWidgets.QDialog.DialogCode.Accepted

                def reset(dialog: QtWidgets.QDialog) -> int:
                    assert isinstance(dialog, dialogs.PatchDialog)
                    self.assertEqual(dialog.projected.value(), 1.2)
                    dialog.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.RestoreDefaults).click()
                    self.assertEqual(dialog.settings(), dialogs.PatchSettings())
                    return QtWidgets.QDialog.DialogCode.Rejected

                with patch.object(dialogs.PatchDialog, "exec", adjust):
                    window.patch_settings.click()
                self._wait_until(lambda: not surface._sampling_busy)
                self.assertEqual(surface._surface_actor.mapper.dataset.n_verts, 101)
                with patch.object(dialogs.PatchDialog, "exec", reset):
                    next(a for a in appearance.actions() if a.text() == window.patch_settings.text()).trigger()
                self.assertEqual(surface.patch_options.projected, 1.2)
                window.patch_enabled.click()
                self.assertEqual(surface._surface_actor.mapper.dataset.n_verts, 101)
                self.assertFalse(surface.cloud_patches)
                surface.set_patch_options(dialogs.PatchSettings())
                window.patch_enabled.click()
                window.patch_enabled.click()
                self._wait_until(lambda: not surface._sampling_busy)
                self.assertTrue(window.patch_enabled.isChecked())
                self.assertEqual(len(window.frame.patch_cache), 1)
                self.assertEqual(surface._surface_actor.mapper.dataset.GetNumberOfPolys(), 162)
                cached = surface._sampled_surface(window.frame)
                first = window._entry()
                window.open_path(PACKAGE / "test-matrixes" / "cloud_ball_hue.ply", append=True)
                self._wait_until(lambda: not window._jobs and not window._rebuild.isActive())
                self.assertFalse(window.patch_enabled.isChecked())
                self.assertFalse(window.frame.patch_cache)
                window._activate(first, exclusive=True)
                window.patch_enabled.click()
                self.assertFalse(surface._sampling_busy)
                self.assertIs(surface._sampled_surface(window.frame), cached)
                window.patch_enabled.click()
                exports = import_module("personal_matrix_viewer.formats.exporting")
                window.export_format.setCurrentText("CSV")
                menu = window.context_menus.matrix_menu(window._entry())
                export = next(item for item in menu.findChildren(QtWidgets.QMenu) if item.title() == "Export")
                with patch.object(window.export_dialog, "exec"):
                    next(a for a in export.actions() if a.text().startswith("Surface patches")).trigger()
                self.assertEqual(window.export_target.currentData(), exports.ExportTarget.PATCHES)
                self.assertEqual(window.export_format.currentData(), exports.ExportFormat.PLY)
                self.assertIn("162 triangles", window.export_hint.text())
                self.assertFalse(window.export_form.isRowVisible(window.export_xy))
                self.assertFalse(window.export_form.isRowVisible(window.export_z))
                self.assertTrue(window.export_save.isEnabled())
                output = Path(directory) / "surface.ply"
                with patch.object(window, "_choose_export_files", return_value=((output, exports.ExportFormat.PLY),)):
                    window._save_export()
                self._wait_until(lambda: not window._jobs and not window._export_busy)
                self.assertTrue(output.exists())
                window.patch_enabled.click()
                with patch("personal_matrix_viewer.views.surface_view.patch_surface", side_effect=ValueError("bad data")):
                    surface.set_patch_options(dialogs.PatchSettings(neighbors=11))
                    self._wait_until(lambda: not surface._sampling_busy)
                self.assertTrue(progress.isHidden())
                self.assertFalse(window.patch_enabled.isChecked())
                self.assertTrue(window.patch_enabled.isEnabled())
                self.assertEqual(window.cursor().shape(), previous_cursor)
                self.assertIn("bad data", surface.resolution.text())
                with patch.object(module, "choose_ply_geometry", return_value=(module.PlyAction.GEOMETRY, False)), \
                        patch.object(QtWidgets.QMessageBox, "warning") as warning:
                    window.open_path(output)
                    self._wait_until(lambda: not window._jobs and not window._rebuild.isActive())
                    warning.assert_not_called()
                self.assertEqual(window._entry().opening_mode.value, "3D model")
                np.testing.assert_array_equal(window.frame.surface.faces, cached.faces)
                np.testing.assert_array_equal(window.frame.surface.verts, cached.verts)
            finally:
                window.close()
                app.processEvents()

    def test_batch_file_progress(self) -> None:
        """A failed file still advances the status bar and the next batch starts fresh."""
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
                progress = window.task_progress
                samples = PACKAGE / "test-matrixes"
                changes: list[int] = []
                progress.bar.valueChanged.connect(changes.append)
                with patch.object(QtWidgets.QMessageBox, "warning") as warning:
                    window.open_paths([samples / "signal_wave_a.npy", Path(directory) / "missing.npy",
                                       samples / "matrix_surface_a.npy"])
                    self.assertTrue(progress.isVisible())
                    self.assertEqual(progress.bar.maximum(), 3)
                    self._wait_until(lambda: not window._jobs and not window._rebuild.isActive())
                    self.assertTrue(warning.called)
                self.assertEqual(changes, [0, 1, 2])
                self.assertEqual(len(window.entries), 2)
                self.assertTrue(progress.isHidden())
                window.open_path(samples / "cloud_ball_hue.ply")
                self.assertTrue(progress.isHidden())
                self._wait_until(lambda: not window._jobs and not window._rebuild.isActive())
            finally:
                window.close()
                app.processEvents()

    def test_auto_ticks_belong_to_one_matrix_and_view(self) -> None:
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            scaling = import_module("personal_matrix_viewer.application.view_scaling")
            view = scaling.FigureView
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)
        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)):
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            controller = window.scaling

            def ready() -> bool:
                return window.frame is not None and not window._jobs and not window._rebuild.isActive()

            try:
                window.open_path(PACKAGE / "test-matrixes" / "matrix_surface_a.npy")
                self._wait_until(ready)
                first = window._entry()
                window.tabs.setCurrentIndex(0)
                menu = window.context_menus.view_menu(view.IMAGE)
                scale = next(item for item in menu.findChildren(QtWidgets.QMenu) if item.title() == "Scaling")
                automatic = next(action for action in scale.actions() if action.text() == "Auto-update ticks")
                self.assertTrue(automatic.isChecked())
                automatic.trigger()
                steps = first.tick_steps[view.IMAGE.value]
                self.assertTrue(all(step > 0 for step in steps))
                self.assertTrue(controller.auto_ticks(view.SIGNAL))
                self.assertTrue(controller.auto_ticks(view.SURFACE))
                controller.set_auto_ticks(view.SIGNAL, False)
                self.assertTrue(controller.auto_ticks(view.DERIVATIVE))
                window.tabs.setCurrentIndex(1)
                dialog = scaling.ScalingDialog(controller, view.SURFACE)
                self.assertTrue(dialog.auto_ticks.isChecked())
                dialog.auto_ticks.click()
                dialog.close()
                self.assertTrue(first.surface_ticks)
                window.open_path(PACKAGE / "test-matrixes" / "cloud_terraces_a.ply", append=True)
                self._wait_until(ready)
                self.assertTrue(all(controller.auto_ticks(item) for item in view))
                self.assertIsNone(window.surface_view._locked_ticks)
                window._activate(first, exclusive=True)
                self._wait_until(ready)
                self.assertEqual(window.surface_view._locked_ticks, first.surface_ticks)
                self.assertFalse(controller.auto_ticks(view.SIGNAL))
                self.assertEqual(tuple(a.current_step() for a in controller._plot_axes(view.IMAGE)), steps)
                controller.set_auto_ticks(view.IMAGE, True)
                self.assertTrue(controller.auto_ticks(view.IMAGE))
                self.assertFalse(controller.auto_ticks(view.SURFACE))
            finally:
                window.close()
                app.processEvents()

    def test_matrix_and_point_color_locks(self) -> None:
        """Value and XYZ locks expand independently and survive hidden color scales."""
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            views = import_module("personal_matrix_viewer.views.figure_export")
            scaling = import_module("personal_matrix_viewer.application.view_scaling")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)

        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)):
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            try:
                def ready() -> bool:
                    return window.frame is not None and not window._jobs and not window._rebuild.isActive()

                def colors() -> QtWidgets.QMenu:
                    view = views.FigureView.SURFACE if window.tabs.currentIndex() == 1 else views.FigureView.IMAGE
                    menu = window.context_menus.view_menu(view)
                    return next(item for item in menu.findChildren(QtWidgets.QMenu) if item.title() == "Color / color range")

                window.open_path(PACKAGE / "test-matrixes" / "cloud_terraces_a.ply")
                self._wait_until(ready)
                cloud = window._entry()
                button = window.color_lock_button
                self.assertEqual(button.iconText(), "Lock color range")
                self.assertFalse(button.isVisible())
                window.model_color_mode.setCurrentText("Coordinate colors")
                self.assertTrue(button.isVisible())
                self.assertFalse(button.isChecked())
                window.model_color_mode.setCurrentText("Glossy material")
                self.assertFalse(button.isVisible())
                self.assertTrue(window.display_box.isHidden())
                items = {a.text(): a for a in colors().actions()}
                self.assertNotIn("Lock color range", items)
                self.assertTrue(items["Share color settings"].isChecked())
                items["Share color settings"].trigger()
                window.model_color_mode.setCurrentText("Coordinate colors")
                self.assertTrue(button.isVisible())
                next(a for a in colors().actions() if a.text() == "Lock color range").trigger()
                self.assertTrue(button.isChecked())
                window.scaling.set_color_range(-1000., 1000.)
                window.scaling.set_color_range(None, None)
                for axis in ("X", "Y"):
                    window.color_axis.setCurrentText(axis)
                    self.assertFalse(button.isChecked())
                window.color_axis.setCurrentText("Z")
                self.assertTrue(button.isChecked())
                self.assertEqual(window.surface_view._color_limits, (-1000., 1000.))

                window.open_path(PACKAGE / "test-matrixes" / "matrix_surface_a.npy", append=True)
                self._wait_until(ready)
                window.tabs.setCurrentIndex(0)
                self.assertFalse(button.isChecked())
                button.trigger()
                self.assertEqual(window.image_view._levels, window.frame.color_limits(window.active_color_axis))
                self.assertTrue(next(a for a in colors().actions() if a.text() == "Lock color range").isChecked())
                window.tabs.setCurrentIndex(1)
                modes = next(item for item in colors().findChildren(QtWidgets.QMenu) if item.title() == "Color mode")
                next(a for a in modes.actions() if a.text() == "Glossy material").trigger()
                self.assertFalse(button.isVisible())
                self.assertNotIn("Lock color range", [a.text() for a in colors().actions()])
                dialog = scaling.ScalingDialog(window.scaling, views.FigureView.SURFACE)
                self.assertTrue(dialog.color_box.isHidden())
                dialog.close()
                image_dialog = scaling.ScalingDialog(window.scaling, views.FigureView.IMAGE)
                self.assertFalse(image_dialog.color_box.isHidden())
                image_dialog.color_minimum.setText("-20")
                image_dialog.color_maximum.setText("20")
                image_dialog.apply_colors.click()
                self.assertEqual(window.image_view._levels, (-20., 20.))
                image_dialog.close()
                window.tabs.setCurrentIndex(0)
                self.assertTrue(button.isVisible() and button.isChecked())
                button.trigger()
                window._activate(cloud, exclusive=True)
                self._wait_until(ready)
                self.assertTrue(button.isChecked())
                self.assertEqual(window.surface_view._color_limits, (-1000., 1000.))
                self.assertFalse(next(a for a in colors().actions() if a.text() == "Share color settings").isChecked())
            finally:
                window.close()
                app.processEvents()
            reopened = module.WorkspaceWindow()
            try:
                self.assertEqual(reopened.color_range_locks, {scaling.Axis.Z: None})
            finally:
                reopened.close()
                app.processEvents()

    def test_interpretation_defaults_and_colored_table_workflow(self) -> None:
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            model = import_module("personal_matrix_viewer.core.data_model")
            colors = import_module("personal_matrix_viewer.core.point_table").PointColorRange
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)

        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)):
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            try:
                path = fixture_directory("unit-files/point-tables") / "table.npy"
                modes = module.ViewMode
                for width in (2, 3, 4, 6):
                    doc = module.Document(path, np.zeros((10, width)))
                    dialog = module.InterpretationDialog(window, doc, module.table_layouts(doc))
                    self.assertEqual(dialog.selection().mode, modes.POINTS if width == 3 else modes.MATRIX)
                    self.assertEqual(dialog.color_form.isRowVisible(dialog.color_range), width in (4, 6))
                    dialog.columns.click()
                    self.assertEqual(dialog.selection().mode, modes.XY if width == 2 else modes.POINTS)
                    dialog.deleteLater()
                doc = module.Document(path, np.zeros((3, 6)))
                dialog = module.InterpretationDialog(window, doc, module.table_layouts(doc))
                self.assertTrue(dialog.matrix.isChecked())
                dialog.rows.click()
                self.assertEqual(dialog.selection().coordinate_axis, 0)
                rows_frame = model.prepare_frame(doc, dialog.selection(), model.Limits(), 0)
                self.assertEqual(rows_frame.point_coordinates.shape, (6, 3))
                self.assertIsNone(rows_frame.vertex_colors)
                self.assertFalse(dialog.color_range.isEnabled())
                dialog.deleteLater()
                with patch.object(module.InterpretationDialog, "exec", return_value=QtWidgets.QDialog.DialogCode.Rejected):
                    self.assertIsNone(window._opening_selection(doc))
                    self.assertEqual(window._opening_selection(doc, modes.POINTS).coordinate_axis, 1)
                values = np.column_stack((np.arange(24).reshape(8, 3), np.ones((8, 3))))
                np.save(path, values)

                def choose(dialog: QtWidgets.QDialog) -> int:
                    assert isinstance(dialog, module.InterpretationDialog)
                    dialog.columns.click()
                    dialog.color_range.setCurrentText(colors.BYTE)
                    dialog.apply_matching.setChecked(True)
                    return QtWidgets.QDialog.DialogCode.Accepted

                def ready() -> bool:
                    return window.frame is not None and not window._jobs and not window._rebuild.isActive()

                with patch.object(module.InterpretationDialog, "exec", choose):
                    window.open_path(path)
                    self._wait_until(ready)
                self.assertEqual(window.frame_selection.mode, modes.POINTS)
                np.testing.assert_array_equal(window.frame.surface.colors, values[:, 3:])
                self.assertEqual(window.point_color_range.currentText(), colors.BYTE)
                self.assertTrue(window.point_color_range.isVisible())
                self.assertGreater(window.point_color_range.y(), window.viewer_controls_swap.geometry().bottom())
                with patch.object(module.InterpretationDialog, "exec", side_effect=AssertionError("Repeated prompt")):
                    same = window._opening_selection(module.Document(path, np.ones((35, 6))))
                    self.assertEqual(same.point_color_range, colors.BYTE)
                window.point_color_range.setCurrentText(colors.UNIT)
                self._wait_until(ready)
                np.testing.assert_array_equal(window.frame.surface.colors, np.full((8, 3), 255))
                self.assertEqual(window.export_format.currentText(), "PLY")
                self.assertEqual(window.export_scope.currentText(), "Selected point cloud")
                self.assertEqual(window.export_target.currentText(), "Current point cloud")
                self.assertIn("8 points", window.export_dialog.source_info.text())
                self.assertEqual(window.export_format.findText("PNG"), -1)
                menu = window.context_menus.matrix_menu(window._entry())
                export = next(item for item in menu.findChildren(QtWidgets.QMenu) if item.title() == "Export")
                self.assertIn("Point cloud…", [a.text() for a in export.actions()])
                original = next(a for a in export.actions() if a.text() == "Original point cloud…")
                with patch.object(window.export_dialog, "exec") as show:
                    original.trigger()
                    show.assert_called_once()
                self.assertEqual(window.export_target.currentText(), "Original point cloud")
                self.assertFalse(window.export_xy.isEnabled())
                self.assertTrue(window.export_form.isRowVisible(window.export_ply_colors))
                window.export_format.setCurrentText("CSV")
                self.assertTrue(window.export_form.isRowVisible(window.export_layout))
                window.mode.setCurrentIndex(window.mode.findData(modes.MATRIX.value))
                self._wait_until(ready)
                np.testing.assert_array_equal(window.frame.scalar, values)
                self.assertEqual(window.export_format.currentText(), "NPY")
                self.assertEqual(window.export_layout.currentText(), "Array (keep shape)")
                self.assertGreaterEqual(window.export_format.findText("PNG"), 0)
                self.assertEqual(window.export_scope.currentText(), "Selected matrix")
                self.assertEqual(window.export_target.currentText(), "Original source matrix")
                menu = window.context_menus.matrix_menu(window._entry())
                export = next(item for item in menu.findChildren(QtWidgets.QMenu) if item.title() == "Export")
                self.assertIn("Matrix…", [a.text() for a in export.actions()])
                self.assertFalse(window.point_color_range.isVisible())
                window.mode.setCurrentIndex(window.mode.findData(modes.POINTS.value))
                self._wait_until(ready)
                self.assertEqual(window.export_format.currentText(), "CSV")
                self.assertTrue(window.frame.surface.has_model_colors)
                self.assertEqual(window.point_color_range.currentText(), colors.UNIT)
                window.model_color_mode.setCurrentText("Original colors (unlit)")
                self.assertEqual(window.model_color_mode.currentText(), "Original colors (unlit)")
                remove = next(a for a in window.fourier_button.menu().actions() if a.text() == "Remove model colors")
                with patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.StandardButton.Yes):
                    remove.trigger()
                self._wait_until(ready)
                np.testing.assert_array_equal(window.document.array, values[:, :3])
                self.assertFalse(window.frame.surface.has_model_colors)
                self.assertTrue(window.coordinate_options_row.isEmpty())

                gray = Path(directory) / "gray.csv"
                np.savetxt(gray, values[:3, :4], delimiter=",")
                with (patch.object(module.ImportDialog, "exec", return_value=QtWidgets.QDialog.DialogCode.Accepted),
                      patch.object(module.InterpretationDialog, "exec", choose)):
                    window.open_path(gray, append=True)
                    self._wait_until(ready)
                self.assertTrue(window.coordinate_axis.isVisible())
                self.assertTrue(window.point_color_range.isVisible())
                self.assertEqual(window.point_color_range_label.text(), "Gray")
                self.assertGreater(window.coordinate_axis.y(), window.viewer_controls_swap.geometry().bottom())
                self.assertEqual(window.coordinate_axis.y(), window.point_color_range.y())
                self.assertLess(window.coordinate_axis.geometry().right(), window.point_color_range_label.x())
                window.coordinate_axis.setCurrentIndex(window.coordinate_axis.findData(0))
                self._wait_until(ready)
                self.assertTrue(window.coordinate_axis.isVisible())
                self.assertTrue(window.point_color_range.isHidden())
                self.assertTrue(window.point_color_range_label.isHidden())
            finally:
                window.close()
                app.processEvents()

    def test_ply_geometry_export_and_remove_model_colors(self) -> None:
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            exports = import_module("personal_matrix_viewer.formats.exporting")
            scopes = import_module("personal_matrix_viewer.formats.workspace_export").ExportScope
            loader = import_module("personal_matrix_viewer.formats.document_loader")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)

        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)), \
                patch.object(module, "choose_ply_geometry", return_value=(module.PlyAction.GEOMETRY, False)):
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            try:
                def ready() -> bool:
                    return window.frame is not None and not window._jobs and not window._rebuild.isActive()

                window.open_path(PACKAGE / "test-matrixes" / "mesh_torus_hue.ply")
                self._wait_until(ready)
                source = window.document
                self.assertTrue(window.export_ply_colors.isChecked())
                self.assertEqual(window.export_format.currentText(), "PLY")
                self.assertFalse(window.export_form.isRowVisible(window.export_layout))
                self.assertTrue(window.export_form.isRowVisible(window.export_ply_precision))
                self.assertIn("faces", window.export_dialog.source_info.text())
                menu = window.context_menus.matrix_menu(window._entry())
                export = next(item for item in menu.findChildren(QtWidgets.QMenu) if item.title() == "Export")
                actions = [a.text() for a in export.actions()]
                for name in ("Active 3D model", "3D model…", "Original 3D model…", "All source arrays as…"):
                    self.assertIn(name, actions)
                self.assertNotIn("Matrix…", actions)
                with patch.object(window.export_dialog, "exec") as show:
                    next(a for a in export.actions() if a.text() == "Original 3D model…").trigger()
                    self.assertEqual(window.export_target.currentData(), exports.ExportTarget.ORIGINAL)
                    next(a for a in export.actions() if a.text() == "3D model…").trigger()
                    self.assertEqual(window.export_target.currentData(), exports.ExportTarget.RESULT)
                    self.assertEqual(show.call_count, 2)
                self.assertEqual(window.export_ply_precision.currentText(), exports.PlyPrecision.AUTO)
                for scope, colors, dtype in ((scopes.SELECTED, True, "float32"), (scopes.VISIBLE, False, "float64")):
                    window.export_scope.setCurrentIndex(window.export_scope.findData(scope))
                    self.assertEqual(window.export_scope.currentData(), scope)
                    self.assertIn("3D model", window.export_scope.currentText())
                    self.assertIn("3D model", window.export_dialog.windowTitle())
                    self.assertNotIn("matri", window.export_hint.text().lower())
                    window.export_format.setCurrentText("PLY")
                    self.assertTrue(window.export_form.isRowVisible(window.export_ply_precision))
                    window.export_ply_precision.setCurrentText(dtype)
                    self.assertTrue(window.export_form.isRowVisible(window.export_ply_colors))
                    window.export_ply_colors.setChecked(colors)
                    path = Path(directory) / f"mesh-{colors}.ply"
                    with patch.object(window, "_choose_export_files", return_value=((path, exports.ExportFormat.PLY),)) as save:
                        window._save_export()
                        self.assertIn("3D model", save.call_args.args[2])
                    self._wait_until(lambda: not window._jobs and not window._export_busy)
                    saved = loader.load_document(path, ply_vertices_only=False)
                    self.assertEqual(saved.array.dtype, np.dtype(dtype))
                    np.testing.assert_array_equal(saved.array, source.array.astype(dtype))
                    np.testing.assert_array_equal(saved.topology.face_groups[0], source.topology.face_groups[0])
                    self.assertEqual(saved.has_model_colors, colors)
                action = next(a for a in window.fourier_button.menu().actions() if a.text() == "Remove model colors")
                self.assertTrue(action.isEnabled())
                with patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.StandardButton.Yes):
                    action.trigger()
                self._wait_until(ready)
                self.assertTrue(source.has_model_colors)
                self.assertFalse(window.document.has_model_colors)
                self.assertIs(window.document.topology.face_groups, source.topology.face_groups)
                self.assertFalse(action.isEnabled())
                self.assertLess(window.model_color_mode.findText("Original colors (unlit)"), 0)
            finally:
                window.close()
                app.processEvents()

    def test_glossy_face_edges_and_original_mesh_colors(self) -> None:
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            views = import_module("personal_matrix_viewer.views.figure_export")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)

        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)), \
                patch.object(module, "choose_ply_geometry", return_value=(module.PlyAction.GEOMETRY, False)):
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            try:
                def ready() -> bool:
                    return window.frame is not None and not window._jobs and not window._rebuild.isActive()

                surface = window.surface_view
                for filename, colored in (("mesh_torus_hue.ply", True), ("quad_with_edge.ply", False)):
                    window.open_path(PACKAGE / "test-matrixes" / filename, append=True)
                    self._wait_until(ready)
                    self.assertEqual(window.model_color_mode.findText("Original colors (unlit)") >= 0, colored)
                    self.assertTrue(window.model_edges.isVisible())
                    self.assertFalse(window.patch_enabled.isVisible())
                    self.assertFalse(window.patch_settings.isVisible())
                    self.assertTrue(window.model_edges.isEnabled())
                    self.assertEqual(window.model_color_mode.currentText(), "Glossy material")
                    window.model_color_mode.setCurrentText("Coordinate colors")
                    self.assertEqual(window.model_color_mode.currentText(), "Coordinate colors")
                    self.assertEqual(window.mesh_lines.isHidden(), window.frame.surface.lines.size == 0)
                    window.model_edges.setCurrentText("Black")
                    self.assertTrue(surface._surface_actor.GetProperty().GetEdgeVisibility())
                    window.face_edges.setCurrentText("Inverted")
                    window.color_axis.setCurrentText("X")
                    self.assertEqual(surface._surface_actor.mapper.GetArrayName(), "X")
                    self.assertEqual(surface.canvas.scalar_bar.GetTitle(), "X")
                    self.assertEqual(window.model_edges.currentText(), "Inverted")
                    self.assertGreater(surface._surface_actor.GetShaderProperty().GetNumberOfShaderReplacements(), 0)
                    window.settings_color_mode.setCurrentText("Coordinate colors (glossy)")
                    self.assertEqual(window.model_color_mode.currentText(), "Coordinate colors (glossy)")
                    actor = surface._surface_actor
                    self.assertTrue(actor.GetProperty().GetLighting())
                    self.assertTrue(actor.GetProperty().GetEdgeVisibility())
                    self.assertEqual(actor.mapper.GetArrayName(), "X")
                    self.assertEqual(surface.canvas.scalar_bar.GetTitle(), "X")
                    np.testing.assert_allclose(actor.mapper.dataset.active_scalars, actor.mapper.dataset.points[:, 0])
                    window.settings_color_mode.setCurrentText("Coordinate colors")
                    if not window.mesh_lines.isHidden():
                        window.mesh_lines.setChecked(False)
                        self.assertEqual(surface._surface_actor.mapper.dataset.n_lines, 0)
                        self.assertTrue(surface._surface_actor.GetProperty().GetEdgeVisibility())
                        window.mesh_lines.setChecked(True)
                    window.model_edges.setCurrentText("Off")
                    self.assertFalse(surface._surface_actor.GetProperty().GetEdgeVisibility())
                    if colored:
                        window.settings_color_mode.setCurrentText("Original colors (unlit)")
                        self.assertEqual(window.model_color_mode.currentText(), "Original colors (unlit)")
                        self.assertEqual(surface._surface_actor.mapper.GetArrayName(), "ModelRGB")
                        self.assertFalse(surface._surface_actor.GetProperty().GetLighting())
                        self.assertTrue(window.model_edges.isEnabled())
                        window.face_edges.setCurrentText("Black")
                        self.assertTrue(surface._surface_actor.GetProperty().GetEdgeVisibility())
                        self.assertFalse(surface._surface_actor.GetProperty().GetLighting())
                        window.model_edges.setCurrentText("Off")
                    window.model_color_mode.setCurrentText("Glossy material")
                    self.assertTrue(window.model_edges.isEnabled())
                    self.assertFalse(surface._surface_actor.GetProperty().GetEdgeVisibility())
                    window.model_edges.setCurrentText("Black")
                    self.assertEqual(window.face_edges.currentText(), "Black")
                    prop = surface._surface_actor.GetProperty()
                    self.assertTrue(prop.GetEdgeVisibility())
                    self.assertTrue(prop.GetLighting())
                    self.assertEqual(prop.GetEdgeColor(), (0., 0., 0.))
                    menu = window.context_menus.view_menu(views.FigureView.SURFACE)
                    edges = next(item for item in menu.findChildren(QtWidgets.QMenu)
                                 if item.title() == "Face edges")
                    next(a for a in edges.actions() if a.text() == "Inverted").trigger()
                    self.assertEqual(window.model_edges.currentText(), "Inverted")
                    self.assertTrue(surface._surface_actor.GetProperty().GetEdgeVisibility())
                    self.assertGreater(surface._surface_actor.GetShaderProperty().GetNumberOfShaderReplacements(), 0)
                    if colored:
                        window.model_color_mode.setCurrentText("Original colors (unlit)")
                        self.assertEqual(window.model_edges.currentText(), "Inverted")
                        self.assertTrue(surface._surface_actor.GetProperty().GetEdgeVisibility())
                        self.assertFalse(surface._surface_actor.GetProperty().GetLighting())
                        self.assertGreater(surface._surface_actor.GetShaderProperty().GetNumberOfShaderReplacements(), 0)
                    window.surface_style.setCurrentText("Points")
                    self.assertFalse(window.model_edges.isEnabled())
                    window.surface_style.setCurrentText("Surface")
                    self.assertTrue(window.model_edges.isEnabled())
                window.face_edges.setCurrentText("Off")
                self.assertFalse(surface._surface_actor.GetProperty().GetEdgeVisibility())
                window._show_only(window.entries[0])
                self._wait_until(ready)
                self.assertEqual(window.model_edges.currentText(), "Inverted")
                self.assertTrue(surface._surface_actor.GetProperty().GetEdgeVisibility())
            finally:
                window.close()
                app.processEvents()

    def test_image_dialog_float_alpha_and_channel_choices(self) -> None:
        """Opening the actual modal keeps alpha in PNG and allows BMP for a single channel."""
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            dialogs = import_module("personal_matrix_viewer.dialogs.image_export_dialog")
            exports = import_module("personal_matrix_viewer.formats.exporting")
            model = import_module("personal_matrix_viewer.core.data_model")
            loader = import_module("personal_matrix_viewer.formats.document_loader")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)
        parent = QtWidgets.QWidget()
        dialog = dialogs.ImageExportDialog(parent)
        try:
            image = loader.load_document(PACKAGE / "test-matrixes" / "image_rgba8_b.png").image_source
            source = model.ImageSource(image.pixels.astype(np.float32) / 255, image.channels, image.metadata)
            options = exports.ExportOptions(target=exports.ExportTarget.ORIGINAL)
            dialog.configure(source, "RGBA.tiff", "R", options, exports.ExportFormat.PNG)
            dialog.range_selector.setCurrentText("Custom")
            dialog.depth_selector.setCurrentText(exports.ImageDepth.UINT16)
            QtCore.QTimer.singleShot(50, dialog.reject)
            dialog.exec()
            self.assertTrue(dialog.lower_input.geometry().isValid())
            self.assertTrue(dialog.upper_input.geometry().isValid())
            self.assertEqual(dialog.format_selector.count(), 1)
            self.assertTrue(dialog.capture().options.preserve_channels)
            dialog.data_selector.setCurrentIndex(1)
            self.assertEqual(dialog.format_selector.count(), 2)
            dialog.format_selector.setCurrentText("BMP")
            dialog.apply_crop.setChecked(True)
            choice = dialog.capture()
            self.assertEqual(choice.depth, exports.ImageDepth.UINT8)
            self.assertFalse(choice.options.preserve_channels)
            self.assertTrue(choice.options.crop_xy)
            dialog.data_selector.setCurrentIndex(0)
            self.assertEqual(dialog.capture().format, exports.ExportFormat.PNG)
            self.assertEqual(dialog.capture().depth, exports.ImageDepth.UINT16)
        finally:
            dialog.close()
            parent.close()
            app.processEvents()

    def test_image_png_menu_preserves_source_units(self) -> None:
        """Exercise the tree action, export controls and background writer together."""
        from PIL import Image

        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            exports = import_module("personal_matrix_viewer.formats.exporting")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)

        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)):
            for dtype, peak in ((np.uint8, 77), (np.float32, .5), (np.uint16, 17001)):
                source = Path(directory) / f"{dtype.__name__}.tiff"
                target = source.with_suffix(".png")
                Image.fromarray(np.full((4, 5), peak, dtype=dtype)).save(source)
                window = module.WorkspaceWindow()
                window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
                window.show()
                try:
                    window.open_path(source)
                    self._wait_until(lambda: window.frame is not None and not window._jobs and not window._rebuild.isActive())
                    menu = window.context_menus.matrix_menu(window._entry())
                    export = next(item for item in menu.findChildren(QtWidgets.QMenu) if item.title() == "Export")
                    action = next(a for a in export.actions() if a.text() == "Image…")
                    self.assertTrue(action.isEnabled())
                    dialog = window.image_export_dialog
                    with patch.object(dialog, "exec") as opened:
                        action.trigger()
                        opened.assert_called_once()
                    self.assertEqual(dialog.capture().options.target, exports.ExportTarget.ORIGINAL)
                    self.assertEqual(dialog.depth_selector.count(), 1 if dtype == np.uint8 else 2)
                    self.assertEqual(dialog.depth_selector.isEnabled(), dtype != np.uint8)
                    self.assertEqual(dialog.settings.isRowVisible(dialog.range_selector), dtype == np.float32)

                    def save(path: Path) -> np.ndarray:
                        format_ = dialog.capture().format
                        with patch.object(window, "_choose_export_destination", return_value=(path, format_)):
                            dialog.save_button.click()
                        self._wait_until(lambda: not window._jobs and not window._export_busy)
                        with Image.open(path) as saved:
                            return np.asarray(saved)

                    np.testing.assert_array_equal(save(target), np.full((4, 5), 128 if dtype == np.float32 else peak))
                    dialog.format_selector.setCurrentText("BMP")
                    self.assertEqual(dialog.depth_selector.count(), 1)
                    self.assertEqual(dialog.capture().depth, exports.ImageDepth.UINT8)
                    dialog.format_selector.setCurrentText("PNG")
                    if dtype == np.uint16:
                        self.assertEqual(dialog.capture().depth, exports.ImageDepth.UINT16)
                        dialog.depth_selector.setCurrentText(exports.ImageDepth.UINT8)
                        for name in ("BMP", "PNG"):
                            dialog.format_selector.setCurrentText(name)
                            self.assertEqual(dialog.capture().depth, exports.ImageDepth.UINT8)
                            data = save(source.with_name(f"reduced.{name.lower()}"))
                            self.assertEqual(data.dtype, np.uint8)
                            np.testing.assert_array_equal(data, np.full((4, 5), 66))
                    if dtype == np.float32:
                        dialog.depth_selector.setCurrentText(exports.ImageDepth.UINT16)
                        for index, high in enumerate((1, 255, 65535)):
                            dialog.range_selector.setCurrentIndex(index)
                            self.assertEqual(dialog.capture().input_range.upper, high)
                        dialog.range_selector.setCurrentText("Custom")
                        dialog.upper_input.setText("0")
                        self.assertFalse(dialog.save_button.isEnabled())
                        dialog.upper_input.setText("inf")
                        self.assertFalse(dialog.save_button.isEnabled())
                        dialog.lower_input.setText("-1e0")
                        dialog.upper_input.setText("1")
                        self.assertTrue(dialog.save_button.isEnabled())
                        data = save(source.with_name("custom.png"))
                        self.assertEqual(data.dtype, np.uint16)
                        np.testing.assert_array_equal(data, np.full((4, 5), 49151))
                        dialog.format_selector.setCurrentText("BMP")
                        self.assertEqual(dialog.capture().depth, exports.ImageDepth.UINT8)
                        dialog.format_selector.setCurrentText("PNG")
                        self.assertEqual(dialog.capture().depth, exports.ImageDepth.UINT16)
                        self.assertEqual(dialog.capture().input_range, exports.ImageRange(-1, 1))
                        window.export_format.setCurrentText("PNG")
                        with patch.object(dialog, "exec") as opened:
                            window.export_save.click()
                            opened.assert_called_once()
                finally:
                    window.close()
                    app.processEvents()

    def test_alpha_background_and_image_material_modes(self) -> None:
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            member = import_module("personal_matrix_viewer.core.data_model").ImageMember
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)

        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)):
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            try:
                def ready() -> bool:
                    return window.frame is not None and not window._jobs and not window._rebuild.isActive()

                def show(key: str) -> None:
                    window._show_only(next(entry for entry in window.entries if entry.image_key == key))
                    self._wait_until(ready)

                window.open_path(PACKAGE / "test-matrixes" / "image_rgba8_b.png")
                self._wait_until(ready)
                window.tabs.setCurrentIndex(1)
                show(member.RGBA_MEAN)
                self.assertTrue(window.alpha_background_button.isVisible())
                self.assertFalse(window.reset_alpha_background.isEnabled())
                white = window.frame.scalar.copy()
                pixels = window.document.image_source.pixels
                mean = pixels[..., :3].mean(axis=2)
                window._set_alpha_background((0, 0, 0))
                self._wait_until(ready)
                np.testing.assert_allclose(window.frame.scalar, mean * (pixels[..., 3] / 255))
                show(member.RGB_MEAN)
                self.assertFalse(window.alpha_background_button.isVisible())
                np.testing.assert_allclose(window.frame.scalar, mean)
                window.settings_color_mode.setCurrentText("Glossy color map")
                self.assertTrue(window.surface_view.canvas.material.enabled)
                self.assertTrue(window.surface_view._surface_actor.GetProperty().GetLighting())
                self.assertEqual(window.surface_view._surface_actor.mapper.GetArrayName(), "Value")
                self.assertEqual(window.surface_view.canvas.scalar_bar.GetTitle(), "Value")
                self.assertTrue(window.scaling.color_available())
                window.settings_color_mode.setCurrentText("Glossy material")
                self.assertTrue(window.surface_view.canvas.material.enabled)
                for key in (member.RGB_COLOR, member.RGBA_COLOR, member.MONO_COLOR):
                    show(key)
                    self.assertFalse(window.settings_color_mode.isEnabled())
                    self.assertEqual(window.settings_color_mode.currentIndex(), -1)
                    self.assertFalse(window.material_properties_button.isEnabled())
                    self.assertFalse(window.surface_view.canvas.material.enabled)
                    self.assertEqual(window.surface_view._surface_actor.mapper.GetArrayName(), "SourceColor")
                show(member.RED)
                self.assertTrue(window.settings_color_mode.isEnabled())
                window.model_color_mode.setCurrentText("Color map (unlit)")
                show(member.RGB_MEAN)
                self.assertEqual(window.settings_color_mode.currentText(), "Glossy material")
                self.assertTrue(window.material_properties_button.isEnabled())
                show(member.RGBA_MEAN)
                self.assertEqual(window.document.alpha_background, (0, 0, 0))
                window.reset_alpha_background.click()
                self._wait_until(ready)
                np.testing.assert_allclose(window.frame.scalar, white)

                rgba = next(entry for entry in window.entries if entry.image_key == member.RGBA_COLOR)
                window.multiple_matrix_mode.setChecked(True)
                window._set_entry_visible(rgba, True)
                self._wait_until(ready)
                window.settings_color_mode.setCurrentText("Glossy material")
                image = window.image_view._layer_items[rgba.uid].image
                np.testing.assert_array_equal(image, pixels)
                actor = next(actor for actor, layer in window.surface_view.canvas.layers if layer.uid == rgba.uid)
                self.assertEqual(actor.mapper.GetArrayName(), "SourceColor")
                self.assertFalse(actor.GetProperty().GetLighting())
            finally:
                window.close()
                app.processEvents()

    def test_switch_overlay_and_process_from_comparison(self) -> None:
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            views = import_module("personal_matrix_viewer.views.figure_export")
            operations = import_module("personal_matrix_viewer.processing.data_conversion")
            dialogs = import_module("personal_matrix_viewer.dialogs.data_conversion_dialog")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)

        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)):
            fixtures = fixture_directory("gui/window_workflow")
            first_path, second_path = (fixtures / name for name in ("first.npy", "second.npy"))
            samples = np.arange(-40., 40.).reshape(8, 10)
            np.save(first_path, samples)
            np.save(second_path, samples * 2)
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            try:
                def main_ready() -> bool:
                    return window.frame is not None and not window._jobs and not window._rebuild.isActive()

                mime = QtCore.QMimeData()
                mime.setUrls([QtCore.QUrl.fromLocalFile(str(path)) for path in (first_path, second_path)])
                args = (QtCore.Qt.DropAction.CopyAction, mime, QtCore.Qt.MouseButton.LeftButton,
                        QtCore.Qt.KeyboardModifier.NoModifier)
                for event in (QtGui.QDragEnterEvent(QtCore.QPoint(), *args), QtGui.QDropEvent(QtCore.QPointF(), *args)):
                    QtWidgets.QApplication.sendEvent(window.matrix_list.viewport(), event)
                    self.assertTrue(event.isAccepted())
                self._wait_until(main_ready)
                first, second = window.entries
                window._show_only(first)
                self._wait_until(main_ready)
                window.profile_index.setValue(3)
                window._show_only(second)
                self._wait_until(main_ready)
                window._show_only(first)
                self._wait_until(main_ready)
                self.assertEqual(window.profile_index.value(), 3)

                # Navigation snapshots copy the camera rather than sharing its mutable VTK state.
                view = window._current_channel_view()
                self.assertIsNot(view.navigation.camera, window.surface_view.canvas.camera)
                self.assertEqual(view.navigation.camera.GetPosition(), window.surface_view.canvas.camera.GetPosition())
                window.multiple_matrix_mode.setChecked(True)
                window._set_entry_visible(second, True)
                self._wait_until(main_ready)
                window.open_comparisons((first,))
                child, = window.comparisons
                self._wait_until(lambda: child.frame is not None and not child._jobs and not child._rebuild.isActive())
                self.assertIsNone(child.findChild(type(window.matrix_list)))
                self.assertIs(child._entry().document.array, first.document.array)
                self.assertIsNot(child._entry().settings, first.settings)
                self.assertTrue(first.visible and second.visible)

                # A tree-only merge action still shares its QAction with the Transform menu.
                tree_menu = window.context_menus.matrix_menu(first)
                merge = next(action for action in tree_menu.actions() if action.text().startswith("Image merge"))
                self.assertIn(merge, window.fourier_button.menu().actions())

                # Use the actual canvas action. Its nested dialog submits to the Qt worker pool.
                menu = child.context_menus.view_menu(views.FigureView.IMAGE)
                processing = next(action.menu() for action in menu.actions() if action.text() == "Process active matrix")
                assert processing is not None
                action = next(item for item in processing.actions() if item.text() == f"{operations.Conversion.ABSOLUTE.value}…")
                generated = []

                def submit() -> None:
                    dialog = app.activeModalWidget()
                    if isinstance(dialog, dialogs.DataConversionDialog):
                        QtCore.QTimer.singleShot(8000, dialog, dialog.reject)
                        dialog.result_name.setText("abs result")
                        generated.append(True)
                        dialog.generate.click()
                    elif isinstance(dialog, QtWidgets.QDialog):
                        dialog.reject()

                QtCore.QTimer.singleShot(0, submit)
                with patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.StandardButton.No):
                    action.trigger()
                self.assertTrue(generated)
                self.assertEqual(len(child.entries), 1)
                self.assertEqual(len(window.entries), 3)
                self.assertEqual(window.entries[-1].name, "abs result")
                np.testing.assert_array_equal(window.entries[-1].document.array, np.abs(samples))
                controller = import_module("personal_matrix_viewer.application.processing_controller")
                errors: list[str] = []

                def dismiss_error(dialog: QtWidgets.QDialog, _title: str, message: str) -> QtWidgets.QMessageBox.StandardButton:
                    errors.append(message)
                    dialog.reject()
                    return QtWidgets.QMessageBox.StandardButton.Ok

                with (patch.object(controller, "run_conversions", side_effect=ValueError("simulated conversion failure")),
                      patch.object(QtWidgets.QMessageBox, "warning", side_effect=dismiss_error)):
                    QtCore.QTimer.singleShot(0, submit)
                    action.trigger()
                self.assertEqual(len(errors), 1)
                self.assertIn("simulated conversion failure", errors[0])
                self.assertEqual(len(window.entries), 3)
                child.open_in_main()
                self.assertFalse(window.comparisons)
                self.assertIs(window._entry(), first)
            finally:
                window.close()
                window.deleteLater()
                QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
                app.processEvents()

    def test_raw_follows_tree_and_switches_only_geometry(self) -> None:
        with patch.dict(os.environ, QT_API="pyside6", PYQTGRAPH_QT_LIB="PySide6", QT_QPA_PLATFORM="offscreen"):
            module = import_module("personal_matrix_viewer.application.workspace_window")
            model = import_module("personal_matrix_viewer.core.data_model")
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)

        with TemporaryDirectory() as directory, patch.object(ConfigStore, "directory", return_value=Path(directory)), \
                patch.object(module, "choose_ply_geometry", return_value=(module.PlyAction.GEOMETRY, False)):
            window = module.WorkspaceWindow()
            window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            try:
                def ready() -> bool:
                    return window.frame is not None and not window._jobs and not window._rebuild.isActive()

                raw = window.raw_view
                combo = raw.geometry_combo
                table = raw.model
                for filename in ("quad_with_edge.ply", "cloud_ball_hue.ply", "image_rgba8_b.png"):
                    window.open_path(PACKAGE / "test-matrixes" / filename, append=True)
                    self._wait_until(ready)
                window.tabs.setCurrentWidget(raw)
                tree = window.matrix_list
                group = tree.topLevelItem(2)
                for member in (model.ImageMember.RED, model.ImageMember.GREEN):
                    channel = next(group.child(i) for i in range(group.childCount())
                                   if window._tree_entry(group.child(i)).image_key == member)
                    window._list_activated(channel)
                    self._wait_until(ready)
                    self.assertIs(raw.frame, window.frame)
                    self.assertEqual(window.document.key, member)
                    self.assertTrue(combo.isHidden() and raw.geometry_label.isHidden())
                    self.assertTrue(raw.hex_checkbox.isVisible())
                    self.assertFalse(raw.hex_checkbox.isChecked())
                    raw.hex_checkbox.setChecked(True)

                window._list_activated(tree.topLevelItem(1))
                self._wait_until(ready)
                self.assertIs(window.tabs.currentWidget(), raw)
                self.assertTrue(combo.isHidden() and raw.hex_checkbox.isHidden())
                self.assertEqual(table.columnCount(), 6)
                self.assertEqual(table.rowCount(), len(window.document.array))
                self.assertEqual(table.index(0, 3).data(), str(window.document.vertex_colors[0, 0]))

                window._list_activated(tree.topLevelItem(0))
                self._wait_until(ready)
                self.assertIs(window.tabs.currentWidget(), raw)
                self.assertTrue(combo.isVisible())
                self.assertEqual([combo.itemText(i) for i in range(combo.count())], ["Points", "Edges", "Faces"])
                self.assertEqual((table.rowCount(), table.columnCount()), (7, 3))
                original = window.frame
                combo.setCurrentText("Edges")
                self.assertEqual([table.index(0, i).data() for i in range(2)], ["4", "5"])
                self.assertEqual((raw.row.maximum(), raw.column.maximum()), (0, 1))
                combo.setCurrentText("Faces")
                self.assertEqual([table.index(0, i).data() for i in range(4)], ["0", "1", "2", "3"])
                raw.column.setValue(3)
                raw.form_go.click()
                self.assertEqual(raw.table.currentIndex().data(), "3")
                window._sync_raw_view()
                self.assertEqual(combo.currentText(), "Faces")
                self.assertIs(window.frame, original)
                window._remove_all()
                self.assertTrue(combo.isHidden() and raw.geometry_label.isHidden())
                self.assertEqual(table.rowCount(), 0)
            finally:
                window.close()
                app.processEvents()

    def test_raw_mixed_faces_and_cropped_point_ids(self) -> None:
        """Check sparse CAD colors and source IDs independently of rendered cell IDs."""
        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            assert isinstance(app, QtWidgets.QApplication)
            configure_qt_application(app)
        model = import_module("personal_matrix_viewer.core.data_model")
        widgets = import_module("personal_matrix_viewer.views.raw_view")
        points = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [2, 1, 1], [2, 0, 1]], dtype=float)
        mesh = model.MeshTopology(
            (np.array([[0, 1, 2], [1, 3, 4]]), np.array([[0, 1, 3, 2]])),
            np.array([[0, 1], [3, 4]]),
            np.array([[1, 2, 3, 255], [4, 5, 6, 255], [0, 0, 255, 0]], dtype=np.uint8),
            np.array([[7, 8, 9], [10, 11, 12]], dtype=np.uint8))
        document = model.Document(Path("mixed.step"), points, is_xyz_source=True, topology=mesh,
                                  vertex_colors=np.arange(15, dtype=np.uint8).reshape(5, 3))
        selection = model.default_selection(document)
        raw = widgets.RawDataView()
        table = raw.model

        def row(index: int) -> list[str]:
            return [table.index(index, column).data() for column in range(table.columnCount())]

        raw.set_frame(model.prepare_frame(document, selection, model.Limits(), 0))
        raw.geometry_combo.setCurrentText("Faces")
        self.assertEqual(row(0), ["0", "1", "2", "", "1", "2", "3"])
        self.assertEqual(row(2), ["0", "1", "3", "2", "", "", ""])
        crop = model.Crop(point_x=(1., None))
        raw.set_frame(model.prepare_frame(document, selection, model.Limits(upper=0), 0, crop))
        self.assertEqual(table.rowCount(), 1)
        self.assertEqual(row(0), ["1", "3", "4", "4", "5", "6"])
        raw.geometry_combo.setCurrentText("Edges")
        self.assertEqual(row(0), ["3", "4", "10", "11", "12"])
        raw.geometry_combo.setCurrentText("Points")
        self.assertEqual(table.source_row(1), 3)
        self.assertEqual(row(1)[3:], ["9", "10", "11"])

    def _wait_until(self, ready: Callable[[], bool]) -> None:
        deadline = monotonic() + 10
        while monotonic() < deadline:
            QtTest.QTest.qWait(20)
            if ready():
                return
        self.fail("Timed out while loading the current channel")
