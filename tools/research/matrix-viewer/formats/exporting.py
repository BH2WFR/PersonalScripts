"""Prepare full-resolution arrays, numeric files and grayscale/color images.

Image samples use the same explicit input range for every channel, including alpha.
Only non-image matrices use min/max normalization for grayscale output.

Requirements: numpy, scipy, Pillow, openpyxl, OpenCV and VTK for multichannel 16-bit PNG.
Usage: imported by app; functions never modify source arrays or open dialogs.
"""

from dataclasses import dataclass, replace
from enum import StrEnum
from io import BytesIO, StringIO
import math
from pathlib import Path
import re
from typing import cast

import numpy as np
from PIL import Image
from scipy.io import savemat

from ..core.coordinates import coordinate_table
from ..core.cloud_patches import PatchSettings
from ..core.array_types import ColorArray
from ..core.mesh_geometry import MeshTopology
from .ply_export import PlyPrecision, serialize_ply
from ..core.data_model import (Array, Crop, Document, ExportMode, FilterMode, Frame, RealArray,
                         Selection, ViewMode, apply_value_limits, export_array, prepare_frame)
from .excel_io import serialize_excel
from ..processing.normalization import Normalization, normalize_values


UINT16_PER_BYTE = 65535 // 255
IMAGE_BLOCK_SAMPLES = 1 << 20


class ExportTarget(StrEnum):
    """Source of the exported values."""

    RESULT = "Current matrix / signal (cropped)"
    PATCHES = "Surface patches + unconnected points"
    SLICE = "Selected row / column"
    ORIGINAL = "Original source matrix"


class ExportLayout(StrEnum):
    """Storage layout, independent of the selected file format."""

    ARRAY = "Array (keep shape)"
    XY_COLUMNS = "XY: two columns (N x 2)"
    XY_ROWS = "XY: two rows (2 x N)"
    XYZ_COLUMNS = "XYZ columns (N x 3)"
    XYZ_ROWS = "XYZ rows (3 x N)"


class ExportFormat(StrEnum):
    """Output formats; NPZ is for workspace bundles, TXT is tab-separated."""

    NPY = "npy"
    PLY = "ply"
    NPZ = "npz"
    MAT = "mat"
    XLSX = "xlsx"
    CSV = "csv"
    TXT = "txt"
    PNG = "png"
    BMP = "bmp"


class ImageDepth(StrEnum):
    """Per-channel storage choices for image files."""

    UINT16 = "uint16 (16 bits per channel)"
    UINT8 = "uint8 (8 bits per channel)"


def image_depths(dtype: np.dtype[np.generic], format_: ExportFormat) -> tuple[ImageDepth, ...]:
    """List output depths with the default first, preserving integer precision."""
    if dtype == np.uint16 and format_ == ExportFormat.PNG:
        return ImageDepth.UINT16, ImageDepth.UINT8
    if dtype.kind == "f" and format_ == ExportFormat.PNG:
        return ImageDepth.UINT8, ImageDepth.UINT16
    return (ImageDepth.UINT8,)


@dataclass(frozen=True)
class ImageRange:
    """Finite float samples at these limits map to black and full scale."""

    lower: float = 0.0
    upper: float = 1.0

    def __post_init__(self) -> None:
        if not (math.isfinite(self.lower) and math.isfinite(self.upper) and self.lower < self.upper):
            raise ValueError("Enter finite limits with the minimum below the maximum.")


@dataclass(frozen=True)
class ExportOptions:
    """Export choices captured before any modal dialog or background work."""

    target: ExportTarget = ExportTarget.RESULT
    layout: ExportLayout = ExportLayout.ARRAY
    crop_xy: bool = True
    bound_values: bool = True
    row: bool = True
    index: int = 0
    preserve_complex: bool = False
    preserve_channels: bool = False
    patch_settings: PatchSettings = PatchSettings()


