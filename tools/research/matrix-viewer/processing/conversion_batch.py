"""Validate selected channels and stage conversion results before updating the workspace."""

from dataclasses import dataclass, replace
from typing import cast

import numpy as np

from .complex_merge import MergeMode, PhaseUnit, compose_components
from .data_conversion import UNIT_CONVERSIONS, Conversion, ConversionOptions, conversion_slice, run_conversion
from ..core.data_model import (Component, ComplexArray, Crop, Document, Limits, RealArray, Selection,
                         _extract_raw, image_channel_selection, select_image_member)
from .results import TransformRange, TransformResult


@dataclass(frozen=True)
class ConversionSource:
    """A snapshot of a highlighted row, including its own crop, slice and lazy image key."""

    group: int
    matrix: str
    channel: str
    document: Document
    selection: Selection
    crop: Crop
    limits: Limits
    image_key: str | None
    row: bool
    index: int | None

    @property
    def label(self) -> str:
        return f"{self.matrix} / {self.channel}"

    @property
    def kind(self) -> str:
        category = ("text" if self.document.is_text else "image" if self.document.is_image
                    else "complex" if self.document.is_complex else "real")
        return f"{self.selection.opening_mode(self.document).value} ({category})"


def validate_sources(sources: tuple[ConversionSource, ...], operation: Conversion | None = None) -> None:
    """Check compatibility before opening settings, without reading array samples."""
    if not sources:
        raise ValueError("Select at least one numeric matrix or channel.")
    if len({s.kind for s in sources}) != 1 or any(s.document.is_text for s in sources):
        examples = {s.kind: s.label for s in sources}
        raise ValueError("Select numeric matrices with the same opening mode and data category.\n"
                         + "\n".join(f"{label}: {kind}" for kind, label in examples.items()))
    if sources[0].document.is_complex and operation != Conversion.UNIT_TO_PHASE:
        components = {s.selection.component for s in sources}
        if Component.MAGNITUDE_DB in components:
            raise ValueError("Magnitude (dB) is a derived display channel. Select linear Magnitude for a linked conversion.")
        if components & {Component.REAL, Component.IMAGINARY} and components & {Component.MAGNITUDE, Component.PHASE}:
            raise ValueError("Choose Real and/or Imaginary, or Magnitude and/or Phase. "
                             "Cartesian and polar channels cannot be converted together.\n"
                             + "Selected components: " + ", ".join(c.value for c in Component if c in components))


def _convert_group(group: list[ConversionSource], options: ConversionOptions, name: str) -> TransformResult:
    first = group[0]
    doc, selection = first.document, first.selection
    if (options.full_complex or options.operation == Conversion.UNIT_TO_PHASE) and len(group) > 1:
        raise ValueError("For full complex input, select just one row per source matrix.")
    if first.image_key is not None and doc.key != first.image_key:
        doc = select_image_member(doc, first.image_key)
        selection = image_channel_selection(doc, selection)
    if options.range == TransformRange.SLICE and any(s.index is None for s in group):
        raise ValueError("Select a slice for every input before converting slices.")
    options = replace(options, row=first.row, index=first.index if first.index is not None else 0)
    if not doc.is_complex or options.full_complex or options.operation in UNIT_CONVERSIONS:
        label = f"{first.matrix} / Complex" if options.full_complex or options.operation == Conversion.UNIT_TO_PHASE else first.label
        return run_conversion(doc, selection, first.crop, first.limits, options, label, name)

    region = Crop() if options.range == TransformRange.FULL else first.crop
    parts: dict[Component, TransformResult] = {}
    for source in group:
        if (replace(source.selection, component=selection.component, db_floor=selection.db_floor) != selection
                or (options.range != TransformRange.FULL and source.crop != region)
                or (options.range == TransformRange.SLICE and (source.row, source.index) != (first.row, first.index))):
            raise ValueError("Linked components must use the same source axes, crop and slice for the selected range.")
        component_options = replace(options, apply_bounds=False) if source.selection.component == Component.PHASE else options
        parts[source.selection.component] = run_conversion(doc, source.selection, region, source.limits, component_options, source.label)
    converted = {key: cast(RealArray, part.document.numeric_array) for key, part in parts.items()}
    raw = cast(ComplexArray, _extract_raw(doc, selection, region))
    if options.range == TransformRange.SLICE:
        raw = cast(ComplexArray, conversion_slice(raw, region, options))
    only_wrap_phase = options.operation == Conversion.PHASE_WRAP and set(parts) == {Component.PHASE}
    if selection.component in (Component.REAL, Component.IMAGINARY):
        values = compose_components(converted.get(Component.REAL, raw.real), converted.get(Component.IMAGINARY, raw.imag),
                                    MergeMode.CARTESIAN)
    elif only_wrap_phase:
        # Wrapping changes only the branch used to read the angle. Rebuilding with
        # sin/cos would introduce a spurious imaginary part on the real axis.
        values = raw.copy()
    else:
        magnitude = converted.get(Component.MAGNITUDE)
        phase = converted.get(Component.PHASE)
        unit = PhaseUnit.DEGREES if phase is not None and options.operation == Conversion.RAD2DEG else PhaseUnit.RADIANS
        if phase is None or options.operation == Conversion.PHASE_WRAP:
            phase = np.where(np.isfinite(raw), np.angle(raw), np.nan)
        values = compose_components(np.abs(raw) if magnitude is None else magnitude, phase, MergeMode.POLAR, unit)
    channels = " + ".join(s.channel for s in group)
    label = name or f"{first.matrix} / {channels} · {options.operation.name}"
    result = parts[selection.component]
    description = "\n\n".join(part.document.conversion_provenance for part in parts.values())
    interval = options.phase_interval if options.operation == Conversion.PHASE_WRAP and Component.PHASE in parts else doc.phase_interval
    document = replace(result.document, array=values, phase_interval=interval, unit_phasor=only_wrap_phase and doc.unit_phasor,
                       conversion_provenance=f"Linked complex components: {channels}\n{description}")
    return TransformResult(document, label, replace(result.selection, component=selection.component) if result.selection else None)


def run_conversions(sources: tuple[ConversionSource, ...], options: ConversionOptions,
                    name: str = "") -> tuple[TransformResult, ...]:
    """Apply one operation per source. Return results only after the entire selection succeeds."""
    validate_sources(sources, options.operation)
    groups: dict[tuple[int, int], list[ConversionSource]] = {}
    for i, source in enumerate(sources):
        key = (source.group, source.selection.channel) if source.document.is_complex else (source.group, i)
        groups.setdefault(key, []).append(source)
    results: list[TransformResult] = []
    for group in groups.values():
        label = name if len(groups) == 1 or not name else f"{name} · {group[0].label}"
        try:
            results.append(_convert_group(group, options, label))
        except (ValueError, KeyError, ArithmeticError, MemoryError) as exc:
            raise ValueError(f"{group[0].label}: {exc}") from exc
    return tuple(results)
