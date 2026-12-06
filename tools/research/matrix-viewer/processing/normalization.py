"""Percentile clipping and linear range normalization for scalar data."""

from dataclasses import dataclass
from fractions import Fraction
import math

import numpy as np

from ..core.data_model import RealArray


DEFAULT_PERCENTILES = (1.0, 99.0)


def validate_percentiles(percentiles: tuple[float, float]) -> None:
    """Require increasing percentile ranks within the closed interval [0, 100]."""
    low, high = percentiles
    if not 0 <= low < high <= 100:
        raise ValueError("Input percentiles must satisfy 0 ≤ lower < upper ≤ 100.")


def clip_percentiles(values: RealArray, percentiles: tuple[float, float]) -> tuple[RealArray, str]:
    """Clamp finite samples to linear percentiles in source units. Nonfinite samples become NaN."""
    validate_percentiles(percentiles)
    integral = values.dtype.kind in "biu"
    samples = values.flatten() if integral else values[np.isfinite(values)]
    if not samples.size:
        raise ValueError("Cannot clip a matrix with no finite values.")
    positions = np.asarray(percentiles) / 100 * (samples.size - 1)
    left = np.floor(positions).astype(np.intp)
    right = np.ceil(positions).astype(np.intp)
    samples.partition(np.concatenate((left, right)))
    lower_samples, upper_samples = samples[left], samples[right]
    del samples
    weights = positions - left
    if integral:
        # Interpolate just the two bounds exactly, even for adjacent large uint64 values.
        bounds = [int(x) + (int(y) - int(x)) * Fraction(float(w))
                  for x, y, w in zip(lower_samples, upper_samples, weights, strict=True)]
        if all(bound.denominator == 1 for bound in bounds):
            lo, hi = (bound.numerator for bound in bounds)
            result = np.clip(values, values.dtype.type(lo), values.dtype.type(hi))
            return result, f"Clip P{percentiles[0]:g} to P{percentiles[1]:g}: [{lo}, {hi}]"
        low, high = (float(bound) for bound in bounds)
        data = values.astype(np.float64)
        if values.dtype.kind in "iu" and values.itemsize == 8:
            if any(not math.floor(bound) <= float(bound) <= math.ceil(bound) for bound in bounds):
                raise ValueError("Fractional percentile bounds exceed floating-point precision. "
                                 "Choose percentiles with integer bounds.")
            inside = (values >= math.ceil(bounds[0])) & (values <= math.floor(bounds[1]))
            with np.errstate(over="ignore", invalid="ignore"):
                if not np.array_equal(data[inside].astype(values.dtype), values[inside]):
                    raise ValueError("Fractional percentile bounds would lose integer precision inside the range.")
    else:
        data = values.astype(np.result_type(values.dtype, np.float64), copy=True)
        data[~np.isfinite(data)] = np.nan
        a, b = lower_samples.astype(data.dtype), upper_samples.astype(data.dtype)
        # A weighted sum avoids overflow when endpoints have opposite signs.
        bounds_float = [x * (1 - w) + y * w if x < 0 < y else x + (y - x) * w
                        for x, y, w in zip(a, b, weights, strict=True)]
        low, high = bounds_float
    np.clip(data, low, high, out=data)
    return data, f"Clip P{percentiles[0]:g} to P{percentiles[1]:g}: [{low:.12g}, {high:.12g}]"


@dataclass(frozen=True)
class Normalization:
    """Map finite extrema or two input percentiles to an increasing output range."""

    minimum: float = 0.0
    maximum: float = 1.0
    percentiles: tuple[float, float] | None = None
    clip: bool = True

    def __post_init__(self) -> None:
        if not (math.isfinite(self.minimum) and math.isfinite(self.maximum) and self.minimum < self.maximum):
            raise ValueError("Output minimum and maximum must be finite, with minimum below maximum.")
        if self.percentiles is not None:
            validate_percentiles(self.percentiles)

    def describe(self) -> str:
        """Describe the input references, extrapolation and output endpoints."""
        reference = "finite min/max"
        if self.percentiles is not None:
            low, high = self.percentiles
            reference = f"P{low:g} to P{high:g} ({'clip' if self.clip else 'extrapolate'})"
        return f"Normalize {reference} to [{self.minimum:g}, {self.maximum:g}]"


def normalize_values(values: RealArray, settings: Normalization) -> RealArray:
    """Normalize the selected samples together, preserving shape and marking gaps as NaN.

    Constant data maps to the output minimum. Coincident percentile values on
    varying data cannot define a slope and require a wider reference interval.
    """
    if not values.size or values.dtype.kind not in "biuf":
        raise ValueError("Normalization requires a nonempty real numeric channel.")
    percentiles = settings.percentiles
    if values.dtype.kind in "iu" and values.itemsize == 8:
        # Difference before float conversion keeps adjacent int64/uint64 values
        # distinct even near their limits. Anchor near the selected interval.
        origin = int(values.min() if percentiles is None else np.percentile(values, percentiles[0], method="lower"))
        base = np.uint64(origin % (1 << 64))
        unsigned = values.astype(np.uint64, copy=False)
        data = (unsigned - base).astype(np.float64)
        if percentiles is not None:
            below = values < origin
            data[below] = -(base - unsigned[below]).astype(np.float64)
    else:
        data = np.array(values, dtype=np.result_type(values.dtype, np.float64), copy=True)

    finite = np.isfinite(data)
    if not np.any(finite):
        raise ValueError("Cannot normalize a matrix with no finite values.")
    data[~finite] = np.nan
    low, high = np.nanmin(data), np.nanmax(data)
    if low == high:
        data[finite] = settings.minimum
        return data

    with np.errstate(over="ignore", invalid="ignore", under="ignore"):
        if not np.isfinite(high - low):
            # Linear percentile interpolation also subtracts adjacent values.
            data *= 0.5
            low, high = low * 0.5, high * 0.5
        if percentiles is not None:
            low, high = np.nanpercentile(data, percentiles)
            if low == high:
                raise ValueError("Both percentiles select the same value. Widen the percentile range or use min/max.")
            if settings.clip:
                np.clip(data, low, high, out=data)
        data -= low
        data /= high - low
        span = settings.maximum - settings.minimum
        if math.isfinite(span):
            upper = data == 1
            data *= span
            data += settings.minimum
            data[upper] = settings.maximum
        else:
            data = (1 - data) * settings.minimum + data * settings.maximum
    if np.any(finite & ~np.isfinite(data)):
        raise ValueError("Normalized values exceed the numeric range. Enable percentile clipping or reduce the output range.")
    return data
