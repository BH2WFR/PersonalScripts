#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from utils import *  # noqa: E402


HELP = """AUDIO RECORDER

Test live microphone or system audio levels, then record directly to WAV/MP3
or keep a take in memory. Select the sample rate, channels and encoding quality.

Requirements:
  PySide6 >= 6.8, NumPy and FFmpeg with the fd protocol (libmp3lame for MP3).
  Windows capture: PyAudioWPatch. Linux system audio: pactl and parec on PulseAudio
  or PipeWire-Pulse. macOS system audio: macOS 13+, Swift and Screen Recording permission.
  On Linux, selecting a saved file requires dbus-send and a FileManager1 desktop service.

Usage:
  python audio-recorder.py
"""


def main() -> int:
    Console.initialize_ansi_output()
    Console.argument_parser(HELP).parse_args()
    command = CmdCheck("ffmpeg", hints={"any": "Install FFmpeg with the fd protocol and libmp3lame."})
    if not Environment.check_commands(command) or not command.path:
        return 1
    try:
        from audio_recorder.window import run
    except ImportError as exc:
        print(f"Audio Recorder needs PySide6 >= 6.8 and NumPy. Install the project requirements. ({exc})")
        return 1
    return run(str(command.path))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
