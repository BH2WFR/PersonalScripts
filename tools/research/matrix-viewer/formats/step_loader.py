"""Tessellate STEP shapes for display with the optional Gmsh/OpenCASCADE backend."""

from pathlib import Path
from threading import Lock

import numpy as np
from numpy.typing import NDArray

from ..core.array_types import ColorArray
from ..core.mesh_geometry import Indices, MeshTopology

# The import worker pool can have overlapping jobs; Gmsh owns one process-wide model.
_GMSH_LOCK = Lock()


def read_step(path: Path) -> tuple[NDArray[np.float64], MeshTopology | None]:
    """Return display vertices in millimeters, surface triangles and sampled CAD curves."""
    points, topology, _ = read_colored_step(path)
    return points, topology


def read_colored_step(path: Path) -> tuple[NDArray[np.float64], MeshTopology | None, ColorArray | None]:
    """Tessellate per entity so each triangle and segment retains its CAD color."""
    try:
        import gmsh
    except (ImportError, OSError) as exc:
        raise ValueError("STEP import requires the gmsh Python package and its native library. "
                         "Install it in the viewer environment with python -m pip install gmsh.") from exc
    with _GMSH_LOCK:
        if gmsh.isInitialized():
            raise ValueError("Gmsh is already in use by another model in this process.")
        gmsh.initialize(readConfigFiles=False, interruptible=False)
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            gmsh.option.setString("Geometry.OCCTargetUnit", "MM")
            gmsh.option.setNumber("Geometry.OCCImportLabels", 1)
            gmsh.model.add("STEP preview")
            gmsh.model.occ.importShapes(str(path), highestDimOnly=False, format="step")
            gmsh.model.occ.synchronize()
            if not gmsh.model.getEntities():
                raise ValueError("This STEP file contains no displayable geometry.")
            gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 30)
            gmsh.model.mesh.generate(2)
            tags, coordinates, _ = gmsh.model.mesh.getNodes()
            if not len(tags):
                raise ValueError("No mesh vertices could be generated.")
            order = np.argsort(tags)
            sorted_tags = np.asarray(tags)[order]
            points = np.asarray(coordinates, dtype=np.float64).reshape(-1, 3)[order]

            def node_indices(ids: np.ndarray) -> Indices:
                indices = np.searchsorted(sorted_tags, ids)
                if (indices >= len(tags)).any() or not np.array_equal(sorted_tags[indices], ids):
                    raise ValueError("The STEP mesh contains unknown node references.")
                return indices.astype(np.int64, copy=False)

            # Gmsh returns transparent blue for an entity with no assigned color.
            inherited: dict[tuple[int, int], tuple[int, ...]] = {}
            for dim, tag in gmsh.model.getEntities(3):
                color = gmsh.model.getColor(dim, tag)
                if color[3]:
                    for boundary in gmsh.model.getBoundary([(dim, tag)], oriented=False):
                        inherited.setdefault(tuple(boundary), color)

            def cells(dim: int) -> tuple[tuple[Indices, ...], ColorArray | None]:
                groups: list[Indices] = []
                colors: list[tuple[int, ...]] = []
                for _, tag in gmsh.model.getEntities(dim):
                    color = gmsh.model.getColor(dim, tag)
                    if not color[3]:
                        color = inherited.get((dim, tag), color)
                    types, _, node_blocks = gmsh.model.mesh.getElements(dim, tag)
                    for kind, block in zip(types, node_blocks, strict=True):
                        _, _, _, width, _, primary = gmsh.model.mesh.getElementProperties(kind)
                        ids = np.asarray(block).reshape(-1, width)[:, :primary]
                        groups.append(node_indices(ids))
                        colors.append(color)
                rgb = None
                if any(c[3] for c in colors):
                    rgb = np.repeat(np.asarray(colors, dtype=np.uint8), [len(g) for g in groups], axis=0)
                return tuple(groups), rgb

            faces, face_colors = cells(2)
            curves, edge_colors = cells(1)
            edges = np.concatenate(curves) if curves else np.empty((0, 2), dtype=np.int64)
            vertex_colors = None
            for dim, tag in gmsh.model.getEntities(0):
                color = gmsh.model.getColor(dim, tag)
                if color[3]:
                    if vertex_colors is None:
                        vertex_colors = np.zeros((len(points), 4), dtype=np.uint8)
                    vertex_colors[node_indices(gmsh.model.mesh.getNodes(dim, tag)[0])] = color
            topology = MeshTopology(faces, edges, face_colors, edge_colors) if faces or edges.size else None
            return points, topology, vertex_colors
        except Exception as exc:
            raise ValueError(f"Cannot tessellate STEP geometry: {exc}") from exc
        finally:
            gmsh.finalize()
