"""Independent matrix entries and non-destructive overlay coordinate alignment.

Requirements: numpy and the viewer's data loaders. Usage: imported by the Qt
workspace and renderers; this module has no GUI or polling dependencies.
"""

from dataclasses import dataclass, field, replace
from collections.abc import Sequence
from copy import deepcopy
from enum import StrEnum
from pathlib import Path
import re

import numpy as np

from .data_model import (BoolArray, Component, Crop, Document, FloatArray, Frame, Limits, RealArray,
                         OpeningMode, Selection, ViewMode, default_selection, load_document, select_image_member)
from .coordinates import AxisMap
from .import_catalog import ImportChoice
from .value_markers import MarkerStyle
from .render_style import DEFAULT_DASH_SCALE, DEFAULT_LINE_WIDTH, DEFAULT_POINT_SIZE, CurveStyle, ImageStyle, LineStyle, PointShape, SurfaceStyle

COLORS: tuple[str, ...] = ("#e53935", "#1976d2", "#279638", "#ab47bc", "#ef8c00", "#00a6a6", "#bc557f")
AUTO_HEIGHT_FRACTION = 0.3
type Setting = str | int | float | bool
type PlotRange = tuple[tuple[float, float], tuple[float, float]]


class Alignment(StrEnum):
    """Independent axis transformations, expressed in increasing coordinates."""

    ORIGINAL = "Original coordinates"
    START = "Start"
    CENTER = "Center"
    END = "End"
    STRETCH = "Stretch"


def align_axis(source: tuple[float, float], reference: tuple[float, float], mode: Alignment) -> AxisMap:
    """Align sample-center ranges; singleton spans remain centered without collapse.

    Args:
        source: Increasing source coordinate bounds.
        reference: Increasing target coordinate bounds.
        mode: Original, start/end, center or stretch.

    Returns:
        Positive-scale invertible transform, also for singleton arrays.
    """
    a, b = source
    c, d = reference
    if mode == Alignment.ORIGINAL:
        return AxisMap()
    if mode == Alignment.START:
        return AxisMap(offset=c - a)
    if mode == Alignment.END:
        return AxisMap(offset=d - b)
    if mode == Alignment.STRETCH and b > a and d > c:
        scale = (d - c) / (b - a)
        return AxisMap(scale, c - a * scale)
    return AxisMap(offset=(c + d - a - b) / 2)


def family(mode: ViewMode) -> ViewMode:
    """Treat indexed signals and explicit XY tables as compatible curves."""
    return ViewMode.SIGNAL if mode == ViewMode.XY else mode


@dataclass(frozen=True)
class PlotPresentation:
    """Editable settings of a single displayed entry or of the shared overlay."""

    slice_direction: int
    slice_index: int
    slice_selected: bool
    slice_auto_y: bool
    slice_style: str
    slice_lift: float
    slice_opacity: int
    slice_colors: tuple[str, str]
    signal_grid: bool
    derivative_grid: bool
    image_equal_xy: bool | None
    signal_equal_xy: bool
    derivative_equal_xy: bool
    material_color: str
    light_offset: tuple[float, float, float]
    mesh_lines: tuple[bool, bool]
    parallel: bool
    axis_scale: tuple[float, float, float]
    equal_xy: bool
    z_range: tuple[float, float] | None


