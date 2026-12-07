#!/usr/bin/env python3
"""Implementation notes.

Measure encoded bytes, not code points. Budget the extension and collision
suffix before truncating the stem; never split a multibyte character.
"""

import os
import sys
from typing import Optional

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from utils import *  # noqa: E402

HELP = f"""{FLYellow}FILENAME SHORTENER{CRst}

Find and shorten filenames exceeding an encoded byte limit, useful for encrypted
NAS folders. Preserves extensions and avoids name collisions with numeric suffixes.

{FLYellow}Requirements:{CRst}
  Project runtime only.

{FLYellow}Usage:{CRst}
  python filename-shortener.py [PATH] [--limit=143] [--encoding=utf-8]
"""

if __name__ == "__main__" and sys.argv[1:] in (["--help"], ["-h"]):
    Console.print_help_and_exit(HELP)


def get_truncated_filename(name: str, limit: int, encoding: str, de_dupe_idx: int = 0) -> str:
    """Fit an existing name to the requested byte budget, preserving its extension when possible."""
    stem, ext = os.path.splitext(name)
    tail = f"_{de_dupe_idx}{ext}" if de_dupe_idx > 0 else ext
    if len(tail.encode(encoding)) >= limit:
        return Paths.fit_filename(stem + tail, "", byte_limit=limit, encoding=encoding)
    return Paths.fit_filename(stem, tail, byte_limit=limit, encoding=encoding)


def main() -> int:
    Console.initialize_ansi_output()
    #* 交互输入
    Console.print_banner("FILENAME SHORTENER")

    if "--help" in sys.argv or "-h" in sys.argv:

        print(HELP)
        return 0

    ROOT = "/volumeUSB1/usbshare1-2"   # ← 改成要检查的目录
    LIMIT = 143
    ENCODING = "utf-8"

    # 解析命令行参数
    _arg_path: Optional[str] = None
    _arg_limit: Optional[int] = None
    _arg_encoding: Optional[str] = None
    for i in range(1, len(sys.argv)):
        arg = sys.argv[i]
        if arg.startswith("--limit="):
            _arg_limit = int(arg.split("=", 1)[1])
        elif arg.startswith("--encoding="):
            _arg_encoding = arg.split("=", 1)[1]
        elif not arg.startswith("--"):
            _arg_path = arg

    if _arg_path:
        ROOT = _arg_path
    else:
        ROOT = Input.resolve_input_path(ROOT, prompt="Enter path to check", path_type="dir")

    if _arg_limit is not None:
        LIMIT = _arg_limit
    else:
        LIMIT = int(Input.input_number(
            "Enter byte length limit",
            default=LIMIT,
            min_value=33,
            allow_float=False,
        ))

    if _arg_encoding is not None:
        ENCODING = _arg_encoding
    else:
        ENCODING = input(f"{FLCyan}Enter encoding (default: {ENCODING}): {CRst}") or ENCODING
    try:
        ''.encode(ENCODING)
    except LookupError:
        print(f"{FLRed}Invalid encoding. EXIT...{CRst}\n")
        return 1


    #* 用户确认
    print(f"path={FLYellow}{ROOT}{CRst}, limit={FLCyan}{LIMIT}{CRst} bytes" \
            f", encoding={FLCyan}{ENCODING}{CRst}. proceed? (y/n): ", end="")
    confirm = input().strip().lower()
    if confirm != 'y':
        print(f"{FLRed}Cancelled by user. EXIT...{CRst}\n")
        return 0


    cnt = 0
    overlongList = []
    print("")
    #* 遍历目录及子目录
    for dirpath, dirnames, filenames in os.walk(ROOT):
        for name in dirnames + filenames:
            byte_len = len(name.encode(ENCODING)) # UTF-8 编码的字节长度
            if byte_len > LIMIT:
                cnt += 1
                print(f"IDX={FLYellow}{cnt}{CRst} BYTES={FLCyan}{byte_len}{CRst} PATH={FLBlue}{dirpath}{CRst}/{FLRed}{name}{CRst}")
                overlongList.append(os.path.join(dirpath, name))


    if(cnt != 0):
        is_truncate = False
        truncate_input = input(f"\n{FLCyan}Found {cnt} overlong filenames. Truncate them? (y/n, default: n): {CRst}") or "n"
        if truncate_input.strip().lower() == 'y':
            truncated_paths = []
            for full_path in overlongList:
                dirpath, name = os.path.split(full_path)
                name_byte_len = len(name.encode(ENCODING))
                de_dupe_idx = 0
                truncated_name = ""
                while True: # 为了防止截断后重名，循环尝试加后缀
                    truncated_name = get_truncated_filename(name, LIMIT, ENCODING, de_dupe_idx)
                    new_full_path = os.path.join(dirpath, truncated_name)
                    if not (os.path.exists(new_full_path) or (new_full_path in truncated_paths)): # 不重名就行
                        break
                    if(de_dupe_idx > 5000): # 防止死循环
                        print(f"    {FLRed}Failed to find non-duplicate truncated name for:{CRst} `{full_path}` after 5000 attempts. Skipping...")
                        truncated_name = ""
                        break
                    de_dupe_idx += 1
                if truncated_name == "":
                    continue
                truncated_byte_len = len(truncated_name.encode(ENCODING))
                new_full_path = os.path.join(dirpath, truncated_name)
                truncated_paths.append(new_full_path)
                try:
                    # 检查 truncate 后会不会重名
                    os.rename(full_path, dst=new_full_path) #* 重命名
                    print(f"{FLYellow}RENAMED:{CRst} `{FLRed}{full_path}{CRst}` -> `{FLGreen}{new_full_path}{CRst}`" \
                        f"，bytes: {FLCyan}{name_byte_len} -> {truncated_byte_len}{CRst}")
                except Exception as e:
                    print(f"{FLRed}ERROR: Failed to rename:{CRst} `{full_path}`, Error: {e}")


    #* 结束
    print(f"\nDone. Overlong entries count = {FLGreen if cnt==0 else FLRed}{cnt}{CRst}.\n")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
