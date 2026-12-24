"""Single-line terminal progress for command-line batches."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sized
from contextlib import contextmanager
from functools import cache
import os
import re
import subprocess
import sys
import time
from types import TracebackType
from typing import TYPE_CHECKING, Self, TextIO, cast

from .ansi import CEraseLine
from .console import Console

if TYPE_CHECKING:
    from tqdm import tqdm


_INTERVAL = 0.1
_CONTROLS = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|[\x00-\x1f\x7f-\x9f]")


def _columns(stream: TextIO) -> int:
    try:
        return max(1, os.get_terminal_size(stream.fileno()).columns - 1)
    except (AttributeError, OSError, ValueError):
        return 79


@cache
def _terminal_bar() -> type[tqdm]:
    # Keep importing utils and displaying help independent of optional packages.
    from tqdm import tqdm
    from tqdm.utils import disp_trim

    class TerminalBar(tqdm):
        @staticmethod
        def status_printer(file: object) -> Callable[[str], None]:
            stream = cast(TextIO, file)  # The bar always wraps interactive stderr.
            # Padding to the *previous* width wraps after a terminal resize.
            def render(frame: str) -> None:
                stream.write("\r" + CEraseLine + disp_trim(frame, _columns(stream)))
                stream.flush()

            return render

    return TerminalBar


class Progress:
    """Show a transient tqdm bar on interactive stderr, with optional status text.

    Use as a context manager for manual updates. A missing tqdm installation
    or an unavailable terminal leaves the operation and its results intact.
    """

    def __init__(self, description: str, unit: str, total: int | None = None, *,
                 initial: int = 0, enabled: bool = True) -> None:
        self.description = description
        self.unit = unit
        self.total = total
        self.initial = initial
        self.enabled = enabled
        self._bar: tqdm | None = None
        self._next_status = 0.0

    def __enter__(self) -> Self:
        if self.enabled and Console.enable_ansi_output(sys.stderr):
            try:
                bar = _terminal_bar()
            except ImportError:
                return self
            self._bar = bar(desc=self.description, unit=self.unit, total=self.total,
                            initial=self.initial, file=sys.stderr, leave=False, dynamic_ncols=True)
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None,
                 traceback: TracebackType | None) -> None:
        if self._bar is not None:
            self._bar.close()
            self._bar = None

    def status(self, text: str, *, force: bool = False) -> None:
        """Throttle frequent details, or force a redraw for a new processing stage."""
        if self._bar is None:
            return
        now = time.monotonic()
        if not force and now < self._next_status:
            return
        from tqdm.utils import disp_trim

        self._next_status = now + _INTERVAL
        width = _columns(sys.stderr) // 3
        detail = _CONTROLS.sub(" ", text[:width * 4]).strip()
        self._bar.set_postfix_str(disp_trim(detail[:width], width))

    def update(self, count: int = 1) -> None:
        """Count completed work, including attempts that returned an error."""
        if self._bar is not None:
            self._bar.update(count)

    def clear(self) -> None:
        """Make room for an interactive prompt or a command owning the terminal."""
        if self._bar is not None:
            self._bar.clear()
            self._next_status = 0.0

    @staticmethod
    @contextmanager
    def external_output() -> Iterator[None]:
        """Suspend active bars while another writer owns the terminal."""
        try:
            bar = _terminal_bar()
        except ImportError:
            yield
        else:
            with bar.external_write_mode():
                yield

    def run(self, command: list[str]) -> int:
        """Stream a noninteractive command's chatter into the status field.

        Return its exit code. Keep a bounded diagnostic tail on failure, even
        when stderr is redirected. Use normal subprocess I/O for prompts and
        commands whose output is itself the requested result.
        """
        tail: deque[str] = deque(maxlen=6)
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace") as child:
            assert child.stdout is not None
            try:
                while chunk := child.stdout.readline(4096):
                    if detail := chunk.strip():
                        self.status(detail)
                        tail.append(detail)
                code = child.wait()
            except BaseException:
                child.kill()
                raise
        if code:
            for detail in tail:
                self.write(_CONTROLS.sub(" ", detail), file=sys.stderr)
        return code

    @staticmethod
    def write(message: str, *, file: TextIO | None = None) -> None:
        """Keep a result or diagnostic on its own line without damaging a bar."""
        try:
            bar = _terminal_bar()
        except ImportError:
            print(message, file=file)
        else:
            bar.write(message, file=file)

    @classmethod
    def track[T](cls, items: Iterable[T], description: str, unit: str, *,
                 label: Callable[[T], str] | None = None, total: int | None = None,
                 initial: int = 0, enabled: bool = True) -> Iterator[T]:
        """Yield items once, counting each after its consumer finishes.

        Unsized iterables stream without a preliminary pass. For resumed work,
        initial counts previously completed items and total includes them.
        """
        if total is None and isinstance(items, Sized):
            total = initial + len(items)
        with cls(description, unit, total, initial=initial, enabled=enabled) as progress:
            if progress._bar is None:
                yield from items
                return
            for item in items:
                if label is not None and time.monotonic() >= progress._next_status:
                    progress.status(label(item))
                yield item
                progress.update()
