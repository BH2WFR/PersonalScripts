"""Optimize PDF image samples, embedded font programs and non-image streams."""

from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
import hashlib
import math
import zlib

from PIL import Image
import pymupdf
from pymupdf import mupdf
from pypdf.errors import PdfReadError

from ..common.image_stream import ImageStream, jpeg_bytes
from ..common.pdf_images import placement_dpi
from ..common.task_control import TaskControl
from .encoding import resized_stream
from .inline import collect_inline, write_inline
from .samples import DepthOptions, KeepImage, Layout, Size


# Unrecognised keys may attach identity or rendering semantics to a particular object.
IMAGE_KEYS = frozenset("Type Subtype Name Width Height BitsPerComponent ColorSpace Filter DecodeParms "
                       "Length Interpolate Intent Decode ImageMask Mask SMask SMaskInData Matte Metadata".split())
STORAGE_KEYS = frozenset(("Length", "Filter", "DecodeParms"))
FONT_FILES = ("FontFile", "FontFile2", "FontFile3")
# Require a meaningful size advantage before introducing JPEG artifacts.
JPEG_SIZE_FRACTION = 0.8
type PixelKey = tuple[bytes, int, int]
type ResourceSlot = tuple[mupdf.PdfObj, mupdf.PdfObj]
type StreamProperties = tuple[tuple[str, tuple[str, str]], ...]
type StreamSignature = tuple[str, bytes, StreamProperties]


@dataclass
class Result:
    rewritten: int = 0
    merged: int = 0
    skipped: Counter[str] = field(default_factory=Counter)

    @property
    def details(self) -> str:
        """Summarize skipped candidates without an entry per page."""
        return "\n".join(f"{reason}: {count}" for reason, count in self.skipped.most_common())


def _placements(document: pymupdf.Document, control: TaskControl, *,
                hashes: bool) -> Iterator[tuple[PixelKey, tuple[float, float]]]:
    for index in range(len(document)):
        control.checkpoint()
        page = document[index]
        control.progress({"kind": "progress", "stage": "Reading image placements…",
                          "done": index + 1, "total": len(document)})
        try:
            images = page.get_image_info(hashes=hashes)
        except (ValueError, RuntimeError, mupdf.FzErrorBase):
            # A malformed sample depth can prevent hashing the entire page.
            images = page.get_image_info(hashes=False)
        for info in images:
            width, height = info["width"], info["height"]
            dpi = placement_dpi(width, height, info["transform"])
            if dpi is not None:
                yield (info.get("digest", b""), width, height), dpi


def max_dpi(document: pymupdf.Document, control: TaskControl) -> float | None:
    """Measure actual page placements, including inline and repeated images."""
    return max((max(dpi) for _, dpi in _placements(document, control, hashes=False)), default=None)


def _resource_slots(document: pymupdf.Document, control: TaskControl) -> tuple[dict[int, list[ResourceSlot]], set[int]]:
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
    return result, forms


def _mode(document: pymupdf.Document, xref: int, keys: set[str], codec: str) -> str | None:
    """Return the native Pillow sample mode only for safely rewritable images."""
    if keys - IMAGE_KEYS or keys.intersection(("Mask", "SMask", "ImageMask", "Decode", "Matte", "SMaskInData")):
        return None
    bits = document.xref_get_key(xref, "BitsPerComponent")[1]
    if document.xref_get_key(xref, "DecodeParms")[1] not in ("null", "<<>>"):
        return None
    if bits != "8" or codec not in ("null", "/FlateDecode", "/DCTDecode"):
        return None
    native = mupdf.pdf_document_from_fz_document(document.this)
    space = mupdf.pdf_dict_gets(mupdf.pdf_load_object(native, xref), "ColorSpace")
    if mupdf.pdf_is_array(space) and mupdf.pdf_to_name(mupdf.pdf_array_get(space, 0)) == "ICCBased":
        channels = mupdf.pdf_to_int(mupdf.pdf_dict_gets(mupdf.pdf_array_get(space, 1), "N"))
        return {1: "L", 3: "RGB"}.get(channels)
    return {"DeviceRGB": "RGB", "DeviceGray": "L"}.get(mupdf.pdf_to_name(space))


def _target_size(size: Size, dpi: float, target: int) -> Size:
    scale = min(1.0, target / dpi)
    return max(1, round(size[0] * scale)), max(1, round(size[1] * scale))


@dataclass(frozen=True, slots=True)
class _Replacement:
    image: ImageStream
    gray: bool
    bits: int | None = None
    masks: tuple[tuple[int, ImageStream], ...] = ()


