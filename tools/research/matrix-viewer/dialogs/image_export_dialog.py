"""Choose file encoding and source units independently of the rendered view."""

from dataclasses import dataclass

import numpy as np
from PySide6 import QtCore, QtWidgets

from utils.qt_button_icons import ButtonIcon
from ..core.data_model import ImageSource
from ..formats.exporting import (ExportFormat, ExportOptions, ExportTarget, ImageDepth, ImageRange,
                                 image_depths, image_export_error)
from ..forms.ui_image_export_dialog import Ui_ImageExportDialog


PRESET_MAXIMA = (1, 255, 65535)


@dataclass(frozen=True)
class ImageExportSettings:
    """Capture all choices before file selection or background serialization."""

    options: ExportOptions
    format: ExportFormat
    depth: ImageDepth
    input_range: ImageRange


class ImageExportDialog(QtWidgets.QDialog, Ui_ImageExportDialog):
    """Export native channels or the current scalar component as PNG or BMP."""

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.setupUi(self)
        self.setWindowModality(QtCore.Qt.WindowModality.ApplicationModal)
        self.save_button = self.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Save)
        self.save_button.setText("Save as…")
        ButtonIcon.SAVE_AS.apply_to(self.save_button)
        self.buttons.rejected.connect(self.reject)
        self.range_selector.addItems([f"[0, {high}]" for high in PRESET_MAXIMA])
        self.range_selector.addItem("Custom")
        for field in (self.lower_input, self.upper_input):
            field.textChanged.connect(self._refresh)
        for combo in (self.data_selector, self.format_selector, self.depth_selector, self.range_selector):
            combo.currentIndexChanged.connect(self._refresh)
        self._busy = False
        self._channels = 1
        self._dtype: np.dtype[np.generic] = np.dtype(np.uint8)
        self._png_depth = ImageDepth.UINT8

    def configure(self, source: ImageSource, name: str, channel: str, options: ExportOptions,
                  format_: ExportFormat) -> None:
        """Initialize from the current image or an existing matrix export selection."""
        self._dtype = source.pixels.dtype
        self._channels = len(source.channels)
        height, width = source.pixels.shape[:2]
        self.source_info.setText(f"{name}\n{width} × {height} · {source.layout} · {self._dtype}")
        self.status.clear()
        whole = options.target == ExportTarget.ORIGINAL or options.preserve_channels
        self.apply_crop.setChecked(options.target != ExportTarget.ORIGINAL and options.crop_xy)
        self.apply_bounds.setChecked(options.target != ExportTarget.ORIGINAL and options.bound_values)
        with QtCore.QSignalBlocker(self.data_selector), QtCore.QSignalBlocker(self.format_selector), \
                QtCore.QSignalBlocker(self.depth_selector), QtCore.QSignalBlocker(self.range_selector):
            self.data_selector.clear()
            self.data_selector.addItem("All source channels")
            if self._channels > 1:
                self.data_selector.addItem(f"Current channel — {channel}")
            self.data_selector.setCurrentIndex(0 if whole or self._channels == 1 else 1)
            self.data_selector.setEnabled(self._channels > 1)
            self.format_selector.clear()
            self.format_selector.addItems(["PNG", "BMP"])
            self.format_selector.setCurrentText(format_.value.upper())
            self.depth_selector.clear()
            self._png_depth = image_depths(self._dtype, ExportFormat.PNG)[0]
            self.range_selector.setCurrentIndex(0)
        self._refresh()

    def set_busy(self, busy: bool) -> None:
        """Keep Close available while the current save is running."""
        if self._busy == busy:
            return
        self._busy = busy
        self._refresh()

    def _input_range(self) -> ImageRange:
        if self._dtype.kind != "f":
            return ImageRange()
        preset = self.range_selector.currentIndex()
        if preset < len(PRESET_MAXIMA):
            return ImageRange(0.0, PRESET_MAXIMA[preset])
        try:
            low, high = float(self.lower_input.text()), float(self.upper_input.text())
        except ValueError:
            raise ValueError("Enter a numeric minimum and maximum.") from None
        return ImageRange(low, high)

    def capture(self) -> ImageExportSettings:
        """Validate custom limits and freeze the requested source, channels and pixel mapping."""
        whole = self.data_selector.currentIndex() == 0
        crop, bounds = self.apply_crop.isChecked(), self.apply_bounds.isChecked()
        original = whole and not crop and not bounds
        options = ExportOptions(ExportTarget.ORIGINAL if original else ExportTarget.RESULT,
                                crop_xy=crop, bound_values=bounds, preserve_channels=whole and self._channels > 1)
        return ImageExportSettings(options, ExportFormat(self.format_selector.currentText().lower()),
                                   ImageDepth(self.depth_selector.currentText()), self._input_range())

    def _refresh(self) -> None:
        channels = self._channels if self.data_selector.currentIndex() == 0 else 1
        bmp_error = image_export_error(self._dtype, channels, ExportFormat.BMP)
        with QtCore.QSignalBlocker(self.format_selector):
            if bmp_error and self.format_selector.count() == 2:
                self.format_selector.removeItem(1)
            elif not bmp_error and self.format_selector.count() == 1:
                self.format_selector.addItem("BMP")
        self.format_selector.setEnabled(not bmp_error)
        format_ = ExportFormat(self.format_selector.currentText().lower())
        depths = image_depths(self._dtype, format_)
        if self.depth_selector.count() != len(depths):
            with QtCore.QSignalBlocker(self.depth_selector):
                self.depth_selector.clear()
                self.depth_selector.addItems([depth.value for depth in depths])
                if len(depths) > 1:
                    self.depth_selector.setCurrentText(self._png_depth)
            self.depth_selector.setEnabled(len(depths) > 1)
        if len(depths) > 1:
            self._png_depth = ImageDepth(self.depth_selector.currentText())
        floating = self._dtype.kind == "f"
        self.settings.setRowVisible(self.range_selector, floating)
        custom = floating and self.range_selector.currentIndex() == len(PRESET_MAXIMA)
        for field in (self.lower_input, self.upper_input):
            self.settings.setRowVisible(field, custom)
        try:
            limits = self._input_range()
        except ValueError as exc:
            self.hint.setText(str(exc))
            self.save_button.setEnabled(False)
            return
        maximum = 65535 if self.depth_selector.currentText() == ImageDepth.UINT16 else 255
        if floating:
            text = (f"Map [{limits.lower}, {limits.upper}] to [0, {maximum}]. "
                    "Values outside the range are clipped.")
        elif self._dtype == np.uint16 and maximum == 255:
            text = "Map [0, 65535] to [0, 255] by dividing each channel by 257 and rounding."
        else:
            text = "Keep pixel values without stretching contrast."
        if bmp_error:
            text += " PNG preserves alpha and uses the same range for all channels."
        if self.data_selector.currentIndex() == 1:
            text += " The selected channel is exported as grayscale."
        self.hint.setText(text)
        self.save_button.setEnabled(not self._busy)
