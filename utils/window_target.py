"""Identify and recheck an external desktop window without importing Qt."""

import sys
from dataclasses import dataclass, field
from typing import Any, Protocol


type Rect = tuple[int, int, int, int]  # x, y, width, height in native desktop coordinates


@dataclass(frozen=True)
class WindowTarget:
    """A top-level window. Its caption may change without changing identity."""

    id: int
    pid: int
    title: str = field(compare=False)
    kind: str = field(compare=False)
    ax_window: Any = field(default=None, compare=False, repr=False)

    # AX-only windows have no public number. Compare their retained elements too:
    # different windows in one process can have the same Core Foundation hash.
    _ax_identity: Any = field(init=False, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_ax_identity", self.ax_window if self.id < 0 else None)

    @property
    def native_id(self) -> int | None:
        """Return the HWND or CGWindowID, if the OS supplied one."""
        return self.id if self.id > 0 else None

    @property
    def label(self) -> str:
        if sys.platform == "darwin":
            app = f"PID:{self.pid}, {self.kind}"
            if self.native_id is not None:
                app = f"ID:{self.id}, {app}"
            return app + (f" — {self.title}" if self.title else "")
        return f"ID:0x{self.id:08X}, {self.title or self.kind}"


class WindowLookup(Protocol):
    """Native operations needed by a picker or a repeated window capture."""

    def at_pointer(self) -> WindowTarget | None:
        """Return the top-level external window at the native cursor position."""
        ...

    def checked(self, target: WindowTarget) -> WindowTarget:
        """Refresh the identity or raise RuntimeError if the target is gone."""
        ...

    def frame(self, target: WindowTarget) -> tuple[Rect, int]:
        """Return visible native desktop bounds and the inward outline thickness."""
        ...


def window_lookup() -> WindowLookup:
    """Load the Windows or macOS backend for the current desktop on demand."""
    if sys.platform == "win32":
        from . import _window_target_windows
        return _window_target_windows
    if sys.platform == "darwin":
        from . import _window_target_macos
        return _window_target_macos
    raise RuntimeError("Window picking requires Windows or macOS.")
