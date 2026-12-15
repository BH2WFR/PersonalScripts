"""Represent matrix documents and prepare linked views from their source values.

Requirements: numpy and opencv-python.
Usage: imported by the viewer; CPU preparation can run in a worker thread.
Numeric rank 3 is accepted only on request for splitting before workspace use.
Unicode/byte strings use raw-only frames with no numeric buffers or meshes.
Document.numeric_array guards processing boundaries against string sources.
Complex phase views ignore Z/value bounds while retaining spatial crops.
Nonfinite complex source samples produce phase gaps, even when atan2 would
otherwise return a finite angle; zero complex samples retain NumPy's zero angle.
Sampled grids retain every valid vertex, even isolated vertices that cannot form
a surface cell. 2D and 3D point renderers share these original sample positions.
Data-extrema scans are explicit viewer actions; frame preparation computes only
the finite bounds required by rendering and does not collect infinity counts.
"""

from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, cast

import cv2
import numpy as np

from .array_types import (Array, BoolArray, ClipArray, ColorArray, ComplexArray, FloatArray, IndexArray,
                          IntegerScalar, RealArray, RealScalar, SourceArray, StringArray)
from .decibels import decibels
from .source_types import EXCEL_EXTENSIONS, IMAGE_EXTENSIONS, TEXT_EXTENSIONS, ImageMetadata
from .array_validation import STRING_KINDS
from .mesh_geometry import MeshTopology
from .point_table import PointColorRange, point_colors
from .phase_wrap import PhaseInterval
from .coordinates import Axis, AxisCoordinates, AxisMap
from .grid_sampling import AUTO_EDGE, OVERVIEW_EDGE, GridPlan, GridTiles
from .cloud_sampling import AUTO_POINTS, OVERVIEW_POINTS, CloudIndex, CloudPlan

if TYPE_CHECKING:
    from .cloud_patches import PatchSettings
    from ..processing.fourier import TransformRecord
    from ..processing.laplace import LaplaceRecord

COLORMAPS: tuple[str, ...] = ("viridis", "cividis", "gray", "plasma", "inferno", "magma", "turbo", "coolwarm")
DEFAULT_CLIP_COLOR = "#ff0000"
LUMINANCE_WEIGHTS: tuple[float, float, float] = (0.2126, 0.7152, 0.0722)
DEFAULT_MAX_POINTS = AUTO_POINTS


class ImageMember(StrEnum):
    """Source channels and derived image matrices exposed like NPZ members."""

    RED = "R"
    GREEN = "G"
    BLUE = "B"
    ALPHA = "A"
    MONO = "Monochrome"
    RGB_GRAY = "RGB fusion (grayscale)"
    RGB_MEAN = "RGB mean (grayscale)"
    RGBA_GRAY = "RGBA fusion (grayscale with alpha)"
    RGBA_MEAN = "RGBA mean (grayscale with alpha)"
    RGB_COLOR = "RGB color"
    RGBA_COLOR = "RGBA color"
    MONO_COLOR = "Monochrome color"


ALPHA_GRAYSCALE = (ImageMember.RGBA_GRAY, ImageMember.RGBA_MEAN)
WHITE_BACKGROUND = (255, 255, 255)


@dataclass(frozen=True)
class ImageSource:
    """Shared original pixels and header metadata retained across member changes.

    Pixels use RGB/RGBA or monochrome/monochrome-alpha ordering. Selecting a
    source channel returns a view; derived matrices never overwrite this buffer.
    """

    pixels: RealArray
    channels: tuple[ImageMember, ...]
    metadata: ImageMetadata

    @property
    def keys(self) -> tuple[str, ...]:
        """List native and derived channels for loaded or generated images."""
        members = tuple(channel.value for channel in self.channels)
        if ImageMember.RED in self.channels:
            members += (ImageMember.RGB_GRAY.value, ImageMember.RGB_MEAN.value)
        if ImageMember.ALPHA in self.channels:
            members += (ImageMember.RGBA_GRAY.value,)
            if ImageMember.RED in self.channels:
                members += (ImageMember.RGBA_MEAN.value,)
        if ImageMember.RED in self.channels:
            members += (ImageMember.RGB_COLOR.value,)
        if ImageMember.ALPHA in self.channels:
            members += (ImageMember.RGBA_COLOR.value,)
        return members + (ImageMember.MONO_COLOR.value,)

    def member_label(self, key: str) -> str:
        """Use the source's M/A channel names for gray images with transparency."""
        if ImageMember.MONO in self.channels:
            if key == ImageMember.MONO and ImageMember.ALPHA in self.channels:
                return "M grayscale (ignore alpha)"
            if key == ImageMember.RGBA_GRAY:
                return "MA grayscale (with alpha)"
            if key == ImageMember.RGBA_COLOR:
                return "MA color"
        return key

    @property
    def layout(self) -> str:
        """Return the decoded channel layout, independently of the file mode."""
        if ImageMember.MONO in self.channels:
            return "Monochrome + alpha" if ImageMember.ALPHA in self.channels else "Monochrome"
        return "RGBA" if ImageMember.ALPHA in self.channels else "RGB"


class FilterMode(StrEnum):
    """Treatment of finite values outside the selected numeric interval."""

    CLAMP = "Clamp"
    HIDE = "Hide outside"


class ExportMode(StrEnum):
    """Numeric processing applied when saving the current cropped array."""

    CROP = "Crop only (source values)"
    PROCESSED = "Crop + value bounds"


class ViewMode(StrEnum):
    """Interpretation of spatial dimensions, independent of array rank."""

    MATRIX = "matrix"
    SIGNAL = "signal"
    XY = "xy"
    POINTS = "points"
    RAW = "raw"


class Component(StrEnum):
    """Real-valued representation of a complex array."""

    REAL = "Real"
    IMAGINARY = "Imaginary"
    MAGNITUDE = "Magnitude"
    PHASE = "Phase (rad)"
    MAGNITUDE_DB = "Magnitude (dB)"


