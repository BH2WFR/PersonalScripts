"""Select full-resolution sampled inputs for transforms and channel merges."""

from dataclasses import dataclass, replace
from typing import cast

import numpy as np

from ..core.coordinates import AxisCoordinates
from ..core.data_model import (Array, Crop, Document, ImageMember, Limits, RealArray, Selection, ViewMode,
                               _extract, _extract_raw, apply_value_limits, is_phase_view, prepare_frame,
                               select_image_member)
from .results import TransformRange


@dataclass(frozen=True)
class TransformInput:
    """Selected numeric input, its grid and source-axis correspondence."""

    values: Array
    grids: tuple[AxisCoordinates, ...]
    source_axes: tuple[int, ...]
    range_label: str
    channel_label: str
    explicit_coordinates: bool = False


def transform_input(document: Document, selection: Selection, crop: Crop,
                    *, scope: TransformRange = TransformRange.FULL, display_component: bool = False,
                    image_key: str | None = None, row: bool = True, index: int = 0,
                    limits: Limits = Limits(), apply_bounds: bool = False) -> TransformInput:
    """Extract the chosen channel/region without changing source values.

    Args:
        document: Numeric source or image with retained original pixels.
        selection: Current axis/component interpretation.
        crop: Applied crop; ignored for full matrices/signals and full slices.
        scope: Full source, crop or one row/column slice.
        display_component: Use the interpreted scalar channel instead of the raw samples.
        image_key: Optional numeric image channel.
        row: Select a row when true, or a column when false.
        index: Source index for a slice.
        apply_bounds: Apply value bounds to the selected real samples.
        limits: Applied value bounds, used only when explicitly requested.

    Returns:
        Real/complex samples in signal or Y/X order with source coordinates.

    Raises:
        ValueError: Points, unsampled color composites, invalid bounds, or an XY
            sequence with invalid, duplicate or nonuniform coordinates.
    """
    if selection.mode == ViewMode.POINTS:
        raise ValueError("Transforms require a sampled signal or grid, not a point cloud.")
    if document.image_source is not None:
        key = image_key or document.key
        if key is None or key in (ImageMember.RGB_COLOR, ImageMember.RGBA_COLOR, ImageMember.MONO_COLOR):
            raise ValueError("Choose a numeric image channel or a grayscale fusion channel.")
        if key != document.key:
            document = select_image_member(document, key)
        selection = replace(selection, channel_axis=None, channel=0)
    region = crop if scope.uses_crop else Crop()
    explicit = selection.mode == ViewMode.XY
    if explicit:
        frame = prepare_frame(document, selection, Limits(), 2, region)
        assert frame.x_values is not None
        x = np.asarray(frame.x_values, dtype=np.float64)
        if not np.all(np.isfinite(x)) or len(x) < 2:
            raise ValueError("XY input needs at least two finite X coordinates.")
        order = np.argsort(x, kind="stable")
        x = x[order]
        delta = np.diff(x)
        if np.any(delta <= 0):
            raise ValueError("Transforms cannot use repeated X coordinates. Each X must have one sample.")
        spacing = float(np.median(delta))
        if not np.allclose(delta, spacing, rtol=1e-6, atol=spacing * 1e-9):
            raise ValueError("Transforms require uniformly spaced X coordinates. Resample this XY data explicitly first.")
        values = frame.scalar[order]
        grids = (AxisCoordinates(float(x[0]), spacing, "sample"),)
        source_axes = (selection.x_axis,)
    else:
        values = (_extract(document, selection, region)[0] if display_component
                  else _extract_raw(document, selection, region))
        if values.ndim not in (1, 2):
            raise ValueError("Select one scalar image/numeric channel before transforming.")
        source_axes = ((selection.y_axis, selection.x_axis) if selection.y_axis is not None else (selection.x_axis,))
        starts = (region.y_start, region.x_start) if values.ndim == 2 else (region.x_start,)
        grids = tuple(replace(document.axes[axis], origin=document.axes[axis].mapping.forward(start))
                      if document.axes else AxisCoordinates(float(start), unit="pixel" if document.is_image else "sample")
                      for axis, start in zip(source_axes, starts, strict=True))
    range_label = f"Crop: {region}" if scope.uses_crop else "Full input"
    if scope.is_slice:
        if values.ndim != 2:
            raise ValueError("A row/column slice requires a 2D matrix.")
        local = index - (region.y_start if row else region.x_start)
        if not 0 <= local < values.shape[0 if row else 1]:
            raise ValueError("The selected source slice is outside the input range.")
        values = values[local, :] if row else values[:, local]
        along = 1 if row else 0
        grids, source_axes = (grids[along],), (source_axes[along],)
        range_label = f"Slice: {'Row' if row else 'Column'} {index}; {range_label}"
    if apply_bounds and not is_phase_view(document, selection):
        if np.iscomplexobj(values):
            raise ValueError("Value bounds require a real display component, not full complex input.")
        if any(bound is not None and not np.isfinite(bound) for bound in (limits.lower, limits.upper)):
            raise ValueError("Value bounds must be finite.")
        if limits.lower is not None and limits.upper is not None and limits.lower > limits.upper:
            raise ValueError("Value minimum exceeds maximum.")
        shown, valid, _ = apply_value_limits(cast(RealArray, values), np.isfinite(values), limits)
        values = np.where(valid, shown, np.nan)
    channel = (document.key or "Value") if document.is_image else (
        selection.component.value if display_component else "Complex" if np.iscomplexobj(values) else "Value")
    if selection.channel_axis is not None:
        channel = f"Channel {selection.channel} / {channel}"
    return TransformInput(values, grids, source_axes, range_label, channel, explicit)