def _photo(pix: pymupdf.Pixmap, mode: str, size: Size, quality: int, jpeg: bool,
           old_size: int, allow_lossy: bool, *, grayscale: bool) -> _Replacement | None:
    image = Image.frombytes(mode, (pix.width, pix.height), pix.samples_mv)
    # Count colors before resampling: Lanczos introduces new shades around edges.
    try_jpeg = (not jpeg and allow_lossy and
                image.getcolors(maxcolors=256 if mode == "RGB" else 16) is None)
    resized = size != image.size
    convert_gray = grayscale and mode == "RGB"
    if not (resized or jpeg or try_jpeg or convert_gray):
        return None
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
        return None
    codec = "/DCTDecode" if jpeg else "/FlateDecode"
    return _Replacement(ImageStream(encoded, codec), convert_gray)


def _properties(document: pymupdf.Document, xref: int, keys: set[str]) -> StreamProperties:
    """Compare typed dictionary entries independently of their order in the PDF."""
    return tuple((key, document.xref_get_key(xref, key)) for key in sorted(keys))


def _share_font_files(document: pymupdf.Document, descriptor: mupdf.PdfObj,
                      programs: dict[tuple[str, int], mupdf.PdfObj],
                      representatives: dict[StreamSignature, mupdf.PdfObj]) -> bool:
    """Share only the embedded program, leaving each font's metrics and mappings intact."""
    changed = False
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
            changed = True
    return changed


