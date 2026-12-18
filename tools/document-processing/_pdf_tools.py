"""Load the private PDF package without importing Qt or a PDF engine on the help path."""

import argparse
import importlib
import importlib.util
from pathlib import Path
import sys
from types import ModuleType

from utils import *


PACKAGE_NAME = "personal_pdf_tools"


def load_pdf_module(module: str) -> ModuleType:
    """Register the source tree once. Frozen builds already provide the package alias."""
    if PACKAGE_NAME not in sys.modules and not (getattr(sys, "frozen", False) or "__compiled__" in globals()):
        directory = Path(__file__).resolve().with_name("pdf-tools")
        spec = importlib.util.spec_from_file_location(PACKAGE_NAME, directory / "__init__.py",
                                                      submodule_search_locations=[str(directory)])
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot load PDF tools from {directory}")
        package = importlib.util.module_from_spec(spec)
        sys.modules[PACKAGE_NAME] = package
        try:
            spec.loader.exec_module(package)
        except BaseException:
            sys.modules.pop(PACKAGE_NAME, None)
            raise
    return importlib.import_module(f"{PACKAGE_NAME}.{module}")


def run_pdf_module(module: str, *args: object, dependencies: tuple[str, ...] = ()) -> int:
    """Check the selected mode's dependencies and dispatch its private entry."""
    try:
        for dependency in dependencies:
            importlib.import_module(dependency)
        return load_pdf_module(module).main(*args)
    except ImportError as exc:
        print(f"{FLRed}Missing dependency: {exc.name or exc}. Install the packages listed in --help.{CRst}")
        return 1


def run_preview_editor(entry: Path, tool: str, help_text: str, *, dependencies: tuple[str, ...] = ()) -> int:
    """Dispatch an editor, its PDF worker or the shared one-page export worker."""
    parser = Console.argument_parser(help_text)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--pdf-page-worker", action="store_true", help=argparse.SUPPRESS)
    modes.add_argument("--pdf-tools-worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.pdf_page_worker:
        return run_pdf_module("common.page_export", dependencies=dependencies)
    if args.pdf_tools_worker:
        return run_pdf_module(f"{tool}.worker", dependencies=dependencies)
    return run_pdf_module(f"{tool}.app", entry, dependencies=dependencies)
