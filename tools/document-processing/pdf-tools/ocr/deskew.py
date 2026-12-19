"""Estimate scan skew from aligned text and repeated borders in displayed-page coordinates."""

from collections.abc import Callable
from dataclasses import dataclass, field
import math
from typing import cast

import cv2
import numpy as np
import pymupdf
from utils import Pdf

from .model import Result, Settings
from .text_layout import page_lines


_MIN_SHORT_ROWS = 12
_MAX_SPARSE_LINES = 6
_MIN_COLUMN_RULES = 5
_PAGE_RULE_WIDTH = .55
_PANEL_RULE_WIDTH = .21


@dataclass(frozen=True)
class _Components:
    labels: np.ndarray
    stats: np.ndarray
    scale: np.ndarray
    gray: np.ndarray


@dataclass
class DeskewAnalysis:
    """Preview-only segments and exclusion rectangles in displayed PDF page units."""

    supporting: list[list[float]] = field(default_factory=list)
    excluded: list[list[float]] = field(default_factory=list)
    estimated_angle: float | None = None


@dataclass(frozen=True)
class BodyLine:
    center: np.ndarray
    direction: np.ndarray
    width: float
    height: float
    text: str


def _body_lines(page: pymupdf.Page, result: Result | None, checkpoint: Callable[[], None]) -> list[BodyLine]:
    if result is not None:
        return [BodyLine(line.start + (line.across + line.down) / 2, line.direction,
                         float(np.linalg.norm(line.across)), line.height, line.text)
                for line in page_lines(result, page.rect.width, page.rect.height, checkpoint)
                if np.mean([t.score for t in line.tokens]) >= .5]
    lines = []
    rotation = page.rotation_matrix
    for block in cast(dict, page.get_text("dict", flags=3))["blocks"]:
        for line in block["lines"]:
            spans = line["spans"]
            if not spans:
                continue
            dx, dy = line["dir"]
            direction = np.array([dx * rotation.a + dy * rotation.c, dx * rotation.b + dy * rotation.d])
            rect = pymupdf.Rect(line["bbox"]) * rotation
            c, s = abs(direction[0]), abs(direction[1])
            width = c * rect.width + s * rect.height
            height = float(np.median([span["size"] for span in spans]))
            if spans[0]["font"] == "OCRAnchors-Regular" and abs(c*c - s*s) > .5:
                # Our font can be scaled differently along each axis. The
                # reported point size then differs from the scan's line height.
                w = (c * rect.width - s * rect.height) / (c*c - s*s)
                h = (c * rect.height - s * rect.width) / (c*c - s*s)
                if w > 0 and h > 0:
                    width, height = float(w), float(h)
            lines.append(BodyLine(np.array([(rect.x0 + rect.x1)/2, (rect.y0 + rect.y1)/2]),
                                  direction, width, height,
                                  "".join(s["text"] for s in spans)))
    return lines


def _median(values: np.ndarray, weights: np.ndarray) -> float:
    order = values.argsort()
    return float(values[order[np.searchsorted(weights[order].cumsum(), weights.sum()/2)]])


