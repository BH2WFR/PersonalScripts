#!/usr/bin/env python3
"""Launch the Qt front end for the shared filesystem link operations.

When adding or changing a GUI feature, including in link-utils/, check all
three CLI entries: link-creator.py, link-scanner.py and
../windows/directory-symlink-repair.py. Update each affected CLI in the same
change and keep the common filesystem behavior in link-utils/.
"""

import importlib.util
import os
import sys
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parent
sys.path[:0] = [str(DIRECTORY / "link-utils"), str(DIRECTORY), str(DIRECTORY.parents[1])]
from utils import *  # noqa: E402


HELP = """LINK UTILITIES

Create a named link to one file or folder, create links in batches, or mirror a directory.
Scan immediate targets and link cycles, and retarget broken links. Windows also supports link type repair.

Requirements:
  PySide6. Windows can request administrator privileges for individual file operations.
  Revealing a selected entry on Linux requires dbus-send and a FileManager1 desktop.

Usage:
  python link-utils-gui.py [SOURCE ...]
"""


def main() -> int:
    Console.initialize_ansi_output()
    parser = Console.argument_parser(HELP)
    parser.add_argument("sources", nargs="*")
    args = parser.parse_args()
    if importlib.util.find_spec("PySide6") is None:
        print("Link Utilities requires PySide6. Install the project requirements.")
        return 1
    if sys.platform in {"darwin", "linux"} and "SUDO_UID" in os.environ:
        os.environ["HOME"] = str(ConfigStore.user_home())
    from app import run
    return run(args.sources)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
