"""Shared PDF output selection with numbered defaults and explicit replacement.

Requires PySide6. Workers stage output before honoring the returned overwrite flag.
"""

import os
import subprocess
from pathlib import Path

from PySide6 import QtCore, QtWidgets
from utils import *
from .preferences import remember_directory


def show_pdf_output(parent: QtWidgets.QWidget, title: str, message: str, output: Path) -> bool:
    """Show the completed export and return whether the user chose Open path."""
    QtWidgets.QApplication.alert(parent)
    box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Information, title, "",
                                QtWidgets.QMessageBox.StandardButton.Ok, parent)
    box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    box.setText(message)
    open_path = box.addButton("Open path", QtWidgets.QMessageBox.ButtonRole.ActionRole)
    box.setDefaultButton(QtWidgets.QMessageBox.StandardButton.Ok)
    box.setEscapeButton(QtWidgets.QMessageBox.StandardButton.Ok)
    box.exec()
    if box.clickedButton() is not open_path:
        return False
    try:
        System.reveal_file(output)
    except (OSError, subprocess.SubprocessError) as exc:
        QtWidgets.QMessageBox.warning(parent, "Cannot open path", f"{output.parent}\n{exc}")
    return True


def select_pdf_path(parent: QtWidgets.QWidget, suggested: Path) -> Path | None:
    """Choose a PDF filename; the caller handles collisions and publication."""
    return _select_output_path(parent, suggested, "Export PDF", ".pdf")


def _select_output_path(parent: QtWidgets.QWidget, suggested: Path, title: str, suffix: str) -> Path | None:
    selected, _ = QtWidgets.QFileDialog.getSaveFileName(parent, title, str(suggested),
        f"{suffix[1:].upper()} (*{suffix})", options=QtWidgets.QFileDialog.Option.DontConfirmOverwrite)
    if not selected:
        return None
    output = Path(selected)
    return output if output.suffix.lower() == suffix else output.with_suffix(suffix)


def choose_pdf_output(parent: QtWidgets.QWidget, source: Path, default: Path) -> tuple[Path, bool] | None:
    """Choose a PDF destination beside the source with explicit overwrite permission."""
    return choose_output(parent, source, default.with_suffix(".pdf"), "Export PDF")


def choose_output(parent: QtWidgets.QWidget, source: Path, default: Path, title: str) -> tuple[Path, bool] | None:
    """Choose an output and return its path plus explicit overwrite permission.

    Args:
        parent: Owner of the save and confirmation dialogs.
        source: Protected source PDF, including aliases/hard links.
        default: Desired filename, numbered by Paths.available_path if occupied.
        title: Save dialog title. The default's suffix determines the output format.
    Returns:
        (path, overwrite), or None when the user cancels or returns.
    Raises:
        OSError: Filesystem inspection or finding an unused default fails.
    No file is created or removed. A worker must still reject new collisions.
    """
    suggested = Paths.available_path(default)
    suffix = default.suffix.lower()
    output = _select_output_path(parent, suggested, title, suffix)
    if output is None:
        return None
    if output.resolve() == source.resolve() or output.exists() and os.path.samefile(output, source):
        QtWidgets.QMessageBox.warning(parent, "Source PDF", "Choose a destination other than the source PDF.")
        return None
    overwrite = output.exists()
    if overwrite:
        dialog = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Question, "Output already exists",
            f"Replace this output after processing succeeds?\n{output}", parent=parent)
        replace = dialog.addButton("Overwrite", QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        back = dialog.addButton("Return", QtWidgets.QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(back)
        dialog.exec()
        if dialog.clickedButton() is not replace:
            return None
    remember_directory(parent, f"save-{suffix[1:]}", output)
    return output, overwrite
