"""Interpret color samples stored after XYZ in ordinary numeric tables."""

from enum import StrEnum

import numpy as np

from .array_types import ColorArray, RealArray

COLOR_RANGE_HINT = ("Auto uses 0–1 unless a finite color value exceeds 1, then uses 0–255. "
                    "All color columns share the same range before cropping. "
                    "Values are clipped to the selected range. Nonfinite components become zero.")


class PointColorRange(StrEnum):
    """Input scale for the entire table, independent of the displayed crop."""

    AUTO = "Auto"
    UNIT = "0–1"
    BYTE = "0–255"


def point_colors(samples: RealArray, scale: PointColorRange) -> ColorArray:
    """Convert one or three color columns to RGB bytes without changing the source.

    Auto uses a shared unit scale unless a finite value exceeds one. Invalid
    components become zero and never remove a point with valid coordinates.
    """
    if samples.ndim != 2 or samples.shape[1] not in (1, 3):
        raise ValueError("Point colors need one grayscale column or three RGB columns.")
    block = 65536
    if scale == PointColorRange.AUTO:
        scale = PointColorRange.UNIT
        for start in range(0, len(samples), block):
            part = samples[start:start + block]
            if np.any((part > 1) & np.isfinite(part)):
                scale = PointColorRange.BYTE
                break
    rgb = np.empty((len(samples), 3), dtype=np.uint8)
    if samples.dtype == np.uint8 and scale == PointColorRange.BYTE:
        rgb[:] = samples
        return rgb
    # Bound scratch storage even for memory-mapped arrays. Convert grayscale
    # once, then let assignment broadcast the result to all three channels.
    work = np.empty((min(block, len(samples)), samples.shape[1]), dtype=np.float64)
    for start in range(0, len(samples), block):
        part = samples[start:start + block]
        values = work[:len(part)]
        values[:] = part
        if samples.dtype.kind == "f":
            values[~np.isfinite(values)] = 0
        if scale == PointColorRange.UNIT:
            np.clip(values, 0, 1, out=values)
            values *= 255
        else:
            np.clip(values, 0, 255, out=values)
        np.rint(values, out=values)
        rgb[start:start + block] = values
    return rgb
