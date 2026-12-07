"""Arrange OCR lines into selectable runs in displayed-page coordinates."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass

import numpy as np

from .model import Result, Settings, Token


_PARALLEL_COSINE = .985  # Allow about ten degrees of local baseline variation.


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
    horizontal = [(index, line) for index, line in enumerate(ordered) if line.direction[0] > _PARALLEL_COSINE]
    for first, end, rows in _table_rows([line for _, line in horizontal]):
        blocks.extend(_body_blocks(ordered[start:horizontal[first][0]], settings))
        for row in rows:
            # A rotated label detected between two cells keeps its own position
            # and text object, while the cells remain adjacent in copy order.
            row_start = horizontal[first][0]
            first += len(row)
            start = horizontal[first][0] if first < end else horizontal[first - 1][0] + 1
            blocks.append(row)
            blocks.extend([label] for label in ordered[row_start:start] if label.direction[0] <= _PARALLEL_COSINE)
    blocks.extend(_body_blocks(ordered[start:], settings))
    return blocks


def _table_rows(lines: list[TextLine]) -> Iterator[tuple[int, int, list[list[TextLine]]]]:
    """Find repeated rows of short, separated cells sharing left or right column edges."""
    run: list[list[TextLine]] = []
    first = index = 0
    while index < len(lines):
        end = index + 1
        anchor = lines[index]
        while end < len(lines) and abs(lines[end].start[1] - anchor.start[1]) <= .4 * anchor.height:
            end += 1
        row = sorted(lines[index:end], key=lambda cell: cell.start[0])
        compact = (len(row) >= 2 and all(cell.across[0] <= 7 * cell.height for cell in row) and
                   all(b.start[0] - (a.start[0] + a.across[0]) >= min(a.height, b.height)
                       for a, b in zip(row, row[1:])))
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


def _body_blocks(lines: list[TextLine], settings: Settings) -> list[list[TextLine]]:
    blocks: list[list[TextLine]] = []
    active: list[list[TextLine]] = []
    for line in lines:
        continuation = None
        intersecting: list[int] = []
        for index in range(len(active) - 1, -1, -1):
            block = active[index]
            previous = block[-1]
            if previous.direction @ line.direction <= _PARALLEL_COSINE:
                continue  # A crossing axis label cannot end a differently oriented paragraph.
            delta = line.start - previous.start
            indent = float(delta @ previous.direction)
            width = float(np.linalg.norm(previous.across))
            end = indent + float(line.across @ previous.direction)
            if max(indent, end) <= 0 or min(indent, end) >= width:
                continue  # A neighboring column can continue independently.
            intersecting.append(index)
            normal = np.array([-previous.direction[1], previous.direction[0]])
            gap = float(delta @ normal)
            h = previous.height
            paragraph = settings.text_grouping == "paragraph"
            if (abs(line.height - block[0].height) <= block[0].height * settings.height_tolerance / 100
                    and .4 * h <= gap <= (1.7 if paragraph else 3.5) * h
                    and -3 * h <= indent <= (.65 if paragraph else 3) * h):
                continuation = block
        if len(intersecting) > 1:
            continuation = None  # A spanning heading closes the columns above it.
        if continuation is None:
            insertion = len(blocks)
            if len(intersecting) == 1 and len(active) > 1:
                predecessor = active[intersecting[0]]
                insertion = next(i + 1 for i, block in enumerate(blocks) if block is predecessor)
            for index in intersecting:
                active.pop(index)
            block = [line]
            blocks.insert(insertion, block)
            active.append(block)
        else:
            continuation.append(line)
    return blocks
