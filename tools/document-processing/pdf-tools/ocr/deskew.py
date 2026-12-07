"""Estimate scan skew from aligned body text, in displayed-page coordinates."""

from collections.abc import Callable
from dataclasses import dataclass
import math

import cv2
import numpy as np
import pymupdf
from utils import Pdf

from .model import Result
from .text_layout import page_lines


_MIN_SHORT_ROWS = 12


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
    for block in page.get_text("dict", flags=3)["blocks"]:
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
                checkpoint: Callable[[], None], *, short_rows: bool) -> tuple[float, int]:
    """Give prose priority. Short entries must form a sustained, aligned column."""
    supported = []
    for line, axis, angle in candidates:
        checkpoint()
        normal = np.array([-line.direction[1], line.direction[0]])
        neighbors = []
        for other, other_axis, other_angle in candidates:
            delta = other.center - line.center
            gap = float(delta @ normal)
            along = float(delta @ line.direction)
            if (axis != other_axis or abs(angle - other_angle) > 1.5
                    or not .65 * line.height <= other.height <= 1.55 * line.height):
                continue
            if short_rows:
                # Compare entry starts and count distinct rows; adjacent cells cannot vote twice.
                if abs(along - (other.width - line.width)/2) <= line.height:
                    neighbors.append(gap)
            elif (.5 * line.height <= abs(gap) <= 3.8 * line.height
                    and abs(along) <= abs(line.width - other.width)/2 + 3 * line.height):
                supported.append((angle, line.width, axis))
                break
        if short_rows and neighbors:
            rows = [min(neighbors)]
            for offset in sorted(neighbors):
                if offset - rows[-1] >= .5 * line.height:
                    rows.append(offset)
            if len(rows) >= _MIN_SHORT_ROWS and rows[-1] - rows[0] >= .20 * (width if axis else height):
                supported.append((angle, line.width, axis))
    minimum = _MIN_SHORT_ROWS if short_rows else 3
    if len(supported) < minimum:
        return 0., 0
    angles, weights, axes = np.asarray(supported).T
    primary = int(weights[axes == 1].sum() > weights[axes == 0].sum())
    weights, angles = weights[axes == primary], angles[axes == primary]
    median = _median(angles, weights)
    agree = np.abs(angles - median) <= .7
    if agree.sum() < minimum or weights[agree].sum() < .65 * weights.sum():
        return 0., 0
    return _median(angles[agree], weights[agree]), int(agree.sum())


def correction(page: pymupdf.Page, result: Result | None, shift: bool,
               checkpoint: Callable[[], None]) -> tuple[float, pymupdf.Matrix, int]:
    """Return clockwise scan skew, its corrective transform and the supporting line count."""
    width, height = page.rect.width, page.rect.height
    candidates = []
    for line in _body_lines(page, result, checkpoint):
        degrees = math.degrees(math.atan2(line.direction[1], line.direction[0]))
        axis = round(degrees / 90)
        skew = degrees - axis * 90
        if (abs(skew) <= 12 and sum(c.isalnum() for c in line.text) >= 3 and
                line.width >= max(2.5 * line.height, .075 * (height if axis % 2 else width))):
            candidates.append((line, axis % 2, skew))
    if len(candidates) < 3:
        return 0., pymupdf.Matrix(pymupdf.Identity), 0

    # Use pixels only for identifying illustration/grid regions and checking page edges.
    # Angles themselves come exclusively from the OCR or existing text baselines.
    pix = Pdf.render_page(page, dpi=72 * 1500 / max(width, height), max_pixels=2_250_000)
    rgb = np.frombuffer(pix.samples_mv, np.uint8).reshape(pix.height, pix.width, 3)
    foreground = (rgb.min(axis=2) < 244).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(foreground, connectivity=8)
    scale = np.array([width / pix.width, height / pix.height])
    regions = []
    for x, y, w, h, _ in stats[1:]:
        if .10 * pix.width < w and .06 * pix.height < h and w * h < .78 * pix.width * pix.height:
            regions.append(pymupdf.Rect(*(np.array([x, y, x+w, y+h]) * np.tile(scale, 2))))
    for image in page.get_image_info():
        box = pymupdf.Rect(image["bbox"]) * page.rotation_matrix
        if box.get_area() < .70 * width * height:
            regions.append(box)
    candidates = [(line, axis, angle) for line, axis, angle in candidates
                  if not any(pymupdf.Point(*line.center) in r for r in regions)]
    prose = [(line, axis, angle) for line, axis, angle in candidates
             if sum(c.isalnum() for c in line.text) >= 6 and
             line.width >= max(6 * line.height, .18 * (height if axis else width))]
    angle, count = _body_angle(prose, width, height, checkpoint, short_rows=False)
    if not count:
        entries = [(line, axis, angle) for line, axis, angle in candidates
                   if sum(c.isalpha() for c in line.text) >= 3]
        angle, count = _body_angle(entries, width, height, checkpoint, short_rows=True)
    if abs(angle) < .05:
        return 0., pymupdf.Matrix(pymupdf.Identity), count
    matrix = (pymupdf.Matrix(1, 0, 0, 1, -width/2, -height/2) * pymupdf.Matrix(-angle)
              * pymupdf.Matrix(1, 0, 0, 1, width/2, height/2))
    if shift:
        keep = stats[:, cv2.CC_STAT_AREA] >= max(5, round(pix.width*pix.height * .000005))
        keep[0] = False
        # Row extrema suffice for an affine map, including non-text objects and colored ink.
        ink = keep[labels]
        rows = np.flatnonzero(ink.any(axis=1))
        if len(rows):
            starts = ink[rows].argmax(axis=1)
            ends = pix.width - ink[rows, ::-1].argmax(axis=1)
            points = np.concatenate([np.column_stack((x, y)) for x in (starts, ends) for y in (rows, rows+1)]) * scale
            mapped = points @ np.array([[matrix.a, matrix.b], [matrix.c, matrix.d]]) + [matrix.e, matrix.f]
            low = -mapped.min(axis=0)
            high = [width, height] - mapped.max(axis=0)
            dx, dy = np.where(low <= high, np.clip(0., low, high), (low + high)/2)
            matrix *= pymupdf.Matrix(1, 0, 0, 1, dx, dy)
    return angle, matrix, count
