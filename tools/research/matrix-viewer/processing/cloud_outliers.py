"""Full-resolution, one-sided outlier detection in unscaled source XYZ coordinates."""

from dataclasses import dataclass
from enum import StrEnum
from threading import Event

import numpy as np
from scipy.spatial import cKDTree

from ..core.data_model import Crop, Document, FilterMode, Limits, OpeningMode, RealArray, Selection, ViewMode, default_selection, prepare_frame
from .results import TransformResult


class OutlierMethod(StrEnum):
    STATISTICAL = "Statistical (SOR)"
    RADIUS = "Radius"


@dataclass(frozen=True)
class OutlierOptions:
    method: OutlierMethod = OutlierMethod.STATISTICAL
    neighbors: int = 20
    deviation: float = 2.0
    radius: float = 1.0
    cropped: bool = False


@dataclass(frozen=True)
class OutlierPreview:
    result: TransformResult | None
    kept_points: RealArray
    rejected_points: RealArray
    kept: int
    rejected: int
    invalid: int


def filter_cloud(document: Document, selection: Selection, crop: Crop, limits: Limits, label: str,
                 options: OutlierOptions, cancel: Event | None = None) -> OutlierPreview:
    """Classify finite source records and prepare a bounded, independently colored preview.

    Current crop uses the sample and XYZ bounds as inclusion tests, even for a
    clamped Z display. Returned coordinates retain source precision and ordering.
    """
    if selection.opening_mode(document) != OpeningMode.CLOUD or document.topology is not None:
        raise ValueError("Open the source as a point cloud without edges or faces.")
    region = crop if options.cropped else Crop()
    bounds = Limits(limits.lower, limits.upper, FilterMode.HIDE) if options.cropped else Limits()
    frame = prepare_frame(document, selection, bounds, 2, region, max_points=1)
    coordinates = frame.point_coordinates
    if coordinates is None:
        raise ValueError("No XYZ coordinates are available.")
    invalid = int(np.count_nonzero(~np.isfinite(coordinates).all(axis=1)))
    points = coordinates[frame.valid]
    colors = None
    if frame.vertex_colors is not None:
        rows = frame.point_source_indices
        if rows is None:
            rows = np.flatnonzero(frame.valid) + frame.x_start
        else:
            rows = rows[frame.valid]
        colors = frame.vertex_colors[rows]
    del frame, coordinates
    count, k = len(points), options.neighbors
    if count < 2:
        raise ValueError("The selected range needs at least two finite XYZ points.")
    if not 1 <= k < count:
        raise ValueError(f"The selected range has {count:,} finite points. Choose a neighbor count from 1 to {count - 1:,}.")
    if options.method == OutlierMethod.RADIUS and not (np.isfinite(options.radius) and options.radius > 0):
        raise ValueError("Enter a positive finite radius in source coordinate units.")
    if options.method == OutlierMethod.STATISTICAL and not (np.isfinite(options.deviation) and options.deviation >= 0):
        raise ValueError("Enter a finite, nonnegative standard deviation multiplier.")
    if cancel is not None and cancel.is_set():
        raise InterruptedError("Point cloud filtering cancelled.")
    tree = cKDTree(points)
    distances = np.empty(count, dtype=np.float64)
    # Bound the temporary (distance, index) tables even when many neighbors are requested.
    block = max(1, min(32768, 524288 // (k + 1)))
    for start in range(0, count, block):
        if cancel is not None and cancel.is_set():
            raise InterruptedError("Point cloud filtering cancelled.")
        part = slice(start, start + block)
        if options.method == OutlierMethod.STATISTICAL:
            nearest, _ = tree.query(tree.data[part], k=k + 1)
            distances[part] = nearest[:, 1:].mean(axis=1)
        else:
            # The query point itself occupies one zero-distance slot (also with duplicates).
            kth, _ = tree.query(tree.data[part], k=[k + 1])
            distances[part] = kth[:, 0]
    if options.method == OutlierMethod.STATISTICAL:
        threshold = float(distances.mean() + options.deviation * distances.std())
        rule = f"Mean distance to {k} neighbors ≤ {threshold:.9g} (mean + {options.deviation:g} SD)"
    else:
        threshold = options.radius
        rule = f"At least {k} other points within radius {threshold:.9g}"
    keep = distances <= threshold
    retained = points[keep]
    removed = np.flatnonzero(~keep)
    scope = f"Current crop: {region}, Z bounds {bounds.lower} to {bounds.upper}" if options.cropped else "Full point cloud"
    description = (f"{options.method.value} outlier removal — {label}\n{scope}\n{rule}\n"
                   f"Kept {len(retained):,}; outliers {len(removed):,}; nonfinite XYZ in spatial crop {invalid:,}.")
    result = None
    if len(retained):
        output = Document(document.path, retained, is_xyz_source=True, csv_headers=("X", "Y", "Z"),
                          conversion_provenance=description, vertex_colors=colors[keep] if colors is not None else None)
        result = TransformResult(output, f"{label} · {options.method.value} filtered", default_selection(output, ViewMode.POINTS))
    kept_preview = np.linspace(0, len(retained) - 1, min(100_000, len(retained)), dtype=np.intp)
    removed_preview = np.linspace(0, len(removed) - 1, min(25_000, len(removed)), dtype=np.intp)
    return OutlierPreview(result, retained[kept_preview], points[removed[removed_preview]], len(retained), len(removed), invalid)