@dataclass(frozen=True)
class ExportSnapshot:
    """Owned values with original image units or model attributes in vertex order."""

    values: Array
    stem: str
    vertex_colors: ColorArray | None = None
    topology: MeshTopology | None = None
    image_dtype: np.dtype[np.generic] | None = None
    image_depth: ImageDepth | None = None
    image_range: ImageRange = ImageRange()

    def serialize(self, format_: ExportFormat, *, include_colors: bool = True,
                  ply_precision: PlyPrecision = PlyPrecision.AUTO) -> bytes:
        """Encode numeric data, image samples or geometry with the captured settings."""
        if format_ == ExportFormat.PLY:
            mesh = self.topology
            if mesh is not None and not include_colors:
                mesh = mesh.without_colors()
            return serialize_ply(self.values, mesh, self.vertex_colors if include_colors else None,
                                 precision=ply_precision)
        return serialize_array(self.values, format_, image_dtype=self.image_dtype,
                               image_depth=self.image_depth, image_range=self.image_range)


def prepare_export(document: Document, selection: Selection, frame: Frame,
                   options: ExportOptions) -> ExportSnapshot:
    """Freeze the requested source, crop, slice and coordinate layout.

    Args:
        document: Selected source array/member; original export keeps its dtype.
        selection: Axis/component interpretation belonging to frame.
        frame: Last successfully prepared frame, including applied value bounds.
        options: Target, layout, independent XY/value processing, and slice index.

    Returns:
        Independent array plus a filesystem-safe default filename stem.

    Raises:
        ValueError: Unsupported layout, absent slice, or lossy numeric conversion.
        MemoryError: Insufficient memory for a full-resolution snapshot.
    """
    parts = [document.path.stem]
    if document.key and not (options.preserve_channels and document.is_image):
        parts.append(document.key)
    origin_x = origin_y = 0
    x_values: RealArray | None = None
    cloud = False
    xy = False
    selected = frame
    vertex_colors = None
    topology = None
    patches = None
    if options.target == ExportTarget.PATCHES:
        patches = frame.patch_cache.get(options.patch_settings)
        if (selection.mode != ViewMode.POINTS or frame.raw_topology is not None
                or patches is None or not patches.faces.size):
            raise ValueError("Build surface patches with at least one triangle before exporting.")
        # Triangle indices address the valid rows of this exact prepared region.
        options = replace(options, layout=ExportLayout.XYZ_COLUMNS, crop_xy=True, bound_values=True,
                          preserve_channels=False, preserve_complex=False)
    if not document.supports_crop:
        options = replace(options, crop_xy=False, bound_values=False)
    all_channels = options.preserve_channels and options.target != ExportTarget.SLICE
    source = document.image_source.pixels if all_channels and document.image_source is not None else document.numeric_array
    if options.target == ExportTarget.ORIGINAL:
        if selection.mode == ViewMode.POINTS and options.layout in (ExportLayout.XYZ_COLUMNS, ExportLayout.XYZ_ROWS):
            records = source.T if selection.coordinate_axis == 0 else source
            values = records[:, selection.coordinate_order]
            cloud = True
        else:
            values = source.copy()
        parts.append("original")
    else:
        if not options.crop_xy and document.supports_crop:
            selected = prepare_frame(document, selection, frame.value_limits, 2, Crop(), max_points=1)
        origin_x, origin_y = selected.x_start, selected.y_start
        mode = ExportMode.PROCESSED if options.bound_values else ExportMode.CROP
        if all_channels:
            if options.layout != ExportLayout.ARRAY:
                raise ValueError("Whole multichannel matrices require Array layout. Export a channel for coordinate layouts.")
            slices = [slice(None)] * source.ndim
            x_axis, y_axis = selection.x_axis, selection.y_axis
            if options.crop_xy:
                slices[x_axis] = slice(selected.x_start, selected.x_start + selected.scalar.shape[-1])
                if y_axis is not None:
                    slices[y_axis] = slice(selected.y_start, selected.y_start + selected.scalar.shape[0])
            values = source[tuple(slices)].copy()
            if np.iscomplexobj(values):
                if options.bound_values:
                    raise ValueError("Complex values have no ordered Z interval. Disable value bounds or export a display component.")
                if not options.preserve_complex:
                    raise ValueError("Export a channel to select a real component of a complex multichannel matrix.")
            elif options.bound_values:
                real = cast(RealArray, values)
                display, valid, clipped = apply_value_limits(real, np.isfinite(real), selected.value_limits)
                values = export_array(replace(selected, scalar=real, raw=real, valid=valid,
                                              display_scalar=display, clip_kind=clipped, xy=False,
                                              point_coordinates=None), ExportMode.PROCESSED)
            parts.append("all-channels")
        elif options.preserve_complex and document.is_complex:
            if options.bound_values:
                raise ValueError("Complex values have no ordered Z interval. Disable value bounds or export a display component.")
            raw = selected.numeric_raw
            if raw is None:
                raise ValueError("No complex source values are available.")
            values = raw.copy()
        elif selection.mode == ViewMode.POINTS:
            coordinates = selected.point_coordinates
            if coordinates is None:
                raise ValueError("No point coordinates are available.")
            z = export_array(replace(selected, point_coordinates=None), mode)
            values = coordinate_table((coordinates[:, 0], coordinates[:, 1], z))
            cloud = True
        else:
            values = export_array(selected, mode)
            xy = selected.xy
            x_values = selected.x_values
        if document.is_complex:
            parts.append("complex" if options.preserve_complex else selection.component.value)
        if options.target == ExportTarget.SLICE:
            if selection.mode != ViewMode.MATRIX:
                raise ValueError("Slice export requires a selected matrix row or column.")
            local = options.index - (origin_y if options.row else origin_x)
            if not 0 <= local < values.shape[0 if options.row else 1]:
                raise ValueError("The selected slice is outside the exported region.")
            values = values[local, :] if options.row else values[:, local]
            grid = selected.x_grid if options.row else selected.y_grid
            start = selected.x_start if options.row else selected.y_start
            x_values = grid.values(start, len(values)) if grid is not None else None
            origin_x = origin_x if options.row else origin_y
            parts.append(f"{'row' if options.row else 'column'}-{options.index}")
        else:
            parts.append("patches" if patches is not None else "result")
        if options.crop_xy:
            width = selected.scalar.shape[-1]
            parts.append(f"points-{width}" if selected.point_source_indices is not None else
                         f"x{selected.x_start}-{selected.x_start + width - 1}")
            if selected.scalar.ndim == 2:
                parts.append(f"y{selected.y_start}-{selected.y_start + selected.scalar.shape[0] - 1}")
        if options.bound_values:
            lower, upper = selected.value_limits.lower, selected.value_limits.upper
            parts.append(f"z{lower if lower is not None else 'min'}-{upper if upper is not None else 'max'}")
            parts.append("clamp" if selected.value_limits.mode == FilterMode.CLAMP else "hide")

    # ── output layout; coordinates remain in source units ──
    if options.layout in (ExportLayout.XY_COLUMNS, ExportLayout.XY_ROWS):
        if xy:
            table = values
        elif values.ndim == 1 and not np.iscomplexobj(values):
            x = np.arange(origin_x, origin_x + len(values), dtype=np.int64) if x_values is None else x_values
            table = coordinate_table((x, cast(RealArray, values)))
        else:
            raise ValueError("XY export requires a real one-dimensional signal or an XY view.")
        values = table.T if options.layout == ExportLayout.XY_ROWS else table
        parts.append("xy-rows" if options.layout == ExportLayout.XY_ROWS else "xy-columns")
    elif options.layout in (ExportLayout.XYZ_COLUMNS, ExportLayout.XYZ_ROWS):
        if cloud:
            table = values
        elif values.ndim == 2 and not np.iscomplexobj(values) and not xy:
            y, x = np.indices(values.shape, dtype=np.int64)
            x_coordinates = selected.x_mapping.array((x + origin_x).ravel()) if options.target != ExportTarget.ORIGINAL and selected.x_grid is not None else (x + origin_x).ravel()
            y_coordinates = selected.y_mapping.array((y + origin_y).ravel()) if options.target != ExportTarget.ORIGINAL and selected.y_grid is not None else (y + origin_y).ravel()
            table = coordinate_table((x_coordinates, y_coordinates,
                                       cast(RealArray, values).ravel()))
        else:
            raise ValueError("Point-cloud export requires a real 2D matrix or an XYZ view.")
        finite = np.all(np.isfinite(table), axis=1)
        complete = bool(finite.all())
        if not complete:
            table = table[finite]
        if not len(table):
            raise ValueError("No finite points remain to export.")
        if patches is not None:
            if len(table) != len(patches.points):
                raise ValueError("The point table changed. Rebuild surface patches before exporting.")
            # Keep the full vertex table. Vertices absent from all face lists are standalone points.
            triangles = patches.faces.reshape(-1, 4)[:, 1:]
            topology = MeshTopology((triangles,), np.empty((0, 2), dtype=np.int64))
            vertex_colors = patches.colors
        elif cloud and selection.coordinate_axis == 1 and options.layout == ExportLayout.XYZ_COLUMNS:
            # The frame holds the full source color table, even for a crop or sampled view.
            vertex_colors, topology = frame.vertex_colors, document.topology
            count = len(document.array)
            if len(table) != count and (vertex_colors is not None or topology is not None):
                # Original ignores the current crop. A result can have a sparse
                # source-row map even before nonfinite and hidden Z rows drop.
                original = options.target == ExportTarget.ORIGINAL
                source_ids = None if original else selected.point_source_indices
                if source_ids is None:
                    rows = np.flatnonzero(finite).astype(np.int64, copy=False)
                    if not original:
                        rows += selected.x_start
                else:
                    rows = source_ids if complete else source_ids[finite]
                if vertex_colors is not None:
                    vertex_colors = vertex_colors[rows]
                if topology is not None:
                    topology = topology.remapped(count, rows)
        values = table.T if options.layout == ExportLayout.XYZ_ROWS else table
        parts.append("xyz-rows" if options.layout == ExportLayout.XYZ_ROWS else "xyz-columns")
    elif options.layout != ExportLayout.ARRAY:
        raise ValueError(f"Unsupported export layout: {options.layout}")
    stem = re.sub(r'[^\w.\-]+', "_", "_".join(parts)).strip(". _")[:180]
    # All branches already own their buffers (slice/transpose views reference
    # those copies). Avoid another full-size copy for large XYZ exports.
    image_dtype = document.image_source.pixels.dtype if document.image_source is not None else None
    return ExportSnapshot(values, stem or "matrix_export", vertex_colors, topology, image_dtype=image_dtype)


