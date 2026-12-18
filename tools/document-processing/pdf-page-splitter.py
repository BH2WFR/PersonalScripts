#!/usr/bin/env python3

from pathlib import Path
import sys
from types import ModuleType

ENTRY = Path(__file__).resolve()
sys.path[:0] = [str(ENTRY.parents[2]), str(ENTRY.parent)]
from utils import *  # noqa: E402
from _pdf_tools import load_pdf_module, run_preview_editor  # noqa: E402

HELP = f"""{FLYellow}PDF PAGE SPLITTER{CRst}

Split PDF pages into equal-size cropped pages with per-page overrides and padding,
without rasterizing text or resampling images. Remaps bookmarks and supported links.
Exports remove page labels, encryption and PDF/A identification.

{FLYellow}Requirements:{CRst}
  PySide6, PyMuPDF, tqdm, PyYAML, cryptography.

{FLYellow}Usage:{CRst}
  python pdf-page-splitter.py
"""


def load_app(module: str = "page_splitter.app") -> ModuleType:
    """Load the editor or a private module for this entry point."""
    return load_pdf_module(module)


def main() -> int:
    """Run the editor or its worker."""
    Console.initialize_ansi_output()
    return run_preview_editor(ENTRY, "page_splitter", HELP)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
