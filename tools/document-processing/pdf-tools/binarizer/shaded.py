"""Local processing for shaded lettering and reversed (light on dark) labels."""

from dataclasses import dataclass
from enum import StrEnum

import cv2
import numpy as np
from numpy.typing import NDArray

type _Pixels = NDArray[np.uint8]
type _Rect = tuple[float, float, float, float]

_GRAY_MAX = 255
_PAPER_GAP = 22
_STROKE_CLOSE = 9
_TEXTURE_CLOSE = 15
_TONE_OPEN = 5
_TABLE_EDGE_LOW = 35
_TABLE_EDGE_HIGH = 100
_TABLE_MEDIAN = 25
_TABLE_POLARITY_WINDOW = 41
_TABLE_NOISE = 12
_TABLE_STROKE = 12
_TABLE_STROKE_RATIO = .35
_TABLE_BORDER = 3
_OUTSIDE_PAPER = 2


class Mode(StrEnum):
    PRESERVE = "preserve"
    BLACK = "black"
    GRAY2 = "gray2"
    GRAY4 = "gray4"
    KEEP = "keep"

    @property
    def binary(self) -> bool:
        """Whether lettering is emitted with one bit per pixel."""
        return self in (Mode.PRESERVE, Mode.BLACK)


@dataclass(frozen=True)
class Panel:
    """Candidate normalized to the input raster before any output scaling."""

    rect: _Rect
    reliable: bool
    reversed: bool


def signal(gray: _Pixels, scale: float = 1.0) -> tuple[_Pixels, NDArray[np.float32], NDArray[np.float32], NDArray[np.float32]]:
    """Estimate local background and signed stroke evidence at page-scaled sizes.

    Scale is output page width / analysis width, not crop width. Median filtering
    follows smooth gradients without choosing an absolute gray-level cutoff.
    Signed evidence is pooled locally, so neighboring cells may have opposite ink.
    """
    median_size = max(3, round(_TABLE_MEDIAN * scale) | 1)
    window = max(3, round(_TABLE_POLARITY_WINDOW * scale) | 1)
    blur_size = max(3, round(3 * scale) | 1)
    cleaned = cv2.GaussianBlur(gray, (blur_size,) * 2, .6 * scale)
    background = np.asarray(cv2.medianBlur(cleaned, median_size), dtype=np.uint8)
    difference = np.asarray(cleaned.astype(np.float32) - background.astype(np.float32), dtype=np.float32)
    bright = np.asarray(cv2.boxFilter(np.maximum(difference - _TABLE_NOISE, 0), -1, (window,) * 2), dtype=np.float32)
    dark = np.asarray(cv2.boxFilter(np.maximum(-difference - _TABLE_NOISE, 0), -1, (window,) * 2), dtype=np.float32)
    return background, difference, bright, dark


