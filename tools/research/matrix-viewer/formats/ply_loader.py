"""Read PLY 1.0 vertices, polygon faces and explicit edges.

Fixed-width properties use bounded NumPy blocks. Variable-length vertex
attributes are consumed in record order. RGB follows vertices, edges and faces.
"""

from __future__ import annotations

from array import array
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import islice
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO

import numpy as np
from ..core.array_types import ColorArray
from ..core.mesh_geometry import MeshTopology

if TYPE_CHECKING:
    from ..core.data_model import RealArray

SCALARS = {
    "char": "i1", "uchar": "u1", "short": "i2", "ushort": "u2",
    "int": "i4", "uint": "u4", "float": "f4", "double": "f8",
    "int8": "i1", "uint8": "u1", "int16": "i2", "uint16": "u2",
    "int32": "i4", "uint32": "u4", "float32": "f4", "float64": "f8",
}
BYTE_ORDER = {"ascii": "=", "binary_little_endian": "<", "binary_big_endian": ">"}
BLOCK_BYTES = 4 * 1024 * 1024


class PlyAction(StrEnum):
    POINTS = "Open points only"
    GEOMETRY = "Open points, edges and faces"
    SKIP = "Cancel"


@dataclass
class _Element:
    name: str
    count: int
    # name -> (value type, optional list-length type), in payload order.
    properties: dict[str, tuple[str, str | None]] = field(default_factory=dict)


@dataclass(frozen=True)
class PlyGeometry:
    """Counts from the header. Edges count explicit records, not polygon sides."""

    points: int
    edges: int
    faces: int
    other: tuple[tuple[str, int], ...]

    @property
    def needs_choice(self) -> bool:
        return bool(self.edges or self.faces or self.other)

    def summary(self) -> str:
        counts = f"Points: {self.points:,}    Explicit edges: {self.edges:,}    Faces: {self.faces:,}"
        if self.other:
            counts += "\nOther elements: " + ", ".join(f"{name}: {count:,}" for name, count in self.other)
        return counts


def _header(stream: BinaryIO) -> tuple[str, list[_Element], PlyGeometry]:
    if stream.readline(16).rstrip() != b"ply":
        raise ValueError("Missing PLY file signature.")
    fmt = stream.readline(128).split()
    if len(fmt) != 3 or fmt[0] != b"format" or fmt[2] != b"1.0":
        raise ValueError("Expected a PLY 1.0 format declaration.")
    encoding = fmt[1].decode("ascii")
    if encoding not in BYTE_ORDER:
        raise ValueError(f"Unsupported PLY encoding: {encoding}.")
    elements: dict[str, _Element] = {}
    current = None
    for line in stream:
        tokens = line.split()
        if not tokens or tokens[0] in (b"comment", b"obj_info"):
            continue
        match line.decode("ascii").split():
            case ["end_header"]:
                break
            case ["element", name, count_text]:
                count = int(count_text)
                if count < 0 or name in elements:
                    raise ValueError(f"Invalid or duplicate PLY element: {name}.")
                current = elements[name] = _Element(name, count)
                continue
            case ["property", scalar, name]:
                length = None
            case ["property", "list", length, scalar, name]:
                if SCALARS.get(length, "f")[0] not in "iu":
                    raise ValueError(f"Invalid PLY list count type: {length}.")
            case _:
                raise ValueError(f"Invalid PLY header declaration: {line[:120]!r}.")
        if current is None or scalar not in SCALARS or name in current.properties:
            raise ValueError(f"Invalid or duplicate PLY property: {name} ({scalar}).")
        current.properties[name] = SCALARS[scalar], SCALARS[length] if length is not None else None
    else:
        raise ValueError("Incomplete PLY header: missing end_header.")
    vertex = elements.get("vertex")
    counts = {element.name: element.count for element in elements.values()}
    geometry = PlyGeometry(counts.get("vertex", 0), counts.get("edge", 0), counts.get("face", 0),
                           tuple((name, n) for name, n in counts.items()
                                 if n and name not in ("vertex", "edge", "face", "camera")))
    if vertex is None or not vertex.count:
        raise ValueError(f"{geometry.summary()}\nThe PLY file contains no vertices to display.")
    if any(axis not in vertex.properties or vertex.properties[axis][1] is not None for axis in "xyz"):
        raise ValueError(f"{geometry.summary()}\nPLY vertices require scalar x, y and z properties.")
    return encoding, list(elements.values()), geometry