def _ink_angle(line: BodyLine, components: _Components) -> float | None:
    """Measure baseline tilt from the ink envelope of a long, well-populated text line."""
    labels, stats, scale = components.labels, components.stats, components.scale
    height = line.height
    if height < 8 * max(scale) or line.width < 10 * height:
        return None
    bins = int(line.width / height)
    dx, dy = line.direction
    extent = (np.abs(line.direction) * line.width / 2 + np.abs([dy, dx]) * height * .55)
    left, top = np.maximum(0, np.floor((line.center - extent) / scale).astype(int))
    right, bottom = np.ceil((line.center + extent) / scale).astype(int)
    patch = labels[top:bottom, left:right]
    rows, cols = np.nonzero(patch)
    if len(rows) < 3 * bins:
        return None
    ids = patch[rows, cols]
    x = (cols + left + .5) * scale[0] - line.center[0]
    y = (rows + top + .5) * scale[1] - line.center[1]
    along, across = dx * x + dy * y, dx * y - dy * x
    # Ignore rules, frames and neighboring lines. Each character-sized band
    # gets one vote regardless of the number of strokes in the glyph.
    inside = ((np.abs(along) < line.width / 2) & (np.abs(across) <= .55 * height)
              & (stats[ids, 2] * scale[0] < 2.5 * height) & (stats[ids, 3] * scale[1] < 2.5 * height))
    band = ((along[inside] / line.width + .5) * bins).astype(int).clip(0, bins - 1)
    low, high = np.full(bins, np.inf), np.full(bins, -np.inf)
    np.minimum.at(low, band, across[inside])
    np.maximum.at(high, band, across[inside])
    occupied = high - low >= height * .52
    if occupied.sum() < .6 * bins:
        return None
    centers = (high[occupied] + low[occupied]) / 2
    positions = np.flatnonzero(occupied) * (line.width / bins)
    # Discard punctuation and outlying glyphs before the final least-squares fit.
    u = positions - positions.mean()
    v = centers - centers.mean()
    keep = np.abs(v - ((u @ v) / (u @ u)) * u) < .10 * height
    if keep.sum() < .5 * bins or np.ptp(u[keep]) < .6 * line.width:
        return None
    u = u[keep] - u[keep].mean()
    return math.degrees(math.atan(float((u @ v[keep]) / (u @ u))))


