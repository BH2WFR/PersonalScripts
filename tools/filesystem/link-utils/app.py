"""Qt application for creating, scanning and repairing filesystem links."""

import os
import sys
from collections.abc import Callable
from typing import Any

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

from create_view import CreatePage
from gui_tasks import Job
from link_creation import ConflictAction, CreationMode
from scan_view import ScanPage
from single_view import SinglePage
from ui_mainwindow import Ui_MainWindow
from utils.qt_styles import set_text_style
from utils.qt_widgets import configure_qt_application
from utils.system import System


class MainWindow(W.QMainWindow):
    """Coordinate link creation, scan results and background filesystem jobs."""

    def __init__(self) -> None:
        self.explorer_hwnd = 0
        super().__init__()
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)
        self.admin_tasks = W.QCheckBox("Run file operations as administrator", self)
        self.admin_tasks.setToolTip("Request Windows elevation for each create, scan, repair or delete operation.")
        self.ui.tabs.setCornerWidget(self.admin_tasks)
        self.admin_tasks.setVisible(os.name == "nt" and not System.is_elevated())
        self.job: Job | None = None
        self.conflict_dialog: W.QMessageBox | None = None
        self.on_complete: Callable[[Any], None] | None = None
        self.keep_partial = False
        self.close_when_done = False
        self.clipboard_retry = C.QTimer(self)
        self.clipboard_retry.setSingleShot(True)
        self.clipboard_retry.timeout.connect(self._write_clipboard)
        self._copy_text = ""
        self._copy_attempts = 0
        self.broken_count = W.QLabel(self)
        set_text_style(self.broken_count, "red", bold=True)
        self.ui.statusbar.addPermanentWidget(self.broken_count)
        self.repairable_count = W.QLabel(self)
        set_text_style(self.repairable_count, "orange")
        self.ui.statusbar.addPermanentWidget(self.repairable_count)
        self.ui.tabs.currentChanged.connect(self.update_scan_counts)
        self.stop_button = W.QPushButton("Stop", self)
        self.stop_button.setIcon(self.style().standardIcon(W.QStyle.StandardPixmap.SP_MediaStop))
        self.ui.statusbar.addPermanentWidget(self.stop_button)
        self.stop_button.clicked.connect(self.stop_job)
        self.stop_button.hide()
        self.ui.progress.hide()
        self.creation = CreatePage(self)
        self.single_page = SinglePage(self)
        self.ui.tabs.addTab(self.single_page, "Create Links (Single)")
        self.scan_page = ScanPage(self)
        self.ui.tabs.addTab(self.scan_page, "Scan and Repair Links")
        self.update_scan_counts()

    def update_scan_counts(self) -> None:
        page = self.ui.tabs.currentWidget()
        self.broken_count.setVisible(isinstance(page, ScanPage))
        self.repairable_count.setVisible(isinstance(page, ScanPage) and os.name == "nt")
        if isinstance(page, ScanPage):
            self.broken_count.setText(f"Broken targets: {page.broken_count:,}")
            if os.name == "nt":
                self.repairable_count.setText(page.repairable_count_text)

    def showEvent(self, event: G.QShowEvent) -> None:
        super().showEvent(event)
        if os.name == "nt" and W.QApplication.platformName() == "windows" and System.is_elevated():
            from utils.qt_windows_drops import register_explorer_drops
            hwnd = int(self.winId())
            if hwnd != self.explorer_hwnd:
                register_explorer_drops(hwnd)
                self.explorer_hwnd = hwnd

    def nativeEvent(self, event_type: C.QByteArray | bytes | bytearray | memoryview, message: int) -> object:
        if self.explorer_hwnd and event_type == b"windows_generic_MSG":
            from utils.qt_windows_drops import handle_explorer_drop
            if handle_explorer_drop(self, int(message)):
                return True, 0
        return super().nativeEvent(event_type, message)

    def status(self, text: str) -> None:
        self.ui.statusbar.showMessage(text)

    def copy_text(self, text: str) -> None:
        """Copy the latest selection, retrying transient Windows clipboard contention."""
        self.clipboard_retry.stop()
        self._copy_text = text
        self._copy_attempts = 0
        self._write_clipboard()

    def _write_clipboard(self) -> None:
        clipboard = W.QApplication.clipboard()
        clipboard.setText(self._copy_text)
        if W.QApplication.platformName() == "windows" and not clipboard.ownsClipboard():
            self._copy_attempts += 1
            if self._copy_attempts < 5:
                self.clipboard_retry.start(100)
                return
            self.warn("The clipboard is busy. Copy the selection again.")
        self._copy_text = ""

    def warn(self, message: str, details: str = "") -> None:
        box = W.QMessageBox(W.QMessageBox.Icon.Warning, "Link Utilities", message, parent=self)
        box.setTextFormat(C.Qt.TextFormat.PlainText)
        if details:
            box.setDetailedText(details)
        box.exec()

    def confirm(self, message: str) -> bool:
        box = W.QMessageBox(W.QMessageBox.Icon.Question, "Link Utilities", message, parent=self)
        box.setTextFormat(C.Qt.TextFormat.PlainText)
        box.setStandardButtons(W.QMessageBox.StandardButton.Yes | W.QMessageBox.StandardButton.No)
        box.setDefaultButton(W.QMessageBox.StandardButton.No)
        return box.exec() == W.QMessageBox.StandardButton.Yes

    @C.Slot(str, object)
    def conflict(self, path: str, answer: list[ConflictAction]) -> None:
        if self.job is None or self.job.isInterruptionRequested():
            answer[0] = ConflictAction.SKIP_ALL
            return
        box = W.QMessageBox(W.QMessageBox.Icon.Question, "Destination already exists", path, parent=self)
        box.setTextFormat(C.Qt.TextFormat.PlainText)
        labels = {
            ConflictAction.SKIP: "Skip", ConflictAction.SKIP_ALL: "Skip all",
            ConflictAction.OVERWRITE: "Overwrite", ConflictAction.OVERWRITE_ALL: "Overwrite all",
        }
        buttons = {}
        one_link = self.ui.tabs.currentWidget() is self.single_page and self.single_page.directory_mode is CreationMode.DIRECT
        for action, label in labels.items():
            if one_link and action in (ConflictAction.SKIP_ALL, ConflictAction.OVERWRITE_ALL):
                continue
            role = (W.QMessageBox.ButtonRole.RejectRole if action in (ConflictAction.SKIP, ConflictAction.SKIP_ALL)
                    else W.QMessageBox.ButtonRole.DestructiveRole)
            button = box.addButton(label, role)
            buttons[button] = action
            if action is ConflictAction.SKIP:
                box.setDefaultButton(button)
                box.setEscapeButton(button)
        self.conflict_dialog = box
        try:
            box.exec()
            if self.job.isInterruptionRequested():
                answer[0] = ConflictAction.SKIP_ALL
            else:
                answer[0] = buttons.get(box.clickedButton(), ConflictAction.SKIP)
        finally:
            self.conflict_dialog = None
            box.deleteLater()

    def start_job(self, message: str, task: Callable[[Job], Any], done: Callable[[Any], None],
                  *, keep_partial: bool = False) -> None:
        if self.job is not None:
            return
        self.job = job = Job(task, self)
        self.on_complete = done
        self.keep_partial = keep_partial
        self.ui.tabs.setEnabled(False)
        self.ui.progress.setRange(0, 0)
        self.ui.progress.show()
        self.stop_button.setEnabled(True)
        self.stop_button.show()
        self.status(message)
        job.conflict.connect(self.conflict, C.Qt.ConnectionType.BlockingQueuedConnection)
        job.progress.connect(self.show_progress)
        job.finished.connect(self.job_finished)
        job.start()

    def stop_job(self) -> None:
        if self.job is not None:
            self.job.requestInterruption()
            if self.conflict_dialog is not None:
                self.conflict_dialog.reject()
            self.stop_button.setEnabled(False)
            self.status("Stopping after the current filesystem operation…")

    @C.Slot(int, int)
    def show_progress(self, value: int, total: int) -> None:
        self.ui.progress.setRange(0, total)
        self.ui.progress.setValue(value)

    @C.Slot()
    def job_finished(self) -> None:
        job, done = self.job, self.on_complete
        if job is None:
            return
        self.job = self.on_complete = None
        self.ui.tabs.setEnabled(True)
        self.ui.progress.hide()
        self.stop_button.hide()
        self.status("")
        job.deleteLater()
        if self.close_when_done:
            self.close()
            return
        if job.error:
            self.warn(job.error)
        else:
            if job.stopped and (not self.keep_partial or job.result is None):
                self.status("Stopped.")
                return
            if done is not None:
                done(job.result)
            if job.stopped:
                self.status("Stopped. " + self.ui.statusbar.currentMessage())

    def closeEvent(self, event: G.QCloseEvent) -> None:
        if self.job is not None:
            self.close_when_done = True
            self.job.closing = True
            self.stop_job()
            event.ignore()
        else:
            super().closeEvent(event)


def run(sources: list[str]) -> int:
    """Start the window, optionally preloading source paths from the launcher."""
    application = W.QApplication.instance() or W.QApplication([sys.argv[0]])
    assert isinstance(application, W.QApplication)
    configure_qt_application(application)
    window = MainWindow()
    window.show()
    if len(sources) == 1:
        window.ui.tabs.setCurrentWidget(window.single_page)
        window.single_page.select_source(sources[0])
    elif sources:
        window.creation.add([os.path.expanduser(source) for source in sources])
    return application.exec()
