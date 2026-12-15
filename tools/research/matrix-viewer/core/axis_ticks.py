"""Shared data-unit intervals for linear plot axes and 3D annotation boxes."""

import math
from collections.abc import Iterator
from dataclasses import dataclass

type AxisTicks = tuple[float, ...]
type SurfaceTicks = tuple[AxisTicks, ...]
type AxisRange = tuple[float, float]
FULL_AXIS_TICK_BUDGET = 8
MAX_GRID_INTERVALS = 512


def _steps(minimum: float) -> Iterator[float]:
    """Yield the first suitable step and larger alternatives for outward rounding."""
    if not math.isfinite(minimum) or minimum <= 0:
        return
    power = math.floor(math.log10(minimum))
    for exponent in range(power, min(power + 3, 309)):
        # Keep units and sub-unit intervals to one significant digit.
        factors = (1, 2, 3, 4, 5, 6, 8) if exponent < 1 else (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8)
        for factor in factors:
            step = float(f"{factor}e{exponent}")
            if math.isfinite(step) and step > 0 and (step >= minimum or math.isclose(step, minimum, rel_tol=1e-12)):
                yield step


def tick_step(minimum: float) -> float:
    """Round a minimum linear interval up to a preferred step, or zero if unavailable."""
    return next(_steps(minimum), 0.0)


def _index(value: float, step: float) -> float:
    quotient = value / step
    nearest = round(quotient)
    # Do not accidentally skip an exact boundary such as 0.3 / 0.1.
    return float(nearest) if abs(quotient - nearest) <= min(.125, 4 * math.ulp(quotient)) else quotient


def locked_ticks(lower: float, upper: float, step: float, pixels: int) -> tuple[float, ...]:
    """Extend the same grid across a new viewport without allocating offscreen ticks."""
    if not (step > 0 and math.isfinite(lower / step) and math.isfinite(upper / step)):
        return ()
    first, last = math.ceil(_index(lower, step)), math.floor(_index(upper, step))
    # A high-magnification lock followed by Fit can span billions of ticks.
    # Skip only overdraw at subpixel spacing, always retaining the grid origin.
    stride = max(1, math.ceil((last - first) / max(1, pixels)))
    return tuple(i * step for i in range(first + (-first % stride), last + 1, stride))


def axis_ticks(lower: float, upper: float, count: int, *, cover: bool = False) -> tuple[float, ...]:
    """Place zero-anchored ticks inside a plot or around a 3D data range.

    A covering range needs at least three labels to straddle zero. Generate
    values by integer index so panning never moves the origin of the grid.
    """
    span = upper - lower
    if not math.isfinite(span) or span <= 0 or count < 2:
        return ()
    for step in _steps(span / (count - 1)):
        if not math.isfinite(max(abs(lower), abs(upper)) / step):
            return ()
        start, end = _index(lower, step), _index(upper, step)
        first, last = (math.floor(start), math.ceil(end)) if cover else (math.ceil(start), math.floor(end))
        if last - first >= count:
            continue
        values = tuple(i * step for i in range(first, last + 1))
        if all(map(math.isfinite, values)) and all(a < b for a, b in zip(values, values[1:])):
            return values
    return ()


@dataclass(frozen=True)
class GridAxis:
    """A fixed coordinate interval and its corresponding world interval."""

    source: AxisRange
    world: AxisRange
    exact: bool

    @classmethod
    def create(cls, source: AxisRange, world: AxisRange, *, exact: bool) -> "GridAxis":
        """Enclose the source in round limits once, before camera transformations."""
        lower, upper = source
        if not exact:
            values = axis_ticks(lower, upper, FULL_AXIS_TICK_BUDGET, cover=True)
            if len(values) >= 2:
                length = world[1] - world[0]
                low = world[0] + (values[0] - lower) / (upper - lower) * length
                high = world[1] + (values[-1] - upper) / (upper - lower) * length
                if math.isfinite(low) and math.isfinite(high):
                    return cls((values[0], values[-1]), (low, high), False)
        return cls(source, world, exact)

    def ticks(self, magnification: float) -> AxisTicks:
        """Extend a zero-anchored grid across the whole box, independent of pan.

        Bound the line count at extreme zoom. Only the step changes with
        magnification. Explicit limits are also labeled when space permits.
        """
        lower, upper = self.source
        if upper <= lower:
            return ()
        intervals = max(2, round(min(MAX_GRID_INTERVALS, (FULL_AXIS_TICK_BUDGET - 1) * magnification)))
        values = axis_ticks(lower, upper, intervals + 1)
        if self.exact or len(values) < 2:
            margin = (upper - lower) * .4 / intervals
            return (lower, *(v for v in values if lower + margin < v < upper - margin), upper)
        return values

    def position(self, value: float) -> float:
        """Use the same source-to-world mapping for grid lines and text anchors."""
        lower, upper = self.source
        if value <= lower:
            return self.world[0]
        if value >= upper:
            return self.world[1]
        return self.world[0] + (value - lower) / (upper - lower) * (self.world[1] - self.world[0])


def tick_precision(value: float, spacing: float) -> int:
    """Keep adjacent labels distinct at large coordinate offsets."""
    if spacing and math.isfinite(value) and abs(value) > abs(spacing):
        return min(17, max(10, 2 + math.floor(math.log10(abs(value)) - math.log10(abs(spacing)))))
    return 10


def tick_text(value: float, spacing: float) -> str:
    """Format a linear tick without trailing zeros or negative zero."""
    if value == 0:
        return "0"
    return f"{value:.{tick_precision(value, spacing)}g}"
