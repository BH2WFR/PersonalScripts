"""Binary PLY 1.0 output for full-resolution points, explicit edges and polygons."""

from enum import StrEnum
from io import BytesIO

import numpy as np

from ..core.array_types import Array, ColorArray
from ..core.mesh_geometry import MeshTopology
from .ply_loader import BLOCK_BYTES, SCALARS


class PlyPrecision(StrEnum):
    """Storage for XYZ only. Auto preserves existing coordinate precision."""

    AUTO = "Auto (preserve precision)"
    FLOAT32 = "float32"
    FLOAT64 = "float64"


def coordinate_dtype(values: Array, precision: PlyPrecision) -> np.dtype[np.generic]:
    """Choose a little-endian PLY coordinate type without copying the table."""
    if precision != PlyPrecision.AUTO:
        return np.dtype(precision.value).newbyteorder("<")
    kind = values.dtype.kind
    code = "u1" if kind == "b" else f"{kind}{values.dtype.itemsize}"
    if code not in SCALARS.values():
        code = "f4" if code == "f2" else "f8"
    return np.dtype("<" + code)


def _color_properties(colors: ColorArray | None, count: int) -> str:
    if colors is None:
        return ""
    if colors.dtype != np.uint8 or colors.shape not in ((count, 3), (count, 4)):
        raise ValueError("PLY colors must contain one RGB or RGBA byte tuple per element.")
    fields = ("red", "green", "blue", "alpha")[:colors.shape[1]]
    return "".join(f"property uchar {name}\n" for name in fields)


def _write_records(buffer: BytesIO, values: np.ndarray, code: str, colors: ColorArray | None,
                   count_code: str | None = None) -> None:
    """Interleave numeric fields, list lengths and colors in bounded, unpadded blocks."""
    if not len(values):
        return
    width = values.shape[1]
    dtype = np.dtype("<" + code)
    if count_code is None and colors is None and values.dtype == dtype and values.flags.c_contiguous:
        buffer.write(memoryview(values).cast("B"))
        return
    fields = [("count", "<" + count_code)] if count_code else []
    record = np.dtype([*fields, ("values", dtype, (width,)),
                       ("colors", "u1", (colors.shape[1] if colors is not None else 0,))])
    block = min(len(values), max(1, BLOCK_BYTES // record.itemsize))
    records = np.empty(block, dtype=record)
    if count_code:
        records["count"] = width
    for start in range(0, len(values), block):
        chunk = values[start:start + block]
        out = records[:len(chunk)]
        out["values"] = chunk
        if colors is not None:
            out["colors"] = colors[start:start + block]
        buffer.write(memoryview(out).cast("B"))


def serialize_ply(values: Array, mesh: MeshTopology | None = None, colors: ColorArray | None = None,
                  *, precision: PlyPrecision = PlyPrecision.AUTO) -> bytes:
    """Encode finite XYZ, optional source colors and zero-based connectivity.

    Polygon widths and winding are retained. Raise ValueError for invalid
    references, inconsistent color tables or unrepresentable coordinates.
    """
    if values.ndim != 2 or values.shape[1] != 3 or not len(values) or values.dtype.kind not in "biuf":
        raise ValueError("PLY export requires a nonempty N × 3 real XYZ table.")
    if not np.isfinite(values).all():
        raise ValueError("PLY export requires finite XYZ coordinates.")
    dtype = coordinate_dtype(values, precision)
    code = f"{dtype.kind}{dtype.itemsize}"
    if precision == PlyPrecision.AUTO and (not np.can_cast(values.dtype, dtype, casting="safe")
                                           or (values.dtype.kind in "iu" and values.dtype.itemsize > 4)):
        with np.errstate(invalid="ignore", over="ignore"):
            coordinates = values.astype(dtype)
            if not np.array_equal(coordinates.astype(values.dtype), values):
                raise ValueError("These coordinates exceed the precision of PLY. Use NPY to preserve them.")
            values = coordinates
    scalar = next(name for name, value in SCALARS.items() if value == code)
    header = ["ply\nformat binary_little_endian 1.0\n", f"element vertex {len(values)}\n"]
    header.extend(f"property {scalar} {axis}\n" for axis in "xyz")
    header.append(_color_properties(colors, len(values)))
    count_type = "uchar"
    if mesh is not None:
        mesh.validate(len(values))
        if len(values) - 1 > np.iinfo(np.int32).max:
            raise ValueError("PLY connectivity requires 32-bit vertex indices.")
        if len(mesh.edges):
            header.append(f"element edge {len(mesh.edges)}\nproperty int vertex1\nproperty int vertex2\n")
            header.append(_color_properties(mesh.edge_colors, len(mesh.edges)))
        faces = sum(len(group) for group in mesh.face_groups)
        if faces:
            width = max(group.shape[1] for group in mesh.face_groups)
            count_type = "uchar" if width <= 255 else "uint"
            header.append(f"element face {faces}\nproperty list {count_type} int vertex_indices\n")
            header.append(_color_properties(mesh.face_colors, faces))
    header.append("end_header\n")
    buffer = BytesIO()
    buffer.write("".join(header).encode("ascii"))
    try:
        with np.errstate(over="raise"):
            _write_records(buffer, values, code, colors)
    except FloatingPointError as exc:
        raise ValueError(f"XYZ coordinates exceed the finite range of {dtype.name}. Choose a wider type.") from exc
    if mesh is not None:
        _write_records(buffer, mesh.edges, "i4", mesh.edge_colors)
        offset = 0
        for group in mesh.face_groups:
            stop = offset + len(group)
            rgb = mesh.face_colors[offset:stop] if mesh.face_colors is not None else None
            _write_records(buffer, group, "i4", rgb, SCALARS[count_type])
            offset = stop
    return buffer.getvalue()
