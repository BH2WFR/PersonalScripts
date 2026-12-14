"""Import Gmsh MSH geometry without remeshing or changing source units."""

from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from ..core.mesh_geometry import Indices, MeshTopology
from .gmsh_loader import gmsh_session, indexed_nodes


def _exterior_faces(blocks: list[np.ndarray], explicit: list[np.ndarray]) -> np.ndarray:
    """Keep volume faces seen once and not already drawn as surface elements."""
    # Match corner tags irrespective of winding. Keep the original orientation
    # for rendering, and compare fixed-size records instead of Python tuples.
    faces = np.concatenate([*blocks, *explicit], axis=0) if len(blocks) + len(explicit) > 1 else blocks[0]
    # Gmsh node tags are unsigned. Halve the key buffer for ordinary meshes.
    keys = faces.astype(np.uint32) if faces.max(initial=0) <= np.iinfo(np.uint32).max else faces.copy()
    keys.sort(axis=1)
    packed = keys.view(np.dtype((np.void, keys.shape[1] * keys.itemsize))).ravel()
    _, first, count = np.unique(packed, return_index=True, return_counts=True)
    keep = first[(count == 1) & (first < sum(map(len, blocks)))]
    keep.sort()
    return faces[keep]


def read_msh(path: Path) -> tuple[NDArray[np.float64], MeshTopology | None]:
    """Read all nodes, explicit lines and surfaces, and the skin of volume elements.

    Gmsh resolves ASCII/binary encodings and sparse tags. Higher-order elements
    use their primary corners. Volume connectivity and solver fields are not
    part of the viewer's polygonal model.
    """
    with path.open("rb") as stream:
        if stream.readline(128).strip() not in (b"$MeshFormat", b"$NOD"):
            raise ValueError("Expected a Gmsh MSH file starting with $MeshFormat or $NOD.")
    with gmsh_session("MSH") as gmsh:
        gmsh.merge(str(path))
        points, node_indices = indexed_nodes(gmsh, "MSH")
        mesh = gmsh.model.mesh
        lines: list[Indices] = []
        surfaces: dict[int, list[np.ndarray]] = {3: [], 4: []}
        for dimension in (1, 2):
            kinds, _, blocks = mesh.getElements(dimension)
            for kind, block in zip(kinds, blocks, strict=True):
                name, _, _, width, _, primary = mesh.getElementProperties(kind)
                ids = np.asarray(block).reshape(-1, width)[:, :primary]
                if dimension == 1 and primary == 2:
                    lines.append(node_indices(ids))
                elif dimension == 2 and primary in surfaces:
                    surfaces[primary].append(ids)
                else:
                    raise ValueError(f"Unsupported MSH element: {name}.")

        # Tetrahedra, pyramids, prisms and hexahedra. Count shared faces
        # across all volume types, including interfaces between unlike cells.
        volumes: dict[int, list[np.ndarray]] = {3: [], 4: []}
        for kind in mesh.getElementTypes(3):
            name, _, _, _, _, primary = mesh.getElementProperties(kind)
            widths = {4: (3,), 5: (3, 4), 6: (3, 4), 8: (4,)}.get(primary)
            if not widths:
                raise ValueError(f"Unsupported MSH volume element: {name}.")
            for width in widths:
                nodes = mesh.getElementFaceNodes(kind, width, primary=True)
                volumes[width].append(np.asarray(nodes).reshape(-1, width))

        faces: list[Indices] = []
        for width, blocks in surfaces.items():
            faces.extend(node_indices(block) for block in blocks)
            if volumes[width]:
                skin = _exterior_faces(volumes[width], blocks)
                if len(skin):
                    faces.append(node_indices(skin))
        if not lines and not faces:
            return points, None
        edges = (np.concatenate(lines) if len(lines) > 1 else lines[0] if lines
                 else np.empty((0, 2), dtype=np.int64))
        return points, MeshTopology(tuple(faces), edges)
