#!/usr/bin/env python3

from pathlib import Path
import sys
from types import ModuleType

ENTRY = Path(__file__).resolve()
sys.path[:0] = [str(ENTRY.parents[2]), str(ENTRY.parent)]
from utils import *  # noqa: E402
from _pdf_tools import load_pdf_module, run_preview_editor  # noqa: E402

HELP = f"""{FLYellow}PDF RASTERIZER{CRst}

Render PDF pages as single images at a chosen DPI, with optional supersampling.
Processed pages lose selectable text and interactive forms. Skip pages to keep
their content. Output removes encryption and PDF/A identification.

{FLYellow}Requirements:{CRst}
  PySide6, PyMuPDF>=1.28, Pillow, PyYAML. Optional Pillow libtiff enables Group 4.

{FLYellow}Usage:{CRst}
  python pdf-rasterizer.py
"""


def load_app(module: str = "rasterizer.app") -> ModuleType:
    """Load the editor or a private module for this entry point."""
    return load_pdf_module(module)


def main() -> int:
    """Run the editor or its worker."""
    Console.initialize_ansi_output()
    return run_preview_editor(ENTRY, "rasterizer", HELP, dependencies=("pymupdf", "PIL.Image", "yaml"))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
