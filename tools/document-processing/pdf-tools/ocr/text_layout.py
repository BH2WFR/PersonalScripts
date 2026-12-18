"""Arrange OCR lines into selectable runs in displayed-page coordinates."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import chain, pairwise
from math import cos, hypot, radians

import numpy as np

from .model import Result, Settings, Token


_WRAP_STEP = 1.7  # Column evidence stays independent of paragraph break preferences.


@dataclass
class TextLine:
    text: str
    tokens: tuple[Token, ...]
    start: np.ndarray
    across: np.ndarray
    down: np.ndarray
    direction: np.ndarray
    height: float
    offsets: np.ndarray  # Token starts as fractions of the line width.


class TableRow(list[TextLine]):
    """Cells explicitly paired by the layout pass, in PDF copy order."""

    __slots__ = ()


def _recognized_rows(result: Result) -> Iterator[tuple[str, tuple[Token, ...]]]:
    texts = result.text.split("\n")
    lengths = result.line_lengths
    if len(lengths) == len(texts) and sum(lengths) == len(result.tokens) and min(lengths, default=0) >= 0:
        offset = 0
        for text, length in zip(texts, lengths):
            yield text, result.tokens[offset:offset + length]
            offset += length
    else:
        # Recover older results from the transcription when the boundaries are unambiguous.
        offset = 0
        rows = []
        for text in texts:
            start = offset
            remaining = text
            while offset < len(result.tokens) and remaining.strip():
                word = result.tokens[offset].text
                remaining = remaining.lstrip()
                if not word or not remaining.startswith(word):
                    break
                offset += 1
                remaining = remaining[len(word):]
            if remaining.strip():
                break
            rows.append((text, result.tokens[start:offset]))
        if len(rows) == len(texts) and offset == len(result.tokens):
            yield from rows
            return
        for token in result.tokens:
            yield token.text, (token,)


def page_lines(result: Result, width: float, height: float,
               checkpoint: Callable[[], None]) -> Iterator[TextLine]:
    """Keep the recognizer's transcription, including spaces absent from its word boxes."""
    for text, row in _recognized_rows(result):
        checkpoint()
        tokens = tuple(token for token in row if len(token.quad) == 4 and token.text.strip())
        if not tokens or not text.strip():
            continue
        quads = np.asarray([token.quad for token in tokens]) * (width, height)
        edge = (quads[:, 1] - quads[:, 0]).sum(axis=0)
        # Locate both ends geometrically, even if the recognizer returns RTL words.
        left = quads[np.argmin(quads[:, 0] @ edge)]
        right = quads[np.argmax(quads[:, 1] @ edge)]
        across = right[1] - left[0]
        down = ((left[3] - left[0]) + (right[2] - right[1])) / 2
        length = float(np.linalg.norm(across))
        if length < 1e-6:
            continue
        direction = across / length
        line_height = abs(float(direction[0] * down[1] - direction[1] * down[0]))
        if line_height < 1e-6:
            continue
        offsets = (quads[:, 0] - left[0]) @ direction / length
        yield TextLine(text, tokens, left[0], across, down, direction, line_height, offsets)


def text_blocks(lines: Iterator[TextLine], settings: Settings) -> list[list[TextLine]]:
    """Follow aligned body lines down each column, stopping at overlapping layout breaks."""
    ordered = list(lines)
    if settings.text_grouping == "line":
        return [[line] for line in ordered]
    blocks: list[list[TextLine]] = []
    start = 0
    parallel = cos(radians(settings.max_direction_difference))
    horizontal = [index for index, line in enumerate(ordered) if line.direction[0] >= parallel]
    for first, end, rows in _table_candidates([ordered[i] for i in horizontal]):
        if not settings.detect_tables or _has_text_columns(rows, settings.min_column_gap):
            # Keep indented first lines and short tails in the surrounding body flow.
            # Restore left-to-right order without moving interleaved rotated labels.
            for index, line in enumerate(chain.from_iterable(rows), first):
                ordered[horizontal[index]] = line
            continue
        blocks.extend(_body_blocks(ordered[start:horizontal[first]], settings, parallel))
        for row in rows:
            # A rotated label detected between two cells keeps its own position
            # and text object, while the cells remain adjacent in copy order.
            row_start = horizontal[first]
            first += len(row)
            start = horizontal[first] if first < end else horizontal[first - 1] + 1
            blocks.append(TableRow(row))
            if start - row_start > len(row):
                blocks.extend([label] for label in ordered[row_start:start] if label.direction[0] < parallel)
    blocks.extend(_body_blocks(ordered[start:], settings, parallel))
    return blocks


