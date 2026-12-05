"""Numeric conversions that produce independent workspace matrices.

Requirements: numpy and the viewer data model. Usage: run_conversion in the
existing worker pool. Coordinates and source arrays are never transformed.
"""

from dataclasses import dataclass, replace
from enum import StrEnum
import math
from time import perf_counter
from typing import cast

import numpy as np

from .coordinates import AxisCoordinates
from .data_model import (Array, ComplexArray, Component, Crop, Document, Limits, RealArray, Selection, ViewMode,
                         copy_bounded_values, default_selection, is_phase_view, prepare_frame)
from .exporting import _coordinate_table
from .fourier import TransformRange, TransformResult
from .normalization import DEFAULT_PERCENTILES, Normalization, clip_percentiles, normalize_values
from .phase_wrap import PhaseInterval


class Conversion(StrEnum):
    """Numeric operations; dB power input is already a power quantity."""

    AMPLITUDE_DB = "Amplitude to dB (20 log10)"
    POWER_DB = "Power to dB (10 log10)"
    DEG2RAD = "Degrees to radians (deg2rad)"
    RAD2DEG = "Radians to degrees (rad2deg)"
    PHASE_WRAP = "Wrap phase (radians)"
    PHASE_TO_UNIT = "Wrapped phase to unit complex (cos + i sin)"
    UNIT_TO_PHASE = "Unit complex to wrapped phase (atan2)"
    ABSOLUTE = "Absolute value / magnitude"
    LOG10 = "Base-10 logarithm (log10)"
    LN = "Natural logarithm (ln)"
    AFFINE = "Linear scale + offset"
    NORMALIZE = "Normalize"
    VALUE_CLIP = "Crop by value"
    PERCENTILE_CLIP = "Clip by percentile"


class DBReference(StrEnum):
    """Reference for relative dB values; no physical unit is inferred."""

    PEAK = "Peak of selected input (0 dB)"
    FIXED = "Fixed reference"


DB_CONVERSIONS: frozenset[Conversion] = frozenset({Conversion.AMPLITUDE_DB, Conversion.POWER_DB})
UNIT_CONVERSIONS = frozenset({Conversion.PHASE_TO_UNIT, Conversion.UNIT_TO_PHASE})
COMPLEX_CONVERSIONS: frozenset[Conversion] = frozenset({Conversion.AMPLITUDE_DB, Conversion.ABSOLUTE, Conversion.AFFINE,
                                                        Conversion.UNIT_TO_PHASE})
DEFAULT_DB_FLOOR = -120.0


@dataclass(frozen=True)
class ConversionOptions:
    """Immutable source scope and arithmetic settings captured by the dialog."""

    operation: Conversion = Conversion.AMPLITUDE_DB
    range: TransformRange = TransformRange.FULL
    full_complex: bool = False
    apply_bounds: bool = False
    reference_mode: DBReference = DBReference.PEAK
    reference: float = 1.0
    db_floor: float | None = DEFAULT_DB_FLOOR
    gain: float = 1.0
    offset: float = 0.0
    row: bool = True
    index: int = 0
    normalization: Normalization = Normalization()
    clip_percentiles: tuple[float, float] = DEFAULT_PERCENTILES
    value_bounds: Limits = Limits(0, 1)
    phase_interval: PhaseInterval = PhaseInterval.POSITIVE_LEFT
    unit_interval: PhaseInterval | None = None
    accept_both_endpoints: bool = True


def can_convert_unit_phase(operation: Conversion, document: Document, selection: Selection) -> bool:
    """Check the representation before offering a unit-circle conversion."""
    if document.is_text or selection.mode not in (ViewMode.SIGNAL, ViewMode.MATRIX):
        return False
    if operation == Conversion.UNIT_TO_PHASE:
        return document.is_complex
    return not document.is_complex or is_phase_view(document, selection)


def can_clip_values(document: Document, selection: Selection) -> bool:
    """Use the viewer's geometry and complex-phase restrictions for fixed bounds."""
    return document.supports_crop and not is_phase_view(document, selection)


