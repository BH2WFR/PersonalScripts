"""Optimize images, embedded font programs and XML without rebuilding page content."""

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
import hashlib
import math
import zlib

from PIL import Image
import pymupdf
from pymupdf import mupdf

from ..common.image_stream import ImageStream, encode_bitonal, jpeg_bytes
from ..common.pdf_images import placement_dpi
from ..common.task_control import TaskControl


# Unrecognised keys may attach identity or rendering semantics to a particular object.
IMAGE_KEYS = frozenset("Type Subtype Name Width Height BitsPerComponent ColorSpace Filter DecodeParms "
                       "Length Interpolate Intent Decode ImageMask Mask SMask Metadata".split())
STORAGE_KEYS = frozenset(("Length", "Filter", "DecodeParms"))
FONT_FILES = ("FontFile", "FontFile2", "FontFile3")
# Require a meaningful size advantage before introducing JPEG artifacts.
JPEG_SIZE_FRACTION = 0.8
_BITONAL_FILTERS = {"null", "/FlateDecode", "[/FlateDecode]", "/CCITTFaxDecode",
                    "[/CCITTFaxDecode]", "[/FlateDecode/CCITTFaxDecode]"}
type PixelKey = tuple[bytes, int, int]
type ResourceSlot = tuple[mupdf.PdfObj, mupdf.PdfObj]
type StreamProperties = tuple[tuple[str, tuple[str, str]], ...]
type StreamSignature = tuple[str, bytes, StreamProperties]


@dataclass
class Result:
    rewritten: int = 0
    merged: int = 0


def _placements(document: pymupdf.Document, control: TaskControl, *,
                hashes: bool) -> Iterator[tuple[PixelKey, tuple[float, float]]]:
    for index in range(len(document)):
        control.checkpoint()
        page = document[index]
        control.progress({"kind": "progress", "stage": "Reading image placements…",
                          "done": index + 1, "total": len(document)})
        for info in page.get_image_info(hashes=hashes):
            width, height = info["width"], info["height"]
            dpi = placement_dpi(width, height, info["transform"])
            if dpi is not None:
                yield (info.get("digest", b""), width, height), dpi


def max_dpi(document: pymupdf.Document, control: TaskControl) -> float | None:
    """Measure actual page placements, including inline and repeated images."""
    return max((max(dpi) for _, dpi in _placements(document, control, hashes=False)), default=None)


def _resource_slots(document: pymupdf.Document, control: TaskControl) -> dict[int, list[ResourceSlot]]:
    """Index literal resource keys, including inherited dictionaries and nested Forms."""
    native = mupdf.pdf_document_from_fz_document(document.this)
    result: dict[int, list[ResourceSlot]] = defaultdict(list)
    forms: set[int] = set()
    visited: set[int] = set()
    for page_index in range(len(document)):
        page = mupdf.pdf_lookup_page_obj(native, page_index)
        pending = [mupdf.pdf_dict_gets_inheritable(page, "Resources")]
        while pending:
            control.checkpoint()
            resources = pending.pop()
            objects = mupdf.pdf_dict_gets(resources, "XObject")
            reference = mupdf.pdf_to_num(objects) or mupdf.pdf_to_num(resources)
            # Indirect resource dictionaries and XObject dictionaries may be shared.
            if reference and reference in visited:
                continue
            if reference:
                visited.add(reference)
            for index in range(mupdf.pdf_dict_len(objects)):
                key = mupdf.pdf_dict_get_key(objects, index)
                obj = mupdf.pdf_dict_get_val(objects, index)
                xref = mupdf.pdf_to_num(obj)
                subtype = mupdf.pdf_to_name(mupdf.pdf_dict_gets(obj, "Subtype"))
                if xref and subtype == "Image":
                    result[xref].append((objects, key))
                elif xref and subtype == "Form" and xref not in forms:
                    forms.add(xref)
                    pending.append(mupdf.pdf_dict_gets(obj, "Resources"))
    return result


def _mode(document: pymupdf.Document, xref: int, keys: set[str], codec: str) -> str | None:
    """Return the native Pillow sample mode only for safely rewritable images."""
    if keys - IMAGE_KEYS or keys.intersection(("Mask", "SMask", "ImageMask", "Decode")):
        return None
    bits = document.xref_get_key(xref, "BitsPerComponent")[1]
    if bits == "1" and codec in _BITONAL_FILTERS and document.xref_get_key(xref, "ColorSpace")[1] == "/DeviceGray":
        return "1"
    if bits != "8" or codec not in ("null", "/FlateDecode", "/DCTDecode"):
        return None
    native = mupdf.pdf_document_from_fz_document(document.this)
    space = mupdf.pdf_dict_gets(mupdf.pdf_load_object(native, xref), "ColorSpace")
    if mupdf.pdf_is_array(space) and mupdf.pdf_to_name(mupdf.pdf_array_get(space, 0)) == "ICCBased":
        channels = mupdf.pdf_to_int(mupdf.pdf_dict_gets(mupdf.pdf_array_get(space, 1), "N"))
        return {1: "L", 3: "RGB"}.get(channels)
    return {"DeviceRGB": "RGB", "DeviceGray": "L"}.get(mupdf.pdf_to_name(space))