def _table_candidates(lines: list[TextLine]) -> Iterator[tuple[int, int, list[list[TextLine]]]]:
    """Find repeated rows of short, separated cells sharing left or right column edges."""
    run: list[list[TextLine]] = []
    first = index = 0
    while index < len(lines):
        end = index + 1
        anchor = lines[index]
        while end < len(lines) and abs(lines[end].start[1] - anchor.start[1]) <= .4 * anchor.height:
            end += 1
        row = lines[index:end]
        if len(row) > 1:
            row.sort(key=lambda cell: cell.start[0])
        compact = (len(row) >= 2 and all(cell.across[0] <= 7 * cell.height for cell in row) and
                   all(b.start[0] - (a.start[0] + a.across[0]) >= min(a.height, b.height)
                       for a, b in pairwise(row)))
        if run:
            prev = run[-1][0]
            aligned = (compact and len(row) == len(run[0])
                       and .5 * prev.height <= row[0].start[1] - prev.start[1] <= 3 * prev.height
                       and all(min(abs(a.start[0] - b.start[0]),
                                   abs(a.start[0] + a.across[0] - b.start[0] - b.across[0]))
                               <= max(a.height, b.height) for a, b in zip(run[0], row)))
            if not aligned:
                if len(run) >= 3:
                    yield first, index, run
                run = []
        if compact:
            if not run:
                first = index
            run.append(row)
        index = end
    if len(run) >= 3:
        yield first, index, run


def _wraps_to(upper: TextLine, lower: TextLine) -> bool:
    """Check the line before a wrap, so a short final line need not fill the column."""
    return (upper.across[0] >= 2.5 * upper.height
            and .4 * upper.height <= lower.start[1] - upper.start[1] <= _WRAP_STEP * upper.height
            and any(map(str.isalpha, upper.text)))


def _has_text_columns(rows: list[list[TextLine]], min_gap: float) -> bool:
    """Require a wide gutter and wrapped text at each boundary for most row transitions."""
    for col in range(1, len(rows[0])):
        # A wide gap within a larger table must not detach adjacent data fields.
        needed = (len(rows) - 1) // 2 + 1
        for i, (row, following) in enumerate(pairwise(rows), 2):
            left, right = row[col - 1], row[col]
            gap = right.start[0] - left.start[0] - left.across[0]
            if (gap >= min_gap * max(left.height, right.height)
                    and _wraps_to(left, following[col - 1]) and _wraps_to(right, following[col])):
                needed -= 1
                if not needed:
                    break
            elif needed > len(rows) - i:
                return False
    return True


def _body_blocks(lines: list[TextLine], settings: Settings, parallel: float) -> list[list[TextLine]]:
    """Append paragraphs to their own column until a spanning line closes it."""
    columns: list[list[list[TextLine]]] = []
    active: list[list[list[TextLine]]] = []
    paragraph = settings.text_grouping == "paragraph"
    max_step = settings.paragraph_line_spacing if paragraph else settings.body_line_spacing
    max_indent = settings.paragraph_indent if paragraph else settings.body_indent
    for line in lines:
        continuation = None
        intersecting: list[int] = []
        for index in range(len(active) - 1, -1, -1):
            block = active[index][-1]
            previous = block[-1]
            dx, dy = previous.direction[0], previous.direction[1]
            if dx * line.direction[0] + dy * line.direction[1] < parallel:
                continue  # A crossing axis label cannot end a differently oriented paragraph.
            # Project onto the previous baseline without allocating vectors for each pair.
            x = line.start[0] - previous.start[0]
            y = line.start[1] - previous.start[1]
            indent = x * dx + y * dy
            end = indent + line.across[0] * dx + line.across[1] * dy
            if end <= 0 or indent >= hypot(previous.across[0], previous.across[1]):
                continue  # A neighboring column can continue independently.
            intersecting.append(index)
            gap = y * dx - x * dy
            h = previous.height
            if (abs(line.height - block[0].height) <= block[0].height * settings.height_tolerance / 100
                    and .4 * h <= gap <= max_step * h
                    and -3 * h <= indent <= max_indent * h):
                continuation = block
        if len(intersecting) == 1:
            if continuation is None:
                active[intersecting[0]].append([line])
            else:
                continuation.append(line)
            continue
        for index in intersecting:
            active.pop(index)
        column = [[line]]
        columns.append(column)
        active.append(column)
    return list(chain.from_iterable(columns))
