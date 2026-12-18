"""Single-file console interface for existing PDF decryptor workflows."""

from contextlib import ExitStack
from pathlib import Path
import os
import sys

import pymupdf
from pymupdf.mupdf import FzErrorBase
from utils import *
from . import OUTPUT_SUFFIX
from ..common.protocol import REPLACE_SOURCE
from ..common.worker_io import Message, run_output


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
            with ExitStack() as inputs:
                document, _ = inputs.enter_context(Pdf.open_document(filepath))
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

                source = Path(filepath)
                output_path, overwrite = Input.choose_document_output(
                    source, OUTPUT_SUFFIX, extension=".pdf", selected=output, prompt="Enter output PDF file path")
                replace_source = overwrite and source.samefile(output_path)
                print("  -> writing an unprotected PDF without PDF/A identification...")
                def save(request: Message) -> Message:
                    Pdf.save_new(document, str(request["output"]), overwrite=request["overwrite"] is True)
                    return {"kind": "exported", "output": request["output"]}

                run_output({"path": filepath, "output": output_path,
                            "overwrite": REPLACE_SOURCE if replace_source else overwrite}, save, inputs.close)
        except (OSError, ValueError, RuntimeError, pymupdf.FileDataError, FzErrorBase) as exc:
            print(f"{FLRed}PDF processing failed: {exc}{CRst}")
            return 1

        print(f"{FLGreen}Processed PDF saved to: {output_path}{CRst}\n")
        return 0