def _rewrite_bitonal(document: pymupdf.Document, xref: int, obj: mupdf.PdfObj, codec: str) -> bool:
    """Compare lossless encodings at native resolution, including row padding."""
    width = mupdf.pdf_to_int(mupdf.pdf_dict_gets(obj, "Width"))
    height = mupdf.pdf_to_int(mupdf.pdf_dict_gets(obj, "Height"))
    packed = document.xref_stream(xref)
    if not packed or min(width, height) <= 0 or len(packed) != ((width + 7) // 8) * height:
        return False
    with Image.frombytes("1", (width, height), packed) as image:
        best = encode_bitonal(image)
    old_size = mupdf.pdf_to_int64(mupdf.pdf_dict_gets(obj, "Length"))
    if best.size >= old_size + ImageStream.filter_size(codec, document.xref_get_key(xref, "DecodeParms")[1]):
        return False
    best.write(document, xref)
    return True


def _rewrite(document: pymupdf.Document, xref: int, pix: pymupdf.Pixmap, mode: str,
             dpi: float, target: int, quality: int, jpeg: bool, old_size: int, allow_lossy: bool,
             *, grayscale: bool) -> bool:
    scale = min(1.0, target / dpi)
    size = (max(1, round(pix.width * scale)), max(1, round(pix.height * scale)))
    image = Image.frombytes(mode, (pix.width, pix.height), pix.samples_mv)
    # Count colors before resampling: Lanczos introduces new shades around edges.
    try_jpeg = (not jpeg and allow_lossy and
                image.getcolors(maxcolors=256 if mode == "RGB" else 16) is None)
    resized = size != image.size
    convert_gray = grayscale and mode == "RGB"
    if not (resized or jpeg or try_jpeg or convert_gray):
        return False
    if convert_gray:
        image = image.convert("L")
    if resized:
        image = image.resize(size, Image.Resampling.LANCZOS)
    if jpeg:
        encoded = jpeg_bytes(image, quality)
    else:
        encoded = zlib.compress(image.tobytes())
        if try_jpeg:
            candidate = jpeg_bytes(image, quality)
            if len(candidate) <= JPEG_SIZE_FRACTION * min(len(encoded), old_size):
                encoded = candidate
                jpeg = True
    if len(encoded) >= old_size:
        return False
    ImageStream(encoded, "/DCTDecode" if jpeg else "/FlateDecode").write(document, xref)
    if convert_gray:
        document.xref_set_key(xref, "ColorSpace", "/DeviceGray")
    document.xref_set_key(xref, "Width", str(size[0]))
    document.xref_set_key(xref, "Height", str(size[1]))
    return True


def _properties(document: pymupdf.Document, xref: int, keys: set[str]) -> StreamProperties:
    """Compare typed dictionary entries independently of their order in the PDF."""
    return tuple((key, document.xref_get_key(xref, key)) for key in sorted(keys))


def _share_font_files(document: pymupdf.Document, descriptor: mupdf.PdfObj,
                      programs: dict[tuple[str, int], mupdf.PdfObj],
                      representatives: dict[StreamSignature, mupdf.PdfObj]) -> None:
    """Share only the embedded program, leaving each font's metrics and mappings intact."""
    for field in FONT_FILES:
        program = mupdf.pdf_dict_gets(descriptor, field)
        xref = mupdf.pdf_to_num(program)
        if not xref:
            continue
        # Multiple descriptors may already share a stream. Read it at most once.
        original = programs.get((field, xref))
        if original is None:
            if not mupdf.pdf_is_stream(program) or not mupdf.pdf_is_null(mupdf.pdf_dict_gets(program, "F")):
                continue
            data = document.xref_stream_raw(xref)
            if not data:
                continue
            properties = _properties(document, xref, set(document.xref_get_keys(xref)))
            signature = (field, hashlib.sha256(data).digest(), properties)
            original = representatives.setdefault(signature, program)
            programs[field, xref] = original
        if mupdf.pdf_to_num(original) != xref:
            mupdf.pdf_dict_puts(descriptor, field, original)


def compress_object_metadata(document: pymupdf.Document, control: TaskControl) -> None:
    """Share matching font streams and deflate object-level XML in one pass."""
    catalog_metadata = document.xref_get_key(document.pdf_catalog(), "Metadata")
    catalog_xref = int(catalog_metadata[1].split()[0]) if catalog_metadata[0] == "xref" else None
    native = mupdf.pdf_document_from_fz_document(document.this)
    programs: dict[tuple[str, int], mupdf.PdfObj] = {}
    representatives: dict[StreamSignature, mupdf.PdfObj] = {}
    for xref in range(1, document.xref_length()):
        control.checkpoint()
        obj = mupdf.pdf_load_object(native, xref)
        kind = mupdf.pdf_to_name(mupdf.pdf_dict_gets(obj, "Type"))
        if kind == "FontDescriptor":
            _share_font_files(document, obj, programs, representatives)
        elif kind == "Font":
            descriptor = mupdf.pdf_dict_gets(obj, "FontDescriptor")
            if not mupdf.pdf_is_indirect(descriptor) and mupdf.pdf_is_dict(descriptor):
                _share_font_files(document, descriptor, programs, representatives)
        if (kind != "Metadata" or xref == catalog_xref or not document.xref_is_stream(xref)
                or document.xref_get_key(xref, "Subtype")[1] != "/XML"
                or document.xref_get_key(xref, "Filter")[0] != "null"
                or document.xref_get_key(xref, "F")[0] != "null"):
            continue
        packet = document.xref_stream_raw(xref)
        if packet:
            encoded = zlib.compress(packet, level=9)
            if len(encoded) + len("/Filter/FlateDecode") < len(packet):
                document.update_stream(xref, encoded, compress=False)
                document.xref_set_key(xref, "DecodeParms", "null")
                document.xref_set_key(xref, "Filter", "/FlateDecode")


def optimize(document: pymupdf.Document, control: TaskControl, target: int,
             quality: int, deduplicate: bool, *, jpeg_for_lossless: bool = True,
             grayscale: bool = False) -> Result:
    """Compress one-bit scans and 8-bit images, optionally sharing equivalent resources.

    The lowest effective DPI across all placements of the same pixels protects
    large placements. Hashes group candidates within this document only. A second
    key preserves PDF semantics such as color profile, masks and interpolation.
    Grayscale conversion applies only to eligible RGB images that shrink.
    """
    minimum: dict[PixelKey, float] = {}
    for key, axes in _placements(document, control, hashes=True):
        minimum[key] = min(minimum.get(key, math.inf), *axes)

    slots = _resource_slots(document, control)
    native = mupdf.pdf_document_from_fz_document(document.this)
    # A gray image can also be a soft mask for another image. Keep its samples
    # intact even when the very same object is separately painted on a page.
    masks: set[int] = set()
    for xref in slots:
        for name in ("Mask", "SMask"):
            kind, value = document.xref_get_key(xref, name)
            if kind == "xref":
                masks.add(int(value.split()[0]))
    allow_lossy = jpeg_for_lossless and quality < 100
    representatives: dict[StreamSignature, int] = {}
    result = Result()
    for index, (xref, references) in enumerate(slots.items(), 1):
        control.checkpoint()
        control.progress({"kind": "progress", "stage": "Compressing images…", "done": index, "total": len(slots)})
        keys = set(document.xref_get_keys(xref))
        if xref in masks or keys - IMAGE_KEYS:
            continue
        codec = document.xref_get_key(xref, "Filter")[1]
        mode = _mode(document, xref, keys, codec)
        pix = pymupdf.Pixmap(document, xref) if mode in ("L", "RGB") else None
        if pix is not None and (pix.alpha or pix.n != (3 if mode == "RGB" else 1)):
            pix = None
        if deduplicate:
            # A pixel hash permits different encodings of identical samples; for
            # other image types require identical encoded data and filter settings.
            ignored = STORAGE_KEYS if pix is not None else {"Length"}
            properties = _properties(document, xref, keys - ignored)
            samples = pix.samples_mv if pix is not None else document.xref_stream_raw(xref)
            if samples is None:
                continue
            group = "encoded" if pix is None else "pixels"
            if pix is not None and not allow_lossy and codec == "/DCTDecode":
                # A shared JPEG would also apply its quality loss to the lossless copy.
                group = "jpeg"
            signature = (group, hashlib.sha256(samples).digest(), properties)
            del samples
            original = representatives.setdefault(signature, xref)
            if original != xref:
                ref = mupdf.pdf_new_indirect(native, original, 0)
                for table, name in references:
                    mupdf.pdf_dict_put(table, name, ref)
                result.merged += 1
                continue
        if mode == "1":
            if _rewrite_bitonal(document, xref, mupdf.pdf_load_object(native, xref), codec):
                result.rewritten += 1
        elif pix is not None and mode is not None:
            effective = minimum.get((pix.digest, pix.width, pix.height))
            if effective is not None:
                obj = mupdf.pdf_load_object(native, xref)
                old_size = mupdf.pdf_to_int64(mupdf.pdf_dict_gets(obj, "Length"))
                if _rewrite(document, xref, pix, mode, effective, target, quality, codec == "/DCTDecode",
                            old_size, allow_lossy, grayscale=grayscale):
                    result.rewritten += 1
    return result
