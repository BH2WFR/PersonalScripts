#!/usr/bin/env python3

from pathlib import Path
import sys
from types import ModuleType

ENTRY = Path(__file__).resolve()
sys.path[:0] = [str(ENTRY.parents[2]), str(ENTRY.parent)]
from utils import *  # noqa: E402
from _pdf_tools import load_pdf_module, run_preview_editor  # noqa: E402

HELP = f"""{FLYellow}PDF BOOKMARK EDITOR{CRst}

Recognize a table of contents with a vision model, edit bookmarks and page labels,
and export a new PDF without changing page content. Selected TOC images are sent
to the configured API; recognition drafts stay in memory.

{FLYellow}Requirements:{CRst}
  PySide6, PyMuPDF, PyYAML, cryptography, litellm, openai, httpx, truststore.
  A vision API or running local vision model is required for recognition.

{FLYellow}Usage:{CRst}
  python pdf-bookmark-editor.py
"""


def load_app(module: str = "bookmark_editor.app") -> ModuleType:
    """Load the editor or a private module for this entry point."""
    return load_pdf_module(module)


def main() -> int:
    """Run the editor or its worker."""
    Console.initialize_ansi_output()
    return run_preview_editor(ENTRY, "bookmark_editor", HELP, dependencies=("truststore",))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
