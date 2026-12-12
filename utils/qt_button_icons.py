"""Qt theme and style icons for explicitly selected button actions."""

from enum import Enum

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QAbstractButton, QStyle, QToolButton


_SP = QStyle.StandardPixmap


class ButtonIcon(Enum):
    """Native icons shared by project actions, with matching style fallbacks."""

    OPEN = ("document-open", _SP.SP_DialogOpenButton)
    OPEN_FOLDER = ("folder-open", _SP.SP_DirOpenIcon)
    SAVE = ("document-save", _SP.SP_DialogSaveButton)
    SAVE_AS = ("document-save-as", _SP.SP_DialogSaveButton)
    CLOSE = ("window-close", _SP.SP_DialogCloseButton)
    EXIT = ("application-exit", _SP.SP_DialogCloseButton)
    ADD = ("list-add", None)
    REMOVE = ("list-remove", None)
    DELETE = ("edit-delete", _SP.SP_TrashIcon)
    CLEAR = ("edit-clear", None)
    COPY = ("edit-copy", None)
    PASTE = ("edit-paste", None)
    FIND = ("edit-find", None)
    EDIT = ("document-edit", None)
    SELECT_ALL = ("edit-select-all", None)
    UNDO = ("edit-undo", None)
    INDENT = ("format-indent-more", None)
    UNINDENT = ("format-indent-less", None)
    REFRESH = ("view-refresh", _SP.SP_BrowserReload)
    REVERT = ("document-revert", _SP.SP_DialogResetButton)
    RESET = (None, _SP.SP_DialogResetButton)
    APPLY = (None, _SP.SP_DialogApplyButton)
    CANCEL = (None, _SP.SP_DialogCancelButton)
    RETRY = (None, _SP.SP_DialogRetryButton)
    STOP = ("process-stop", _SP.SP_MediaStop)
    FIT = ("zoom-fit-best", None)
    KEYBOARD = ("input-keyboard", None)
    RUN = ("system-run", None)

    def apply_to(self, *buttons: QAbstractButton) -> None:
        """Add the action icon to labeled buttons that have no explicit icon."""
        theme, fallback = self.value
        for button in buttons:
            if not button.icon().isNull():
                continue
            icon = QIcon.fromTheme(theme) if theme else QIcon()
            if icon.isNull() and fallback is not None:
                icon = button.style().standardIcon(fallback, None, button)
            if icon.isNull():
                continue
            if isinstance(button, QToolButton):
                caption = button.text()
                if caption:
                    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
                action = button.defaultAction()
                if action is not None:
                    action.setIcon(icon)
                    # QAction changes can replace a custom caption with iconText().
                    if button.text() != caption:
                        button.setText(caption)
                    continue
            button.setIcon(icon)
