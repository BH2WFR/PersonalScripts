#!/usr/bin/env python3
"""Keep the calling process alive during elevation so its token remains available."""

from __future__ import annotations

import argparse
import glob
import stat
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from utils import *  # noqa: E402,F403


HELP = f"""{FLYellow}FILE PERMISSION REPAIR{CRst}

Grant missing Modify permissions to the non-elevated user or Everyone.
Preserve ownership, deny rules and read-only attributes. Skip reparse
points and files with multiple hard links.

{FLYellow}Requirements:{CRst}
  Windows 10+, administrator privileges, pywin32 and a file system with Windows ACLs.

{FLYellow}Usage:{CRst}
  python file-permission-repair.py                         (interactive, multiple paths)
  python file-permission-repair.py PATH [--everyone] [--one-level | -r] [--dry-run | -y]

  PATH is one file, directory or quoted wildcard pattern. By default, grant
  access to the current user and process only the matched items themselves.
  --everyone       Grant Modify to Everyone.
  --one-level      Include immediate children of matched directories.
  -r, --recursive  Include all descendants of matched directories.
  --dry-run        Preview the changes without writing permissions.
  -y, --yes        Skip the repair prompt. Drive roots and Windows paths
                   still require separate confirmation.
"""


class _Depth(StrEnum):
    SELF = "Selected directories only"
    CHILDREN = "Selected directories and their immediate children"
    TREE = "Selected directories and all descendants"


_PREVIEW_LIMIT = 8


class _Options(argparse.Namespace):
    path: str | None
    everyone: bool
    depth: _Depth | None
    dry_run: bool
    yes: bool
    _caller_pid: int | None


