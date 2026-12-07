"""Apply one displayed-page transform to PDF content, searchable text and annotations."""

from io import BytesIO
import math
import re

import cv2
import numpy as np
from PIL import Image
import pymupdf
from pymupdf import mupdf
from pypdf.generic import DictionaryObject, IndirectObject, NameObject
from utils import Pdf
from ..binarize.objects import _entries, _graft, _parse, _resources, _serialize
from ..split_pages.engine import _array, _clipped_appearance, _numbers
from .engine import pdf_to_display
from .model import Settings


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

    def text_filter(self, ctx: object, unicode_buffer: object, length: int,
                    text_matrix: object, ctm: object, bbox: object,
                    mode: int, fill_alpha: float, stroke_alpha: float) -> int:
        # Modes 4–7 contribute glyph outlines to the clipping path.
        return int(mode == 3 or mode == 0 and fill_alpha == 0 or mode == 1 and stroke_alpha == 0
                   or mode == 2 and fill_alpha == stroke_alpha == 0)


def clear_hidden_text(page: pymupdf.Page) -> None:
    """Remove invisible glyphs, preserving advances of visible text sharing the same text object."""
    if not has_hidden_text(page):
        return
    native = pymupdf._as_pdf_page(page.this)
    options = pymupdf._make_PdfFilterOptions(instance_forms=1, sanitize=1, sopts=_HiddenTextFilter())
    mupdf.pdf_filter_page_contents(native.doc(), native, options)


def _without_images(doc: pymupdf.Document, resources: str, data: bytes, *,
                  ancestors: tuple[int, ...] = ()) -> tuple[int, bytes]:
    """Privately rewrite page/Form resources, including nested/shared PDF24 overlays."""
    resource = Pdf.new_object(doc, resources)
    objects = _entries(doc, resource, "XObject")
    kept = DictionaryObject()
    stream = _parse(data)
    operations = []
    for args, op in stream.operations:
        if op == b"INLINE IMAGE":
            continue
        if op == b"Do":
            name = args[0]
            ref = objects.raw_get(name)
            if not isinstance(ref, IndirectObject):
                raise ValueError("Invalid PDF XObject reference.")
            subtype = doc.xref_get_key(ref.idnum, "Subtype")[1]
            if subtype == "/Image":
                continue
            if name not in kept:
                kept[name] = ref
                if subtype == "/Form":
                    if ref.idnum in ancestors or len(ancestors) > 64:
                        raise ValueError("Invalid recursive PDF Form.")
                    own = (resources if doc.xref_get_key(ref.idnum, "Resources")[0] == "null"
                           else Pdf.read_dictionary(doc, ref.idnum, "Resources"))
                    child, body = _without_images(doc, own, doc.xref_stream(ref.idnum),
                                                  ancestors=(*ancestors, ref.idnum))
                    clone = Pdf.new_object(doc, doc.xref_object(ref.idnum), body)
                    doc.xref_set_key(clone, "Resources", f"{child} 0 R")
                    kept[name] = IndirectObject(clone, 0, ref.pdf)
        operations.append((args, op))
    stream.operations = operations
    doc.xref_set_key(resource, "XObject", _serialize(kept))
    return resource, stream.get_data()


def _scan_image(page: pymupdf.Page, transform: pymupdf.Matrix, binary: bool) -> int:
    """Render a fixed canvas at 2×, rotate, area-downsample and optionally binarize."""
    doc = page.parent
    assert doc is not None
    width, height = page.rect.width, page.rect.height
    images = page.get_image_info()
    main = max(images, key=lambda i: pymupdf.Rect(i["bbox"]).get_area(), default=None)
    dpi = 200.
    if main and pymupdf.Rect(main["bbox"]).get_area() > .5 * width * height:
        dpi = 72 * math.sqrt(main["width"] * main["height"] / pymupdf.Rect(main["bbox"]).get_area())
    pix = Pdf.render_page(page, dpi=2*dpi, max_pixels=32_000_000, annotations=False)
    pixels = np.frombuffer(pix.samples_mv, np.uint8).reshape(pix.height, pix.width, 3)
    pixels_to_page = pymupdf.Matrix(width/pix.width, height/pix.height)
    center = pymupdf.Matrix(1, 0, 0, 1, .5, .5)
    m = center * pixels_to_page * transform * ~pixels_to_page * ~center
    rotated = cv2.warpAffine(pixels, np.array([[m.a, m.c, m.e], [m.b, m.d, m.f]]),
                             (pix.width, pix.height), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))
    small = cv2.resize(rotated, (max(1, round(pix.width/2)), max(1, round(pix.height/2))),
                       interpolation=cv2.INTER_AREA)
    if binary:
        _, bw = cv2.threshold(cv2.cvtColor(small, cv2.COLOR_RGB2GRAY), 0, 255,
                              cv2.THRESH_BINARY | cv2.THRESH_OTSU)
        with BytesIO() as buffer, Image.fromarray(bw).convert("1", dither=Image.Dither.NONE) as image:
            image.save(buffer, format="PDF")
            with pymupdf.open(stream=buffer.getvalue(), filetype="pdf") as encoded:
                return _graft(doc, encoded, encoded[0].get_images()[0][0])
    gray = np.array_equal(small[:, :, 0], small[:, :, 1]) and np.array_equal(small[:, :, 0], small[:, :, 2])
    return Pdf.new_object(doc, f"<< /Type /XObject /Subtype /Image /Width {small.shape[1]} "
                          f"/Height {small.shape[0]} /BitsPerComponent 8 "
                          f"/ColorSpace /{'DeviceGray' if gray else 'DeviceRGB'} >>",
                          (small[:, :, 0] if gray else small).tobytes())