class OpeningMode(StrEnum):
    """User-facing interpretation of a workspace entry, including connectivity."""

    SIGNAL = "1D uniform signal"
    XY = "1D XY samples"
    MATRIX = "2D regular grid"
    CLOUD = "3D point cloud"
    MODEL = "3D model"
    RAW = "Raw data only"

    @property
    def data_name(self) -> str:
        """Name the current interpretation in menus and data export controls."""
        if self == OpeningMode.CLOUD:
            return "point cloud"
        if self == OpeningMode.MODEL:
            return "3D model"
        return "matrix"

    @property
    def data_title(self) -> str:
        """Use sentence case without lowercasing 3D."""
        name = self.data_name
        return name[0].upper() + name[1:]


@dataclass(frozen=True)
class Document:
    """An open numeric array and the archive/image metadata needed by the UI.

    NPY arrays may be read-only memory maps. NPZ/MAT contain only the selected
    variable in memory; archive handles are closed before this object returns.
    """

    path: Path
    array: SourceArray
    keys: tuple[str, ...] = ()
    key: str | None = None
    is_image: bool = False
    image_source: ImageSource | None = None
    csv_headers: tuple[str, ...] = ()
    axes: tuple[AxisCoordinates, ...] = ()
    transform: "TransformRecord | None" = None
    laplace: "LaplaceRecord | None" = None
    complex_provenance: str = ""
    conversion_provenance: str = ""
    import_provenance: str = ""
    # Explicit split imports initially open as matrices, even for 2/3-row slices.
    split_axis: int | None = None
    # Import display preference only; source path and archive key stay intact.
    include_file_prefix: bool = True
    is_xyz_source: bool = False
    topology: MeshTopology | None = None
    phase_interval: PhaseInterval | None = None
    unit_phasor: bool = False
    vertex_colors: ColorArray | None = None
    alpha_background: tuple[int, int, int] = WHITE_BACKGROUND

    @property
    def point_color_columns(self) -> int:
        """Return the optional color width for ordinary XYZM or XYZRGB columns."""
        if (self.is_image or self.is_xyz_source or self.array.ndim != 2
                or self.array.shape[1] not in (4, 6) or self.is_complex or self.is_text):
            return 0
        return self.array.shape[1] - 3

    def coordinate_axes(self, mode: ViewMode) -> tuple[int, ...]:
        """Return valid coordinate axes, preferring records stored one per row."""
        if self.array.ndim != 2 or self.is_complex or self.is_text:
            return ()
        count = 2 if mode == ViewMode.XY else 3
        return tuple(axis for axis in (1, 0) if self.array.shape[axis] == count or
                     (mode == ViewMode.POINTS and axis == 1 and self.point_color_columns))

    @property
    def has_model_colors(self) -> bool:
        """Whether any source vertex, explicit edge or face has a color table."""
        mesh = self.topology
        return self.vertex_colors is not None or (mesh is not None and
                (mesh.face_colors is not None or mesh.edge_colors is not None))

    def without_model_colors(self) -> "Document":
        """Create a colorless document sharing the immutable XYZ and connectivity buffers."""
        if self.point_color_columns:
            return replace(self, array=self.array[:, :3], csv_headers=self.csv_headers[:3], axes=(),
                           is_xyz_source=True, vertex_colors=None,
                           conversion_provenance="Removed color columns from the full XYZ table.")
        return replace(self, vertex_colors=None, topology=self.topology.without_colors() if self.topology else None,
                       conversion_provenance="Removed vertex, edge and face colors from the full geometry.")

    @property
    def supports_crop(self) -> bool:
        """PLY opened with connectivity keeps its complete geometry in every view."""
        return self.topology is None or self.path.suffix.lower() != ".ply"

    @property
    def is_text(self) -> bool:
        """Identify fixed-width Unicode/byte strings without parsing their values."""
        return self.array.dtype.kind in STRING_KINDS

    @property
    def numeric_array(self) -> Array:
        """Return numeric source storage; text sources reject numeric operations."""
        if self.is_text:
            raise ValueError("String arrays support Raw data viewing only; numeric operations are unavailable.")
        return cast(Array, self.array)

    @property
    def is_complex(self) -> bool:
        """Identify complex storage independently of the displayed component.

        The dtype is the persistent flag in NPY/MAT, including arrays whose
        imaginary part is entirely zero. Derived real display channels do not
        change this source identity.
        """
        return self.array.dtype.kind == "c"


@dataclass(frozen=True)
class Selection:
    """Axis assignment and indices into the original array.

    x_axis is the sample/column axis; y_axis is the row axis. A channel index
    of -1 requests RGB composition, with luminance for the surface/profile.
    Other, unused axes are indexed by the matching entries in slices.
    XY/point modes instead use coordinate_axis (0 = coordinate rows, 1 =
    coordinate columns) and coordinate_order to assign X/Y[/Z] components.
    """

    mode: ViewMode
    x_axis: int
    y_axis: int | None
    channel_axis: int | None
    channel: int
    slices: tuple[int, ...]
    component: Component = Component.REAL
    coordinate_axis: int | None = None
    coordinate_order: tuple[int, ...] = (0, 1, 2)
    db_floor: float = -120.0
    point_color_range: PointColorRange = PointColorRange.AUTO

    def has_model_colors(self, document: Document) -> bool:
        """Whether this interpretation uses source colors, including numeric color columns."""
        return (self.mode == ViewMode.POINTS and self.coordinate_axis == 1
                and (document.has_model_colors or bool(document.point_color_columns)))

    def opening_mode(self, document: Document) -> OpeningMode:
        """Describe the actual axis interpretation and retained mesh connectivity."""
        match self.mode:
            case ViewMode.SIGNAL:
                return OpeningMode.SIGNAL
            case ViewMode.XY:
                return OpeningMode.XY
            case ViewMode.MATRIX:
                return OpeningMode.MATRIX
            case ViewMode.POINTS:
                return (OpeningMode.MODEL if document.topology is not None and self.coordinate_axis == 1
                        else OpeningMode.CLOUD)
            case ViewMode.RAW:
                return OpeningMode.RAW


def is_phase_view(document: Document, selection: Selection) -> bool:
    """Return whether a complex source is displayed as an angular phase channel.

    Args:
        document: Source array; real arrays never count as complex phase views.
        selection: Current interpreted component, independently of spatial crop.

    Returns:
        True only for the phase component of a complex source.
    """
    return document.is_complex and selection.component == Component.PHASE


