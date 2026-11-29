"""JSON value type shared by project files and isolated worker messages."""

import os

type Json = None | bool | int | float | str | list[Json] | dict[str, Json]

MAX_PREVIEW_PIXELS = 16_000_000
PREVIEW_BUFFER_BYTES = MAX_PREVIEW_PIXELS * 3


def source_identity(stat: os.stat_result) -> str:
    """Encode the input identity without passing unsigned OS integers through Qt."""
    return f"{stat.st_dev}:{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}"