def compress_object_metadata(document: pymupdf.Document, control: TaskControl) -> bool:
    """Share matching fonts and deflate non-image streams, returning whether anything changed."""
    changed = False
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
            changed |= _share_font_files(document, obj, programs, representatives)
        elif kind == "Font":
            descriptor = mupdf.pdf_dict_gets(obj, "FontDescriptor")
            if not mupdf.pdf_is_indirect(descriptor) and mupdf.pdf_is_dict(descriptor):
                changed |= _share_font_files(document, descriptor, programs, representatives)
        if (xref == catalog_xref or kind in ("XRef", "ObjStm") or not document.xref_is_stream(xref)
                or document.xref_get_key(xref, "Subtype")[1] == "/Image"
                or kind == "Metadata" and document.xref_get_key(xref, "Subtype")[1] != "/XML"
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
                changed = True
    return changed


def _candidate(document: pymupdf.Document, xref: int, size: Size, quality: int, bits: int,
               *, dither: bool = False, grayscale: bool = False) -> ImageStream:
    stream = resized_stream(document, xref, size, quality, bits, dither=dither, grayscale=grayscale)
    length = document.xref_get_key(xref, "Length")
    old_size = int(length[1]) if length[0] == "int" else len(document.xref_stream_raw(xref) or b"")
    if len(stream.data) >= old_size or stream.size >= old_size + ImageStream.filter_size(
            document.xref_get_key(xref, "Filter")[1], document.xref_get_key(xref, "DecodeParms")[1]):
        raise KeepImage("No image size reduction")
    return stream


def _install(document: pymupdf.Document, xref: int, stream: ImageStream, size: Size) -> None:
    stream.write(document, xref)
    document.xref_set_key(xref, "Width", str(size[0]))
    document.xref_set_key(xref, "Height", str(size[1]))


def _native(document: pymupdf.Document, xref: int, obj: mupdf.PdfObj, size: Size, quality: int,
            depth: DepthOptions, gray: bool, masks: list[int], protected: set[int], result: Result) -> _Replacement | None:
    """Prepare the base and any matching transparency plane before changing either."""
    codec = document.xref_get_key(xref, "Filter")[1]
    source = (mupdf.pdf_to_int(mupdf.pdf_dict_gets(obj, "Width")),
              mupdf.pdf_to_int(mupdf.pdf_dict_gets(obj, "Height")))
    if "/JPXDecode" in codec:
        bits = original = 0  # The codestream may carry its own precision and color space.
        if depth.gray or depth.color:
            result.skipped["JPEG 2000 depth preserved"] += 1
    else:
        layout = Layout.read(obj)
        original = layout.bits
        bits = (Layout(source, 8, 1, False) if gray else layout).depth(depth)
        if bits < original and "/DCTDecode" in codec:
            bits = original
            result.skipped["JPEG depth preserved"] += 1
    if size == source and bits == original and not gray:
        return None
    if len(masks) > 1 or any(mask in protected for mask in masks):
        raise KeepImage("Shared or multiple masks")
    staged: list[tuple[int, ImageStream]] = []
    for mask in masks:
        mask_keys = set(document.xref_get_keys(mask))
        if mask_keys - IMAGE_KEYS or mask_keys.intersection(("Mask", "SMask")):
            raise KeepImage("Unsupported mask dictionary")
        mask_layout = Layout.read(mupdf.pdf_load_object(mupdf.pdf_document_from_fz_document(document.this), mask))
        if mask_layout.size != source or mask_layout.channels != 1:
            raise KeepImage("Incompatible mask dimensions or depth")
        if size != source:
            staged.append((mask, _candidate(document, mask, size, quality, mask_layout.bits)))
    try:
        image = _candidate(document, xref, size, quality, bits, dither=depth.dither, grayscale=gray)
    except KeepImage:
        if bits == original or size == source:
            raise
        # Dither can cost more bytes than it saves. Still try DPI alone.
        bits = original
        image = _candidate(document, xref, size, quality, bits, grayscale=gray)
        result.skipped["Original sample depth retained"] += 1
    return _Replacement(image, gray, bits if bits != original else None, tuple(staged))


def optimize(document: pymupdf.Document, control: TaskControl, target: int,
             quality: int, deduplicate: bool, *, jpeg_for_lossless: bool = True,
             grayscale: bool = False, depth: DepthOptions = DepthOptions()) -> Result:
    """Use the lowest DPI across placements, including repeated and nested images.

    Only ordinary eight-bit photos participate in JPEG or grayscale conversion.
    Preserve all native components by default, including samples below eight bits.
    """
    minimum: dict[PixelKey, float] = {}
    for key, axes in _placements(document, control, hashes=True):
        minimum[key] = min(minimum.get(key, math.inf), *axes)

    slots, forms = _resource_slots(document, control)
    native = mupdf.pdf_document_from_fz_document(document.this)
    masks: dict[int, list[int]] = defaultdict(list)
    uses: Counter[int] = Counter()
    for xref in slots:
        for name in ("Mask", "SMask"):
            kind, value = document.xref_get_key(xref, name)
            if kind == "xref":
                mask = int(value.split()[0])
                if document.xref_is_stream(mask):
                    masks[xref].append(mask)
                    uses[mask] += 1
    protected = {mask for mask, count in uses.items() if mask in slots or count > 1}
    allow_lossy = jpeg_for_lossless and quality < 100
    representatives: dict[StreamSignature, int] = {}
    result = Result()
    inline = collect_inline(document, forms, control, result.skipped)
    changed_inline: set[int] = set()
    for images in inline.values():
        for image in images:
            slots[image.xref] = []
    for index, (xref, references) in enumerate(slots.items(), 1):
        control.checkpoint()
        control.progress({"kind": "progress", "stage": "Compressing images…", "done": index, "total": len(slots)})
        keys = set(document.xref_get_keys(xref))
        if xref in uses:
            continue
        if keys - IMAGE_KEYS:
            result.skipped["Unrecognized image properties"] += 1
            continue
        codec = document.xref_get_key(xref, "Filter")[1]
        mode = _mode(document, xref, keys, codec)
        try:
            pix = pymupdf.Pixmap(document, xref)
        except (ValueError, RuntimeError, mupdf.FzErrorBase):
            result.skipped["Image could not be decoded"] += 1
            continue
        if pix.alpha or pix.n != (3 if mode == "RGB" else 1):
            mode = None
        effective = min(minimum.get((pix.digest, pix.width, pix.height), math.inf),
                        minimum.get((b"", pix.width, pix.height), math.inf))
        if not math.isfinite(effective):
            result.skipped["Unknown placement"] += 1
            continue
        if deduplicate and references:
            # Compare exact stream data whenever rendering loses precision,
            # applies a transfer function, expands a palette or includes alpha.
            ignored = STORAGE_KEYS if mode else {"Length"}
            properties = _properties(document, xref, keys - ignored)
            samples = pix.samples_mv if mode else document.xref_stream_raw(xref)
            if samples is None:
                continue
            group = "encoded" if not mode else "pixels"
            if mode and not allow_lossy and codec == "/DCTDecode":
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
        obj = mupdf.pdf_load_object(native, xref)
        size = _target_size((pix.width, pix.height), effective, target)
        gray = grayscale and mode == "RGB"
        limit = depth.gray if mode == "L" or gray else depth.color
        try:
            if references and mode and (not limit or limit >= 8 or codec == "/DCTDecode"):
                if limit and limit < 8 and codec == "/DCTDecode":
                    result.skipped["JPEG depth preserved"] += 1
                old_size = mupdf.pdf_to_int64(mupdf.pdf_dict_gets(obj, "Length"))
                change = _photo(pix, mode, size, quality, codec == "/DCTDecode",
                                old_size, allow_lossy, grayscale=gray)
                if change is None and (size != (pix.width, pix.height) or gray):
                    result.skipped["No image size reduction"] += 1
            else:
                del pix
                change = _native(document, xref, obj, size, quality, depth, gray,
                                 masks.get(xref, []), protected, result)
        except KeepImage as exc:
            result.skipped[str(exc)] += 1
            continue
        except (ValueError, RuntimeError, OSError, OverflowError, PdfReadError, mupdf.FzErrorBase):
            result.skipped["Image could not be re-encoded"] += 1
            continue
        if change is None:
            continue
        # A write failure must fail the job, never publish a partially updated pair.
        _install(document, xref, change.image, size)
        if change.bits is not None:
            document.xref_set_key(xref, "BitsPerComponent", str(change.bits))
        if change.gray:
            document.xref_set_key(xref, "ColorSpace", "/DeviceGray")
        for mask, stream in change.masks:
            _install(document, mask, stream, size)
        if references:
            result.rewritten += 1
        else:
            changed_inline.add(xref)
    result.rewritten += write_inline(document, inline, changed_inline, result.skipped)
    return result
