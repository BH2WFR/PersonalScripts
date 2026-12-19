"""Rotate a scan in its native pixel grid without flattening the other PDF layers."""

from io import BytesIO
import re
import zlib

import cv2
import numpy as np
from PIL import Image, features
import pymupdf
from pypdf.errors import PdfReadError
from pypdf.generic import FloatObject, IndirectObject, NameObject

from utils import Pdf
from ..common.content_stream import parse_content, resource_entries, serialize
from ..common.image_stream import BitonalCodec, ImageStream, encode_bitonal


_MAX_PIXELS = 32_000_000
_WARP_LIMIT = 32767  # OpenCV's affine sampler uses signed 16-bit coordinates.
_FAX = {"/CCITTFaxDecode": BitonalCodec.GROUP4,
        "[/FlateDecode/CCITTFaxDecode]": BitonalCodec.GROUP4_FLATE}


def _rotate(pixels: np.ndarray, placement: pymupdf.Matrix, correction: pymupdf.Matrix) -> np.ndarray:
    """Conjugate the displayed-page correction about sample centers, including /Rotate."""
    height, width = pixels.shape[:2]
    grid = pymupdf.Matrix(1 / width, 1 / height) * placement
    center = pymupdf.Matrix(1, 0, 0, 1, .5, .5)
    m = center * grid * correction * ~grid * ~center
    return cv2.warpAffine(pixels, np.array([[m.a, m.c, m.e], [m.b, m.d, m.f]]),
                          (width, height), flags=cv2.INTER_LINEAR, borderValue=(255, 255, 255))


def _encode(doc: pymupdf.Document, ref: int, placement: pymupdf.Matrix,
            correction: pymupdf.Matrix) -> ImageStream | None:
    """Accept only color spaces, sample depths and filter chains we can reproduce."""
    if any(doc.xref_get_key(ref, key)[0] != "null" for key in
           ("Decode", "Mask", "SMask", "ImageMask", "Alternates", "F")):
        return None
    kind, space = doc.xref_get_key(ref, "ColorSpace")
    if kind == "xref":
        space = doc.xref_object(int(space.split()[0]))
    if match := re.fullmatch(r"\[\s*/ICCBased\s+(\d+)\s+\d+\s+R\s*\]", space):
        # Samples remain in the source ICC profile. Only inspect its channel count.
        channels = doc.xref_get_key(int(match[1]), "N")[1]
        space = {"1": "/DeviceGray", "3": "/DeviceRGB"}.get(channels, "")
    bits = doc.xref_get_key(ref, "BitsPerComponent")[1]
    filters = doc.xref_get_key(ref, "Filter")[1]
    params = doc.xref_get_key(ref, "DecodeParms")[1]
    if (space, bits) not in (("/DeviceGray", "1"), ("/DeviceGray", "8"), ("/DeviceRGB", "8")):
        return None
    fax = _FAX.get(filters)
    if fax:
        if (bits != "1" or not features.check("libtiff") or not re.search(r"/K\s*-1\b", params)
                or set(re.findall(r"/(\w+)", params)) - {"K", "Columns", "Rows"}):
            return None
    elif filters not in ("null", "/FlateDecode", "/DCTDecode") or params not in ("null", "<<>>"):
        return None
    if filters == "/DCTDecode":
        # Retain the actual JPEG quantization tables and chroma subsampling.
        raw = doc.xref_stream_raw(ref)
        if not raw:
            return None
        with Image.open(BytesIO(raw)) as source, BytesIO() as output:
            if (source.format != "JPEG" or bits != "8" or source.width * source.height > _MAX_PIXELS
                    or max(source.size) >= _WARP_LIMIT
                    or source.mode != ("L" if space == "/DeviceGray" else "RGB")):
                return None
            rotated = _rotate(np.asarray(source), placement, correction)
            with Image.fromarray(rotated) as image:
                source.paste(image)
            source.save(output, format="JPEG", quality="keep", optimize=True,
                        progressive=bool(source.info.get("progressive")))
            return ImageStream(output.getvalue(), filters)

    pix = pymupdf.Pixmap(doc, ref)
    if pix.n != (1 if space == "/DeviceGray" else 3):
        return None
    pixels = np.frombuffer(pix.samples_mv, np.uint8).reshape(pix.height, pix.width, pix.n)
    rotated = _rotate(pixels, placement, correction)
    if bits == "1":
        with Image.fromarray(rotated).convert("1", dither=Image.Dither.NONE) as binary:
            if filters == "null":
                return ImageStream(binary.tobytes(), filters)
            return encode_bitonal(binary, codec=fax or BitonalCodec.FLATE)
    return ImageStream(zlib.compress(rotated, 9) if filters == "/FlateDecode" else rotated.tobytes(), filters)


