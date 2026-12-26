"""Immutable settings for image and vector processing."""

import dataclasses
import enum
import os
from ..common.image_stream import BitonalCodec, DEFAULT_FLATE_LEVEL, validate_bitonal_options
from . import regions

DEFAULT_DPI = 300
MIN_DPI = 36
MAX_DPI = 1200
DEFAULT_THRESHOLD = 180
MIN_THRESHOLD = 1
MAX_THRESHOLD = 255
GRAY_LEVELS = 256
DEFAULT_WORKERS = min(8, os.cpu_count() or 1)
DEFAULT_SKIP_PAGES: tuple[int, ...] = (1, 2)
MAX_WORKERS = 32
PROGRESS_INTERVAL_SECONDS = 3.0
COPY_CHUNK_BYTES = 1024 * 1024
DEFAULT_SAUVOLA_WINDOW = 31
MAX_SAUVOLA_WINDOW = 501
DEFAULT_SAUVOLA_K = 0.2
SAUVOLA_R = 128.0
SAUVOLA_STRIP_ROWS = 256
DEFAULT_SHARPEN_RADIUS = 1.0
DEFAULT_SHARPEN_PERCENT = 100
SHARPEN_NOISE_THRESHOLD = 3
MAX_SHARPEN_RADIUS = 10.0
MAX_SHARPEN_PERCENT = 500
DEFAULT_BLACK_POINT = 0
DEFAULT_WHITE_POINT = GRAY_LEVELS - 1
DEFAULT_SUPERSAMPLING = 1
MAX_SUPERSAMPLING = 4
_RegionSettings = regions._Settings


class _BinarizeMode(enum.StrEnum):
    FIXED = "fixed"
    SAUVOLA = "sauvola"


class _DpiPolicy(enum.StrEnum):
    CAP = "cap"
    TARGET = "target"


@dataclasses.dataclass(frozen=True)
class _Processing:
    """Immutable image-processing settings shared by preview and page workers."""

    mode: _BinarizeMode = _BinarizeMode.FIXED
    dpi_policy: _DpiPolicy = _DpiPolicy.CAP
    window: int = DEFAULT_SAUVOLA_WINDOW
    k: float = DEFAULT_SAUVOLA_K
    sharpen: bool = False
    sharpen_radius: float = DEFAULT_SHARPEN_RADIUS
    sharpen_percent: int = DEFAULT_SHARPEN_PERCENT
    levels: bool = False
    black_point: int = DEFAULT_BLACK_POINT
    white_point: int = DEFAULT_WHITE_POINT
    supersampling: int = DEFAULT_SUPERSAMPLING
    bitonal_only: bool = False
    smart_crop: bool = False
    ink_coverage: int = 50
    smooth_texture: bool = False
    try_jbig2: bool = False
    vectors: bool = False
    regions: _RegionSettings = dataclasses.field(default_factory=_RegionSettings)
    binary_codec: BitonalCodec = BitonalCodec.SMALLEST
    flate_level: int = DEFAULT_FLATE_LEVEL


DEFAULT_PROCESSING = _Processing()


def _validate_settings(dpi: int, threshold: int, workers: int, processing: _Processing) -> None:
    """Reject invalid conversion settings before rendering or creating files."""
    if not MIN_DPI <= dpi <= MAX_DPI:
        raise ValueError(f"DPI must be between {MIN_DPI} and {MAX_DPI}.")
    if not MIN_THRESHOLD <= threshold <= MAX_THRESHOLD:
        raise ValueError(f"Threshold must be between {MIN_THRESHOLD} and {MAX_THRESHOLD}.")
    if not 1 <= workers <= MAX_WORKERS:
        raise ValueError(f"Workers must be between 1 and {MAX_WORKERS}.")
    if not isinstance(processing.mode, _BinarizeMode):
        raise ValueError("Choose fixed or sauvola mode.")
    if not isinstance(processing.dpi_policy, _DpiPolicy):
        raise ValueError("Choose cap or target DPI policy.")
    validate_bitonal_options(processing.binary_codec, processing.flate_level)
    if not 3 <= processing.window <= MAX_SAUVOLA_WINDOW or processing.window % 2 != 1:
        raise ValueError(f"Sauvola window must be an odd integer from 3 to {MAX_SAUVOLA_WINDOW}.")
    if not 0 < processing.k <= 1:
        raise ValueError("Sauvola k must be greater than 0 and at most 1.")
    if not 0 < processing.sharpen_radius <= MAX_SHARPEN_RADIUS:
        raise ValueError(f"Sharpening radius must be greater than 0 and at most {MAX_SHARPEN_RADIUS}.")
    if not 1 <= processing.sharpen_percent <= MAX_SHARPEN_PERCENT:
        raise ValueError(f"Sharpening amount must be between 1 and {MAX_SHARPEN_PERCENT} percent.")
    if not 0 <= processing.black_point < processing.white_point < GRAY_LEVELS:
        raise ValueError("Levels must satisfy 0 <= black point < white point <= 255.")
    if type(processing.smart_crop) is not bool:
        raise ValueError("Smart crop must be on or off.")
    if type(processing.bitonal_only) is not bool:
        raise ValueError("One-bit recompression must be on or off.")
    if type(processing.ink_coverage) is not int or not 1 <= processing.ink_coverage <= 99:
        raise ValueError("Ink coverage must be an integer from 1 to 99 percent.")
    if type(processing.smooth_texture) is not bool or type(processing.try_jbig2) is not bool:
        raise ValueError("Smoothing and JBIG2 selection must be on or off.")
    if type(processing.supersampling) is not int or not 1 <= processing.supersampling <= MAX_SUPERSAMPLING:
        raise ValueError(f"Supersampling must be an integer from 1 to {MAX_SUPERSAMPLING}.")
    regions._validate(processing.regions)