def inspect_ply(path: Path) -> PlyGeometry:
    """Read only the header so canceling a mesh import never loads its payload."""
    with path.open("rb") as stream:
        try:
            return _header(stream)[2]
        except ValueError as exc:
            raise ValueError(f"{path.name}\n{exc}") from exc


def _rgb_fields(element: _Element) -> tuple[str, ...]:
    """Read complete RGB triples and optional alpha, including CAD color validity."""
    for names in (("red", "green", "blue"), ("r", "g", "b"), ("diffuse_red", "diffuse_green", "diffuse_blue")):
        if all(name in element.properties and element.properties[name][1] is None for name in names):
            if "alpha" in element.properties and element.properties["alpha"][1] is None:
                return (*names, "alpha")
            return names
    return ()


def _element_colors(values: np.ndarray, element: _Element, fields: tuple[str, ...]) -> ColorArray:
    """Keep the alpha scale independent of the RGB triple, including mixed storage types."""
    if len(fields) == 3 or values.dtype == np.uint8:
        return _rgb_bytes(values)
    rgb_type = np.result_type(*(np.dtype(element.properties[name][0]) for name in fields[:3]))
    alpha_type = np.dtype(element.properties["alpha"][0])
    rgb = _rgb_bytes(values[:, :3].astype(rgb_type, copy=False))
    alpha = _rgb_bytes(values[:, 3:].astype(alpha_type, copy=False))
    return np.column_stack((rgb, alpha))


def _rgb_bytes(values: np.ndarray) -> ColorArray:
    """Convert normalized floats, 8-bit values and full-range wider integers to RGB bytes."""
    if values.dtype == np.uint8:
        return values
    scale = 1.0
    if values.dtype.kind == "f" and np.max(values, initial=0) <= 1:
        scale = 255.0
    elif values.dtype.kind in "iu" and np.max(values, initial=0) > 255:
        scale = 255.0 / np.iinfo(values.dtype).max
    return np.rint(np.clip(np.nan_to_num(values) * scale, 0, 255)).astype(np.uint8)


def _read_triangles(stream: BinaryIO, count: int, order: str) -> array:
    """Read binary triangle lists in blocks after checking the exact payload size."""
    dtype = np.dtype([("width", "u1"), ("indices", order + "i4", (3,))])
    result = array("q")
    block = BLOCK_BYTES // dtype.itemsize
    for start in range(0, count, block):
        size = min(block, count - start)
        records = np.fromfile(stream, dtype=dtype, count=size)
        if len(records) != size or not np.all(records["width"] == 3):
            raise ValueError("Invalid or truncated binary PLY triangle records.")
        result.frombytes(np.ascontiguousarray(records["indices"], dtype=np.int64).data.cast("B"))
    return result


