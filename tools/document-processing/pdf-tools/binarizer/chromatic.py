"""Color foreground segmentation at the region detector's 1200-pixel width.

This supplements gray texture detection: saturated lettering and small icons
need no gray texture, and full-page illustrations must not hit its size cap.
Pale paper and chromatic JPEG fringes around neutral ink are excluded. Sparse
frames are split so their enclosing body text can still become one-bit pixels.
The text-like classification is geometric/color evidence, not OCR.
"""

import cv2
import numpy as np
from numpy.typing import NDArray

type Pixels = NDArray[np.uint8]
type Box = tuple[int, int, int, int]


def _split(mask: Pixels, depth: int = 0) -> list[Box]:
    """Bound recursion and cut long sparse networks into compact crop boxes."""
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return []
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    patch = mask[y0:y1, x0:x1]
    height, width = patch.shape
    density = float(patch.mean())
    if (density >= .24 or width * height < 8000 or min(width, height) < 14
            or depth >= 8 or (max(width, height) < 350 and density >= .06)):
        return [(x0, y0, x1, y1)]
    if depth == 0:
        horizontal = np.asarray(cv2.morphologyEx(patch, cv2.MORPH_OPEN, np.ones((1, 70), np.uint8)), dtype=np.uint8)
        vertical = np.asarray(cv2.morphologyEx(patch, cv2.MORPH_OPEN, np.ones((70, 1), np.uint8)), dtype=np.uint8)
        lines = horizontal | vertical
        if lines.sum() > patch.sum() * .15:
            result: list[Box] = []
            for direction in (horizontal, vertical):
                _, _, stats, _ = cv2.connectedComponentsWithStats(direction, connectivity=8)
                result.extend((x0 + int(x), y0 + int(y), x0 + int(x + w), y0 + int(y + h))
                              for x, y, w, h, _ in stats[1:])
            rest = patch & ~np.asarray(cv2.dilate(lines, np.ones((3, 3), np.uint8)), dtype=np.uint8)
            _, labels, stats, _ = cv2.connectedComponentsWithStats(rest, connectivity=8)
            for label, (x, y, w, h, area) in enumerate(stats[1:], 1):
                if area < 6:
                    continue
                children = _split(np.asarray(labels[y:y + h, x:x + w] == label, dtype=np.uint8), depth + 1)
                result.extend((x0 + int(x) + a, y0 + int(y) + b,
                               x0 + int(x) + c, y0 + int(y) + d) for a, b, c, d in children)
            return result
    axis = 0 if width >= height else 1
    projection = patch.sum(axis=axis)
    length = len(projection)
    start, end = length // 4, length * 3 // 4
    cut = start + int(np.argmin(projection[start:end]))
    parts = (((0, 0), patch[:, :cut]), ((cut, 0), patch[:, cut:])) if axis == 0 else (
        ((0, 0), patch[:cut]), ((0, cut), patch[cut:]))
    return [(x0 + dx + a, y0 + dy + b, x0 + dx + c, y0 + dy + d)
            for (dx, dy), part in parts for a, b, c, d in _split(part, depth + 1)]


def _uniform_hue(colors: Pixels) -> bool:
    """Compare ink hues after removing the paper contribution at blurred edges."""
    values = colors.astype(np.float32)
    values -= values.min(axis=1, keepdims=True)
    values /= np.maximum(1, values.max(axis=1, keepdims=True))
    center = np.median(values, axis=0)
    return bool(np.mean(np.max(np.abs(values - center), axis=1) < .2) >= .8)


def text_block(rgb: Pixels, gray: Pixels) -> bool:
    """Reject texture candidates formed by a colored heading and nearby rows."""
    if min(gray.shape) > 190:
        return False
    chroma = rgb.max(axis=2) - rgb.min(axis=2)
    ink = (chroma >= 35) & (gray < 210)
    if not .025 < ink.mean() < .48 or not _uniform_hue(rgb[ink]):
        return False
    # Page-tinted paper and the spaces between lines are much brighter than ink.
    paper = (gray > 220) & (chroma < 35)
    return bool(paper.mean() > .52 and np.mean(paper.mean(axis=1) > .9) > .12)


def _text_like(rgb: Pixels, gray: Pixels, ink: Pixels) -> bool:
    """Conservatively recognize small, mostly monochromatic colored strokes.

    Include short framed labels and reversed lettering. Thin rules, solid
    panels and multicolor illustrations stay on the picture path.
    """
    height, width = gray.shape
    if min(width, height) < 9 or min(width, height) > 100:
        return False
    selected = ink != 0
    density = float(selected.mean())
    if not .025 <= density <= .86 or selected.sum() < 12:
        return False
    if not _uniform_hue(rgb[selected]):
        return False
    chroma = rgb.max(axis=2).astype(np.int16) - rgb.min(axis=2)
    # Small framed labels can have neutral glyphs and only a colored outline.
    if 2 < width / height < 7 and width < 400 and density < .25 and height > 25:
        margin = height // 5
        if (np.mean(selected[:margin].any(axis=0)) > .8
                and np.mean(selected[-margin:].any(axis=0)) > .8
                and np.mean(gray[margin:-margin] < 160) > .02):
            return True
    if np.mean((gray < 160) & (chroma < 15)) > .08:
        return False
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    components = stats[1:]
    # JPEG chroma subsampling joins adjacent glyphs, especially bold headings.
    # Count breaks in luminance inside the ink instead of requiring one blob per glyph.
    if min(width, height) >= 16 and max(width, height) <= 500:
        core = (gray < 185) & selected
        changes = np.count_nonzero(np.diff(core, axis=1), axis=1)
        if (np.mean(changes >= 4) > .18 and (gray[selected].std() > 18 or density < .55)
                and np.mean(core) > .035):
            return True
    glyphs = ((components[:, 2] >= 3) & (components[:, 2] <= 80)
              & (components[:, 3] >= 5) & (components[:, 3] <= 80)
              & (components[:, 4] >= 8)
              & (components[:, 4] < components[:, 2] * components[:, 3] * .8))
    return bool(components[glyphs, 4].sum() >= selected.sum() * .65)