@dataclass(frozen=True)
class Limits:
    """Inclusive bounds with optional visual clamping; None leaves a bound open."""

    lower: float | None = None
    upper: float | None = None
    mode: FilterMode = FilterMode.HIDE


@dataclass(frozen=True)
class Crop:
    """Inclusive spatial/sample index bounds in the selected source axes.

    An end of None means the last source index. Y bounds apply only to matrices;
    signal mode uses X. Bounds always refer to the original selected array,
    so applying another crop never accumulates offsets. Point-cloud X/Y limits
    use the assigned coordinate columns in source units, with open ends allowed.
    """

    x_start: int = 0
    x_end: int | None = None
    y_start: int = 0
    y_end: int | None = None
    point_x: tuple[float | None, float | None] = (None, None)
    point_y: tuple[float | None, float | None] = (None, None)

    def __post_init__(self) -> None:
        for axis, (low, high) in (("X", self.point_x), ("Y", self.point_y)):
            if any(v is not None and not np.isfinite(v) for v in (low, high)):
                raise ValueError(f"{axis} bounds must be finite or blank.")
            if low is not None and high is not None and low > high:
                raise ValueError(f"{axis} minimum must not exceed its maximum.")


@dataclass(frozen=True)
class SurfaceData:
    """Sampled geometry mapped to source pixels or XYZ records.

    For a point cloud, rows contains original record indices, columns is zero,
    and only the temporary patch preview adds faces. Images use RGBA display
    bytes. Model colors use RGB bytes with an optional fourth byte marking
    unassigned CAD colors (zero).
    """

    points: FloatArray
    faces: IndexArray
    rows: IndexArray
    columns: IndexArray
    valid: BoolArray
    sampled_shape: tuple[int, int]
    colors: ColorArray | None = None
    lines: IndexArray | None = None
    verts: IndexArray | None = None
    glossy_eligible: bool = True
    face_colors: ColorArray | None = None
    edge_colors: ColorArray | None = None

    @property
    def has_model_colors(self) -> bool:
        """Whether a model has RGB attributes independent of its coordinates."""
        return self.glossy_eligible and any(
            colors is not None and colors.size > 0 for colors in (self.colors, self.edge_colors, self.face_colors))


def _color_range(bounds: tuple[float, float] | None) -> tuple[float, float]:
    """Provide a nonempty color interval for empty or constant data."""
    if bounds is None:
        return 0.0, 1.0
    low, high = map(float, bounds)
    if low == high:
        padding = max(abs(low) * 1e-6, 0.5)
        return low - padding, high + padding
    return low, high


@dataclass(frozen=True)
class Frame:
    """Prepared region with source coordinates and original scalar precision.

    Scalar/image buffers are local to the crop. Mesh coordinates and source
    row/column mappings are absolute, using x_start and y_start as the origin.
    Raw retains selected cells before complex conversion or filtering.
    XY curves retain original X in x_values; clouds retain XYZ source records
    in point_coordinates, independently of their sampled display geometry.
    A spatially cropped cloud maps these records back to their original indices
    through point_source_indices.
    """

    scalar: RealArray
    valid: BoolArray
    image: RealArray | None
    limits: tuple[float, float]
    surface: SurfaceData | None
    composite: bool
    display_scalar: RealArray
    clip_kind: ClipArray
    value_limits: Limits
    clip_outline: BoolArray | None = None
    x_start: int = 0
    y_start: int = 0
    raw: SourceArray | None = None
    x_values: RealArray | None = None
    point_coordinates: RealArray | None = None
    x_grid: AxisCoordinates | None = None
    y_grid: AxisCoordinates | None = None
    xy: bool = False
    point_source_indices: IndexArray | None = None
    # Full-resolution finite displayed extrema, before color-range padding.
    visible_bounds: tuple[float, float] | None = None
    grid_tiles: GridTiles | None = None
    cloud_index: CloudIndex | None = None
    xy_color_limits: tuple[tuple[float, float], tuple[float, float]] | None = None
    vertex_colors: ColorArray | None = None
    raw_topology: MeshTopology | None = None
    # Keep only the latest preview for this prepared region. A newly prepared
    # or replaced frame must never inherit another crop's connectivity.
    patch_cache: dict["PatchSettings", SurfaceData] = field(default_factory=dict, init=False, repr=False, compare=False)

    def color_limits(self, axis: Axis) -> tuple[float, float]:
        """Return full-resolution automatic bounds for the selected color coordinate."""
        if axis == Axis.Z or self.xy_color_limits is None:
            return self.limits
        return self.xy_color_limits[axis]

    @property
    def numeric_raw(self) -> Array | None:
        """Return numeric original cells, rejecting raw-only string frames."""
        if self.raw is not None and self.raw.dtype.kind in STRING_KINDS:
            raise ValueError("String arrays support Raw data viewing only; numeric operations are unavailable.")
        return cast(Array | None, self.raw)

    @property
    def x_mapping(self) -> AxisMap:
        """Map matrix source columns to physical X coordinates."""
        return self.x_grid.mapping if self.x_grid is not None else AxisMap()

    @property
    def y_mapping(self) -> AxisMap:
        """Map matrix source rows to physical Y coordinates."""
        return self.y_grid.mapping if self.y_grid is not None else AxisMap()


def normalize_image_alpha(alpha: RealArray) -> FloatArray:
    """Convert image opacity samples to weights without altering source data.

    Args:
        alpha: Alpha samples in their original dtype and any shape. Integer
            opacity uses the dtype maximum (255 for uint8, 65535 for uint16);
            floating-point and boolean opacity already use the range 0..1.

    Returns:
        Float64 weights clipped to 0..1. NaNs remain gaps. Normalization uses
        the source dtype, never the minimum/maximum of the selected slice.
    """
    maximum = (float(np.iinfo(cast(np.dtype[IntegerScalar], alpha.dtype)).max)
               if np.issubdtype(alpha.dtype, np.integer) else 1.0)
    return np.clip(np.asarray(alpha, dtype=np.float64) / maximum, 0, 1)


