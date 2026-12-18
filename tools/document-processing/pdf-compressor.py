#!/usr/bin/env python3
"""Start the batch compressor or its isolated PDF worker."""

import argparse
from pathlib import Path
import sys

ENTRY = Path(__file__).resolve()
sys.path[:0] = [str(ENTRY.parents[2]), str(ENTRY.parent)]
from utils import *  # noqa: E402
from _pdf_tools import run_pdf_module  # noqa: E402


HELP = """PDF COMPRESSOR

Batch-compress embedded images by target DPI and JPEG quality. Lower-resolution
images keep their pixel dimensions. Options allow JPEG for lossless images,
lossless compression of non-image data and merging of duplicate images.
Choose a filename for one PDF or an output folder for a batch. Smaller copies
are saved without encryption or PDF/A identification.

Requirements:
  PySide6, PyMuPDF >= 1.28, Pillow, PyYAML.

Usage:
  python pdf-compressor.py [INPUT.pdf ...]
"""


def main() -> int:
    """Launch the GUI with optional input files, or serve its private requests."""
    Console.initialize_ansi_output()
    parser = Console.argument_parser(HELP)
    parser.add_argument("sources", nargs="*", type=Path)
    parser.add_argument("--pdf-tools-worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.pdf_tools_worker:
        return run_pdf_module("compressor.worker")
    return run_pdf_module("compressor.app", ENTRY, args.sources, dependencies=("pymupdf", "PIL.Image", "yaml"))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
