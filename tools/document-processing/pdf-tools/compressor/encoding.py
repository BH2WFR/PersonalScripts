"""Re-encode resized native samples using the source PDF's filter chain."""

from base64 import a85encode
from binascii import hexlify
from io import BytesIO
import zlib

from PIL import Image, TiffImagePlugin
import pymupdf
from pymupdf import mupdf
from pypdf.generic import (ArrayObject, BooleanObject, DictionaryObject, IndirectObject,
                           NameObject, NullObject, NumberObject, PdfObject)

from ..common import jbig2
from ..common.content_stream import parse_operand, serialize
from ..common.image_stream import ImageStream, jpeg_bytes
from .samples import KeepImage, Layout, Size, predict


_INVERT = bytes(range(255, -1, -1))
_BYTE_FILTERS = {"/ASCIIHexDecode", "/ASCII85Decode", "/FlateDecode", "/RunLengthDecode", "/LZWDecode"}


def _resolve(doc: pymupdf.Document, value: PdfObject) -> PdfObject:
    if isinstance(value, IndirectObject):
        return parse_operand(doc.xref_object(value.idnum, compressed=True))
    return value


def _parameters(doc: pymupdf.Document, text: str, count: int) -> list[DictionaryObject]:
    """Detach parameters so a shared dictionary never changes for other images."""
    params = _resolve(doc, parse_operand(text))
    if isinstance(params, NullObject) or isinstance(params, DictionaryObject) and not params:
        return [DictionaryObject() for _ in range(count)]
    items = list(params) if isinstance(params, ArrayObject) else [params]
    if len(items) != count:
        raise KeepImage("Mismatched filter parameters")
    result: list[DictionaryObject] = []
    for item in items:
        item = _resolve(doc, item)
        if isinstance(item, NullObject):
            item = DictionaryObject()
        if not isinstance(item, DictionaryObject):
            raise KeepImage("Invalid filter parameters")
        for key, value in list(item.items()):
            if key != "/JBIG2Globals":
                item[key] = _resolve(doc, value)
        result.append(item)
    return result


def _number(params: DictionaryObject, name: str, default: int = 0) -> int:
    value = params.get(name)
    if value is None:
        return default
    if not isinstance(value, NumberObject):
        raise KeepImage("Invalid numeric filter parameter")
    return int(value)


def _flag(params: DictionaryObject, name: str) -> bool:
    value = params.get(name)
    if value is not None and not isinstance(value, BooleanObject):
        raise KeepImage("Invalid boolean filter parameter")
    return bool(value)


def _strip(image: Image.Image, compression: str, options: int = 0) -> bytes:
    """Use libtiff's native encoders with a single continuous dictionary."""
    with BytesIO() as stream:
        image.save(stream, "TIFF", compression=compression, strip_size=image.width * image.height,
                   tiffinfo={292: options} if compression == "group3" else {})
        stream.seek(0)
        with TiffImagePlugin.TiffImageFile(stream) as tiff:
            offsets = tiff.tag_v2[TiffImagePlugin.STRIPOFFSETS]
            counts = tiff.tag_v2[TiffImagePlugin.STRIPBYTECOUNTS]
            if len(offsets) != 1 or len(counts) != 1:
                raise KeepImage("Encoder returned multiple strips")
            stream.seek(offsets[0])
            return stream.read(counts[0])


