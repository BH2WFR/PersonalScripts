#!/usr/bin/env python3
"""Terminal interface for link scanning and cleanup.

When adding or changing a scanning, cleanup or repair feature, update the
corresponding feature in link-utils-gui.py in the same change. Keep shared
link inspection and cleanup logic in link-utils/link_inspection.py.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools/filesystem/link-utils"))
from utils import *  # noqa: E402
from link_inspection import LinkType, remove_broken_link, remove_scanned_link, repair_directory_link, scan_links


HELP = f"""{FLYellow}LINK SCANNER{CRst}

Scan each link's immediate target and flag cycles among scanned entries.
Delete broken links or all scanned links after confirmation, or repair directory symlinks on Windows.

{FLYellow}Requirements:{CRst}
  Project runtime only; repairs require permission to modify the links.

{FLYellow}Usage:{CRst}
  python link-scanner.py [PATH] [--delete-all]
"""


def main() -> int:
    Console.initialize_ansi_output()
    parser = Console.argument_parser(HELP)
    parser.add_argument("path", nargs="?")
    parser.add_argument("--delete-all", action="store_true")
    args = parser.parse_args()
    Console.print_banner("LINK SCANNER")
    root = args.path or Input.resolve_input_path("/volumeUSB1/usbshare1-2", prompt="Enter path to check", path_type="dir")
    infos = list(scan_links(root))
    if not infos:
        kinds = "symlinks/junctions/hardlinks" if os.name == "nt" else "symlinks/hardlinks"
        print(f"{FLGreen}No {kinds} found under the specified path.{CRst}")
        return 0

    print(f"{FLYellow}Found {len(infos)} link(s):{CRst}\n")
    broken = []
    repairable = []
    markers = {
        LinkType.SYMLINK: f"{FLYellow}S{CRst}",
        LinkType.SYMLINKD: f"{FLGreen}D{CRst}",
        LinkType.JUNCTION: f"{FBlue}J{CRst}",
        LinkType.HARDLINK: f"{FLMagenta}H{CRst}",
    }
    for link in infos:
        status = ""
        if link.broken:
            broken.append(link)
            reason = ""
            if link.link_cycle:
                reason = ": LINK CYCLE"
            elif link.directory_link_to_file:
                reason = ": DIRECTORY LINK TO FILE"
            status = f" {CBold}{FLRed}[BROKEN{reason}]{CRst}"
        if link.needs_directory_repair:
            repairable.append(link)
            status += f" {FLRed}[SYMLINK TO DIR]{CRst}"
        print(f"  {markers[link.kind]}{status}: {link.path}")
        if link.kind is LinkType.HARDLINK:
            print(f"      COUNT={FLYellow}{link.hardlink_count}{CRst}")
        else:
            print(f"  {FGray}->{CRst} {FBlue}{link.target}{CRst}")

    deletions = infos if args.delete_all else broken
    if deletions:
        scope = f"all {len(infos)} scanned links under {root}" if args.delete_all else f"{len(broken)} broken links"
        if args.delete_all and any(link.kind is LinkType.HARDLINK for link in infos):
            print(f"{FLYellow}Deleting every hard-link name deletes the file data.{CRst}")
        answer = input(f"{FLYellow}Delete {scope}? (y/N): {CRst}")
        if answer.strip().lower() == "y":
            remove = remove_scanned_link if args.delete_all else remove_broken_link
            failed = 0
            for link in Progress.track(deletions, "Removing links", "link", label=lambda item: item.path):
                try:
                    remove(link)
                except OSError as exc:
                    failed += 1
                    Progress.write(f"  {FLRed}Failed to remove:{CRst} {link.path}. Error: {exc}")
            print(f"{FLGreen}Deleted {len(deletions) - failed} of {len(deletions)} links.{CRst}")
            if args.delete_all:
                return int(bool(failed))
        if args.delete_all:
            return 0
    if repairable:
        answer = input(f"{FLYellow}Found {len(repairable)} symlinks pointing to directories. Convert them to symlinkd? (y/n): {CRst}")
        if answer.strip().lower() == "y":
            repaired = 0
            for link in Progress.track(repairable, "Repairing links", "link", label=lambda item: item.path):
                try:
                    repair_directory_link(link)
                    repaired += 1
                except OSError as exc:
                    Progress.write(f"  {FLRed}Failed to convert:{CRst} {link.path}. Error: {exc}")
            print(f"{FLGreen}Repaired {repaired} of {len(repairable)} links.{CRst}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
