"""Filesystem path classification, naming, and resolution helpers."""

import glob
import os
import re
import stat
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping
from functools import cache
from pathlib import Path


class Paths:
    @staticmethod
    def entry_comparison_keys(
        paths: Iterable[str], *, cancelled: Callable[[], bool] | None = None,
    ) -> list[tuple[str, str]]:
        """Pair normalized absolute paths with comparison keys, preserving input order and spelling.

        POSIX keys resolve parent directories and preserve the final entry name. Windows
        keys use native case normalization. Cancellation returns the processed prefix.
        """
        resolve_parent = cache(os.path.realpath)
        result: list[tuple[str, str]] = []
        for path in paths:
            if cancelled and cancelled():
                break
            if os.name == "posix":
                parent, name = os.path.split(path)
                key = os.path.join(resolve_parent(parent), name)
            else:
                key = os.path.normcase(path)
            result.append((path, key))
        return result

    @staticmethod
    def is_symlink_or_junction(path: str | os.PathLike[str]) -> bool:
        """Check the final path entry for a symlink or junction, even if its target is missing."""
        return os.path.islink(path) or os.path.isjunction(path)

    @staticmethod
    def is_windows_directory_symlink(path: str | os.PathLike[str]) -> bool:
        """Check for a Windows symlink created as a directory, without opening its target."""
        if os.name != "nt":
            return False
        try:
            info = os.lstat(path)
        except OSError:
            return False
        return stat.S_ISLNK(info.st_mode) and bool(info.st_file_attributes & stat.FILE_ATTRIBUTE_DIRECTORY)

    @staticmethod
    def walk_without_links(
        directory: str | os.PathLike[str], *, on_error: Callable[[OSError], None] | None = None,
    ) -> Iterator[tuple[str, list[str], list[str]]]:
        """Walk top-down from the given root, listing linked directories among the files.

        The root is used as supplied. Descendant symlinks and junctions are
        reported as entries without recursing into them. Callers can further
        prune the mutable directory list, as with os.walk(). Pass on_error to
        report or re-raise directory enumeration failures instead of skipping them.
        """
        for root, dirs, files in Path(directory).walk(on_error=on_error, follow_symlinks=False):
            yield os.fspath(root), dirs, files
            # A caller may have replaced a directory with a link while suspended.
            dirs[:] = [name for name in dirs if not Paths.is_symlink_or_junction(root / name)]

    @staticmethod
    def fit_filename(stem: str, tail: str, *, byte_limit: int | None = None,
                     encoding: str | None = None) -> str:
        """Shorten only the stem to fit a filesystem component, preserving the entire tail.

        Defaults to 255 UTF-16 units on Windows or 255 filesystem bytes on POSIX.
        An explicit encoding and byte budget support smaller destination limits.
        """
        codec = encoding or ("utf-16-le" if os.name == "nt" else sys.getfilesystemencoding())
        budget = byte_limit if byte_limit is not None else (510 if codec == "utf-16-le" else 255)
        if len((stem + tail).encode(codec)) <= budget:
            return stem + tail
        if len(tail.encode(codec)) > budget:
            raise ValueError("The output suffix and extension exceed the filename limit.")
        low, high = 0, len(stem)
        while low < high:
            middle = (low + high + 1) // 2
            if len((stem[:middle] + tail).encode(codec)) <= budget:
                low = middle
            else:
                high = middle - 1
        return stem[:low] + tail

    @staticmethod
    def document_output(source: str | os.PathLike[str], suffix: str, *, extension: str | None = None,
                        directory: Path | None = None, reserved: Iterable[Path] = (),
                        check_existing: bool = True) -> Path:
        """Suggest stem_suffix.ext, then stem_suffix_2.ext, preserving the complete numbered tail.

        Reprocessing a previously named output reuses its suffix. Batch planning can
        reserve other rows' paths and defer existing-file decisions to a conflict dialog.
        """
        source = Path(source)
        ext = source.suffix if extension is None else extension
        tag = f"_{suffix}" if suffix else ""
        stem = re.sub(rf"{re.escape(tag)}(?:_[0-9]+)?$", "", source.stem, flags=re.IGNORECASE) if tag else source.stem
        return Paths._available_name(directory or source.parent, stem, tag, ext, 2, 10_000,
                                     set(reserved), check_existing)

    @staticmethod
    def dependencies_directory() -> Path:
        """Return the project deps directory, beside the executable in standalone builds."""
        if getattr(sys, "frozen", False) or "__compiled__" in globals():
            return Path(sys.executable).resolve().parent / "deps"
        return Path(__file__).resolve().parents[1] / "deps"

    @staticmethod
    def available_path(path: str | os.PathLike[str], *, start: int = 1, limit: int = 10_000) -> Path:
        """Suggest an unused filename, adding numbered suffixes on collision.

        Args:
            path: Desired file or directory path; inspected without creating it.
            start: First suffix number, default 1 (name_1.ext).
            limit: Largest suffix to try, inclusive.
        Returns:
            Original path if unused, otherwise the first unused numbered variant.
        Raises:
            ValueError: Invalid suffix bounds.
            FileExistsError: All candidates are occupied.
        This is a suggestion, not a reservation; save code must check again.
        """
        if type(start) is not int or type(limit) is not int or not 1 <= start <= limit:
            raise ValueError("Require 1 <= start <= limit.")
        base = Path(path)
        return Paths._available_name(base.parent, base.stem, "", base.suffix, start, limit, set(), True)

    @staticmethod
    def _available_name(directory: Path, stem: str, tag: str, ext: str, start: int, limit: int,
                        reserved: set[Path], check_existing: bool) -> Path:
        for number in range(start - 1, limit + 1):
            count = "" if number == start - 1 else f"_{number}"
            candidate = directory / Paths.fit_filename(stem, tag + count + ext)
            if candidate not in reserved and (not check_existing or not os.path.lexists(candidate)):
                return candidate
        raise FileExistsError(f"No unused filename found for {stem}{tag}{ext}.")

    @staticmethod
    def resolve_path(
        path: str, base_dir: str | os.PathLike[str], *,
        expand_environment: bool = True, resolve_symlinks: bool = False,
    ) -> str:
        """Resolve a path relative to an explicit base directory.

        Args:
            path: Absolute or relative path, optionally containing ~ or variables.
            base_dir: Base for relative paths; never changes process cwd.
            expand_environment: Expand native os.path.expandvars syntax before
                ~ expansion. Undefined variables remain literal. Set False when
                a caller already used expand_template or literal input values.
            resolve_symlinks: Follow links using Path.resolve when True; otherwise
                normalize lexically with abspath, preserving launcher semantics.

        Returns:
            Absolute path without requiring the target to exist.

        Raises:
            OSError: Symlink resolution fails when resolve_symlinks is enabled.
        """
        expanded = os.path.expandvars(path) if expand_environment else path
        expanded = os.path.expanduser(expanded)
        if not os.path.isabs(expanded):
            expanded = os.path.join(base_dir, expanded)
        return str(Path(expanded).resolve()) if resolve_symlinks else os.path.abspath(expanded)

    @staticmethod
    def resolve_directories(
        paths: Iterable[str], base_dir: str | os.PathLike[str], *,
        on_missing: Callable[[str], None] | None = None,
    ) -> tuple[str, ...]:
        """Resolve existing directories, deduplicating in first-occurrence order.

        Args:
            paths: Directory paths using native variable and ~ expansion.
            base_dir: Base for relative entries.
            on_missing: Optional callback receiving each distinct missing path
                once. None silently discards missing entries. Files count as
                missing directories; input strings are not stripped or split.

        Returns:
            Existing absolute directory paths, deduplicated using normcase.

        Side effects:
            Inspects the filesystem and invokes on_missing when supplied.
        """
        result: list[str] = []
        seen: set[str] = set()
        for path in paths:
            directory = Paths.resolve_path(path, base_dir)
            key = os.path.normcase(directory)
            if key in seen:
                continue
            seen.add(key)
            if os.path.isdir(directory):
                result.append(directory)
            elif on_missing is not None:
                on_missing(directory)
        return tuple(result)

    @staticmethod
    def expand_template(
        text: str, environment: Mapping[str, str], placeholders: Mapping[str, str],
    ) -> str:
        """Expand a template once, without interpreting substituted values.

        Args:
            text: Text containing ${VAR}, $VAR, %VAR%, $ENV:VAR,
                ${ENV:VAR}, or {{placeholder}} references.
            environment: Explicit variable source, case-insensitive on Windows.
            placeholders: Named literal substitutions such as current_dir.

        Returns:
            Expanded text. Values containing template syntax stay literal.

        Raises:
            ValueError: A referenced variable or placeholder is undefined.
        """
        pattern = re.compile(
            r"\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}|"
            r"\$\{(?:ENV:)?([A-Za-z_][A-Za-z0-9_]*)\}|"
            r"\$(?:ENV:)?([A-Za-z_][A-Za-z0-9_]*)|"
            r"%([A-Za-z_][A-Za-z0-9_]*)%"
        )
        values = {k.upper() if os.name == "nt" else k: v for k, v in environment.items()}

        def replace(match: re.Match[str]) -> str:
            """Resolve one reference without recursively expanding its value."""
            if match[1]:
                if match[1] not in placeholders:
                    raise ValueError(f"Unknown placeholder: {match[1]}")
                return placeholders[match[1]]
            name = next(g for g in match.groups()[1:] if g is not None)
            key = name.upper() if os.name == "nt" else name
            if key not in values:
                raise ValueError(f"Undefined environment variable: {name}")
            return values[key]

        return pattern.sub(replace, text)

    @staticmethod
    def resolve_environment(
        inherited: Mapping[str, str], overrides: Mapping[str, str],
        literals: Mapping[str, str], placeholders: Mapping[str, str],
    ) -> dict[str, str]:
        """Resolve dependent environment overrides without mutating os.environ.

        Args:
            inherited: Parent process environment.
            overrides: Templates, including references to other overrides.
            literals: Raw input values; these override templates without expansion.
            placeholders: Literal {{name}} substitutions.

        Returns:
            Complete child environment. Self-references read the parent value.

        Raises:
            ValueError: A variable is undefined or references form a cycle.
        """
        def normalize(values: Mapping[str, str]) -> dict[str, str]:
            return {k.upper() if os.name == "nt" else k: v for k, v in values.items()}

        parent = normalize(inherited)
        pending = normalize(overrides)
        resolved = normalize(literals)
        stack: list[str] = []
        variable_pattern = re.compile(
            r"\$\{(?:ENV:)?([A-Za-z_][A-Za-z0-9_]*)\}|"
            r"\$(?:ENV:)?([A-Za-z_][A-Za-z0-9_]*)|%([A-Za-z_][A-Za-z0-9_]*)%"
        )

        def resolve(name: str) -> str:
            """Resolve one override with a recursion-stack cycle check."""
            key = name.upper() if os.name == "nt" else name
            if key in resolved:
                return resolved[key]
            if key in stack:
                raise ValueError(f"Circular environment reference: {' -> '.join([*stack, key])}")
            if key not in pending:
                if key not in parent:
                    raise ValueError(f"Undefined environment variable: {name}")
                return parent[key]
            if len(stack) >= 64:
                raise ValueError("Environment reference depth exceeds 64")
            stack.append(key)
            dependencies: dict[str, str] = {}
            for match in variable_pattern.finditer(pending[key]):
                reference = next(g for g in match.groups() if g is not None)
                reference_key = reference.upper() if os.name == "nt" else reference
                if reference_key == key:
                    if key not in parent:
                        raise ValueError(f"Self-reference has no inherited value: {name}")
                    dependencies[reference_key] = parent[key]
                else:
                    dependencies[reference_key] = resolve(reference_key)
            resolved[key] = Paths.expand_template(pending[key], dependencies, placeholders)
            stack.pop()
            return resolved[key]

        for name in pending:
            resolve(name)
        return {**parent, **resolved}

    @staticmethod
    def resolve_vars(path: str, schema_dir: str = "", script_dir: str = "") -> str:
        """Resolve variables in a path string.

        Supported placeholders:
          ``${VAR}`` / ``%VAR%`` — environment variable
          ``$ENV:VAR`` / ``${ENV:VAR}`` — PowerShell-style environment variable
          ``{{schema_dir}}``    — directory of the YAML schema file
          ``{{script_dir}}``    — directory of the script
          ``{{current_dir}}``   — current working directory
        """
        p = path
        if schema_dir:
            p = p.replace("{{schema_dir}}", schema_dir)
        if script_dir:
            p = p.replace("{{script_dir}}", script_dir)
        p = p.replace("{{current_dir}}", os.getcwd())

        p = os.path.expanduser(p)
        try:
            p = re.sub(r"\$\{ENV:([^}]+)\}", lambda m: os.environ.get(m.group(1), m.group(0)), p)
            p = re.sub(r"\$ENV:([A-Za-z_][A-Za-z0-9_]*)", lambda m: os.environ.get(m.group(1), m.group(0)), p)
        except Exception:
            pass
        p = os.path.expandvars(p)
        return p

    @staticmethod
    def expand_input_patterns(paths: Iterable[str]) -> Iterator[str]:
        """Expand variables and globs in path text, preferring existing literal names.

        Keep input order, sort each pattern's matches and yield unmatched patterns
        for the caller to report. Enumerating a glob accesses the filesystem.
        """
        for path in paths:
            expanded = Paths.resolve_vars(path)
            if expanded != path and os.path.lexists(path):
                yield path
            elif expanded and glob.has_magic(expanded) and not os.path.lexists(expanded):
                yield from sorted(glob.iglob(expanded)) or [expanded]
            elif expanded:
                yield expanded
