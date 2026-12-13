"""Qt worker tasks shared by windows and processing dialogs."""

from collections.abc import Callable
from enum import StrEnum

from PySide6 import QtCore


class JobKind(StrEnum):
    """Independent task generations for disk loading and frame preparation."""

    LOAD = "load"
    FRAME = "frame"
    EXPORT = "export"
    BUNDLE = "bundle"
    DUPLICATE = "duplicate"
    INSPECT = "inspect"
    OVERLAY_FRAMES = "overlay_frames"
    FOURIER = "fourier"
    LAPLACE = "laplace"
    COMPLEX_MERGE = "complex_merge"
    IMAGE_MERGE = "image_merge"
    DATA_CONVERSION = "data_conversion"
    CLOUD_OUTLIERS = "cloud_outliers"
    REMOVE_COLORS = "remove_colors"


class JobSignals(QtCore.QObject):
    """Deliver worker results to slots on the GUI thread."""

    done = QtCore.Signal(int, str, object)
    failed = QtCore.Signal(int, str, str)


class Job(QtCore.QRunnable):
    """Run one immutable operation with queued result/error signals.

    Args:
        number: Unique generation identifier.
        kind: Load or frame task category.
        work: CPU/file operation; must not access Qt widgets or VTK objects.
    """

    def __init__(self, number: int, kind: JobKind, work: Callable[[], object]) -> None:
        super().__init__()
        self.number, self.kind, self.work = number, kind, work
        self.signals = JobSignals()

    def run(self) -> None:
        """Execute work in the pool and emit a result or readable failure."""
        try:
            result = self.work()
        except Exception as exc:
            self.signals.failed.emit(self.number, self.kind.value, f"{type(exc).__name__}: {exc}")
        else:
            self.signals.done.emit(self.number, self.kind.value, result)
