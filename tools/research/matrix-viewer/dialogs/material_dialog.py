"""Live editor for one channel's Phong lighting coefficients."""

from PySide6 import QtCore, QtWidgets

from utils.qt_button_icons import ButtonIcon
from ..core.render_style import MaterialProperties
from ..forms.ui_material_dialog import Ui_MaterialDialog


class MaterialDialog(QtWidgets.QDialog, Ui_MaterialDialog):
    """Preview one complete set of coefficients per edit, including resets."""

    changed = QtCore.Signal(object)

    def __init__(self, parent: QtWidgets.QWidget, initial: MaterialProperties) -> None:
        super().__init__(parent)
        self.setupUi(self)
        for slider, spin, label in (
            (self.ambient_slider, self.ambient, self.ambient_label),
            (self.diffuse_slider, self.diffuse, self.diffuse_label),
            (self.specular_slider, self.specular, self.specular_label),
            (self.shininess_slider, self.shininess, self.shininess_label),
            (self.fill_slider, self.fill, self.fill_label),
        ):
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

    def _load(self, values: MaterialProperties) -> None:
        with QtCore.QSignalBlocker(self):
            self.ambient.setValue(round(values.ambient * 100))
            self.diffuse.setValue(round(values.diffuse * 100))
            self.specular.setValue(round(values.specular * 100))
            self.shininess.setValue(values.shininess)
            self.fill.setValue(round(values.fill * 100))

    def _reset(self) -> None:
        self._load(MaterialProperties())
        self._preview()

    def _preview(self) -> None:
        self.changed.emit(self.values())

    def values(self) -> MaterialProperties:
        """Return VTK coefficients converted from the displayed percentages."""
        return MaterialProperties(self.ambient.value() / 100, self.diffuse.value() / 100,
                                  self.specular.value() / 100, self.shininess.value(), self.fill.value() / 100)