def select_image_member(document: Document, key: str) -> Document:
    """Select an image channel or compute a derived matrix from cached pixels.

    Args:
        document: Loaded image retaining its original ImageSource.
        key: One of document.keys; source channel values retain their dtype.

    Returns:
        A document sharing the original pixels. RGB grayscale uses weighted
        luminance in source units. Mean uses equal RGB weights. Alpha grayscale
        composites over the channel background, white by default. RGB color ignores source
        alpha. RGBA modes require an actual source alpha channel; none is added.
        Monochrome is replicated into three color channels for RGBA display.
        Monochrome color displays source gray values or RGB luminance in black
        and white at the source bit-depth scale, ignoring alpha.
        Monochrome sources hide RGB color. All images offer RGBA modes only
        when an alpha channel is present.

    Raises:
        ValueError: The document is not a loaded image.
        KeyError: The requested image matrix does not exist.
    """
    source = document.image_source
    if source is None:
        raise ValueError("The document has no image channels.")
    if key == "RGBA fusion (grayscale x alpha)":
        key = ImageMember.RGBA_GRAY.value
    if key not in document.keys:
        key = next((name for name in document.keys if source.member_label(name) == key), key)
    if key not in document.keys:
        raise KeyError(f"Unknown image matrix: {key}")
    member = ImageMember(key)
    if member in (*ALPHA_GRAYSCALE, ImageMember.RGBA_COLOR) and ImageMember.ALPHA not in source.channels:
        raise KeyError(f"Image matrix requires a source alpha channel: {key}")
    pixels = source.pixels
    array: RealArray
    if member in source.channels:
        array = pixels if pixels.ndim == 2 else pixels[..., source.channels.index(member)]
    elif member == ImageMember.MONO_COLOR and ImageMember.MONO in source.channels:
        array = pixels if pixels.ndim == 2 else pixels[..., 0]
    elif member in (ImageMember.RGB_COLOR, ImageMember.RGBA_COLOR):
        if ImageMember.MONO in source.channels:
            monochrome = pixels if pixels.ndim == 2 else pixels[..., 0]
            array = np.repeat(monochrome[..., None], 3, axis=-1)
        else:
            array = pixels[..., :3]
        if member == ImageMember.RGBA_COLOR:
            if ImageMember.MONO not in source.channels:
                array = pixels
            else:
                array = np.concatenate((array, pixels[..., -1:]), axis=-1)
    else:
        mean = member in (ImageMember.RGB_MEAN, ImageMember.RGBA_MEAN)
        if ImageMember.MONO in source.channels:
            array = pixels[..., 0].astype(np.float64)
        elif mean:
            array = np.mean(pixels[..., :3], axis=-1, dtype=np.float64)
        else:
            array = np.asarray(pixels[..., :3], dtype=np.float64) @ np.asarray(LUMINANCE_WEIGHTS)
        if member in ALPHA_GRAYSCALE:
            alpha = pixels[..., source.channels.index(ImageMember.ALPHA)]
            opacity = normalize_image_alpha(alpha)
            background = np.asarray(document.alpha_background, dtype=np.float64) / 255
            gray = float(background.mean() if mean else background @ LUMINANCE_WEIGHTS)
            if np.issubdtype(pixels.dtype, np.integer):
                gray *= float(np.iinfo(cast(np.dtype[IntegerScalar], pixels.dtype)).max)
            # Both grayscale mappings are linear, so blend one plane in source units.
            array = array * opacity + gray * (1 - opacity)
    return replace(document, array=array, key=key)


def default_selection(document: Document, mode: ViewMode | None = None,
                      channel_axis: int | None = None) -> Selection:
    """Choose an editable initial axis assignment without squeezing dimensions.

    Args:
        document: Source array and image metadata.
        mode: Requested interpretation; None chooses by rank.
        channel_axis: Explicit channel axis; negative indices are accepted.

    Returns:
        Valid selection using trailing spatial axes and zero extra-axis slices.

    Raises:
        ValueError: The requested axes leave insufficient spatial dimensions.
    """
    shape = document.array.shape
    rank = len(shape)
    if document.is_text:
        return Selection(ViewMode.RAW, rank - 1, 0 if rank == 2 else None, None, 0, (0,) * rank)
    if mode == ViewMode.RAW:
        raise ValueError("Raw-only interpretation is reserved for string arrays.")
    if mode is None and document.is_xyz_source:
        mode = ViewMode.POINTS
    if mode is not None and mode in (ViewMode.XY, ViewMode.POINTS):
        count = 2 if mode == ViewMode.XY else 3
        axes = document.coordinate_axes(mode)
        if not axes:
            layouts = "2 rows or columns" if mode == ViewMode.XY else "3 rows or 3, 4 or 6 columns"
            raise ValueError(f"{mode.value} mode requires a real 2D array with {layouts}.")
        coordinate_axis = axes[0]
        return Selection(mode, 1 - coordinate_axis, None, None, 0, (0, 0),
                         coordinate_axis=coordinate_axis, coordinate_order=tuple(range(count)))
    if mode is None and document.path.suffix.lower() in TEXT_EXTENSIONS | EXCEL_EXTENSIONS | {".mat"} and 1 in shape:
        mode = ViewMode.SIGNAL
    mode = mode or (ViewMode.SIGNAL if rank == 1 else ViewMode.MATRIX)
    if channel_axis is not None:
        if not -rank <= channel_axis < rank:
            raise ValueError("Channel axis is out of range.")
        channel_axis %= rank
    elif document.is_image and rank == 3:
        channel_axis = 2
    elif mode == ViewMode.MATRIX and rank == 3:
        channel_axis = min(reversed(range(rank)), key=lambda axis: shape[axis])
    elif mode == ViewMode.SIGNAL and rank >= 2 and document.image_source is None:
        channel_axis = min(reversed(range(rank)), key=lambda axis: shape[axis])
    spatial = [axis for axis in range(rank) if axis != channel_axis]
    needed = 2 if mode == ViewMode.MATRIX else 1
    if len(spatial) < needed:
        raise ValueError("Not enough spatial axes; select signal mode or disable the channel axis.")
    rgb = document.is_image and channel_axis is not None and shape[channel_axis] in (3, 4)
    if document.image_source is not None and document.key in (
        ImageMember.RGB_COLOR, ImageMember.RGBA_COLOR, ImageMember.MONO_COLOR,
    ):
        if mode != ViewMode.MATRIX:
            raise ValueError("Color display uses matrix mode; select a scalar image matrix for signal mode.")
    return Selection(mode, spatial[-1], spatial[-2] if needed == 2 else None,
                     channel_axis, -1 if rgb else 0, (0,) * rank)


