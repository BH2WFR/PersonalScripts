"""Live editor for one channel's base color and Phong lighting coefficients."""

from PySide6 import QtCore, QtGui, QtWidgets

from utils.qt_button_icons import ButtonIcon
from utils.qt_styles import color_swatch_icon
from ..core.render_style import MaterialProperties
from ..forms.ui_material_dialog import Ui_MaterialDialog
from ..views.surface_lighting import DEFAULT_MATERIAL_COLOR


def choose_material_color(parent: QtWidgets.QWidget, current: str | None) -> str | None:
    """Return the selected RGB override, preserving Auto or a previous color on cancel."""
    initial = QtGui.QColor(current or DEFAULT_MATERIAL_COLOR)
    color = QtWidgets.QColorDialog.getColor(initial, parent, "Material color")
    return color.name() if color.isValid() else current


class MaterialDialog(QtWidgets.QDialog, Ui_MaterialDialog):
    """Preview one complete set of coefficients per edit, including resets."""

    changed = QtCore.Signal(object, object)

    def __init__(self, parent: QtWidgets.QWidget, initial: MaterialProperties, color: str | None,
                 *, mapped: bool, wires: bool) -> None:
        super().__init__(parent)
        self.setupUi(self)
        self.color = color
        self._mapped = mapped
        self.material_color_button.setEnabled(not mapped)
        self.material_color_button.clicked.connect(lambda: self.set_color(choose_material_color(self, self.color)))
        ButtonIcon.CLEAR.apply_to(self.clear_material)
        self.clear_material.clicked.connect(lambda: self.set_color(None))
        self._sync_color()
        for slider, spin, label in (
            (self.ambient_slider, self.ambient, self.ambient_label),
            (self.diffuse_slider, self.diffuse, self.diffuse_label),
            (self.specular_slider, self.specular, self.specular_label),
            (self.shininess_slider, self.shininess, self.shininess_label),
            (self.fill_slider, self.fill, self.fill_label),
        ):
            for control in (slider, spin, label):
                control.setEnabled(not wires)
            if spin is self.shininess:
                spin.setRange(1, 128)
            else:
                spin.setRange(0, 100)
                spin.setSuffix("%")
            spin.setToolTip(slider.toolTip())
            label.setToolTip(slider.toolTip())
            slider.setRange(spin.minimum(), spin.maximum())
            slider.valueChanged.connect(spin.setValue)
            spin.valueChanged.connect(slider.setValue)
            spin.valueChanged.connect(self._preview)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        standard = QtWidgets.QDialogButtonBox.StandardButton
        reset = self.buttons.button(standard.RestoreDefaults)
        ButtonIcon.RESET.apply_to(reset)
        ButtonIcon.CANCEL.apply_to(self.buttons.button(standard.Cancel))
        reset.clicked.connect(self._reset)
        self._load(initial)

    def _sync_color(self) -> None:
        override = self.color if not self._mapped else None
        self.material_color_button.setText("Color map" if self._mapped else override.upper() if override else "Auto…")
        self.material_color_button.setIcon(color_swatch_icon(QtGui.QColor(override)) if override else QtGui.QIcon())
        self.clear_material.setEnabled(override is not None)

    def set_color(self, color: str | None) -> None:
        """Preview a uniform color or restore automatic coloring."""
        if not self._mapped and color != self.color:
            self.color = color
            self._sync_color()
            self._preview()

    def _load(self, values: MaterialProperties) -> None:
        with QtCore.QSignalBlocker(self):
            self.ambient.setValue(round(values.ambient * 100))
            self.diffuse.setValue(round(values.diffuse * 100))
            self.specular.setValue(round(values.specular * 100))
            self.shininess.setValue(values.shininess)
            self.fill.setValue(round(values.fill * 100))

    def _reset(self) -> None:
        if self.ambient.isEnabled():
            self._load(MaterialProperties())
        if not self._mapped:
            self.color = None
            self._sync_color()
        self._preview()

    def _preview(self) -> None:
        self.changed.emit(self.values(), self.color)

    def values(self) -> MaterialProperties:
        """Return VTK coefficients converted from the displayed percentages."""
        return MaterialProperties(self.ambient.value() / 100, self.diffuse.value() / 100,
                                  self.specular.value() / 100, self.shininess.value(), self.fill.value() / 100)
