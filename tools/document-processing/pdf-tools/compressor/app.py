"""Compressor controls for the shared PDF batch window."""

from enum import IntEnum
from pathlib import Path

from PySide6 import QtWidgets

from ..common.batch_window import BatchWindow, show_batch
from ..common.protocol import Json
from .ui_options import Ui_CompressionOptions


class Column(IntEnum):
    RATIO = 3
    DPI = 4


class CompressorWindow(BatchWindow):
    """Configure image compression and display per-file size and DPI results."""

    completion_title = "Compression complete"
    scan_title = "DPI scan complete"
    suffix = "compressed"
    extra_output_columns = (Column.RATIO,)

    def _configure(self) -> None:
        self.setWindowTitle("PDF Compressor")
        self._setup_file_list("Compress", "Compression ratio", "Max DPI")
        self.ui.scan.setText("Detect max DPI")
        self.ui.files.headerItem().setToolTip(Column.RATIO, "Compressed size as a percentage of the original size.")
        self.options = options = Ui_CompressionOptions()
        options.setupUi(self.ui.options_slot)
        options.dpi.setRange(1, 9600)
        options.dpi.setValue(200)
        options.quality.setRange(1, 100)
        options.quality.setValue(80)
        options.deduplicate.setChecked(True)

    def _initialize_row(self, row: QtWidgets.QTreeWidgetItem) -> None:
        row.setText(Column.DPI, "Not checked")

    def _options(self) -> dict[str, Json]:
        ui = self.options
        return {"dpi": ui.dpi.value(), "quality": ui.quality.value(), "deduplicate": ui.deduplicate.isChecked(),
                "grayscale": ui.grayscale.isChecked(), "jpeg_for_lossless": ui.jpeg_for_lossless.isChecked(),
                "compress_non_images": ui.compress_non_images.isChecked()}

    def _update_details(self, row: QtWidgets.QTreeWidgetItem, reply: dict[str, Json]) -> None:
        if reply["kind"] == "scanned":
            dpi = reply["dpi"]
            row.setText(Column.DPI, f"{dpi:,.1f}" if isinstance(dpi, (float, int)) else "No images")
        elif reply["kind"] == "exported":
            size, output = reply["size"], reply["output_size"]
            assert isinstance(size, int) and isinstance(output, int)
            row.setText(Column.RATIO, f"{output / size:.1%}")

    def _output_tip(self, reply: dict[str, Json]) -> str:
        return f"{reply['output']}\nImages rewritten: {reply['rewritten']} · Duplicates merged: {reply['merged']}"


def main(entry: Path, sources: list[Path]) -> int:
    """Open the compressor with optional command-line inputs."""
    return show_batch(CompressorWindow, entry, sources)
