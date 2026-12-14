"""Share the process-wide Gmsh session and node indexing for STEP and MSH imports."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from threading import Lock
from types import ModuleType

import numpy as np
from numpy.typing import NDArray

from ..core.mesh_geometry import Indices

_GMSH_LOCK = Lock()


@contextmanager
def gmsh_session(source: str) -> Iterator[ModuleType]:
    """Serialize Gmsh imports without modifying an existing external model."""
    try:
        import gmsh
    except (ImportError, OSError) as exc:
        raise ValueError(f"{source} import requires the gmsh Python package and its native library. "
                         "Install it in the viewer environment with python -m pip install gmsh.") from exc
    with _GMSH_LOCK:
        if gmsh.isInitialized():
            raise ValueError("Gmsh is already in use by another model in this process.")
        gmsh.initialize(readConfigFiles=False, interruptible=False)
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            yield gmsh
        except Exception as exc:
            raise ValueError(f"Cannot import {source} geometry: {exc}") from exc
        finally:
            gmsh.finalize()


def indexed_nodes(gmsh: ModuleType, source: str) -> tuple[NDArray[np.float64], Callable[[np.ndarray], Indices]]:
    """Return XYZ in node-tag order and a vectorized map to zero-based row indices."""
    tags, coordinates, _ = gmsh.model.mesh.getNodes()
    tags = np.asarray(tags)
    if not len(tags):
        raise ValueError(f"The {source} model has no mesh nodes.")
    points = np.asarray(coordinates, dtype=np.float64).reshape(-1, 3)
    if not np.all(tags[:-1] < tags[1:]):
        order = np.argsort(tags)
        tags, points = tags[order], points[order]
        if np.any(tags[:-1] == tags[1:]):
            raise ValueError(f"The {source} mesh contains duplicate node tags.")
    dense = int(tags[-1]) - int(tags[0]) == len(tags) - 1

    def node_indices(ids: np.ndarray) -> Indices:
        if dense:
            if ids.size and (ids.min() < tags[0] or ids.max() > tags[-1]):
                raise ValueError(f"The {source} mesh contains unknown node references.")
            return np.subtract(ids, tags[0], dtype=np.int64, casting="unsafe")
        indices = np.searchsorted(tags, ids)
        if (indices >= len(tags)).any() or not np.array_equal(tags[indices], ids):
            raise ValueError(f"The {source} mesh contains unknown node references.")
        return indices.astype(np.int64, copy=False)

    return points, node_indices