@dataclass(eq=False)
class MatrixEntry:
    """One channel view with independently retained settings and a source group.

    matrix_uid groups channels of the same file/member in the selector tree.
    image_key can request a derived image member before its lazy conversion.
    """

    uid: int
    document: Document
    selection: Selection
    color: str
    visible: bool = True
    opacity: float = 0.65
    align_x: Alignment = Alignment.ORIGINAL
    align_y: Alignment = Alignment.ORIGINAL
    crop: Crop = field(default_factory=Crop)
    limits: Limits = field(default_factory=Limits)
    frame: Frame | None = None
    settings: dict[str, Setting] = field(default_factory=dict)
    revision: int = 0
    instance: int = 1
    name: str = ""
    matrix_uid: int = 0
    image_key: str | None = None
    align_z: Alignment = Alignment.ORIGINAL
    glossy_surface: bool = False
    presentation: PlotPresentation | None = None
    raw_column_width: int | None = None
    raw_hexadecimal: bool = False
    manual_ranges: dict[str, PlotRange] = field(default_factory=dict)
    is_workspace_copy: bool = False

    @property
    def opening_mode(self) -> OpeningMode:
        """Describe this entry using its saved selection, including while hidden."""
        return self.selection.opening_mode(self.document)

    @property
    def label(self) -> str:
        """Return an alias, optional short NPZ name, or full source identity."""
        if self.name:
            return self.name
        document = self.document
        if document.path.suffix.lower() == ".npz" and not document.include_file_prefix and document.key is not None:
            return f"{document.key} [{self.instance}]" if self.instance > 1 else document.key
        return self.source_label

    @property
    def source_label(self) -> str:
        """Keep the original identity available after a session-only rename."""
        document = self.document
        name = (f"{document.path.name} :: {document.key}"
                if document.key is not None and not document.is_image else document.path.name)
        return f"{name} [{self.instance}]" if self.instance > 1 else name


_DUPLICATE_SUFFIX = re.compile(r"_dup(?:_([1-9][0-9]*))?\Z")


def duplicate_names(labels: Sequence[str], existing: Sequence[str]) -> list[str]:
    """Allocate consecutive workspace aliases, continuing the same series when copying a copy."""
    highest: dict[str, int] = {}
    for label in (*existing, *labels):
        if match := _DUPLICATE_SUFFIX.search(label):
            base = label[:match.start()]
            highest[base] = max(highest.get(base, 0), int(match.group(1) or 1))
    names: list[str] = []
    for label in labels:
        base = _DUPLICATE_SUFFIX.sub("", label)
        number = highest.get(base, 0) + 1
        names.append(f"{base}_dup" if number == 1 else f"{base}_dup_{number}")
        highest[base] = number
    return names


def duplicate_matrix(members: tuple[MatrixEntry, ...]) -> tuple[MatrixEntry, ...]:
    """Copy one group's sample storage for detached channel snapshots on the worker."""
    original = members[0].document
    if original.image_source is None:
        document = replace(original, array=np.array(original.array, copy=True, order="K"),
                           topology=deepcopy(original.topology))
        return tuple(replace(member, document=document) for member in members)

    pixels = original.image_source.pixels
    source = replace(original.image_source, pixels=np.array(pixels, copy=True, order="K"))
    documents: dict[int, Document] = {}
    for member in members:
        doc = member.document
        if id(doc) in documents:
            continue
        if doc.key is not None and np.shares_memory(doc.array, pixels):
            documents[id(doc)] = select_image_member(replace(doc, image_source=source), doc.key)
        else:
            # Copy computed channels exactly; recomputing luminance can change the last bits.
            array = source.pixels if doc.array is pixels else np.array(doc.array, copy=True, order="K")
            documents[id(doc)] = replace(doc, image_source=source, array=array)
    return tuple(replace(member, document=documents[id(member.document)]) for member in members)


@dataclass(frozen=True)
class ChannelChoice:
    """One selectable channel, shown as a child or a single-channel matrix row."""

    label: str
    component: Component = Component.REAL
    image_key: str | None = None
    channel: int = 0


def channel_choices(entry: MatrixEntry) -> tuple[ChannelChoice, ...]:
    """List image members, complex components or interpreted numeric channels.

    Args:
        entry: Source matrix and its current axis interpretation.

    Returns:
        Available channels; each can be checked independently. Ordinary scalar
        matrices have one Value channel, displayed directly on the matrix row.
    """
    document, selection = entry.document, entry.selection
    if document.image_source is not None:
        return tuple(ChannelChoice(key, image_key=key) for key in document.keys)
    components = tuple(Component) if np.iscomplexobj(document.array) else (Component.REAL,)
    channels = (range(document.array.shape[selection.channel_axis])
                if selection.channel_axis is not None else (0,))
    return tuple(ChannelChoice(
        f"Channel {channel} / {component.value}" if selection.channel_axis is not None and np.iscomplexobj(document.array)
        else f"Channel {channel}" if selection.channel_axis is not None
        else component.value if np.iscomplexobj(document.array) else "Value",
        component, channel=channel) for channel in channels for component in components)


