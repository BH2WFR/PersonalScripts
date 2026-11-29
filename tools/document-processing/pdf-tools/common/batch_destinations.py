"""Destination selection and collision decisions for batch PDF tools."""

from enum import StrEnum
from pathlib import Path
import re

from PySide6 import QtWidgets
from utils import Paths
from .file_actions import select_pdf_path
from .preferences import dialog_directory, remember_directory


class ConflictAction(StrEnum):
    RENAME = "Rename"
    REPLACE = "Replace"
    SKIP = "Skip"


def choose_destinations(parent: QtWidgets.QWidget, sources: list[Path], suffix: str) -> dict[Path, Path]:
    """Choose one filename or a common folder. Return an empty mapping on cancel."""
    first = sources[0]
    names = {path: f"{path.stem}_{suffix}.pdf" for path in sources}
    if len(sources) == 1:
        output = select_pdf_path(parent, first.parent / names[first])
        if output is None:
            return {}
        outputs = {first: output}
    else:
        directory = dialog_directory(parent, "save-pdf", first.parent)
        folder = QtWidgets.QFileDialog.getExistingDirectory(parent, "Choose output folder", directory)
        if not folder:
            return {}
        outputs = {path: Path(folder) / name for path, name in names.items()}
    remember_directory(parent, "save-pdf", outputs[first])
    return outputs


def renamed_output(output: Path, suffix: str) -> Path:
    """Find the first free name using the tool's suffix, then _2, _3, etc."""
    stem = re.sub(rf"_{re.escape(suffix)}(?:_\d+)?$", "", output.stem, flags=re.IGNORECASE)
    return Paths.available_path(output.with_name(f"{stem}_{suffix}{output.suffix}"), start=2)


def ask_conflict(parent: QtWidgets.QWidget, source: Path, output: Path, *,
                 can_replace: bool, multiple: bool) -> tuple[ConflictAction, bool]:
    """Return the action and whether it applies to later conflicts in this batch."""
    box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Question, "Output already exists",
                                f"Output for {source.name}\n\n{output}", parent=parent)
    role = QtWidgets.QMessageBox.ButtonRole
    rename = box.addButton("Rename", role.AcceptRole)
    replace = box.addButton("Replace", role.DestructiveRole)
    replace.setEnabled(can_replace)
    if not can_replace:
        box.setInformativeText("Choose another name or skip to protect the input files and folders.")
    skip = box.addButton("Skip", role.RejectRole)
    box.setDefaultButton(rename)
    box.setEscapeButton(skip)
    apply = QtWidgets.QCheckBox("Apply to all") if multiple else None
    if apply is not None:
        box.setCheckBox(apply)
    box.exec()
    clicked = box.clickedButton()
    action = ConflictAction.SKIP
    if clicked is rename:
        action = ConflictAction.RENAME
    elif clicked is replace:
        action = ConflictAction.REPLACE
    return action, apply is not None and apply.isChecked()