def _crop_slice(start: int, end: int | None, size: int, label: str) -> slice:
    end = size - 1 if end is None else end
    if not 0 <= start <= end < size:
        raise ValueError(f"{label} crop must satisfy 0 <= start <= end < {size}; got {start}..{end}.")
    return slice(start, end + 1)


def image_channel_selection(document: Document, selection: Selection) -> Selection:
    """Retain source axes when switching between scalar and color image channels."""
    if document.image_source is None:
        return selection
    color = document.array.ndim == 3
    if color and selection.mode != ViewMode.MATRIX:
        return default_selection(document, ViewMode.MATRIX)
    return replace(selection, channel_axis=2 if color else None, channel=-1 if color else 0,
                   slices=(0,) * document.array.ndim)


def _extract_raw(document: Document, selection: Selection, crop: Crop) -> Array:
    axes = [selection.x_axis]
    if selection.y_axis is not None:
        axes.insert(0, selection.y_axis)
    if selection.channel_axis is not None:
        axes.append(selection.channel_axis)
    if len(set(axes)) != len(axes):
        raise ValueError("Row, column/sample and channel axes must be different.")
    rank = document.array.ndim
    if any(axis < 0 or axis >= rank for axis in axes):
        raise ValueError("Axis number is outside the array dimensions.")
    # Crop before channel conversion, luminance and complex components so large
    # source arrays do not require full-size derived buffers for a small region.
    x_slice = _crop_slice(crop.x_start, crop.x_end, document.array.shape[selection.x_axis], "X")
    y_slice = (_crop_slice(crop.y_start, crop.y_end, document.array.shape[selection.y_axis], "Y")
               if selection.y_axis is not None else slice(None))
    indices = tuple(
        x_slice if axis == selection.x_axis else
        y_slice if axis == selection.y_axis else
        slice(None) if axis == selection.channel_axis else selection.slices[axis]
        for axis in range(rank)
    )
    remaining = sorted(axes)
    data = document.numeric_array[indices].transpose(tuple(remaining.index(axis) for axis in axes))
    if selection.channel_axis is not None and selection.channel != -1:
        data = data[..., selection.channel]
    return data


def _extract(document: Document, selection: Selection, crop: Crop) -> tuple[RealArray, RealArray | None]:
    data = _extract_raw(document, selection, crop)
    rgb: RealArray | None = None
    if selection.channel_axis is not None:
        if selection.channel == -1:
            if selection.mode != ViewMode.MATRIX or data.shape[-1] not in (3, 4) or np.iscomplexobj(data):
                raise ValueError("RGB composition requires 3 or 4 real-valued channels in matrix mode.")
            rgb = cast(RealArray, data)  # The complex-dtype guard above establishes real RGB data.
            data = np.asarray(data[..., :3], dtype=np.float64) @ np.asarray(LUMINANCE_WEIGHTS)
    if np.iscomplexobj(data):
        complex_data = cast(ComplexArray, data)  # NumPy's predicate is not a static TypeGuard.
        match selection.component:
            case Component.REAL:
                data = complex_data.real
            case Component.IMAGINARY:
                data = complex_data.imag
            case Component.MAGNITUDE:
                data = np.abs(complex_data)
            case Component.PHASE:
                if document.unit_phasor and document.phase_interval is not None:
                    return document.phase_interval.from_unit_complex(complex_data, validate=False), rgb
                data = np.where(np.isfinite(complex_data), np.angle(complex_data), np.nan)
                if document.phase_interval is not None:
                    data = document.phase_interval.wrap(data)
            case Component.MAGNITUDE_DB:
                if not np.isfinite(selection.db_floor) or selection.db_floor >= 0:
                    raise ValueError("The dB floor must be finite and negative.")
                data = (decibels(complex_data, amplitude=True, floor=selection.db_floor)[0]
                        if np.any(np.isfinite(complex_data)) else np.full(complex_data.shape, np.nan))
    # Every complex branch above produces a real component without coercing integers.
    return cast(RealArray, data), rgb


def _surface(data: RealArray, valid: BoolArray, max_edge: int,
             x_start: int = 0, y_start: int = 0, *,
             indices: tuple[IndexArray, IndexArray] | None = None, all_valid: bool | None = None) -> SurfaceData:
    height, width = data.shape
    scale = min(1.0, max_edge / max(height, width)) if max_edge else 1.0
    ny, nx = max(1, int(height * scale)), max(1, int(width * scale))
    if height > 1:
        ny = max(2, ny)
    if width > 1:
        nx = max(2, nx)
    if indices is None:
        ys = np.linspace(0, height - 1, ny, dtype=np.int64)
        xs = np.linspace(0, width - 1, nx, dtype=np.int64)
    else:
        ys, xs = indices
        ny, nx = len(ys), len(xs)
    xx, yy = np.meshgrid(xs, ys)
    sample = np.asarray(data[np.ix_(ys, xs)], dtype=np.float64)
    mask = valid[np.ix_(ys, xs)]
    points = np.column_stack((xx.ravel() + x_start, yy.ravel() + y_start,
                              np.where(mask, sample, 0).ravel())).astype(np.float64, copy=False)
    ids = np.arange(nx * ny, dtype=np.int64).reshape(ny, nx)
    if nx > 1 and ny > 1:
        keep = mask[:-1, :-1] & mask[:-1, 1:] & mask[1:, :-1] & mask[1:, 1:]
        # Prevent coarse cells from bridging filtered-out original pixels.
        if (ny, nx) != (height, width) and not (np.all(valid) if all_valid is None else all_valid):
            # Inclusive block reduction avoids a full-resolution integer table.
            row_bad = np.logical_or.reduceat(~valid, ys[:-1], axis=0)
            row_bad |= ~valid[ys[1:]]
            cell_bad = np.logical_or.reduceat(row_bad, xs[:-1], axis=1)
            cell_bad |= row_bad[:, xs[1:]]
            keep &= ~cell_bad
        quads = np.column_stack((np.full(np.count_nonzero(keep), 4, dtype=np.int64),
                                 ids[:-1, :-1][keep], ids[:-1, 1:][keep],
                                 ids[1:, 1:][keep], ids[1:, :-1][keep]))
        faces = quads.ravel()
    else:
        faces = np.empty(0, dtype=np.int64)
    # Retain isolated valid samples as well as face vertices: point rendering
    # must not lose a sample just because a neighbouring cell contains a gap.
    used = np.flatnonzero(mask.ravel())
    if faces.size:
        cells = faces.reshape(-1, 5)
        remap = np.full(len(points), -1, dtype=np.int64)
        remap[used] = np.arange(len(used))
        cells[:, 1:] = remap[cells[:, 1:]]
    return SurfaceData(points[used], faces, yy.ravel()[used] + y_start, xx.ravel()[used] + x_start,
                       mask.ravel()[used], (ny, nx))


