"""Connectivity for imported polygonal surfaces, explicit edges and isolated vertices."""

from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from .array_types import ColorArray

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
    # Colors follow the grouped face order and the explicit edge order.
    face_colors: ColorArray | None = None
    edge_colors: ColorArray | None = None

    def without_colors(self) -> "MeshTopology":
        """Share connectivity while dropping both entity color tables."""
        return replace(self, face_colors=None, edge_colors=None)

    def validate(self, count: int) -> None:
        for cells in (*self.face_groups, self.edges):
            if cells.size and (cells.min() < 0 or cells.max() >= count):
                raise ValueError("A face or edge references a vertex outside the point table.")

    def cropped(self, count: int, rows: slice | Indices) -> "MeshTopology":
        """Keep complete cells in the raw point crop without renumbering their vertices."""
        present = np.zeros(count, dtype=np.bool_)
        present[rows] = True
        masks = [present[group].all(axis=1) for group in self.face_groups]
        groups = tuple(group[mask] for group, mask in zip(self.face_groups, masks, strict=True) if mask.any())
        edges = present[self.edges].all(axis=1)
        face_colors = self.face_colors
        if face_colors is not None and masks:
            face_colors = face_colors[np.concatenate(masks)]
        return MeshTopology(groups, self.edges[edges], face_colors,
                            self.edge_colors[edges] if self.edge_colors is not None else None)

    def render_cells(self, count: int, rows: Indices) -> tuple[Indices, Indices, Indices]:
        """Keep complete cells whose vertices survive a crop, and retain newly isolated points."""
        return self.render_geometry(count, rows)[:3]

    def remapped(self, count: int, rows: Indices) -> "MeshTopology":
        """Renumber complete cells for a sorted subset of the original vertex rows."""
        if len(rows) == count:
            return self
        remap = np.full(count, -1, dtype=np.int64)
        remap[rows] = np.arange(len(rows), dtype=np.int64)

        def select(cells: Indices) -> tuple[Indices, NDArray[np.bool_]]:
            mapped = remap[cells]
            keep = (mapped >= 0).all(axis=1)
            return mapped[keep], keep

        groups = [select(group) for group in self.face_groups]
        edges, edge_mask = select(self.edges)
        face_colors = self.face_colors
        if face_colors is not None and groups:
            face_colors = face_colors[np.concatenate([mask for _, mask in groups])]
        return MeshTopology(tuple(cells for cells, _ in groups if len(cells)), edges, face_colors,
                            self.edge_colors[edge_mask] if self.edge_colors is not None else None)

    def render_geometry(self, count: int, rows: Indices) -> tuple[
            Indices, Indices, Indices, ColorArray | None, ColorArray | None]:
        """Filter connectivity and corresponding colors with the same source-row masks."""
        mesh = self.remapped(count, rows)
        isolated = np.ones(len(rows), dtype=np.bool_)
        for cells in (*mesh.face_groups, mesh.edges):
            isolated[cells] = False
        groups = [_pack(group) for group in mesh.face_groups]
        faces = np.concatenate(groups) if groups else np.empty(0, dtype=np.int64)
        verts = _pack(np.flatnonzero(isolated).astype(np.int64, copy=False).reshape(-1, 1))
        return faces, _pack(mesh.edges), verts, mesh.face_colors, mesh.edge_colors
