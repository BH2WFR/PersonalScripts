"""Estimate scan skew from aligned body text, in displayed-page coordinates."""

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
            width = abs(direction[0]) * rect.width + abs(direction[1]) * rect.height
            lines.append(BodyLine(np.array([(rect.x0 + rect.x1)/2, (rect.y0 + rect.y1)/2]),
                                  direction, width, float(np.median([s["size"] for s in spans])),
                                  "".join(s["text"] for s in spans)))
    return lines


def _median(values: np.ndarray, weights: np.ndarray) -> float:
    order = values.argsort()
    return float(values[order[np.searchsorted(weights[order].cumsum(), weights.sum()/2)]])


def _body_angle(candidates: list[tuple[BodyLine, int, float]], width: float, height: float,
                checkpoint: Callable[[], None], settings: Settings, analysis: DeskewAnalysis | None,
                *, short_rows: bool) -> tuple[float, int]:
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
    if analysis is not None:
        for i in np.flatnonzero(agree):
            line = candidates[i][0]
            half = line.direction * (line.width / 2)
            analysis.supporting.append([*(line.center - half).tolist(), *(line.center + half).tolist()])
    return _median(angles[agree], widths[agree]), int(agree.sum())


def _components(page: pymupdf.Page) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Share bounded foreground labels between region exclusion and clipping reduction."""
    width, height = page.rect.width, page.rect.height
    pix = Pdf.render_page(page, dpi=72 * 1500 / max(width, height), max_pixels=2_250_000)
    rgb = np.frombuffer(pix.samples_mv, np.uint8).reshape(pix.height, pix.width, 3)
    foreground = (rgb.min(axis=2) < 244).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(foreground, connectivity=8)
    return np.asarray(labels), np.asarray(stats), np.array([width / pix.width, height / pix.height])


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
    if len(candidates) < settings.deskew_min_lines and (analysis is None or not candidates):
        return 0., pymupdf.Matrix(pymupdf.Identity), 0

    components = None
    if settings.deskew_exclude_regions:
        components = _components(page)
        regions = _regions(page, *components)
        if analysis is not None:
            analysis.excluded.extend([r.x0, r.y0, r.x1, r.y1] for r in regions)
        if regions:
            candidates = [(line, axis, angle) for line, axis, angle in candidates
                          if not any(pymupdf.Point(*line.center) in r for r in regions)]
    prose = [(line, axis, angle) for line, axis, angle in candidates
             if sum(c.isalnum() for c in line.text) >= 6 and
             line.width >= max(6 * line.height, .18 * (height if axis else width))]
    angle, count = _body_angle(prose, width, height, checkpoint, settings, analysis, short_rows=False)
    if not count:
        entries = [(line, axis, angle) for line, axis, angle in candidates
                   if sum(c.isalpha() for c in line.text) >= 3]
        angle, count = _body_angle(entries, width, height, checkpoint, settings, analysis, short_rows=True)
    if analysis is not None and count:
        analysis.estimated_angle = angle
    if abs(angle) < settings.deskew_min_angle:
        return 0., pymupdf.Matrix(pymupdf.Identity), count
    return angle, rotation_matrix(page, -angle, shift, components), count


def rotation_matrix(page: pymupdf.Page, clockwise: float, shift: bool,
                    components: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None) -> pymupdf.Matrix:
    """Apply a clockwise correction in display space, optionally shifting ink into view."""
    if not clockwise:
        return pymupdf.Matrix(pymupdf.Identity)
    width, height = page.rect.width, page.rect.height
    matrix = (pymupdf.Matrix(1, 0, 0, 1, -width/2, -height/2) * pymupdf.Matrix(clockwise)
              * pymupdf.Matrix(1, 0, 0, 1, width/2, height/2))
    if shift:
        labels, stats, scale = components if components is not None else _components(page)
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