def _replace_ref(doc: pymupdf.Document, resources: str, old: int, new: int) -> int:
    """Copy a resource dictionary before rebinding a possibly shared image or Form."""
    private = Pdf.new_object(doc, resources)
    objects = resource_entries(doc, private, "XObject")
    for name, ref in objects.items():
        if isinstance(ref, IndirectObject) and ref.idnum == old:
            objects[name] = IndirectObject(new, 0, ref.pdf)
            doc.xref_set_key(private, "XObject", serialize(objects))
            return private
    raise ValueError("Missing scan resource.")


def rebuild_scan(page: pymupdf.Page, correction: pymupdf.Matrix) -> bool:
    """Rotate the full-page background once, retaining all other image streams.

    Handle a direct scan or a layered scan inside a Form as produced by PDF
    Binarizer. Return False before editing if object rotation is safer.
    """
    doc = page.parent
    assert doc is not None
    images = page.get_image_info()
    if not images:
        return False
    main = images[0]
    width, height = main["width"], main["height"]
    if width * height > _MAX_PIXELS or max(width, height) >= _WARP_LIMIT or main["has-mask"]:
        return False
    box = pymupdf.Rect(main["bbox"]) * page.rotation_matrix
    if max(abs(box[i] - page.rect[i]) for i in range(4)) > 1:
        return False
    placement = pymupdf.Matrix(*main["transform"]) * page.rotation_matrix
    if abs(placement.a * placement.d - placement.b * placement.c) < .99 * page.rect.get_area():
        return False
    # Match an unambiguous occurrence without decoding every image to hash it.
    if any((im["width"], im["height"]) == (width, height) for im in images[1:]):
        return False
    matches = [im for im in page.get_images(full=True) if im[2:4] == (width, height)]
    if len(matches) != 1:
        return False
    ref, _, _, _, _, _, _, name, _, form = matches[0]
    if form and (not any(item[0] == form and item[2] == 0 for item in page.get_xobjects())
                 or doc.xref_get_key(form, "Resources")[0] == "null"):
        return False
    data = doc.xref_stream(form) if form else page.read_contents()
    if not data:
        return False
    try:
        stream = parse_content(data)
        operations = stream.operations
    except (PdfReadError, ValueError):
        return False
    calls = [i for i, (args, op) in enumerate(operations) if op == b"Do" and args[0] == "/" + name]
    if len(calls) != 1 or any(op == b"INLINE IMAGE" for _, op in operations):
        return False
    try:
        encoded = _encode(doc, ref, placement, correction)
    except (ValueError, OSError):
        # Some JPEG tables or TIFF strip arrangements cannot be reproduced.
        return False
    if encoded is None:
        return False

    # The outer page matrix rotates text, annotation geometry and protected
    # crops. Cancel it only at this Do, whose pixels already include the turn.
    unit = pymupdf.Matrix(1, 0, 0, -1, 0, 1) * placement
    inverse = unit * ~correction * ~unit
    index = calls[0]
    operations[index:index + 1] = [([], b"q"), ([FloatObject(n) for n in inverse], b"cm"),
                                   operations[index], ([], b"Q")]
    stream.operations = operations
    image = Pdf.new_object(doc, doc.xref_object(ref))
    encoded.write(doc, image)
    resources = Pdf.page_resources(page)
    if form:
        child = _replace_ref(doc, Pdf.read_dictionary(doc, form, "Resources"), ref, image)
        clone = Pdf.new_object(doc, doc.xref_object(form), stream.get_data())
        doc.xref_set_key(clone, "Resources", f"{child} 0 R")
        private = _replace_ref(doc, resources, form, clone)
    else:
        private = _replace_ref(doc, resources, ref, image)
        page.set_contents(Pdf.new_object(doc, data=stream.get_data()))
    doc.xref_set_key(page.xref, "Resources", f"{private} 0 R")
    return True