def _map_grid(surface: SurfaceData, x: AxisMap, y: AxisMap, colors: RealArray | None,
              x_start: int, y_start: int) -> SurfaceData:
    if x != AxisMap():
        surface.points[:, 0] = x.array(surface.points[:, 0])
    if y != AxisMap():
        surface.points[:, 1] = y.array(surface.points[:, 1])
    if colors is not None:
        rgba = np.asarray(colors[surface.rows - y_start, surface.columns - x_start], dtype=np.uint8)
        return replace(surface, colors=rgba, glossy_eligible=False)
    return surface


def sample_grid(frame: Frame, plan: GridPlan) -> SurfaceData:
    """Build render geometry only; retain original indices, image colors and gaps."""
    height, width = frame.scalar.shape
    surface = _surface(frame.scalar, frame.valid, 0, frame.x_start, frame.y_start,
                       indices=plan.indices((height, width), surround=True),
                       all_valid=frame.grid_tiles.all_valid if frame.grid_tiles is not None else None)
    return _map_grid(surface, frame.x_mapping, frame.y_mapping,
                     frame.image if frame.composite else None, frame.x_start, frame.y_start)


def _cloud_surface(coordinates: RealArray, indices: IndexArray, start: int, source_rows: IndexArray | None,
                   topology: MeshTopology | None = None, vertex_count: int = 0,
                   vertex_colors: ColorArray | None = None) -> SurfaceData:
    rows = indices + start if source_rows is None else source_rows[indices]
    faces, lines, verts, face_colors, edge_colors = (
        topology.render_geometry(vertex_count, rows) if topology is not None
        else (np.empty(0, dtype=np.int64), None, None, None, None))
    return SurfaceData(np.asarray(coordinates[indices], dtype=np.float64), faces, rows, np.zeros_like(rows),
                       np.ones(len(rows), dtype=np.bool_), (1, len(rows)), lines=lines, verts=verts,
                       colors=vertex_colors[rows] if vertex_colors is not None else None,
                       face_colors=face_colors, edge_colors=edge_colors)


def sample_cloud(frame: Frame, plan: CloudPlan | None, *, max_count: int | None = None) -> SurfaceData:
    """Return XYZ vertices with source row IDs. A null plan requests every valid row.

    For full-resolution processing, max_count rejects oversized regions before
    allocating geometry. Automatic display plans already have a point budget.
    """
    index, coordinates = frame.cloud_index, frame.point_coordinates
    if coordinates is None or frame.raw_topology is not None:
        raise ValueError("Sampling requires an XYZ cloud without connectivity.")
    if plan is None:
        count = len(index.rows) if index is not None else np.count_nonzero(frame.valid)
        if max_count is not None and count > max_count:
            raise ValueError(f"Crop to at most {max_count:,} valid points.")
        if frame.surface is not None and len(frame.surface.points) == count:
            return frame.surface
        indices = np.flatnonzero(frame.valid)
    else:
        if index is None:
            raise ValueError("Automatic cloud sampling requires an indexed XYZ point cloud.")
        indices = index.select(plan, coordinates, frame.display_scalar)
    return _cloud_surface(coordinates, indices, frame.x_start, frame.point_source_indices,
                          vertex_colors=frame.vertex_colors)


def apply_value_limits(values: RealArray, valid: BoolArray, limits: Limits) -> tuple[RealArray, BoolArray, ClipArray]:
    """Apply validated display bounds without modifying source arrays or masks.

    Args:
        values: Numeric source samples of any shape.
        valid: Matching mask excluding nonfinite/invalid samples.
        limits: Finite, ordered bounds already validated by frame preparation.

    Returns:
        Display values, visibility mask and clipping codes (-1 below, 1 above,
        0 unchanged). Hidden samples have no clipping code. Unclamped values
        keep their source dtype; clamped display values use float64.
    """
    clip_kind = np.zeros(values.shape, dtype=np.int8)
    if limits.lower is not None:
        clip_kind[valid & (values < limits.lower)] = -1
    if limits.upper is not None:
        clip_kind[valid & (values > limits.upper)] = 1
    display = values
    if limits.mode == FilterMode.HIDE:
        valid = valid & (clip_kind == 0)
        clip_kind.fill(0)
    elif np.any(clip_kind):
        display = values.astype(np.float64)
        if limits.lower is not None:
            display[clip_kind < 0] = limits.lower
        if limits.upper is not None:
            display[clip_kind > 0] = limits.upper
    return display, valid, clip_kind


