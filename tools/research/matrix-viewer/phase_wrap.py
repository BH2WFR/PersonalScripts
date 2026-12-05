"""Half-open phase intervals for real angles and the phase view of complex results."""

from enum import StrEnum
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from .data_model import ComplexArray, RealArray


class PhaseInterval(StrEnum):
    POSITIVE_LEFT = "[0, 2π)"
    POSITIVE_RIGHT = "(0, 2π]"
    CENTERED_LEFT = "[-π, π)"
    CENTERED_RIGHT = "(-π, π]"

    def wrap(self, values: "RealArray") -> "RealArray":
        """Return wrapped radians. Exact period boundaries use the included endpoint."""
        angles = values.astype(np.result_type(values.dtype, np.float64), copy=False)
        half = angles.dtype.type(np.pi)
        period = 2 * half
        with np.errstate(invalid="ignore"):
            result = np.fmod(angles, period)
        if values.dtype.kind == "f" and values.itemsize < 8:
            # Recognize the endpoints as stored in the input precision, but reduce
            # multi-turn angles with a double-precision period to avoid accumulated error.
            for endpoint in (-period, -half, half, period):
                result[angles == values.dtype.type(endpoint)] = 0 if abs(endpoint) == period else endpoint
        if self in (PhaseInterval.POSITIVE_LEFT, PhaseInterval.POSITIVE_RIGHT):
            negative = result < 0
            result[negative] += period
            if self == PhaseInterval.POSITIVE_LEFT:
                # A tiny negative remainder can round up to the excluded endpoint.
                result[result == period] = np.nextafter(period, angles.dtype.type(0))
            else:
                result[result == 0] = period
        else:
            below = result < -half if self == PhaseInterval.CENTERED_LEFT else result <= -half
            above = result >= half if self == PhaseInterval.CENTERED_LEFT else result > half
            result[below] += period
            result[above] -= period
        result[result == 0] = 0
        return result

    def input_range_label(self, accept_both_endpoints: bool) -> str:
        """Describe the accepted input bounds independently of the inverse branch."""
        return f"[{self.value[1:-1]}]" if accept_both_endpoints else self.value

    def to_unit_complex(self, values: "RealArray", *, accept_both_endpoints: bool = True) -> "ComplexArray":
        """Encode wrapped radians, allowing equivalent endpoint samples in the source precision."""
        positive = self in (PhaseInterval.POSITIVE_LEFT, PhaseInterval.POSITIVE_RIGHT)
        left_closed = self in (PhaseInterval.POSITIVE_LEFT, PhaseInterval.CENTERED_LEFT)
        low, high = (0.0, 2 * np.pi) if positive else (-np.pi, np.pi)
        if values.dtype.kind == "f":
            low, high = values.dtype.type(low), values.dtype.type(high)
        finite = np.isfinite(values)
        outside = finite & ((values < low) | (values > high))
        if not accept_both_endpoints:
            outside |= values == (high if left_closed else low)
        if outside.any():
            index = int(outside.argmax())
            raise ValueError(f"{np.count_nonzero(outside)} finite phase samples outside {self.input_range_label(accept_both_endpoints)}; "
                             f"first value: {values.flat[index]} rad.")
        result = np.empty(values.shape, dtype=np.result_type(values.dtype, np.complex128))
        # Calculate in the result precision, including for float16/float32 source arrays.
        angles = values.astype(result.real.dtype, copy=False)
        result.real[...] = values
        result.imag.fill(0)
        np.cos(angles, out=result.real, where=finite)
        np.sin(angles, out=result.imag, where=finite)
        # Both endpoints must yield exactly the same phasor, even for float32 radians.
        pi = values.dtype.type(np.pi) if values.dtype.kind == "f" else np.pi
        result[(values == pi) | (values == -pi)] = -1
        if positive:
            result[values == high] = 1
        return result

    def from_unit_complex(self, values: "ComplexArray", *, validate: bool = True) -> "RealArray":
        """Decode with atan2. Unit modulus allows eight epsilons of input precision."""
        finite = np.isfinite(values)
        if validate:
            with np.errstate(over="ignore", invalid="ignore"):
                modulus = np.abs(values)
                tolerance = 8 * np.finfo(values.real.dtype).eps
                outside = finite & (np.abs(modulus - 1) > tolerance)
            if outside.any():
                index = int(outside.argmax())
                raise ValueError(f"{np.count_nonzero(outside)} finite samples have non-unit magnitude; "
                                 f"first magnitude: {modulus.flat[index]}, allowed |magnitude − 1| ≤ {tolerance:.3g}.")
        # Resolve which side of the branch cut a complex64 sample lies on before wrapping.
        angles = self.wrap(np.arctan2(values.imag, values.real, dtype=np.result_type(values.real.dtype, np.float64)))
        if not finite.all():
            # A scalar has room for one marker: NaN takes priority, then the first infinity.
            invalid = values[~finite]
            markers = np.where(np.isfinite(invalid.real), invalid.imag, invalid.real)
            angles[~finite] = np.where(np.isnan(invalid), np.nan, markers)
        return angles
