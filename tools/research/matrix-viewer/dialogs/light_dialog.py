"""Live editor for the shared 3D light. The controller commits only accepted changes."""

from typing import TYPE_CHECKING

from PySide6 import QtCore, QtWidgets

from utils.qt_button_icons import ButtonIcon
from ..core.render_style import MAX_HIGHLIGHT_INTENSITY, MAX_LIGHT_INTENSITY, LightLevels, LightSource
from ..forms.ui_light_levels import Ui_LightLevels

if TYPE_CHECKING:
    from ..views.surface_view import SurfaceView


class LightDialog(QtWidgets.QDialog, Ui_LightLevels):
    """Preview the light on existing actors, independently of layer materials."""

    def __init__(self, parent: QtWidgets.QWidget, view: "SurfaceView") -> None:
        super().__init__(parent)
        self.setupUi(self)
        self.view = view
        self.canvas = view.canvas
        self.light = self.canvas.material
        self._bounds = self.canvas._navigation_box()
        self._initial = self.light.source, self.light.levels, self.light.offset.copy()
        self.source.addItems([source.value for source in LightSource])
        self.source.setCurrentText(self.light.source.value)
        self.source.currentTextChanged.connect(self._source_changed)
        self._rows = (
            (self.diffuse_slider, self.diffuse),
            (self.specular_slider, self.specular),
            (self.fill_slider, self.fill),
            (self.ambient_slider, self.ambient),
        )
        for slider, field in self._rows:
            limit = MAX_HIGHLIGHT_INTENSITY if field is self.specular else MAX_LIGHT_INTENSITY
            field.setRange(0, round(limit * 100))
            field.setSuffix("%")
            field.setToolTip(slider.toolTip())
            field.setKeyboardTracking(False)
            slider.setRange(field.minimum(), field.maximum())
            slider.valueChanged.connect(field.setValue)
            field.valueChanged.connect(slider.setValue)
        self._load_levels(self.light.levels)
        for _, field in self._rows:
            field.valueChanged.connect(self._preview_levels)
        self._coordinates = self.position_x, self.position_y, self.position_z
        for field in self._coordinates:
            field.textChanged.connect(self._preview_position)
        self._sync_position()
        standard = QtWidgets.QDialogButtonBox.StandardButton
        reset = self.buttons.button(standard.RestoreDefaults)
        reset.setText("Reset light levels")
        reset.clicked.connect(self._reset_levels)
        self.reset_position.clicked.connect(self._reset_position)
        ButtonIcon.RESET.apply_to(reset)
        ButtonIcon.RESET.apply_to(self.reset_position)
        ButtonIcon.CANCEL.apply_to(self.buttons.button(standard.Cancel))
        self.buttons.button(standard.Ok).setDefault(True)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

    def _source_changed(self, text: str) -> None:
        self.view.set_light_source(LightSource(text))
        self._sync_position()

    def _load_levels(self, levels: LightLevels) -> None:
        values = levels.diffuse, levels.specular, levels.fill, levels.ambient
        for (slider, field), value in zip(self._rows, values, strict=True):
            with QtCore.QSignalBlocker(field), QtCore.QSignalBlocker(slider):
                field.setValue(round(value * 100))
                slider.setValue(field.value())

    def _preview_levels(self) -> None:
        self.view.set_light_levels(LightLevels(self.diffuse.value() / 100, self.specular.value() / 100,
                                               self.fill.value() / 100, self.ambient.value() / 100))

    def _reset_levels(self) -> None:
        self._load_levels(LightLevels())
        self._preview_levels()

    def _sync_position(self) -> None:
        enabled = self.light.movable and self._bounds is not None
        self.position_box.setEnabled(enabled)
        for field, value in zip(self._coordinates, self.light.light.position, strict=True):
            with QtCore.QSignalBlocker(field):
                field.setText(str(float(value)) if enabled else "")
                field.setCursorPosition(0)
        ok = self.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(True)
        ok.setToolTip("")

    def _preview_position(self) -> None:
        if self._bounds is None or not self.light.movable:
            return
        ok = self.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
        try:
            x, y, z = (float(field.text()) for field in self._coordinates)
            self.light.set_position((x, y, z), self._bounds)
        except ValueError:
            ok.setEnabled(False)
            ok.setToolTip("Enter three finite coordinates away from the scene center.")
            return
        ok.setEnabled(True)
        ok.setToolTip("")
        self.canvas.render_light(moved=False)

    def _reset_position(self) -> None:
        self.light.reset()
        self.light.position(self._bounds)
        self._sync_position()
        self.canvas.render_light(moved=False)

    def restore(self) -> None:
        """Discard previews, including positions changed before switching sources."""
        source, levels, offset = self._initial
        moved = (self.light.offset != offset).any()
        self.light.offset = offset
        self.view.set_light_levels(levels)
        self.view.set_light_source(source)
        if moved and self.light.movable:
            self.light.position(self._bounds)
            self.canvas.render_light(moved=False)
