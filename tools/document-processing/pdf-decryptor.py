#!/usr/bin/env python3
"""Launch the batch decryptor, its private worker or the single-file console tool."""

import argparse
import importlib
from pathlib import Path
import sys

ENTRY = Path(__file__).resolve()
sys.path.insert(0, str(ENTRY.parents[2]))
from utils import *  # noqa: E402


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
    console = args.cli or args.output is not None
    if console and len(args.sources) > 1:
        parser.error("Console mode accepts one input PDF.")
    if console:
        module = "decrypt.cli"
    else:
        module = "decrypt.worker" if args.pdf_tools_worker else "decrypt.app"
    try:
        importlib.import_module("pymupdf")
        if not console and not args.pdf_tools_worker:
            importlib.import_module("yaml")
        if "personal_pdf_tools" in sys.modules or getattr(sys, "frozen", False) or "__compiled__" in globals():
            app = importlib.import_module(f"personal_pdf_tools.{module}")
        else:
            app = importlib.import_module("pdf-ocr").load_app(module)
        if console:
            return app.main(str(args.sources[0]) if args.sources else None, args.output)
        return app.main() if args.pdf_tools_worker else app.main(ENTRY, args.sources)
    except ImportError as exc:
        print(f"{FLRed}Missing dependency: {exc.name}. Install the packages listed in --help.{CRst}")
        return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        Console.print_keyboard_interrupt_message_and_exit()
