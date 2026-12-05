"""Half-open phase intervals for real angles and the phase view of complex results."""

from enum import StrEnum
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from .data_model import RealArray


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
