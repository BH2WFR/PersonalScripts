"""Apply one displayed-page transform to PDF content, searchable text and annotations."""

from collections.abc import Callable
import re

import pymupdf
from pymupdf import mupdf
from utils import Pdf
from ..common.annotations import array_value, numbers, rect_array, transform_appearance
from .engine import pdf_to_display
from .model import Settings
from .scan import rebuild_scan


def _operands(values: pymupdf.Matrix | pymupdf.Rect | pymupdf.Point) -> str:
    return " ".join(f"{v:.9f}" for v in values)


def has_hidden_text(page: pymupdf.Page) -> bool:
    """Detect nonpainting OCR glyphs without treating visible native text as OCR."""
    return any(span["chars"] and (span["type"] == 3 or span["opacity"] == 0)
               for span in page.get_texttrace())


class _HiddenTextFilter(mupdf.PdfSanitizeFilterOptions2):
    def __init__(self) -> None:
        super().__init__()
        self.use_virtual_text_filter()

    def text_filter(self, arg_0: object, arg_2: object, arg_3: int, arg_4: object, arg_5: object,
                    arg_6: object, arg_7: int, arg_8: float, arg_9: float) -> int:
        """Match MuPDF's callback signature and drop only invisible, non-clipping glyphs."""
        mode, fill_alpha, stroke_alpha = arg_7, arg_8, arg_9
        # Modes 4–7 contribute glyph outlines to the clipping path.
        return int(mode == 3 or mode == 0 and fill_alpha == 0 or mode == 1 and stroke_alpha == 0
                   or mode == 2 and fill_alpha == stroke_alpha == 0)


def clear_hidden_text(page: pymupdf.Page) -> None:
    """Remove invisible glyphs, preserving advances of visible text sharing the same text object."""
    if not has_hidden_text(page):
        return
    native = pymupdf._as_pdf_page(page.this)
    if native is None:
        raise ValueError("Cannot remove hidden text from a non-PDF page.")
    options = pymupdf._make_PdfFilterOptions(instance_forms=1, sanitize=1, sopts=_HiddenTextFilter())
    mupdf.pdf_filter_page_contents(native.doc(), native, options)


def _move_annotations(page: pymupdf.Page, matrix: pymupdf.Matrix, *, normalize_rotation: bool = False) -> None:
    doc = page.parent
    assert doc is not None
    for ref, _, _ in page.annot_xrefs():
        coords = numbers(array_value(doc, ref, "Rect"))
        if len(coords) != 4:
            continue
        old = pymupdf.Rect(coords).normalize()
        placement = matrix
        if normalize_rotation:
            kind, flags = doc.xref_get_key(ref, "F")
            if kind == "int" and int(flags) & mupdf.PDF_ANNOT_IS_NO_ROTATE:
                # NoRotate keeps an annotation upright around its PDF upper-left corner.
                anchor = pymupdf.Point(old.x0, old.y1)
                delta = anchor * matrix - anchor
                placement = pymupdf.Matrix(1, 0, 0, 1, delta.x, delta.y)
        new = old * placement
        rotates = (placement.a, placement.b, placement.c, placement.d) != (1, 0, 0, 1)
        if rotates and not old.is_empty:
            transform_appearance(doc, ref, old, new, placement)
        doc.xref_set_key(ref, "Rect", rect_array(new))
        for key in ("QuadPoints", "Vertices", "InkList", "L", "CL"):
            value = array_value(doc, ref, key)
            if value.startswith("["):
                def move(match: re.Match[str]) -> str:
                    points = numbers(match[0])
                    return "[" + " ".join(_operands(pymupdf.Point(x, y) * placement)
                                          for x, y in zip(points[::2], points[1::2])) + "]"
                doc.xref_set_key(ref, key, re.sub(r"\[[^\[\]]*\]", move, value))


def normalize_page_rotation(page: pymupdf.Page) -> pymupdf.Matrix | None:
    """Move the effective page rotation into content and page boxes without re-encoding images."""
    if page.rotation == 0:
        return None
    doc = page.parent
    assert doc is not None
    native = mupdf.pdf_page_from_fz_page(page.this)
    obj = mupdf.pdf_lookup_page_obj(native.doc(), page.number)
    matrix = pymupdf.Matrix(-page.rotation)
    media = page.mediabox * matrix
    matrix.e, matrix.f = -media.x0, -media.y0
    for key in ("MediaBox", "CropBox", "BleedBox", "TrimBox", "ArtBox"):
        box = (mupdf.pdf_dict_gets_inheritable(obj, key) if key in ("MediaBox", "CropBox")
               else mupdf.pdf_dict_gets(obj, key))
        if mupdf.pdf_array_len(box) == 4:
            doc.xref_set_key(page.xref, key, rect_array(pymupdf.Rect(mupdf.pdf_to_rect(box)) * matrix))
    if page.get_contents():
        page.wrap_contents()
        content = page.get_contents()
        before = Pdf.new_object(doc, data=f"q {_operands(matrix)} cm\n".encode("ascii"))
        after = Pdf.new_object(doc, data=b"\nQ")
        doc.xref_set_key(page.xref, "Contents", "[" + " ".join(f"{r} 0 R" for r in (before, *content, after)) + "]")
    _move_annotations(page, matrix, normalize_rotation=True)
    doc.xref_set_key(page.xref, "Rotate", "0")
    return matrix


