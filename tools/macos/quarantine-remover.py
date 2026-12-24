#!/usr/bin/env python3
"""Implementation notes.

Pass xattr paths as arguments. Provenance removal remains an explicit
option, separate from the default quarantine removal.
"""

from collections.abc import Iterator
from itertools import chain
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from utils import *

HELP = f"""{FLYellow}QUARANTINE REMOVER{CRst}

Remove quarantine attributes that prevent trusted downloaded files from opening.
Optionally remove provenance attributes; use only for files you trust.

{FLYellow}Requirements:{CRst}
  macOS with built-in xattr.

{FLYellow}Usage:{CRst}
  python quarantine-remover.py [PATH ...] [-r] [--provenance]
"""

if __name__ == "__main__" and sys.argv[1:] in (["--help"], ["-h"]):
    Console.print_help_and_exit(HELP)


def _remove_attrs(file_path: str, clear_provenance: bool) -> tuple[bool, bool]:
    """Remove quarantine and optionally provenance from a single file.
    Returns (quarantine_removed, provenance_removed)."""
    q = subprocess.run(["xattr", "-d", "com.apple.quarantine", file_path],
                       capture_output=True, text=True)
    p_removed = False
    if clear_provenance:
        p = subprocess.run(["xattr", "-d", "com.apple.provenance", file_path],
                           capture_output=True, text=True)
        p_removed = p.returncode == 0
    return q.returncode == 0, p_removed


def _targets(paths: list[str], recursive: bool, errors: list[str]) -> Iterator[str]:
    """Stream the selected paths and non-link children in the original traversal order."""
    for path in paths:
        if not os.path.isdir(path):
            yield path
        elif recursive:
            for root, dirs, files in os.walk(path, onerror=lambda *_: None):
                for name in chain(dirs, files):
                    child = os.path.join(root, name)
                    if not os.path.islink(child):
                        yield child
            yield path
        else:
            yield path
            try:
                with os.scandir(path) as children:
                    for entry in children:
                        if not entry.is_symlink() and (entry.is_file() or entry.is_dir()):
                            yield entry.path
            except PermissionError:
                errors.append(path)


def main() -> int:
    Console.initialize_ansi_output()
    Console.print_banner("QUARANTINE REMOVER")

    if "--help" in sys.argv or "-h" in sys.argv:

        print(HELP)
        return 0

    #============ system check ===========
    if sys.platform != "darwin":
        print(f"{FLRed}ERROR: This script only runs on macOS. Current platform: {sys.platform}{CRst}\n")
        return 1

    #============ user interaction ===========
    is_recursive = "-r" in sys.argv or "--recursive" in sys.argv
    filepaths: list[str] = []
    if len(sys.argv) > 1:
        for i in range(1, len(sys.argv)):
            p = sys.argv[i].strip()
            if not p.startswith("-") and p:
                filepaths.append(p)
    else:
        filepaths = Input.resolve_input_paths_multi(
            prompt_text="Enter file or directory paths (one per line, supports wildcards like *.app)",
            path_type="any",
            glob=True,
        )

    # dedup (CLI args may have duplicates) and resolve paths
    valid_paths = list(dict.fromkeys(filepaths))
    valid_paths = [os.path.abspath(os.path.expanduser(p)) for p in valid_paths]

    #============ directory processing mode ===========
    dir_paths = [p for p in valid_paths if os.path.isdir(p)]
    if dir_paths and not is_recursive:
        if len(sys.argv) > 1:
            print(f"{FLYellow}  -> directories detected, using non-recursive mode (use -r for recursive){CRst}")
        else:
            print(f"\n{FLYellow}{len(dir_paths)} directory path(s) detected:{CRst}")
            for d in dir_paths:
                print(f"    {FLCyan}{d}{CRst}")
            is_recursive = Menu.select(
                [
                    MenuOption(["0"], "Non-recursive (directory itself + files directly inside)"),
                    MenuOption(["1"], "Recursive (all files/folders inside)"),
                ],
                prompt="Choose", separator=False,
            )
            if is_recursive is None:
                return 0
            is_recursive = (is_recursive == "1")

    #============ provenance confirmation ===========
    CLEAR_PROVENANCE = False
    if len(sys.argv) > 1:
        CLEAR_PROVENANCE = "--provenance" in sys.argv
    else:
        print(f"\n  {FLMagenta}[?]{CRst} {FLYellow}Also remove {FLCyan}com.apple.provenance{FLYellow} attribute?{CRst}")
        print(f"  {FGray}This tracks which app created the file (macOS 13+). Usually harmless to remove.{CRst}")
        choice = input(f"{FLCyan}Remove provenance? (y/N){CRst}: ").strip().lower()
        CLEAR_PROVENANCE = choice in ("y", "yes")

    #============ main processing ===========
    total_files = 0
    quarantine_cleared = 0
    provenance_cleared = 0
    inaccessible: list[str] = []
    perm_error_count = 0
    targets = _targets(valid_paths, is_recursive, inaccessible)
    total = None if dir_paths else len(valid_paths)
    for filepath in Progress.track(targets, "Removing attributes", "path", label=os.path.basename, total=total):
        total_files += 1
        try:
            q, p = _remove_attrs(filepath, CLEAR_PROVENANCE)
        except PermissionError:
            perm_error_count += 1
            continue
        quarantine_cleared += q
        provenance_cleared += p
    perm_error_count += len(inaccessible)

    parts = [f"{FGray}Scanned: {total_files}{CRst}"]
    parts.append(f"Quarantine cleared: {FLYellow}{quarantine_cleared}{CRst}")
    parts.append(f"Provenance cleared: {FLYellow}{provenance_cleared}{CRst}")
    if perm_error_count:
        parts.append(f"{FLYellow}Permission denied: {perm_error_count}{CRst}")
    print(f"\n{FLGreen}Done. {CRst}" + f"  ".join(parts) + "\n")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