def output_paths(path: Path, values: Array, format_: ExportFormat) -> tuple[Path, ...]:
    """Resolve actual destinations, splitting complex text into real/imag files.

    Args:
        path: User-selected filename; its suffix must match format_.
        values: Snapshot used to determine whether text needs two files.
        format_: Explicit chosen output format.

    Returns:
        One path, or two same-directory paths suffixed _real and _imag.
    """
    if format_ in (ExportFormat.CSV, ExportFormat.TXT) and np.iscomplexobj(values):
        return tuple(path.with_name(f"{path.stem}_{part}{path.suffix}") for part in ("real", "imag"))
    return (path,)


def serialize_array(values: Array, format_: ExportFormat, *,
                    image_dtype: np.dtype[np.generic] | None = None,
                    image_depth: ImageDepth | None = None, image_range: ImageRange = ImageRange()) -> bytes:
    """Serialize a numeric array without silently discarding complex components.

    Args:
        values: Numeric snapshot; complex text must be split by the caller.
        format_: NPY, MATLAB Level 5, XLSX, CSV/TXT, XYZ PLY, PNG or BMP.
        image_dtype: Decoded image dtype before channel calculations or bounds.
            Without it, a 2D array is a numeric matrix for grayscale visualization.
        image_depth: Requested image depth. Defaults to 8 bits for floats and BMP.
        image_range: Fixed input interval for float images, including alpha.

    Returns:
        Complete file contents. MAT/XLSX store 'matrix' and 1D as a column.
        Complex XLSX uses matrix_real/matrix_imag worksheets.

    Raises:
        ValueError: Text with complex or higher-dimensional data, unsupported MAT
            precision, or unsupported format. Use NPY for exact arbitrary dtypes.
    """
    if format_ == ExportFormat.PLY:
        return serialize_ply(values)
    if format_ == ExportFormat.NPY:
        buffer = BytesIO()
        np.save(buffer, values, allow_pickle=False)
        return buffer.getvalue()
    if format_ == ExportFormat.MAT:
        validate_mat_array(values)
        buffer = BytesIO()
        savemat(buffer, {"matrix": values}, appendmat=False, do_compression=True, oned_as="column")
        return buffer.getvalue()
    if format_ == ExportFormat.XLSX:
        return serialize_excel((("matrix", values),))
    if format_ in (ExportFormat.PNG, ExportFormat.BMP):
        if image_dtype is None and values.ndim == 3 and values.dtype in (np.uint8, np.uint16):
            image_dtype = values.dtype
        pixels: RealArray
        if image_dtype is None:
            pixels = normalized_grayscale(values)
        else:
            channels = 1 if values.ndim == 2 else values.shape[-1] if values.ndim == 3 else 0
            if not values.size or values.dtype.kind not in "iuf" or (values.ndim == 3 and channels == 1):
                raise ValueError("Expected nonempty real M, MA, RGB or RGBA pixels.")
            issue = image_export_error(image_dtype, channels, format_)
            if issue:
                raise ValueError(issue)
            depths = image_depths(image_dtype, format_)
            if image_depth is not None and image_depth not in depths:
                raise ValueError("16-bit output requires a uint16 or floating-point image and PNG format.")
            pixels = _image_pixels(cast(RealArray, values), image_dtype, image_depth or depths[0], image_range)
            if pixels.dtype == np.uint16 and channels > 1:
                return _multichannel_png16(pixels)
        buffer = BytesIO()
        Image.fromarray(pixels).save(buffer, format=format_.value.upper())
        return buffer.getvalue()
    if format_ not in (ExportFormat.CSV, ExportFormat.TXT):
        raise ValueError(f"Unsupported format: {format_}")
    if values.ndim not in (1, 2) or np.iscomplexobj(values):
        raise ValueError("Text requires a real 1D/2D matrix. Select an image channel or split complex components.")
    text = StringIO()
    # Decimal integer formatting preserves uint64; floating point uses sufficient
    # significant digits for its dtype, independently of compact plot labels.
    precision = 0
    if values.dtype.kind == "f":
        # The kind check does not narrow Array's dtype union for static typing;
        # its canonical name selects finfo's string overload without conversion.
        precision = math.ceil(1 + (np.finfo(values.dtype.name).nmant + 1) * math.log10(2))
    np.savetxt(text, values, fmt=f"%.{precision}g" if precision else "%d",
               delimiter="," if format_ == ExportFormat.CSV else "\t")
    return text.getvalue().encode("utf-8")


