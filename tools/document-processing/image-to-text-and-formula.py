#!/usr/bin/env python3
"""Launch batch image OCR or its private serial worker."""

import argparse
from importlib.util import find_spec
from pathlib import Path
import sys

ENTRY = Path(__file__).resolve()
sys.path[:0] = [str(ENTRY.parents[2]), str(ENTRY.parent)]
from utils import *  # noqa: E402
from _pdf_tools import run_pdf_module  # noqa: E402

HELP = """IMAGE TO TEXT AND FORMULA

Extract text or formulas from files and clipboard images, individually or in batches.
Use local OCR or a vision API with separate text and formula conversations. Export text, Markdown or LaTeX.

Requirements:
  Python packages: PySide6, Pillow, RapidOCR, ONNX Runtime, NumPy, OpenCV, PyMuPDF,
  litellm, openai, httpx, truststore and markdown-it-py.
  API recognition requires a cloud or local vision endpoint.
  Optional offline formulas: PaddlePaddle CPU, tokenizers and the PaddleOCR LaTeX_OCR_rec model.
  Optional formula preview: Qt WebEngine and local MathJax 2 SVG assets.

Usage:
  python image-to-text-and-formula.py
"""


def main() -> int:
    Console.initialize_ansi_output()
    parser = Console.argument_parser(HELP)
    parser.add_argument("--pdf-tools-worker", action="store_true", help=argparse.SUPPRESS)
    if parser.parse_args().pdf_tools_worker:
        return run_pdf_module("ocr.worker")
    missing = [name for name in ("litellm", "openai", "httpx", "truststore") if find_spec(name) is None]
    if find_spec("markdown_it") is None:
        missing.append("markdown-it-py")
    if missing:
        print("Missing required Python packages. Install with: python -m pip install " + " ".join(missing))
        return 1
    return run_pdf_module("ocr.image_app", ENTRY)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
