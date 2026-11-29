"""Single-file console interface for existing PDF decryptor workflows."""

import os
import sys

import pymupdf
from pymupdf.mupdf import FzErrorBase
from utils import *


def main(input_path: str | None, output: str | None) -> int:
    """Prompt for a single source, authenticate it and save an unrestricted copy."""
    Console.print_banner("PDF DECRYPTOR")
    if sys.platform == "win32":
        DEFAULT_INPUT = "D:/input.pdf"
    else:
        DEFAULT_INPUT = os.path.expanduser("~/input.pdf")

    while True:
        filepath = input_path or Input.resolve_input_path(
            DEFAULT_INPUT, prompt="Enter input PDF file path", path_type="file",
        )
        input_path = None  # A retry must request a new path, even with a CLI input.
        if not filepath or not os.path.exists(filepath):
            print(f"{FLRed}Invalid input file path. EXIT...{CRst}\n")
            return 1

        try:
            with Pdf.open_document(filepath) as (document, _):
                print(f"{FLGreen}PDF loaded successfully. Total pages: {document.page_count}{CRst}")
                protected = Pdf.is_protected(document)
                has_pdfa = Pdf.has_pdfa_identification(document)
                if not protected and not has_pdfa:
                    print(f"{FLYellow}WARNING: No encryption, permission restrictions, or PDF/A identification found."
                          f" No processing is needed.{CRst}")
                    reopen = Menu.select(
                        [MenuOption(["R"], "Open another PDF", True),
                         MenuOption(["X"], "Exit", False)],
                        prompt="Next action", required=True, default_key="X", separator=False,
                    )
                    if reopen:
                        continue
                    Console.print_exit_message("No PDF written.")
                    return 0
                if has_pdfa and not protected:
                    print("No encryption or permission restrictions found; only PDF/A identification will be removed.")
                elif has_pdfa:
                    print("PDF/A identification will also be removed.")

                _stem, _ext = os.path.splitext(os.path.basename(filepath))
                default_output = os.path.join(os.path.dirname(filepath) or ".", f"{_stem}_decrypted{_ext or '.pdf'}")
                output_path = Input.resolve_output_path(
                    output or default_output, prompt="Enter output PDF file path", path_type="file",
                )
                print("  -> writing an unprotected PDF without PDF/A identification...")
                Pdf.save_new(document, output_path)
        except (OSError, ValueError, RuntimeError, pymupdf.FileDataError, FzErrorBase) as exc:
            print(f"{FLRed}PDF processing failed: {exc}{CRst}")
            return 1

        print(f"{FLGreen}Processed PDF saved to: {output_path}{CRst}\n")
        return 0