def prepare_frame(document: Document, selection: Selection, limits: Limits,
                  max_edge: int, crop: Crop = Crop(), *, max_points: int = DEFAULT_MAX_POINTS) -> Frame:
    """Prepare filtered display buffers and a sampled surface on a CPU worker.

    Args:
        document: Read-only original data.
        selection: Spatial axes, channel and complex component.
        limits: Inclusive bounds; either hide or visually clamp outlying values.
            Nonfinite values always form gaps. Original scalar values remain intact.
        max_edge: Maximum surface edge length, zero for all samples or AUTO_EDGE for viewport sampling.
        crop: Inclusive source-index region and optional point-cloud X/Y limits.
        max_points: Cloud point limit, zero for every valid point or AUTO_POINTS for viewport sampling.

    Returns:
        Linked view buffers with original scalar values and source indices.

    Raises:
        ValueError: Invalid axis assignment, crop, filter interval or sampling size.
    """
    if document.is_text:
        # No numeric conversion, masks or meshes for raw-only string storage.
        empty = np.empty(0, dtype=np.float64)
        return Frame(empty, np.empty(0, dtype=np.bool_), None, (0.0, 1.0), None, False,
                     empty, np.empty(0, dtype=np.int8), Limits(), raw=document.array)
    if max_edge < AUTO_EDGE or max_edge == 1:
        raise ValueError("Choose Auto, zero (full resolution) or a grid edge of at least 2.")
    if not document.supports_crop:
        crop, limits = Crop(), Limits()
    elif is_phase_view(document, selection):
        limits = Limits()
    if limits.lower is not None and limits.upper is not None and limits.lower > limits.upper:
        raise ValueError("Filter minimum must not exceed maximum.")
    if any(bound is not None and not np.isfinite(bound) for bound in (limits.lower, limits.upper)):
        raise ValueError("Filter bounds must be finite numbers.")
    if max_points < AUTO_POINTS:
        raise ValueError("Choose Auto, zero (all points), or a positive point limit.")
    coordinates: RealArray | None = None
    point_source_indices: IndexArray | None = None
    x_values: RealArray | None = None
    x_grid = document.axes[selection.x_axis] if document.axes else None
    y_grid = document.axes[selection.y_axis] if document.axes and selection.y_axis is not None else None
    if selection.mode in (ViewMode.XY, ViewMode.POINTS):
        count = 2 if selection.mode == ViewMode.XY else 3
        axis = selection.coordinate_axis
        if (axis is None or axis not in document.coordinate_axes(selection.mode)
                or sorted(selection.coordinate_order) != list(range(count))):
            raise ValueError(f"Choose {count} distinct coordinate rows/columns for {selection.mode.value} mode.")
        samples = document.numeric_array.T if axis == 0 else document.numeric_array
        raw = samples[_crop_slice(crop.x_start, crop.x_end, len(samples), "Sample"), :][:, selection.coordinate_order]
        coordinate_data = cast(RealArray, raw)
        if selection.mode == ViewMode.XY:
            x_values = coordinate_data[:, 0]
        else:
            if crop.point_x != (None, None) or crop.point_y != (None, None):
                keep = np.ones(len(raw), dtype=np.bool_)
                for axis, (low, high) in enumerate((crop.point_x, crop.point_y)):
                    if low is None and high is None:
                        continue
                    values = coordinate_data[:, axis]
                    keep &= np.isfinite(values)
                    if low is not None:
                        keep &= values >= low
                    if high is not None:
                        keep &= values <= high
                local = np.flatnonzero(keep)
                point_source_indices = local.astype(np.int64, copy=False) + crop.x_start
                coordinate_data = coordinate_data[local]
                raw = coordinate_data
            coordinates = coordinate_data
        scalar, rgb = coordinate_data[:, -1], None
    else:
        raw = _extract_raw(document, selection, crop)
        scalar, rgb = _extract(document, selection, crop)
        if selection.mode == ViewMode.SIGNAL and x_grid is not None:
            x_values = x_grid.values(crop.x_start, len(scalar))
    source = document.image_source
    monochrome = source is not None and document.key == ImageMember.MONO_COLOR
    composite = rgb is not None or monochrome
    valid = np.isfinite(scalar)
    if coordinates is not None:
        valid &= np.all(np.isfinite(coordinates), axis=1)
    if x_values is not None:
        valid &= np.isfinite(x_values)
    display_scalar, valid, clip_kind = apply_value_limits(scalar, valid, limits)
    finite = display_scalar[valid]
    visible_bounds = (finite.min().item(), finite.max().item()) if finite.size else None
    xy_color_limits = None
    display: RealArray | None = None
    surface: SurfaceData | None = None
    outline: BoolArray | None = None
    tiles: GridTiles | None = None
    cloud_index: CloudIndex | None = None
    vertex_colors = None
    topology = None
    if selection.mode == ViewMode.MATRIX:
        if not composite:
            display = np.where(valid, display_scalar, np.nan)
        else:
            color_data = rgb if rgb is not None else scalar[..., None]
            # Derived luminance is float64 but retains the original image units.
            color_dtype = source.pixels.dtype if monochrome and source is not None else color_data.dtype
            if color_data.dtype == np.uint8 and color_dtype == np.uint8:
                color_bytes = color_data
            else:
                scaled = np.array(color_data, dtype=np.float64, copy=True)
                if np.issubdtype(color_dtype, np.integer):
                    scaled /= np.iinfo(cast(np.dtype[IntegerScalar], color_dtype)).max
                np.clip(scaled, 0, 1, out=scaled)
                np.nan_to_num(scaled, copy=False)
                scaled *= 255
                color_bytes = scaled.astype(np.uint8)
            display = np.empty((*scalar.shape, 4), dtype=np.uint8)
            display[..., :3] = color_bytes[..., :3]
            np.multiply(valid, color_bytes[..., 3] if color_bytes.shape[-1] == 4 else 255,
                        out=display[..., 3], dtype=np.uint8)
        if max_edge == AUTO_EDGE:
            tiles = GridTiles.from_values(display_scalar, valid)
        surface = _surface(scalar, valid, OVERVIEW_EDGE if tiles is not None else max_edge,
                           crop.x_start, crop.y_start, all_valid=tiles.all_valid if tiles is not None else None)
        surface = _map_grid(surface, x_grid.mapping if x_grid else AxisMap(), y_grid.mapping if y_grid else AxisMap(),
                            display if composite else None, crop.x_start, crop.y_start)
        if np.any(clip_kind):
            outline = np.zeros(scalar.shape, dtype=np.bool_)
            kernel = np.ones((5, 5), dtype=np.uint8)
            for side in (-1, 1):
                region = (clip_kind == side).astype(np.uint8)
                interior = cv2.erode(region, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)
                outline |= (region != 0) & (interior == 0)
    elif coordinates is not None:
        indices = np.flatnonzero(valid).astype(np.int64, copy=False)
        # Compute before sampling so a change of zoom or point budget keeps the same colors.
        def axis_limits(values: RealArray) -> tuple[float, float]:
            if not indices.size:
                return _color_range(None)
            initial = values[indices[0]]
            return _color_range((np.min(values, where=valid, initial=initial).item(),
                                 np.max(values, where=valid, initial=initial).item()))

        xy_color_limits = axis_limits(coordinates[:, Axis.X]), axis_limits(coordinates[:, Axis.Y])
        topology = document.topology if selection.coordinate_axis == 1 else None
        if topology is not None and len(coordinates) != len(document.array):
            # Raw data follows the point crop but precedes display filtering and VTK remapping.
            rows = (point_source_indices if point_source_indices is not None
                    else slice(crop.x_start, crop.x_start + len(coordinates)))
            topology = topology.cropped(len(document.array), rows)
        if topology is None and max_points == AUTO_POINTS and len(indices) > OVERVIEW_POINTS:
            cloud_index = CloudIndex.build(coordinates, display_scalar, indices)
            indices = cloud_index.overview()
        elif topology is None and max_points > 0 and len(indices) > max_points:
            indices = indices[np.linspace(0, len(indices) - 1, max_points, dtype=np.int64)]
        vertex_colors = document.vertex_colors if selection.coordinate_axis == 1 else None
        if selection.coordinate_axis == 1 and document.point_color_columns:
            vertex_colors = point_colors(cast(RealArray, document.numeric_array[:, 3:]), selection.point_color_range)
        surface = _cloud_surface(coordinates, indices, crop.x_start, point_source_indices, topology,
                                 len(document.array), vertex_colors)
    return Frame(scalar, valid, display, _color_range(visible_bounds), surface, composite,
                 display_scalar, clip_kind, limits, outline,
                 crop.x_start, crop.y_start if selection.mode == ViewMode.MATRIX else 0,
                 raw, x_values, coordinates, x_grid, y_grid, selection.mode == ViewMode.XY,
                 point_source_indices, visible_bounds, tiles, cloud_index, xy_color_limits, vertex_colors, topology)


