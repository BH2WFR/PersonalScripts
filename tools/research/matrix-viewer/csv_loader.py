"""Read numeric CSV/TXT ranges without discarding malformed selected cells.

Requirements: numpy. Usage: imported by data_model for CSV documents.
"""

import csv
from collections.abc import Iterable, Iterator
from pathlib import Path

from .table_data import HeaderMode, TableData, TableRange, numeric_table

CSV_DELIMITERS = ",;\t"
WHITESPACE = " "


def detect_delimiter(sample: str) -> str:
    """Recognize numeric whitespace tables as well as quoted CSV dialects."""
    try:
        candidate = csv.Sniffer().sniff(sample, delimiters=CSV_DELIMITERS).delimiter
    except csv.Error:
        candidate = max(CSV_DELIMITERS, key=sample.count)
    if candidate in ",;" and candidate in sample:
        return candidate
    for line in sample.splitlines():
        # A numeric field containing two space-separated numbers cannot be
        # a single TSV cell. Retain true TSV delimiters (including empty cells).
        if any(len(field.split()) > 1 for field in line.split("\t")):
            try:
                for token in line.split():
                    float(token)
            except ValueError:
                continue
            return WHITESPACE
    return candidate


def text_records(lines: Iterable[str], delimiter: str) -> Iterator[list[str]]:
    """Yield logical records for both inspection and import, retaining blank rows."""
    if delimiter == WHITESPACE:
        for line in lines:
            yield line.split()
        return
    if delimiter not in tuple(CSV_DELIMITERS):
        raise ValueError("Choose comma, semicolon, tab or whitespace as the text delimiter.")
    reader = csv.reader(lines, delimiter=delimiter, strict=True)
    try:
        yield from reader
    except csv.Error as exc:
        raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc


def read_csv(path: Path, region: TableRange = TableRange(), header: HeaderMode = HeaderMode.AUTO,
             delimiter: str | None = None) -> TableData:
    """Load a UTF-8 numeric table using CSV delimiters or whitespace-separated fields.

    Args:
        path: Existing CSV file; a UTF-8 BOM and blank records are accepted.
        region: One-based inclusive source record/column bounds, before headers.
        header: First selected nonblank record treatment; auto detection by default.
        delimiter: Comma, semicolon, tab or WHITESPACE; None detects the format.

    Returns:
        A 2D numeric array. Entirely textual first records are column headers;
        empty cells are NaN. All-integer tables retain int64/uint64 precision.

    Raises:
        ValueError: Empty/ragged tables, invalid cells or integers beyond 64 bits.
        OSError: File access failure. UnicodeError: Input is not UTF-8.
    """
    region.validate()
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        if delimiter is None:
            delimiter = detect_delimiter(stream.read(8192))
            stream.seek(0)
        records = ((number, row) for number, row in enumerate(text_records(stream, delimiter), 1)
                   if row and not (len(row) == 1 and not row[0].strip()))
        return numeric_table(records, region, header, f"{path.name} (CSV)")
