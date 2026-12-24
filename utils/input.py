"""Interactive terminal input helpers."""

import glob as glob_module
from enum import StrEnum
import math
import os
from pathlib import Path
import re
import sys
import typing

from .ansi import *
from .console import Console
from .menu import Menu
from .menu_option import MenuOption
from .path_text import TerminalPathBatch
from .paths import Paths


class RangeParity(StrEnum):
    """Parity of literal integers or resolved, displayed item numbers."""

    ODD = "odd"
    EVEN = "even"


class _PathExpansionChoice:
    """Remember how to handle existing names that also expand, for one input batch."""

    def __init__(self, *, batch: bool = False) -> None:
        self._batch = batch
        self._literal: bool | None = None

    def prefer_literal(self, path: str, expansion: str) -> bool:
        """Only apply the choice where an existing path would be replaced."""
        if not os.path.lexists(path):
            return False
        if not expansion:
            return True
        if self._literal is None:
            if not Console.has_interactive_input():
                self._literal = True
                return True
            print(f"{FLYellow}Existing path:{CRst} {FGray}{path}{CRst}")
            print(f"{FLYellow}Expansion:{CRst} {FGray}{expansion}{CRst}")
            self._literal = Input._select_path_action(
                [
                    MenuOption(["L", "LITERAL"], "Use the existing path", "literal"),
                    MenuOption(["E", "EXPAND"], "Expand", "expand"),
                ],
                prompt="Choose for all expansion conflicts in this list" if self._batch else "Choose a path",
                default_key="L",
            ) == "literal"
        return self._literal


