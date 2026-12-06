"""On-demand editors for the operations in the Data conversion dialog."""

from dataclasses import replace
import math

from PySide6 import QtWidgets

from utils.qt_widgets import NoWheelComboBox, NoWheelDoubleSpinBox

from ..processing.data_conversion import DEFAULT_DB_FLOOR, Conversion, ConversionOptions, DBReference, validate_clip_bounds
from ..core.data_model import Limits
from ..processing.normalization import DEFAULT_PERCENTILES, Normalization, validate_percentiles
from ..core.phase_wrap import PhaseInterval


class ConversionPanel(QtWidgets.QWidget):
    """Show one operation and add its parameters to the dialog's source options."""

    description: str

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.form = QtWidgets.QFormLayout(self)
        self.form.setContentsMargins(0, 0, 0, 0)
        formula = QtWidgets.QLabel(self.description)
        formula.setWordWrap(True)
        self.form.addRow(formula)

    def options(self, source: ConversionOptions) -> ConversionOptions:
        """Return validated worker options for this panel."""
        return source


class DecibelPanel(ConversionPanel):
    """Edit reference and floor for an amplitude or power conversion."""

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.reference_mode = NoWheelComboBox()
        for mode in DBReference:
            self.reference_mode.addItem(mode.value, mode)
        self.reference_mode.setToolTip("Peak uses the selected finite samples after value bounds. All-zero input uses reference 1.")
        self.form.addRow("dB reference", self.reference_mode)
        self.reference = QtWidgets.QLineEdit("1")
        self.reference.setToolTip("Positive reference in the same units as the input.")
        self.form.addRow("Reference value", self.reference)
        self.use_floor = QtWidgets.QCheckBox("Clamp dB output below this floor")
        self.use_floor.setChecked(True)
        self.use_floor.setToolTip("With the floor disabled, a zero input gives −∞ dB.")
        self.form.addRow(self.use_floor)
        self.floor = QtWidgets.QLineEdit(f"{DEFAULT_DB_FLOOR:g}")
        self.form.addRow("dB floor", self.floor)
        self.reference_mode.currentIndexChanged.connect(self._update_reference)
        self.use_floor.toggled.connect(self.floor.setEnabled)
        self._update_reference()

    def _update_reference(self) -> None:
        self.reference.setEnabled(self.reference_mode.currentData() == DBReference.FIXED)

    def options(self, source: ConversionOptions) -> ConversionOptions:
        mode = DBReference(self.reference_mode.currentData())
        reference = float(self.reference.text()) if mode == DBReference.FIXED else 1.0
        floor = float(self.floor.text()) if self.use_floor.isChecked() else None
        if not math.isfinite(reference) or reference <= 0:
            raise ValueError("The dB reference must be finite and greater than zero.")
        if floor is not None and (not math.isfinite(floor) or floor >= 0):
            raise ValueError("The dB floor must be finite and negative.")
        return replace(source, reference_mode=mode, reference=reference, db_floor=floor)


class AmplitudeDbPanel(DecibelPanel):
    description = "y = 20 × log10(abs(x) / reference). Converts the magnitude of real or complex samples."


class PowerDbPanel(DecibelPanel):
    description = "y = 10 × log10(x / reference). Input values represent power. Negative values become gaps."


class DegreesToRadiansPanel(ConversionPanel):
    description = "y = x × π / 180. Converts degrees to radians."


class RadiansToDegreesPanel(ConversionPanel):
    description = "y = x × 180 / π. Converts radians to degrees."


class PhaseWrapPanel(ConversionPanel):
    description = "Wrap angles in radians. A square bracket includes the endpoint; a parenthesis excludes it."
    interval_label = "Output interval"
    use_source_interval = False

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.interval = NoWheelComboBox()
        if self.use_source_interval:
            self.interval.addItem("Source interval (default [0, 2π))", None)
        for interval in PhaseInterval:
            self.interval.addItem(interval.value, interval)
        self.form.addRow(self.interval_label, self.interval)

    def options(self, source: ConversionOptions) -> ConversionOptions:
        if self.use_source_interval:
            value = self.interval.currentData()
            return replace(source, unit_interval=PhaseInterval(value) if value is not None else None)
        return replace(source, phase_interval=PhaseInterval(self.interval.currentData()))


class PhaseToUnitPanel(PhaseWrapPanel):
    description = "Encode wrapped radians as cos(phase) + i sin(phase). The selected interval determines the phase shown on recovery."
    interval_label = "Phase interval"
    use_source_interval = True

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.both_endpoints = QtWidgets.QCheckBox("Accept both endpoints on input")
        self.both_endpoints.setChecked(True)
        self.both_endpoints.setToolTip("0 and 2π give the same complex value, as do −π and π. Values beyond either bound are rejected.")
        self.form.addRow(self.both_endpoints)

    def options(self, source: ConversionOptions) -> ConversionOptions:
        return replace(super().options(source), accept_both_endpoints=self.both_endpoints.isChecked())


class UnitToPhasePanel(PhaseWrapPanel):
    description = ("Use the source matrix’s real and imaginary parts from any selected channel. "
                   "Recover radians with atan2(imaginary, real). Finite magnitudes must equal one "
                   "within eight machine epsilons of the input precision. NaN and signed infinity are retained.")
    use_source_interval = True


class ValueClipPanel(ConversionPanel):
    description = "Clamp finite values to the specified bounds. Leave one bound blank for one-sided clipping."

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.minimum = QtWidgets.QLineEdit("0")
        self.maximum = QtWidgets.QLineEdit("1")
        self.form.addRow("Minimum", self.minimum)
        self.form.addRow("Maximum", self.maximum)

    @staticmethod
    def _bound(field: QtWidgets.QLineEdit) -> float | None:
        text = field.text().strip()
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            return float(text)

    def options(self, source: ConversionOptions) -> ConversionOptions:
        bounds = Limits(self._bound(self.minimum), self._bound(self.maximum))
        validate_clip_bounds(bounds)
        return replace(source, value_bounds=bounds)