def _read_variable(stream: BinaryIO, element: _Element, encoding: str, end: int,
                   xyz: RealArray | None, *, index_property: str | None = None,
                   faces: dict[int, array] | None = None, edges: np.ndarray | None = None,
                   colors: np.ndarray | None = None, fields: tuple[str, ...] = (),
                   face_rows: dict[int, array] | None = None) -> None:
    """Read variable-width geometry and track the row permutation used to group polygons."""
    ascii_data = encoding == "ascii"
    props = [(name, np.dtype(BYTE_ORDER[encoding] + value),
              None if length is None else np.dtype(BYTE_ORDER[encoding] + length))
             for name, (value, length) in element.properties.items()]
    for row in range(element.count):
        tokens = stream.readline().split() if ascii_data else []
        pos = 0
        for name, value, length in props:
            dtype = value if length is None else length
            if ascii_data:
                if pos >= len(tokens):
                    raise ValueError(f"Incomplete PLY {element.name} record {row}.")
                item = dtype.type(tokens[pos])
                pos += 1
            else:
                raw = stream.read(dtype.itemsize)
                if len(raw) != dtype.itemsize:
                    raise ValueError(f"Truncated PLY {element.name} record {row}.")
                item = np.frombuffer(raw, dtype=dtype)[0]
            if length is not None:
                count = int(item)
                if count < 0:
                    raise ValueError("Negative PLY list length.")
                indices = None
                if ascii_data:
                    if pos + count > len(tokens):
                        raise ValueError(f"Truncated PLY list in {element.name} record {row}.")
                    indices = np.asarray(tokens[pos:pos + count], dtype=value)
                    pos += count
                elif name == index_property:
                    size = count * value.itemsize
                    if size > end - stream.tell():
                        raise ValueError("Truncated binary PLY index list.")
                    indices = np.frombuffer(stream.read(size), dtype=value)
                elif stream.seek(count * value.itemsize, 1) > end:
                    raise ValueError("Truncated binary PLY list.")
                if name == index_property and indices is not None:
                    if faces is not None:
                        if count < 3:
                            raise ValueError(f"PLY face {row} has fewer than three vertices.")
                        if count not in faces:
                            faces[count] = array("q")
                        faces[count].frombytes(indices.astype(np.int64, copy=False).tobytes())
                        if face_rows is not None:
                            if count not in face_rows:
                                face_rows[count] = array("q")
                            face_rows[count].append(row)
                    elif edges is not None:
                        if count != 2:
                            raise ValueError(f"PLY edge {row} must have two vertices.")
                        edges[row] = indices
            elif edges is not None and index_property is None and name in ("vertex1", "vertex2"):
                edges[row, 0 if name == "vertex1" else 1] = item
            elif xyz is not None and name in ("x", "y", "z"):
                xyz[row, "xyz".index(name)] = item
            elif colors is not None and name in fields:
                colors[row, fields.index(name)] = item
        if ascii_data and pos != len(tokens):
            raise ValueError(f"Unexpected fields in PLY {element.name} record {row}.")


def read_ply(path: Path, *, vertices_only: bool | None = None) -> tuple[RealArray, MeshTopology | None]:
    """Read XYZ and optional connectivity for geometry-only callers."""
    points, topology, _ = read_colored_ply(path, vertices_only=vertices_only)
    return points, topology


