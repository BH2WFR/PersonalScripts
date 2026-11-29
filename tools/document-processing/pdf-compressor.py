#!/usr/bin/env python3
"""Start the batch compressor or its isolated PDF worker."""

import argparse
import importlib
from pathlib import Path
import sys

ENTRY = Path(__file__).resolve()
sys.path.insert(0, str(ENTRY.parents[2]))
from utils import *  # noqa: E402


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
    module = "compress.worker" if args.pdf_tools_worker else "compress.app"
    try:
        if not args.pdf_tools_worker:
            for dependency in ("pymupdf", "PIL.Image", "yaml"):
                importlib.import_module(dependency)
        if getattr(sys, "frozen", False) or "__compiled__" in globals():
            app = importlib.import_module(f"personal_pdf_tools.{module}")
        else:
            app = importlib.import_module("pdf-ocr").load_app(module)
        return app.main() if args.pdf_tools_worker else app.main(ENTRY, args.sources)
    except ImportError as exc:
        print(f"{FLRed}Missing dependency: {exc.name}. Install the packages listed in --help.{CRst}")
        return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
