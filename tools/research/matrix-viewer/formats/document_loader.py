"""Decode files into documents and expand selected archive members in source order."""

from dataclasses import dataclass, replace
from mmap import mmap
from pathlib import Path
from time import perf_counter
from typing import cast

import cv2
import numpy as np

from ..core.array_validation import validate_numeric_array, validate_source_array
from ..core.data_model import (IMAGE_EXTENSIONS, TEXT_EXTENSIONS, Array, Document, ImageMember, ImageSource,
                               RealArray, SourceArray, default_selection, select_image_member)
from .csv_loader import read_csv
from ..core.source_types import EXCEL_EXTENSIONS
from .excel_io import read_excel
from .image_metadata import read_image_metadata
from .import_catalog import ImportChoice
from .mat_loader import read_mat
from .msh_loader import read_msh
from .ply_loader import read_colored_ply
from .step_loader import read_colored_step
from .table_data import HeaderMode, TableRange


def load_document(path: Path, key: str | None = None, *, region: TableRange = TableRange(),
                  header: HeaderMode = HeaderMode.AUTO, delimiter: str | None = None,
                  allow_3d: bool = False, ply_vertices_only: bool | None = None) -> Document:
    """Read one array or image, preserving numeric precision and image channels.

    Args:
        path: Existing NPY, NPZ, MAT, Excel, numeric CSV/TXT, PLY, STEP, MSH or image file.
        key: NPZ member, MAT variable or image matrix label. None chooses the
            first usable array, RGB grayscale for color images, or monochrome.
        region: One-based inclusive original table range for Excel/CSV/TXT only.
        header: Table header treatment, applied after selecting the range.
        delimiter: CSV/TXT delimiter; None auto-detects.
        allow_3d: Accept numeric rank 3 only for explicit splitting by load_file.
        ply_vertices_only: True extracts vertices, False includes connectivity; None requires a choice for mixed PLY.

    Returns:
        Document containing numeric data, with RGB(A) image channel ordering.

    Raises:
        ValueError: Unreadable files, missing members, empty, unsupported or
            malformed data. Includes the path, requested member and reason.

    Side effects:
        Prints image loading, header and decoder diagnostics to the console.
    """
    try:
        return _read_document(path, key, region, header, delimiter, allow_3d=allow_3d,
                              ply_vertices_only=ply_vertices_only)
    except Exception as exc:
        if isinstance(exc, FileNotFoundError):
            reason = "The file does not exist or is no longer accessible."
        elif isinstance(exc, PermissionError):
            reason = "Permission denied. Check file permissions and whether another program has locked it."
        elif isinstance(exc, IsADirectoryError):
            reason = "The selected path is a directory, not a matrix file."
        elif isinstance(exc, MemoryError):
            reason = "Not enough memory to load this array. Save a smaller array or close other large datasets."
        else:
            reason = str(exc) or type(exc).__name__
            if "Python objects in dtype" in reason or "Object arrays cannot be loaded" in reason:
                reason = ("Object arrays are not supported. Save a nonempty 1D/2D boolean, integer, "
                          "real or complex numeric array without Python objects.")
        member = f"\nArray / variable: {key}" if key is not None else ""
        raise ValueError(f"Cannot open file:\n{path}{member}\n\n{reason}") from exc


