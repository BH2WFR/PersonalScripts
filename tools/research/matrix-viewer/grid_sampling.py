"""Viewport-based sampling for regular grids. All bounds use local source indices."""

from dataclasses import dataclass
import math

import numpy as np
from numpy.typing import NDArray

from .coordinates import AxisMap

AUTO_EDGE = -1
OVERVIEW_EDGE = 192
REFINE_DELAY_MS = 150
type Bounds = tuple[int, int, int, int]  # inclusive left, right, top, bottom


@dataclass(frozen=True)
class GridPlan:
    """An aligned grid over the visible rectangle; optionally retain a coarse surround."""

    bounds: Bounds
    step: int

    @classmethod
    def for_view(cls, bounds: Bounds, edge: int) -> "GridPlan":
        left, right, top, bottom = bounds
        span = max(right - left + 1, bottom - top + 1)
        step = 1 << (max(1, math.ceil(span / edge)) - 1).bit_length()
        return cls(bounds, step)

    def indices(self, shape: tuple[int, int], *, surround: bool = False
                ) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
        left, right, top, bottom = self.bounds
        def axis(size: int, low: int, high: int) -> NDArray[np.int64]:
            start = low // self.step * self.step
            end = min(size - 1, math.ceil(high / self.step) * self.step)
            samples = np.arange(start, end + 1, self.step, dtype=np.int64)
            extra = np.array([end], dtype=np.int64)
            if surround:
                # Keep the rest of the surface available during the next pan/orbit.
                outer = max(self.step, math.ceil(size / 32))
                extra = np.concatenate((extra, np.arange(0, size, outer, dtype=np.int64),
                                        np.array([size - 1], dtype=np.int64)))
            return np.union1d(samples, extra)
        return axis(shape[0], top, bottom), axis(shape[1], left, right)


@dataclass(frozen=True, eq=False)
class GridTiles:
    """Conservative height bounds for frustum culling, computed once per source crop."""

    size: int
    low: NDArray[np.float64]
    high: NDArray[np.float64]
    all_valid: bool

    @classmethod
    def from_values(cls, values: np.ndarray, valid: NDArray[np.bool_]) -> "GridTiles":
        height, width = values.shape
        size = min(32, max(16, math.ceil(max(height, width) / 128)))
        starts = np.arange(0, width, size)
        low = np.empty((math.ceil(height / size), len(starts)), dtype=np.float64)
        high = np.empty_like(low)
        all_valid = True
        for i, start in enumerate(range(0, height, size)):
            strip = values[start:start + size]
            mask = valid[start:start + size]
            if not mask.all():
                all_valid = False
                strip = np.where(mask, strip, np.nan)
            low[i] = np.fmin.reduceat(np.fmin.reduce(strip, axis=0), starts)
            high[i] = np.fmax.reduceat(np.fmax.reduce(strip, axis=0), starts)
        # A surface cell straddling a tile edge can pass through the frustum
        # even when its corner samples lie on opposite sides of the screen.
        for extrema, combine in ((low, np.fmin), (high, np.fmax)):
            extrema[:, :-1] = combine(extrema[:, :-1], extrema[:, 1:])
            extrema[:-1] = combine(extrema[:-1], extrema[1:])
        return cls(size, low, high, all_valid)

    def visible_bounds(self, planes: NDArray[np.float64], shape: tuple[int, int],
                       x: AxisMap, y: AxisMap, z: AxisMap) -> Bounds | None:
        """Find tiles intersecting all six world-space camera planes."""
        height, width = shape
        rows = np.arange(self.low.shape[0])[:, None] * self.size
        cols = np.arange(self.low.shape[1]) * self.size
        # Tiles include the cells extending to the next tile's first row/column.
        xa, xb = x.array(cols), x.array(np.minimum(cols + self.size, width - 1))
        ya, yb = y.array(rows), y.array(np.minimum(rows + self.size, height - 1))
        za, zb = z.array(self.low), z.array(self.high)
        visible = np.isfinite(za) & np.isfinite(zb)
        for a, b, c, d in planes:
            visible &= (np.maximum(a * xa, a * xb) + np.maximum(b * ya, b * yb)
                        + np.maximum(c * za, c * zb) + d >= 0)
        iy, ix = np.nonzero(visible)
        if not ix.size:
            return None
        return (max(0, int(ix.min()) * self.size - 1),
                min(width - 1, (int(ix.max()) + 1) * self.size + 1),
                max(0, int(iy.min()) * self.size - 1),
                min(height - 1, (int(iy.max()) + 1) * self.size + 1))
