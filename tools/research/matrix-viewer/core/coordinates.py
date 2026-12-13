"""Uniform sample coordinates shared by transforms, renderers and exports.

Requirements: numpy. Usage: imported by the viewer's data model and workspace.
"""

from dataclasses import dataclass
from enum import IntEnum

import numpy as np
from numpy.typing import ArrayLike, NDArray


from .array_types import RealArray


class Axis(IntEnum):
    """Coordinate indices shared by geometry, coloring and scaling controls."""

    X = 0
    Y = 1
    Z = 2


@dataclass(frozen=True)
class AxisMap:
    """Invertible affine map from source to displayed coordinates."""

    scale: float = 1.0
    offset: float = 0.0

    def forward(self, value: float) -> float:
        """Map a source coordinate to the display."""
        return value * self.scale + self.offset

    def inverse(self, value: float) -> float:
        """Recover the source coordinate from the display."""
        return (value - self.offset) / self.scale

    def array(self, values: ArrayLike) -> NDArray[np.float64]:
        """Map a numeric coordinate vector without modifying it."""
        return np.asarray(values, dtype=np.float64) * self.scale + self.offset

    def then(self, other: "AxisMap") -> "AxisMap":
        """Compose this map followed by another affine map."""
        return AxisMap(self.scale * other.scale, self.offset * other.scale + other.offset)


@dataclass(frozen=True)
class AxisCoordinates:
    """Positive, uniform sample spacing, physical unit and domain identity."""

    origin: float = 0.0
    spacing: float = 1.0
    unit: str = "sample"
    frequency: bool = False
    symbol: str | None = None

    @property
    def mapping(self) -> AxisMap:
        """Map absolute array indices to physical coordinates."""
        return AxisMap(self.spacing, self.origin)

    def values(self, start: int, count: int) -> NDArray[np.float64]:
        """Return the coordinates for a contiguous source-index range."""
        return self.mapping.array(np.arange(start, start + count, dtype=np.float64))

    def label(self, axis: str = "X") -> str:
        """Return a short axis label with its physical unit."""
        name = self.symbol or ('f' + axis.lower() if self.frequency else axis)
        return f"{name} ({self.unit})"


def reciprocal_unit(unit: str) -> str:
    """Express cycles per source unit, with common time-frequency abbreviations."""
    if unit == "s":
        return "Hz"
    if unit == "Hz":
        return "s"
    if unit.startswith("cycles/"):
        return unit[7:]
    return f"cycles/{unit}"


def coordinate_table(columns: tuple[RealArray, ...]) -> RealArray:
    """Stack coordinates without silently rounding integer values during promotion."""
    dtype = np.result_type(*(column.dtype for column in columns))
    if dtype.kind == "f" and all(column.dtype.kind in "biu" for column in columns):
        minimum = min(int(np.min(column)) for column in columns)
        maximum = max(int(np.max(column)) for column in columns)
        if minimum >= 0:
            dtype = np.dtype(np.uint64)
        elif maximum <= np.iinfo(np.int64).max:
            dtype = np.dtype(np.int64)
        else:
            raise ValueError("Signed coordinates and uint64 values cannot share an exact numeric dtype.")
    converted = [column.astype(dtype, copy=False) for column in columns]
    for source, result in zip(columns, converted, strict=True):
        if source.dtype.kind in "biu" and dtype.kind == "f":
            with np.errstate(invalid="ignore", over="ignore"):
                if not np.array_equal(result.astype(source.dtype), source):
                    raise ValueError("Coordinate layout would lose integer precision. Export the array without coordinates.")
    return np.column_stack(converted)
