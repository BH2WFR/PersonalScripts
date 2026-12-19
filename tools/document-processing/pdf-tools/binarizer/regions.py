"""Scan segmentation, denoising and protected image layers.

Workers analyze and encode images. The main thread installs PDF objects and
maps normalized image rectangles to displayed-page coordinates for review.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import StrEnum
import hashlib
import io
import json
import math
from pathlib import Path
from typing import cast
import zlib

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw, ImageEnhance
import pymupdf

from utils import Pdf
from ..common.image_stream import ImageStream, encode_bitonal
from . import chromatic, shaded


_ANALYSIS_WIDTH = 1200
IMAGE_OUTLINE = "#e02626"
TEXT_OUTLINE = "#009653"
SHADED_OUTLINE = "#9145cc"
UNCERTAIN_OUTLINE = "#e87500"
_INK_PERCENTILE = .1
_PAPER_PERCENTILE = 90
_INK_LIMIT = 110
_INK_GAP = 30
_PAPER_GAP = 22
_CHROMA_GAP = 24
_STROKE_CLOSE = 9
_TONE_OPEN = 5
_TONE_CLOSE = 13
_TEXTURE_CLOSE = 15
_TEXTURE_WINDOW = 41
_TEXTURE_DELTA = 10
_MIN_CANDIDATE_WIDTH = 35
_MIN_CANDIDATE_HEIGHT = 24
_MIN_CANDIDATE_AREA = 1600
_MAX_PAGE_WIDTH = .92
_MAX_PAGE_HEIGHT = .8
_DENSE_PANEL = .65
_INTERIOR_FRACTION = .035
_CHROMA_FRACTION = .05
_FRAME_MIN_SIZE = (25, 20)
_FRAME_MAX_SIZE = (220, 180)
_FRAME_INK_GAP = 35
_FRAME_COVERAGE = .65
_FRAME_MIN_AREA_RATIO = .55
_FRAME_MAX_AREA_RATIO = 2.5
_DUPLICATE_COVERAGE = .9
_DRAWING_COVERAGE = .8
_PADDING = 2
_TEXTURE_MARGIN = 12
_MIN_AREA = 15000
_MIN_SIDE = 100
_MIN_TEXTURE = .075
_MIN_SPREAD = 30
_MAX_ASPECT = 5
_MAX_TEXT_FRACTION = .6
_GLYPH_MIN_WIDTH = 5
_GLYPH_MIN_HEIGHT = 8
_GLYPH_MAX_SIDE = 35
_GLYPH_MIN_AREA = 15
_GLYPH_RESIDUAL = 20
_REFERENCE_DPI = 240
_DENOISE_AREA = 4
_DENOISE_DISTANCE = 8
_GRAY_MAX = 255
_JPEG_QUALITY = 30
_MAX_JPEG_QUALITY = 95
_CONFIG_VERSION = 1
_MAX_REGIONS = 1000
_MAX_CONFIG_BYTES = 16 * 1024 * 1024
_DEFLATE_LEVEL = 9
_ANNOTATION_WIDTH = 1200
_POINTS_PER_INCH = 72
_TABLE_BORDER = 3
_TABLE_STROKE = 12
_PANEL_MIN_GLYPHS = 1
_PANEL_MIN_GLYPH_AREA = 4
_PANEL_MAX_GLYPH_SIDE = 60
_PANEL_MAX_GLYPH_EXTENT = 180
_PANEL_TEXT_FRACTION = .45
_PANEL_RELIABLE_FRACTION = .7
_PANEL_SMOOTH_FRACTION = .85
_PANEL_BACKGROUND_DELTA = 12
_PANEL_POLARITY_RATIO = 2.5
_PANEL_AMBIGUOUS_FRACTION = .15
_PANEL_FLAT_SPREAD = 25
_PANEL_MIN_COVERAGE = .45
_PANEL_DARK_FILL = 185
_PANEL_MIN_ASPECT = 3
_LABEL_FILL_LIMIT = 205
_LABEL_MIN_RECTANGULARITY = .85
_LABEL_MIN_STROKE_FRACTION = .08

type _Box = tuple[int, int, int, int]
type _Rect = tuple[float, float, float, float]
type _Pixels = NDArray[np.uint8]


class _Profile(StrEnum):
    TEXT_FIRST = "text-first"
    BALANCED = "balanced"
    IMAGE_FIRST = "image-first"


class _Mode(StrEnum):
    KEEP = "keep"
    GRAY2 = "gray2"
    GRAY4 = "gray4"
    GRAY8 = "gray8"
    COLOR2 = "color2"
    COLOR4 = "color4"
    COLOR8 = "color8"
    TEXT = "text"
    TEXT_INVERT = "text-invert"


class _Dither(StrEnum):
    NONE = "none"
    ORDERED = "ordered"
    DIFFUSION = "diffusion"


class _ColorTextMode(StrEnum):
    BINARY = "binary"
    FOLLOW = "follow"
    COLOR4 = "color4"
    COLOR8 = "color8"


class _Codec(StrEnum):
    JPEG = "jpeg"
    FLATE = "flate"


_PROFILE_THRESHOLDS: dict[_Profile, float] = {
    _Profile.TEXT_FIRST: 1.0, _Profile.BALANCED: .8, _Profile.IMAGE_FIRST: .6,
}


@dataclass(frozen=True)
class _Settings:
    """Detection and encoding options for illustration regions."""

    enabled: bool = False
    profile: _Profile = _Profile.BALANCED
    threshold: float | None = None
    mode: _Mode = _Mode.KEEP
    dither: _Dither = _Dither.NONE
    contrast: float = 1.0
    quality: int = _JPEG_QUALITY
    codec: _Codec = _Codec.JPEG
    denoise: bool = False
    denoise_area: float = _DENOISE_AREA
    denoise_distance: float = _DENOISE_DISTANCE
    clean_background: bool = False
    shaded_mode: shaded.Mode = shaded.Mode.PRESERVE
    shaded_threshold: float = .8
    shaded_contrast: float = 1.2
    shaded_stroke: int = 0
    shaded_rules: bool = True
    shaded_fallback: shaded.Mode = shaded.Mode.GRAY4
    color_text_enabled: bool = False
    color_text_threshold: float = .8
    color_text_mode: _ColorTextMode = _ColorTextMode.BINARY
    color_text_contrast: float = 1.5
    color_text_whiten: bool = False
    color_text_white_point: int = 235
    whiten: bool = False
    white_point: int = 235
    enlarge: bool = False
    sharpen: int = 0
    input: Path | None = None
    export: Path | None = None
    preview_dir: Path | None = None

    @property
    def cutoff(self) -> float:
        return self.threshold if self.threshold is not None else _PROFILE_THRESHOLDS[self.profile]

    @property
    def active(self) -> bool:
        return self.enabled or self.color_text_enabled or self.input is not None or self.clean_background


@dataclass(frozen=True)
class _Region:
    """Resolved crop settings; list order is paint order (last region on top)."""

    rect: _Rect
    mode: _Mode = _Mode.KEEP
    dither: _Dither = _Dither.NONE
    contrast: float = 1.0
    quality: int = _JPEG_QUALITY
    codec: _Codec = _Codec.JPEG
    score: float | None = None
    white_point: int = 255
    color_text: _ColorTextMode | None = None
    enlarge: bool = False
    sharpen: int = 0

    shaded_mode: shaded.Mode | None = None
    reversed: bool = False
    uncertain: bool = False
    stroke: int = 0
    rules: bool = True
    output: str = field(default="", compare=False)

    @property
    def outline(self) -> str:
        """Use the same category colors in the live preview and review PNG."""
        if self.shaded_mode:
            return UNCERTAIN_OUTLINE if self.uncertain else SHADED_OUTLINE
        return TEXT_OUTLINE if self.color_text else IMAGE_OUTLINE

    @property
    def description(self) -> str:
        """Describe the chosen treatment and the actual encoded stream."""
        if self.shaded_mode:
            polarity = "Light on dark" if self.reversed else "Dark or mixed ink"
            title = f"Shaded text · {polarity}"
            mode = {"preserve": "Preserve polarity", "black": "Black on white",
                    "gray2": "4 gray levels", "gray4": "16 gray levels", "keep": "Original tones"}[self.shaded_mode]
            if self.uncertain:
                mode = f"Uncertain · {mode}"
        elif self.color_text:
            title = "Colored text"
            mode = "Binarize with text" if self.color_text == _ColorTextMode.BINARY else self.mode.value
        else:
            title, mode = "Illustration", self.mode.value
        return f"{title}\n{mode}\n{self.output}".rstrip()


_Panel = shaded.Panel


@dataclass(frozen=True)
class _Layer:
    """Compressed, immutable image payload transferred from worker to main thread."""

    box: _Box
    width: int
    height: int
    bits: int
    colorspace: str
    stream: ImageStream

    @classmethod
    def binary(cls, image: Image.Image, box: _Box,
               encode: Callable[[Image.Image], ImageStream] = encode_bitonal) -> "_Layer":
        """Encode a scan or a cleaned text crop without an intermediate PDF."""
        return cls(box, image.width, image.height, 1, "/DeviceGray", encode(image))

    def install(self, document: pymupdf.Document, target: int) -> None:
        """Populate a fresh image object with the exact worker-encoded bytes."""
        document.update_object(target, f"<< /Type /XObject /Subtype /Image /Width {self.width} /Height {self.height} "
                               f"/BitsPerComponent {self.bits} /ColorSpace {self.colorspace} >>")
        self.stream.write(document, target)


@dataclass(frozen=True)
class _Page:
    """Worker result containing the one-bit background and any protected crops."""

    base: _Layer
    dpi: int
    layers: tuple[_Layer, ...]
    regions: tuple[_Region, ...]
    annotation: bytes | None = None


def _validate(settings: _Settings) -> None:
    """Reject nonfinite/out-of-range values before rendering or writing files."""
    for value, kind in ((settings.profile, _Profile), (settings.mode, _Mode),
                        (settings.dither, _Dither), (settings.codec, _Codec),
                        (settings.shaded_mode, shaded.Mode), (settings.shaded_fallback, shaded.Mode),
                        (settings.color_text_mode, _ColorTextMode)):
        if not isinstance(value, kind):
            raise ValueError(f"Invalid {kind.__name__}: {value}")
    if not all(type(value) is bool for value in (settings.color_text_enabled, settings.shaded_rules,
                                                  settings.clean_background)):
        raise ValueError("Special text switches must be on or off.")
    if not all(.1 <= v <= 2 for v in (settings.shaded_threshold, settings.color_text_threshold)):
        raise ValueError("Special text detection thresholds must be between 0.1 and 2.")
    if not 1 <= settings.shaded_contrast <= 4:
        raise ValueError("Shaded text contrast must be between 1 and 4.")
    if type(settings.shaded_stroke) is not int or not -2 <= settings.shaded_stroke <= 2:
        raise ValueError("Shaded stroke adjustment must be an integer between -2 and 2.")
    if not .1 <= settings.cutoff <= 2:
        raise ValueError("Region threshold must be between 0.1 and 2 (higher = fewer boxes).")
    if not 1 <= settings.quality <= _MAX_JPEG_QUALITY:
        raise ValueError(f"JPEG quality must be between 1 and {_MAX_JPEG_QUALITY}.")
    if not 1 <= settings.contrast <= 4:
        raise ValueError("Image contrast must be between 1 (off) and 4.")
    if type(settings.enlarge) is not bool:
        raise ValueError("Image enlargement must be on or off.")
    if type(settings.sharpen) is not int or not 0 <= settings.sharpen <= 300:
        raise ValueError("Image sharpening must be an integer between 0 and 300 percent.")
    if not 1 <= settings.color_text_contrast <= 4:
        raise ValueError("Colored text contrast must be between 1 (off) and 4.")
    if type(settings.color_text_whiten) is not bool:
        raise ValueError("Colored text background whitening must be on or off.")
    if type(settings.color_text_white_point) is not int or not 1 <= settings.color_text_white_point <= 255:
        raise ValueError("Colored text white point must be an integer from 1 to 255.")
    if type(settings.whiten) is not bool:
        raise ValueError("Image background whitening must be on or off.")
    if type(settings.white_point) is not int or not 1 <= settings.white_point <= 255:
        raise ValueError("Image white point must be an integer from 1 to 255.")
    if not 0 < settings.denoise_area <= 100 or not 1 <= settings.denoise_distance <= 100:
        raise ValueError("Denoise area must be > 0 and <= 100; distance must be 1-100 at 240 DPI.")
    if settings.export or settings.preview_dir:
        if not settings.active:
            raise ValueError("Region export/annotations require illustration protection, shaded-text cleanup or an imported region file; repeat setup.")


def _pixel_box(rect: _Rect, size: tuple[int, int]) -> _Box:
    """Convert normalized bounds to clipped half-open pixel coordinates."""
    width, height = size
    x0, y0, x1, y1 = rect
    left, top = min(width - 1, round(x0 * width)), min(height - 1, round(y0 * height))
    return left, top, min(width, max(left + 1, round(x1 * width))), min(height, max(top + 1, round(y1 * height)))


def _analysis(image: Image.Image) -> tuple[_Pixels, _Pixels]:
    """Return fixed-width RGB/gray analysis rasters independent of export DPI."""
    with image.convert("RGB") as rgb_image:
        size = (_ANALYSIS_WIDTH, max(1, round(image.height * _ANALYSIS_WIDTH / image.width)))
        rgb = np.asarray(cv2.resize(np.asarray(rgb_image), size), dtype=np.uint8)
    return rgb, np.asarray(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), dtype=np.uint8)


def _intersection(a: _Box, b: _Box) -> int:
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def _area(box: _Box) -> int:
    return (box[2] - box[0]) * (box[3] - box[1])


def _candidates(rgb: _Pixels, gray: _Pixels, *, text_panels: bool = False) -> list[_Box]:
    """Find broad interior gray/color evidence, excluding thin black connectors."""
    height, width = gray.shape
    # A pure black label may still contain white strokes.
    ink = 0 if text_panels else min(_INK_LIMIT, float(np.percentile(gray, _INK_PERCENTILE)))
    paper = float(np.percentile(gray, _PAPER_PERCENTILE))
    background = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((_STROKE_CLOSE,) * 2, np.uint8))
    chroma = rgb.max(axis=2).astype(np.int16) - rgb.min(axis=2)
    tone = background < paper - _PAPER_GAP
    if not text_panels:
        tone &= background > ink + _INK_GAP
    tone |= chroma > _CHROMA_GAP
    meaningful = cv2.morphologyEx(np.asarray(tone, dtype=np.uint8) * _GRAY_MAX, cv2.MORPH_OPEN,
                                 np.ones((_TONE_OPEN,) * 2, np.uint8))
    close_size = _TONE_OPEN if text_panels else _TONE_CLOSE
    meaningful = cv2.morphologyEx(meaningful, cv2.MORPH_CLOSE, np.ones((close_size,) * 2, np.uint8))
    contours, _ = cv2.findContours(meaningful, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    candidates: list[_Box] = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if (w < _MIN_CANDIDATE_WIDTH or h < _MIN_CANDIDATE_HEIGHT
                or cv2.contourArea(contour) < _MIN_CANDIDATE_AREA
                or w >= width * _MAX_PAGE_WIDTH or h >= height * _MAX_PAGE_HEIGHT):
            continue
        patch = gray[y:y + h, x:x + w]
        local_ink = float(np.percentile(patch, 10))
        interior = (patch > max(ink + _INK_GAP, local_ink + _CHROMA_GAP)) & (patch < paper - _PAPER_GAP)
        interior = cv2.morphologyEx(np.asarray(interior, dtype=np.uint8), cv2.MORPH_OPEN, np.ones((_TONE_OPEN,) * 2, np.uint8))
        dense_panel = np.mean(patch < paper - _PAPER_GAP) > _DENSE_PANEL if text_panels else (
            np.mean((patch > ink + _INK_GAP) & (patch < paper - _PAPER_GAP)) > _DENSE_PANEL)
        if (dense_panel or np.mean(interior) >= _INTERIOR_FRACTION
                or np.mean(chroma[y:y + h, x:x + w] > _CHROMA_GAP) >= _CHROMA_FRACTION):
            candidates.append((x, y, x + w, y + h))

    # Shaded paper can hide the inside edge of a larger printed frame. Use
    # its darker outline to recover cards with a white inset above the caption.
    frame_gap = 60 if text_panels else _FRAME_INK_GAP
    outlines, _ = cv2.findContours(np.asarray(gray < paper - frame_gap, dtype=np.uint8) * _GRAY_MAX,
                                   cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    frames: list[_Box] = []
    cards: list[_Box] = []
    for outline in outlines:
        x, y, w, h = cv2.boundingRect(outline)
        if (text_panels and min(w, h) >= 100 and w < .6 * width and h < .6 * height
                and cv2.contourArea(outline) > .9 * w * h):
            cards.append((x, y, x + w, y + h))
        if (_FRAME_MIN_SIZE[0] <= w <= _FRAME_MAX_SIZE[0] and _FRAME_MIN_SIZE[1] <= h <= _FRAME_MAX_SIZE[1]
                and cv2.contourArea(outline) > _FRAME_COVERAGE * w * h):
            frames.append((x, y, x + w, y + h))
    snapped: list[_Box] = []
    for box in candidates:
        x0, y0, x1, y1 = box
        card = next((frame for frame in cards if abs(frame[0] - x0) <= .05 * (x1 - x0)
                     and abs(frame[2] - x1) <= .05 * (x1 - x0)
                     and min(abs(frame[1] - y0), abs(frame[3] - y1)) <= .06 * (y1 - y0)
                     and 1.2 * (y1 - y0) < frame[3] - frame[1] <= 2.5 * (y1 - y0)), None)
        if card:
            snapped.append(card)
            continue
        options = [frame for frame in frames if _intersection(box, frame) > _FRAME_COVERAGE * _area(box)
                   and _area(box) * _FRAME_MIN_AREA_RATIO < _area(frame) < _area(box) * _FRAME_MAX_AREA_RATIO]
        snapped.append(min(options, key=_area) if options else box)
    retained: list[_Box] = []
    for box in sorted(snapped, key=_area, reverse=True):
        if not any(_intersection(box, prior) >= _DUPLICATE_COVERAGE * _area(box) for prior in retained):
            retained.append(box)
    return [(max(0, x0 - _PADDING), max(0, y0 - _PADDING), min(width, x1 + _PADDING), min(height, y1 + _PADDING))
            for x0, y0, x1, y1 in sorted(retained, key=lambda box: (box[1], box[0]))]


def _components(mask: NDArray[np.bool_] | _Pixels) -> tuple[NDArray[np.int32], NDArray[np.int32]]:
    """Return 8-connected labels and statistics, including background at index zero."""
    _, labels, stats, _ = cv2.connectedComponentsWithStats(
        np.asarray(mask, dtype=np.uint8), connectivity=8, ltype=cv2.CV_32S
    )
    return cast(NDArray[np.int32], labels), cast(NDArray[np.int32], stats)


def _drawing_components(gray: _Pixels) -> tuple[NDArray[np.int32], NDArray[np.int32]]:
    """Join adjacent strokes within a drawing without spanning word spaces."""
    mask = cv2.morphologyEx(np.asarray(gray < 224, dtype=np.uint8), cv2.MORPH_CLOSE,
                            np.ones((3, 3), np.uint8))
    return _components(np.asarray(mask, dtype=np.uint8))


def _illustrations(gray: _Pixels, cutoff: float) -> list[_Box]:
    """Find connected drawings and grids whose pale cells can split texture crops."""
    height, width = gray.shape
    labels, stats = _drawing_components(gray)
    boxes: list[_Box] = []
    for label in np.flatnonzero((stats[:, 2] >= 145 * cutoff) & (stats[:, 3] >= 145 * cutoff)):
        x, y, w, h, area = map(int, stats[label])
        if (not label or w >= width * _MAX_PAGE_WIDTH or h >= height * _MAX_PAGE_HEIGHT
                or max(w, h) > 4 * min(w, h) or not .12 <= area / (w * h) <= .86):
            continue
        # A simple page frame, arrow or filled panel has few enclosed details.
        component = np.asarray(labels[y:y + h, x:x + w] == label, dtype=np.uint8)
        contours, hierarchy = cv2.findContours(component, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if hierarchy is None:
            continue
        holes = sum(cv2.contourArea(contours[int(i)]) >= 20 for i in np.flatnonzero(hierarchy[0, :, 3] >= 0))
        if holes >= 8 * cutoff:
            boxes.append((max(0, x - 3), max(0, y - 3), min(width, x + w + 3), min(height, y + h + 3)))
    return boxes


def _detect(image: Image.Image, settings: _Settings, *,
            analysis: tuple[_Pixels, _Pixels] | None = None) -> tuple[_Region, ...]:
    """Combine connected drawings, gray texture and chromatic foreground.

    Threshold is a heuristic evidence ratio, not a probability. Lower values
    relax size and texture requirements. Complete diagrams take precedence
    over overlapping fragments. Lettering can stay in the one-bit layer.
    """
    rgb, gray = analysis if analysis is not None else _analysis(image)
    drawings = _illustrations(gray, settings.cutoff) if settings.enabled else []

    def inside_drawing(box: _Box) -> bool:
        minimum = _DRAWING_COVERAGE * _area(box)
        return any(_intersection(box, drawing) >= minimum for drawing in drawings)

    def illustration(box: _Box, score: float | None = None) -> _Region:
        x0, y0, x1, y1 = box
        rect = (x0 / gray.shape[1], y0 / gray.shape[0], x1 / gray.shape[1], y1 / gray.shape[0])
        return _Region(rect, settings.mode, settings.dither, settings.contrast, settings.quality,
                       settings.codec, score, settings.white_point if settings.whiten else 255,
                       enlarge=settings.enlarge, sharpen=settings.sharpen)

    retained = [illustration(box) for box in drawings]
    if settings.enabled:
        background = np.asarray(cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((_TEXTURE_CLOSE,) * 2, np.uint8)), dtype=np.uint8)
        smoothed = cv2.GaussianBlur(background.astype(np.float32), (_TEXTURE_WINDOW,) * 2, 0)
        texture = np.abs(background.astype(np.float32) - smoothed) > _TEXTURE_DELTA
        for box in _candidates(rgb, gray):
            x0, y0, x1, y1 = box
            width, height = x1 - x0, y1 - y0
            if max(width / height, height / width) > _MAX_ASPECT:
                continue
            if inside_drawing(box):
                continue
            margin = min(_TEXTURE_MARGIN, min(width, height) // 5)
            patch = background[y0 + margin:y1 - margin, x0 + margin:x1 - margin]
            textured = float(texture[y0 + margin:y1 - margin, x0 + margin:x1 - margin].mean())
            spread = float(np.percentile(patch, 90) - np.percentile(patch, 10))
            original = gray[y0:y1, x0:x1]
            residual = cv2.absdiff(original, cv2.medianBlur(original, _TEXTURE_CLOSE)) > _GLYPH_RESIDUAL
            components = _components(residual)[1][1:]  # Skip the background row.
            glyphs = ((components[:, 2] >= _GLYPH_MIN_WIDTH) & (components[:, 2] <= _GLYPH_MAX_SIDE)
                      & (components[:, 3] >= _GLYPH_MIN_HEIGHT) & (components[:, 3] <= _GLYPH_MAX_SIDE)
                      & (components[:, 4] >= _GLYPH_MIN_AREA))
            text_fraction = float(components[glyphs, 4].sum() / max(1, components[:, 4].sum()))
            score = min(width * height / _MIN_AREA, min(width, height) / _MIN_SIDE,
                        textured / _MIN_TEXTURE, spread / _MIN_SPREAD)
            if (score >= settings.cutoff and text_fraction < _MAX_TEXT_FRACTION
                    and not chromatic.text_block(rgb[y0:y1, x0:x1], original)):
                retained.append(illustration(box, score))
    cutoff = settings.cutoff if settings.enabled else settings.color_text_threshold
    colors = chromatic.detect(rgb, gray, cutoff)
    if settings.color_text_enabled and settings.color_text_threshold != cutoff:
        colors = [item for item in colors if not item[1]]
        colors.extend(item for item in chromatic.detect(rgb, gray, settings.color_text_threshold) if item[1])
    for box, text_like in colors:
        if inside_drawing(box):
            continue
        region = illustration(box)
        if not text_like:
            if settings.enabled:
                retained.append(region)
            continue
        if not settings.color_text_enabled:
            continue
        follows = settings.color_text_mode is _ColorTextMode.FOLLOW
        region = replace(region, color_text=settings.color_text_mode, white_point=255,
                         enlarge=follows and settings.enlarge, sharpen=settings.sharpen if follows else 0)
        if settings.color_text_mode in (_ColorTextMode.COLOR4, _ColorTextMode.COLOR8):
            region = replace(region, mode=_Mode(settings.color_text_mode.value),
                             contrast=settings.color_text_contrast, codec=_Codec.FLATE, dither=_Dither.NONE)
        if settings.color_text_mode is not _ColorTextMode.BINARY and settings.color_text_whiten:
            region = replace(region, white_point=settings.color_text_white_point, codec=_Codec.FLATE)
        retained.append(region)
    # Contained fragments add PDF overhead and can paint quantized letters over
    # a larger illustration. Preserve the containing crop's complete appearance.
    unique: list[tuple[_Box, _Region]] = []
    size = (gray.shape[1], gray.shape[0])
    for region in sorted(retained, key=lambda item: _area(_pixel_box(item.rect, size)), reverse=True):
        box = _pixel_box(region.rect, size)
        if not any(_intersection(box, other) >= _DUPLICATE_COVERAGE * _area(box) for other, _ in unique):
            unique.append((box, region))
    return tuple(region for _, region in unique)


def _denoise(binary: Image.Image, dpi: int, settings: _Settings) -> Image.Image:
    """Remove only isolated tiny ink components; retain nearby punctuation/strokes.

    Area and exclusion distance scale from 240 DPI. Neighbor checks use the
    original mask, so deletion cannot cascade through dots or dotted lines.
    Returns an owned 1-bit image and leaves the input unchanged.
    """
    ink = np.asarray(~np.asarray(binary.convert("1")), dtype=np.uint8)
    labels, stats = _components(ink)
    scale = dpi / _REFERENCE_DPI
    max_area = max(1, round(settings.denoise_area * scale * scale))
    distance = max(1, round(settings.denoise_distance * scale))
    max_side = max(1, math.ceil(math.sqrt(settings.denoise_area) * scale))
    remove = np.zeros(len(stats), dtype=np.bool_)
    for label in np.flatnonzero((stats[:, 4] <= max_area) & (stats[:, 2] <= max_side) & (stats[:, 3] <= max_side)):
        if label == 0:
            continue
        x, y, w, h, _ = stats[label]
        nearby = labels[max(0, y - distance):y + h + distance, max(0, x - distance):x + w + distance]
        remove[label] = not np.any((nearby != 0) & (nearby != label))
    white = (ink == 0) | remove[labels]
    return Image.fromarray(white)


def _header_height(patch: _Pixels) -> int:
    """Separate a dark heading joined to a much lighter table by rules or shading."""
    height, width = patch.shape
    limit = min(height // 2, width // _PANEL_MIN_ASPECT)
    if limit < _MIN_CANDIDATE_HEIGHT:
        return height
    # A small tilt spreads the transition over several rows. Include both
    # edges in the crop so the original outline survives normalization.
    margin = _PADDING + round(width * .01)
    coverage = np.mean(patch[:limit + margin] < _PANEL_DARK_FILL, axis=1)
    rows = np.flatnonzero(coverage > _DENSE_PANEL)
    if not rows.size or rows[0] > margin:
        return height
    start = int(rows[0])
    gaps = np.flatnonzero(coverage[start:] < .5)
    if not gaps.size or gaps[0] < _MIN_CANDIDATE_HEIGHT - 2 * _PADDING:
        return height
    end = start + int(gaps[0])
    tail = coverage[end:end + margin]
    if end > limit or np.mean(tail) >= .35:
        return height
    # Stop just beyond the transition. Extra rows could otherwise take in
    # the first line of body text on a wide, nearly level table.
    return end + int(np.argmax(tail < .35)) + _TABLE_BORDER


def _compact_glyphs(stats: NDArray[np.int32]) -> NDArray[np.bool_]:
    """Exclude long dividers, hollow outlines and isolated flecks."""
    widths, heights, areas = stats[:, 2:5].T
    longer = np.maximum(widths, heights)
    return ((widths >= _GLYPH_MIN_WIDTH) & (heights >= _GLYPH_MIN_HEIGHT)
            & (longer <= _PANEL_MAX_GLYPH_SIDE) & (longer <= 3 * np.minimum(widths, heights))
            & (areas >= .2 * widths * heights))


def _table_body(patch: _Pixels) -> bool:
    """Require a ruled grid and repeated text before separating it from artwork."""
    if min(patch.shape) < _MIN_SIDE:
        return False
    strokes = cv2.morphologyEx(patch, cv2.MORPH_BLACKHAT, np.ones((_STROKE_CLOSE,) * 2, np.uint8))
    ink = np.asarray(strokes > _PANEL_FLAT_SPREAD, dtype=np.uint8)
    # Pool across each rule to tolerate a slight tilt in a scanned page.
    for axis, shape in ((0, (1, 7)), (1, (7, 1))):
        long = cv2.dilate(ink, np.ones(shape, np.uint8)).mean(axis=axis) > .85
        if np.count_nonzero(long[1:] & ~long[:-1]) < 2:
            return False
    stats = _components(ink)[1][1:]
    glyphs = _compact_glyphs(stats)
    areas = stats[:, 4]
    return bool(np.count_nonzero(glyphs) >= 8 and areas[glyphs].sum() > .3 * areas.sum())


@dataclass(frozen=True)
class _PanelInk:
    reliable: bool
    reversed: bool
    pale: bool


def _monochrome(color: _Pixels) -> bool:
    return bool(np.mean(color.max(axis=2) - color.min(axis=2) > 35) <= _CHROMA_FRACTION)


def _panel_ink(patch: _Pixels, threshold: float) -> _PanelInk | None:
    """Classify local strokes independently of page position and nearby cards."""
    background, difference, bright, dark = shaded.signal(patch)
    support = background < _GRAY_MAX - _PAPER_GAP
    inset = np.ones((_TABLE_BORDER * 2 + 1,) * 2, np.uint8)
    support = cv2.erode(np.asarray(support, dtype=np.uint8), inset) > 0
    support[:_TABLE_BORDER] = support[-_TABLE_BORDER:] = False
    support[:, :_TABLE_BORDER] = support[:, -_TABLE_BORDER:] = False
    if float(np.mean(support)) < min(.9, _PANEL_MIN_COVERAGE * threshold / .8):
        return None
    tones = background[support]
    narrow = max(patch.shape) >= _PANEL_MIN_ASPECT * min(patch.shape)
    low, tone, high = np.percentile(tones, (25, 50, 75) if narrow else (10, 50, 90))
    flat = high - low < _PANEL_FLAT_SPREAD
    bar = narrow and flat and tone < _PANEL_DARK_FILL
    if bar:
        # A local median rises inside dense white glyphs. Measure strokes
        # against the strip's fill instead, excluding its transition to paper.
        difference += background
        difference -= float(tone)
        support &= np.abs(background.astype(np.float32) - float(tone)) < _PANEL_FLAT_SPREAD
    residual = (np.abs(difference) > (_TABLE_STROKE * 2 if bar else _TABLE_STROKE)) & support
    labels, stats = _components(residual)
    glyphs = ((stats[:, 2] >= 2) & (stats[:, 3] >= 3)
              & (np.minimum(stats[:, 2], stats[:, 3]) <= _PANEL_MAX_GLYPH_SIDE)
              & (np.maximum(stats[:, 2], stats[:, 3]) <= _PANEL_MAX_GLYPH_EXTENT)
              & (stats[:, 4] >= _PANEL_MIN_GLYPH_AREA))
    glyphs[0] = False
    total = int(np.count_nonzero(residual))
    if not flat and total > .5 * tones.size:
        return None
    if bar:
        widths, heights = stats[:, 2:4].T
        longer = np.maximum(widths, heights)
        rules = (longer >= min(patch.shape) * .5) & (longer > 5 * np.minimum(widths, heights))
        rules[0] = False
        glyphs &= ~rules
        total -= int(stats[rules, 4].sum())
    text_fraction = float(stats[glyphs, 4].sum() / max(1, total))
    if np.count_nonzero(glyphs) < _PANEL_MIN_GLYPHS:
        return None
    # White dividers can join into one large component around small glyphs.
    # Allow that component only on panels dominated by light strokes.
    required = min(.95, _PANEL_TEXT_FRACTION * threshold / .8)
    if text_fraction < required and (text_fraction < .7 * required or
                                     np.mean(difference[residual] > 0) < .9):
        return None
    # Normalize by shaded support so a panel's edge against white paper is
    # not mistaken for illustration texture (especially narrow/round labels).
    weights = cv2.GaussianBlur(support.astype(np.float32), (_TEXTURE_WINDOW,) * 2, 0)
    smooth = cv2.GaussianBlur(background.astype(np.float32) * support, (_TEXTURE_WINDOW,) * 2, 0)
    smooth /= np.maximum(weights, np.finfo(np.float32).eps)
    smooth_fraction = float(np.mean(np.abs(background.astype(np.float32) - smooth)[support] < _PANEL_BACKGROUND_DELTA))
    if smooth_fraction < _PANEL_SMOOTH_FRACTION:
        return None
    glyph_mask = glyphs[labels]
    ambiguous = np.maximum(bright, dark) < _PANEL_POLARITY_RATIO * np.minimum(bright, dark)
    reliable = (text_fraction >= _PANEL_RELIABLE_FRACTION
                and float(np.mean(ambiguous[glyph_mask])) < _PANEL_AMBIGUOUS_FRACTION)
    reversed_text = (flat and float(bright[glyph_mask].sum())
                     > _PANEL_POLARITY_RATIO * float(dark[glyph_mask].sum()))
    compact = glyphs & _compact_glyphs(stats)
    if bar and compact.any() and np.mean(difference[glyph_mask] > 0) > .95:
        reversed_text = True
        reliable = text_fraction >= _PANEL_RELIABLE_FRACTION
    if not reversed_text:
        # Lines along a drawing and small patches of grain also produce
        # residuals. Require substantial, compact strokes inside the fill.
        interior = cv2.erode(support.astype(np.uint8), inset) > 0
        if np.count_nonzero(compact[labels] & interior) < required * total:
            return None
    return _PanelInk(bool(reliable), bool(reversed_text), bool(not reversed_text and tone >= 175))


def _reversed_labels(rgb: _Pixels, gray: _Pixels, threshold: float) -> list[_Box]:
    """Find short, possibly rotated labels whose white glyphs break up the fill."""
    # Fill enclosed glyphs only in the detection mask. A wider closing
    # kernel would also join adjacent labels and attach arrowheads.
    mask = cv2.threshold(gray, _LABEL_FILL_LIMIT, 255, cv2.THRESH_BINARY_INV)[1]
    cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), dst=mask)
    contours, hierarchy = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return []
    holes = (contours[int(i)] for i in np.flatnonzero(hierarchy[0, :, 3] >= 0))
    small = [c for c in holes if max(cv2.boundingRect(c)[2:]) <= _PANEL_MAX_GLYPH_SIDE]
    if small:
        cv2.fillPoly(mask, small, _GRAY_MAX)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_STROKE_CLOSE,) * 2)
    cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, dst=mask)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    height, width = gray.shape
    inset = np.ones((2 * _TABLE_BORDER + 1,) * 2, np.uint8)
    required = _LABEL_MIN_STROKE_FRACTION * threshold / .8
    boxes: list[_Box] = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < _MIN_CANDIDATE_AREA:
            continue
        _, sides, _ = cv2.minAreaRect(contour)
        short, long = sorted(sides)
        if (short < _MIN_CANDIDATE_HEIGHT or not 1.5 * short <= long <= _PANEL_MAX_GLYPH_EXTENT
                or area < _LABEL_MIN_RECTANGULARITY * short * long):
            continue
        x, y, w, h = cv2.boundingRect(contour)
        if not _monochrome(rgb[y:y + h, x:x + w]):
            continue
        # Measure only inside the tilted label. The surrounding paper and
        # connecting arrows have the same tones as the lettering and fill.
        patch = gray[y:y + h, x:x + w]
        inside = np.zeros_like(patch)
        cv2.drawContours(inside, [cv2.convexHull(contour)], -1, 1, cv2.FILLED, offset=(-x, -y))
        cv2.erode(inside, inset, dst=inside, borderType=cv2.BORDER_CONSTANT, borderValue=0)
        core = inside != 0
        tones = patch[core]
        if not tones.size:
            continue
        low, tone, median = np.percentile(tones, (5, 25, 50))
        if tone > _PANEL_DARK_FILL or median - low > _PANEL_FLAT_SPREAD:
            continue
        strokes = core & (patch > tone + 2 * _PANEL_FLAT_SPREAD)
        stats = _components(strokes)[1][1:]
        glyphs = _compact_glyphs(stats)
        if np.count_nonzero(glyphs) >= 2 and stats[glyphs, 4].sum() >= required * tones.size:
            boxes.append((max(0, x - _PADDING), max(0, y - _PADDING),
                          min(width, x + w + _PADDING), min(height, y + h + _PADDING)))
    return boxes


def _text_panels(image: Image.Image, threshold: float = .8, *,
                 analysis: tuple[_Pixels, _Pixels] | None = None) -> tuple[_Panel, ...]:
    """Find shaded text, including rotated labels, independently of illustration scores.

    Text evidence uses small connected strokes on a locally smooth background;
    frames and large tonal boundaries are excluded from the glyph count. This is
    a conservative image heuristic, not OCR. Ambiguous shadows/embossing are marked
    for crop protection instead of being silently forced into one polarity.
    """
    rgb, gray = analysis if analysis is not None else _analysis(image)
    height, width = gray.shape
    labels = _reversed_labels(rgb, gray, threshold)
    panels = [_Panel((x / width, y / height, right / width, bottom / height), reliable=True, reversed=True)
              for x, y, right, bottom in labels]
    pale: list[tuple[int, _Box]] = []
    for box in _candidates(rgb, gray, text_panels=True):
        overlap = _FRAME_COVERAGE * _area(box)
        if any(_intersection(box, label) >= overlap for label in labels):
            continue
        x0, y0, x1, bottom = box
        y1 = y0 + _header_height(gray[y0:bottom, x0:x1])
        ink = None
        if y1 < bottom and _monochrome(rgb[y0:y1, x0:x1]):
            ink = _panel_ink(gray[y0:y1, x0:x1], threshold)
        # Only a confirmed reversed heading can split a larger candidate.
        if ink is None or not ink.reversed or not ink.reliable:
            y1 = bottom
            if not _monochrome(rgb[y0:y1, x0:x1]):
                continue
            ink = _panel_ink(gray[y0:y1, x0:x1], threshold)
            if ink is None:
                continue
        if ink.pale:
            pale.append((len(panels), (x0, y0, x1, y1)))
        panels.append(_Panel((x0 / width, y0 / height, x1 / width, y1 / height), ink.reliable, ink.reversed))
        if (y1 < bottom and _table_body(gray[y1:bottom, x0:x1])
                and _monochrome(rgb[y1:bottom, x0:x1])):
            panels.append(_Panel((x0 / width, y1 / height, x1 / width, bottom / height), True, False))
    # Repeated cards in a row or column share the same artwork and paper.
    # Require an independently reliable match before promoting an uncertain card.
    peers = [bounds for i, bounds in pale if panels[i].reliable]
    for i, (x0, y0, x1, y1) in pale:
        if panels[i].reliable:
            continue
        w, h = x1 - x0, y1 - y0
        if any(abs(b - y0) <= .08 * h or abs(a - x0) <= .08 * w
               for a, b, c, d in peers if abs(c - a - w) <= .1 * w and abs(d - b - h) <= .1 * h):
            panels[i] = replace(panels[i], reliable=True)
    return tuple(panels)


def _shaded_region(panel: _Panel, settings: _Settings) -> _Region:
    """Resolve a panel without inheriting any picture or color-lettering options."""
    mode = settings.shaded_mode if panel.reliable else settings.shaded_fallback
    depth = _Mode.TEXT if mode.binary else _Mode(mode.value)
    return _Region(panel.rect, mode=depth, codec=_Codec.FLATE, shaded_mode=mode,
                   reversed=panel.reversed, uncertain=not panel.reliable,
                   contrast=1.0 if mode == shaded.Mode.KEEP else settings.shaded_contrast,
                   stroke=settings.shaded_stroke, rules=settings.shaded_rules)


def _card_pictures(gray: _Pixels, card: _Region, heading: _Region, cutoff: float) -> tuple[_Region, ...]:
    """Separate artwork from nearby prose when the title and frame join both."""
    height, width = gray.shape
    left, _, right, bottom = _pixel_box(card.rect, (width, height))
    top = _pixel_box(heading.rect, (width, height))[3]
    inset = 2 * _TABLE_BORDER + 1
    patch = gray[top:bottom - inset, left + inset:right - inset]
    if min(patch.shape) < _MIN_CANDIDATE_WIDTH:
        return (card,)
    stats = _drawing_components(patch)[1][1:]
    x, y, w, h, area = stats.T
    large = ((np.maximum(w, h) >= _MIN_SIDE * cutoff) & (np.minimum(w, h) >= _MIN_SIDE * cutoff / 2)
             & (area >= .1 * w * h))
    if not large.any():
        return (card,)
    # A chart with its own labels should remain intact. Require a separate
    # block of lettering outside the proposed illustration bounds.
    letters = _compact_glyphs(stats)
    pictures: list[_Region] = []
    for a, b, dx, dy, _ in stats[large].tolist():
        letters &= (x + w <= a) | (x >= a + dx) | (y + h <= b) | (y >= b + dy)
        x0, y0 = left + inset + a, top + b
        rect = ((x0 - _PADDING) / width, max(top, y0 - _PADDING) / height,
                (x0 + dx + _PADDING) / width, (y0 + dy + _PADDING) / height)
        pictures.append(replace(card, rect=rect))
    return tuple(pictures) if np.count_nonzero(letters) >= 8 else (card,)


def _resolve(image: Image.Image, settings: _Settings) -> tuple[_Region, ...]:
    """Give shaded cards priority over connected arrows and preserve enclosing artwork."""
    if not (settings.enabled or settings.color_text_enabled or settings.clean_background):
        return ()
    analysis = _analysis(image)
    boxes = _detect(image, settings, analysis=analysis) if settings.enabled or settings.color_text_enabled else ()
    if not settings.clean_background:
        return boxes
    candidates = _text_panels(image, settings.shaded_threshold, analysis=analysis)
    if not candidates:
        return boxes
    pictures = [_pixel_box(box.rect, image.size) for box in boxes if not box.color_text]
    panels: list[tuple[_Box, _Region]] = []
    for panel in sorted(candidates, key=lambda p: _area(_pixel_box(p.rect, image.size)), reverse=True):
        bounds = _pixel_box(panel.rect, image.size)
        if any(_intersection(bounds, other) >= .8 * _area(bounds) for other, _ in panels):
            continue
        # Small cells inside a larger chart are part of the chart. A reversed
        # badge with its own lettering can still be treated independently.
        if not panel.reversed and any(_area(other) > 4 * _area(bounds)
                and _intersection(bounds, other) >= .9 * _area(bounds) for other in pictures):
            continue
        panels.append((bounds, _shaded_region(panel, settings)))

    def retained(region: _Region) -> tuple[_Region, ...]:
        box = _pixel_box(region.rect, image.size)
        area = _area(box)
        heading = None
        for bounds, text in panels:
            overlap = _intersection(bounds, box)
            if overlap < .6 * min(area, _area(bounds)):
                continue
            # Keep a much larger diagram around an inset. The text is drawn last.
            if area < 4 * _area(bounds) or overlap < .95 * _area(bounds):
                return ()
            if (not region.color_text and text.reversed and not text.uncertain
                    and bounds[2] - bounds[0] >= .9 * (box[2] - box[0])
                    and abs(bounds[1] - box[1]) <= .05 * (box[3] - box[1])):
                heading = text
        if heading is not None:
            return _card_pictures(analysis[1], region, heading, settings.cutoff)
        return (region,)

    return tuple(item for region in boxes for item in retained(region)) + tuple(region for _, region in panels)


def _ordered_values(size: tuple[int, int]) -> NDArray[np.float32]:
    matrix = np.array([[0, 2], [3, 1]], dtype=np.float32)
    for _ in range(2):
        matrix = np.block([[4 * matrix, 4 * matrix + 2], [4 * matrix + 3, 4 * matrix + 1]])
    tile = np.asarray((matrix + .5) / matrix.size - .5, dtype=np.float32)
    width, height = size
    return np.tile(tile, ((height + 7) // 8, (width + 7) // 8))[:height, :width]


def _quantize(image: Image.Image, bits: int, color: bool, dither: _Dither,
              *, preserve_white: bool = False) -> tuple[_Pixels, bytes | None]:
    """Return indices and optional RGB palette; gray samples use uniform levels."""
    levels = 1 << bits
    with image.convert("RGB" if color else "L") as original:
        if not color and dither is not _Dither.DIFFUSION:
            values = np.asarray(original, dtype=np.float32) * ((levels - 1) / _GRAY_MAX)
            if dither is _Dither.ORDERED:
                values = values + _ordered_values(original.size)
            return np.floor(values + .5).clip(0, levels - 1).astype(np.uint8), None
        with original.convert("RGB") as rgb:
            white_pixels = np.all(np.asarray(rgb) == 255, axis=2) if preserve_white else None
            white_index = None if color else levels - 1
            if color:
                palette_image = rgb.quantize(colors=levels, method=Image.Quantize.MEDIANCUT,
                                             dither=Image.Dither.NONE)
                palette = bytes((palette_image.getpalette() or [])[:levels * 3])
                if white_pixels is not None and white_pixels.any():
                    # Median cut can average pure white with near-white pixels.
                    # Reserve the lightest entry so cleaned paper stays exact.
                    entries = np.frombuffer(palette, dtype=np.uint8).reshape(-1, 3).copy()
                    white_index = int(np.argmax(entries.astype(np.int16).sum(axis=1)))
                    entries[white_index] = 255
                    palette = entries.tobytes()
            else:
                palette = bytes(channel for value in np.linspace(0, _GRAY_MAX, levels, dtype=np.uint8)
                                for channel in (int(value),) * 3)
                palette_image = Image.new("P", (1, 1))
            # Pad unused entries with the last valid color, not black/new colors.
            palette_image.putpalette(palette + palette[-3:] * (256 - levels))
            with palette_image:
                if dither is _Dither.ORDERED:
                    perturbed = np.asarray(rgb, dtype=np.float32) + _ordered_values(rgb.size)[:, :, None] * (_GRAY_MAX / (levels - 1))
                    prepared = Image.fromarray(np.rint(perturbed).clip(0, _GRAY_MAX).astype(np.uint8))
                else:
                    prepared = rgb.copy()
                with prepared:
                    pillow_dither = Image.Dither.FLOYDSTEINBERG if dither is _Dither.DIFFUSION else Image.Dither.NONE
                    with prepared.quantize(palette=palette_image, dither=pillow_dither) as quantized:
                        indices = np.minimum(np.asarray(quantized), levels - 1).astype(np.uint8)
                        if white_pixels is not None and white_index is not None:
                            indices[white_pixels] = white_index
                return indices, palette if color else None


def _pack(indices: _Pixels, bits: int) -> _Pixels:
    """Pack each row independently, high bits first; pad odd widths with zero."""
    count = 8 // bits
    padded = np.pad(indices, ((0, 0), (0, (-indices.shape[1]) % count)))
    packed = np.zeros((len(indices), padded.shape[1] // count), dtype=np.uint8)
    for offset in range(count):
        np.bitwise_or(packed, padded[:, offset::count] << (8 - bits * (offset + 1)), out=packed)
    return packed


def _deflate(rows: _Pixels) -> tuple[bytes, bool]:
    """Choose smallest raw, fixed PNG filter, or adaptive-row Deflate payload.

    All filters operate on packed bytes (one byte stride for sub-byte images).
    Trying several predictors changes compressed size, never decoded samples.
    """
    values = rows.astype(np.int16)
    left, above, diagonal = (np.zeros_like(values) for _ in range(3))
    left[:, 1:] = values[:, :-1]
    above[1:] = values[:-1]
    diagonal[1:, 1:] = values[:-1, :-1]
    estimate = left + above - diagonal
    pa, pb, pc = np.abs(estimate - left), np.abs(estimate - above), np.abs(estimate - diagonal)
    paeth = np.where((pa <= pb) & (pa <= pc), left, np.where(pb <= pc, above, diagonal))
    filters = [rows, (values - left).astype(np.uint8), (values - above).astype(np.uint8),
               (values - (left + above) // 2).astype(np.uint8), (values - paeth).astype(np.uint8)]
    best, predicted = zlib.compress(rows.tobytes(), _DEFLATE_LEVEL), False
    costs: list[NDArray[np.int64]] = []
    for number, residual in enumerate(filters):
        signed = residual.astype(np.int16)
        costs.append(np.minimum(signed, 256 - signed).sum(axis=1, dtype=np.int64))
        encoded = np.concatenate((np.full((len(rows), 1), number, np.uint8), residual), axis=1)
        compressed = zlib.compress(encoded.tobytes(), _DEFLATE_LEVEL)
        if len(compressed) < len(best):
            best, predicted = compressed, True
    choices = np.argmin(np.stack(costs), axis=0).astype(np.uint8)
    adaptive = np.stack(filters)[choices, np.arange(len(rows))]
    encoded = np.concatenate((choices[:, None], adaptive), axis=1)
    compressed = zlib.compress(encoded.tobytes(), _DEFLATE_LEVEL)
    return (compressed, True) if len(compressed) < len(best) else (best, predicted)


def _encode_crop(crop: Image.Image, box: _Box, region: _Region,
                 encode_binary: Callable[[Image.Image], ImageStream] = encode_bitonal, *,
                 optimize: bool = True) -> _Layer:
    """Encode one crop without touching PDF APIs; never JPEG-encode reduced bits."""
    rgb = np.asarray(crop.convert("RGB"))
    gray = (region.mode is _Mode.GRAY8
            or (np.array_equal(rgb[:, :, 0], rgb[:, :, 1]) and np.array_equal(rgb[:, :, 0], rgb[:, :, 2])))
    prepared = crop.convert("L" if gray else "RGB")
    try:
        if region.white_point < 255:
            # All source RGB channels must reach the white point. Luminance
            # alone would also erase bright saturated yellow/blue strokes.
            values = np.array(prepared)
            values[rgb.min(axis=2) >= region.white_point] = 255
            prepared.close()
            prepared = Image.fromarray(values)
        if region.contrast != 1:
            enhanced = ImageEnhance.Contrast(prepared).enhance(region.contrast)
            prepared.close()
            prepared = enhanced
        if region.mode in (_Mode.KEEP, _Mode.GRAY8):
            colorspace = "/DeviceGray" if gray else "/DeviceRGB"
            if region.codec is _Codec.JPEG:
                with io.BytesIO() as stream:
                    prepared.save(stream, "JPEG", quality=region.quality, optimize=True, subsampling=0)
                    return _Layer(box, crop.width, crop.height, 8, colorspace, ImageStream(stream.getvalue(), "/DCTDecode"))
            return _Layer(box, crop.width, crop.height, 8, colorspace,
                          ImageStream(zlib.compress(prepared.tobytes(), _DEFLATE_LEVEL), "/FlateDecode"))
        if region.mode in (_Mode.TEXT, _Mode.TEXT_INVERT):
            with prepared.convert("L") as gray_image:
                gray_values = np.asarray(gray_image, dtype=np.uint8)
                if region.mode is _Mode.TEXT_INVERT:
                    gray_values = np.asarray(_GRAY_MAX - gray_values, dtype=np.uint8)
                thresholded = shaded.mixed(gray_values, np.full_like(gray_values, _GRAY_MAX))
                with Image.fromarray(thresholded).convert("1", dither=Image.Dither.NONE) as binary:
                    return _Layer.binary(binary, box, encode_binary)
        bits = 8 if region.mode is _Mode.COLOR8 else (2 if region.mode in (_Mode.GRAY2, _Mode.COLOR2) else 4)
        indices, palette = _quantize(prepared, bits, region.mode in (_Mode.COLOR2, _Mode.COLOR4, _Mode.COLOR8),
                                     region.dither, preserve_white=region.white_point < 255)
        colorspace = "/DeviceGray" if palette is None else f"[/Indexed /DeviceRGB {(1 << bits) - 1} <{palette.hex()}>]"
        packed = _pack(indices, bits)
        # Interactive previews only need the same decoded pixels. Save operations
        # compare every predictor to minimize the resulting stream.
        data, predictor = _deflate(packed) if optimize else (zlib.compress(packed, 1), False)
        params = f"<< /Predictor 15 /Colors 1 /BitsPerComponent {bits} /Columns {crop.width} >>" if predictor else "null"
        return _Layer(box, crop.width, crop.height, bits, colorspace, ImageStream(data, "/FlateDecode", params))
    finally:
        prepared.close()


def _annotation(image: Image.Image, regions: tuple[_Region, ...]) -> bytes:
    """Encode a small numbered PNG for reviewing bounds; never alter PDF pixels."""
    with image.convert("RGB") as marked:
        marked.thumbnail((_ANNOTATION_WIDTH, _ANNOTATION_WIDTH * 3))
        draw = ImageDraw.Draw(marked)
        for number, region in enumerate(regions, 1):
            box = _pixel_box(region.rect, marked.size)
            color = region.outline
            label = (region.shaded_mode or region.color_text or region.mode).value
            if region.uncertain:
                x0, y0, x1, y1 = box
                for x in range(x0, x1, 10):
                    for y in (y0, y1):
                        draw.line((x, y, min(x + 6, x1), y), fill=color, width=2)
                for y in range(y0, y1, 10):
                    for x in (x0, x1):
                        draw.line((x, y, x, min(y + 6, y1)), fill=color, width=2)
            else:
                draw.rectangle(box, outline=color, width=2)
            draw.text((box[0] + 2, box[1] + 2), f"{number}: {label}", fill=color, stroke_width=1, stroke_fill="white")
        with io.BytesIO() as stream:
            marked.save(stream, "PNG")
            return stream.getvalue()


def _assemble(encoded: _Page) -> bytes:
    """Assemble compressed layers on the main thread; retain actual PDF bit depth."""
    scale = _POINTS_PER_INCH / encoded.dpi
    with pymupdf.open() as document:
        page = document.new_page(width=encoded.base.width * scale, height=encoded.base.height * scale)
        for layer in (encoded.base, *encoded.layers):
            rect = pymupdf.Rect(*(value * scale for value in layer.box))
            xref = Pdf.new_object(document)
            layer.install(document, xref)
            page.insert_image(rect, xref=xref, keep_proportion=False)
        return document.tobytes(garbage=4, deflate=True)


def _identity(source: Path) -> str:
    with source.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _read_config(path: Path | None, source: Path, page_count: int, settings: _Settings) -> dict[int, tuple[_Region, ...]]:
    """Read source-bound overrides; listed pages replace detection, [] disables it.

    Optional page defaults apply before individual region overrides. Unknown
    fields, invalid types/bounds, source mismatches and oversized files fail
    before any rendering. Absent pages use current automatic settings.
    """
    if path is None:
        return {}
    if path.stat().st_size > _MAX_CONFIG_BYTES:
        raise ValueError("Region configuration exceeds 16 MiB.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or set(data) - {"version", "sha256", "page_count", "pages"}
            or data.get("version") != _CONFIG_VERSION or data.get("sha256") != _identity(source)
            or data.get("page_count") != page_count or not isinstance(data.get("pages"), dict)):
        raise ValueError("Invalid region configuration or source SHA-256/page-count mismatch.")
    result: dict[int, tuple[_Region, ...]] = {}
    fields = {"mode", "dither", "contrast", "quality", "codec", "white_point", "color_text", "enlarge", "sharpen",
              "shaded_mode", "reversed", "uncertain", "stroke", "rules"}
    for page_key, page_value in data["pages"].items():
        if not isinstance(page_key, str) or not page_key.isdecimal() or str(int(page_key)) != page_key or not 1 <= int(page_key) <= page_count:
            raise ValueError(f"Invalid physical page number: {page_key}")
        defaults: dict[str, object] = {}
        if isinstance(page_value, dict):
            if set(page_value) - {"defaults", "regions"} or not isinstance(page_value.get("defaults", {}), dict):
                raise ValueError(f"Invalid page configuration: {page_key}")
            defaults = page_value.get("defaults", {})
            page_value = page_value.get("regions")
        if set(defaults) - fields or not isinstance(page_value, list) or len(page_value) > _MAX_REGIONS:
            raise ValueError(f"Invalid regions/defaults on page {page_key}.")
        resolved: list[_Region] = []
        for item in page_value:
            if not isinstance(item, dict) or set(item) - (fields | {"rect", "score"}):
                raise ValueError(f"Invalid region on page {page_key}.")
            bounds = item.get("rect")
            if (not isinstance(bounds, list) or len(bounds) != 4
                    or any(type(value) not in (int, float) or not math.isfinite(value) for value in bounds)
                    or not (0 <= bounds[0] < bounds[2] <= 1 and 0 <= bounds[1] < bounds[3] <= 1)):
                raise ValueError(f"Region bounds must satisfy 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1 (page {page_key}).")
            values = defaults | item
            try:
                quality = values.get("quality", settings.quality)
                contrast = values.get("contrast", settings.contrast)
                white_point = values.get("white_point", 255)
                color_text = _ColorTextMode(values["color_text"]) if "color_text" in values else None
                panel_mode = shaded.Mode(values["shaded_mode"]) if "shaded_mode" in values else None
                if panel_mode and color_text:
                    raise ValueError("A region cannot be both shaded and colored text.")
                if any(type(values.get(key, False)) is not bool for key in ("reversed", "uncertain", "rules")):
                    raise ValueError("Shaded text flags must be boolean.")
                if type(white_point) is not int or not 1 <= white_point <= 255:
                    raise ValueError("White point must be an integer from 1 to 255.")
                if type(quality) is not int or isinstance(contrast, bool) or not isinstance(contrast, (int, float)):
                    raise ValueError("Quality must be an integer and contrast a number.")
                current = replace(settings, mode=_Mode(values.get("mode", settings.mode)),
                    dither=_Dither(values.get("dither", settings.dither)), codec=_Codec(values.get("codec", settings.codec)),
                    quality=quality, contrast=float(contrast), enlarge=values.get("enlarge", settings.enlarge),
                    sharpen=values.get("sharpen", settings.sharpen), shaded_stroke=values.get("stroke", settings.shaded_stroke))
                _validate(current)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Invalid region settings on page {page_key}: {exc}") from exc
            rect = cast(_Rect, tuple(float(v) for v in bounds))
            if panel_mode:
                panel = _Panel(rect, not values.get("uncertain", False), bool(values.get("reversed", False)))
                resolved.append(_shaded_region(panel, replace(current, shaded_mode=panel_mode, shaded_fallback=panel_mode,
                    shaded_rules=values.get("rules", settings.shaded_rules),
                    shaded_contrast=float(contrast) if "contrast" in values else settings.shaded_contrast)))
                continue
            resolved.append(_Region(rect, current.mode,
                                    current.dither, current.contrast, current.quality, current.codec,
                                    white_point=white_point, color_text=color_text,
                                    enlarge=current.enlarge, sharpen=current.sharpen))
        result[int(page_key) - 1] = tuple(resolved)
    return result


def _write_config(path: Path, source: Path, page_count: int, pages: dict[int, tuple[_Region, ...]]) -> None:
    """Exclusively create source-bound resolved overrides; never overwrite files."""
    data = {"version": _CONFIG_VERSION, "sha256": _identity(source), "page_count": page_count,
            "pages": {str(index + 1): [{"rect": region.rect, "mode": region.mode.value,
                "dither": region.dither.value, "contrast": region.contrast, "quality": region.quality,
                "codec": region.codec.value, "score": region.score,
                "white_point": region.white_point, "enlarge": region.enlarge, "sharpen": region.sharpen,
                **({"shaded_mode": region.shaded_mode.value, "uncertain": region.uncertain,
                    "reversed": region.reversed, "stroke": region.stroke, "rules": region.rules}
                   if region.shaded_mode else {}),
                **({"color_text": region.color_text.value} if region.color_text else {})} for region in regions]
                for index, regions in sorted(pages.items())}}
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")