def active_channel(entry: MatrixEntry) -> ChannelChoice:
    """Describe the currently selected channel without allocating other choices."""
    document, selection = entry.document, entry.selection
    if document.image_source is not None:
        key = entry.image_key or document.key
        return ChannelChoice(key or "Value", image_key=key)
    component = selection.component
    label = (f"Channel {selection.channel} / {component.value}" if selection.channel_axis is not None and np.iscomplexobj(document.array)
             else f"Channel {selection.channel}" if selection.channel_axis is not None
             else component.value if np.iscomplexobj(document.array) else "Value")
    return ChannelChoice(label, component, channel=selection.channel)


@dataclass(frozen=True)
class LoadedFile:
    """Supported members plus explicit diagnostics for rejected archive members."""

    documents: tuple[Document, ...]
    errors: tuple[str, ...] = ()


def load_file(path: Path, key: str | None = None, choices: tuple[ImportChoice, ...] | None = None) -> LoadedFile:
    """Load selected archive/Excel members and their individual table ranges.

    Without explicit choices, the legacy NPZ/MAT path expands supported members
    and reports skipped errors; Excel defaults to its first worksheet. The GUI
    inspects all archive/table metadata first and supplies explicit choices.

    Args:
        path: One user-selected source file.
        key: Optional first member to select.
        choices: Explicit selected members/ranges; only these are read. A failed
            selected member rejects the batch instead of changing the workspace.
            A split_axis expands one numeric 3D member into separate 2D views.

    Returns:
        Supported documents in stable member order, with the requested member first.

    Raises:
        ValueError: No supported members, or an explicitly requested invalid member.
        OSError: File read failure.
    """
    if choices is not None:
        if not choices:
            raise ValueError("Select at least one matrix or worksheet.")
        expanded: list[Document] = []
        for choice in choices:
            document = load_document(path, choice.key, region=choice.region,
                                     header=choice.header, delimiter=choice.delimiter,
                                     allow_3d=choice.split_axis is not None, ply_vertices_only=choice.ply_vertices_only)
            if path.suffix.lower() == ".npz":
                document = replace(document, include_file_prefix=choice.include_file_prefix)
            if choice.split_axis is None:
                expanded.append(document)
                continue
            axis = choice.split_axis
            if document.is_image or document.array.ndim != 3 or axis not in (0, 1, 2):
                raise ValueError(f"{path.name} :: {choice.key}: channel splitting requires a numeric 3D array and axis 0, 1 or 2.")
            # Moving the channel axis produces views, not one full array copy per
            # channel. Each 2D view retains its source buffer after file closure.
            for index, channel in enumerate(np.moveaxis(document.array, axis, 0)):
                label = f"{document.key or path.stem} [axis {axis.value}, channel {index}]"
                expanded.append(replace(document, array=channel, keys=(), key=label, split_axis=int(axis),
                                        import_provenance=f"Split {document.key or path.name}, shape={document.array.shape}, "
                                                          f"axis={axis.value}, channel={index} (zero-based)."))
        selected_documents = tuple(expanded)
        for document in selected_documents:
            default_selection(document)
        return LoadedFile(selected_documents)
    if path.suffix.lower() == ".npz":
        loaded = np.load(path, allow_pickle=False)
        if not isinstance(loaded, np.lib.npyio.NpzFile):
            raise ValueError(f"{path.name}: the contents are not an NPZ archive.")
        with loaded as archive:
            keys = tuple(archive.files)
        if key is not None and key not in keys:
            raise ValueError(f"NPZ member {key!r} was not found in {path.name}.")
        first = None
    else:
        first = load_document(path, key)
        if path.suffix.lower() != ".mat":
            return LoadedFile((first,))
        keys = first.keys
        key = first.key
    ordered = ((key,) + tuple(name for name in keys if name != key)) if key is not None else keys
    documents: list[Document] = []
    errors: list[str] = []
    for name in ordered:
        try:
            document = first if first is not None and name == first.key else load_document(path, name)
            default_selection(document)
            documents.append(document)
        except (ValueError, OSError, TypeError) as exc:
            if name == key:
                raise ValueError(f"{path.name} :: {name}: {exc}") from exc
            errors.append(f"{path.name} :: {name}: {exc}")
    if not documents:
        raise ValueError("No supported matrices in this archive.\n" + "\n".join(errors))
    return LoadedFile(tuple(documents), tuple(errors))


