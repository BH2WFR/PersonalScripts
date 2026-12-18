#!/usr/bin/env python3
"""Launch the batch decryptor, its private worker or the single-file console tool."""

import argparse
from pathlib import Path
import sys

ENTRY = Path(__file__).resolve()
sys.path[:0] = [str(ENTRY.parents[2]), str(ENTRY.parent)]
from utils import *  # noqa: E402
from _pdf_tools import run_pdf_module  # noqa: E402


HELP = """PDF DECRYPTOR

Inspect and batch-remove PDF encryption, permission restrictions and PDF/A
identification. Other metadata and document structure are retained. Files that
require an opening password prompt for it when decrypted.

Only remove PDF protection if you are authorized to do so.
This project assumes no responsibility for disputes arising from its use.

Requirements:
  PyMuPDF. The GUI also requires PySide6 and PyYAML.

Usage:
  python pdf-decryptor.py [INPUT.pdf ...]
  python pdf-decryptor.py --cli [INPUT.pdf]
  python pdf-decryptor.py INPUT.pdf -o OUTPUT.pdf
"""


def main() -> int:
    """Open the GUI by default; retain single-input console operation with -o."""
    Console.initialize_ansi_output()
    parser = Console.argument_parser(HELP)
    parser.add_argument("sources", nargs="*", type=Path)
    parser.add_argument("-o", "--output")
    parser.add_argument("--cli", action="store_true")
    parser.add_argument("--pdf-tools-worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.cli or args.output is not None:
        if len(args.sources) > 1:
            parser.error("Console mode accepts one input PDF.")
        source = str(args.sources[0]) if args.sources else None
        return run_pdf_module("decryptor.cli", source, args.output, dependencies=("pymupdf",))
    if args.pdf_tools_worker:
        return run_pdf_module("decryptor.worker", dependencies=("pymupdf",))
    return run_pdf_module("decryptor.app", ENTRY, args.sources, dependencies=("pymupdf", "yaml"))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        Console.print_keyboard_interrupt_message_and_exit()
