"""Render the displayed crop in bands, then replace only the chosen page's paint."""

from collections.abc import Callable
from dataclasses import dataclass
import zlib

from PIL import Image
import pymupdf

from utils import Pdf
from ..common.image_stream import ImageStream, encode_bitonal, jpeg_bytes
from .project import Codec, ColorMode, Config, Reduction


# Limit the expanded canvas independently of the final image. A 4x render
# needs sixteen times as many pixels as the encoded page.
BAND_PIXELS = 6_000_000
MAX_OUTPUT_BYTES = 320 * 1024**2
FILTERS = {Reduction.LANCZOS: Image.Resampling.LANCZOS, Reduction.AREA: Image.Resampling.BOX,
           Reduction.BICUBIC: Image.Resampling.BICUBIC}


@dataclass(frozen=True, slots=True)
class Raster:
    """Opaque samples in displayed orientation, with the final PDF filters."""

    width: int
    height: int
    mode: str
    stream: ImageStream


def _band(pix: pymupdf.Pixmap, background: str) -> Image.Image:
    """Composite premultiplied MuPDF samples onto the chosen paper color."""
    size = pix.width, pix.height
    if not pix.alpha:
        return Image.frombytes("L" if pix.n == 1 else "RGB", size, pix.samples_mv)
    with Image.frombytes("RGBA", size, pix.samples_mv, "raw", "RGBa") as rgba:
        result = Image.new("RGB", size, background)
        result.paste(rgba, mask=rgba)
        return result


def _render(page: pymupdf.Page, config: Config, checkpoint: Callable[[], None]) -> Image.Image:
    rect = page.rect
    width, height = max(1, round(rect.width * config.dpi / 72)), max(1, round(rect.height * config.dpi / 72))
    mode = "RGB" if config.color == ColorMode.RGB else "L"
    wide, high = round(width * config.scale), round(height * config.scale)
    if (rect.is_empty or width * height * (4 if mode == "RGB" else 1) > MAX_OUTPUT_BYTES
            or max(width, height) > 65500 or wide * 40 > BAND_PIXELS):
        raise ValueError(f"Page {(page.number or 0) + 1} would be {width} × {height} pixels. Choose a lower DPI.")
    matrix = pymupdf.Matrix(wide / rect.width, high / rect.height)
    alpha = config.background.lower() != "#ffffff"
    space = pymupdf.csRGB if mode == "RGB" or alpha else pymupdf.csGRAY
    display = page.get_displaylist(annots=config.annotations)
    result = Image.new(mode, (width, height))
    # The filter needs neighboring source rows. Map all bands to one global
    # sample grid, including fractional scales and a partial final band.
    ratio = high / height
    rows = max(1, int(BAND_PIXELS / wide / ratio) - 8)
    for top in range(0, height, rows):
        checkpoint()
        bottom = min(height, top + rows)
        clip = pymupdf.Rect(0, max(0, top - 4) * rect.height / height,
                            rect.width, min(height, bottom + 4) * rect.height / height)
        pix = display.get_pixmap(matrix=matrix, colorspace=space, alpha=alpha, clip=clip)
        with _band(pix, config.background) as band:
            box = (0.0, max(0.0, top * ratio - pix.y), float(wide), min(float(pix.height), bottom * ratio - pix.y))
            del pix
            with band.resize((width, bottom - top), FILTERS[config.reduction], box=box) as reduced:
                result.paste(reduced, (0, top))
    return result


def _flate(image: Image.Image, level: int) -> ImageStream:
    """Feed Flate bounded strips instead of copying an entire raw RGB page."""
    encoder = zlib.compressobj(level)
    chunks = []
    rows = max(1, 1_000_000 // image.width)
    for y in range(0, image.height, rows):
        with image.crop((0, y, image.width, min(y + rows, image.height))) as strip:
            chunks.append(encoder.compress(strip.tobytes()))
    chunks.append(encoder.flush())
    return ImageStream(b"".join(chunks), "/FlateDecode")


def render(page: pymupdf.Page, config: Config, checkpoint: Callable[[], None]) -> Raster:
    """Render and encode once, using the same path for previews and final output."""
    with _render(page, config, checkpoint) as image:
        checkpoint()
        if config.color == ColorMode.MONO:
            with image.point([0] * config.threshold + [255] * (256 - config.threshold), mode="1") as binary:
                stream = encode_bitonal(binary, codec=config.binary_codec, flate_level=config.flate_level)
                return Raster(image.width, image.height, binary.mode, stream)
        if config.codec == Codec.JPEG:
            data = jpeg_bytes(image, config.quality, subsampling=config.subsampling if image.mode == "RGB" else -1)
            stream = ImageStream(data, "/DCTDecode")
        else:
            stream = _flate(image, config.flate_level)
        return Raster(image.width, image.height, image.mode, stream)


def _placement(page: pymupdf.Page) -> str:
    """Undo display rotation in PDF space, retaining boxes, UserUnit and destinations."""
    crop = page.cropbox
    x, y = crop.x0, page.mediabox.y1 - crop.y1
    w, h = crop.width, crop.height
    matrix = {
        0: (w, 0, 0, h, x, y),
        90: (0, h, -w, 0, x + w, y),
        180: (-w, 0, 0, -h, x + w, y + h),
        270: (0, -h, w, 0, x, y + h),
    }[page.rotation]
    return " ".join(f"{v:.8f}" for v in matrix)


def install(page: pymupdf.Page, raster: Raster, *, keep_links: bool = False) -> None:
    """Install one image with private resources, leaving shared source objects intact."""
    document = page.parent
    if document is None:
        raise ValueError("Cannot replace an orphaned PDF page.")
    xref = page.xref
    widget = page.first_widget
    while widget is not None:
        widget = page.delete_widget(widget)
    links = [f"{ref} 0 R" for ref, kind, _ in page.annot_xrefs()
             if keep_links and kind == pymupdf.PDF_ANNOT_LINK]
    document.xref_set_key(xref, "Annots", "[" + " ".join(links) + "]" if links else "null")
    space = "DeviceRGB" if raster.mode == "RGB" else "DeviceGray"
    bits = 1 if raster.mode == "1" else 8
    image = Pdf.new_object(document, f"<< /Type /XObject /Subtype /Image /Width {raster.width} "
                           f"/Height {raster.height} /BitsPerComponent {bits} /ColorSpace /{space} >>")
    raster.stream.write(document, image)
    content = Pdf.new_object(document, data=f"q {_placement(page)} cm /PageImage Do Q".encode("ascii"))
    document.xref_set_key(xref, "Resources", f"<< /XObject << /PageImage {image} 0 R >> >>")
    document.xref_set_key(xref, "Contents", f"{content} 0 R")
    for key in ("Thumb", "Group", "PieceInfo"):
        document.xref_set_key(xref, key, "null")
