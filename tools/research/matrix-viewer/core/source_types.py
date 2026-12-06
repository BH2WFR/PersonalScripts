"""Source format descriptors shared by document interpretation and file readers."""

from dataclasses import dataclass

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"})
TEXT_EXTENSIONS = frozenset({".csv", ".txt"})
EXCEL_EXTENSIONS = frozenset({".xlsx", ".xlsm", ".xls"})


@dataclass(frozen=True)
class ImageMetadata:
    """Original file format, color mode and stored depth, independent of dtype."""

    format: str
    mode: str
    depth: str
    grayscale: bool