def _fax(raw: bytes, size: Size, params: DictionaryObject) -> bytes:
    width, height = size
    k = _number(params, "/K")
    black = _flag(params, "/BlackIs1")
    align = _flag(params, "/EncodedByteAlign")
    params[NameObject("/Columns")] = NumberObject(width)
    params[NameObject("/Rows")] = NumberObject(height)
    if k > 0 or (k == 0 and (_flag(params, "/EndOfLine") or align)):
        # TIFF Group 3 uses a set bit for black. Its 2-D mode inserts a
        # reference line at least every other row at the default resolution.
        if k == 1:
            raise KeepImage("Unsupported Group 3 line interval")
        ink = Image.frombytes("1", size, raw if black else raw.translate(_INVERT))
        return _strip(ink, "group3", int(k > 0) | (4 if align else 0))
    if align:
        raise KeepImage("Byte-aligned Group 4")
    # MuPDF fax compressors take white=1, irrespective of PDF /BlackIs1.
    buffer = mupdf.fz_new_buffer_from_copied_data(raw.translate(_INVERT) if black else raw)
    _, pointer = mupdf.fz_buffer_storage_outparams_fn(buffer)
    compress = mupdf.fz_compress_ccitt_fax_g4 if k < 0 else mupdf.fz_compress_ccitt_fax_g3
    return bytes(mupdf.fz_buffer_extract(compress(pointer, width, height, (width + 7) // 8)))


def _jbig2(raw: bytes, size: Size, params: DictionaryObject) -> bytes:
    """Use standalone lossless generic regions, never symbol substitution."""
    if not jbig2.executable():
        raise KeepImage("JBIG2 encoder unavailable")
    if "/JBIG2Globals" in params:
        raise KeepImage("Shared JBIG2 symbol dictionary")
    with Image.frombytes("1", size, raw) as image:
        candidate = jbig2.encode(image)
    if candidate is None or not jbig2.matches(candidate, *size):
        raise KeepImage("JBIG2 encoder or pixel verification failed")
    return candidate.stream.data


def _jpx(doc: pymupdf.Document, xref: int, obj: mupdf.PdfObj, size: Size) -> bytes:
    """Restrict JPEG 2000 to grids Pillow can round-trip at native precision."""
    raw = doc.xref_stream_raw(xref)
    if not raw:
        raise KeepImage("Missing JPEG 2000 data")
    start = raw.find(b"\xff\x4f\xff\x51")
    if start < 0:
        raise KeepImage("Missing JPEG 2000 header")
    # Inspect SIZ directly. Some decoders silently expose 12/16-bit RGB as RGB8.
    components = int.from_bytes(raw[start + 40:start + 42], "big")
    specs = raw[start + 42:start + 42 + 3 * components]
    alpha = mupdf.pdf_to_int(mupdf.pdf_dict_gets(obj, "SMaskInData"))
    with Image.open(BytesIO(raw), formats=["JPEG2000"]) as image:
        bits = 16 if image.mode == "I;16" else 8
        if (image.mode not in ("L", "RGB", "I;16", "LA", "RGBA") or components != len(image.getbands())
                or specs != bytes([bits - 1, 1, 1]) * components or alpha != int("A" in image.getbands())
                or image.size != (mupdf.pdf_to_int(mupdf.pdf_dict_gets(obj, "Width")),
                                  mupdf.pdf_to_int(mupdf.pdf_dict_gets(obj, "Height")))):
            raise KeepImage("Unsupported JPEG 2000 depth, color or alpha")
        if not mupdf.pdf_is_null(mupdf.pdf_dict_gets(obj, "ColorSpace")):
            space = mupdf.pdf_to_name(mupdf.pdf_dict_gets(obj, "ColorSpace"))
            if space != ("DeviceRGB" if components - alpha == 3 else "DeviceGray"):
                raise KeepImage("Unsupported JPEG 2000 color space")
        if image.info.get("icc_profile") or image.getpalette() or "transparency" in image.info:
            raise KeepImage("JPEG 2000 profile or palette")
        with BytesIO() as stream:
            image.resize(size, Image.Resampling.LANCZOS).save(stream, "JPEG2000", no_jp2=start == 0)
            return stream.getvalue()


def _encode(name: str, params: DictionaryObject, data: bytes, layout: Layout,
            size: Size, bits: int, quality: int, innermost: bool) -> bytes:
    if name in ("/CCITTFaxDecode", "/JBIG2Decode"):
        if layout.bits != 1 or layout.channels != 1:
            raise KeepImage("Invalid binary image layout")
        return (_fax if name == "/CCITTFaxDecode" else _jbig2)(data, size, params)
    if name == "/DCTDecode":
        mode = {1: "L", 3: "RGB", 4: "CMYK"}.get(layout.channels)
        if not mode or layout.bits != 8 or layout.nearest or "/ColorTransform" in params:
            raise KeepImage("Unsupported JPEG layout or transform")
        # Pillow's Adobe CMYK JPEG writer inverts ink samples.
        image = Image.frombytes(mode, size, data.translate(_INVERT) if mode == "CMYK" else data)
        return jpeg_bytes(image, quality)
    predictor = _number(params, "/Predictor", 1)
    if predictor != 1:
        if (not innermost or name not in ("/FlateDecode", "/LZWDecode")
                or _number(params, "/Columns", 1) != layout.size[0]
                or _number(params, "/Colors", 1) != layout.channels
                or _number(params, "/BitsPerComponent", 8) != layout.bits):
            raise KeepImage("Incompatible predictor layout")
        data = predict(data, size, bits, layout.channels, predictor)
        if bits != layout.bits:
            params[NameObject("/BitsPerComponent")] = NumberObject(bits)
        params[NameObject("/Columns")] = NumberObject(size[0])
    if name == "/FlateDecode":
        return zlib.compress(data)
    if name == "/ASCII85Decode":
        return a85encode(data) + b"~>"
    if name == "/ASCIIHexDecode":
        return hexlify(data) + b">"
    if name in ("/LZWDecode", "/RunLengthDecode"):
        if _number(params, "/EarlyChange", 1) != 1:
            raise KeepImage("LZW EarlyChange 0")
        # One byte per TIFF pixel. No row padding or predictor is added.
        rows = size[1] if len(data) % size[1] == 0 else 1
        image = Image.frombytes("L", (len(data) // rows, rows), data)
        if name == "/RunLengthDecode":
            return _strip(image, "packbits") + b"\x80"
        return _strip(image, "tiff_lzw")
    raise KeepImage("No matching filter encoder")


def resized_stream(doc: pymupdf.Document, xref: int, size: Size, quality: int,
                   bits: int, *, dither: bool = False, grayscale: bool = False) -> ImageStream:
    """Stage one image without changing the image, its masks or any shared parameters."""
    native = mupdf.pdf_document_from_fz_document(doc.this)
    obj = mupdf.pdf_load_object(native, xref)
    filters = doc.xref_get_key(xref, "Filter")[1]
    original = doc.xref_get_key(xref, "DecodeParms")[1]
    chain = _resolve(doc, parse_operand(filters))
    if isinstance(chain, NullObject):
        names: list[str] = []
    elif isinstance(chain, ArrayObject):
        names = [str(_resolve(doc, name)) for name in chain]
    else:
        names = [str(chain)]
    if any(name not in _BYTE_FILTERS for name in names[:-1]):
        raise KeepImage("Unsupported filter order")
    if bits == 0 and names != ["/JPXDecode"]:
        raise KeepImage("Unsupported JPEG 2000 filter chain")
    if names == ["/JPXDecode"]:
        return ImageStream(_jpx(doc, xref, obj, size), filters, original)
    layout = Layout.read(obj)
    if layout.bits != bits and any(name not in _BYTE_FILTERS for name in names):
        raise KeepImage("Codec cannot store the selected bit depth")
    params = _parameters(doc, original, len(names))
    raw = doc.xref_stream(xref)
    if not raw:
        raise KeepImage("No decoded samples")
    if grayscale:
        raw = Image.frombytes("RGB", layout.size, raw).convert("L").tobytes()
        layout = Layout(layout.size, 8, 1, False)
    data = layout.resize(raw, size, bits, dither)
    for index in reversed(range(len(names))):
        data = _encode(names[index], params[index], data, layout, size, bits, quality, index == len(names) - 1)
    if any("/Columns" in item for item in params):
        if isinstance(chain, ArrayObject):
            original = serialize(ArrayObject(item or NullObject() for item in params))
        else:
            original = serialize(params[0])
    return ImageStream(data, filters, original)
