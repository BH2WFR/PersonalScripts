#!/usr/bin/env python3

from pathlib import Path
import sys
from types import ModuleType

ENTRY = Path(__file__).resolve()
sys.path[:0] = [str(ENTRY.parents[2]), str(ENTRY.parent)]
from utils import *  # noqa: E402
from _pdf_tools import load_pdf_module, run_preview_editor  # noqa: E402

HELP = f"""{FLYellow}PDF OCR{CRst}

Add a compact text layer to scanned PDFs for searching and copying whole paragraphs or pages.
Clear existing hidden OCR for recognition again, or deskew whole pages from text geometry.
Normalize PDF page rotation to improve text selection in readers such as Readest.
Exports remove encryption and PDF/A tags.

{FLYellow}Requirements:{CRst}
  PySide6, PyMuPDF>=1.28, fonttools, rapidocr>=3.10,<4, onnxruntime,
  OpenCV, NumPy, Pillow, pypdf, PyYAML, httpx, cryptography.

{FLYellow}Usage:{CRst}
  python pdf-ocr.py
"""


def load_app(module: str = "ocr.app") -> ModuleType:
    """Load the editor or a private module for this entry point."""
    return load_pdf_module(module)


def main() -> int:
    """Run the editor or its worker."""
    Console.initialize_ansi_output()
    return run_preview_editor(ENTRY, "ocr", HELP)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
