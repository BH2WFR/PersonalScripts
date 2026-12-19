"""Bounded page previews. Region boxes and processed content depend on the pixel settings."""

from dataclasses import dataclass, replace
from pathlib import Path

from ..common.preview_buffer import PageImage, PdfFrame
from ..common.pdf_images import ImageElement
from ..common.viewer import RegionStyle
from .project import Config, Project, SKIP_ID
from ..common.page_cache import CACHE_BYTES, CACHE_PAGES, PageCache, pixmap_bytes

type Rectangle = tuple[float, float, float, float]


@dataclass(frozen=True)
class PreviewState:
    """Immutable page/configuration snapshot captured before submitting a job."""

    page: int
    original: bool
    config: Config | None
    region_input: Path | None
    show_regions: bool

    @classmethod
    def from_project(cls, project: Project) -> "PreviewState":
        """Snapshot the active view; skipped pages require neither settings nor boxes."""
        profile = project.profiles[project.assignments[project.current_page]]
        skipped = profile.id == SKIP_ID
        return cls(project.current_page, project.show_original or skipped,
                   None if skipped else profile.config.preview_key(),
                   None if skipped else project.output.region_input,
                   project.show_regions and not skipped)


@dataclass(frozen=True)
class PreviewFrame:
    """Page content, region boxes and image placements for both views."""

    state: PreviewState
    pixmap: PageImage
    regions: tuple[Rectangle, ...]
    regions_available: bool
    images: tuple[ImageElement, ...] = ()
    page_size: tuple[float, float] | None = None
    original_images: tuple[ImageElement, ...] = ()
    region_styles: tuple[RegionStyle, ...] = ()

    def __post_init__(self) -> None:
        if isinstance(self.pixmap, PdfFrame):
            main = max(self.images, key=lambda image: image.coverage, default=None)
            reference = main.reference_pixels(*self.pixmap.points) if main else self.pixmap.pixels
            object.__setattr__(self, "pixmap", replace(self.pixmap, reference=reference))

    def original_view(self) -> "PreviewFrame | None":
        """Reuse the unedited stream retained for the original-page toggle."""
        if not isinstance(self.pixmap, PdfFrame) or not self.pixmap.original:
            return None
        before = self.pixmap.comparison()
        assert before is not None
        return replace(self, state=replace(self.state, original=True), pixmap=before,
                       images=self.original_images, original_images=())

    def matches_regions(self, state: PreviewState) -> bool:
        """Whether these boxes were calculated with the requested processing inputs."""
        return (self.regions_available and self.state.config == state.config
                and self.state.region_input == state.region_input)

    @property
    def size(self) -> int:
        """Retained page data in bytes."""
        return pixmap_bytes(self.pixmap)


class PreviewCache:
    """Keep at most 100 physical pages and 512 MiB of page data.

    Args:
        max_bytes: Preview memory budget.
        max_pages: Physical-page budget, counting both views together; defaults to 100.

    Reads refresh page recency. Inserting a view replaces its previous settings
    version, then evicts least recently used pages (both views) until within budget.
    """

    def __init__(self, max_bytes: int = CACHE_BYTES, max_pages: int = CACHE_PAGES) -> None:
        self.max_bytes = max_bytes
        self.max_pages = max_pages
        self._store = PageCache[dict[bool, PreviewFrame]](
            lambda views: sum(frame.size for frame in views.values()), max_bytes, max_pages)

    @property
    def size(self) -> int:
        """Return the retained preview data in bytes."""
        return self._store.size

    def clear(self) -> None:
        """Release every cached page when the document session ends or changes."""
        self._store.clear()

    def get(self, state: PreviewState) -> PreviewFrame | None:
        """Return compatible pixels immediately, or None when rendering is required."""
        views = self._store.get(state.page) or {}
        frame = views.get(state.original)
        if state.original and (frame is None or state.show_regions and not frame.matches_regions(state)):
            if processed := views.get(False):
                frame = processed.original_view()
        if frame is None:
            return None
        if not state.original and (frame.state.config != state.config
                                    or frame.state.region_input != state.region_input):
            return None
        if state.show_regions and not frame.matches_regions(state):
            return None
        return frame

    def put(self, frame: PreviewFrame) -> None:
        """Replace this page's same-view result and enforce memory/page bounds."""
        page, original = frame.state.page, frame.state.original
        views = dict(self._store.get(page) or {})
        if not original and isinstance(frame.pixmap, PdfFrame) and frame.pixmap.original:
            views.pop(True, None)
        views[original] = frame
        self._store.max_bytes, self._store.max_pages = self.max_bytes, self.max_pages
        self._store.put(page, views)