def _trim_rule(ink: Pixels) -> Box:
    """Trim a sparse margin rule that touches a header or neighboring caption."""
    height, width = ink.shape
    if max(width, height) >= 350 and max(width, height) > 4 * min(width, height) and ink.mean() < .3:
        vertical = height > width
        support = ink.mean(axis=0 if vertical else 1)
        line = np.flatnonzero(support > .7)
        if line.size and line[-1] - line[0] < 28:
            start, stop = int(line[0]), int(line[-1]) + 1
            return (start, 0, stop, height) if vertical else (0, start, width, stop)
    return (0, 0, width, height)


def _leading_symbol(ink: Pixels) -> int:
    """Split an oversized, isolated ornament from a shorter heading on the same line."""
    height, width = ink.shape
    # At the normalized page width, smaller gaps frequently separate body
    # characters from narrow punctuation rather than an ornament from a title.
    if height < 40 or width < 3 * height:
        return 0
    blank = np.flatnonzero(~ink[:, :round(1.5 * height)].any(axis=0))
    for run in np.split(blank, np.flatnonzero(np.diff(blank) > 1) + 1):
        if len(run) < max(4, height // 10) or run[0] < .7 * height:
            continue
        cut = int(run[len(run) // 2])
        symbol = ink[:, :cut].any(axis=1).sum()
        letters = ink[:, cut:].any(axis=1).sum()
        if symbol > .8 * height and 0 < letters < .82 * symbol:
            return cut
    return 0


def detect(rgb: Pixels, gray: Pixels, cutoff: float) -> list[tuple[Box, bool]]:
    """Return bounded color foreground crops and their text-like classifications.

    All geometry is in analysis pixels. Higher cutoff requires more independent
    color evidence per component, including evidence away from neutral strokes.
    """
    chroma = rgb.max(axis=2).astype(np.int16) - rgb.min(axis=2)
    strong = (chroma >= 35) & ((gray < 210) | (chroma >= 70))
    neutral = (gray < 160) & (chroma < 15)
    strong &= cv2.dilate(np.asarray(neutral, dtype=np.uint8), np.ones((3, 3), np.uint8)) == 0
    weak = (chroma >= 24) & ((gray < 215) | (chroma >= 65))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(np.asarray(weak, dtype=np.uint8), connectivity=8)
    labels = np.asarray(labels, dtype=np.int32)
    counts = np.bincount(labels[strong], minlength=len(stats))
    selected = (counts >= 8 * cutoff) & (stats[:, 4] >= 12 * cutoff)
    selected[0] = False
    ink = np.asarray(selected[labels], dtype=np.uint8)
    result: list[tuple[Box, bool]] = []
    mask = np.asarray(cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((5, 11), np.uint8)), dtype=np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(
        cv2.dilate(mask, np.ones((9, 9), np.uint8)), connectivity=8)
    for label, (x, y, width, height, area) in enumerate(stats[1:], 1):
        if area < 16 * cutoff:
            continue
        patch = mask[y:y + height, x:x + width] & np.asarray(labels[y:y + height, x:x + width] == label, dtype=np.uint8)
        for a, b, c, d in _split(patch):
            left, top, right, bottom = _trim_rule(ink[y + b:y + d, x + a:x + c])
            a, b, c, d = a + left, b + top, a + right, b + bottom
            x0, y0 = max(0, int(x) + a - 3), max(0, int(y) + b - 3)
            x1, y1 = min(gray.shape[1], int(x) + c + 3), min(gray.shape[0], int(y) + d + 3)
            strokes = ink[y0:y1, x0:x1]
            text = _text_like(rgb[y0:y1, x0:x1], gray[y0:y1, x0:x1], strokes)
            if not text and max(strokes.shape) <= 22 and strokes.mean() < .25:
                # Keep isolated punctuation between colored glyphs on their line.
                text = bool(ink[y0:y1, max(0, x0 - 28):x0].any() and ink[y0:y1, x1:x1 + 28].any())
            if text and (cut := _leading_symbol(strokes)):
                result.append(((x0, y0, x0 + cut, y1), False))
                x0 += cut
            result.append(((x0, y0, x1, y1), text))
    return result
