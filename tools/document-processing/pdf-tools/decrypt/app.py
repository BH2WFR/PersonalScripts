"""Display original PDF protection and decrypt selected files or an entire batch."""

from enum import IntEnum
from pathlib import Path

from PySide6 import QtCore, QtWidgets

from utils.gui_colors import TextColor
from . import OUTPUT_SUFFIX
from ..common.batch_window import BatchWindow, Column as FileColumn, show_batch
from ..common.protocol import Json, source_identity


class Column(IntEnum):
    PDFA = 3
    PROTECTED = 4
    PASSWORD = 5
    STATUS = 6


class DecryptorWindow(BatchWindow):
    """Inspect newly added sources in the worker before offering decryption."""

    verb = "Decrypt"
    suffix = OUTPUT_SUFFIX
    working = "Decrypting…"
    status_column = Column.STATUS
    inspect_on_add = True

    def _configure(self) -> None:
        ui = self.ui
        self.setWindowTitle("PDF Decryptor")
        for widget in (ui.settingsToolbar, ui.optionsToolbar, ui.scan):
            widget.hide()
        ui.export_selected.setText("Decrypt selected")
        ui.export_all.setText("Decrypt all")
        ui.export_all.setToolTip("Save unprotected copies of the listed PDFs that need conversion.")
        ui.files.setHeaderLabels(["File", "Original size", "Decrypted size", "PDF/A ID", "Protected", "Opening password", "Status"])
        ui.files.setColumnHidden(FileColumn.OUTPUT, True)
        yes_no: dict[str, TextColor] = {"Yes": "green", "No": "red"}
        self.text_colors.update(dict.fromkeys((Column.PDFA, Column.PROTECTED, Column.PASSWORD), yes_no))
        ui.files.headerItem().setToolTip(Column.PDFA, "PDF/A identification in the source metadata.")
        ui.files.headerItem().setToolTip(Column.PROTECTED, "The source PDF uses encryption, including permission-only protection.")
        ui.files.headerItem().setToolTip(Column.PASSWORD, "A password is required to open the source PDF.")

    def _initialize_row(self, row: QtWidgets.QTreeWidgetItem) -> None:
        for column in (Column.PDFA, Column.PROTECTED, Column.PASSWORD):
            row.setText(column, "Unknown")

    def _update_details(self, row: QtWidgets.QTreeWidgetItem, reply: dict[str, Json]) -> None:
        if "protected" not in reply:
            return
        if reply.get("source_replaced"):
            output = Path(str(reply["output"]))
            reply = {**reply, "pdfa": False, "protected": False, "opening_password": False,
                     "identity": source_identity(output.stat())}
            self.passwords.pop(output, None)
        for column, key in ((Column.PDFA, "pdfa"), (Column.PROTECTED, "protected"), (Column.PASSWORD, "opening_password")):
            value = reply[key]
            self._set_cell_text(row, column, "Yes" if value is True else "No" if value is False else "Unknown")
        # A plain PDF needs no save dialog, unless it changed since inspection.
        fingerprint = None
        if reply["pdfa"] is False and reply["protected"] is False:
            fingerprint = reply["identity"]
        row.setData(Column.STATUS, QtCore.Qt.ItemDataRole.UserRole, fingerprint)

    def _scan_status(self, reply: dict[str, Json]) -> str:
        return "Ready" if reply["pdfa"] or reply["protected"] else "No changes needed"

    def _export_paths(self, paths: list[Path]) -> list[Path]:
        pending = []
        for path in paths:
            row = self.rows[path]
            fingerprint = row.data(Column.STATUS, QtCore.Qt.ItemDataRole.UserRole)
            if fingerprint:
                try:
                    if fingerprint == source_identity(path.stat()):
                        self._set_cell_text(row, Column.STATUS, "No changes needed")
                        continue
                except OSError:
                    pass  # The worker reports the file error on its row.
            pending.append(path)
        return pending


def main(entry: Path, sources: list[Path]) -> int:
    """Open the decryptor with optional command-line inputs."""
    return show_batch(DecryptorWindow, entry, sources)
