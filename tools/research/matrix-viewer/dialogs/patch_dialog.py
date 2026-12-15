"""Edit temporary point cloud connectivity without rebuilding during input."""

from PySide6 import QtWidgets

from utils.qt_button_icons import ButtonIcon
from ..core.cloud_patches import PatchPlane, PatchSettings
from ..forms.ui_patch_dialog import Ui_PatchDialog


class PatchDialog(QtWidgets.QDialog, Ui_PatchDialog):
    """Collect local support and connection thresholds for a single viewer."""

    def __init__(self, parent: QtWidgets.QWidget, settings: PatchSettings) -> None:
        super().__init__(parent)
        self.setupUi(self)
        self.neighbors.setRange(7, 48)
        self.projection.addItems([plane.value for plane in PatchPlane])
        for field in (self.min_width, self.roughness, self.normal):
            field.setRange(1, 100)
            field.setSuffix("%")
        for distance in (self.density, self.projected, self.spatial):
            distance.setRange(0.5, 10.0)
            distance.setSingleStep(0.05)
            distance.setSuffix(" ×")
        self._load(settings)
        standard = QtWidgets.QDialogButtonBox.StandardButton
        reset = self.buttons.button(standard.RestoreDefaults)
        reset.clicked.connect(lambda: self._load(PatchSettings()))
        ButtonIcon.RESET.apply_to(reset)
        ButtonIcon.CANCEL.apply_to(self.buttons.button(standard.Cancel))
        self.buttons.button(standard.Ok).setDefault(True)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

    def _load(self, settings: PatchSettings) -> None:
        self.neighbors.setValue(settings.neighbors)
        self.min_width.setValue(round(settings.min_width * 100))
        self.roughness.setValue(round(settings.roughness * 100))
        self.density.setValue(settings.density)
        self.projection.setCurrentText(settings.projection.value)
        self.projected.setValue(settings.projected)
        self.spatial.setValue(settings.spatial)
        self.normal.setValue(round(settings.normal * 100))

    def settings(self) -> PatchSettings:
        """Return the current values in the units used by the geometry worker."""
        return PatchSettings(neighbors=self.neighbors.value(), min_width=self.min_width.value() / 100,
                             roughness=self.roughness.value() / 100, density=self.density.value(),
                             projection=PatchPlane(self.projection.currentText()), projected=self.projected.value(),
                             spatial=self.spatial.value(), normal=self.normal.value() / 100)
