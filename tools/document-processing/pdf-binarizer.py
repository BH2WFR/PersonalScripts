#!/usr/bin/env python3

from pathlib import Path
import sys
from types import ModuleType

ENTRY = Path(__file__).resolve()
sys.path[:0] = [str(ENTRY.parents[2]), str(ENTRY.parent)]
from utils import *  # noqa: E402
from _pdf_tools import load_pdf_module, run_preview_editor  # noqa: E402

HELP = f"""{FLYellow}PDF BINARIZER{CRst}

Binarize scans with optional supersampling or reduce and recompress existing
one-bit images while keeping color and grayscale layers. Reuse shared scans
and optionally trim off-page pixels. Deskew corrections, searchable text,
links and bookmarks are preserved. Output removes encryption and PDF/A
identification.

{FLYellow}Requirements:{CRst}
  PySide6, PyMuPDF>=1.28, pypdf>=6, Pillow, numpy, opencv-python, tqdm,
  PyYAML, cryptography. Optional libtiff support in Pillow enables Group 4.
  Optional jbig2 from jbig2enc on PATH enables verified lossless JBIG2.

{FLYellow}Usage:{CRst}
  python pdf-binarizer.py
"""


def load_app(module: str = "binarizer.app") -> ModuleType:
    """Load the editor or a private module for this entry point."""
    return load_pdf_module(module)


def main() -> int:
    """Run the editor or its worker."""
    Console.initialize_ansi_output()
    return run_preview_editor(ENTRY, "binarizer", HELP)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
