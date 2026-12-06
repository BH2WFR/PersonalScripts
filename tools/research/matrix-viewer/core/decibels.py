"""Decibel scaling shared by the complex magnitude view and numeric conversions."""

import numpy as np

from .array_types import Array, RealArray


def decibels(values: Array, *, amplitude: bool, reference: float | None = None,
             floor: float | None = None) -> tuple[RealArray, float | np.floating]:
    """Scale finite samples relative to a fixed reference or the peak of the input."""
    dtype = np.result_type(values.dtype, np.complex128 if np.iscomplexobj(values) else np.float64)
    source = np.asarray(values, dtype=dtype)
    with np.errstate(divide="ignore", invalid="ignore", over="ignore", under="ignore"):
        magnitude = np.abs(source) if amplitude else source
        eligible = np.isfinite(source) & np.isfinite(magnitude) & (magnitude >= 0)
        if not np.any(eligible):
            raise ValueError("No finite nonnegative samples are available for the dB conversion.")
        if reference is None:
            peak = np.max(magnitude, where=eligible, initial=0)
            scale = peak if peak > 0 else 1.0
        else:
            scale = reference
        if not np.isfinite(scale) or scale <= 0:
            raise ValueError("The dB reference must be finite and greater than zero.")
        # Subtract logarithms so very large or small ratios remain representable.
        result = (20 if amplitude else 10) * (np.log10(magnitude) - np.log10(scale))
        if floor is not None:
            if not np.isfinite(floor) or floor >= 0:
                raise ValueError("The dB floor must be finite and negative.")
            result = np.maximum(result, floor)
        result = np.where(eligible, result, np.nan)
    if not np.any(np.isfinite(result)):
        raise ValueError("The conversion produced no finite samples. Check the input channel, operation and dB floor.")
    return result, scale