def _frame_angle(components: _Components, estimate: float, settings: Settings, *, sparse_only: bool) -> float:
    """Check sparse or localized text against independent upper and lower page rules."""
    gray = components.gray
    height, width = gray.shape
    minimum = _PAGE_RULE_WIDTH * width
    if height < 32 or width < 32 or not np.any(components.stats[1:, cv2.CC_STAT_WIDTH] >= minimum):
        return estimate
    detector = cv2.createLineSegmentDetector()
    slopes = []
    for strip in (gray[:height // 4], gray[-(height // 4):]):
        segments = detector.detect(strip)[0]
        if segments is None:
            return estimate
        x0, y0, x1, y1 = segments.reshape(-1, 4).T
        long = np.abs(x1 - x0) >= minimum
        if not long.any():
            return estimate
        angles = np.degrees(np.arctan((y1[long] - y0[long]) / (x1[long] - x0[long])))
        slopes.append(float(np.median(angles)))
    # One header, an isolated table or an oblique illustration is not enough.
    if (abs(slopes[0] - slopes[1]) > settings.deskew_tolerance
            or any(abs(a) > settings.deskew_max_angle or abs(a - estimate) > settings.deskew_tolerance
                   for a in slopes)):
        return estimate
    # When text spans the page, retain its estimate unless the frame bends
    # in opposite directions. Then require text to confirm the net direction.
    average = (slopes[0] + slopes[1]) / 2
    if min(slopes) < 0 < max(slopes):
        if abs(estimate) < settings.deskew_min_angle or estimate * average <= 0:
            return 0.
    elif sparse_only:
        return estimate
    return average


def _distinct_rules(segments: np.ndarray, height: int) -> np.ndarray:
    """Keep one segment per border. The two edges of a stroke share a vote."""
    y = (segments[:, 1] + segments[:, 3]) / 2
    order = y.argsort()
    starts = np.flatnonzero(np.diff(y[order], prepend=-np.inf) > .012 * height)
    # Average endpoints after aligning all segments left to right.
    lines = segments[order]
    backwards = lines[:, 0] > lines[:, 2]
    lines[backwards] = lines[backwards][:, [2, 3, 0, 1]]
    return np.add.reduceat(lines, starts, axis=0) / np.diff(np.append(starts, len(lines)))[:, None]


def _border_angle(components: _Components, settings: Settings,
                  analysis: DeskewAnalysis | None) -> tuple[float, int]:
    """Require a ruled page header and footer or repeated panels in both columns."""
    gray = components.gray
    height, width = gray.shape
    minimum = _PANEL_RULE_WIDTH * width
    if min(height, width) < 32 or not np.any(components.stats[1:, cv2.CC_STAT_WIDTH] >= minimum):
        return 0., 0
    detected = cv2.createLineSegmentDetector().detect(gray)[0]
    if detected is None:
        return 0., 0
    lines = detected.reshape(-1, 4)
    dx = np.abs(lines[:, 2] - lines[:, 0])
    dy = np.abs(lines[:, 3] - lines[:, 1])
    # Decorative diagonals are not evidence of a large scan rotation.
    limit = math.tan(math.radians(min(3., settings.deskew_max_angle)))
    eligible = (dx >= minimum) & (dy <= dx * limit)
    wide = dx >= _PAGE_RULE_WIDTH * width
    if np.count_nonzero(eligible & wide) >= 3:
        rules = _distinct_rules(lines[eligible & wide], height)
        y = (rules[:, 1] + rules[:, 3]) / 2
        if len(rules) < 3 or y[0] > .25 * height or y[-1] < .75 * height:
            return 0., 0
    else:
        # A local table or a single pair of boxes cannot establish the page slope.
        left = np.minimum(lines[:, 0], lines[:, 2])
        right = np.maximum(lines[:, 0], lines[:, 2])
        columns = []
        for side in (right < .55 * width, left > .45 * width):
            selected = lines[eligible & side]
            if len(selected) < _MIN_COLUMN_RULES:
                return 0., 0
            column = _distinct_rules(selected, height)
            if len(column) < _MIN_COLUMN_RULES or np.ptp((column[:, 1] + column[:, 3]) / 2) < .4 * height:
                return 0., 0
            columns.append(column)
        rules = np.concatenate(columns)
    if len(rules) < settings.deskew_min_lines:
        return 0., 0
    # Border-only estimates need tighter agreement than ordinary OCR boxes.
    displayed = rules * np.tile(components.scale, 2)
    angles = np.degrees(np.arctan((displayed[:, 3] - displayed[:, 1]) /
                                  (displayed[:, 2] - displayed[:, 0])))
    estimate = float(np.mean(angles))
    opposed = angles.min() < -settings.deskew_min_angle and angles.max() > settings.deskew_min_angle
    if (np.ptp(angles) > min(.3, settings.deskew_tolerance)
            or np.max(np.abs(angles)) > settings.deskew_max_angle
            or (opposed and abs(estimate) >= settings.deskew_min_angle)):
        return 0., 0
    if analysis is not None:
        analysis.supporting.extend(displayed.tolist())
    return estimate, len(rules)


def _body_angle(candidates: list[tuple[BodyLine, int, float]], width: float, height: float,
                checkpoint: Callable[[], None], settings: Settings, analysis: DeskewAnalysis | None,
                *, short_rows: bool, components: _Components | None = None) -> tuple[float, int]:
    """Give prose priority. Short entries must form a sustained, aligned column."""
    minimum = max(_MIN_SHORT_ROWS, settings.deskew_min_lines) if short_rows else settings.deskew_min_lines
    if len(candidates) < minimum:
        return 0., 0
    # Compare one line against a vector of candidates. Keep memory linear even
    # when including dense tables and allow cancellation between lines.
    xs, ys, widths, heights, axes, angles = np.asarray([
        (line.center[0], line.center[1], line.width, line.height, axis, angle)
        for line, axis, angle in candidates]).T.copy()
    supported = np.zeros(len(candidates), dtype=bool)
    neighbor_tolerance = max(1.5, settings.deskew_tolerance)
    for index, (line, axis, angle) in enumerate(candidates):
        checkpoint()
        dx, dy = line.direction
        h = line.height
        eligible = ((axes == axis) & (np.abs(angles - angle) <= neighbor_tolerance)
                    & (heights >= .65 * h) & (heights <= 1.55 * h))
        x, y = xs - line.center[0], ys - line.center[1]
        gap, along = y * dx - x * dy, x * dx + y * dy
        if not short_rows:
            distance = np.abs(gap)
            supported[index] = np.any(eligible & (distance >= .5 * h) & (distance <= 3.8 * h)
                                      & (np.abs(along) <= np.abs(line.width - widths)/2 + 3 * h))
            continue
        # Compare entry starts and count distinct rows. Adjacent cells cannot vote twice.
        offsets = gap[eligible & (np.abs(along - (widths - line.width)/2) <= h)]
        span = .20 * (width if axis else height)
        if len(offsets) < minimum or np.ptp(offsets) < span:
            continue
        offsets.sort()
        last, count = offsets[0], 1
        for offset in offsets[1:]:
            if offset - last >= .5 * h:
                last, count = offset, count + 1
                if count >= minimum and last - offsets[0] >= span:
                    supported[index] = True
                    break
    if np.count_nonzero(supported) < minimum:
        return 0., 0
    primary = int(widths[supported & (axes == 1)].sum() > widths[supported & (axes == 0)].sum())
    selected = supported & (axes == primary)
    median = _median(angles[selected], widths[selected])
    agree = selected & (np.abs(angles - median) <= settings.deskew_tolerance)
    if agree.sum() < minimum or widths[agree].sum() < (settings.deskew_agreement / 100) * widths[selected].sum():
        return 0., 0
    estimate = _median(angles[agree], widths[agree])
    refinements = []
    for i in np.flatnonzero(agree):
        line = candidates[i][0]
        if analysis is not None:
            half = line.direction * (line.width / 2)
            analysis.supporting.append([*(line.center - half).tolist(), *(line.center + half).tolist()])
        if components is not None and not short_rows:
            checkpoint()
            residual = _ink_angle(line, components)
            if residual is not None:
                measured = angles[i] + residual
                if (abs(measured) <= settings.deskew_max_angle
                        and abs(measured - estimate) <= min(.4, settings.deskew_tolerance)):
                    refinements.append((measured, line.width))
    if len(refinements) >= minimum:
        measured, lengths = np.asarray(refinements).T
        # A weighted median can select one half of a slightly warped page.
        # Prefer the best fit across both halves when the ink supports it.
        if lengths.sum() >= settings.deskew_agreement / 100 * widths[agree].sum():
            estimate = float(np.average(measured, weights=lengths**2))
    if components is not None and not primary and not short_rows:
        localized = np.ptp(ys[agree]) < .2 * height
        captions = widths[agree & (widths < .4 * width)].sum() > .5 * widths[agree].sum()
        sparse = agree.sum() <= _MAX_SPARSE_LINES and abs(estimate) >= settings.deskew_min_angle
        if localized or captions or sparse:
            estimate = _frame_angle(components, estimate, settings, sparse_only=not (localized or captions))
    return estimate, int(agree.sum())


def _components(page: pymupdf.Page) -> _Components:
    """Share bounded foreground labels between region exclusion and clipping reduction."""
    width, height = page.rect.width, page.rect.height
    pix = Pdf.render_page(page, dpi=72 * 1500 / max(width, height), max_pixels=2_250_000, annotations=False)
    rgb = np.frombuffer(pix.samples_mv, np.uint8).reshape(pix.height, pix.width, 3)
    gray = rgb.min(axis=2)
    foreground = (gray < 244).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(foreground, connectivity=8)
    return _Components(np.asarray(labels), np.asarray(stats), np.array([width / pix.width, height / pix.height]), gray)


def _regions(page: pymupdf.Page, labels: np.ndarray, stats: np.ndarray, scale: np.ndarray) -> list[pymupdf.Rect]:
    height, width = labels.shape
    regions = []
    for component, (x, y, w, h, _) in enumerate(stats[1:], 1):
        if not (.10 * width < w and .06 * height < h and w * h < .78 * width * height):
            continue
        # A page rule or box shadow can span most of a page. Only pixels of
        # this component inside the frame count, not the text or tables it surrounds.
        inset_x, inset_y = w // 5, h // 5
        interior = labels[y + inset_y:y + h - inset_y, x + inset_x:x + w - inset_x]
        if np.any(interior == component):
            regions.append(pymupdf.Rect(*(np.array([x, y, x+w, y+h]) * np.tile(scale, 2))))
    for image in page.get_image_info():
        box = pymupdf.Rect(image["bbox"]) * page.rotation_matrix
        if box.get_area() < .70 * page.rect.get_area():
            regions.append(box)
    return regions


def correction(page: pymupdf.Page, result: Result | None, shift: bool,
               checkpoint: Callable[[], None], *, settings: Settings = Settings(),
               analysis: DeskewAnalysis | None = None) -> tuple[float, pymupdf.Matrix, int]:
    """Return clockwise scan skew, its corrective transform and the supporting line count."""
    width, height = page.rect.width, page.rect.height
    if analysis is not None:
        analysis.supporting.clear()
        analysis.excluded.clear()
        analysis.estimated_angle = None
    candidates = []
    for line in _body_lines(page, result, checkpoint):
        degrees = math.degrees(math.atan2(line.direction[1], line.direction[0]))
        axis = round(degrees / 90)
        skew = degrees - axis * 90
        if (abs(skew) <= settings.deskew_max_angle and sum(c.isalnum() for c in line.text) >= 3 and
                line.width >= max(2.5 * line.height, .075 * (height if axis % 2 else width))):
            candidates.append((line, axis % 2, skew))
    if not candidates:
        return 0., pymupdf.Matrix(pymupdf.Identity), 0

    components = None
    if settings.deskew_exclude_regions:
        components = _components(page)
        regions = _regions(page, components.labels, components.stats, components.scale)
        if analysis is not None:
            analysis.excluded.extend([r.x0, r.y0, r.x1, r.y1] for r in regions)
        if regions:
            candidates = [(line, axis, angle) for line, axis, angle in candidates
                          if not any(pymupdf.Point(*line.center) in r for r in regions)]
    prose = [(line, axis, angle) for line, axis, angle in candidates
             if sum(c.isalnum() for c in line.text) >= 6 and
             line.width >= max(6 * line.height, .18 * (height if axis else width))]
    if components is None and len(prose) >= settings.deskew_min_lines:
        components = _components(page)
    angle, count = _body_angle(prose, width, height, checkpoint, settings, analysis,
                               short_rows=False, components=components)
    if not count:
        entries = [(line, axis, angle) for line, axis, angle in candidates
                   if sum(c.isalpha() for c in line.text) >= 3]
        angle, count = _body_angle(entries, width, height, checkpoint, settings, analysis, short_rows=True)
    # Only use borders on scans with sparse text. A failed agreement vote
    # among many body lines must not hand the decision to a local chart.
    if (not count and len(prose) <= _MAX_SPARSE_LINES
            and any(pymupdf.Rect(im["bbox"]).get_area() >= .70 * width * height for im in page.get_image_info())):
        checkpoint()
        if components is None:
            components = _components(page)
        angle, count = _border_angle(components, settings, analysis)
    if analysis is not None and count:
        analysis.estimated_angle = angle
    if abs(angle) < settings.deskew_min_angle:
        return 0., pymupdf.Matrix(pymupdf.Identity), count
    return angle, rotation_matrix(page, -angle, shift, components), count


def rotation_matrix(page: pymupdf.Page, clockwise: float, shift: bool,
                    components: _Components | None = None) -> pymupdf.Matrix:
    """Apply a clockwise correction in display space, optionally shifting ink into view."""
    if not clockwise:
        return pymupdf.Matrix(pymupdf.Identity)
    width, height = page.rect.width, page.rect.height
    matrix = (pymupdf.Matrix(1, 0, 0, 1, -width/2, -height/2) * pymupdf.Matrix(clockwise)
              * pymupdf.Matrix(1, 0, 0, 1, width/2, height/2))
    if shift:
        components = components if components is not None else _components(page)
        labels, stats, scale = components.labels, components.stats, components.scale
        keep = stats[:, cv2.CC_STAT_AREA] >= max(5, round(labels.size * .000005))
        keep[0] = False
        # Row extrema suffice for an affine map, including non-text objects and colored ink.
        ink = keep[labels]
        rows = np.flatnonzero(ink.any(axis=1))
        if len(rows):
            starts = ink[rows].argmax(axis=1)
            ends = labels.shape[1] - ink[rows, ::-1].argmax(axis=1)
            points = np.concatenate([np.column_stack((x, y)) for x in (starts, ends) for y in (rows, rows+1)]) * scale
            mapped = points @ np.array([[matrix.a, matrix.b], [matrix.c, matrix.d]]) + [matrix.e, matrix.f]
            low = -mapped.min(axis=0)
            high = [width, height] - mapped.max(axis=0)
            dx, dy = np.where(low <= high, np.clip(0., low, high), (low + high)/2)
            matrix *= pymupdf.Matrix(1, 0, 0, 1, dx, dy)
    return matrix
