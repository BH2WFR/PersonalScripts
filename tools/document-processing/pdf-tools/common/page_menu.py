"""Context actions for the complete page displayed by a PDF preview."""

from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6 import QtCore, QtGui, QtWidgets

from utils.qt_images import copy_image_to_clipboard, save_png
from .file_actions import choose_output, show_pdf_output
from .jobs import JobRunner
from .protocol import Json
from .task_control import publish


@dataclass(frozen=True)
class DisplayedPage:
    """Identify a displayed page and its one-based position in the underlying PDF."""

    source: Path
    number: int
    source_number: int
    entry: Path
    password: str = field(repr=False)


class _PageSaveDialog(QtWidgets.QDialog):
    """Keep the worker and its inputs alive until the staged save finishes or stops."""

    def __init__(self, parent: QtWidgets.QWidget, entry: Path) -> None:
        super().__init__(parent)
        self.setWindowTitle("Save page as PDF")
        self.runner = JobRunner(entry, self, worker_argument="--pdf-page-worker")
        layout = QtWidgets.QVBoxLayout(self)
        self.status = QtWidgets.QLabel("Saving page…")
        layout.addWidget(self.status)
        self.buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.runner.completed.connect(self._finished)
        self.result_message: dict[str, Json] = {}

    def reject(self) -> None:
        self.runner.stop()
        self.buttons.setEnabled(False)
        self.status.setText("Stopping…")

    def _finished(self, message: dict[str, Json]) -> None:
        self.result_message = message
        self.accept()

    def save(self, page: DisplayedPage, output: Path, overwrite: bool, pixels: QtGui.QPixmap | None) -> bool:
        """Run a cancellable single-page export and release the captured raster after completion."""
        request: dict[str, Json] = {"operation": "export-page", "path": str(page.source),
            "page": page.source_number, "password": page.password, "output": str(output), "overwrite": overwrite}
        with ExitStack() as resources:
            resources.callback(self.deleteLater)
            if pixels is not None:
                directory = resources.enter_context(TemporaryDirectory(prefix="pdf-preview-"))
                raster = Path(directory) / "page.png"
                save_png(pixels.toImage(), raster)
                request["png"] = str(raster)
            self.runner.start(request)
            if self.runner.busy:
                self.exec()
            self.runner.shutdown()
        if self.result_message.get("kind") == "error":
            raise ValueError(str(self.result_message.get("message")))
        return self.result_message.get("kind") == "exported"


def show_page_menu(parent: QtWidgets.QWidget, position: QtCore.QPoint, page: DisplayedPage,
                   pixels: QtGui.QPixmap) -> QtGui.QAction | None:
    """Act on the captured frame, or return a selected tool-specific action to its owner."""
    menu = QtWidgets.QMenu(parent)
    source_pdf = menu.addAction("Save this page as PDF (source)")
    image_pdf = menu.addAction("Save this page as PDF (image)")
    png = menu.addAction("Save this page as PNG")
    menu.addSeparator()
    copy = menu.addAction("Copy this page as image")
    tool_actions: dict[QtGui.QAction, QtGui.QAction] = {}
    if actions := parent.actions():
        menu.addSeparator()
        for action in actions:
            item = menu.addAction(action.text())
            item.setEnabled(action.isEnabled())
            tool_actions[item] = action
    try:
        chosen = menu.exec(position)
        if chosen is None:
            return None
        if chosen in tool_actions:
            return tool_actions[chosen]
        if chosen is copy:
            copy_image_to_clipboard(pixels.toImage())
            return None
        extension = ".png" if chosen is png else ".pdf"
        stem = f"{page.source.stem}_p{page.number}" + ("_image" if chosen is image_pdf else "")
        destination = choose_output(parent, page.source, page.source.with_name(stem + extension), chosen.text())
        if destination is None:
            return None
        output, overwrite = destination
        if chosen is png:
            if overwrite:
                save_png(pixels.toImage(), output)
            else:
                with TemporaryDirectory(prefix=".pdf-preview-", dir=output.parent) as directory:
                    staged = Path(directory) / "page.png"
                    save_png(pixels.toImage(), staged)
                    publish(staged, output, None)
        else:
            dialog = _PageSaveDialog(parent, page.entry)
            if not dialog.save(page, output, overwrite, pixels if chosen is image_pdf else None):
                return None
        show_pdf_output(parent.window(), "Page saved", f"Saved:\n{output}", output)
    except (OSError, ValueError) as exc:
        QtWidgets.QMessageBox.warning(parent, "Cannot save page", str(exc))
    finally:
        menu.deleteLater()
    return None