def remap_rotation_destinations(document: pymupdf.Document, matrices: dict[int, pymupdf.Matrix],
                                checkpoint: Callable[[], None]) -> None:
    """Keep local bookmarks and links pointed at the same content after moving page coordinates."""
    if not matrices:
        return
    pdf = mupdf.pdf_document_from_fz_document(document.this)
    catalog = mupdf.pdf_dict_gets(mupdf.pdf_trailer(pdf), "Root")
    visited: set[int] = set()

    def destination(obj: mupdf.PdfObj) -> None:
        if mupdf.pdf_is_dict(obj):
            obj = mupdf.pdf_dict_gets(obj, "D")
        size = mupdf.pdf_array_len(obj)
        if size < 2:
            return
        matrix = matrices.get(mupdf.pdf_to_num(mupdf.pdf_array_get(obj, 0)))
        if matrix is None:
            return
        address = int(mupdf.pdf_resolve_indirect(obj).m_internal)
        if address in visited:
            return
        visited.add(address)
        mode = mupdf.pdf_to_name(mupdf.pdf_array_get(obj, 1))
        if mode == "FitR" and size >= 6:
            rect = pymupdf.Rect(*(mupdf.pdf_to_real(mupdf.pdf_array_get(obj, i)) for i in range(2, 6))) * matrix
            for index, coordinate in enumerate((rect.x0, rect.y0, rect.x1, rect.y1), 2):
                mupdf.pdf_array_put_real(obj, index, coordinate)
        elif mode == "XYZ" and size >= 4:
            x, y = (mupdf.pdf_array_get(obj, index) for index in (2, 3))
            for index, value, scale, shift in (
                (2, y if matrix.c else x, matrix.c or matrix.a, matrix.e),
                (3, x if matrix.b else y, matrix.b or matrix.d, matrix.f),
            ):
                if mupdf.pdf_is_number(value):
                    mupdf.pdf_array_put_real(obj, index, mupdf.pdf_to_real(value) * scale + shift)
                else:
                    mupdf.pdf_array_put(obj, index, value)
        elif mode in ("FitH", "FitBH", "FitV", "FitBV") and size >= 3:
            horizontal = mode.endswith("H")
            if matrix.b:
                mode = mode[:-1] + ("V" if horizontal else "H")
                mupdf.pdf_array_put(obj, 1, mupdf.pdf_new_name(mode))
            value = mupdf.pdf_array_get(obj, 2)
            if horizontal:
                scale, shift = (matrix.c, matrix.e) if matrix.b else (matrix.d, matrix.f)
            else:
                scale, shift = (matrix.b, matrix.f) if matrix.b else (matrix.a, matrix.e)
            if mupdf.pdf_is_number(value):
                mupdf.pdf_array_put_real(obj, 2, mupdf.pdf_to_real(value) * scale + shift)

    def action(obj: mupdf.PdfObj) -> None:
        if mupdf.pdf_to_name(mupdf.pdf_dict_gets(obj, "S")) == "GoTo":
            destination(obj)

    open_action = mupdf.pdf_dict_gets(catalog, "OpenAction")
    if mupdf.pdf_is_array(open_action):
        destination(open_action)
    else:
        action(open_action)
    for xref in document.get_outline_xrefs():
        obj = mupdf.pdf_load_object(pdf, xref)
        destination(mupdf.pdf_dict_gets(obj, "Dest"))
        action(mupdf.pdf_dict_gets(obj, "A"))
    for page in document:
        checkpoint()
        for xref, kind, _ in page.annot_xrefs():
            if kind == pymupdf.PDF_ANNOT_LINK:
                obj = mupdf.pdf_load_object(pdf, xref)
                destination(mupdf.pdf_dict_gets(obj, "Dest"))
                action(mupdf.pdf_dict_gets(obj, "A"))
    legacy = mupdf.pdf_dict_gets(catalog, "Dests")
    for index in range(mupdf.pdf_dict_len(legacy)):
        destination(mupdf.pdf_dict_get_val(legacy, index))
    pending = [mupdf.pdf_dict_gets(mupdf.pdf_dict_gets(catalog, "Names"), "Dests")]
    seen: set[int] = set()
    while pending:
        checkpoint()
        node = pending.pop()
        if not mupdf.pdf_is_dict(node):
            continue
        address = int(mupdf.pdf_resolve_indirect(node).m_internal)
        if address in seen:
            continue
        seen.add(address)
        names = mupdf.pdf_dict_gets(node, "Names")
        for index in range(1, mupdf.pdf_array_len(names), 2):
            destination(mupdf.pdf_array_get(names, index))
        kids = mupdf.pdf_dict_gets(node, "Kids")
        pending.extend(mupdf.pdf_array_get(kids, index) for index in range(mupdf.pdf_array_len(kids)))


def apply_page(page: pymupdf.Page, matrix: pymupdf.Matrix, settings: Settings) -> bool:
    """Transform only this page. Return whether the scan pixels were rebuilt."""
    if matrix == pymupdf.Identity:
        return False
    doc = page.parent
    assert doc is not None
    display = pdf_to_display(page)
    raw = display * matrix * ~display
    rebuilt = settings.deskew_method == "raster" and rebuild_scan(page, matrix)
    content = page.get_contents()
    if content:
        crop = page.rect * ~display
        prefix = (f"q {_operands(raw)} cm {crop.x0:.9f} {crop.y0:.9f} {crop.width:.9f} "
                  f"{crop.height:.9f} re W n\n").encode()
        content = [Pdf.new_object(doc, data=prefix), *content, Pdf.new_object(doc, data=b"\nQ")]
    doc.xref_set_key(page.xref, "Contents", "[" + " ".join(f"{r} 0 R" for r in content) + "]")
    _move_annotations(page, raw)
    return rebuilt
