"""File actions, conflict decisions and completion dialogs for PDF windows."""

from enum import StrEnum
import os
import subprocess
from collections.abc import Callable
from pathlib import Path

from PySide6 import QtCore, QtWidgets
from utils import *
from utils.qt_button_icons import ButtonIcon
from utils.qt_styles import set_button_style
from .preferences import remember_directory
from .protocol import Overwrite, REPLACE_SOURCE


class ConflictAction(StrEnum):
    RENAME = "Rename"
    REPLACE = "Replace"
    SKIP = "Skip"


def configure_pdf_buttons(open_button: QtWidgets.QPushButton, save_button: QtWidgets.QPushButton,
                          close_button: QtWidgets.QPushButton | None = None) -> None:
    """Apply the same icons and primary save action to single-document editors."""
    ButtonIcon.OPEN.apply_to(open_button)
    if close_button is not None:
        ButtonIcon.CLOSE.apply_to(close_button)
    ButtonIcon.SAVE_AS.apply_to(save_button)
    set_button_style(save_button, "blue")


def confirm_discard(parent: QtWidgets.QWidget, changes: str) -> bool:
    """Keep the current document unless the user explicitly discards changes."""
    buttons = QtWidgets.QMessageBox.StandardButton
    return QtWidgets.QMessageBox.question(parent, "Unsaved changes", f"Discard {changes}?",
                                         buttons.Discard | buttons.Cancel, buttons.Cancel) == buttons.Discard


def ask_pdf_password(parent: QtWidgets.QWidget, *, retry: bool = False, filename: str = "") -> str | None:
    """Return the masked password entry or None when the user cancels."""
    prompt = "Incorrect password. Re-enter the opening password" if retry else "Opening password"
    if filename:
        prompt += f" for {filename}"
    key, accepted = QtWidgets.QInputDialog.getText(parent, "PDF password", prompt + ":",
                                                   QtWidgets.QLineEdit.EchoMode.Password)
    return key if accepted else None


def show_pdf_output(parent: QtWidgets.QWidget, output: Path, details: str = "", *, title: str = "PDF saved") -> bool:
    """Report a published file and return whether the user chose Open path."""
    message = f"Saved:\n{output}"
    if details:
        message += f"\n\n{details}"
    return show_pdf_completion(parent, title, message, output=output)


def show_pdf_completion(parent: QtWidgets.QWidget, title: str, message: str, *,
                        output: Path | None = None, warning: bool = False) -> bool:
    """Request desktop attention once for a finished user action and show its result.

    Pass an output only for a published file. The return value indicates whether
    the user chose to reveal it in the file manager.
    """
    QtWidgets.QApplication.alert(parent)
    if output is None:
        notify = QtWidgets.QMessageBox.warning if warning else QtWidgets.QMessageBox.information
        notify(parent, title, message)
        return False
    icon = QtWidgets.QMessageBox.Icon.Warning if warning else QtWidgets.QMessageBox.Icon.Information
    box = QtWidgets.QMessageBox(icon, title, "", QtWidgets.QMessageBox.StandardButton.Ok, parent)
    box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    box.setText(message)
    open_path = box.addButton("Open path", QtWidgets.QMessageBox.ButtonRole.ActionRole)
    ButtonIcon.OPEN_FOLDER.apply_to(open_path)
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
    return _select_output_path(parent, suggested, "Save PDF", ".pdf")


def _select_output_path(parent: QtWidgets.QWidget, suggested: Path, title: str, suffix: str) -> Path | None:
    selected, _ = QtWidgets.QFileDialog.getSaveFileName(parent, title, str(suggested),
        f"{suffix[1:].upper()} (*{suffix})", options=QtWidgets.QFileDialog.Option.DontConfirmOverwrite)
    if not selected:
        return None
    output = Path(selected)
    return output if output.suffix.lower() == suffix else output.with_suffix(suffix)


def choose_pdf_output(parent: QtWidgets.QWidget, source: Path, operation: str, *,
                      can_replace_source: Callable[[], bool] = lambda: True,
                      single_page: bool = False) -> tuple[Path, Overwrite] | None:
    """Choose a PDF destination beside the source with explicit overwrite permission."""
    return choose_output(parent, source, operation, ".pdf", "Save PDF",
                         can_replace_source=can_replace_source, single_page=single_page)


def choose_output(parent: QtWidgets.QWidget, source: Path, operation: str, extension: str,
                  title: str, *, can_replace_source: Callable[[], bool] = lambda: True,
                  single_page: bool = False) -> tuple[Path, Overwrite] | None:
    """Offer a free name and keep the save dialog editable after an explicit collision."""
    suggested = Paths.document_output(source, operation, extension=extension)
    while output := _select_output_path(parent, suggested, title, extension):
        overwrite: Overwrite = False
        if os.path.lexists(output):
            original = output.is_file() and source.samefile(output)
            action, _ = ask_conflict(parent, source, output,
                                     can_replace=output.is_file() and (not original or can_replace_source()),
                                     multiple=False, original=original, single_page=single_page)
            if action == ConflictAction.SKIP:
                return None
            if action == ConflictAction.RENAME or (original and not can_replace_source()):
                suggested = Paths.document_output(output, operation, extension=extension)
                continue
            overwrite = REPLACE_SOURCE if original else True
        remember_directory(parent, f"save-{extension[1:]}", output)
        return output, overwrite
    return None


def ask_conflict(parent: QtWidgets.QWidget, source: Path, output: Path, *,
                 can_replace: bool, multiple: bool, original: bool = False,
                 single_page: bool = False) -> tuple[ConflictAction, bool]:
    """Return the action and whether it applies to later conflicts in this batch."""
    box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Warning if original else QtWidgets.QMessageBox.Icon.Question,
        "Overwrite the open source PDF?" if original else "Output already exists", "", parent=parent)
    box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    box.setText(f"This is the open source PDF:\n{source}\n\nReplacing it will discard its original contents. "
                "Renaming the output is recommended." if original else f"Output for {source.name}\n\n{output}")
    role = QtWidgets.QMessageBox.ButtonRole
    rename = box.addButton("Rename", role.AcceptRole)
    replace = box.addButton("Overwrite source PDF" if original else "Overwrite", role.DestructiveRole)
    replace.setEnabled(can_replace)
    if original and single_page:
        box.setInformativeText("Saving this page here would replace the entire document with one page.")
    elif not can_replace:
        box.setInformativeText("Choose another name or skip to protect the input files and folders.")
    skip = box.addButton("Skip" if multiple else "Cancel", role.RejectRole)
    box.setDefaultButton(rename)
    box.setEscapeButton(skip)
    apply = QtWidgets.QCheckBox("Apply to all") if multiple and not original else None
    if apply is not None:
        box.setCheckBox(apply)
    box.exec()
    clicked = box.clickedButton()
    action = ConflictAction.SKIP
    if clicked is rename:
        action = ConflictAction.RENAME
    elif clicked is replace and can_replace:
        action = ConflictAction.REPLACE
    return action, apply is not None and apply.isChecked()