def mixed(gray: _Pixels, fallback: _Pixels, scale: float = 1.0, *, rules: bool = True,
          contrast: float = 1.0) -> _Pixels:
    """Remove gradient/mixed-polarity fills while retaining strokes and rules.

    Both bright and dark lettering becomes black on white. Outside the shaded
    support and along the crop boundary, retain the supplied binary fallback so
    circular outlines, connectors and adjacent ordinary text are not erased.
    """
    height, width = gray.shape
    original_edges = cv2.Canny(gray, _TABLE_EDGE_LOW, _TABLE_EDGE_HIGH)
    edges = cv2.dilate(original_edges, np.ones((_TONE_OPEN,) * 2, np.uint8))
    horizontal = cv2.morphologyEx(edges, cv2.MORPH_OPEN, np.ones((1, max(_TEXTURE_CLOSE, width // 4)), np.uint8))
    vertical = cv2.morphologyEx(edges, cv2.MORPH_OPEN, np.ones((max(_TEXTURE_CLOSE, height // 2), 1), np.uint8))
    background, difference, bright, dark = signal(gray, scale)
    stroke_size = max(3, round(_STROKE_CLOSE * scale) | 1)
    local_contrast = cv2.dilate(np.abs(difference), np.ones((stroke_size,) * 2, np.uint8))
    cutoff = np.maximum(_TABLE_STROKE, local_contrast * _TABLE_STROKE_RATIO) / contrast
    ink = np.where(bright > dark, difference > cutoff, difference < -cutoff)
    long_rows = np.count_nonzero(horizontal, axis=1) > width * .6
    long_columns = np.count_nonzero(vertical, axis=0) > height * .8
    if rules:
        ink |= (original_edges > 0) & (long_rows[:, None] | long_columns[None, :])
    border = max(1, round(_TABLE_BORDER * scale))
    result = fallback.copy()
    support = background < _GRAY_MAX - _PAPER_GAP
    support[:border] = support[-border:] = False
    support[:, :border] = support[:, -border:] = False
    result[support] = np.asarray(~ink[support], dtype=np.uint8) * _GRAY_MAX
    return result


def _reverse(gray: _Pixels, scale: float, normalize: bool, rules: bool, contrast: float) -> _Pixels:
    """Separate white strokes from flat dark fill, including non-rectangular labels."""
    blur = cv2.GaussianBlur(gray, (0, 0), max(.4, .38 * scale))
    otsu, _ = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    dark_samples = blur[blur <= otsu]
    lower, median = np.percentile(dark_samples, (25, 50)) if dark_samples.size else (otsu, otsu)
    tone = float(median)
    grain = max(0., tone - float(lower))
    # Otsu includes the surrounding white paper. Limit its influence on fine
    # lettering such as a narrow white crossbar on medium gray.
    cutoff = min(otsu, tone + max((255 - tone) * .36 / contrast, 5 * grain))
    dark = np.asarray(blur <= cutoff, dtype=np.uint8)
    side = max(3, round(6 * scale) | 1)
    kernel = np.ones((side, side), np.uint8)
    # A crop can have less paper around it than the closing radius. Without
    # padding, the fill expands to the image boundary and inverts that margin.
    pad = side // 2 + 1
    padded = cv2.copyMakeBorder(dark, pad, pad, pad, pad, cv2.BORDER_CONSTANT)
    solid = cv2.morphologyEx(padded, cv2.MORPH_CLOSE, kernel)
    solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, kernel)
    solid = solid[pad:-pad, pad:-pad]
    outlines, _ = cv2.findContours(solid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    inside = np.zeros_like(dark)
    for contour in outlines:
        if cv2.contourArea(contour) >= .03 * gray.size:
            cv2.drawContours(inside, [contour], -1, 1, cv2.FILLED)
    if not inside.any():
        return (1 - dark) * 255
    # Closing can bridge tilted labels to nearby arrows. Exclude paper
    # reachable from outside, except on full strips with open dividers.
    if normalize and cv2.countNonZero(inside) < .8 * inside.size:
        cv2.floodFill(padded, None, (0, 0), _OUTSIDE_PAPER)
        inside[padded[pad:-pad, pad:-pad] == _OUTSIDE_PAPER] = 0
    core = cv2.erode(inside, kernel)
    # In bold reversed print a low threshold bridges adjacent strokes. Raise
    # it only where light ink is dense, keeping fine dividers and faint marks.
    _, strong = cv2.threshold(blur, tone + .55 * (255 - tone), 255, cv2.THRESH_BINARY)
    density = cv2.blur(strong, (side, side))
    dense = (density > .36 * 255) & (core != 0)
    local = tone + (255 - tone) * np.minimum(density[dense] / 255, .65) / contrast
    dark[dense] = blur[dense] <= np.maximum(cutoff, local)
    if rules and tone > 55:
        # Only long, straight dark lines qualify. JPEG grain and halos around
        # individual white glyphs must not become new white strokes.
        lines = np.asarray((blur < tone - max(15, 4 * grain)) & (core != 0), dtype=np.uint8)
        length = max(12, round(min(gray.shape) * .23), round(18 * scale))
        segments = cv2.HoughLinesP(lines, 1, np.pi / 360, max(10, length // 2),
                                   minLineLength=length, maxLineGap=max(2, round(3 * scale)))
        if segments is not None:
            for x0, y0, x1, y1 in np.asarray(segments).reshape(-1, 4)[:64]:
                cv2.line(dark, (int(x0), int(y0)), (int(x1), int(y1)), 0, max(1, round(scale)))
    if rules:
        # Table columns change from light lines in the header to dark ones
        # below it. The fill cutoff alone would leave gaps in the crop margin.
        outside = cv2.morphologyEx(blur, cv2.MORPH_BLACKHAT, kernel)
        dark[(inside == 0) & (outside > _TABLE_EDGE_LOW)] = 1
    if normalize:
        dark ^= inside
        if rules:
            border = cv2.erode(inside, np.ones((max(2, round(2 * scale)),) * 2, np.uint8))
            dark[border != inside] = 1
            # Close scan gaps where a vertical rule changes polarity. Only
            # restore runs long enough to be dividers, leaving glyphs alone.
            if gray.shape[1] >= 3 * gray.shape[0]:
                gap = max(3, round(2 * scale) | 1)
                run = max(round(20 * scale), round(.45 * gray.shape[0])) | 1
                joined = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((gap, 1), np.uint8))
                dividers = cv2.morphologyEx(joined, cv2.MORPH_OPEN, np.ones((run, 1), np.uint8),
                                            borderType=cv2.BORDER_CONSTANT, borderValue=0)
                dark |= dividers & (1 - core)
    return (1 - dark) * 255


def _gradient_paper(gray: _Pixels, scale: float, contrast: float, rules: bool) -> _Pixels:
    """Remove varying column shading while retaining dark strokes and fine rules."""
    height, width = gray.shape
    scale = max(1., scale)
    size = (max(1, round(width / scale)), max(1, round(height / scale)))
    blurred = cv2.GaussianBlur(gray, (0, 0), .4 * scale)
    small = cv2.resize(blurred, size, interpolation=cv2.INTER_AREA)
    field = cv2.morphologyEx(small, cv2.MORPH_CLOSE, np.ones((_STROKE_CLOSE,) * 2, np.uint8))
    field = cv2.GaussianBlur(field, (5, 5), 1.2)
    ink = float(np.percentile(small, 1))
    # Work out the local threshold at analysis scale so enlargement does not
    # allocate a full-sized floating point background.
    gap = np.clip((field.astype(np.float32) - ink) * .65, 28, 72) / contrast
    threshold = np.clip(field - gap, ink + 8, 190).astype(np.uint8)
    white = cv2.compare(blurred, cv2.resize(threshold, (width, height)), cv2.CMP_GE)
    if rules:
        detail = cv2.subtract(cv2.resize(field, (width, height)), blurred)
        length = round(28 * scale)
        for shape in ((1, length), (length, 1)):
            line = cv2.morphologyEx(detail, cv2.MORPH_OPEN, np.ones(shape, np.uint8))
            white[line > 20] = 0
    return np.asarray(white, dtype=np.uint8)


def clean(gray: _Pixels, fallback: _Pixels, scale: float, *, reverse: bool, mode: Mode,
          contrast: float, stroke: int, rules: bool) -> _Pixels:
    """Produce black/white samples with local polarity independent of picture settings."""
    light_ink = reverse and mode == Mode.PRESERVE
    if reverse:
        result = _reverse(gray, scale, mode == Mode.BLACK, rules, contrast)
    else:
        # Light, even paper needs a stable threshold. Local edge extraction
        # would hollow out large black characters inside otherwise pale panels.
        tone = float(np.median(gray))
        if tone >= _GRAY_MAX - _PAPER_GAP:
            result = _gradient_paper(gray, scale, contrast, rules)
        elif tone >= 185 and np.mean(gray < 155) < .3:
            threshold = min(190, tone - 55 / contrast)
            result = np.asarray(gray >= threshold, dtype=np.uint8) * 255
        else:
            result = mixed(gray, fallback, scale, rules=rules, contrast=contrast)
    if stroke:
        size = max(2, 1 + round(abs(stroke) * scale))
        kernel = np.ones((size, size), np.uint8)
        grow_dark = (stroke > 0) != light_ink
        result = np.asarray(cv2.erode(result, kernel) if grow_dark else cv2.dilate(result, kernel), dtype=np.uint8)
    return result
