#!/usr/bin/env python3
"""Implementation notes.

Keep the deletion-name allowlist explicit and scope traversal to the
selected tree; changes to that allowlist alter the tool's deletion policy.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from utils import *  # noqa: E402

HELP = f"""{FLYellow}OS JUNK CLEANER{CRst}

Remove known OS-generated metadata and cache files recursively, such as .DS_Store,
Thumbs.db and desktop.ini. Deletion affects the selected directory tree.

{FLYellow}Requirements:{CRst}
  Project runtime only; permission to delete matching files.

{FLYellow}Usage:{CRst}
  python os-junk-cleaner.py [PATH]
"""

if __name__ == "__main__" and sys.argv[1:] in (["--help"], ["-h"]):
    Console.print_help_and_exit(HELP)


JUNK_NAMES = {".DS_Store", "__MACOSX__", "Thumbs.db", ".AppleDouble", ".Spotlight-V100", ".Trashes", "desktop.ini"}


def main() -> int:
    Console.initialize_ansi_output()
    Console.print_banner("OS JUNK CLEANER")

    if "--help" in sys.argv or "-h" in sys.argv:

        print(HELP)
        return 0


    #============ 用户交互 ===========
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        root = sys.argv[1]
    else:
        root = Input.resolve_input_path(".", prompt="Enter path to clean", path_type="dir")
    print(f"{FLYellow}  -> target: {root}{CRst}")


    #============ 扫描并删除 ===========
    deleted_count = 0
    failed_count = 0
    for dirpath, dirnames, filenames in Progress.track(
        os.walk(root, topdown=True), "Cleaning", "dir", label=lambda entry: entry[0],
    ):
        # 跳过 __MACOSX__ 目录本身（作为文件夹整体删除）
        to_remove_dirs = [d for d in dirnames if d in JUNK_NAMES]
        for d in to_remove_dirs:
            full = os.path.join(dirpath, d)
            try:
                if os.path.isdir(full):
                    shutil.rmtree(full)
                else:
                    os.unlink(full)
                deleted_count += 1
            except Exception as e:
                failed_count += 1
                Progress.write(f"  {FLRed}FAIL:{CRst} {full} -> {e}")
            dirnames.remove(d)  # 防止 os.walk 继续进入已删除的目录

        # 删除垃圾文件
        for name in filenames:
            if name in JUNK_NAMES:
                full = os.path.join(dirpath, name)
                try:
                    os.unlink(full)
                    deleted_count += 1
                except Exception as e:
                    failed_count += 1
                    Progress.write(f"  {FLRed}FAIL:{CRst} {full} -> {e}")


    if failed_count:
        print(f"{FLGreen}Removed: {deleted_count}{CRst}, {FLRed}failed: {failed_count}{CRst}")
    elif deleted_count == 0:
        print(f"{FLGreen}No junk files found.{CRst}\n")
    else:
        print(f"\n{FLGreen}Done. {deleted_count} junk file(s) removed.{CRst}\n")

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