def export_array(frame: Frame, mode: ExportMode = ExportMode.PROCESSED) -> RealArray:
    """Copy full-resolution selected data for NPY export, preserving its shape.

    Args:
        frame: Currently displayed, cropped numeric component. Color displays
            export their grayscale matrix. XY curves export two columns, X/Y.
        mode: Crop only retains original selected values and dtype. Processed
            export applies finite value caps and writes excluded samples as NaN.

    Returns:
        Independent 1D/2D numeric array. Integer dtype is retained for integral,
        representable caps; NaN or fractional caps require floating-point data.

    Raises:
        ValueError: Point-cloud frame, unknown mode, or a required floating-point
            conversion would round untouched integer samples.
    """
    if frame.point_coordinates is not None:
        raise ValueError("Array export is available in matrix and signal modes.")
    if mode not in (ExportMode.CROP, ExportMode.PROCESSED):
        raise ValueError(f"Unknown export mode: {mode}")
    source = (cast(RealArray, frame.raw) if frame.xy and frame.raw is not None
              else frame.scalar)
    if mode == ExportMode.CROP:
        return source.copy()
    return copy_bounded_values(source, frame.valid, frame.clip_kind < 0, frame.clip_kind > 0,
                               frame.value_limits, xy=frame.xy)


def copy_bounded_values(source: RealArray, valid: BoolArray, below: BoolArray, above: BoolArray,
                        limits: Limits, *, xy: bool = False) -> RealArray:
    """Copy marked samples at their bounds, preserving integer precision and XY coordinates."""
    missing = ~valid
    bounds = [(below, limits.lower), (above, limits.upper)]
    active_bounds = [(mask, bound) for mask, bound in bounds if bound is not None and np.any(mask)]
    dtype = source.dtype
    if dtype.kind in "biu":
        minimum, maximum = ((0, 1) if dtype.kind == "b" else
                            (int(np.iinfo(cast(np.dtype[IntegerScalar], dtype)).min),
                             int(np.iinfo(cast(np.dtype[IntegerScalar], dtype)).max)))
        integral_caps = all(float(bound).is_integer() and minimum <= int(bound) <= maximum
                            for _, bound in active_bounds)
        if np.any(missing) or not integral_caps:
            dtype = np.dtype(np.float64)
    elif active_bounds:
        with np.errstate(over="ignore", invalid="ignore"):
            exact_caps = all(float(np.asarray(bound, dtype=dtype)) == bound for _, bound in active_bounds)
        if not exact_caps:
            dtype = np.result_type(dtype, np.float64)
    result = source.astype(dtype, copy=True)
    if source.dtype.kind in "biu" and dtype.kind == "f":
        kept = valid & ~below & ~above
        if xy:
            preserved = np.ones(source.shape, dtype=np.bool_)
            preserved[:, 1] = kept
        else:
            preserved = kept
        # Integer comparisons against floats promote before comparison; instead,
        # round-trip just the unchanged cells to detect lost low integer bits.
        with np.errstate(invalid="ignore", over="ignore"):
            exact = np.array_equal(result[preserved].astype(source.dtype), source[preserved])
        if not exact:
            raise ValueError("Value bounds require floating-point output and would lose integer precision. "
                             "Choose Crop only or adjust the bounds.")
    values = result[:, 1] if xy else result
    for mask, bound in active_bounds:
        values[mask] = int(bound) if dtype.kind in "biu" else bound
    if np.any(missing):
        values[missing] = np.nan
    return result


def format_value(value: RealScalar | float | int) -> str:
    """Format a source scalar for a coordinate readout without integer rounding.

    Args:
        value: NumPy scalar or Python float.

    Returns:
        Compact numeric text, including NaN and infinity when present.
    """
    return str(value)


def format_sample(values: RealArray, *indices: int) -> str:
    """Format one fully indexed original sample without converting its dtype.

    Args:
        values: Real-valued source samples, including integer and Boolean data.
        indices: One integer index per dimension, in NumPy axis order.

    Returns:
        Numeric text retaining NumPy's scalar formatting and integer precision.

    Raises:
        ValueError: The index count would select an array instead of a scalar.
        IndexError: An index is outside its source dimension.
    """
    if len(indices) != values.ndim:
        raise ValueError("Provide one index per array dimension to read a sample.")
    # NumPy's stubs cannot infer the scalar result from a runtime array rank.
    return format_value(cast(RealScalar, values[indices]))