def validate_clip_bounds(bounds: Limits) -> None:
    """Require at least one finite bound; equal endpoints produce a constant."""
    lower, upper = bounds.lower, bounds.upper
    if lower is None and upper is None:
        raise ValueError("Enter a minimum, a maximum, or both.")
    if any(v is not None and not math.isfinite(v) for v in (lower, upper)):
        raise ValueError("Value bounds must be finite.")
    if lower is not None and upper is not None and lower > upper:
        raise ValueError("Minimum must be less than or equal to maximum.")


def convert_values(values: Array, options: ConversionOptions) -> tuple[Array, str]:
    """Convert scalar samples, keeping invalid samples as gaps.

    Args:
        values: One selected numeric channel or full complex samples.
        options: Numeric settings for the selected operation.

    Returns:
        Owned numeric array and a description of the applied formula.
        Real logs require positive inputs; power dB rejects negative samples
        as NaN. Zero dB inputs become the chosen floor, or -Inf without a floor.
        Amplitude dB uses magnitude and does not retain sign or phase.

    Raises:
        ValueError: Unsupported complex operation, invalid parameters, or no
            finite output. NaN/Inf inputs and overflow never become valid zeros.
    """
    operation = options.operation
    complex_input = np.iscomplexobj(values)
    if complex_input and operation not in COMPLEX_CONVERSIONS:
        raise ValueError("This operation requires a real channel. Select Real, Imaginary, Magnitude or Phase first.")
    if operation in UNIT_CONVERSIONS:
        interval = options.unit_interval or PhaseInterval.POSITIVE_LEFT
        if operation == Conversion.PHASE_TO_UNIT:
            encoded = interval.to_unit_complex(cast(RealArray, values), accept_both_endpoints=options.accept_both_endpoints)
            accepted = interval.input_range_label(options.accept_both_endpoints)
            return encoded, f"cos(phase) + i sin(phase), input {accepted} rad, inverse branch {interval.value}"
        if not complex_input:
            raise ValueError("atan2 conversion requires a complex matrix of unit magnitude.")
        return interval.from_unit_complex(cast(ComplexArray, values)), f"atan2(imaginary, real), output {interval.value} rad"
    if operation == Conversion.NORMALIZE:
        return normalize_values(cast(RealArray, values), options.normalization), options.normalization.describe()
    if operation == Conversion.PERCENTILE_CLIP:
        return clip_percentiles(cast(RealArray, values), options.clip_percentiles)
    if operation == Conversion.VALUE_CLIP:
        bounds = options.value_bounds
        validate_clip_bounds(bounds)
        real = cast(RealArray, values)
        valid = np.isfinite(real)
        if not valid.any():
            raise ValueError("Cannot clip a matrix with no finite samples.")
        lower, upper = bounds.lower, bounds.upper
        # Compare integers as integers, even beside float64's precision limit.
        integer = real.dtype.kind in "biu"
        below = valid & (real < (math.ceil(lower) if integer else lower)) if lower is not None else np.zeros_like(valid)
        above = valid & (real > (math.floor(upper) if integer else upper)) if upper is not None else np.zeros_like(valid)
        return copy_bounded_values(real, valid, below, above, bounds), f"Clamp values: minimum={lower}, maximum={upper}"
    if operation == Conversion.PHASE_WRAP:
        wrapped = options.phase_interval.wrap(cast(RealArray, values))
        if not np.any(np.isfinite(wrapped)):
            raise ValueError("Cannot wrap a phase channel with no finite angles.")
        return wrapped, f"Wrap radians to {options.phase_interval.value}"
    dtype = np.result_type(values.dtype, np.complex128 if complex_input else np.float64)
    source = np.asarray(values, dtype=dtype)
    valid = np.isfinite(source)
    description = operation.value
    with np.errstate(divide="ignore", invalid="ignore", over="ignore", under="ignore"):
        if operation in DB_CONVERSIONS:
            magnitude = np.abs(source) if operation == Conversion.AMPLITUDE_DB else source
            eligible = valid & np.isfinite(magnitude) & (magnitude >= 0)
            if not np.any(eligible):
                raise ValueError("No finite nonnegative samples are available for the dB conversion.")
            if options.reference_mode == DBReference.PEAK:
                peak = np.max(magnitude, where=eligible, initial=0)
                reference = peak if peak > 0 else 1.0
            else:
                reference = options.reference
            if not np.isfinite(reference) or reference <= 0:
                raise ValueError("The dB reference must be finite and greater than zero.")
            factor = 20 if operation == Conversion.AMPLITUDE_DB else 10
            # Subtract logarithms to avoid overflowing/underflowing the ratio.
            result = factor * (np.log10(magnitude) - np.log10(reference))
            if options.db_floor is not None:
                if not np.isfinite(options.db_floor) or options.db_floor >= 0:
                    raise ValueError("The dB floor must be finite and negative.")
                result = np.maximum(result, options.db_floor)
            result = np.where(eligible, result, np.nan)
            description = f"{factor} * log10({'abs(x)' if factor == 20 else 'x'} / {reference:.12g}); reference={options.reference_mode.value}; floor={options.db_floor}"
        elif operation == Conversion.DEG2RAD:
            result = np.deg2rad(source)
        elif operation == Conversion.RAD2DEG:
            result = np.rad2deg(source)
        elif operation == Conversion.ABSOLUTE:
            result = np.abs(source)
        elif operation in (Conversion.LOG10, Conversion.LN):
            valid &= source > 0
            result = np.log10(source) if operation == Conversion.LOG10 else np.log(source)
        elif operation == Conversion.AFFINE:
            if not np.isfinite(options.gain) or not np.isfinite(options.offset):
                raise ValueError("Scale and offset must be finite numbers.")
            result = source * options.gain + options.offset
            description = f"x * {options.gain:.12g} + {options.offset:.12g}"
        else:
            raise ValueError(f"Unsupported conversion: {operation}")
    result = np.where(valid, result, np.nan)
    if operation not in DB_CONVERSIONS:
        result[~np.isfinite(result)] = np.nan
    if not np.any(np.isfinite(result)):
        raise ValueError("The conversion produced no finite samples. Check the input channel, operation and dB floor.")
    return cast(Array, result), description