def _read_document(path: Path, key: str | None, region: TableRange, header: HeaderMode,
                   delimiter: str | None, *, allow_3d: bool = False, ply_vertices_only: bool | None = None) -> Document:
    """Decode one source; the public boundary adds file context to failures."""
    if path.is_dir():
        raise IsADirectoryError(str(path))
    if not path.is_file():
        raise FileNotFoundError(str(path))
    suffix = path.suffix.lower()
    keys: tuple[str, ...] = ()
    image = suffix in IMAGE_EXTENSIONS
    if suffix == ".npz":
        loaded = np.load(path, allow_pickle=False)
        if not isinstance(loaded, np.lib.npyio.NpzFile):
            raise ValueError("The file is not an NPZ archive. Check its contents and extension.")
        with loaded as archive:
            keys = tuple(archive.files)
            if not keys:
                raise ValueError("The NPZ archive has no arrays.")
            if key is not None:
                if key not in keys:
                    raise ValueError(f"NPZ member {key!r} does not exist. Available: {', '.join(keys)}")
                array = archive[key]
            else:
                # Metadata/object/empty members should not hide usable arrays.
                problems: list[str] = []
                for candidate in keys:
                    try:
                        member = validate_source_array(archive[candidate], f"NPZ member {candidate!r}", allow_3d=allow_3d)
                    except ValueError as exc:
                        problems.append(f"{candidate}: {exc}")
                        continue
                    key, array = candidate, member
                    break
                else:
                    details = "\n".join(problems)
                    raise ValueError(f"The NPZ archive has no supported nonempty 1D/2D numeric arrays.\n{details}")
    elif suffix == ".ply":
        points, topology, colors = read_colored_ply(path, vertices_only=ply_vertices_only)
        provenance = ("PLY mesh: original XYZ vertices and connectivity." if topology is not None
                      else "PLY point cloud: original XYZ coordinates.")
        return Document(path, points, csv_headers=("X", "Y", "Z"), is_xyz_source=True,
                        topology=topology, vertex_colors=colors, import_provenance=provenance)
    elif suffix == ".msh":
        points, topology = read_msh(path)
        return Document(path, points, csv_headers=("X", "Y", "Z"), is_xyz_source=True, topology=topology,
                        import_provenance="Gmsh MSH in source units. All nodes, lines, surfaces and volume "
                                          "boundaries. Higher-order elements use corner nodes. Solver fields omitted.")
    elif suffix in (".stp", ".step"):
        points, topology, colors = read_colored_step(path)
        return Document(path, points, csv_headers=("X", "Y", "Z"), is_xyz_source=True,
                        topology=topology, vertex_colors=colors,
                        import_provenance="STEP display mesh: tessellated XYZ coordinates in mm.")
    elif suffix == ".npy":
        with path.open("rb") as stream:
            if stream.read(len(np.lib.format.MAGIC_PREFIX)) != np.lib.format.MAGIC_PREFIX:
                raise ValueError("Invalid NPY file header. The file is damaged or is not a NumPy NPY file.")
        array = np.load(path, allow_pickle=False, mmap_mode="r")
    elif suffix == ".mat":
        try:
            mat = read_mat(path, key, allow_3d=allow_3d)
        except (OSError, ValueError, TypeError, IndexError, NotImplementedError) as exc:
            raise ValueError(f"Cannot read this MATLAB MAT file.\n{exc}") from exc
        return Document(path, cast(SourceArray, mat.values), mat.keys, mat.key)
    elif suffix in EXCEL_EXTENSIONS:
        table, keys, selected = read_excel(path, key, region, header)
        validate_numeric_array(table.values, f"Worksheet {selected!r}")
        return Document(path, table.values, keys, selected, csv_headers=table.headers,
                        import_provenance=f"Excel input: {region}; {header.value}")
    elif suffix in TEXT_EXTENSIONS:
        try:
            table = read_csv(path, region, header, delimiter)
        except (ValueError, UnicodeError) as exc:
            raise ValueError(f"Cannot read {path.name} as a numeric CSV table. "
                             f"Expected UTF-8 with comma, semicolon, tab or whitespace separators.\n{exc}") from exc
        validate_numeric_array(table.values, "Text matrix")
        return Document(path, table.values, csv_headers=table.headers,
                        import_provenance=f"Text input: {region}; {header.value}; delimiter={delimiter or 'automatic'!r}")
    elif image:
        started = perf_counter()
        print(f"[Image] Opening: {path}", flush=True)
        # Decode bytes for Unicode paths and preserve 16-bit image data.
        decoded = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if decoded is None:
            raise ValueError("The image could not be decoded.")
        array = decoded
        if array.ndim == 3 and array.shape[-1] in (3, 4):
            order = [2, 1, 0] if array.shape[-1] == 3 else [2, 1, 0, 3]
            array = array[..., order]
        metadata = read_image_metadata(path)
        if array.ndim == 2:
            channels = (ImageMember.MONO,)
        elif array.ndim == 3 and array.shape[-1] in (2, 3, 4):
            if metadata.grayscale or array.shape[-1] == 2:
                if array.shape[-1] in (2, 4):
                    array = array[..., [0, array.shape[-1] - 1]]
                    channels = (ImageMember.MONO, ImageMember.ALPHA)
                else:
                    array = array[..., 0]
                    channels = (ImageMember.MONO,)
            else:
                channels = (ImageMember.RED, ImageMember.GREEN, ImageMember.BLUE)
                if array.shape[-1] == 4:
                    channels += (ImageMember.ALPHA,)
        else:
            raise ValueError(f"Unsupported decoded image layout: {array.shape}")
        source = ImageSource(cast(RealArray, array), channels, metadata)
        members = source.keys
        document = Document(path, cast(Array, array), members, is_image=True, image_source=source)
        document = select_image_member(document, key or (
            ImageMember.RGB_GRAY.value if ImageMember.RED in channels else ImageMember.MONO.value))
        print(
            f"[Image] Format: {metadata.format}; file mode: {metadata.mode}; file depth: {metadata.depth}\n"
            f"[Image] Decoded: {source.layout}; channels: {', '.join(channel.value for channel in channels)}; "
            f"shape: {source.pixels.shape}; dtype: {source.pixels.dtype}; "
            f"{source.pixels.dtype.itemsize * 8}-bit/channel; {source.pixels.nbytes / (1024 ** 2):.2f} MiB\n"
            f"[Image] Matrices: {' | '.join(members)}\n"
            f"[Image] Selected: {document.key}; shape: {document.array.shape}; dtype: {document.array.dtype}; "
            f"loaded in {(perf_counter() - started) * 1000:.1f} ms",
            flush=True,
        )
        return document
    else:
        raise ValueError(f"Unsupported file extension: {suffix}")
    label = f"NPZ member {key!r}" if suffix == ".npz" else "NPY array"
    try:
        numeric = validate_source_array(array, label, allow_3d=allow_3d)
    except ValueError:
        # A retained exception traceback can otherwise keep a rejected NPY
        # mapping alive and lock the file on Windows until garbage collection.
        if isinstance(array, np.memmap) and isinstance(array.base, mmap):
            array.base.close()
        raise
    return Document(path, cast(SourceArray, numeric), keys, key, image)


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
