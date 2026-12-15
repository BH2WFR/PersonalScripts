"""Bind the two 3D control panels and the canvas to a single rendering profile."""

from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING

from PySide6 import QtCore, QtGui, QtWidgets
from utils.qt_button_icons import ButtonIcon

from ..core.appearance import AppearancePage
from ..core.data_model import ViewMode
from ..core.render_style import FaceEdges, LightSource, MaterialProperties, SurfaceColoring, SurfaceStyle
from ..core.surface_profiles import SURFACE_DEFAULTS
from ..core.surface_state import SurfaceScene
from ..core.workspace import MatrixEntry
from ..dialogs.material_dialog import MaterialDialog, choose_material_color
from ..dialogs.light_dialog import LightDialog
from ..dialogs.patch_dialog import PatchDialog

if TYPE_CHECKING:
    from .channel_window import ChannelWindow


_HINTS = {
    SurfaceColoring.SCALAR: "Show unlit colors. Matrix surfaces use height and XYZ data uses the selected coordinate.",
    SurfaceColoring.SCALAR_GLOSSY: "Light the color map. The color bar shows colors before lighting.",
    SurfaceColoring.GLOSSY: "Light source colors or a uniform material with the selected light.",
    SurfaceColoring.ORIGINAL: "Show embedded point, edge and face colors without lighting or a material override.",
}


def _choices(scene: SurfaceScene) -> list[tuple[SurfaceColoring, str]]:
    matrix = scene.mode == ViewMode.MATRIX
    scalar = "Color map (unlit)" if matrix else SurfaceColoring.SCALAR.value
    choices = [(SurfaceColoring.SCALAR, "Solid colors" if scene.overlay else scalar)]
    if not scene.overlay:
        label = "Glossy color map" if matrix else SurfaceColoring.SCALAR_GLOSSY.value
        choices.append((SurfaceColoring.SCALAR_GLOSSY, label))
    choices.append((SurfaceColoring.GLOSSY, SurfaceColoring.GLOSSY.value))
    if scene.colored:
        choices.append((SurfaceColoring.ORIGINAL, SurfaceColoring.ORIGINAL.value))
    return choices


