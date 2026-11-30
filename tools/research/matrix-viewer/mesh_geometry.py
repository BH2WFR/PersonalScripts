"""Connectivity for imported polygonal surfaces, explicit edges and isolated vertices."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

type Indices = NDArray[np.int64]


def _pack(cells: Indices) -> Indices:
    """Prefix each VTK cell with its vertex count."""
    count, width = cells.shape
    packed = np.empty((count, width + 1), dtype=np.int64)
    packed[:, 0] = width
    packed[:, 1:] = cells
    return packed.ravel()


@dataclass(frozen=True)
class MeshTopology:
    """Faces grouped by vertex count and explicit two-vertex edges, using original row IDs."""

    face_groups: tuple[Indices, ...]
    edges: Indices

    def validate(self, count: int) -> None:
        for cells in (*self.face_groups, self.edges):
            if cells.size and (cells.min() < 0 or cells.max() >= count):
                raise ValueError("A face or edge references a vertex outside the point table.")

    def render_cells(self, count: int, rows: Indices) -> tuple[Indices, Indices, Indices]:
        """Keep complete cells whose vertices survive a crop, and retain newly isolated points."""
        remap = None
        if len(rows) != count:
            remap = np.full(count, -1, dtype=np.int64)
            remap[rows] = np.arange(len(rows), dtype=np.int64)
        isolated = np.ones(len(rows), dtype=np.bool_)

        def select(cells: Indices) -> Indices:
            if remap is not None:
                cells = remap[cells]
                cells = cells[(cells >= 0).all(axis=1)]
            isolated[cells] = False
            return _pack(cells)

        groups = [select(group) for group in self.face_groups]
        faces = np.concatenate(groups) if groups else np.empty(0, dtype=np.int64)
        lines = select(self.edges)
        verts = _pack(np.flatnonzero(isolated).astype(np.int64, copy=False).reshape(-1, 1))
        return faces, lines, verts