def coordinate_bounds(frame: Frame) -> tuple[tuple[float, float], tuple[float, float]]:
    """Get source sample-center bounds, using actual X/XYZ for coordinate tables."""
    def finite_bounds(values: RealArray) -> tuple[float, float]:
        finite = values[np.isfinite(values)]
        return (float(np.min(finite)), float(np.max(finite))) if finite.size else (0.0, 0.0)

    if frame.point_coordinates is not None:
        return finite_bounds(frame.point_coordinates[:, 0]), finite_bounds(frame.point_coordinates[:, 1])
    if frame.x_values is not None:
        return finite_bounds(frame.x_values), (0.0, 0.0)
    x = (float(frame.x_start), float(frame.x_start + frame.scalar.shape[-1] - 1))
    y = ((float(frame.y_start), float(frame.y_start + frame.scalar.shape[0] - 1))
         if frame.scalar.ndim == 2 else (0.0, 0.0))
    return ((frame.x_mapping.forward(x[0]), frame.x_mapping.forward(x[1])),
            (frame.y_mapping.forward(y[0]), frame.y_mapping.forward(y[1])))


def height_bounds(frame: Frame, height: float) -> tuple[float, float]:
    """Get full-resolution visible Z bounds after the positive height multiplier.

    Args:
        frame: Applied crop and value bounds; hidden/invalid samples are omitted.
        height: Positive 3D height multiplier, before overlay Z alignment.

    Returns:
        Scaled minimum and maximum, or (0, 0) when no valid values remain.
        Constant surfaces retain their actual height without color-range padding.
        Reductions avoid allocating a copy of the full filtered array.
    """
    first = int(np.argmax(frame.valid)) if frame.valid.size else 0
    if not frame.valid.size or not frame.valid.flat[first]:
        return 0.0, 0.0
    initial = frame.display_scalar.flat[first]
    low = float(np.min(frame.display_scalar, where=frame.valid, initial=initial))
    high = float(np.max(frame.display_scalar, where=frame.valid, initial=initial))
    return low * height, high * height


def overlay_auto_height(entries: Sequence[MatrixEntry], reference: MatrixEntry) -> float:
    """Choose a shared surface scale from all visible, automatically scaled layers.

    Args:
        entries: Visible entries with prepared frames. Manual multipliers are
            excluded; point clouds keep their physical scale of one.
        reference: Alignment reference, defining the reference plane size.

    Returns:
        Positive multiplier fitting the combined Z span to 30% of the reference
        plane size. With an automatic reference, account for each layer's Z
        alignment before measuring that span. Source samples are not changed.
    """
    frame = reference.frame
    if frame is None or frame.scalar.ndim != 2:
        return 1.0
    ref_auto = bool(reference.settings.get("auto_height", True))
    reference_bounds = height_bounds(frame, 1) if ref_auto and any(
        entry.uid != reference.uid and entry.align_z != Alignment.ORIGINAL for entry in entries) else frame.limits
    bounds: list[tuple[float, float]] = []
    for entry in entries:
        current = entry.frame
        if current is None or current.scalar.ndim != 2 or not entry.settings.get("auto_height", True):
            continue
        low, high = current.limits
        if ref_auto and entry.uid != reference.uid and entry.align_z != Alignment.ORIGINAL:
            source = height_bounds(current, 1)
            mapping = align_axis(source, reference_bounds, entry.align_z)
            low, high = mapping.forward(source[0]), mapping.forward(source[1])
        bounds.append((low, high))
    if not bounds:
        return 1.0
    low, high = min(low for low, _ in bounds), max(high for _, high in bounds)
    span = high - low
    if span <= 0:
        span = max(abs(low) * 1e-6, 1.0)
    extent = max(frame.scalar.shape[1] * frame.x_mapping.scale,
                 frame.scalar.shape[0] * frame.y_mapping.scale)
    return extent * AUTO_HEIGHT_FRACTION / span


