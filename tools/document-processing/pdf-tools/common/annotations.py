"""Place annotation appearances after a crop, page rotation or deskew."""

import re

import pymupdf

from utils import Pdf


def rect_array(rect: pymupdf.Rect) -> str:
    """Encode a rectangle in PDF coordinates for a box or annotation."""
    return f"[{rect.x0:.8f} {rect.y0:.8f} {rect.x1:.8f} {rect.y1:.8f}]"


def array_value(document: pymupdf.Document, xref: int, key: str) -> str:
    """Read a direct or indirect array without flattening nested ink paths."""
    kind, value = document.xref_get_key(xref, key)
    return document.xref_object(int(value.split()[0])) if kind == "xref" else value


def numbers(value: str) -> list[float]:
    """Extract signed coordinates from a numeric PDF array."""
    return [float(number) for number in re.findall(r"[-+]?(?:\d*\.\d+|\d+\.?\d*)", value)]


def _wrap_stream(document: pymupdf.Document, xref: int, original: pymupdf.Rect,
                 destination: pymupdf.Rect, transform: pymupdf.Matrix) -> int:
    """Preserve the ink's original placement when the hit rectangle changes."""
    bbox = numbers(array_value(document, xref, "BBox"))
    matrix = numbers(array_value(document, xref, "Matrix"))
    if len(bbox) != 4 or (matrix and len(matrix) != 6):
        raise ValueError("Cannot place an annotation with an invalid appearance box/matrix.")
    bounds = pymupdf.Rect(bbox) * (pymupdf.Matrix(*matrix) if matrix else pymupdf.Identity)
    if bounds.is_empty:
        raise ValueError("Cannot place an annotation with an empty appearance.")
    sx, sy = original.width / bounds.width, original.height / bounds.height
    tx, ty = original.x0 - bounds.x0 * sx, original.y0 - bounds.y0 * sy
    placement = pymupdf.Matrix(sx, 0, 0, sy, tx, ty) * transform
    content = ("q " + " ".join(f"{v:.8f}" for v in placement) + " cm /Original Do Q").encode("ascii")
    return Pdf.new_object(document, f"<< /Type /XObject /Subtype /Form /BBox {rect_array(destination)} "
        f"/Resources << /XObject << /Original {xref} 0 R >> >> >>", content)


def transform_appearance(document: pymupdf.Document, xref: int, original: pymupdf.Rect,
                         destination: pymupdf.Rect, transform: pymupdf.Matrix = pymupdf.Identity) -> None:
    """Give this annotation private appearances without altering shared streams.

    Use the identity transform for a crop. A state can contain a single stream
    or a dictionary of named appearances, as in checkboxes and radio buttons.
    """
    if document.xref_get_key(xref, "AP")[0] == "null":
        return
    ap = Pdf.new_object(document, Pdf.read_dictionary(document, xref, "AP"))

    def wrap(target: int) -> str:
        return f"{_wrap_stream(document, target, original, destination, transform)} 0 R"

    for state in ("N", "R", "D"):
        kind, value = document.xref_get_key(ap, state)
        if kind == "xref":
            target = int(value.split()[0])
            if document.xref_is_stream(target):
                document.xref_set_key(ap, state, wrap(target))
                continue
            kind, value = "dict", document.xref_object(target)
        if kind == "dict":
            mapped = re.sub(r"(/[^\s<>\[\]()/]+)\s+(\d+)\s+\d+\s+R",
                            lambda m: f"{m[1]} {wrap(int(m[2]))}", value)
            document.xref_set_key(ap, state, mapped)
    document.xref_set_key(xref, "AP", f"{ap} 0 R")
