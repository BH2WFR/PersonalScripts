#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from utils import *  # noqa: E402

HELP = f"""{FLYellow}FFMPEG VIDEO TRIMMER{CRst}

Trim time ranges from video files with ffmpeg. This trims duration, not image edges.

{FLYellow}Requirements:{CRst}
  ffmpeg.

{FLYellow}Usage:{CRst}
  python ffmpeg-video-trimmer.py [VIDEO ...]
"""

if __name__ == "__main__" and sys.argv[1:] in (["--help"], ["-h"]):
    Console.print_help_and_exit(HELP)

# 基于 ffmpeg 的视频裁剪工具
# 需要先安装 ffmpeg，推荐使用 `scoop install ffmpeg` 安装

#============ 默认路径 (OS-aware) ===========
if sys.platform == "win32":
    DEFAULT_OUTPUT_DIR = os.path.join(os.environ.get("USERPROFILE", "C:\\"), "Videos", "cropped")
else:
    DEFAULT_OUTPUT_DIR = os.path.expanduser("~/Videos/cropped")


def main() -> int:
    Console.initialize_ansi_output()
    Console.print_banner("FFMPEG VIDEO TRIMMER")

    if "--help" in sys.argv or "-h" in sys.argv:

        print(HELP)
        return 0

    if not Environment.check_commands(CmdCheck("ffmpeg", hints={
        "windows": f"{FGray}scoop install ffmpeg{CRst}",
        "macos": f"{FGray}brew install ffmpeg{CRst}",
        "linux": f"{FGray}sudo apt install ffmpeg{CRst}",
    })):
        return 1

    #* 要裁剪哪个文件？
    if len(sys.argv) > 1:
        INPUT_PATHS: list = []
        for i in range(1, len(sys.argv)):
            p = sys.argv[i].strip()
            if not p.startswith("-") and p:
                if not os.path.exists(p):
                    print(f"{FLRed}Input file does not exist: {p}. EXIT...{CRst}\n")
                    return 1
                INPUT_PATHS.append(p)
    else:
        INPUT_PATHS = Input.resolve_input_paths_multi(
            prompt_text="Enter video file paths for cropping... (one per line, supports wildcards like *.mp4)",
            path_type="file",
            glob=True,
        )

    #* 输出到哪里？
    output_dir = Input.resolve_output_path(DEFAULT_OUTPUT_DIR, prompt="Enter output video file dir", path_type="dir")

    #* 编码是否变更？
    is_change_codec_str = input(f"{FLYellow}Change codec? (y/n, default n): {CRst}").strip().lower() or "n"
    if(is_change_codec_str not in ['y','n']):
        print(f"{FLRed}Invalid input. EXIT...{CRst}\n")
        return 1
    is_change_codec = (is_change_codec_str == 'y')

    #* 开始时间
    start_time = input(f"{FLYellow}Enter start time (format HH:MM:SS.mmm, default 00:00:00): {CRst}").strip() or "00:00:00"
    #* 结束时间
    end_time = input(f"{FLYellow}Enter end time (format HH:MM:SS.mmm): {CRst}").strip()


    #* 开始裁剪
    succeedCnt : int = 0
    failedCnt : int = 0
    with Progress("Trimming", "video", len(INPUT_PATHS)) as progress:
        for input_filepath in INPUT_PATHS:
            name = os.path.basename(input_filepath)
            output_path = os.path.join(output_dir, name)
            cmd = ["ffmpeg", "-hide_banner", "-ss", start_time, "-to", end_time, "-i", input_filepath]
            if not is_change_codec:
                cmd += ["-c", "copy"]
            if os.path.exists(output_path):
                # Keep FFmpeg's overwrite prompt visible and interactive.
                progress.clear()
                res = subprocess.run([*cmd, "-loglevel", "error", "-nostats", output_path]).returncode
            else:
                progress.status(name)
                res = progress.run([*cmd, output_path])
            if res != 0:
                Progress.write(f"{FLRed}Conversion failed: {input_filepath}{CRst}")
                failedCnt += 1
            else:
                succeedCnt += 1
            progress.update()

    print(f"{FLGreen}Output directory:{CRst} {FGray}{output_dir}{CRst}")
    print(f"{FLGreen}All conversions completed.{CRst} {FLGreen}Succeed: {succeedCnt}{CRst}, {FLRed}Failed: {failedCnt}{CRst}, {FLYellow}Total: {len(INPUT_PATHS)}{CRst}\n")
    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
