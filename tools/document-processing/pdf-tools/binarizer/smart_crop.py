"""Conservative off-page trimming of individually placed PDF scan images."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
import math

import pymupdf

from utils import Pdf

# Leave a sampling border for filtering, rounding and fractional placement.
_BORDER = 2
_MIN_FRACTION_SAVED = .02
# A new image reference, Form dictionary, content and cross-reference entry.
FORM_OVERHEAD = 256


def single_use(document: pymupdf.Document, checkpoint: Callable[[], None] | None = None) -> frozenset[int]:
    """Exclude resources repeated across pages or nested forms without decoding them.

    This is an upper bound. The rewriter also excludes repeated Do operations
    and patterns. Unused resource entries can only make this more conservative.
    """
    counts: Counter[int] = Counter()
    for page in document:
        if checkpoint:
            checkpoint()
        for image in page.get_images(full=True):
            counts[image[0]] += 1
            if image[1]:
                counts[image[1]] += 2
    return frozenset(ref for ref, count in counts.items() if ref > 0 and count == 1)


def copied_candidates(source: pymupdf.Page, copy: pymupdf.Page, eligible: frozenset[int]) -> frozenset[int]:
    """Keep source sharing decisions when a preview extracts just one page."""
    original, copied = source.get_images(full=True), copy.get_images(full=True)
    if len(original) != len(copied) or any(a[2:9] != b[2:9] for a, b in zip(original, copied)):
        return frozenset()
    return frozenset(b[0] for a, b in zip(original, copied) if a[0] in eligible)


@dataclass(frozen=True)
class Crop:
    """A pixel-aligned PIL box and the new unit square in original PDF image coordinates."""

    box: tuple[int, int, int, int]
    placement: pymupdf.Matrix

    def install(self, document: pymupdf.Document, target: int, image: int) -> None:
        """Keep the page's content, clipping operators and text byte-for-byte intact."""
        matrix = " ".join(f"{v:.12f}" for v in self.placement)
        document.update_object(target, f"<< /Type /XObject /Subtype /Form /BBox [0 0 1 1] "
                               f"/Resources << /XObject << /Part {image} 0 R >> >> >>")
        document.update_stream(target, f"q {matrix} cm /Part Do Q".encode("ascii"))


def visible_crop(size: tuple[int, int], matrix: pymupdf.Matrix, clip: pymupdf.Rect) -> Crop | None:
    """Bound the visible area in the image's top-left pixel grid, rounding outwards."""
    w, h = size
    inverse = pymupdf.Matrix()
    if clip.is_empty or inverse.invert(pymupdf.Matrix(1, 0, 0, -1, 0, 1) * matrix):
        return None
    bounds = (clip * inverse) & pymupdf.Rect(0, 0, 1, 1)
    if bounds.is_empty or not all(math.isfinite(v) for v in bounds):
        return None
    left = max(0, math.floor(bounds.x0 * w) - _BORDER)
    top = max(0, math.floor(bounds.y0 * h) - _BORDER)
    right = min(w, math.ceil(bounds.x1 * w) + _BORDER)
    bottom = min(h, math.ceil(bounds.y1 * h) + _BORDER)
    width, height = right - left, bottom - top
    if width * height > (1 - _MIN_FRACTION_SAVED) * w * h:
        return None
    placement = pymupdf.Matrix(width / w, 0, 0, height / h, left / w, (h - bottom) / h)
    return Crop((left, top, right, bottom), placement)