class MagnitudePanel(ConversionPanel):
    description = "y = abs(x). Complex samples produce a real magnitude."


class Log10Panel(ConversionPanel):
    description = "y = log10(x). Zero and negative inputs become gaps."


class NaturalLogPanel(ConversionPanel):
    description = "y = ln(x). Zero and negative inputs become gaps."


class AffinePanel(ConversionPanel):
    description = "y = x × scale + offset. For complex values, the offset is added to the real part."

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.gain = QtWidgets.QLineEdit("1")
        self.offset = QtWidgets.QLineEdit("0")
        self.form.addRow("Scale", self.gain)
        self.form.addRow("Offset", self.offset)

    def options(self, source: ConversionOptions) -> ConversionOptions:
        gain, offset = float(self.gain.text()), float(self.offset.text())
        if not math.isfinite(gain) or not math.isfinite(offset):
            raise ValueError("Scale and offset must be finite numbers.")
        return replace(source, gain=gain, offset=offset)


class PercentilePanel(ConversionPanel):
    """Common lower/upper rank controls for operations that use percentiles."""

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.lower_percentile = NoWheelDoubleSpinBox()
        self.upper_percentile = NoWheelDoubleSpinBox()
        for field, name, default in ((self.lower_percentile, "Lower percentile", DEFAULT_PERCENTILES[0]),
                                     (self.upper_percentile, "Upper percentile", DEFAULT_PERCENTILES[1])):
            field.setAccessibleName(name)
            field.setRange(0, 100)
            field.setDecimals(4)
            field.setPrefix("P")
            field.setValue(default)
        self.percentile_fields = self._pair(self.lower_percentile, self.upper_percentile)

    def percentiles(self) -> tuple[float, float]:
        return self.lower_percentile.value(), self.upper_percentile.value()

    @staticmethod
    def _pair(lower: QtWidgets.QWidget, upper: QtWidgets.QWidget) -> QtWidgets.QHBoxLayout:
        row = QtWidgets.QHBoxLayout()
        row.addWidget(lower, 1)
        row.addWidget(QtWidgets.QLabel("to"))
        row.addWidget(upper, 1)
        return row


class PercentileClipPanel(PercentilePanel):
    description = ("Clamp values outside the two percentiles to their bounds. "
                   "Each input uses its own finite samples and keeps its original units.")

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.form.addRow("Input percentiles", self.percentile_fields)

    def options(self, source: ConversionOptions) -> ConversionOptions:
        bounds = self.percentiles()
        validate_percentiles(bounds)
        return replace(source, clip_percentiles=bounds)


class NormalizePanel(PercentilePanel):
    description = ("Map the finite minimum and maximum, or two percentiles, to the output endpoints. "
                   "Constant input maps to the output minimum.")

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.output_minimum = QtWidgets.QLineEdit("0")
        self.output_maximum = QtWidgets.QLineEdit("1")
        self.output_minimum.setAccessibleName("Output minimum")
        self.output_maximum.setAccessibleName("Output maximum")
        self.form.addRow("Output range", self._pair(self.output_minimum, self.output_maximum))
        self.use_percentiles = QtWidgets.QCheckBox("Use input percentiles")
        self.form.addRow(self.use_percentiles)
        self.form.addRow("Input percentiles", self.percentile_fields)
        self.clip_percentiles = QtWidgets.QCheckBox("Clip values outside the percentile range")
        self.clip_percentiles.setToolTip("Clear to extrapolate beyond the output endpoints.")
        self.clip_percentiles.setChecked(True)
        self.form.addRow(self.clip_percentiles)
        self.use_percentiles.toggled.connect(self._show_percentiles)
        self._show_percentiles(False)

    def _show_percentiles(self, enabled: bool) -> None:
        self.form.setRowVisible(self.percentile_fields, enabled)
        self.form.setRowVisible(self.clip_percentiles, enabled)

    def options(self, source: ConversionOptions) -> ConversionOptions:
        try:
            minimum = float(self.output_minimum.text())
            maximum = float(self.output_maximum.text())
        except ValueError:
            raise ValueError("Enter a number for each output endpoint.") from None
        percentiles = self.percentiles() if self.use_percentiles.isChecked() else None
        return replace(source, normalization=Normalization(minimum, maximum, percentiles, self.clip_percentiles.isChecked()))


OPERATION_PANELS: dict[Conversion, type[ConversionPanel]] = {
    Conversion.AMPLITUDE_DB: AmplitudeDbPanel,
    Conversion.POWER_DB: PowerDbPanel,
    Conversion.DEG2RAD: DegreesToRadiansPanel,
    Conversion.RAD2DEG: RadiansToDegreesPanel,
    Conversion.PHASE_WRAP: PhaseWrapPanel,
    Conversion.PHASE_TO_UNIT: PhaseToUnitPanel,
    Conversion.UNIT_TO_PHASE: UnitToPhasePanel,
    Conversion.ABSOLUTE: MagnitudePanel,
    Conversion.LOG10: Log10Panel,
    Conversion.LN: NaturalLogPanel,
    Conversion.AFFINE: AffinePanel,
    Conversion.NORMALIZE: NormalizePanel,
    Conversion.VALUE_CLIP: ValueClipPanel,
    Conversion.PERCENTILE_CLIP: PercentileClipPanel,
}
