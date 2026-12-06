"""Tessellate STEP shapes for display with the optional Gmsh/OpenCASCADE backend."""

from pathlib import Path
from threading import Lock

import numpy as np
from numpy.typing import NDArray

from ..core.mesh_geometry import Indices, MeshTopology

# The import worker pool can have overlapping jobs; Gmsh owns one process-wide model.
_GMSH_LOCK = Lock()


def read_step(path: Path) -> tuple[NDArray[np.float64], MeshTopology | None]:
    """Return display vertices in millimeters, surface triangles and sampled CAD curves."""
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

            def cells(dim: int) -> tuple[Indices, ...]:
                types, _, node_blocks = gmsh.model.mesh.getElements(dim)
                groups: list[Indices] = []
                for kind, block in zip(types, node_blocks, strict=True):
                    _, _, _, width, _, primary = gmsh.model.mesh.getElementProperties(kind)
                    ids = np.asarray(block).reshape(-1, width)[:, :primary]
                    indices = np.searchsorted(sorted_tags, ids)
                    if (indices >= len(tags)).any() or not np.array_equal(sorted_tags[indices], ids):
                        raise ValueError("The STEP mesh contains unknown node references.")
                    groups.append(indices.astype(np.int64, copy=False))
                return tuple(groups)

            faces, curves = cells(2), cells(1)
            edges = np.concatenate(curves) if curves else np.empty((0, 2), dtype=np.int64)
            return points, MeshTopology(faces, edges) if faces or edges.size else None
        except Exception as exc:
            raise ValueError(f"Cannot tessellate STEP geometry: {exc}") from exc
        finally:
            gmsh.finalize()
