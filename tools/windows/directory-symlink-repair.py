#!/usr/bin/env python3
"""Terminal interface for Windows directory symlink repair.

When adding or changing a repair feature, update the corresponding feature
in ../filesystem/link-utils-gui.py in the same change. Keep shared repair
logic in ../filesystem/link-utils/link_inspection.py.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools/filesystem/link-utils"))
from utils import *  # noqa: E402
from link_inspection import repair_directory_link, scan_links


HELP = f"""{FLYellow}DIRECTORY SYMLINK REPAIR{CRst}

Repair Windows file-type symlinks that target directories so other tools can
traverse them correctly.

{FLYellow}Requirements:{CRst}
  Windows; project runtime and permission to recreate symbolic links.

{FLYellow}Usage:{CRst}
  python directory-symlink-repair.py [PATH]
"""


def main() -> int:
    Console.initialize_ansi_output()
    parser = Console.argument_parser(HELP)
    parser.add_argument("path", nargs="?")
    args = parser.parse_args()
    if sys.platform != "win32":
        print(f"{FLRed}ERROR: This script only runs on Windows. Current platform: {sys.platform}{CRst}")
        return 1
    Console.print_banner("DIRECTORY SYMLINK REPAIR")
    root = args.path or Input.resolve_input_path("D:/test", prompt="Enter path to check", path_type="dir")
    candidates = [link for link in scan_links(root) if link.needs_directory_repair]
    if not candidates:
        print(f"{FLGreen}No symlink linked to a directory found under the specified path.{CRst}")
        return 0

    for link in candidates:
        print(f"{FLRed}FOUND:{CRst} {link.path} -> {link.target}")
    answer = input(f"{FLYellow}Found {len(candidates)} symlink(s) linked to a directory. Fix them? (y/n): {CRst}")
    if answer.strip().lower() != "y":
        print(f"{FLYellow}Cancelled by user.{CRst}")
        return 0

    repaired = 0
    for link in Progress.track(candidates, "Repairing links", "link", label=lambda item: item.path):
        try:
            repair_directory_link(link)
            repaired += 1
        except OSError as exc:
            Progress.write(f"  {FLRed}Failed to convert:{CRst} {link.path}. Error: {exc}")
    print(f"{FLGreen}Repaired {repaired} of {len(candidates)} links.{CRst}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
