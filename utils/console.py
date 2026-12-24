"""Console formatting and terminal interaction helpers."""

import argparse
import datetime
import os
import re
import sys
import typing

from .ansi import *

_SGR = re.compile(r"\x1b\[[0-9;]*m")
_ENABLE_PROCESSED_OUTPUT = 0x0001
_ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004


class _HelpArgumentParser(argparse.ArgumentParser):
    """Keep authored help separate from argparse's validation and error usage."""

    _help_text: str | None = None

    def format_help(self) -> str:
        """Return the entry's help verbatim, with one trailing newline."""
        if self._help_text is None:
            return super().format_help()
        return self._help_text.rstrip() + "\n"


class Console:
    @staticmethod
    def argument_parser(help_text: str) -> argparse.ArgumentParser:
        """Create a parser whose -h/--help displays the supplied HELP string.

        Argument registration, validation, error usage and exit statuses retain
        argparse behavior. This method performs no parsing or I/O; callers add
        their arguments and call parse_args normally.
        """
        parser = _HelpArgumentParser()
        parser._help_text = help_text
        return parser

    @staticmethod
    def has_interactive_input() -> bool:
        """Return whether stdin can receive interactive terminal input.

        Windows NUL can report isatty() == True, so verify the underlying
        console handle as well. Redirected, closed, or missing stdin is false.
        This performs no reads and does not change terminal state.
        """
        return Console._terminal_mode(sys.stdin)

    @staticmethod
    def initialize_ansi_output() -> None:
        """Enable ANSI processing on each available Windows standard output stream."""
        if os.name == "nt":
            Console.enable_ansi_output(sys.stdout)
            Console.enable_ansi_output(sys.stderr)

    @staticmethod
    def print_help_and_exit(help_text: str) -> typing.NoReturn:
        """Print authored help on a direct startup path that bypasses main()."""
        Console.initialize_ansi_output()
        print(help_text)
        raise SystemExit(0)

    @staticmethod
    def enable_ansi_output(stream: typing.TextIO | None) -> bool:
        """Return whether a terminal can use ANSI output, enabling it on Windows."""
        flags = _ENABLE_PROCESSED_OUTPUT | _ENABLE_VIRTUAL_TERMINAL_PROCESSING
        return Console._terminal_mode(stream, enable_flags=flags)

    @staticmethod
    def _terminal_mode(stream: typing.TextIO | None, *, enable_flags: int = 0) -> bool:
        try:
            if stream is None or stream.closed or not stream.isatty():
                return False
            if os.name != "nt":
                return True
            import ctypes
            import msvcrt

            handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
            mode = ctypes.c_ulong()
            get_mode = ctypes.windll.kernel32.GetConsoleMode
            get_mode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
            get_mode.restype = ctypes.c_int
            if not get_mode(handle, ctypes.byref(mode)):
                return False
            desired = mode.value | enable_flags
            if desired == mode.value:
                return True
            set_mode = ctypes.windll.kernel32.SetConsoleMode
            set_mode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            set_mode.restype = ctypes.c_int
            return bool(set_mode(handle, desired))
        except (AttributeError, OSError, ValueError):
            return False

    @staticmethod
    def format_size(size_bytes: typing.Union[int, float], precision: int = 1) -> str:
        """Format a byte count using binary units from B through PB."""
        if size_bytes < 0:
            raise ValueError("size_bytes cannot be negative")
        if precision < 0:
            raise ValueError("precision cannot be negative")

        value = float(size_bytes)
        units = ("B", "KB", "MB", "GB", "TB", "PB")
        for index, unit in enumerate(units):
            if value < 1024 or index == len(units) - 1:
                if unit == "B":
                    return f"{value:.0f} {unit}"
                return f"{value:.{precision}f} {unit}"
            value /= 1024
        raise RuntimeError("Unreachable size-formatting state.")

    @staticmethod
    def get_time_str() -> str:
        """Return current time as ``YYYY-MM-DD HH:MM:SS`` string."""
        return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def resolve_ansi_color(name: str) -> str:
        """Resolve an ANSI foreground/background color constant by name.

        Args:
            name: Exact project color constant name, such as ``"FLYellow"``,
                ``"BBlue"``, or ``"CRst"``.

        Returns:
            The ANSI escape sequence stored in the named constant.

        Raises:
            ValueError: If ``name`` does not identify a supported ANSI color
                or reset constant.
        """
        normalized_name = name.strip()
        value = globals().get(normalized_name)
        is_color_name = normalized_name.startswith(("F", "B")) or normalized_name == "CRst"
        if (
            not is_color_name
            or not isinstance(value, str)
            or not value.startswith("\033[")
            or not value.endswith("m")
        ):
            raise ValueError(f"Unknown ANSI color name: {name}")
        return value

    @staticmethod
    def get_terminal_width() -> int:
        """Return the current terminal width (columns), or a conservative default.

        Returns ``os.get_terminal_size().columns`` on success, or 120 when the
        size cannot be queried.
        """
        try:
            return os.get_terminal_size().columns
        except OSError:
            return 120

    @staticmethod
    def display_width(s: str) -> int:
        """Calculate the display width of *s* in a terminal.

        CJK full-width / wide characters count as 2 columns; everything else
        counts as 1 column.  Uses :func:`unicodedata.east_asian_width`.
        """
        try:
            import unicodedata
        except ImportError:
            return len(s)

        w = 0
        for ch in s:
            ea = unicodedata.east_asian_width(ch)
            w += 2 if ea in ("W", "F") else 1
        return w

    @staticmethod
    def display_rows(text: str, columns: int) -> int:
        """Count terminal rows occupied by colored text, including soft wraps.

        Exclude the newline printed after the text. Blank lines occupy one row.
        """
        columns = max(1, columns)
        return sum(max(1, (Console.display_width(line) + columns - 1) // columns)
                   for line in _SGR.sub("", text).split("\n"))

    @staticmethod
    def print_banner(title: str, width: int = 60, color_ansi_esc: typing.Optional[str] = f"{FLYellow}") -> None:
        """Print *title* centered inside a double-line box-drawing banner.

        The box uses ``╔`` / ``╗`` / ``╚`` / ``╝`` / ``║`` / ``═`` characters.
        CJK full-width characters in *title* are counted as 2 columns via
        :meth:`display_width`. If the title's display width exceeds *width*,
        the box is extended with at least 4 ``═`` characters flanking each side.

        :param title: Text to display centered in the banner.
        :param width: Desired total width of the box (border included).
                      Defaults to 40; may be extended if *title* is too long.
        :param color_ansi_esc: ANSI escape sequence for the box colour.
                               Defaults to :data:`FLYellow`.  Pass ``None`` for no colour.
        """
        if color_ansi_esc is None:
            color_ansi_esc = ""
        title_width = Console.display_width(title)
        # Content area: at least 8 (4 ═ padding each side) beyond title width
        min_content = title_width + 8
        content = max(width - 2, min_content)
        total = content + 2
        h_line = "═" * content
        left_pad = (content - title_width) // 2
        right_pad = content - title_width - left_pad
        print(f"{color_ansi_esc}╔{h_line}╗{CRst}")
        print(f"{color_ansi_esc}║{' ' * left_pad}{title}{' ' * right_pad}║{CRst}")
        print(f"{color_ansi_esc}╚{h_line}╝{CRst}")

    @staticmethod
    def print_separator(width: int = 50, color_ansi_esc: typing.Optional[str] = f"{FLYellow}", indent: int = 0) -> None:
        """Print a horizontal separator line using ``─`` characters.

        :param width: Width of the line in columns. Defaults to 50.
                      When 0 or ``None``, uses :meth:`get_terminal_width`.
        :param color_ansi_esc: ANSI escape sequence for the line colour.
                               Defaults to :data:`FLYellow`.  Pass ``None`` for no colour.
        :param indent: Number of leading spaces before the separator. Defaults to 0.
        """
        if not width:
            width = Console.get_terminal_width()
        if color_ansi_esc is None:
            color_ansi_esc = ""
        print(f"{' ' * indent}{color_ansi_esc}{'─' * width}{CRst}")

    @staticmethod
    def print_error_and_exit(msg: str, code: int = 1) -> typing.NoReturn:
        """Print a red error message and call ``exit(code)``."""
        print(f"{FLRed}Error: {msg}{CRst}")
        raise SystemExit(code)

    @staticmethod
    def print_keyboard_interrupt_message_and_exit(key : str = "Ctrl+C") -> None:
        """Print a standardized message for KeyboardInterrupt exceptions."""
        print(f"\n{FLGreen}[Exit by {FLYellow}{key}{FLGreen}]{CRst}")


    @staticmethod
    def print_exit_message(msg: str = "Bye.") -> None:
        """Print a standardized exit message without calling ``exit()``."""
        print(f"{FLGreen}{msg}{CRst}")

    @staticmethod
    def print_exit_message_and_exit(
        msg: str = "Exiting.",
        color_ansi_esc: typing.Optional[str] = f"{FLGreen}",
        exit_code: int = 0
    ) -> None:
        """Print a standardized exit message and call ``exit(0)``."""
        if color_ansi_esc is None:
            color_ansi_esc = ""
        print(f"{color_ansi_esc}{msg}{CRst}")
        sys.exit(exit_code)


    @staticmethod
    def set_locale_utf8() -> None:
        """Set console to UTF-8 mode (Windows: chcp 65001 + en_US.UTF-8 locale)."""
        if os.name == 'nt':
            os.system('chcp 65001 > nul')
            try:
                import locale
                locale.setlocale(locale.LC_ALL, 'en_US.UTF-8')
            except Exception as e:
                print(f"{FLRed}Warning: Failed to set locale to UTF-8: {e}{CRst}")
        print(f"UTF-8 test: 中文한글🤣")

    @staticmethod
    def print_argv_list() -> None:
        """Print ``sys.argv`` with index and color formatting."""
        print(f"{FLYellow}Command line arguments:{CRst}")
        for i, arg in enumerate(sys.argv):
            print(f"  argv[{FLYellow}{i}{CRst}]: {FLCyan}{arg}{CRst}")