class SurfaceControls:
    """Synchronize the sidebar and settings dialog while keeping renderer updates incremental."""

    def __init__(self, window: "ChannelWindow") -> None:
        self.window = window
        self.view = window.surface_view
        self.state = window.surface_state
        self._choices: list[tuple[SurfaceColoring, str]] = []
        self._mode_boxes = (window.model_color_mode, window.settings_color_mode)
        self._edge_boxes = (window.model_edges, window.face_edges)
        window.patch_enabled.clicked.connect(self.view.set_cloud_patches)
        self.view.cloud_patches_changed.connect(window.patch_enabled.setChecked)
        self.view.patch_busy_changed.connect(window.patch_enabled.setDisabled)
        self.view.patch_busy_changed.connect(window.patch_settings.setDisabled)
        ButtonIcon.EDIT.apply_to(window.patch_settings)
        window.patch_settings.clicked.connect(self._choose_patches)
        for combo in self._mode_boxes:
            combo.currentIndexChanged.connect(partial(self._color_changed, combo))
        for combo in self._edge_boxes:
            combo.addItems([item.value for item in FaceEdges])
            combo.currentTextChanged.connect(self._edges_changed)
        for button in (window.material_properties_button, window.model_properties_button):
            ButtonIcon.EDIT.apply_to(button)
            button.clicked.connect(self._choose_properties)
        self._wires = False
        window.model_light_source.addItems([source.value for source in LightSource])
        window.model_light_source.currentTextChanged.connect(self._light_changed)
        for button in (window.light_properties_button, window.model_light_button):
            ButtonIcon.EDIT.apply_to(button)
            button.clicked.connect(self._choose_light)
        self._shininess = window.model_shininess_slider, window.model_shininess
        window.model_shininess.setKeyboardTracking(False)
        window.model_shininess.setToolTip(window.model_shininess_slider.toolTip())
        for control in self._shininess:
            control.setRange(1, 128)
            control.setValue(MaterialProperties().shininess)
            control.valueChanged.connect(self._shininess_changed)
        window.surface_background_button.clicked.connect(self._choose_background)
        window.reset_surface_background.clicked.connect(lambda: self.set_background(SURFACE_DEFAULTS[self.state.mode].background))
        window.mesh_lines.toggled.connect(self._lines_changed)
        window.parallel.toggled.connect(self._projection_changed)
        window.surface_style.currentIndexChanged.connect(self._style_changed)
        window.point_size.valueChanged.connect(self._style_changed)
        self.view.canvas.light_moved.connect(self._light_moved)

    def restore_style(self, entry: MatrixEntry) -> None:
        """Restore point size and rendering style without triggering a redraw."""
        window = self.window
        shared = window.appearance_locks[AppearancePage.SURFACE].isChecked()
        profile = self.state.effective(entry, shared=shared)
        with QtCore.QSignalBlocker(window.surface_style), QtCore.QSignalBlocker(window.point_size):
            window.surface_style.setCurrentText(profile.style.value)
            window.point_size.setValue(profile.point_size)

    def bind(self, shown: MatrixEntry | None, overlay: bool) -> None:
        """Stage the incoming profile before materializing the geometry."""
        profile = self.state.bind(shown, self.window.entries, overlay=overlay)
        scene = self.state.scene
        if profile is None or scene is None or shown is None:
            return
        self.view.apply_profile(profile, colored_lines=scene.colored_lines)
        self._sync_light_source(profile.light_source.value)
        self.window._surface_dirty = True
        self._background_buttons(profile.background)
        with QtCore.QSignalBlocker(self.window.parallel):
            self.window.parallel.setChecked(profile.parallel)
        if self.window._entry() is shown:
            self.restore_style(shown)
        choices = _choices(scene)
        if self._choices == choices:
            return
        self._choices = choices
        for combo in self._mode_boxes:
            with QtCore.QSignalBlocker(combo):
                combo.clear()
                for mode_id, text in choices:
                    combo.addItem(text, mode_id.value)
                    combo.setItemData(combo.count() - 1, _HINTS[mode_id], QtCore.Qt.ItemDataRole.ToolTipRole)

    def _redraw(self) -> None:
        self.window._surface_dirty = True
        self.window._refresh_surface()
        if not self.state.scene or not self.state.scene.overlay:
            self.window.view_settings.refresh()

    def _color_changed(self, combo: QtWidgets.QComboBox, _index: int) -> None:
        coloring = SurfaceColoring(combo.currentData())
        self.state.edit(lambda p: replace(p, coloring=coloring))
        self.view.set_coloring(coloring)
        self._redraw()

    def _sync_light_source(self, text: str) -> None:
        with QtCore.QSignalBlocker(self.window.model_light_source):
            self.window.model_light_source.setCurrentText(text)

    def _light_changed(self, text: str) -> None:
        source = LightSource(text)
        self.state.edit(lambda profile: replace(profile, light_source=source))
        self.view.set_light_source(source)

    def _choose_light(self) -> None:
        window = self.window
        parent = window.view_settings if window.view_settings.isVisible() else window
        dialog = LightDialog(parent, self.view)
        dialog.source.currentTextChanged.connect(self._sync_light_source)
        try:
            if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                light = self.view.canvas.material
                x, y, z = light.offset
                self.state.edit(lambda p: replace(p, light_source=light.source, light_levels=light.levels,
                                                  light_offset=(float(x), float(y), float(z))))
            else:
                dialog.restore()
                self._sync_light_source(self.view.canvas.material.source.value)
        finally:
            dialog.deleteLater()

    def _choose_patches(self) -> None:
        dialog = PatchDialog(self.window, self.view.patch_options)
        try:
            if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                self.view.set_patch_options(dialog.settings())
        finally:
            dialog.deleteLater()

    def _sync_shininess(self, value: int) -> None:
        for control in self._shininess:
            with QtCore.QSignalBlocker(control):
                control.setValue(value)

    def _shininess_changed(self, value: int) -> None:
        entry = self.window._entry()
        if entry is None or not entry.visible:
            return
        profile = entry.surface_profile
        self._finish_material(entry, replace(profile.material_properties, shininess=value), profile.material_color)

    def _light_moved(self) -> None:
        x, y, z = self.view.canvas.material.offset
        self.state.edit(lambda p: replace(p, light_offset=(float(x), float(y), float(z))))

    def _projection_changed(self, parallel: bool) -> None:
        self.state.edit(lambda p: replace(p, parallel=parallel))
        self.view.canvas.set_parallel_projection(parallel)

    def share_style(self) -> None:
        """Use the current point size and style when enabling the family lock."""
        style = SurfaceStyle(self.window.surface_style.currentText())
        mode = self.state.mode
        self.state.defaults[mode] = replace(self.state.defaults[mode], style=style, point_size=self.window.point_size.value())

    def _style_changed(self) -> None:
        window = self.window
        if window.appearance_locks[AppearancePage.SURFACE].isChecked():
            self.share_style()
        else:
            style = SurfaceStyle(window.surface_style.currentText())
            size = window.point_size.value()
            self.state.edit(lambda p: replace(p, style=style, point_size=size), layer=window._entry())
        self._redraw()

    def _edges_changed(self, text: str) -> None:
        edges = FaceEdges(text)
        self.state.edit(lambda p: replace(p, face_edges=edges))
        self.view.set_face_edges(edges)
        self._redraw()

    def _lines_changed(self, visible: bool) -> None:
        if self.view.coloring.glossy:
            self.state.edit(lambda p: replace(p, lines_glossy=visible))
        else:
            self.state.edit(lambda p: replace(p, lines_unlit=visible))
        self.view.set_mesh_lines(visible)
        self._redraw()

    def set_material_color(self, color: str | None) -> None:
        """Override one material, or restore automatic source colors."""
        entry = self.window._entry()
        if entry is not None and entry.visible and color != entry.surface_profile.material_color:
            self._finish_material(entry, entry.surface_profile.material_properties, color)

    def choose_material(self) -> None:
        """Open the color picker directly from the Material menu."""
        entry = self.window._entry()
        if entry is not None:
            self.set_material_color(choose_material_color(self.window, entry.surface_profile.material_color))

    def _finish_material(self, entry: MatrixEntry, values: MaterialProperties, color: str | None) -> None:
        window = self.window
        uid = entry.uid if self.state.scene and self.state.scene.overlay else None
        self.view.finish_material_preview(values, color, uid)
        self._sync_shininess(values.shininess)
        initial = entry.surface_profile
        if (values, color) == (initial.material_properties, initial.material_color):
            return
        self.state.edit(lambda p: replace(p, material_properties=values, material_color=color),
                        layer=entry, remember=False)
        if uid is not None:
            window._render_layers = tuple(
                replace(layer, material_properties=values, material_color=color) if layer.uid == uid else layer
                for layer in window._render_layers)

    def _choose_properties(self) -> None:
        window = self.window
        entry = window._entry()
        if entry is None or not entry.visible:
            return
        uid = entry.uid if self.state.scene and self.state.scene.overlay else None
        values, color = entry.surface_profile.material_properties, entry.surface_profile.material_color
        parent = window.view_settings if window.view_settings.isVisible() else window
        dialog = MaterialDialog(parent, values, color, mapped=self.view.coloring.uses_color_map, wires=self._wires)
        dialog.changed.connect(partial(self.view.preview_material, uid=uid))
        try:
            if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                values, color = dialog.values(), dialog.color
        finally:
            dialog.deleteLater()
            self._finish_material(entry, values, color)

    def _background_buttons(self, name: str) -> None:
        window = self.window
        window._set_color_icon(window.surface_background_button, QtGui.QColor(name))
        window.surface_background_button.setText(name.upper())
        window.reset_surface_background.setEnabled(name != SURFACE_DEFAULTS[self.state.mode].background)

    def set_background(self, color: str) -> None:
        """Commit a background for this family, keeping the other one untouched."""
        selected = QtGui.QColor(color)
        if selected.isValid():
            name = selected.name()
            self.state.defaults[self.state.mode] = replace(self.state.defaults[self.state.mode], background=name)
            self.view.set_background_color(name)
            self._background_buttons(name)

    def _choose_background(self) -> None:
        previous = self.state.defaults[self.state.mode].background
        dialog = QtWidgets.QColorDialog(QtGui.QColor(previous), self.window)
        dialog.setWindowTitle("3D background")
        dialog.currentColorChanged.connect(lambda color: self.view.set_background_color(color.name()))
        try:
            if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                self.set_background(dialog.selectedColor().name())
            else:
                self.view.set_background_color(previous)
        finally:
            dialog.deleteLater()

    @staticmethod
    def _sync_boxes(boxes: tuple[QtWidgets.QComboBox, ...], text: str) -> None:
        for combo in boxes:
            with QtCore.QSignalBlocker(combo):
                combo.setCurrentText(text)

    def refresh(self, entry: MatrixEntry | None, ready: bool) -> None:
        """Derive availability for sidebar, settings and menus from the displayed geometry."""
        window, scene = self.window, self.state.scene
        window.model_coloring.setVisible(scene is not None and window.tabs.currentIndex() == 1)
        window.model_coloring.setEnabled(ready)
        window.surface_background_button.setEnabled(ready and scene is not None)
        if scene is None:
            window.reset_surface_background.setEnabled(False)
            return
        points = scene.mode == ViewMode.POINTS
        coloring = self.view.coloring
        window.model_coloring_form.setRowVisible(window.color_axis, points)
        for combo in self._mode_boxes:
            with QtCore.QSignalBlocker(combo):
                combo.setCurrentIndex(combo.findData(coloring.value) if scene.eligible else -1)
            combo.setPlaceholderText("Original image colors")
            combo.setToolTip(_HINTS[coloring] if scene.eligible else "Composite images always use original colors.")
            combo.setEnabled(ready and scene.eligible)
        for combo in (window.color_axis, window.settings_color_axis):
            combo.setEnabled(ready and points and not scene.overlay and coloring.uses_color_map)
        window.mesh_lines.setVisible(scene.lines)
        with QtCore.QSignalBlocker(window.mesh_lines):
            window.mesh_lines.setChecked(self.view.show_mesh_lines)
        window.model_coloring_form.setRowVisible(window.model_edges, scene.faces)
        window.surface_form.setRowVisible(window.face_edges, scene.faces)
        connected = window.surface_style.currentText() == SurfaceStyle.SURFACE
        self._sync_boxes(self._edge_boxes, self.view.face_edges.value)
        for combo in self._edge_boxes:
            combo.setEnabled(ready and scene.faces and (scene.overlay or connected))
        active = entry.frame.surface if entry and entry.frame else None
        window.model_coloring_form.setRowVisible(window.patch_row,
                                                 points and not scene.overlay and active is not None
                                                 and active.lines is None)
        wires = (active is not None and active.lines is not None and active.lines.size > 0
                 and active.faces.size == 0 and self.view.show_mesh_lines and connected)
        lit = ready and scene.eligible and coloring.glossy
        editable = lit and active is not None and active.glossy_eligible
        self._wires = wires
        for control in (window.model_light_source, window.light_properties_button, window.model_light_button):
            control.setEnabled(lit and (scene.overlay or not wires))
        if entry is not None:
            self._sync_shininess(entry.surface_profile.material_properties.shininess)
        for control in (*self._shininess, window.model_shininess_label):
            control.setEnabled(editable and not wires)
        for button in (window.material_properties_button, window.model_properties_button):
            button.setEnabled(editable and (not wires or not coloring.uses_color_map))