def _parse_args() -> _Options:
    """Reject ambiguous or incomplete requests before starting elevation."""
    parser = Console.argument_parser(HELP)
    parser.allow_abbrev = False
    parser.add_argument("path", metavar="PATH", nargs="?")
    parser.add_argument("--everyone", action="store_true")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--one-level", dest="depth", action="store_const", const=_Depth.CHILDREN)
    scope.add_argument("-r", "--recursive", dest="depth", action="store_const", const=_Depth.TREE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("-y", "--yes", action="store_true")
    parser.add_argument("--_caller-pid", type=int, help=argparse.SUPPRESS)
    options = parser.parse_args(namespace=_Options())
    if options.path is None:
        if options.everyone or options.depth or options.dry_run or options.yes:
            parser.error("Specify one PATH when using command-line options.")
    elif not options.path.strip():
        parser.error("PATH must not be empty.")
    if options._caller_pid is not None and (options._caller_pid <= 0 or not System.is_elevated()):
        parser.error("Invalid elevation handoff.")
    return options


@dataclass
class _Results:
    unchanged: int = 0
    repaired: int = 0
    skipped: int = 0
    failed: int = 0

    def print_summary(self, repair_needed: int) -> None:
        """Separate permission status from the outcomes of attempted repairs."""
        print(f"  {FLCyan}Already granted: {self.unchanged:,}{CRst}    "
              f"{FLYellow}Repair needed: {repair_needed:,}{CRst}")
        print(f"  {FLGreen}SUCCEED: {self.repaired:,}{CRst}    "
              f"{FGray}SKIPPED: {self.skipped:,}{CRst}    {FLRed}FAILED: {self.failed:,}{CRst}")

    def fail(self, path: str, error: Exception) -> None:
        """Report a single failure without interrupting the rest of the batch."""
        self.failed += 1
        Progress.write(f"{FLRed}Failed:{CRst} {FGray}{path}{CRst}  {error}", file=sys.stderr)

    def scan_error(self, error: OSError) -> None:
        """Include directory enumeration failures in the exit status."""
        self.fail(error.filename or "Directory scan", error)

    def skip(self, path: str, reason: str) -> None:
        """Report entries excluded from the requested scope."""
        self.skipped += 1
        Progress.write(f"{FLYellow}Skipped:{CRst} {FGray}{path}{CRst}  {reason}")


def _select_paths(paths: Iterable[str], results: _Results) -> tuple[dict[str, str], list[str]]:
    """Classify distinct input paths without following an explicitly supplied link."""
    selected: dict[str, str] = {}
    directories: list[str] = []
    checked_parents: set[str] = set()
    for path, key in Paths.entry_comparison_keys(paths):
        if key in selected:
            continue
        try:
            if _has_linked_parent(path, checked_parents):
                results.skip(path, "path passes through a symbolic link or junction")
                continue
            info = os.lstat(path)
            if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                results.skip(path, "reparse point")
                continue
            if stat.S_ISDIR(info.st_mode):
                directories.append(path)
            elif not stat.S_ISREG(info.st_mode):
                results.skip(path, "not a regular file or directory")
                continue
            selected[key] = path
        except OSError as exc:
            if glob.has_magic(path) and not os.path.lexists(path):
                exc = OSError("No accessible matches for this pattern.")
            results.fail(path, exc)
    return selected, directories


def _has_linked_parent(path: str, checked: set[str]) -> bool:
    """Cache only verified ancestors, shared by wildcard matches in the same directory."""
    if os.path.dirname(path) in checked:
        return False
    for ancestor in reversed(Path(path).parents):
        name = str(ancestor)
        if name not in checked:
            if Paths.is_symlink_or_junction(name):
                return True
            checked.add(name)
    return False


def _targets(
    selected: dict[str, str], directories: list[str], depth: _Depth, results: _Results,
) -> Iterator[str]:
    """Prune overlaps at selected roots so each root retains its own depth budget."""
    yield from selected.values()
    if depth == _Depth.SELF:
        return
    for directory in directories:
        for root, dirs, files in Paths.walk_without_links(directory, on_error=results.scan_error):
            descend: list[str] = []
            for name in dirs:
                path = os.path.join(root, name)
                if os.path.normcase(path) not in selected:
                    yield path
                    if depth == _Depth.TREE:
                        descend.append(name)
            dirs[:] = descend
            for name in files:
                path = os.path.join(root, name)
                if os.path.normcase(path) not in selected:
                    yield path


def _directory_depth() -> _Depth:
    return _Depth(Menu.select(
        [MenuOption([str(index)], depth.value, depth) for index, depth in enumerate(_Depth, 1)],
        prompt="Apply to all selected directories", default_key="1",
    ))


def _confirm_system_paths(selected: dict[str, str]) -> bool:
    """Warn once before scanning a drive root or any Windows system path."""
    windows = os.path.normcase(os.environ.get("SystemRoot", ""))
    for key, path in selected.items():
        if os.path.dirname(key) == key or (windows and (key == windows or key.startswith(windows + os.sep))):
            print(f"{FLYellow}Changing permissions on a drive root or Windows files can compromise system security."
                  f"{CRst}\n  {FGray}{path}{CRst}")
            if not Console.has_interactive_input():
                print(f"{FLRed}Confirm this system path in an interactive terminal.{CRst}")
                return False
            return _confirm("Include these paths in the scan?")
    return True


def _confirm(prompt: str) -> bool:
    return bool(Menu.select(
        [MenuOption(["Y", "YES"], "Yes", True), MenuOption(["N", "NO"], "No", False)],
        prompt=prompt, default_key="N", inline=True,
    ))


def _run(options: _Options) -> int:
    import pywintypes
    from tools.windows import _file_permissions as permissions

    errors = (OSError, pywintypes.error, ValueError, NotImplementedError)
    results = _Results()
    Console.print_banner("FILE PERMISSION REPAIR")
    if options.dry_run:
        print(f"{FLCyan}Dry run. No permissions will be changed.{CRst}")
    user = None
    everyone = options.everyone
    if not everyone:
        try:
            user = permissions.current_user(options._caller_pid)
        except errors as exc:
            print(f"{FLYellow}Cannot identify the non-elevated user: {exc}{CRst}")
    if options.path is None:
        user_label = f"Current user ({user.name}, non-elevated)" if user else "Current user (unavailable)"
        everyone = Menu.select(
            [
                MenuOption(["1"], user_label, False),
                MenuOption(["2"], "Everyone", True, FLYellow),
            ],
            prompt="Grant Modify permissions to", default_key="1",
        )
    recipient = permissions.everyone() if everyone else user
    if recipient is None:
        return 1

    paths: Iterable[str]
    if options.path is None:
        paths = Input.resolve_input_paths_multi(
            prompt_text="Enter file or directory paths (wildcards supported)",
            path_type="any", validate_exists=False, glob=True,
        )
    else:
        paths = map(os.path.abspath, Paths.expand_input_patterns([options.path]))
    selected, directories = _select_paths(paths, results)
    if not selected:
        print(f"{FLRed}No eligible files or directories.{CRst}")
        return 1
    print(f"  {len(selected) - len(directories):,} file(s), {len(directories):,} directory path(s)")
    depth = options.depth or _Depth.SELF
    if directories and options.path is None:
        depth = _directory_depth()
    if not options.dry_run and not _confirm_system_paths(selected):
        print("No changes made.")
        return int(results.failed > 0 or not Console.has_interactive_input())
    pending: list[tuple[str, permissions.FileId]] = []
    needed = 0
    targets = _targets(selected, directories, depth, results)
    for path in Progress.track(targets, "Scanning permissions", "item", label=os.path.basename):
        try:
            identity = permissions.inspect_target(path, recipient)
            if identity is None:
                results.unchanged += 1
            else:
                needed += 1
                if not options.dry_run or needed <= _PREVIEW_LIMIT:
                    pending.append((path, identity))
        except permissions.SkippedLink as exc:
            results.skip(path, str(exc))
        except errors as exc:
            results.fail(path, exc)

    print(f"\n  Grant Modify to: {FLCyan}{recipient.name}{CRst}")
    if directories:
        print(f"  Directory scope: {depth.value}")
    results.print_summary(needed)
    for path, _ in pending[:_PREVIEW_LIMIT]:
        print(f"    {FGray}{path}{CRst}")
    if needed > _PREVIEW_LIMIT:
        print(f"    ... and {needed - _PREVIEW_LIMIT:,} more")
    if options.dry_run or not needed:
        return int(results.failed > 0)
    if everyone:
        print(f"{FLYellow}Everyone will be allowed to edit, run and delete the selected items."
              f" Individual deny rules may still restrict access.{CRst}")
    if not options.yes:
        if not Console.has_interactive_input():
            print(f"{FLRed}Use --yes to confirm the repair or --dry-run to preview it.{CRst}")
            return 2
        if not _confirm(f"Grant Modify to {recipient.name} on {needed:,} item(s)?"):
            print("No changes made.")
            return int(results.failed > 0)
    print("") # empty line

    scan_failures = results.failed
    for path, identity in Progress.track(pending, "Repairing permissions", "item", label=lambda item: item[0]):
        try:
            if permissions.repair(path, identity, recipient):
                results.repaired += 1
            else:
                results.unchanged += 1
        except (*errors, permissions.SkippedLink) as exc:
            results.fail(path, exc)
    results.print_summary(results.failed - scan_failures)
    return int(results.failed > 0)


def main() -> int:
    """Repair permissions interactively or for one path pattern."""
    Console.initialize_ansi_output()
    options = _parse_args()
    if sys.platform != "win32":
        print(f"{FLRed}This tool requires Windows 10 or later.{CRst}")
        return 1
    System.restart_elevated(entry=__file__, args=["--_caller-pid", str(os.getpid()), *sys.argv[1:]])
    try:
        return _run(options)
    except ImportError as exc:
        print(f"{FLRed}Cannot load Windows security APIs: {exc}{CRst}")
        print(f"{FLYellow}Install pywin32 with: python -m pip install pywin32{CRst}")
        return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
