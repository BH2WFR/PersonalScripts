#!/usr/bin/env python3

from pathlib import Path
import sys
from types import ModuleType

ENTRY = Path(__file__).resolve()
sys.path[:0] = [str(ENTRY.parents[2]), str(ENTRY.parent)]
from utils import *  # noqa: E402
from _pdf_tools import load_pdf_module, run_preview_editor  # noqa: E402

HELP = f"""{FLYellow}PDF FONT REPLACER{CRst}

Replace fonts or recolor text using ordered rules and page ranges, with previews.
Preserves text positions and document features without reflow or rasterization.
Missing glyphs/styles fail explicitly; exports remove encryption and PDF/A tags.

{FLYellow}Requirements:{CRst}
  PySide6, PyMuPDF>=1.28, fonttools, tqdm, PyYAML, cryptography.

{FLYellow}Usage:{CRst}
  python pdf-font-replacer.py
"""


def load_app(module: str = "font_replacer.app") -> ModuleType:
    """Load the editor or a private module for this entry point."""
    return load_pdf_module(module)


def main() -> int:
    """Run the editor or its worker."""
    Console.initialize_ansi_output()
    return run_preview_editor(ENTRY, "font_replacer", HELP)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
