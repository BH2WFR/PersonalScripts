"""View-dependent sampling of original XYZ records, independent of Qt and VTK."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from .coordinates import AxisMap

if TYPE_CHECKING:
    from .data_model import RealArray

AUTO_POINTS = -1
OVERVIEW_POINTS = 32_768
CONTEXT_POINTS = 4_096
CELL_DIVISIONS = 32
CHUNK_SIZE = 65_536
type Indices = NDArray[np.int64]
type Plane = tuple[float, float, float, float]


@dataclass(frozen=True)
class CloudPlan:
    """Visible-point budget and camera planes in the cropped cloud's XYZ units."""

    planes: tuple[Plane, ...]
    budget: int

    @classmethod
    def for_view(cls, frustum: NDArray[np.float64], maps: tuple[AxisMap, AxisMap, AxisMap],
                 budget: int, count: int, z_limits: tuple[float, float] | None) -> "CloudPlan":
        if count <= budget:
            return cls((), budget)
        x, y, z = maps
        planes: list[Plane] = []
        # Near/far clipping is fitted to the scene by VTK. The four side
        # planes determine the screen footprint independently of that fit.
        for a, b, c, d in frustum[:4]:
            planes.append((a * x.scale, b * y.scale, c * z.scale,
                           d + a * x.offset + b * y.offset + c * z.offset))
        if z_limits is not None:
            planes.extend(((0., 0., 1., -z_limits[0]), (0., 0., -1., z_limits[1])))
        return cls(tuple(planes), budget)


def _evenly_spaced(values: Indices, limit: int) -> Indices:
    if len(values) <= limit:
        return values
    return values[np.linspace(0, len(values) - 1, limit, dtype=np.int64)]


@dataclass(frozen=True, eq=False)
class CloudIndex:
    """Source row IDs grouped into occupied spatial cells with exact displayed bounds."""

    rows: Indices
    starts: Indices
    lower: NDArray[np.float64]
    upper: NDArray[np.float64]
    context: Indices

    @classmethod
    def build(cls, xyz: RealArray, displayed_z: RealArray, valid_rows: Indices) -> CloudIndex:
        """Index finite, visible records once, keeping the original data in the frame."""
        axes = (xyz[:, 0], xyz[:, 1], displayed_z)
        codes = np.zeros(len(valid_rows), dtype=np.int32)
        anchors: list[int] = []
        for axis in axes:
            values = np.asarray(axis[valid_rows], dtype=np.float64)
            imin, imax = int(values.argmin()), int(values.argmax())
            anchors.extend((int(valid_rows[imin]), int(valid_rows[imax])))
            low, high = float(values[imin]), float(values[imax])
            codes *= CELL_DIVISIONS
            if high > low:
                if not np.isfinite(high - low):
                    values *= 0.5
                    low, high = low * 0.5, high * 0.5
                bins = (values - low) / (high - low) * CELL_DIVISIONS
                codes += np.minimum(bins, CELL_DIVISIONS - 1).astype(np.int32)
        order = np.argsort(codes, kind="stable")
        rows = valid_rows[order]
        starts = np.r_[0, np.flatnonzero(np.diff(codes[order])) + 1].astype(np.int64, copy=False)
        lower = np.empty((len(starts), 3), dtype=np.float64)
        upper = np.empty_like(lower)
        for i, axis in enumerate(axes):
            values = axis[rows]
            lower[:, i] = np.minimum.reduceat(values, starts)
            upper[:, i] = np.maximum.reduceat(values, starts)
        # Keep sparse regions and all six extrema visible during the next
        # gesture. These are genuine source points, including clamped extrema.
        representatives = rows[_evenly_spaced(starts, CONTEXT_POINTS // 2)]
        background = _evenly_spaced(rows, CONTEXT_POINTS - len(representatives))
        context = np.unique(np.concatenate((representatives, background, np.asarray(anchors, dtype=np.int64))))
        return cls(rows, starts, lower, upper, context)

    def overview(self) -> Indices:
        """Bound the first render while the window fits its camera."""
        return np.union1d(_evenly_spaced(self.rows, OVERVIEW_POINTS - len(self.context)), self.context)

    def select(self, plan: CloudPlan, xyz: RealArray, displayed_z: RealArray) -> Indices:
        """Use whole cells directly and test only boundary cells point by point."""
        if len(self.rows) <= plan.budget:
            return self.rows
        inside = np.ones(len(self.starts), dtype=np.bool_)
        intersects = inside.copy()
        for plane in plan.planes:
            normal = np.asarray(plane[:3])
            a, b = self.lower * normal, self.upper * normal
            inside &= np.minimum(a, b).sum(axis=1) + plane[3] >= 0
            intersects &= np.maximum(a, b).sum(axis=1) + plane[3] >= 0
        if inside.all():
            return np.union1d(_evenly_spaced(self.rows, plan.budget), self.context)
        states = intersects.astype(np.int8) + inside  # 0 outside, 1 boundary, 2 inside
        runs = np.r_[0, np.flatnonzero(np.diff(states)) + 1]
        pieces: list[Indices] = []
        for i, cell in enumerate(runs):
            if not states[cell]:
                continue
            end = self.starts[runs[i + 1]] if i + 1 < len(runs) else len(self.rows)
            rows = self.rows[self.starts[cell]:end]
            if states[cell] == 2:
                pieces.append(rows)
                continue
            for offset in range(0, len(rows), CHUNK_SIZE):
                chunk = rows[offset:offset + CHUNK_SIZE]
                x = np.asarray(xyz[chunk, 0], dtype=np.float64)
                y = np.asarray(xyz[chunk, 1], dtype=np.float64)
                z = np.asarray(displayed_z[chunk], dtype=np.float64)
                keep = np.ones(len(chunk), dtype=np.bool_)
                for a, b, c, d in plan.planes:
                    keep &= a * x + b * y + c * z + d >= 0
                if keep.any():
                    pieces.append(chunk[keep])
        if not pieces:
            return self.context
        total = sum(map(len, pieces))
        if total <= plan.budget:
            selected = np.concatenate(pieces)
        else:
            ranks = np.linspace(0, total - 1, plan.budget, dtype=np.int64)
            selected = np.empty(plan.budget, dtype=np.int64)
            offset = first = 0
            for piece in pieces:
                stop = int(ranks.searchsorted(offset + len(piece)))
                selected[first:stop] = piece[ranks[first:stop] - offset]
                offset += len(piece)
                first = stop
        return np.union1d(selected, self.context)
