"""Destination selection and collision decisions for batch PDF tools."""

from pathlib import Path

from PySide6 import QtWidgets
from utils import Paths
from .file_actions import ConflictAction as ConflictAction, ask_conflict as ask_conflict, select_pdf_path
from .preferences import dialog_directory, remember_directory


def choose_destinations(parent: QtWidgets.QWidget, sources: list[Path], suffix: str) -> dict[Path, Path]:
    """Choose one filename or a common folder. Return an empty mapping on cancel."""
    first = sources[0]
    if len(sources) == 1:
        output = select_pdf_path(parent, Paths.document_output(first, suffix, extension=".pdf"))
        if output is None:
            return {}
        outputs = {first: output}
    else:
        directory = dialog_directory(parent, "save-pdf", first.parent)
        folder = QtWidgets.QFileDialog.getExistingDirectory(parent, "Choose output folder", directory)
        if not folder:
            return {}
        outputs = {}
        reserved: set[Path] = set(sources)
        for path in sources:
            output = Paths.document_output(path, suffix, directory=Path(folder), extension=".pdf",
                                           check_existing=False, reserved=reserved)
            outputs[path] = output
            reserved.add(output)
    remember_directory(parent, "save-pdf", outputs[first])
    return outputs


def renamed_output(output: Path, suffix: str, reserved: tuple[Path, ...] = ()) -> Path:
    """Find the first free name using the tool's suffix, then _2, _3, etc."""
    return Paths.document_output(output, suffix, reserved=reserved)