@dataclass(frozen=True, eq=False)
class RenderLayer:
    """Immutable render snapshot; workers never access Qt widget state."""

    uid: int
    label: str
    frame: Frame
    color: str
    opacity: float
    x: AxisMap = AxisMap()
    y: AxisMap = AxisMap()
    height: float = 1.0
    point_size: float = 2.0
    clip_color: str = "#ff0000"
    threshold: float | None = None
    data_key: tuple[object, ...] = ()
    z: AxisMap = AxisMap()
    markers: MarkerStyle = MarkerStyle()
    image_style: ImageStyle = ImageStyle.IMAGE
    image_point_size: float = DEFAULT_POINT_SIZE
    surface_style: SurfaceStyle = SurfaceStyle.SURFACE
    profile_point_size: float = DEFAULT_POINT_SIZE
    profile_line_width: float = DEFAULT_LINE_WIDTH
    profile_curve_style: CurveStyle = CurveStyle.LINE
    profile_line_style: LineStyle = LineStyle.SOLID
    profile_point_shape: PointShape = PointShape.CIRCLE
    profile_dash_scale: float = DEFAULT_DASH_SCALE

    @property
    def z_mapping(self) -> AxisMap:
        """Map source heights into the 3D scene: height multiplier, then Z alignment.

        This map affects geometry only; 2D images, profiles, derivatives and
        numeric exports retain their existing source value semantics.
        """
        return AxisMap(self.height).then(self.z)

    @property
    def signature(self) -> tuple[object, ...]:
        """Small identity key for avoiding unchanged image/mesh rebuilds."""
        return (self.uid, self.label, id(self.frame), self.color, self.opacity, self.x, self.y,
                self.height, self.point_size, self.clip_color, self.z, self.markers,
                self.image_style, self.image_point_size, self.surface_style, self.profile_point_size, self.profile_line_width,
                self.profile_curve_style, self.profile_line_style, self.profile_point_shape)


@dataclass(frozen=True, eq=False)
class ProfileSeries:
    """Original signal or selected source slice, with display-only X alignment."""

    layer: RenderLayer
    values: RealArray
    shown: RealArray
    valid: BoolArray
    clipped: BoolArray
    source_x: RealArray
    mapping: AxisMap
    index: int | None = None
    row: bool = True

    @property
    def key(self) -> tuple[object, ...]:
        """Cache calculations independently of color, alignment and selection."""
        data = self.layer.data_key or (id(self.layer.frame.scalar), id(self.layer.frame.valid))
        return (self.layer.uid, data,
                self.layer.frame.value_limits, self.row, self.index, self.layer.threshold)

    @property
    def label(self) -> str:
        """Describe the actual source row/column after coordinate alignment."""
        suffix = f" / {'Row' if self.row else 'Column'} {self.index}" if self.index is not None else ""
        return f"{self.layer.label}{suffix}"


def profile_series(layer: RenderLayer, row: bool = True, position: float = 0) -> ProfileSeries | None:
    """Sample the nearest source row/column at a shared display position.

    Returns None for point clouds or slices outside this layer. Derivatives use
    original X coordinates; stretching never resamples or changes source values.
    """
    frame = layer.frame
    if frame.point_coordinates is not None:
        return None
    index: int | None = None
    if frame.scalar.ndim == 2:
        coordinate = (layer.y if row else layer.x).inverse(position)
        source = (frame.y_mapping if row else frame.x_mapping).inverse(coordinate)
        start = frame.y_start if row else frame.x_start
        extent = frame.scalar.shape[0 if row else 1]
        if source < start - 0.5 or source >= start + extent - 0.5:
            return None
        index = int(np.floor(source + 0.5))
        local = index - start
        samples = (local, slice(None)) if row else (slice(None), local)
        values, shown = frame.scalar[samples], frame.display_scalar[samples]
        valid, clipped = frame.valid[samples], frame.clip_kind[samples] != 0
        x_start = frame.x_start if row else frame.y_start
        mapping = frame.x_mapping if row else frame.y_mapping
        x = mapping.array(np.arange(x_start, x_start + len(values), dtype=np.float64))
    else:
        values, shown, valid, clipped = frame.scalar, frame.display_scalar, frame.valid, frame.clip_kind != 0
        x = frame.x_values if frame.x_values is not None else np.arange(frame.x_start, frame.x_start + len(values), dtype=np.float64)
    return ProfileSeries(layer, values, shown, valid, clipped, x, layer.x if row else layer.y, index, row)