def _move_annotations(page: pymupdf.Page, matrix: pymupdf.Matrix) -> None:
    doc = page.parent
    assert doc is not None
    for ref, _, _ in page.annot_xrefs():
        def array_value(key: str) -> str:
            kind, value = doc.xref_get_key(ref, key)
            return doc.xref_object(int(value.split()[0])) if kind == "xref" else value

        coords = _numbers(array_value("Rect"))
        if len(coords) != 4:
            continue
        old = pymupdf.Rect(coords).normalize()
        new = old * matrix
        if not old.is_empty and doc.xref_get_key(ref, "AP")[0] != "null":
            ap = Pdf.new_object(doc, Pdf.read_dictionary(doc, ref, "AP"))
            for state in ("N", "R", "D"):
                kind, value = doc.xref_get_key(ap, state)
                if kind == "xref":
                    target = int(value.split()[0])
                    if doc.xref_is_stream(target):
                        wrapped = _clipped_appearance(doc, target, old, new, matrix)
                        doc.xref_set_key(ap, state, f"{wrapped} 0 R")
                        continue
                    kind, value = "dict", doc.xref_object(target)
                if kind == "dict":
                    wrapped_states = re.sub(r"(/[^\s<>\[\]()/]+)\s+(\d+)\s+\d+\s+R",
                        lambda m: f"{m[1]} {_clipped_appearance(doc, int(m[2]), old, new, matrix)} 0 R", value)
                    doc.xref_set_key(ap, state, wrapped_states)
            doc.xref_set_key(ref, "AP", f"{ap} 0 R")
        doc.xref_set_key(ref, "Rect", _array(new))
        for key in ("QuadPoints", "Vertices", "InkList", "L", "CL"):
            value = array_value(key)
            if value.startswith("["):
                def move(match: re.Match[str]) -> str:
                    numbers = _numbers(match[0])
                    return "[" + " ".join(_operands(pymupdf.Point(x, y) * matrix)
                                          for x, y in zip(numbers[::2], numbers[1::2])) + "]"
                doc.xref_set_key(ref, key, re.sub(r"\[[^\[\]]*\]", move, value))


def apply_page(page: pymupdf.Page, matrix: pymupdf.Matrix, settings: Settings) -> None:
    """Replace only this page's content references. Keep source page boxes and object identity."""
    if matrix == pymupdf.Identity:
        return
    doc = page.parent
    assert doc is not None
    display = pdf_to_display(page)
    raw = display * matrix * ~display
    image = _scan_image(page, matrix, settings.deskew_binary) if settings.deskew_method == "raster" else 0
    content = page.get_contents()
    if image:
        resource, body = _without_images(doc, _resources(doc, page), page.read_contents())
        content = [Pdf.new_object(doc, data=body)]
    else:
        resource = 0
    if content:
        crop = page.rect * ~display
        prefix = (f"q {_operands(raw)} cm {crop.x0:.9f} {crop.y0:.9f} {crop.width:.9f} "
                  f"{crop.height:.9f} re W n\n").encode()
        content = [Pdf.new_object(doc, data=prefix), *content, Pdf.new_object(doc, data=b"\nQ")]
    if image:
        # Put the opaque rebuilt page over the original text operators to preserve exact Unicode,
        # text metrics and order even with visible native fonts and complicated nested Forms.
        objects = _entries(doc, resource, "XObject")
        name = "DeskewScan"
        while NameObject("/" + name) in objects:
            name += "_"
        if doc.xref_get_key(resource, "XObject")[0] == "null":
            doc.xref_set_key(resource, "XObject", "<<>>")
        doc.xref_set_key(resource, "XObject/" + name, f"{image} 0 R")
        placement = pymupdf.Matrix(page.rect.width, 0, 0, -page.rect.height, 0, page.rect.height) * ~display
        content.append(Pdf.new_object(doc, data=f"q {_operands(placement)} cm /{name} Do Q".encode()))
    if resource:
        doc.xref_set_key(page.xref, "Resources", f"{resource} 0 R")
    doc.xref_set_key(page.xref, "Contents", "[" + " ".join(f"{r} 0 R" for r in content) + "]")
    _move_annotations(page, raw)
