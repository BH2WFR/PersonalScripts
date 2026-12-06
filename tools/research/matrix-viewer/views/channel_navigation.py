"""Navigation retained across channel switches, including deferred image loads."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from vtkmodules.vtkRenderingCore import vtkCamera

from ..core.data_model import ViewMode
from ..core.workspace import MatrixEntry, family


@dataclass(frozen=True)
class SwitchViewState:
    """Presentation-only snapshot retained until a replacement frame is ready."""

    ranges: tuple[tuple[tuple[float, float], tuple[float, float]], ...]
    camera: vtkCamera
    derivative_ready: bool
    surface_z_bounds: tuple[float, float] | None


@dataclass(frozen=True)
class ChannelView:
    """Visible tabs and navigation at the last single-channel display."""

    tab: int
    profile_tab: int
    navigation: SwitchViewState


class ChannelNavigation:
    """Keep per-channel navigation separate from data edits and the current selection."""

    def __init__(self) -> None:
        self.saved: dict[int, ChannelView] = {}
        self.last_displayed: tuple[int, ViewMode, tuple[int, ...]] | None = None
        self.pending: tuple[int, SwitchViewState] | None = None

    def reset_transition(self) -> None:
        """Drop an in-progress transfer when the window closes data or switches mode."""
        self.last_displayed = None
        self.pending = None

    def discard_closed(self, entries: Iterable[MatrixEntry]) -> None:
        """Release saved cameras for closed channels."""
        if self.saved:
            for uid in self.saved.keys() - {entry.uid for entry in entries}:
                del self.saved[uid]

    def displayed(self, entry: MatrixEntry) -> None:
        """Record the channel whose frame has reached the canvas."""
        self.last_displayed = (entry.uid, *self._view_shape(entry))

    def retained(self, uid: int) -> SwitchViewState | None:
        """Return pending navigation only for the frame it belongs to."""
        return self.pending[1] if self.pending is not None and self.pending[0] == uid else None

    @staticmethod
    def _view_shape(entry: MatrixEntry) -> tuple[ViewMode, tuple[int, ...]]:
        """Compare interpreted dimensions, excluding channels and spatial crops."""
        selection = entry.selection
        shape = entry.document.array.shape
        if entry.document.image_source is not None:
            return ViewMode.MATRIX, tuple(entry.document.image_source.pixels.shape[:2])
        if selection.mode in (ViewMode.XY, ViewMode.POINTS):
            assert selection.coordinate_axis is not None
            return family(selection.mode), (shape[1 - selection.coordinate_axis],)
        axes = (selection.y_axis, selection.x_axis) if selection.mode == ViewMode.MATRIX else (selection.x_axis,)
        return family(selection.mode), tuple(shape[axis] for axis in axes if axis is not None)

    def begin(self, entry: MatrixEntry, capture: Callable[[], ChannelView], *, presentation_uid: int | None,
              remember_previous: bool, keep_same_shape: bool) -> None:
        """Capture once before activation, including asynchronous image channels."""
        if self.pending is not None and self.pending[0] == entry.uid:
            return
        pending = self.pending
        self.pending = None
        previous = self.last_displayed
        if (remember_previous and previous is not None and previous[0] != entry.uid
                and previous[0] == presentation_uid and pending is None):
            self.saved[previous[0]] = capture()
        if (not entry.visible or not keep_same_shape
                or previous is None or (previous[0] == entry.uid and pending is None)
                or previous[1:] != self._view_shape(entry)
                or entry.selection.mode in (ViewMode.RAW, ViewMode.POINTS)):
            return
        if pending is not None:
            self.pending = (entry.uid, pending[1])
            return
        cached = self.saved.get(previous[0])
        navigation = cached.navigation if cached is not None else capture().navigation
        self.pending = (entry.uid, navigation)