class Input:
    @staticmethod
    def parse_color(text: str) -> tuple[float, float, float]:
        """Parse an opaque RGB color into normalized red, green and blue values.

        Args:
            text: ``R, G, B`` (channels from 0 to 255), ``#RGB``, ``#RRGGBB``,
                or CSS-style ``rgb(R, G, B)`` / ``rgb(R G B)``. RGB functions
                also accept percentages from 0% to 100%; comma-separated
                functions require all channels to use the same unit. Decimal
                channels and surrounding whitespace are allowed. This is a
                strict RGB subset, not a full CSS color parser: named colors,
                alpha, other color spaces and CSS expressions are unsupported.

        Returns:
            A three-float tuple with each channel in [0, 1]. Numeric channels
            always use the 0-255 scale, so ``1, 0, 0`` is dark red, not full red.

        Raises:
            ValueError: If the input is empty, malformed, unsupported, non-finite
                or out of range. Values are rejected rather than clamped.

        This pure helper has no I/O or other side effects and needs no packages.
        """
        value = text.strip()
        if re.fullmatch(r"#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?", value):
            digits = value[1:]
            if len(digits) == 3:
                digits = "".join(char * 2 for char in digits)
            return (int(digits[0:2], 16) / 255, int(digits[2:4], 16) / 255,
                    int(digits[4:6], 16) / 255)

        function = re.fullmatch(r"rgb\((.*)\)", value, re.IGNORECASE | re.DOTALL)
        body = function[1].strip() if function else value
        comma_separated = "," in body
        parts = [part.strip() for part in body.split(",")] if comma_separated else body.split()
        number_pattern = r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
        if (len(parts) != 3 or (not function and not comma_separated)
                or any(re.fullmatch(f"{number_pattern}%?", part) is None for part in parts)):
            raise ValueError("Use R, G, B; #RGB; #RRGGBB; or rgb(R, G, B) / rgb(R G B).")
        percentages = [part.endswith("%") for part in parts]
        if (not function and any(percentages)) or (comma_separated and len(set(percentages)) > 1):
            raise ValueError("Percentages require rgb(); comma-separated rgb() cannot mix units.")
        channels: list[float] = []
        for part, percentage in zip(parts, percentages):
            channel = float(part.removesuffix("%"))
            maximum = 100 if percentage else 255
            if not math.isfinite(channel) or not 0 <= channel <= maximum:
                raise ValueError(f"RGB channels must be between 0 and {maximum}{'%' if percentage else ''}.")
            channels.append(channel / maximum)
        return channels[0], channels[1], channels[2]

    #* ============ 密码输入 ============
    @staticmethod
    def input_password(prompt: str = "Enter password") -> str:
        """Read a password from stdin without echoing characters.

        On Windows, falls back to plain ``input()`` when stdin is not a console
        (e.g. piped input).
        """
        if sys.platform == "win32":
            if not sys.stdin.isatty():
                return input(f"{FLYellow}{prompt}: {CRst}")
            import msvcrt
            print(f"{FLYellow}{prompt}: {CRst}", end="", flush=True)
            chars: list[str] = []
            while True:
                ch = msvcrt.getwch()
                if ch in ("\r", "\n"):
                    print()
                    break
                if ch == "\x08":  # backspace
                    if chars:
                        chars.pop()
                        print("\b \b", end="", flush=True)
                elif ch == "\x03":  # Ctrl+C
                    print("^C")
                    raise KeyboardInterrupt
                else:
                    chars.append(ch)
                    print("*", end="", flush=True)
            return "".join(chars)
        else:
            import termios
            import tty
            print(f"{FLYellow}{prompt}: {CRst}", end="", flush=True)
            fd = sys.stdin.fileno()
            old = termios.tcgetattr(fd)
            try:
                tty.setraw(fd)
                chars: list[str] = []
                while True:
                    b = sys.stdin.buffer.read(1)
                    if not b:
                        break
                    ch = b.decode("utf-8", errors="replace")
                    if ch in ("\r", "\n"):
                        print()
                        break
                    if ch == "\x7f":  # backspace
                        if chars:
                            chars.pop()
                            print("\b \b", end="", flush=True)
                    elif ord(ch) < 32:  # control char
                        pass
                    else:
                        chars.append(ch)
                        print("*", end="", flush=True)
                return "".join(chars)
            finally:
                termios.tcsetattr(fd, termios.TCSADRAIN, old)

    #* ============ 通用文本输入 ============
    @typing.overload
    @staticmethod
    def prompt(
        prompt_text: str,
        *,
        default: str = "",
        transform: typing.Optional[typing.Callable[[str], str]] = None,
        separator: None = None,
        deduplicate: bool = False,
        strip: bool = True,
    ) -> str: ...

    @typing.overload
    @staticmethod
    def prompt(
        prompt_text: str,
        *,
        default: str = "",
        transform: typing.Optional[typing.Callable[[str], str]] = None,
        separator: str,
        deduplicate: bool = False,
    ) -> list[str]: ...

    @staticmethod
    def prompt(
        prompt_text: str,
        *,
        default: str = "",
        transform: typing.Optional[typing.Callable[[str], str]] = None,
        separator: typing.Optional[str] = None,
        deduplicate: bool = False,
        strip: bool = True,
    ) -> typing.Union[str, list[str]]:
        """Prompt for text, optionally splitting it into a list.

        Args:
            prompt_text: The full prompt string (including formatting).
            default: Value returned when the user presses Enter without input.
            transform: Optional callable applied to the input string, or to
                each non-empty item when *separator* is set.
            separator: Split input on this string and return a list. Empty
                items are discarded. ``None`` preserves the ordinary string
                return behavior.
            deduplicate: Remove duplicate items while preserving input order.
                Only applies when *separator* is set.
            strip: Trim a single text value before transforming it. Set False
                when the parser needs escaped whitespace. Blank input still
                selects the default.

        Returns:
            The user's input (or *default* if empty), either as a string or a
            list of stripped non-empty items.
        """
        if separator == "":
            raise ValueError("separator cannot be empty")

        raw = input(prompt_text)
        value = raw.strip()
        if not value:
            value = default
        elif not strip:
            value = raw
        if separator is None:
            return transform(value) if transform is not None else value

        items: list[str] = []
        for raw_item in value.split(separator):
            item = raw_item.strip()
            if not item:
                continue
            if transform is not None:
                item = transform(item)
            if not deduplicate or item not in items:
                items.append(item)
        return items

    @staticmethod
    def merge_integer_ranges(values: typing.Iterable[int]) -> tuple[tuple[int, int], ...]:
        """Merge integers into sorted, inclusive ranges after deduplication.

        Args:
            values: Any iterable of integers, including negatives and zero.
                Values may be unsorted or repeated; generators are consumed once.

        Returns:
            Tuples of (first, last) endpoints in ascending order. A singleton
            has equal endpoints; empty input returns (). For example,
            ``[5, 2, 1, 2, 3]`` yields ``((1, 3), (5, 5))``.

        This pure helper does not read input, print, or modify the input
        collection. Unlike parse_integer_ranges, it normalizes order and removes
        duplicates; it describes a selection rather than preserving a sequence.
        """
        numbers = iter(sorted(set(values)))
        first = next(numbers, None)
        if first is None:
            return ()
        spans: list[tuple[int, int]] = []
        start = end = first
        for number in numbers:
            if number == end + 1:
                end = number
            else:
                spans.append((start, end))
                start = end = number
        spans.append((start, end))
        return tuple(spans)

    @staticmethod
    def format_integer_ranges(ranges: typing.Iterable[tuple[int, int]]) -> str:
        """Format inclusive integer endpoint pairs as a comma-separated expression.

        Args:
            ranges: Iterable of (first, last) integer pairs. Negative and zero
                endpoints, descending ranges, and repeated ranges are supported.
                Generators are consumed once; order and duplicates are preserved.

        Returns:
            Text accepted by parse_integer_ranges with its default settings.
            Equal endpoints become one number: ``((1, 3), (5, 5))`` becomes
            ``"1-3,5"``. Empty input returns an empty string. Ranges are neither
            expanded nor merged; use merge_integer_ranges first to normalize
            an integer selection.

        This pure helper does not read input, print, or modify the input collection.
        """
        return ",".join(str(first) if first == last else f"{first}-{last}" for first, last in ranges)

    @staticmethod
    def _parse_range_tokens(text: str, number_pattern: str) -> tuple[tuple[str, str], ...]:
        """Split signed endpoint tokens using the caller's numeric grammar."""
        if not text.strip():
            return ()
        spans: list[tuple[str, str]] = []
        for part in text.split(","):
            match = re.fullmatch(
                rf"\s*({number_pattern})\s*(?:-\s*({number_pattern})\s*)?", part, re.IGNORECASE,
            )
            if match is None:
                raise ValueError(f"Invalid selection: {part!r}. Use numbers or ranges such as 1-3,-1.")
            first = match.group(1)
            spans.append((first, match.group(2) or first))
        return tuple(spans)

    @staticmethod
    def _parse_integer_spans(text: str) -> tuple[tuple[int, int], ...]:
        """Parse signed endpoints without expanding ranges or interpreting indexes."""
        return tuple((int(first), int(last)) for first, last in Input._parse_range_tokens(text, r"[+-]?[0-9]+"))

    @staticmethod
    def _range_parity(
        text: str, parity: RangeParity | None, allow_parity: bool,
    ) -> tuple[str, RangeParity | None]:
        """Separate one optional parity suffix and reject conflicting filters."""
        if parity is not None and not isinstance(parity, RangeParity):
            raise ValueError("parity must be RangeParity.ODD, RangeParity.EVEN, or None.")
        if "|" not in text:
            return text, parity
        if not allow_parity:
            raise ValueError("Parity suffixes are disabled when allow_parity=False.")
        expression, suffix = text.split("|", 1)
        try:
            selected = RangeParity(suffix.strip().casefold())
        except ValueError:
            raise ValueError("Append one |odd or |even suffix to the selection.") from None
        if parity is not None and parity != selected:
            raise ValueError("The parity suffix conflicts with the parity argument.")
        if not expression.strip():
            raise ValueError("Enter a selection before |odd or |even.")
        return expression, selected

    @staticmethod
    def _filter_range_parity(
        values: typing.Iterable[int], parity: RangeParity | None, *, number_offset: int = 0,
    ) -> tuple[int, ...]:
        """Filter by displayed number while retaining values, order and duplicates."""
        if parity is None:
            return tuple(values)
        remainder = 1 if parity == RangeParity.ODD else 0
        return tuple(value for value in values if (value + number_offset) % 2 == remainder)

    @staticmethod
    def _input_ranges[T](
        prompt: str,
        *,
        parser: typing.Callable[[str], tuple[T, ...]],
        default: str | None,
        hint: str,
    ) -> tuple[T, ...] | None:
        """Validate the default and share prompting, empty input, and retry handling."""
        default_values = parser(default or "")
        print(f"{FGray}{hint}{CRst}")
        while True:
            text = Input.prompt(f"{FLYellow}{prompt} {FGray}[{(default or '').strip() or 'none'}]{CRst} > ")
            if not text:
                return default_values or None
            try:
                return parser(text)
            except ValueError as exc:
                print(f"{FLRed}{exc}{CRst}")

    @staticmethod
    def parse_integer_ranges(
        text: str, *, allow_zero: bool = True,
        parity: RangeParity | None = None, allow_parity: bool = True,
    ) -> tuple[int, ...]:
        """Expand comma-separated integers and inclusive ranges into a sequence.

        Args:
            text: Signed integers or ranges such as ``-2-2,5,3-1``. Whitespace
                around numbers and separators is allowed. Empty text yields ().
            allow_zero: Whether zero is allowed, including inside a range.
                Defaults to True. Negative values are literal integers.
            parity: Optional RangeParity.ODD or RangeParity.EVEN value filter;
                None (default) keeps both. Order and duplicates are retained.
            allow_parity: Accept a case-insensitive trailing ``|odd`` / ``|even``
                in text (default True). False disables only suffix syntax.
                A suffix must agree with an explicit parity argument.

        Returns:
            Integers in input order, retaining duplicates. Ranges include both
            endpoints and may ascend or descend, e.g. ``2-0`` yields (2, 1, 0).

        Raises:
            ValueError: Malformed input, or a selection containing zero when
                allow_zero is False, invalid/disabled suffix, or conflicting
                filters. Input is validated before filtering.

        This parser does not read input or print anything.
        """
        text, parity = Input._range_parity(text, parity, allow_parity)
        values: list[int] = []
        for first, last in Input._parse_integer_spans(text):
            if not allow_zero and min(first, last) <= 0 <= max(first, last):
                raise ValueError("The selection contains zero; zero is invalid when allow_zero=False.")
            step = 1 if first <= last else -1
            values.extend(range(first, last + step, step))
        return Input._filter_range_parity(values, parity)

    @staticmethod
    def input_integer_ranges(
        prompt: str,
        *,
        allow_zero: bool = True,
        default: str | None = None,
        parity: RangeParity | None = None,
        allow_parity: bool = True,
    ) -> tuple[int, ...] | None:
        """Read an integer sequence, retrying invalid expressions.

        Args:
            prompt: Label describing the requested sequence.
            allow_zero: Allow zero, including inside ranges; defaults to True.
            default: Expression in parse_integer_ranges syntax used on Enter.
                None (the default), empty, or whitespace-only means no default.
            parity: Optional RangeParity filter, default None, as in the parser.
            allow_parity: Enable ``|odd`` / ``|even`` input suffixes by default;
                False disables suffix syntax but not the parity argument.

        Returns:
            Integers in input order, including duplicates; None on blank input
            without a nonempty default. Literal ``0`` returns (0,) when allowed.

        Raises:
            ValueError: Invalid default (checked before prompting).
            EOFError: Standard input closes before an answer is available.
            KeyboardInterrupt: The user cancels input.

        Prints syntax hints and validation errors; reads stdin through Input.prompt.
        """
        def parse(text: str) -> tuple[int, ...]:
            return Input.parse_integer_ranges(text, allow_zero=allow_zero, parity=parity, allow_parity=allow_parity)

        zero_hint = "Zero is allowed." if allow_zero else "Zero is invalid, including inside ranges."
        parity_hint = " Append |odd or |even to filter." if allow_parity else ""
        return Input._input_ranges(
            prompt, parser=parse, default=default,
            hint=f"Use 1,2 or -3--1,5-3; ranges include both ends. {zero_hint}{parity_hint}",
        )

    @staticmethod
    def parse_real_ranges(
        text: str, *, allow_zero: bool = True, allow_infinity: bool = True,
    ) -> tuple[tuple[float, float], ...]:
        """Parse closed real intervals without enumerating their contents.

        Args:
            text: Comma-separated numbers or ranges, e.g. ``13.5,14.5-15``,
                ``-2.5--1,0-3`` or ``-inf-inf``. Signed decimals and scientific
                notation are accepted; whitespace may surround separators.
            allow_zero: Whether intervals may contain zero, including their
                interior. Defaults to True; this never changes the number base.
            allow_infinity: Allow case-insensitive inf and infinity as unbounded
                endpoints (default True). Infinity alone is not a real interval.

        Returns:
            Inclusive (lower, upper) endpoint pairs as floats. Reversed endpoints
            are normalized, so ``1--1`` yields ((-1.0, 1.0),). A single finite
            number has equal endpoints. Keeps interval order and duplicates;
            does not merge overlaps. Empty text returns (). Use comparisons such
            as ``any(lower <= value <= upper for lower, upper in ranges)`` to
            test finite real values.

        Raises:
            ValueError: Invalid syntax, NaN, numeric overflow, disallowed zero or
                infinity, or an interval consisting only of an infinite endpoint.

        This pure parser does not read input or print anything. Values use Python
        float precision; unlike integer sequences, continuous ranges have no step.
        """
        pattern = r"[+-]?(?:(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?|inf(?:inity)?)"
        spans: list[tuple[float, float]] = []
        for first_text, last_text in Input._parse_range_tokens(text, pattern):
            endpoints: list[float] = []
            for token in (first_text, last_text):
                value = float(token)
                if math.isinf(value):
                    if "inf" not in token.casefold():
                        raise ValueError(f"Number exceeds floating-point range: {token!r}.")
                    if not allow_infinity:
                        raise ValueError("Infinite endpoints are invalid when allow_infinity=False.")
                endpoints.append(value)
            lower, upper = sorted(endpoints)
            if lower == upper and math.isinf(lower):
                raise ValueError("Infinity must bound a nonempty real interval, not stand alone.")
            if not allow_zero and lower <= 0 <= upper:
                raise ValueError("The selection contains zero; zero is invalid when allow_zero=False.")
            spans.append((lower, upper))
        return tuple(spans)

    @staticmethod
    def input_real_ranges(
        prompt: str, *, allow_zero: bool = True, allow_infinity: bool = True,
        default: str | None = None,
    ) -> tuple[tuple[float, float], ...] | None:
        """Read continuous real intervals, retrying invalid input.

        Args:
            prompt: Label describing the requested ranges.
            allow_zero: Allow zero anywhere in an interval (default True).
            allow_infinity: Allow inf / -inf as unbounded endpoints (default True).
            default: Expression in parse_real_ranges syntax used on Enter.
                None, empty, or whitespace-only means no default.

        Returns:
            Normalized float endpoint pairs, or None on blank input without a
            nonempty default. Literal ``0`` returns ((0.0, 0.0),) when allowed.

        Raises:
            ValueError: Invalid default (checked before prompting).
            EOFError: Standard input closes before an answer is available.
            KeyboardInterrupt: The user cancels input.

        Prints syntax hints and validation errors; reads stdin through Input.prompt.
        """
        def parse(text: str) -> tuple[tuple[float, float], ...]:
            return Input.parse_real_ranges(text, allow_zero=allow_zero, allow_infinity=allow_infinity)

        zero_hint = "Zero is allowed." if allow_zero else "Ranges must not contain zero."
        infinity_hint = "Use -inf or inf for unbounded ends." if allow_infinity else "Only finite endpoints are allowed."
        return Input._input_ranges(
            prompt, parser=parse, default=default,
            hint=f"Use 13.5,14.5-15 or -2.5--1; endpoints are inclusive and sorted. {zero_hint} {infinity_hint}",
        )

    @staticmethod
    def parse_index_ranges(
        text: str, *, item_count: int, allow_zero: bool = False,
        parity: RangeParity | None = None, allow_parity: bool = True,
    ) -> tuple[int, ...]:
        """Resolve item numbers and inclusive ranges to zero-based indexes.

        Args:
            text: Comma-separated selections such as ``1,2``, ``1-3,4``,
                ``-1,-2``, or ``-3--1``. Whitespace is allowed around numbers
                and separators. Negative numbers count from the end (-1 is
                the last item). ``all`` selects every item and ``none`` selects
                nothing (case-insensitive, each as a complete expression).
                Empty text also selects nothing.
            item_count: Total number of available items, at least zero.
            allow_zero: False (default) uses one-based numbers 1..item_count.
                True uses zero-based numbers 0..item_count-1 instead. Negative
                numbers count from the end in both modes.
            parity: Optional RangeParity.ODD or RangeParity.EVEN filter, default
                None. Uses resolved item numbers in the selected numbering mode,
                not positions in the selection or raw negative endpoints.
            allow_parity: Accept a trailing ``|odd`` / ``|even`` on numeric,
                all, or none selections (case-insensitive; default True).
                False disables only suffix syntax. A suffix must agree with
                an explicit parity argument.

        Returns:
            Sorted, unique zero-based indexes. Both range endpoints are included.

        Raises:
            ValueError: Negative item_count, malformed input, zero in one-based
                mode, an out-of-range endpoint, or a range whose resolved start
                follows its end. Endpoints are resolved before expansion, so
                ``1--1`` selects all items in one-based mode. Invalid/disabled
                suffixes or conflicting filters also raise. Validation precedes
                filtering; an invalid endpoint cannot be filtered away.

        This parser does not read input or print anything.
        """
        if item_count < 0:
            raise ValueError("item_count must be non-negative")
        text, parity = Input._range_parity(text, parity, allow_parity)
        first_number = 0 if allow_zero else 1
        keyword = text.strip().casefold()
        if keyword == "all":
            return Input._filter_range_parity(range(item_count), parity, number_offset=first_number)
        if keyword == "none":
            return ()
        last_number = item_count - 1 if allow_zero else item_count
        selected: set[int] = set()
        for first, last in Input._parse_integer_spans(text):
            for value in (first, last):
                if value == 0 and not allow_zero:
                    raise ValueError("Index 0 is invalid in one-based mode; zero is invalid when allow_zero=False.")
                if not (first_number <= value <= last_number or -item_count <= value < 0):
                    raise ValueError(f"Index {value} is outside {first_number}..{last_number} or -{item_count}..-1.")
            start = first - first_number if first >= 0 else item_count + first
            end = last - first_number if last >= 0 else item_count + last
            if start > end:
                raise ValueError(f"Range {first}-{last} starts after its end.")
            selected.update(range(start, end + 1))
        return Input._filter_range_parity(sorted(selected), parity, number_offset=first_number)

    @staticmethod
    def input_index_ranges(
        prompt: str,
        *,
        item_count: int,
        allow_zero: bool = False,
        default: str | None = None,
        parity: RangeParity | None = None,
        allow_parity: bool = True,
    ) -> tuple[int, ...] | None:
        """Prompt for item numbers/ranges, retrying malformed or out-of-range input.

        Args:
            prompt: Label describing the requested selection.
            item_count: Non-negative number of available items.
            allow_zero: False (default) uses one-based item numbers; True uses
                zero-based numbers. Negative numbers count from the end in both.
            default: Expression in parse_index_ranges syntax used on Enter.
                None (the default), empty, or whitespace-only means no default.
            parity: Optional RangeParity filter, default None; tests resolved
                item numbers using allow_zero, as in parse_index_ranges.
            allow_parity: Enable ``|odd`` / ``|even`` input suffixes by default;
                False disables suffix syntax but not the parity argument.

        Returns:
            Sorted, unique zero-based indexes from parse_index_ranges; None on
            blank input without a nonempty default.

        Raises:
            ValueError: Invalid item_count or default (checked before prompting).
            EOFError: Standard input closes before an answer is available.
            KeyboardInterrupt: The user cancels input.

        Prints syntax hints and validation errors; reads stdin through Input.prompt.
        """
        def parse(text: str) -> tuple[int, ...]:
            return Input.parse_index_ranges(
                text, item_count=item_count, allow_zero=allow_zero,
                parity=parity, allow_parity=allow_parity,
            )

        numbering = "zero-based (0 = first)" if allow_zero else "one-based (1 = first)"
        examples = "0,1 or 0-2,4" if allow_zero else "1,2 or 1-3,4"
        parity_hint = " Append |odd or |even to filter item numbers." if allow_parity else ""
        return Input._input_ranges(
            prompt, parser=parse, default=default,
            hint=f"{item_count} items, {numbering}; use {examples}, all, or none; -1 = last, -2 = second-last.{parity_hint}",
        )

    #* ============ 数字输入 ============
    @staticmethod
    def input_number(
        prompt: str,
        *,
        default: typing.Optional[typing.Union[int, float]] = None,
        min_value: typing.Optional[typing.Union[int, float]] = None,
        max_value: typing.Optional[typing.Union[int, float]] = None,
        min_value_allowed: bool = True,
        max_value_allowed: bool = True,
        allow_float: bool = True,
        allow_negative: bool = True,
        exit_on_empty: bool = True,
    ) -> typing.Union[int, float]:
        """Interactively read a number with validation.

        Empty input returns *default* when provided. If there is no default and
        *exit_on_empty* is True, the process exits cleanly; otherwise it re-prompts.
        Boundary inclusiveness is controlled by *min_value_allowed* and
        *max_value_allowed*. By default, bounds are inclusive.
        """
        if min_value is not None and max_value is not None and min_value > max_value:
            raise ValueError("min_value cannot be greater than max_value")
        if (
            min_value is not None
            and max_value is not None
            and min_value == max_value
            and (not min_value_allowed or not max_value_allowed)
        ):
            raise ValueError("empty numeric range: equal bounds must both be allowed")

        while True:
            default_hint = f" {FGray}[{default}]{CRst}" if default is not None else ""
            raw = input(f"{FLYellow}{prompt}{default_hint}: {CRst}").strip()

            if not raw:
                if default is not None:
                    value = default
                elif exit_on_empty:
                    print(f"{FLRed}Exiting.{CRst}")
                    sys.exit(0)
                else:
                    print(f"{FLRed}Input is required.{CRst}")
                    continue
            else:
                try:
                    if allow_float:
                        value = float(raw)
                    else:
                        if re.search(r"[.eE]", raw):
                            raise ValueError
                        value = int(raw, 10)
                except ValueError:
                    expected = "number" if allow_float else "integer"
                    print(f"{FLRed}Invalid {expected}: {FGray}{raw}{CRst}")
                    continue

            if not allow_negative and value < 0:
                print(f"{FLRed}Negative values are not allowed.{CRst}")
                continue
            if min_value is not None and (
                value < min_value or (value == min_value and not min_value_allowed)
            ):
                op = ">=" if min_value_allowed else ">"
                print(f"{FLRed}Value must be {op} {FLYellow}{min_value}{CRst}")
                continue
            if max_value is not None and (
                value > max_value or (value == max_value and not max_value_allowed)
            ):
                op = "<=" if max_value_allowed else "<"
                print(f"{FLRed}Value must be {op} {FLYellow}{max_value}{CRst}")
                continue

            if allow_float:
                return float(value)
            return int(value)

    @staticmethod
    def input_number_with_unit(
        prompt: str,
        *,
        default: typing.Optional[tuple[typing.Union[int, float], str]] = None,
        default_unit: typing.Optional[str] = None,
        allowed_units: typing.Optional[typing.Iterable[str]] = None,
        min_value: typing.Optional[typing.Union[int, float]] = None,
        max_value: typing.Optional[typing.Union[int, float]] = None,
        min_value_allowed: bool = True,
        max_value_allowed: bool = True,
        allow_float: bool = True,
        allow_negative: bool = True,
        allow_unit_only: bool = True,
        exit_on_empty: bool = True,
    ) -> tuple[typing.Union[int, float], str]:
        """Interactively read a number followed by a unit.

        Accepts inputs with or without a space between number and unit, such as
        ``90deg`` or ``90 deg``. If *default_unit* is provided, the unit may be
        omitted. Unit strings may not contain ``,`` or ``.``. Boundary
        inclusiveness is controlled by *min_value_allowed* and
        *max_value_allowed*. By default, bounds are inclusive.
        """
        if min_value is not None and max_value is not None and min_value > max_value:
            raise ValueError("min_value cannot be greater than max_value")
        if (
            min_value is not None
            and max_value is not None
            and min_value == max_value
            and (not min_value_allowed or not max_value_allowed)
        ):
            raise ValueError("empty numeric range: equal bounds must both be allowed")

        allowed: typing.Optional[set[str]] = None
        if allowed_units is not None:
            allowed = {u.lower() for u in allowed_units}
            for unit in allowed:
                if "," in unit or "." in unit:
                    raise ValueError("unit must not contain ',' or '.'")

        if default_unit is not None and ("," in default_unit or "." in default_unit):
            raise ValueError("unit must not contain ',' or '.'")

        number_pattern = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
        full_pattern = re.compile(rf"^\s*({number_pattern})\s*([^\s,.]+)?\s*$")
        unit_only_pattern = re.compile(r"^\s*([^\s,.]+)\s*$")

        while True:
            default_hint = ""
            if default is not None:
                default_hint = f" {FGray}[{default[0]}{default[1]}]{CRst}"
            raw = input(f"{FLYellow}{prompt}{default_hint}: {CRst}").strip()

            if not raw:
                if default is not None:
                    number, unit = default
                elif exit_on_empty:
                    print(f"{FLRed}Exiting.{CRst}")
                    sys.exit(0)
                else:
                    print(f"{FLRed}Input is required.{CRst}")
                    continue
            else:
                match = full_pattern.match(raw)
                if match:
                    number_raw = match.group(1)
                    unit = match.group(2) or default_unit
                    if unit is None:
                        print(f"{FLRed}Unit is required.{CRst}")
                        continue
                    try:
                        if allow_float:
                            number = float(number_raw)
                        else:
                            if re.search(r"[.eE]", number_raw):
                                raise ValueError
                            number = int(number_raw, 10)
                    except ValueError:
                        expected = "number" if allow_float else "integer"
                        print(f"{FLRed}Invalid {expected}: {FGray}{number_raw}{CRst}")
                        continue
                elif allow_unit_only:
                    unit_match = unit_only_pattern.match(raw)
                    if not unit_match:
                        print(f"{FLRed}Invalid number with unit: {FGray}{raw}{CRst}")
                        continue
                    number = 1.0 if allow_float else 1
                    unit = unit_match.group(1)
                else:
                    print(f"{FLRed}Invalid number with unit: {FGray}{raw}{CRst}")
                    continue

            unit = str(unit)
            if "," in unit or "." in unit:
                print(f"{FLRed}Unit must not contain ',' or '.': {FGray}{unit}{CRst}")
                continue

            unit_key = unit.lower()
            if allowed is not None and unit_key not in allowed:
                print(f"{FLRed}Invalid unit. Try {FLYellow}{', '.join(sorted(allowed))}{CRst}")
                continue
            if not allow_negative and number < 0:
                print(f"{FLRed}Negative values are not allowed.{CRst}")
                continue
            if min_value is not None and (
                number < min_value or (number == min_value and not min_value_allowed)
            ):
                op = ">=" if min_value_allowed else ">"
                print(f"{FLRed}Value must be {op} {FLYellow}{min_value}{CRst}")
                continue
            if max_value is not None and (
                number > max_value or (number == max_value and not max_value_allowed)
            ):
                op = "<=" if max_value_allowed else "<"
                print(f"{FLRed}Value must be {op} {FLYellow}{max_value}{CRst}")
                continue

            if allow_float:
                return float(number), unit_key
            return int(number), unit_key

    #* ============ 输出路径解析工具 ============
    @staticmethod
    def _find_available_path(base_path: str) -> str:
        """Find the first non-existing path by appending _2, _3, etc. to the base path."""
        try:
            return str(Paths.available_path(base_path, start=2, limit=500))
        except FileExistsError:
            print(f"{FLRed}Cannot find an available path: over 500 variants of '{FGray}{base_path}{CRst}' already exist. Please enter a path manually.{CRst}")
            return base_path

    @staticmethod
    def _prompt_and_normalize_path(
        default_path: str,
        prompt: str,
        *,
        expand_env_vars: bool,
    ) -> str:
        """Prompt for one path and return its normalized absolute form."""
        default_hint = f" {FGray}[{default_path}]{CRst}" if default_path else ""
        while True:
            user_path = Input.prompt(
                f"{FLYellow}{prompt}{default_hint}: {CRst}",
                default=default_path,
                strip=False,
            )
            paths = Input._decode_path_input(
                [user_path], single=True, interactive=Console.has_interactive_input(),
            )
            if paths is None:
                continue
            if not paths:
                print(f"{FLRed}Input is required.{CRst}")
                continue
            try:
                return Input._normalize_path(
                    paths[0],
                    base_dir=os.path.dirname(default_path) or ".",
                    expand_env_vars=expand_env_vars,
                )
            except ValueError as exc:
                print(f"{FLRed}Invalid path: {exc}{CRst}")

    @staticmethod
    def _normalize_path(
        path: str,
        *,
        base_dir: str,
        expand_env_vars: bool,
        expansion_choice: _PathExpansionChoice | None = None,
    ) -> str:
        """Resolve a decoded path, checking for a literal name only if expansion changes it."""
        normalized = Paths.resolve_vars(path) if expand_env_vars else os.path.expanduser(path)
        if normalized != path:
            literal = path if os.path.dirname(path) else os.path.join(base_dir, path)
            if (expansion_choice or _PathExpansionChoice()).prefer_literal(literal, normalized):
                return os.path.abspath(literal)
        if not normalized:
            raise ValueError(f"Path expands to an empty string: {path!r}")
        if os.path.dirname(normalized) == "":
            normalized = os.path.join(base_dir, normalized)
        return os.path.abspath(normalized)

    @staticmethod
    def _path_status(path: str, path_type: str) -> tuple[bool, bool]:
        """Return ``(exists, matches_type)`` for a supported path type."""
        if path_type not in {"file", "dir", "link", "any"}:
            raise ValueError(f"Unsupported path_type: {path_type}")
        exists = os.path.lexists(path) if path_type == "link" else os.path.exists(path)
        if path_type == "any":
            matches_type = exists
        elif path_type == "link":
            matches_type = Paths.is_symlink_or_junction(path)
        elif path_type == "file":
            matches_type = os.path.isfile(path)
        else:
            matches_type = os.path.isdir(path)
        return exists, matches_type

    @staticmethod
    def _describe_path_kind(path: str) -> str:
        """Return a short description of the filesystem entry at *path*."""
        if os.path.islink(path):
            return "symlink"
        if os.path.isjunction(path):
            return "junction"
        if os.path.isdir(path):
            return "folder"
        if os.path.isfile(path):
            return "file"
        return "non-regular filesystem entry"

    @staticmethod
    def _select_path_action(
        options: list[MenuOption],
        *,
        prompt: str,
        default_key: str,
        inline: bool = True,
    ) -> str:
        """Display a path-resolution action menu and return its action value."""
        action = Menu.select(
            options,
            prompt=prompt,
            required=True,
            default_key=default_key,
            inline=inline,
            separator=False,
        )
        if not isinstance(action, str):
            raise RuntimeError("Path action menu returned an invalid value.")
        return action

    @staticmethod
    def resolve_output_path(default_path: str, prompt: str = "Enter output path", path_type: str = "file") -> str:
        """Interactive output path resolution with automatic collision avoidance.

        Args:
            default_path: The base suggested path.
            prompt: Prompt text shown to the user.
            path_type: ``"file"`` — checks that the parent directory exists (prompts to
                create if missing), then checks the file itself for collisions.
                ``"dir"`` — checks the directory itself; creates it if missing, or
                offers overwrite / rename / exit if it already exists.
                ``"link"`` — checks for an existing symlink at the path.

        Returns the final absolute path, or calls ``sys.exit(0)`` if the user chooses to quit.
        """
        return Input._choose_output(default_path, prompt, path_type)[0]

    @staticmethod
    def choose_document_output(source: Path, suffix: str, *, extension: str | None = None,
                               selected: str | None = None, prompt: str = "Enter output file path") -> tuple[str, bool]:
        """Suggest a document output and return its path and explicit overwrite permission."""
        default = selected or str(Paths.document_output(source, suffix, extension=extension))
        return Input._choose_output(default, prompt, "file", source=source, suffix=suffix)

    @staticmethod
    def _choose_output(default_path: str, prompt: str, path_type: str, *, source: Path | None = None,
                       suffix: str = "") -> tuple[str, bool]:
        current_default = os.path.expanduser(default_path)
        action_label = "Replace" if path_type == "file" else "Still use"

        while True:
            suggested = Input._find_available_path(current_default) if source is None else current_default
            user_path = Input._prompt_and_normalize_path(
                suggested,
                prompt,
                expand_env_vars=False,
            )

            # ----- ensure containing directory exists -----
            parent_dir = user_path if path_type == "dir" else (os.path.dirname(user_path) or ".")
            if not os.path.isdir(parent_dir):
                print(f"{FLRed}Directory does not exist: {FGray}{parent_dir}{CRst}")
                create = Input._select_path_action(
                    [
                        MenuOption(["Y", "YES"], "Create", "create", FLGreen),
                        MenuOption(
                            ["N", "NO"],
                            "Choose another path",
                            "retry",
                            FLRed,
                        ),
                    ],
                    prompt="Create it?",
                    default_key="Y",
                )
                if create == "create":
                    try:
                        os.makedirs(parent_dir, exist_ok=True)
                        print(f"{FLGreen}Created: {FGray}{parent_dir}{CRst}")
                        if path_type == "dir":
                            return user_path, False
                    except Exception as e:
                        print(f"{FLRed}Failed to create: {e}{CRst}")
                        current_default = user_path
                        continue
                else:
                    current_default = user_path
                    continue

            # ----- check what exists at this path -----
            exists, matches_type = Input._path_status(user_path, path_type)
            if not exists:
                return user_path, False

            # ----- collision menu (shown for any existing path, regardless of type) -----
            print(f"{FLYellow}Path already exists:{CRst} {FGray}{user_path}{CRst}")
            if source is not None and os.path.isfile(user_path) and source.samefile(user_path):
                print(f"{FLYellow}This is the open source document. Renaming is recommended:{CRst} {source}")
            while True:
                action = Input._select_path_action(
                    [
                        MenuOption(
                            ["O", "OVERWRITE", "REPLACE"],
                            action_label,
                            "overwrite",
                            FLGreen,
                        ),
                        MenuOption(
                            ["R", "RENAME"],
                            "Rename",
                            "rename",
                            FLYellow,
                        ),
                        MenuOption(["E", "EXIT"], "Exit", "exit", FLRed),
                    ],
                    prompt="Existing output path",
                    default_key="R",
                )
                if action == "overwrite":
                    if matches_type:
                        return user_path, True
                    actual = Input._describe_path_kind(user_path)
                    print(
                        f"{FLRed}Path is a {actual}, but a {path_type} "
                        f"was expected: {FGray}{user_path}{CRst}"
                    )
                elif action == "exit":
                    print(f"{FLRed}Exiting.{CRst}")
                    sys.exit(0)
                elif action == "rename":
                    current_default = user_path if source is None else str(Paths.document_output(user_path, suffix))
                    break


    @staticmethod
    def resolve_input_path(
        default_path: str,
        prompt: str           = "Enter input path",
        path_type: str        = "file",  # ``"file"``, ``"dir"``, ``"link"``, or ``"any"`` (only checks existence)
        expand_env_vars: bool = True,    # whether to expand environment variables in the input path, use ``$VAR``/``${VAR}``/``%VAR%`` syntax
        validate_exists: bool = True,
    ) -> str:
        """Interactive input path resolution with existence and type validation.

        Args:
            default_path: The base suggested path.
            prompt: Prompt text shown to the user.
            path_type: ``"file"``, ``"dir"``, ``"link"``, or ``"any"`` (only checks existence).
            expand_env_vars: If True (default), expand ``$VAR``/``${VAR}``,
                        ``%VAR%``, ``$ENV:VAR`` and ``${ENV:VAR}`` variables.
            validate_exists: Check existence and type. Path syntax is always validated.

        Returns the final absolute path, or calls ``sys.exit(0)`` if the user chooses to quit.
        """
        current_default = os.path.expanduser(default_path)

        while True:
            user_path = Input._prompt_and_normalize_path(
                current_default,
                prompt,
                expand_env_vars=expand_env_vars,
            )

            if not validate_exists:
                return user_path

            # ----- check existence and type -----
            exists, matches_type = Input._path_status(user_path, path_type)
            if exists and matches_type:
                return user_path

            # ----- error message -----
            if not exists:
                print(f"{FLRed}Path does not exist: {FGray}{user_path}{CRst}")
            else:
                actual = Input._describe_path_kind(user_path)
                print(f"{FLRed}Path is a {actual}, but a {path_type} was expected: {FGray}{user_path}{CRst}")

            # ----- conflict / error menu -----
            action = Input._select_path_action(
                [
                    MenuOption(["R", "RENAME"], "Rename", "rename", FLYellow),
                    MenuOption(["F", "FORCE"], "Force use", "force", FLGreen),
                    MenuOption(["E", "EXIT"], "Exit", "exit", FLRed),
                ],
                prompt="Invalid input path",
                default_key="R",
            )
            if action == "rename":
                current_default = Input._find_available_path(user_path)
            elif action == "force":
                return user_path
            elif action == "exit":
                print(f"{FLRed}Exiting.{CRst}")
                sys.exit(0)


    @staticmethod
    def _read_path_fields(prompt_text: str) -> list[str]:
        """Ask once about ambiguous lines and retry syntax errors before filesystem work."""
        interactive = Console.has_interactive_input()
        if interactive:
            prompt_text += "\nYou can also drop paths together. Quote paths that contain spaces."
        while True:
            # str.splitlines() also splits on characters valid inside filenames.
            text = Input.read_stdin_multiline(prompt_text, raw=True, strip_trailing_newline=False)
            lines = re.split(r"\r\n?|\n", text)
            paths = Input._decode_path_input(lines, single=False, interactive=interactive)
            if paths is not None:
                return paths
            print(f"{FLYellow}Please enter the path list again.{CRst}")

    @staticmethod
    def _decode_path_input(lines: list[str], *, single: bool, interactive: bool) -> list[str] | None:
        """Resolve the input format before filesystem work. None asks the reader to retry."""
        batch = TerminalPathBatch(lines, platform=sys.platform, allow_split=interactive and not single)
        while True:
            choice = Input._choose_path_format(batch) if interactive and batch.ambiguous_count else "single"
            if choice == "retry":
                return None
            split = choice in ("multiple", "multiple_literal")
            try:
                return batch.decode(
                    split_ambiguous=split,
                    decode_escapes=choice not in ("literal", "multiple_literal"),
                )
            except ValueError as exc:
                print(f"{FLRed}{exc}{CRst}")
                if single:
                    return None
                if not interactive:
                    sys.exit(1)
                if not batch.has_separators:
                    return None
                # Escape decoding cannot repair malformed quotes or drive syntax.
                # Offer the same text again only if changing the split can help.
                try:
                    batch.decode(split_ambiguous=not split)
                except ValueError:
                    return None

    @staticmethod
    def _choose_path_format(batch: TerminalPathBatch) -> str:
        """Apply one choice to all ambiguous lines without discarding the input."""
        count = batch.ambiguous_count
        target = "one ambiguous line" if count == 1 else f"{count} ambiguous lines"
        if batch.has_separators:
            default = "M" if batch.prefer_multiple else "S"
            suffix = ", decode escapes" if batch.has_escapes else ""
            split_label = "Split on unquoted spaces or tabs"
            if batch.has_escapes:
                split_label = "Split outside quotes and escapes"
            options = [
                MenuOption(["S", "SINGLE", "1"], "One path per line" + suffix, "single"),
                MenuOption(["M", "MULTIPLE", "2"], split_label + suffix, "multiple"),
            ]
            if batch.has_escapes:
                options.extend([
                    MenuOption(["L", "LITERAL"], "One path per line, keep backslashes", "literal"),
                    MenuOption(["B"], split_label + ", keep backslashes", "multiple_literal"),
                ])
        else:
            default = "E"
            options = [
                MenuOption(["E", "ESCAPES"], "Decode backslash escapes", "single"),
                MenuOption(["L", "LITERAL"], "Keep backslashes", "literal"),
            ]
        options.append(MenuOption(["R", "RETRY"], "Re-enter", "retry"))
        return Input._select_path_action(
            options,
            prompt=f"Choose a format for {target}",
            default_key=default,
            inline=not batch.has_separators,
        )

    @staticmethod
    def resolve_input_paths_multi(
        prompt_text: str = "Enter paths (one per line)",
        path_type: str = "any",
        expand_env_vars: bool = True,
        validate_exists: bool = True,
        glob: bool = False,
    ) -> list[str]:
        """Read paths until EOF and return distinct absolute paths in input order.

        Terminal input accepts one or more paths per line. One choice applies
        to all ambiguous lines. Redirected input expects one path per line.
        Prompt to keep or drop missing or wrong-type paths when validating.
        Exit with status 1 for malformed redirected input or no accepted paths.

        Args:
            prompt_text: Description of what to enter.
            path_type: ``"file"``, ``"dir"``, ``"link"``, or ``"any"``.
            expand_env_vars: If True (default), expand ``$VAR``/``${VAR}``,
                ``%VAR%``, ``$ENV:VAR`` and ``${ENV:VAR}`` variables.
            validate_exists: Check existence and type. Path syntax is always validated.
            glob: If True, expand wildcard patterns (``*``/``?``/``[abc]``).
                Patterns with no matches are kept as-is.
        """
        paths = Input._read_path_fields(prompt_text)
        if not paths:
            print(f"{FLRed}No paths provided.{CRst}")
            sys.exit(1)

        accepted: list[str] = []
        processed: set[str] = set()
        base_dir = os.getcwd()
        expansion_choice = _PathExpansionChoice(batch=True)
        for path_text in dict.fromkeys(paths):
            try:
                normalized = Input._normalize_path(
                    path_text,
                    base_dir=base_dir,
                    expand_env_vars=expand_env_vars,
                    expansion_choice=expansion_choice,
                )
            except ValueError as exc:
                print(f"{FLRed}{exc}{CRst}")
                sys.exit(1)
            candidates = [normalized]
            if glob and glob_module.has_magic(normalized):
                matches = sorted(glob_module.iglob(normalized))
                if matches and matches != candidates:
                    description = matches[0] if len(matches) == 1 else f"{len(matches)} matches, including {matches[0]}"
                    if not expansion_choice.prefer_literal(normalized, description):
                        candidates = matches

            for path in candidates:
                if path in processed:
                    continue
                processed.add(path)

                if not validate_exists:
                    accepted.append(path)
                    continue

                exists, matches_type = Input._path_status(path, path_type)
                if exists and matches_type:
                    accepted.append(path)
                    continue

                if not exists:
                    print(f"{FLRed}Path does not exist: {FGray}{path}{CRst}")
                else:
                    actual = Input._describe_path_kind(path)
                    print(
                        f"{FLRed}Path is a {actual}, but a {path_type} "
                        f"was expected: {FGray}{path}{CRst}"
                    )

                if not Console.has_interactive_input():
                    sys.exit(1)
                action = Input._select_path_action(
                    [
                        MenuOption(["K", "KEEP"], "Keep", "keep", FLGreen),
                        MenuOption(["D", "DROP"], "Drop", "drop", FLRed),
                    ],
                    prompt="Invalid input path",
                    default_key="D",
                )
                if action == "keep":
                    accepted.append(path)

        print(f"{FLYellow}  -> {len(accepted)} path(s) accepted{CRst}")
        if not accepted:
            print(f"{FLRed}No valid paths to process. EXIT...{CRst}")
            sys.exit(1)
        return accepted


    @typing.overload
    @staticmethod
    def read_stdin_multiline(
        prompt_text: str = "Enter text (one per line)",
        skip_empty: bool = True,
        trim_lines: bool = True,
        strip_trailing_newline: bool = True,
        pattern: typing.Optional[str] = None,
        *,
        split_lines: typing.Literal[True] = True,
        raw: typing.Literal[False] = False,
    ) -> list[str]: ...
    @typing.overload
    @staticmethod
    def read_stdin_multiline(
        prompt_text: str = "Enter text (one per line)",
        skip_empty: bool = True,
        trim_lines: bool = True,
        strip_trailing_newline: bool = True,
        pattern: typing.Optional[str] = None,
        *,
        split_lines: typing.Literal[False],
        raw: typing.Literal[False] = False,
    ) -> str: ...
    @typing.overload
    @staticmethod
    def read_stdin_multiline(
        prompt_text: str = "Enter text (one per line)",
        *,
        raw: typing.Literal[True],
        strip_trailing_newline: bool = True,
    ) -> str: ...
    @staticmethod
    def read_stdin_multiline(
        prompt_text: str = "Enter text (one per line)",
        skip_empty: bool = True,
        trim_lines: bool = True,
        strip_trailing_newline: bool = True,
        pattern: typing.Optional[str] = None,
        split_lines: bool = True,
        raw: bool = False,
    ) -> typing.Union[list[str], str]:
        """Read multi-line text from stdin with EOF prompt.

        Args:
            prompt_text: Description of what to enter.
            skip_empty: Whether to skip empty lines (only when *split_lines* is True).
            trim_lines: Whether to strip whitespace from each line (only when *split_lines* is True).
            strip_trailing_newline: Whether to remove the trailing ``\\n`` from the result.
            pattern: Regex pattern for validation (reserved, not yet implemented).
            split_lines: If True, return list of lines; if False, return raw string.
            raw: If True, return the raw input string as-is (only strips trailing ``\\n``
                when *strip_trailing_newline* is True). Overrides all other processing options.

        Returns:
            List of processed lines or raw string. Returns empty list/string if input is empty.
        """
        _eof_hint = f"{FLYellow}Enter{FGray}→{FLYellow}Ctrl+Z{FGray}→{FLYellow}Enter" if sys.platform == "win32" else f"{FLYellow}Ctrl+D"
        print(f"{FLYellow}{prompt_text}{CRst}")
        print(f"{FLCyan}End with {_eof_hint}{FLCyan}:{CRst}")
        text = sys.stdin.read()
        if raw:
            if not text.strip():
                print(f"{FLRed}No input provided.{CRst}\n")
                return ""
            if strip_trailing_newline:
                text = text.removesuffix("\n")
            return text
        if split_lines:
            if not text.strip():
                print(f"{FLRed}No input provided.{CRst}\n")
                return []
            lines: list[str] = []
            for line in text.splitlines():
                if trim_lines:
                    line = line.strip()
                if skip_empty and not line:
                    continue
                lines.append(line)
            if not lines:
                print(f"{FLRed}No valid input provided.{CRst}\n")
                return []
            return lines
        else:
            if not text.strip():
                print(f"{FLRed}No input provided.{CRst}\n")
                return ""
            if strip_trailing_newline:
                text = text.removesuffix("\n")
            return text