def conversion_slice(values: Array, crop: Crop, options: ConversionOptions) -> Array:
    """Extract the requested source row or column from a cropped matrix."""
    local = options.index - (crop.y_start if options.row else crop.x_start)
    if values.ndim != 2 or not 0 <= local < values.shape[0 if options.row else 1]:
        raise ValueError("The selected source slice is outside the current crop.")
    return values[local, :] if options.row else values[:, local]


def run_conversion(document: Document, selection: Selection, crop: Crop, limits: Limits,
                   options: ConversionOptions, source_name: str, name: str = "") -> TransformResult:
    """Convert a full channel, cropped region or selected slice in the worker.

    Args:
        document: Loaded numeric/image member; original storage is read-only.
        selection: Active interpretation and complex component.
        crop: Applied index crop; used for Crop and Slice scopes.
        limits: Applied value bounds, optionally used before conversion.
        options: Operation, source scope and numeric parameters.
        source_name: Human-readable source matrix/channel label.
        name: Optional result alias; blank derives a descriptive name.

    Returns:
        New document with physical axes and explicit XY/point interpretation.
        XY preserves repeated/irregular X and record order, converting only Y;
        points convert only Z. Image composites use their grayscale height.
        FFT/Laplace inverse records are not copied after changing sample values.

    Raises:
        ValueError: Invalid range, slice, parameters, complex bounds or operation.
        MemoryError: Insufficient memory for the full-resolution result.

    Side effects:
        Prints source, formula, scope, finite counts and elapsed calculation time.
    """
    started = perf_counter()
    if document.is_text:
        raise ValueError("String arrays support Raw data viewing only; data conversion is unavailable.")
    if options.operation == Conversion.VALUE_CLIP and not can_clip_values(document, selection):
        raise ValueError("Value cropping is unavailable for this geometry or complex phase channel.")
    if options.operation in UNIT_CONVERSIONS:
        if not can_convert_unit_phase(options.operation, document, selection):
            raise ValueError("Select a 1D signal or 2D grid: wrapped radians for cos/sin, or a complex matrix for atan2.")
        if options.apply_bounds:
            raise ValueError("Unit-circle conversion validates source samples before any value clamping or hiding.")
        options = replace(options, full_complex=options.operation == Conversion.UNIT_TO_PHASE,
                          unit_interval=options.unit_interval or document.phase_interval or PhaseInterval.POSITIVE_LEFT)
    full_complex = options.full_complex and document.is_complex
    if full_complex and options.apply_bounds:
        raise ValueError("Value bounds cannot be applied to full complex samples. Choose a real component.")
    region = Crop() if options.range == TransformRange.FULL else crop
    prepared_selection = replace(selection, component=Component.REAL) if full_complex else selection
    frame = prepare_frame(document, prepared_selection, limits if options.apply_bounds else Limits(), 2,
                          region, max_points=1)
    values: Array = frame.scalar
    if full_complex:
        raw = frame.numeric_raw
        if raw is None:
            raise ValueError("Full complex source samples are unavailable.")
        values = raw
    elif options.apply_bounds:
        values = np.where(frame.valid, frame.display_scalar, np.nan)
    starts = ((frame.y_grid, frame.y_start), (frame.x_grid, frame.x_start)) if values.ndim == 2 else ((frame.x_grid, frame.x_start),)
    grids = tuple(replace(grid, origin=grid.mapping.forward(start)) if grid is not None else
                  AxisCoordinates(float(start), unit="pixel" if document.is_image else "sample")
                  for grid, start in starts)
    scope = options.range.value
    if options.range != TransformRange.FULL:
        scope = f"{scope}; {region}"
    if options.range == TransformRange.SLICE:
        if selection.mode != ViewMode.MATRIX or values.ndim != 2:
            raise ValueError("Slice conversion requires a 2D matrix with a selected row/column.")
        values = conversion_slice(values, region, options)
        grids = (grids[1 if options.row else 0],)
        scope = f"{'Row' if options.row else 'Column'} {options.index}; {region}"
    converted, formula = convert_values(values, options)
    finite = int(np.count_nonzero(np.isfinite(converted)))
    sample_count = converted.size
    mode = ViewMode.SIGNAL if converted.ndim == 1 else ViewMode.MATRIX
    if selection.mode in (ViewMode.XY, ViewMode.POINTS):
        coordinates = frame.numeric_raw
        if coordinates is None:
            raise ValueError("Source coordinates are unavailable.")
        count = 1 if selection.mode == ViewMode.XY else 2
        converted = _coordinate_table((*tuple(cast(RealArray, coordinates[:, axis]) for axis in range(count)),
                                       cast(RealArray, converted)))
        mode, grids = selection.mode, ()
    channel = "Full complex values" if full_complex else "Grayscale height" if frame.composite else "Selected scalar channel"
    provenance = (f"Data conversion: {formula}\nSource: {source_name} / {channel}\nRange: {scope}\n"
                  f"Apply source value bounds: {options.apply_bounds}; {limits if options.apply_bounds else 'none'}\n"
                  f"Finite converted values: {finite:,} / {sample_count:,}. Coordinates retain source units/order.")
    interval = None
    if options.operation in UNIT_CONVERSIONS:
        interval = options.unit_interval
    elif options.operation == Conversion.PHASE_WRAP:
        interval = options.phase_interval
    result = Document(document.path, converted, axes=grids, conversion_provenance=provenance,
                      phase_interval=interval, unit_phasor=options.operation == Conversion.PHASE_TO_UNIT)
    result_name = name.strip() or f"{source_name} · {options.operation.name}"
    print(f"[Data conversion] {provenance}\nOutput: {converted.shape}, {converted.dtype}; {perf_counter() - started:.3f} s", flush=True)
    output_selection = default_selection(result, mode)
    if result.unit_phasor:
        output_selection = replace(output_selection, component=Component.PHASE)
    return TransformResult(result, result_name, output_selection)
