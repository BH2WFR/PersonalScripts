"""Encoded PDF image data and lossless compression of one-bit scans."""

from dataclasses import dataclass
from enum import StrEnum
from io import BytesIO
import zlib

from PIL import Image, TiffImagePlugin, features
import pymupdf


MIN_FLATE_LEVEL = 0
MAX_FLATE_LEVEL = 9
DEFAULT_FLATE_LEVEL = MAX_FLATE_LEVEL


class BitonalCodec(StrEnum):
    """Lossless encodings available for one-bit PDF images."""

    SMALLEST = "smallest"
    FLATE = "flate"
    GROUP4 = "group4"
    GROUP4_FLATE = "group4-flate"

    @property
    def requires_libtiff(self) -> bool:
        """Whether this choice forces Group 4 even when Flate is smaller."""
        return self in (BitonalCodec.GROUP4, BitonalCodec.GROUP4_FLATE)


def validate_bitonal_options(codec: BitonalCodec, flate_level: int) -> None:
    """Reject invalid or unavailable explicit choices before starting a job."""
    if not isinstance(codec, BitonalCodec):
        raise ValueError("Choose a supported binary image compression method.")
    if type(flate_level) is not int or not MIN_FLATE_LEVEL <= flate_level <= MAX_FLATE_LEVEL:
        raise ValueError(f"Flate level must be an integer from {MIN_FLATE_LEVEL} to {MAX_FLATE_LEVEL}.")
    if codec.requires_libtiff and not features.check("libtiff"):
        raise ValueError("CCITT Group 4 requires Pillow with libtiff. Choose Flate or install libtiff support.")


@dataclass(frozen=True, slots=True)
class ImageStream:
    """Encoded samples and their matching PDF filter chain."""

    data: bytes
    filters: str
    params: str = "null"

    @property
    def size(self) -> int:
        """Include the filter dictionary overhead when comparing encodings."""
        return len(self.data) + self.filter_size(self.filters, self.params)

    @staticmethod
    def filter_size(filters: str, params: str) -> int:
        """Estimate the dictionary cost for a new or existing stream."""
        return ((0 if filters == "null" else len("/Filter") + len(filters)) +
                (0 if params == "null" else len("/DecodeParms") + len(params)))

    def write(self, document: pymupdf.Document, xref: int) -> None:
        """Replace only the stream and its filters on an existing image object."""
        document.update_stream(xref, self.data, compress=False)
        document.xref_set_key(xref, "Filter", self.filters)
        document.xref_set_key(xref, "DecodeParms", self.params)


def jpeg_bytes(image: Image.Image, quality: int, *, subsampling: str | int = -1) -> bytes:
    """Encode a gray or RGB JPEG using optimized Huffman tables."""
    with BytesIO() as buffer:
        image.save(buffer, format="JPEG", quality=quality, optimize=True, subsampling=subsampling)
        return buffer.getvalue()


def _group4_strip(image: Image.Image) -> bytes | None:
    """Extract the fax payload, excluding the TIFF header and directory."""
    width, height = image.size
    # Fax codes start with white. Pillow's WhiteIsZero conversion loops in
    # Python and treats mode 1 pixels valued 1 differently from 255.
    with BytesIO() as buffer, image.point([255] + [0] * 255) as ink:
        ink.save(buffer, format="TIFF", compression="group4", strip_size=((width + 7) // 8) * height)
        buffer.seek(0)
        with TiffImagePlugin.TiffImageFile(buffer) as tiff:
            offsets = tiff.tag_v2[TiffImagePlugin.STRIPOFFSETS]
            lengths = tiff.tag_v2[TiffImagePlugin.STRIPBYTECOUNTS]
            if len(offsets) != 1 or len(lengths) != 1:
                # Each TIFF strip resets the fax reference row. PDF needs one strip.
                return None
            buffer.seek(offsets[0])
            return buffer.read(lengths[0])


def encode_bitonal(image: Image.Image, *, codec: BitonalCodec = BitonalCodec.SMALLEST,
                   flate_level: int = DEFAULT_FLATE_LEVEL) -> ImageStream:
    """Encode one-bit samples with the requested filters or the smallest available stream.

    Flate level controls compression effort for both packed and fax-coded bytes.
    Explicit Group 4 requests fail if a single PDF-compatible strip cannot be produced.
    """
    if image.mode != "1":
        raise ValueError("Expected a one-bit image.")
    validate_bitonal_options(codec, flate_level)
    packed = None
    if not codec.requires_libtiff:
        packed = ImageStream(zlib.compress(image.tobytes(), flate_level), "/FlateDecode")
        if codec is BitonalCodec.FLATE or not features.check("libtiff"):
            return packed
    data = _group4_strip(image)
    if data is None:
        if packed is not None:
            return packed
        raise ValueError("Cannot encode this image as one Group 4 strip. Choose Flate or automatic compression.")
    params = f"<< /K -1 /Columns {image.width} /Rows {image.height} >>"
    fax = ImageStream(data, "/CCITTFaxDecode", params)
    if codec is BitonalCodec.GROUP4:
        return fax
    # Repeated scan lines and whitespace can still compress after fax coding.
    wrapped = ImageStream(zlib.compress(data, flate_level), "[/FlateDecode /CCITTFaxDecode]", f"[null {params}]")
    if packed is None:
        return wrapped
    return min(packed, fax, wrapped, key=lambda stream: stream.size)
