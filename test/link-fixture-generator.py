#!/usr/bin/env python3
"""Build the sample tree at its final path so absolute links and junctions survive a rebuild."""

import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils import *  # noqa: E402


HELP = """LINK FIXTURE GENERATOR

Generate valid, dangling, nested and cyclic links for testing filesystem tools.
The chosen output directory's link-utils-cases entry is replaced on each run.
Windows samples also include junctions and mismatched symbolic link types.
On macOS, one broken link targets a regular file with a trailing slash.

Requirements:
  A filesystem supporting symbolic links and hard links. On Windows, use NTFS
  and administrator privileges (requested at startup).

Usage:
  python link-fixture-generator.py
"""

FIXTURE_NAME = "link-utils-cases"


def _windows_samples(root: Path) -> None:
    """Create Windows-specific cases, including junctions whose targets later change type."""
    import _winapi

    def junction(name: str, target: str) -> None:
        _winapi.CreateJunction(str(root / target), str(root / name))

    junction("valid/junction", "targets/folder")
    (root / "broken/file-link-to-folder").symlink_to("later-folder")
    (root / "broken/later-folder").mkdir()
    (root / "broken/folder-link-to-file").symlink_to(root / "targets/sample.txt", target_is_directory=True)

    for name, target in (("missing-junction", "absent-folder"), ("junction-to-file", "junction-file-target")):
        placeholder = root / "targets" / target
        placeholder.mkdir()
        junction(f"broken/{name}", f"targets/{target}")
        placeholder.rmdir()
    (root / "targets/junction-file-target").touch()

    # CreateJunction needs an existing target directory for both sides of the cycle.
    loops = root / "loops"
    for name in ("junction-a", "junction-b"):
        (loops / name).mkdir()
    junction("loops/stage-a", "loops/junction-b")
    junction("loops/stage-b", "loops/junction-a")
    for suffix in ("a", "b"):
        target = loops / f"junction-{suffix}"
        target.rmdir()
        (loops / f"stage-{suffix}").rename(target)


def _populate(root: Path) -> None:
    for name in ("targets/folder", "valid", "broken", "nested/deeper", "loops"):
        (root / name).mkdir(parents=True)
    sample = root / "targets/sample.txt"
    sample.write_text("Link Utilities test target.\n", encoding="utf-8", newline="\n")
    (root / "targets/folder/inside.txt").touch()
    (root / "valid/hardlink.txt").hardlink_to(sample)
    (root / "valid/absolute-folder").symlink_to(root / "targets/folder", target_is_directory=True)

    for name, target in (
        ("valid/relative-file", "../targets/sample.txt"),
        ("broken/missing-file", "absent.txt"),
        ("nested/deeper/chain", "../../valid/relative-file"),
        ("nested/deeper/into-cycle", "../../loops/file-a"),
        ("loops/self", "self"), ("loops/file-a", "file-b"), ("loops/file-b", "file-a"),
        ("loops/via-directory-cycle", "dir-a/inside.txt"),
    ):
        (root / name).symlink_to(Path(target))
    for name, target in (
        ("broken/missing-folder", "absent-folder"),
        ("loops/dir-a", "dir-b"), ("loops/dir-b", "dir-c"), ("loops/dir-c", "dir-a"),
    ):
        (root / name).symlink_to(target, target_is_directory=True)
    if sys.platform == "win32":
        _windows_samples(root)
    elif sys.platform == "darwin":
        # POSIX requires a directory when resolving a target ending in "/".
        (root / "broken/file-target-with-trailing-slash").symlink_to("../targets/sample.txt/")


def _remove_entry(path: Path) -> None:
    """Remove just the named fixture or backup, even when it is a directory link."""
    if path.is_junction() or Paths.is_windows_directory_symlink(path):
        path.rmdir()
    elif path.is_symlink() or not path.is_dir():
        path.unlink()
    else:
        shutil.rmtree(path)


def generate(output: Path) -> Path:
    """Replace the fixture under output, restoring the previous entry if creation fails."""
    parent = output.resolve()
    parent.mkdir(parents=True, exist_ok=True)
    root = parent / FIXTURE_NAME
    # An exclusive sibling directory reserves the rebuild and holds the old entry.
    work = parent / f".{FIXTURE_NAME}.rebuild"
    work.mkdir()
    previous = work / "previous"
    try:
        if os.path.lexists(root):
            root.rename(previous)
        try:
            root.mkdir()
            try:
                _populate(root)
            except BaseException:
                _remove_entry(root)
                raise
        except BaseException:
            if os.path.lexists(previous):
                previous.rename(root)
            raise
        if os.path.lexists(previous):
            _remove_entry(previous)
    finally:
        if not os.path.lexists(previous):
            work.rmdir()
    return root


def main() -> int:
    Console.initialize_ansi_output()
    Console.argument_parser(HELP).parse_args()
    if sys.platform == "win32":
        System.restart_elevated()
    Console.print_banner("LINK FIXTURE GENERATOR")
    output = Input.resolve_input_path("", prompt=f"Output directory ({FIXTURE_NAME} will be replaced)",
                                      path_type="dir", validate_exists=False)
    try:
        root = generate(Path(output))
    except OSError as exc:
        print(f"{FLRed}Could not generate link fixtures:{CRst} {exc}")
        return 1
    print(f"{FLGreen}Generated link fixtures:{CRst} {FGray}{root}{CRst}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
