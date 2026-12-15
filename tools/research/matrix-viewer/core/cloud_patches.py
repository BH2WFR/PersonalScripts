"""Display-only triangulation for dense, predominantly single-sided XYZ scans.

A fixed projection supplies candidate edges and scan spacing. Test support
and tangent planes in the original 3D coordinates, before any view scaling.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import IntEnum, StrEnum

import numpy as np

from .array_types import FloatArray, IndexArray
from .data_model import Frame, SurfaceData, sample_cloud

# Bound Qhull's working set independently of the interactive point budget.
MAX_PATCH_POINTS = 1_500_000
_BATCH = 65_536


class PatchStage(IntEnum):
    """Ordered units of work, independent of elapsed time."""

    NEIGHBORHOODS = 0
    PROJECTION = 1
    TRIANGULATION = 2
    FILTERING = 3
    DISPLAY = 4


type PatchProgress = Callable[[PatchStage, float], None]


class PatchPlane(StrEnum):
    """Projection used for candidate triangles, independent of the camera."""

    AUTO = "Auto"
    FIT = "Best fit"
    XY = "XY"
    XZ = "XZ"
    YZ = "YZ"


@dataclass(frozen=True)
class PatchSettings:
    """Neighborhood variances are ratios and distance limits are spacing multiples."""

    neighbors: int = 9
    min_width: float = 0.06
    roughness: float = 0.16
    density: float = 3.0
    projection: PatchPlane = PatchPlane.AUTO
    projected: float = 1.8
    spatial: float = 2.75
    normal: float = 0.55


def _support(points: FloatArray, settings: PatchSettings, progress: PatchProgress | None) -> tuple[FloatArray, FloatArray]:
    """Estimate pitch and tangent normals. Zero pitch excludes unreliable samples."""
    from scipy.spatial import cKDTree

    tree = cKDTree(points)
    pitch = np.empty(len(points))
    normals = np.empty_like(points)
    for start in range(0, len(points), _BATCH):
        block = slice(start, start + _BATCH)
        distances, ids = tree.query(points[block], k=settings.neighbors, workers=4)
        local = points[ids]
        local -= local.mean(axis=1, keepdims=True)
        values, vectors = np.linalg.eigh(local.transpose(0, 2, 1) @ local)
        normals[block] = vectors[:, :, 0]
        # Require a sheet, excluding line-like runs and volumetric scatter.
        spacing = (distances[:, 2] + distances[:, 3]) * 0.5
        reliable = ((values[:, 1] > settings.min_width * values[:, 2])
                    & (values[:, 0] < settings.roughness * values[:, 1])
                    & (distances[:, 6] <= 2.4 * spacing) & (distances[:, 1] >= 0.35 * spacing))
        pitch[block] = np.where(reliable, spacing, 0)
        if progress:
            progress(PatchStage.NEIGHBORHOODS, (start + len(local)) / len(points))
    # A few detached samples can otherwise estimate spacing from a distant sheet.
    positive = pitch[pitch > 0]
    if positive.size:
        pitch[pitch > settings.density * np.median(positive)] = 0
    return pitch, normals


def _project(xyz: FloatArray, plane: PatchPlane) -> tuple[FloatArray, FloatArray]:
    """Project a working copy and measure typical spacing in the scan plane."""
    from scipy.spatial import cKDTree

    xyz -= xyz.mean(axis=0)
    if plane in (PatchPlane.AUTO, PatchPlane.FIT):
        _, axes = np.linalg.eigh(xyz.T @ xyz)
        # Near an acquisition axis, keep the scan's grid aligned. On steep
        # flanks its spacing can be regular in projection but stretched in 3D.
        axis = int(np.argmax(abs(axes[:, 0])))
        if plane == PatchPlane.AUTO and abs(axes[axis, 0]) > 0.97:
            uv = np.delete(xyz, axis, axis=1)
        else:
            uv = xyz @ axes[:, 1:]
    else:
        uv = xyz[:, ["XYZ".index(axis_name) for axis_name in plane]]
    distances, _ = cKDTree(uv).query(uv, k=[3, 4], workers=4)
    return uv, distances.mean(axis=1)


def _triangles(points: FloatArray, rows: IndexArray, settings: PatchSettings,
               progress: PatchProgress | None) -> IndexArray:
    """Return VTK triangles, leaving gaps where either endpoint lacks support."""
    from scipy.spatial import Delaunay, QhullError

    empty = np.empty(0, dtype=np.int64)
    if len(points) < settings.neighbors:
        return empty
    pitch, normals = _support(points, settings, progress)
    supported = np.flatnonzero(pitch)
    if len(supported) < settings.neighbors:
        return empty
    if progress:
        progress(PatchStage.PROJECTION, 0.0)
    uv, projected_pitch = _project(points[supported], settings.projection)
    if progress:
        progress(PatchStage.TRIANGULATION, 0.0)
    try:
        candidates = Delaunay(uv).simplices
    except QhullError:
        return empty
    if progress:
        progress(PatchStage.FILTERING, 0.0)
    faces = np.empty((len(candidates), 4), dtype=np.int64)
    count = 0
    for start in range(0, len(candidates), _BATCH):
        projected = candidates[start:start + _BATCH]
        triangles = supported[projected]
        keep = np.ones(len(triangles), dtype=bool)
        for i, j in ((0, 1), (1, 2), (2, 0)):
            u, v = projected[:, i], projected[:, j]
            delta = uv[v] - uv[u]
            limit = settings.projected * np.minimum(projected_pitch[u], projected_pitch[v])
            keep &= np.einsum("ij,ij->i", delta, delta) <= limit ** 2
            a, b = triangles[:, i], triangles[:, j]
            edge = points[b] - points[a]
            length2 = np.einsum("ij,ij->i", edge, edge)
            keep &= length2 <= (settings.spatial * np.minimum(pitch[a], pitch[b])) ** 2
            for endpoint in (a, b):
                height = np.einsum("ij,ij->i", edge, normals[endpoint])
                keep &= height ** 2 <= settings.normal ** 2 * length2
        selected = rows[triangles[keep]]
        end = count + len(selected)
        faces[count:end, 0] = 3
        faces[count:end, 1:] = selected
        count = end
        if progress:
            progress(PatchStage.FILTERING, (start + len(triangles)) / len(candidates))
    faces.resize((count, 4), refcheck=False)
    return faces.ravel()


def patch_surface(frame: Frame, settings: PatchSettings = PatchSettings(),
                  progress: PatchProgress | None = None) -> SurfaceData:
    """Connect in-range samples and keep all other visible points.

    Progress reports the stage and its completed fraction. Projection and Qhull each run
    in one call, while neighborhood and triangle batches report partial work.
    """
    surface = sample_cloud(frame, None, max_count=MAX_PATCH_POINTS)
    count = len(surface.points)
    eligible = np.flatnonzero(frame.clip_kind[frame.valid] == 0)
    points = surface.points if len(eligible) == count else surface.points[eligible]
    faces = _triangles(points, eligible, settings, progress)
    if progress:
        progress(PatchStage.DISPLAY, 0.0)
    unconnected = np.ones(count, dtype=bool)
    unconnected[faces.reshape(-1, 4)[:, 1:]] = False
    isolated = np.flatnonzero(unconnected)
    verts = np.column_stack((np.ones_like(isolated), isolated)).ravel()
    return replace(surface, faces=faces, verts=verts)