def image_export_error(dtype: np.dtype[np.generic], channels: int, format_: ExportFormat) -> str | None:
    """Return the image encoder restriction for the dialog and worker, if any."""
    if channels not in (1, 2, 3, 4) or (dtype.kind != "f" and dtype not in (np.uint8, np.uint16)):
        return "Expected uint8, uint16 or floating-point M, MA, RGB or RGBA pixels."
    if format_ == ExportFormat.BMP and channels in (2, 4):
        return "Use PNG to preserve alpha. BMP supports only 8-bit grayscale or RGB."
    return None


def _image_pixels(values: RealArray, source_dtype: np.dtype[np.generic], depth: ImageDepth,
                  image_range: ImageRange) -> RealArray:
    """Keep integer units even when bounds or luminance promoted values to float."""
    output = np.uint16 if depth == ImageDepth.UINT16 else np.uint8
    if values.dtype == source_dtype and source_dtype == output:
        return values
    if values.dtype == np.uint16 and source_dtype == np.uint16 and output == np.uint8:
        # Unsigned inputs need no clipping. OpenCV rounds directly into the output.
        import cv2

        return cast(RealArray, cv2.convertScaleAbs(values, alpha=1 / UINT16_PER_BYTE))
    floating = source_dtype.kind == "f"
    low = image_range.lower if floating else 0.0
    high = image_range.upper if floating else 65535.0 if source_dtype == np.uint16 else 255.0
    full_scale = 65535 if depth == ImageDepth.UINT16 else 255
    # Opposite finite endpoints may have an infinite difference in float64.
    halve = not math.isfinite(high - low)
    origin = low * 0.5 if halve else low
    span = high * 0.5 - origin if halve else high - low
    pixels = np.empty(values.shape, dtype=output)
    # Work in row blocks to limit scratch space for full-resolution float images.
    rows = max(1, IMAGE_BLOCK_SAMPLES // (values.size // len(values)))
    for start in range(0, len(values), rows):
        block = slice(start, start + rows)
        scaled = np.fmax(values[block], low, dtype=np.float64)  # Hidden/NaN samples become zero.
        np.minimum(scaled, high, out=scaled)
        if floating:
            if halve:
                scaled *= 0.5
            if origin:
                scaled -= origin
            if span != full_scale:
                if span != 1:
                    scaled /= span
                scaled *= full_scale
        elif source_dtype == np.uint16 and output == np.uint8:
            scaled /= UINT16_PER_BYTE
        np.rint(scaled, out=scaled)
        pixels[block] = scaled
    return pixels


def _multichannel_png16(pixels: RealArray) -> bytes:
    """Encode 16-bit MA/RGB/RGBA without Pillow's multichannel depth conversion."""
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    from vtkmodules.vtkCommonDataModel import vtkImageData
    from vtkmodules.vtkIOImage import vtkPNGWriter

    height, width, channels = pixels.shape
    image = vtkImageData()
    image.SetDimensions(width, height, 1)
    # VTK's image origin is at the bottom left. Keep straight alpha and RGB order.
    samples = np.ascontiguousarray(pixels[::-1]).reshape(-1, channels)
    image.GetPointData().SetScalars(numpy_to_vtk(samples))
    writer = vtkPNGWriter()
    writer.SetInputData(image)
    writer.WriteToMemoryOn()
    writer.Write()
    if writer.GetErrorCode() or writer.GetResult() is None:
        raise ValueError("Could not encode 16-bit PNG pixels.")
    return vtk_to_numpy(writer.GetResult()).tobytes()


def normalized_grayscale(values: Array) -> np.ndarray[tuple[int, ...], np.dtype[np.uint8]]:
    """Map finite 2D real values to an 8-bit grayscale image without modifying them.

    Args:
        values: A nonempty real numeric matrix, after requested crop/bounds.

    Returns:
        Same-shaped uint8 pixels. Finite min/max map to 0/255 with rounding;
        constants and nonfinite gaps map to black. No transpose or resizing.

    Raises:
        ValueError: Complex, nonnumeric, non-2D, empty or entirely nonfinite data.
    """
    if values.ndim != 2 or not values.size or values.dtype.kind not in "biuf":
        raise ValueError("PNG/BMP require a nonempty real 2D matrix. Export a real-valued channel first.")
    real = cast(RealArray, values)
    if real.dtype.kind == "f":
        real = real.astype(np.longdouble, copy=False)
    pixels = normalize_values(real, Normalization(maximum=255))
    np.nan_to_num(pixels, copy=False)
    return np.rint(pixels).astype(np.uint8)


def validate_mat_array(values: Array) -> None:
    """Reject extended precision that MATLAB Level 5 cannot preserve.

    Args:
        values: Numeric array to serialize.

    Raises:
        ValueError: Float or complex precision exceeds MATLAB double precision.
    """
    if (values.dtype.kind == "f" and values.dtype.itemsize > 8
            or values.dtype.kind == "c" and values.dtype.itemsize > 16):
        raise ValueError("MAT cannot preserve this extended precision. Use NPY instead.")