def read_colored_ply(path: Path, *, vertices_only: bool | None = None) -> tuple[RealArray, MeshTopology | None, ColorArray | None]:
    """Return XYZ, optional colored connectivity and original per-vertex RGB.

    Mixed geometry requires choosing between point and mesh display.
    Opening only vertices retains their RGB even when faces or edges are skipped.
    """
    with path.open("rb") as stream:
        encoding, elements, geometry = _header(stream)
        if geometry.needs_choice and vertices_only is None:
            raise ValueError(f"{geometry.summary()}\nChoose '{PlyAction.POINTS}' or '{PlyAction.GEOMETRY}'.")
        offset = stream.tell()
        end = stream.seek(0, 2)
        stream.seek(offset)
        vertex = next(e for e in elements if e.name == "vertex")
        # Check declared sizes before allocating XYZ, even for truncated files
        # that claim billions of vertices. A list requires at least its count.
        minimum = 0
        for element in elements:
            if encoding == "ascii":
                # One character per field and a separator between fields.
                row_bytes = max(0, 2 * len(element.properties) - 1)
            else:
                row_bytes = sum(np.dtype(length or value).itemsize for value, length in element.properties.values())
            minimum += element.count * row_bytes
        if minimum > end - offset:
            raise ValueError("Truncated PLY data: declared records exceed the payload size.")
        order = BYTE_ORDER[encoding]
        coord_type = np.result_type(*(np.dtype(vertex.properties[axis][0]) for axis in "xyz"))
        xyz: RealArray = np.empty((vertex.count, 3), dtype=coord_type)
        mesh = vertices_only is False and bool(geometry.faces or geometry.edges)
        face_groups: dict[int, array] = {}
        face_rows: dict[int, array] = {}
        rgb: dict[str, ColorArray] = {}
        edge_ids = np.empty((geometry.edges if mesh else 0, 2), dtype=np.int64)
        for element in elements:
            if not element.count:
                continue
            if not element.properties:
                raise ValueError(f"PLY element '{element.name}' has no properties.")
            face = mesh and element.name == "face"
            edge = mesh and element.name == "edge"
            fields = _rgb_fields(element) if element is vertex or face or edge else ()
            colors = None
            if fields:
                dtype = np.result_type(*(np.dtype(element.properties[name][0]) for name in fields))
                colors = np.empty((element.count, len(fields)), dtype=dtype)
            index_property = None
            if face or edge:
                index_property = next((name for name in ("vertex_indices", "vertex_index")
                                       if name in element.properties and element.properties[name][1] is not None
                                       and element.properties[name][0][0] in "iu"), None)
                if index_property is None and (face or not all(
                        name in element.properties and element.properties[name][0][0] in "iu"
                        and element.properties[name][1] is None for name in ("vertex1", "vertex2"))):
                    raise ValueError(f"PLY {element.name} records need integer vertex indices.")
            # At least three indices per valid polygon. This exact remaining
            # size therefore implies triangles, even without a file marker.
            if (face and encoding != "ascii" and element is elements[-1]
                    and element.properties == {"vertex_indices": ("i4", "u1")}
                    and end - stream.tell() == element.count * (1 + 3 * 4)):
                face_groups[3] = _read_triangles(stream, element.count, order)
                continue
            if any(length is not None for _, length in element.properties.values()):
                _read_variable(stream, element, encoding, end, xyz if element is vertex else None,
                               index_property=index_property, faces=face_groups if face else None,
                               edges=edge_ids if edge else None, colors=colors, fields=fields,
                               face_rows=face_rows if face and fields else None)
                if colors is not None:
                    rgb[element.name] = _element_colors(colors, element, fields)
                continue
            dtype = np.dtype([(name, order + value) for name, (value, _) in element.properties.items()])
            if encoding != "ascii" and element.count * dtype.itemsize > end - stream.tell():
                raise ValueError(f"Truncated binary PLY data for '{element.name}'.")
            block = max(1, BLOCK_BYTES // dtype.itemsize)
            for start in range(0, element.count, block):
                n = min(block, element.count - start)
                records = (np.loadtxt(islice(stream, n), dtype=dtype, comments=None, ndmin=1)
                           if encoding == "ascii" else np.fromfile(stream, dtype=dtype, count=n))
                if len(records) != n:
                    raise ValueError(f"Incomplete PLY data for '{element.name}'.")
                if colors is not None:
                    for column, name in enumerate(fields):
                        colors[start:start + n, column] = records[name]
                if element is vertex:
                    for column, name in enumerate("xyz"):
                        xyz[start:start + n, column] = records[name]
                elif edge:
                    for column, name in enumerate(("vertex1", "vertex2")):
                        edge_ids[start:start + n, column] = records[name]
            if colors is not None:
                rgb[element.name] = _element_colors(colors, element, fields)
        if any(chunk.strip() for chunk in iter(lambda: stream.read(8192), b"")):
            raise ValueError("Extra PLY data after the declared elements.")
    topology = None
    if mesh:
        face_colors = None
        if face_rows:
            order_ids = np.concatenate([np.frombuffer(rows, dtype=np.int64) for rows in face_rows.values()])
            face_colors = rgb["face"][order_ids]
        topology = MeshTopology(tuple(np.frombuffer(ids, dtype=np.int64).reshape(-1, width)
                                      for width, ids in face_groups.items()), edge_ids, face_colors, rgb.get("edge"))
        topology.validate(len(xyz))
    return xyz, topology, rgb.get("vertex")
