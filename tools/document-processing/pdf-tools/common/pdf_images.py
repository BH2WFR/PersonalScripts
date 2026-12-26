"""Displayed PDF image occurrences and their effective page resolutions."""

from collections.abc import Mapping
from dataclasses import dataclass
import math
import re
from typing import cast

import pymupdf

from .protocol import Json


@dataclass(frozen=True)
class ImageElement:
    codec: str
    width: int
    height: int
    dpi_x: float
    dpi_y: float
    # Visible position in page points, measured from the displayed page's top left.
    position: tuple[float, float, float, float]
    # The same visible bounds scaled to [0, 1] for the raster preview overlay.
    bounds: tuple[float, float, float, float]

    @property
    def coverage(self) -> float:
        """Return the visible fraction of the page occupied by the image bounds."""
        x0, y0, x1, y1 = self.bounds
        return (x1 - x0) * (y1 - y0)

    def reference_pixels(self, width: float, height: float) -> tuple[int, int]:
        """Size the page at this image's pixel density, preserving its aspect ratio."""
        scale = math.sqrt(self.dpi_x * self.dpi_y) / 72
        return max(1, round(width * scale)), max(1, round(height * scale))

    def to_data(self) -> dict[str, Json]:
        return {"codec": self.codec, "width": self.width, "height": self.height,
                "dpi_x": self.dpi_x, "dpi_y": self.dpi_y,
                "position": list(self.position), "bounds": list(self.bounds)}

    @classmethod
    def from_data(cls, data: Mapping[str, object]) -> "ImageElement":
        """Restore the image metadata schema emitted by the preview worker."""
        position = tuple(float(value) for value in cast(list[float], data["position"]))
        bounds = tuple(float(value) for value in cast(list[float], data["bounds"]))
        if len(position) != 4 or len(bounds) != 4:
            raise ValueError("Image position and bounds must each contain four coordinates.")
        return cls(str(data["codec"]), int(cast(int, data["width"])), int(cast(int, data["height"])),
                   float(cast(float, data["dpi_x"])), float(cast(float, data["dpi_y"])),
                   (position[0], position[1], position[2], position[3]),
                   (bounds[0], bounds[1], bounds[2], bounds[3]))


def _codec(document: pymupdf.Document, xref: int) -> str:
    if not xref:
        return "Inline / unknown"
    _, filters = document.xref_get_key(xref, "Filter")
    if "CCITTFaxDecode" in filters:
        params = document.xref_get_key(xref, "DecodeParms")[1]
        codec = "CCITT Group 4" if re.search(r"/K\s*-\d+", params) else "CCITT"
        return f"{codec} + Flate" if "FlateDecode" in filters else codec
    for name, label in (("DCTDecode", "JPEG"), ("JPXDecode", "JPEG 2000"),
                        ("JBIG2Decode", "JBIG2"),
                        ("FlateDecode", "Flate"), ("LZWDecode", "LZW"),
                        ("RunLengthDecode", "Run-length")):
        if name in filters:
            return label
    return "Uncompressed" if filters == "null" else "Unknown"


def pdf_to_display(page: pymupdf.Page) -> pymupdf.Matrix:
    """Include the inherited CropBox, UserUnit and rotation in the native page transform."""
    from pymupdf import mupdf
    ctm = mupdf.FzMatrix()
    mupdf.pdf_page_transform(mupdf.pdf_page_from_fz_page(page.this), mupdf.FzRect(0), ctm)
    return pymupdf.Matrix(ctm.a, ctm.b, ctm.c, ctm.d, ctm.e, ctm.f)


def placement_dpi(width: int, height: int, matrix: tuple[float, ...]) -> tuple[float, float] | None:
    """Return effective DPI along each image axis, including rotated placements."""
    axis_x = math.hypot(matrix[0], matrix[1])
    axis_y = math.hypot(matrix[2], matrix[3])
    if not axis_x or not axis_y:
        return None
    return width * 72 / axis_x, height * 72 / axis_y


def inspect_images(page: pymupdf.Page) -> tuple[ImageElement, ...]:
    """Report each visible image placement, including repeated and nested images.

    Effective DPI comes from pixel count and the placement transform, not the
    often inaccurate XResolution/YResolution tags stored in the image stream.
    """
    document = page.parent
    if document is None:
        raise ValueError("Cannot inspect images on an orphaned PDF page.")
    visible = page.rect
    elements: list[ImageElement] = []
    for info in page.get_image_info(xrefs=True):
        dpi = placement_dpi(info["width"], info["height"], info["transform"])
        if dpi is None:
            continue
        bbox = pymupdf.Rect(info["bbox"]) & visible
        if bbox.is_empty:
            continue
        x0, y0 = bbox.x0 - visible.x0, bbox.y0 - visible.y0
        x1, y1 = bbox.x1 - visible.x0, bbox.y1 - visible.y0
        elements.append(ImageElement(
            _codec(document, info["xref"]), info["width"], info["height"],
            *dpi,
            (x0, y0, x1, y1),
            (x0 / visible.width, y0 / visible.height, x1 / visible.width, y1 / visible.height)))
    return tuple(elements)
