#!/usr/bin/env python3
"""Launch the metadata editor and its isolated PDF worker."""

import argparse
from pathlib import Path
import sys

ENTRY = Path(__file__).resolve()
sys.path[:0] = [str(ENTRY.parents[2]), str(ENTRY.parent)]
from utils import *  # noqa: E402
from _pdf_tools import run_pdf_module  # noqa: E402

HELP = """PDF METADATA EDITOR

Edit document properties, multilingual titles, custom fields and XMP in a separate PDF. Set or remove
PDF/A identification, permissions or opening passwords. PDF/A tags alone do
not establish archival conformance.

Requirements:
  PySide6, PyMuPDF >= 1.28, PyYAML.

Usage:
  python pdf-metadata-editor.py [INPUT.pdf]
"""


def main() -> int:
    """Start the GUI or serve requests from its private worker."""
    Console.initialize_ansi_output()
    parser = Console.argument_parser(HELP)
    parser.add_argument("source", nargs="?", type=Path)
    parser.add_argument("--pdf-tools-worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.pdf_tools_worker:
        return run_pdf_module("metadata_editor.worker")
    return run_pdf_module("metadata_editor.app", ENTRY, args.source, dependencies=("yaml",))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
