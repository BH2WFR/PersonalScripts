"""Selection scope and result shared by workspace processing operations."""

from dataclasses import dataclass
from enum import StrEnum

from ..core.data_model import Document, Selection


class TransformRange(StrEnum):
    FULL = "Full matrix / signal"
    CROP = "Current X / Y crop"
    FULL_SLICE = "Full 1D Slice"
    SLICE = "Current 1D Slice (within crop)"

    @property
    def is_slice(self) -> bool:
        """Whether the input extracts one source row or column as a 1D signal."""
        return self in (TransformRange.FULL_SLICE, TransformRange.SLICE)

    @property
    def uses_crop(self) -> bool:
        """Whether inclusive source X/Y bounds apply before transformation."""
        return self in (TransformRange.CROP, TransformRange.SLICE)


@dataclass(frozen=True)
class TransformResult:
    """Owned derived document, proposed name and optional explicit interpretation."""

    document: Document
    name: str
    selection: Selection | None = None
