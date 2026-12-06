"""Metadata-first selection for NPY/NPZ/MAT and ranged tabular input.

Requirements: numpy, scipy/h5py for MAT, openpyxl for XLSX/XLSM and xlrd for XLS.
Usage: inspect_source runs in a worker; only chosen members are then decoded.
Numeric rank-3 arrays are selectable for explicit splitting along a chosen axis.
"""

from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import IO
from zipfile import ZipFile

import numpy as np

from ..core.array_validation import NUMERIC_KINDS, STRING_KINDS, validate_shape
from .csv_loader import detect_delimiter, text_records
from ..core.source_types import EXCEL_EXTENSIONS
from .excel_io import PREVIEW_COLUMNS, PREVIEW_ROWS, inspect_excel
from .mat_loader import inspect_mat
from .ply_loader import PlyGeometry, inspect_ply
from .table_data import HeaderMode, TableRange

INSPECT_EXTENSIONS = frozenset({".npy", ".npz", ".mat", ".csv", ".txt", ".ply", *EXCEL_EXTENSIONS})


class SplitAxis(IntEnum):
    """Zero-based source axis to remove when creating each 2D matrix."""

    FIRST = 0
    SECOND = 1
    THIRD = 2


@dataclass(frozen=True)
class ImportMember:
    """One source matrix/sheet and metadata safe to display before loading."""

    key: str | None
    label: str
    shape: tuple[int, ...]
    kind: str
    error: str = ""
    preview: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class ImportChoice:
    """Selected member plus optional original table bounds/header/delimiter."""

    key: str | None
    region: TableRange = TableRange()
    header: HeaderMode = HeaderMode.AUTO
    delimiter: str | None = None
    split_axis: SplitAxis | None = None
    include_file_prefix: bool = True
    ply_vertices_only: bool | None = None


@dataclass(frozen=True)
class ImportCatalog:
    """One file's selectable metadata and format-specific range support."""

    path: Path
    members: tuple[ImportMember, ...]
    tabular: bool = False
    text: bool = False
    delimiter: str | None = None
    preferred_key: str | None = None
    ply_geometry: PlyGeometry | None = None


def _numpy_member(stream: IO[bytes], key: str | None, label: str) -> ImportMember:
    """Read an NPY header, preserving shape/type even for unsupported members."""
    shape: tuple[int, ...] = ()
    kind = "unknown"
    error = ""
    try:
        version = np.lib.format.read_magic(stream)
        if version == (1, 0):
            shape, _, dtype = np.lib.format.read_array_header_1_0(stream)
        elif version in ((2, 0), (3, 0)):
            shape, _, dtype = np.lib.format.read_array_header_2_0(stream)
        else:
            raise ValueError(f"Unsupported NPY header version: {version}")
        kind = str(dtype)
        validate_shape(shape, label, allow_3d=dtype.kind in NUMERIC_KINDS)
        if dtype.kind not in NUMERIC_KINDS | STRING_KINDS:
            raise ValueError(f"Unsupported dtype: {dtype}; select a numeric array.")
    except (ValueError, EOFError, TypeError) as exc:
        error = str(exc)
    return ImportMember(key, label, shape, kind, error)


def inspect_text(path: Path, delimiter: str | None = None) -> tuple[str, ImportMember]:
    """Stream exact table dimensions and keep just its top-left preview cells."""
    preview: list[tuple[str, ...]] = []
    rows = columns = 0
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        if delimiter is None:
            delimiter = detect_delimiter(stream.read(8192))
            stream.seek(0)
        for rows, record in enumerate(text_records(stream, delimiter), 1):
            columns = max(columns, len(record))
            if rows <= PREVIEW_ROWS:
                preview.append(tuple(record[:PREVIEW_COLUMNS]))
    if not rows or not columns:
        raise ValueError("The text file contains no table records.")
    return delimiter, ImportMember(None, path.name, (rows, columns), "Text table", preview=tuple(preview))


def inspect_source(path: Path, key: str | None = None) -> ImportCatalog:
    """Inspect dimensions/types and small table previews without decoding arrays.

    Args:
        path: NPY/NPZ/MAT/XLSX/XLSM/XLS/CSV/TXT or PLY input.
        key: Optional preferred archive member; unknown names are errors.

    Returns:
        Catalog with invalid array members marked unselectable. Table dimensions
        include headings and notes; CSV rows count parsed records, including blanks.

    Raises:
        ValueError: Empty/unsupported files or unknown requested member.
        OSError/ImportError: Inaccessible source or unavailable Excel dependency.
    """
    suffix = path.suffix.lower()
    delimiter: str | None = None
    text = suffix in (".csv", ".txt")
    tabular = text or suffix in EXCEL_EXTENSIONS
    members: list[ImportMember] = []
    if suffix == ".ply":
        geometry = inspect_ply(path)
        member = ImportMember(None, path.name, (geometry.points, 3), "PLY vertices")
        return ImportCatalog(path, (member,), ply_geometry=geometry)
    if suffix == ".npy":
        with path.open("rb") as stream:
            members = [_numpy_member(stream, None, path.name)]
    elif suffix == ".npz":
        with ZipFile(path) as archive:
            for name in archive.namelist():
                if name.endswith("/"):
                    continue
                label = name[:-4] if name.endswith(".npy") else name
                with archive.open(name) as stream:
                    members.append(_numpy_member(stream, label, label))
    elif suffix == ".mat":
        members = [ImportMember(item.name, item.name, item.shape, item.kind, item.error)
                   for item in inspect_mat(path, allow_3d=True)]
    elif suffix in EXCEL_EXTENSIONS:
        members = [ImportMember(item.name, item.name, item.shape, "Worksheet", preview=item.preview)
                   for item in inspect_excel(path)]
    elif text:
        delimiter, member = inspect_text(path)
        members = [member]
    else:
        raise ValueError(f"Unsupported table/archive format: {suffix}")
    if not members:
        raise ValueError(f"No matrices or worksheets were found in {path.name}.")
    if not any(not member.error for member in members):
        raise ValueError(f"No supported numeric matrices in {path.name}.\n" + "\n".join(f"{member.label}: {member.error}" for member in members))
    if key is not None and suffix != ".npy":
        selected = next((member for member in members if member.key == key), None)
        if selected is None:
            raise ValueError(f"Member {key!r} is unavailable in {path.name}.")
        if selected.error:
            raise ValueError(f"{key}: {selected.error}")
    return ImportCatalog(path, tuple(members), tabular, text, delimiter, key)
