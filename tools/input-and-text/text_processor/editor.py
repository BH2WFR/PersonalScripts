"""Notify the text processor after a paste through any Qt editor action."""

from PySide6.QtCore import QMimeData, Signal
from PySide6.QtWidgets import QMessageBox, QPlainTextEdit

from utils.qt_clipboard import original_mime_text


class InputEditor(QPlainTextEdit):
    """Notify the processor after a paste through any of Qt's editor actions."""

    pasted = Signal()

    def insertFromMimeData(self, source: QMimeData) -> None:
        text = original_mime_text(source)
        if not text:
            QMessageBox.warning(self, "Paste", "No text found on the clipboard.")
            return
        self.insertPlainText(text)
        self.pasted.emit()
