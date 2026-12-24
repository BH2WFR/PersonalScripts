#!/usr/bin/env python3
"""Terminal interface for link creation.

When adding or changing a creation feature, update the corresponding feature
in link-utils-gui.py in the same change. Keep shared creation logic in
link-utils/link_creation.py.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools/filesystem/link-utils"))
from utils import *  # noqa: E402
from link_creation import (
    DIRECTORY_LINK_TYPES, FILE_LINK_TYPES, TARGET_PATH_LABELS, ConflictAction, CreationMode, TargetPathMode,
    classify_sources, create_links, directory_sources, prepare_destination, target_path_modes,
)
from link_inspection import LinkType

HELP = f"""{FLYellow}LINK CREATOR{CRst}

Create symbolic links or hard links, including flat links and mirrored directory
trees. Windows also supports directory junctions.

{FLYellow}Requirements:{CRst}
  Administrator privileges on Windows or root privileges on Linux and macOS.
  The tool requests elevation automatically when needed.

{FLYellow}Usage:{CRst}
  python link-creator.py [PATH ...]
"""


def choose_link_type(types: tuple[LinkType, ...], prompt: str) -> LinkType:
    """Present the link types available for one source category."""
    if len(types) == 1:
        return types[0]
    labels = {
        LinkType.SYMLINK: "Symlink (soft link)",
        LinkType.HARDLINK: "Hardlink (same file, no stored target path)",
        LinkType.SYMLINKD: "SymlinkD (directory soft link, supports relative paths)",
        LinkType.JUNCTION: "Junction (directory junction, absolute path)",
    }
    return Menu.select(
        [MenuOption([str(i)], labels[kind], value=kind) for i, kind in enumerate(types, 1)],
        prompt=prompt, default_key="1",
    ) or types[0]


def choose_conflict(path: str) -> ConflictAction:
    """Ask how to handle this destination and subsequent conflicts in the batch."""
    print(f"\n{FLYellow}Conflict: {FLRed}{path}{FLYellow} already exists.{CRst}")
    return Menu.select(
        [
            MenuOption(["S"], "skip", value=ConflictAction.SKIP),
            MenuOption(["SA"], "skip all", value=ConflictAction.SKIP_ALL),
            MenuOption(["O"], "overwrite", value=ConflictAction.OVERWRITE),
            MenuOption(["OA"], "overwrite all", value=ConflictAction.OVERWRITE_ALL),
        ],
        prompt="Choose", default_key="S", inline=True, separator=False,
    ) or ConflictAction.SKIP


def main() -> int:
    Console.initialize_ansi_output()
    parser = Console.argument_parser(HELP)
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args()
    System.restart_elevated()
    Console.print_banner("LINK CREATOR")
    if sys.platform in {"linux", "darwin"} and "SUDO_UID" in os.environ:
        os.environ["HOME"] = str(ConfigStore.user_home())

    if args.paths:
        paths = [os.path.expanduser(p.strip()) if os.name != "nt" else p.strip()
                 for p in args.paths if p.strip()]
    else:
        paths = Input.resolve_input_paths_multi(
            prompt_text="Enter source paths (one per line, supports wildcards like *.txt)",
            path_type="any", glob=True,
        )
    sources = classify_sources(paths)
    other_count = len(sources.skipped)
    print(f"  {FLYellow}Files{CRst}  : {FLGreen}{len(sources.files)}{CRst}")
    print(f"  {FLYellow}Dirs{CRst}   : {FLGreen}{len(sources.directories)}{CRst}")
    print(f"  {FLBlue}Others{CRst} : {FGray}{other_count}{CRst}")
    if other_count:
        print(f"{FLYellow}Special or missing paths will be skipped.{CRst}")
    if not sources.files and not sources.directories:
        print(f"{FLRed}No valid paths to process.{CRst}")
        return 1

    mode = CreationMode.DIRECT
    if len(sources.directories) == 1 and not sources.files:
        print(f"\n{FLYellow}Only one directory detected. Additional options:{CRst}")
        mode = Menu.select(
            [
                MenuOption(["0"], "Link the directory itself", value=CreationMode.DIRECT),
                MenuOption(["1"], "Link files/subdirs inside the directory (flat, same level)", value=CreationMode.FLAT),
                MenuOption(["2"], "Recursively mirror directory structure with links", value=CreationMode.RECURSIVE),
            ],
            prompt="Choose", default_key="0", separator=False,
        ) or CreationMode.DIRECT
        if mode is not CreationMode.DIRECT:
            directory = sources.directories[0]
            print(f"\n{FLYellow}  -> scanning contents of: {directory}{CRst}")
            sources = directory_sources(directory, mode)
            other_count = len(sources.skipped)
            print(f"  Files: {len(sources.files)}, Dirs: {len(sources.directories)}")
            if not sources.files and not sources.directories:
                print(f"{FLRed}No linkable contents found.{CRst}")
                return 1

    file_type = choose_link_type(FILE_LINK_TYPES, "Choose for files") if sources.files else None
    dir_type = None
    if sources.directories and mode is not CreationMode.RECURSIVE:
        dir_type = choose_link_type(DIRECTORY_LINK_TYPES, "Choose for directories")

    print(f"\n{FLYellow}--- Target directory ---{CRst}")
    destination = input(f"{FLCyan}Enter target directory: {CRst}").strip()
    if not destination:
        print(f"{FLRed}No target directory provided.{CRst}")
        return 1
    destination = prepare_destination(destination)

    modes = target_path_modes(file_type, dir_type)
    path_mode = TargetPathMode.ABSOLUTE
    if len(modes) > 1:
        path_mode = Menu.select(
            [MenuOption([str(i)], TARGET_PATH_LABELS[m], value=m) for i, m in enumerate(modes, 1)],
            prompt="Choose target path style for symlinks", default_key="1",
        ) or TargetPathMode.ABSOLUTE

    print(f"\n{FLYellow}--- Summary ---{CRst}")
    print(f"  Files      : {len(sources.files)}, link type: {file_type.name if file_type else 'N/A'}")
    directory_style = "real directory" if mode is CreationMode.RECURSIVE else (dir_type.name if dir_type else "N/A")
    print(f"  Directories: {len(sources.directories)}, type: {directory_style}")
    print(f"  Others     : {other_count}")
    print(f"  Target     : {FLYellow}{destination}{CRst}")
    if len(modes) > 1:
        print(f"  Symlink target path: {TARGET_PATH_LABELS[path_mode]}")
    if mode:
        print(f"  Mirror     : mode {mode.value}")
    if (input(f"\n{FLCyan}Proceed? (y/n, default y): {CRst}").strip().lower() or "y") != "y":
        print(f"{FLYellow}Cancelled.{CRst}")
        return 0

    succeeded = failed = skipped = 0
    total = len(sources.files) + (len(sources.directories) if dir_type else 0)
    with Progress("Creating links", "link", total) as progress:
        def resolve_conflict(path: str) -> ConflictAction:
            progress.clear()
            return choose_conflict(path)

        for result in create_links(sources, destination, file_type, dir_type, path_mode, on_conflict=resolve_conflict):
            progress.status(result.path)
            if result.warning:
                Progress.write(f"  {FLYellow}{result.warning}{CRst}")
            if result.skipped:
                skipped += 1
            elif result.error:
                failed += 1
                target = f" -> {result.relative_target}" if result.relative_target else ""
                Progress.write(f"  {CBold}{FLRed}FAIL:{CRst} {result.path}{target} -> {result.error}")
            else:
                succeeded += 1
            progress.update()
    print(f"\n{FLGreen}Done. Succeed: {succeeded}{CRst}, Skipped: {skipped}, "
          f"{FLRed}Failed: {failed}{CRst}, Total: {succeeded + skipped + failed}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
    except OSError as exc:
        sys.exit(f"ERROR: {exc}")
