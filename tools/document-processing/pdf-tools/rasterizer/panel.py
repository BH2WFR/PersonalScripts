"""Profile list and rendering controls for PDF Rasterizer."""

from PIL import features
from PySide6 import QtCore, QtGui, QtWidgets

from utils.qt_styles import color_swatch_icon
from ..common.image_stream import BitonalCodec, MIN_FLATE_LEVEL, MAX_FLATE_LEVEL
from .project import Codec, ColorMode, Config, MAX_DPI, MIN_DPI, Reduction, SCALES, SUBSAMPLING
from .ui_settings import Ui_SettingsPanel


class ProfileTree(QtWidgets.QTreeWidget):
    """Keep the current assignment when opening the profile context menu."""

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.RightButton:
            event.accept()
            return
        super().mousePressEvent(event)


class SettingsPanel(QtWidgets.QTabWidget, Ui_SettingsPanel):
    """Emit a complete profile after a committed change."""

    configChanged = QtCore.Signal(object)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setupUi(self)
        self._loading = True
        self._numbers = (self.dpi_editor, self.quality_editor, self.threshold_editor, self.flate_level_editor)
        self.dpi_editor.setRange(MIN_DPI, MAX_DPI)
        self.quality_editor.setRange(1, 100)
        self.threshold_editor.setRange(1, 255)
        self.flate_level_editor.setRange(MIN_FLATE_LEVEL, MAX_FLATE_LEVEL)
        for editor in self._numbers:
            editor.setKeyboardTracking(False)
            editor.valueChanged.connect(self._commit)
        for scale in SCALES:
            self.scale_editor.addItem("1× (off)" if scale == 1 else f"{scale:g}×", scale)
        for reduction in Reduction:
            self.reduction_editor.addItem(reduction.value, reduction.value)
        for color in ColorMode:
            self.color_editor.addItem(color.value, color.value)
        for codec in Codec:
            self.codec_editor.addItem("Flate (lossless)" if codec == Codec.FLATE else "JPEG", codec.value)
        for sampling in SUBSAMPLING:
            self.subsampling_editor.addItem(sampling, sampling)
        for method, name in ((BitonalCodec.SMALLEST, "Automatic (smallest)"), (BitonalCodec.FLATE, "Flate"),
                             (BitonalCodec.GROUP4, "CCITT Group 4"),
                             (BitonalCodec.GROUP4_FLATE, "CCITT Group 4 + Flate")):
            if not method.requires_libtiff or features.check("libtiff"):
                self.binary_codec_editor.addItem(name, method.value)
        for combo in (self.scale_editor, self.reduction_editor, self.color_editor, self.codec_editor,
                      self.subsampling_editor, self.binary_codec_editor):
            combo.currentIndexChanged.connect(self._commit)
        self.links_editor.toggled.connect(self._commit)
        self.annotations_editor.toggled.connect(self._commit)
        self.background_editor.clicked.connect(self._choose_background)
        self.set_config(Config())

    def _choose_background(self) -> None:
        color = QtWidgets.QColorDialog.getColor(QtGui.QColor(self._background), self, "Page background")
        if color.isValid():
            self._set_background(color.name())
            self._commit()

    def _set_background(self, value: str) -> None:
        self._background = value
        self.background_editor.setIcon(color_swatch_icon(QtGui.QColor(value)))
        self.background_editor.setText(value.upper())

    def set_config(self, config: Config) -> None:
        """Load a profile without triggering a cascade of new previews."""
        self._loading = True
        self.config = config
        self.dpi_editor.setValue(config.dpi)
        self.quality_editor.setValue(config.quality)
        self.threshold_editor.setValue(config.threshold)
        self.flate_level_editor.setValue(config.flate_level)
        self.annotations_editor.setChecked(config.annotations)
        self.links_editor.setChecked(config.links)
        self._set_background(config.background)
        for combo, value in ((self.scale_editor, config.scale), (self.color_editor, config.color.value),
                             (self.reduction_editor, config.reduction.value), (self.codec_editor, config.codec.value),
                             (self.binary_codec_editor, config.binary_codec.value),
                             (self.subsampling_editor, config.subsampling)):
            combo.setCurrentIndex(combo.findData(value))
        self._availability()
        self._loading = False

    def _availability(self) -> None:
        config = self.config
        binary = config.color == ColorMode.MONO
        jpeg = not binary and config.codec == Codec.JPEG
        self.resolution_editor.setText(f"{config.scale * config.dpi:g} → {config.dpi} DPI")
        self.reduction_editor.setEnabled(config.scale != 1)
        self.threshold_editor.setEnabled(binary)
        self.continuous_group.setEnabled(not binary)
        self.binary_group.setEnabled(binary)
        self.quality_editor.setEnabled(jpeg)
        self.subsampling_editor.setEnabled(jpeg and config.color == ColorMode.RGB)
        self.lossless_group.setEnabled(config.binary_codec != BitonalCodec.GROUP4 if binary else not jpeg)

    def _commit(self) -> None:
        if self._loading:
            return
        config = Config(dpi=self.dpi_editor.value(), scale=self.scale_editor.currentData(),
                        reduction=Reduction(self.reduction_editor.currentData()), color=ColorMode(self.color_editor.currentData()),
                        background=self._background, annotations=self.annotations_editor.isChecked(),
                        links=self.links_editor.isChecked(), codec=Codec(self.codec_editor.currentData()),
                        quality=self.quality_editor.value(), subsampling=self.subsampling_editor.currentData(),
                        threshold=self.threshold_editor.value(), binary_codec=BitonalCodec(self.binary_codec_editor.currentData()),
                        flate_level=self.flate_level_editor.value())
        if config != self.config:
            self.config = config
            self._availability()
            self.configChanged.emit(config)

    def commit_pending(self) -> None:
        """Apply pending numeric text before changing profiles or starting work."""
        for editor in self._numbers:
            if editor.hasFocus():
                editor.interpretText()
