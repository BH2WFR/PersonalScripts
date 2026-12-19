"""Edit bookmarks and page labels while managing a resumable TOC recognition queue."""

from collections import deque
from collections.abc import Sequence
from dataclasses import asdict, replace
import datetime
from pathlib import Path
import sys
from typing import Callable, cast

from PySide6 import QtCore, QtGui, QtWidgets
from utils.qt_button_icons import ButtonIcon
from utils.qt_images import copy_image_to_clipboard
from utils.gui_colors import TextColor
from utils.qt_styles import on_theme_change, set_button_style, set_text_style, theme_text_color
from utils.qt_widgets import configure_qt_application, monospace_ui_font

from utils import *
from ..common.bookmark_editor import BookmarkEditor, OutlineRow
from ..common.crop_viewer import Rectangle
from utils.qt_file_drops import FileDropFilter
from ..common.file_actions import (ask_pdf_password, choose_pdf_output, configure_pdf_buttons,
                                   show_pdf_completion, show_pdf_output)
from ..common.tooltips import TooltipFilter
from ..common.jobs import EditorJobs
from ..common.page_toolbar import set_preview_tab_order
from ..common.llm_window import LlmWindow
from ..common.task_buttons import TaskButtons
from ..common.preferences import choose_pdf_input, read_preferences, remember_directory, save_preferences
from ..common.protocol import Json
from ..common.page_cache import PageCache, pixmap_bytes
from ..common.preview_buffer import PageImage, PreviewBuffer
from ..common.range_input import RangeInput
from .recognition import SYSTEM_PROMPT, build_request
from .model import MAX_DRAFT, Bookmark, BookSession, ConversationTurn, NeedsInformation, Status, TocPage
from .ui_mainwindow import Ui_BookmarksWindow

STATUS_COLORS: dict[Status, TextColor] = {
    Status.PENDING: "blue", Status.DONE: "green", Status.MODIFIED: "green",
    Status.ERROR: "red", Status.NEEDS_INFO: "red",
}


class BookmarksWindow(LlmWindow[EditorJobs], Ui_BookmarksWindow):
    """Own a single book and its ordered recognition queue, with explicit PDF export."""

    def __init__(self, entry: Path) -> None:
        super().__init__()
        self.session: BookSession | None = None
        # The visible selection can change without losing earlier drafts or their bookmark sources.
        self._marked: dict[int, TocPage] = {}
        self.password = ""
        self.dirty = False
        self._loading = False
        self._init_api_state()
        self._source: Path | None = None
        self._running = False
        self._queue_pause_requested = False
        self._recognition_paused = False
        self._problem_page: int | None = None
        self._warning: QtWidgets.QDialog | None = None
        self._after_export: Callable[[], object] | None = None
        self._queue: deque[int] = deque()
        self._queue_total = 0
        self._queue_done = 0
        self._active: int | None = None
        self._pending_turn: ConversationTurn | None = None
        self._pending_recognition: Callable[[], None] | None = None
        self._retry_run = False
        self._last_image_count = 0
        self._purpose = ""
        self._render_target: tuple[int, float] | None = None
        self._shown: tuple[int, float] | None = None
        self._closing = False
        self._close_when_idle = False
        self._undo: list[list[Bookmark]] = []
        self.runner = EditorJobs(entry, self, refresh=self._enabled, completed=self._completed)
        self.preview_buffer = PreviewBuffer()
        self.preview_cache = PageCache[tuple[float, PageImage]](lambda frame: pixmap_bytes(frame[1]))
        self._init_api_clients()
        self.draft_timer = QtCore.QTimer(self)
        self.draft_timer.setSingleShot(True)
        self.draft_timer.setInterval(400)
        self.draft_timer.timeout.connect(self._apply_yaml)
        self._build()
        self.tooltips = TooltipFilter(self)
        self.setAcceptDrops(True)
        self.file_drops = FileDropFilter(self, self.open_path, lambda: not self._api_busy and not self.runner.busy, suffixes=(".pdf",))
        self._enabled()

    def _build(self, *, preserve_size: bool = False) -> None:
        size = self.size()
        self.setupUi(self)
        self.runner.controlStatus.connect(self.status.setText)
        configure_pdf_buttons(self.open_button, self.export_button, self.close_pdf_button)
        ButtonIcon.CLEAR.apply_to(self.clear_toc_button, self.clear_bookmarks, self.label_clear, self.label_clear_all)
        ButtonIcon.ADD.apply_to(self.add_roots)
        ButtonIcon.EDIT.apply_to(self.supplement_button)
        ButtonIcon.UNDO.apply_to(self.undo_bookmarks)
        ButtonIcon.RETRY.apply_to(self.retry_button, self.retry_all_button, self.information_retry)
        ButtonIcon.APPLY.apply_to(self.apply_yaml, self.label_numbered)
        ButtonIcon.COPY.apply_to(self.copy_image)
        ButtonIcon.DELETE.apply_to(self.delete_pages_button)
        if preserve_size:
            self.resize(size)
        self.open_button.clicked.connect(self._open_dialog)
        self.close_pdf_button.clicked.connect(self._close_pdf)
        for spin in (self.toc_first, self.toc_last, self.body_pdf):
            spin.setRange(1, 1)
            spin.setKeyboardTracking(False)
        self.body_book.setRange(1, 1_000_000)
        self.body_book.setKeyboardTracking(False)
        self.current_page_buttons = [self.toc_first_current_button, self.toc_last_current_button, self.body_pdf_current_button]
        for button, spin in zip(self.current_page_buttons, (self.toc_first, self.toc_last, self.body_pdf)):
            button.clicked.connect(lambda _checked=False, target=spin: self._use_current_page(target))
            button.setToolTip("Fill this field with the currently displayed physical PDF page.")
        self.body_pdf.editingFinished.connect(self._mapping_changed)
        self.body_book.editingFinished.connect(self._mapping_changed)
        self.mark_toc_button.clicked.connect(self._mark_toc)
        self.mark_toc_button.setToolTip("Preview the selected TOC pages and adjust their recognition boxes. Optional before Run TOC.")
        self.clear_toc_button.clicked.connect(self._clear_toc)
        self.clear_toc_button.setToolTip("Clear all TOC tasks and recognition settings; keep existing bookmarks.")
        self.angle.setRange(-180, 180)
        self.angle.setDecimals(1)
        self.angle.setSuffix(" °")
        self.angle.setKeyboardTracking(False)
        self.angle.editingFinished.connect(self._rotation_changed)
        self.draw_crop.toggled.connect(self._enabled)
        self.whole_page.clicked.connect(self._whole_page)
        self.unmark.clicked.connect(self._unmark_toc)
        self.requirements.setPlaceholderText("Instructions and corrections for this book")
        self.requirements.setToolTip("Book-wide instructions. Changes apply from the start of the conversation on the next request.")
        self.requirements.textChanged.connect(self._requirements_changed)
        self.clear_context.setToolTip("Clear previous LLM exchanges once before the queue starts. Keeps recognized results, drafts and your requirements. Current-page diagnostics still accompany retries.")
        self.only_pending.setChecked(True)
        self.append_existing.setToolTip("Keep original bookmarks alongside recognized entries when applying YAML.")
        self.reset_page_labels.setToolTip(
            "After recognition completes, label marked TOC pages C1, C2, and so on, "
            "and number body pages from the printed page mapping. Keep other front-matter labels.")
        for check in (self.clear_context, self.only_pending, self.append_existing):
            check.toggled.connect(self._options_changed)
        self.add_roots.clicked.connect(self._add_roots)
        self.include_cover.setToolTip("After recognition, add a top-level Cover bookmark for PDF page 1.")
        self.include_toc.setToolTip("After recognition, add a top-level Table of Contents bookmark for the first marked page.")
        self.add_roots.setToolTip("Add the selected bookmarks now without duplicating existing ones.")
        for check in (self.include_cover, self.include_toc):
            check.toggled.connect(self._enabled)
        self.clear_bookmarks.clicked.connect(self._clear_bookmarks)
        self.undo_bookmarks.clicked.connect(self._undo_bookmarks)

        self.api_tab = self._api_form(SYSTEM_PROMPT)
        self.refresh_balance_after_toc = self.api_tab.ui.refresh_balance_after_toc
        preferences = read_preferences(self, "bookmarks")
        self.refresh_balance_after_toc.setChecked(preferences.get("refresh_balance_after_toc") is True)
        self.refresh_balance_after_toc.toggled.connect(
            lambda checked: save_preferences(self, "bookmarks", {"refresh_balance_after_toc": checked}))
        self.refresh_balance_after_toc.show()
        self.tabs.insertTab(1, self.api_tab, "API")

        self.label_range = QtWidgets.QLineEdit()
        self.label_range.setPlaceholderText("1,2,5-10,-1; append |odd or |even")
        self.label_first.setRange(-1_000_000, 1_000_000)
        self.label_first.setValue(1)
        self.label_first.setKeyboardTracking(False)
        self.label_range_input = RangeInput(self.label_range)
        self.range_slot.addWidget(self.label_range_input)
        self.label_numbered.clicked.connect(self._label_numbered)
        self.label_clear.clicked.connect(self._label_clear)
        self.label_clear_all.clicked.connect(lambda: self._label_clear(True))

        self.run_button.clicked.connect(lambda: self._request_recognition(self._run_all))
        self.run_button.setToolTip("Recognize the current TOC page range directly. No preview is required.")
        set_button_style(self.run_button, "blue")
        self.retry_button.clicked.connect(lambda: self._request_recognition(self._retry))
        self.retry_all_button.clicked.connect(lambda: self._request_recognition(self._retry_all))
        self.retry_all_button.setToolTip("Resend every marked TOC page in page order, even accepted pages. Ignores the pending-only checkbox; each reply replaces only its source page's results.")
        for button in (self.run_button, self.retry_button, self.retry_all_button):
            # Receive mouse clicks before committing the focused editor. Its
            # focus-out may start a render and disable this button mid-click.
            # Tab focus keeps keyboard activation available.
            button.setFocusPolicy(QtCore.Qt.FocusPolicy.TabFocus)
        self.yaml.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        self.yaml.setFont(monospace_ui_font())
        self.yaml.setPlaceholderText('- {page: 1, level: 1, index: "", title: "Introduction"}')
        self.yaml.textChanged.connect(self._yaml_changed)
        self.trace.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        self.trace.setReadOnly(True)
        self.trace.setPlaceholderText("Request settings, problems and original replies for this page appear here. Kept in memory only.")
        self.information_status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.information.setReadOnly(True)
        self.information.setPlaceholderText("Questions, requested information and errors for this page.")
        self.go_to_task.clicked.connect(self._go_to_task)
        ButtonIcon.REVERT.apply_to(self.go_to_task)
        self.information_retry.clicked.connect(self._retry_information)
        self.yaml_status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.apply_yaml.clicked.connect(self._apply_yaml)
        self.supplement_button.clicked.connect(self._supplement)
        self.copy_image.clicked.connect(self._copy_image)
        self.result_tabs.currentChanged.connect(self._result_tab_changed)

        self.viewer.cropChanged.connect(self._crop_changed)
        self.toolbar.bind_viewer(self.viewer)
        self.viewer.bind_source_replacement(self.runner, self._reload_source, ready=lambda: not self._api_busy and self._pending_recognition is None)
        self.toolbar.stepRequested.connect(self._step)
        self.toolbar.pageRequested.connect(self.go_page)
        self.tree = BookmarkEditor(editable=True, show_level=True,
                                   current_page=lambda: self.session.current_page if self.session else 1)
        self.tree.changed.connect(self._tree_changed)
        self.tree.pageRequested.connect(lambda index: self.go_page(index + 1))
        on_theme_change(self.pages, self._refresh_toc_rows)
        self.pages.pageRequested.connect(lambda index: self.go_page(index + 1))
        self.pages.setToolTip("Click or use arrow/PgUp/PgDn keys to turn pages. Ctrl/Shift selects multiple pages.")
        self.pages.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.pages.itemClicked.connect(self._page_clicked)
        self.pages.itemSelectionChanged.connect(self._enabled)
        self.page_toc_action = QtGui.QAction("This page is TOC", self.pages)
        self.page_toc_action.setCheckable(True)
        self.page_toc_action.triggered.connect(self._toggle_selected_toc)
        self.pages.addAction(self.page_toc_action)
        self.page_mapping_actions: list[QtGui.QAction] = []
        for text, target in (("Set as first TOC PDF page", self.toc_first),
                             ("Set as last TOC PDF page", self.toc_last),
                             ("Set as first body PDF page...", self.body_pdf)):
            action = QtGui.QAction(text, self.pages)
            action.triggered.connect(lambda _checked=False, spin=target: self._set_selected_page(spin))
            self.pages.addAction(action)
            self.page_mapping_actions.append(action)
        self.page_mapping_separator = QtGui.QAction(self.pages)
        self.page_mapping_separator.setSeparator(True)
        self.pages.addAction(self.page_mapping_separator)
        self.edit_label_action = QtGui.QAction("Edit label...", self.pages)
        self.edit_label_action.triggered.connect(lambda: self._page_labels())
        self.pages.addAction(self.edit_label_action)
        self.clear_label_action = QtGui.QAction("Clear label", self.pages)
        self.clear_label_action.triggered.connect(lambda: self._page_labels(clear=True))
        self.pages.addAction(self.clear_label_action)
        label_separator = QtGui.QAction(self.pages)
        label_separator.setSeparator(True)
        self.pages.addAction(label_separator)
        self.delete_pages_action = QtGui.QAction("Delete selected pages...", self.pages)
        self.delete_pages_action.setShortcut(QtGui.QKeySequence.StandardKey.Delete)
        self.delete_pages_action.setShortcutContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.delete_pages_action.triggered.connect(self._delete_pages)
        self.pages.addAction(self.delete_pages_action)
        self.pages.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.ActionsContextMenu)
        self.delete_pages_button.clicked.connect(self._delete_pages)
        self.navigation.insertTab(0, self.tree, "Bookmarks")
        self.navigation.setCurrentIndex(0)
        self.content.setStretchFactor(0, 1)
        self.content.setSizes([650, 320])
        self.progress_bar.setVisible(False)
        self.task_buttons = TaskButtons(self.runner, external_pause=self._toggle_queue_pause, external_stop=self._stop)
        self.task_slot.addWidget(self.task_buttons)
        self.export_button.clicked.connect(self._export)
        self.splitter.setSizes([420, 1080])
        set_preview_tab_order(self.left, self.toolbar, self.content, self.task_buttons, self.export_button)
        if self._api_loaded:
            self._show_api_profiles()
        else:
            self._load_api_preferences()

    def _enabled(self, *_args: object) -> None:
        if not hasattr(self, "export_button"):
            return
        session = self.session
        loaded = session is not None
        idle = not self.runner.blocks_editing and not self._api_busy and self._pending_recognition is None
        worker_idle = idle and not self.runner.busy
        paused = self._running and self._recognition_paused and self.client.reply is None and not self.runner.blocks_editing
        browsing = idle or paused
        self.files.setEnabled(worker_idle)
        self.close_pdf_button.setEnabled(loaded and worker_idle)
        self.tabs.setEnabled(browsing)
        self.api_tab.setEnabled(idle or paused and self._problem_page is not None)
        self.labels_tab.setEnabled(loaded and idle)
        # Keep only the recognition prompt editable during a pause.
        for control in (self.toc_first, self.toc_last, self.body_pdf, self.body_book,
                        *self.current_page_buttons, self.mark_toc_button, self.angle, self.whole_page,
                        self.unmark, self.reset_page_labels, self.clear_context, self.only_pending,
                        self.append_existing, self.include_cover, self.include_toc, self.clear_bookmarks, self.undo_bookmarks):
            control.setEnabled(loaded and idle)
        self.add_roots.setEnabled(loaded and idle and (self.include_cover.isChecked() or self.include_toc.isChecked()))
        self.test_button.setEnabled(worker_idle)
        self.fetch_button.setEnabled(worker_idle)
        self.balance_button.setEnabled(not self._api_busy and self.balance_client.reply is None)
        self.tree.set_editing_enabled(idle)
        self.tree.setEnabled(loaded and browsing)
        self.pages.setEnabled(loaded and browsing)
        selected = self.pages.selectedItems()
        single_page = loaded and len(selected) == 1
        self.page_toc_action.setVisible(single_page)
        self.page_toc_action.setEnabled(single_page and idle)
        with QtCore.QSignalBlocker(self.page_toc_action):
            self.page_toc_action.setChecked(bool(single_page and session
                and int(selected[0].text(0)) in self._marked))
        for action in self.page_mapping_actions:
            action.setVisible(single_page)
            action.setEnabled(single_page and idle)
        self.page_mapping_separator.setVisible(single_page)
        can_delete = loaded and idle and bool(selected)
        self.edit_label_action.setEnabled(can_delete)
        self.clear_label_action.setEnabled(can_delete)
        self.delete_pages_action.setEnabled(can_delete and worker_idle)
        self.delete_pages_button.setEnabled(can_delete and worker_idle)
        marked = bool(session and session.current_page in self._marked)
        self.yaml.setEnabled(idle and marked)
        self.supplement_button.setEnabled(browsing)
        self.page_reply.setVisible(self._problem_page is not None)
        self.go_to_task.setVisible(paused)
        can_retry = paused or idle and marked
        self.information_retry.setEnabled(can_retry and not (paused and self.runner.busy))
        self.information_retry.setText("Retry && continue" if self._problem_page is not None else
                                       "Resume" if paused else "Retry page")
        if self._warning is not None:
            self._warning_retry.setEnabled(self.information_retry.isEnabled())
        self.clear_toc_button.setEnabled(idle and bool(session and session.toc))
        self.run_button.setEnabled(idle and loaded)
        self.retry_all_button.setEnabled(idle and bool(self._marked))
        self.retry_button.setEnabled(idle and marked)
        self.export_button.setEnabled(loaded and worker_idle)
        self.toolbar.set_navigation_enabled(loaded and browsing, session.current_page if session else 1,
                                            session.page_count if session else 0)
        self.task_buttons.set_external_state(
            self._api_busy or self.balance_client.reply is not None or self._pending_recognition is not None,
            pausable=self._running and not (self._recognition_paused and self.runner.busy),
            pause_requested=self._queue_pause_requested)
        if not marked:
            with QtCore.QSignalBlocker(self.draw_crop):
                self.draw_crop.setChecked(False)
        self.draw_crop.setEnabled(marked and idle)
        self.viewer.set_crop_editing(marked and worker_idle and self.draw_crop.isChecked())
        active = self._api_busy or self.runner.blocks_editing or self._pending_recognition is not None
        self.progress_bar.setVisible(active)
        self.task_buttons.set_queue_progress(self._queue_done, self._queue_total if self._running else 0,
                                             paused=self._recognition_paused)
        if self._running:
            self.progress_bar.setRange(0, self._queue_total)
            self.progress_bar.setValue(self._queue_done)
            self.progress_bar.setFormat("%v / %m pages")
            self.progress_bar.setToolTip("Pages successfully completed in this run. Retries do not advance progress twice.")
        elif active:
            self.progress_bar.setRange(0, 0)
            self.progress_bar.setToolTip("Waiting for the current operation; progress is not available yet.")
        self.runner.set_external_busy(self._api_busy and not self._recognition_paused)

    def _mark_dirty(self) -> None:
        self.dirty = True
        if self.session:
            self.setWindowTitle(f"* PDF Bookmark Editor - {self.session.source.name}")

    def _error(self, message: str) -> None:
        self.status.setText(message)
        if not self._recognition_paused:
            self.information_status.setText("Action needs attention")
            self.information.setPlainText(message)
        QtWidgets.QMessageBox.critical(self, "PDF Bookmark Editor", message)
        self._show_information()

    def _open_dialog(self) -> None:
        if path := choose_pdf_input(self):
            self.open_path(path)

    def _show_recognition_warning(self, page: int, status: str, error: str) -> None:
        """Share the blocked page's reply with Information while allowing PDF navigation."""
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Recognition paused")
        dialog.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.finished.connect(self._warning_closed)
        layout = QtWidgets.QVBoxLayout(dialog)
        heading = QtWidgets.QLabel(f"PDF page {page} · {status}. You can browse the PDF while paused.")
        heading.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        heading.setWordWrap(True)
        layout.addWidget(heading)
        details = QtWidgets.QPlainTextEdit()
        details.setReadOnly(True)
        details.setPlainText(error or "Review the page details.")
        layout.addWidget(details, 2)
        layout.addWidget(QtWidgets.QLabel(f"Reply to the model for PDF page {page}"))
        reply = QtWidgets.QPlainTextEdit()
        reply.setDocument(self.page_reply.document())
        reply.setPlaceholderText(self.page_reply.placeholderText())
        layout.addWidget(reply, 1)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        copy = buttons.addButton("Copy error", QtWidgets.QDialogButtonBox.ButtonRole.ActionRole)
        ButtonIcon.COPY.apply_to(copy)
        copy.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(details.toPlainText()))
        self._warning_retry = buttons.addButton(
            self.information_retry.text(), QtWidgets.QDialogButtonBox.ButtonRole.ActionRole)
        ButtonIcon.RETRY.apply_to(self._warning_retry)
        self._warning_retry.clicked.connect(self.information_retry.click)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(720, 420)
        reply.setFocus()
        self._warning = dialog
        dialog.show()

    def _warning_closed(self) -> None:
        self._warning = None
        if self._recognition_paused:
            self._show_information()

    def _close_pdf(self) -> None:
        if self.session is None or self._api_busy or self.runner.busy or not self._discard(self._close_pdf):
            return
        requirements = self.requirements.toPlainText()
        self._capture_api_source()
        self.draft_timer.stop()
        self._balance_identity = None
        self.balance_client.cancel("PDF closed.")
        self.runner.shutdown()
        self.preview_cache.clear()
        self.preview_buffer.close()
        self.preview_buffer = PreviewBuffer()
        self.session = None
        self._marked.clear()
        self.password = ""
        self.dirty = False
        self._source = None
        self._shown = None
        self._after_export = None
        self._purpose = ""
        self._queue.clear()
        self._active = None
        self._pending_turn = None
        self._undo.clear()
        self._pending_recognition = None
        old = self.takeCentralWidget()
        if old:
            old.deleteLater()
        self._build(preserve_size=True)
        self.requirements.setPlainText(requirements)
        self.setWindowTitle("PDF Bookmark Editor")
        self._enabled()

    def _requirements_for_pdf(self, path: Path) -> str:
        """Offer the retained whole-book prompt only after the new PDF has opened."""
        previous = self.session
        text = self.requirements.toPlainText()
        if not text.strip():
            return ""
        if previous and previous.source == path:
            return text
        dialog = QtWidgets.QMessageBox(self)
        dialog.setWindowTitle("Recognition prompt")
        dialog.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        dialog.setText(f"Keep the previous recognition prompt for {path.name}?")
        dialog.setDetailedText(text)
        keep = dialog.addButton("Keep", QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        dialog.addButton(QtWidgets.QMessageBox.StandardButton.Discard)
        dialog.setDefaultButton(keep)
        dialog.exec()
        result = text if dialog.clickedButton() is keep else ""
        dialog.deleteLater()
        return result

    def _discard(self, after_export: Callable[[], object]) -> bool:
        if self.draft_timer.isActive():
            self._apply_yaml()
        if not self.dirty:
            return True
        answer = QtWidgets.QMessageBox.question(self, "Unexported changes",
            "Export the edited PDF before continuing? Recognition drafts are kept only in this session.",
            QtWidgets.QMessageBox.StandardButton.Save | QtWidgets.QMessageBox.StandardButton.Discard | QtWidgets.QMessageBox.StandardButton.Cancel)
        if answer == QtWidgets.QMessageBox.StandardButton.Save:
            if self._export():
                self._after_export = after_export
            return False
        return answer == QtWidgets.QMessageBox.StandardButton.Discard

    def _reload_source(self, path: Path) -> None:
        self.dirty = False
        self.open_path(path)

    def open_path(self, path: Path) -> None:
        """Resolve pending edits before opening another PDF."""
        if self._api_busy or self.runner.busy:
            return
        if path.suffix.lower() != ".pdf" or not path.is_file():
            self._error("Choose an existing PDF file.")
            return
        if not self._discard(lambda: self.open_path(path)):
            return
        self._source = path
        self._purpose = "inspect"
        self.runner.start({"operation": "inspect", "path": str(path), "password": ""})

    def _api_edited(self) -> None:
        if self.session:
            self._sync_api()
            self._mark_dirty()

    def _sync_api(self) -> None:
        if self.session:
            self.session.api = self._read_api()

    def _options_changed(self, *_args: object) -> None:
        if self.session and not self._loading:
            self.session.keep_existing = self.append_existing.isChecked()
            self.session.pending_only = self.only_pending.isChecked()
            self.session.clear_context = self.clear_context.isChecked()
            self._mark_dirty()

    def _refresh_tree(self) -> None:
        if self.session:
            self.tree.load([OutlineRow(item.id, item.title, item.page, item.level) for item in self.session.bookmarks])

    def _refresh_pages(self) -> None:
        if self.session is None:
            return
        with QtCore.QSignalBlocker(self.pages):
            selected = {int(item.text(0)) for item in self.pages.selectedItems()}
            self.pages.clear()
            items = [QtWidgets.QTreeWidgetItem([str(page), label, ""])
                     for page, label in enumerate(self.session.labels, 1)]
            self.pages.addTopLevelItems(items)
            for page in selected:
                if 1 <= page <= len(items):
                    items[page - 1].setSelected(True)
            self._refresh_toc_rows()
            self.pages.select_page(self.session.current_page - 1, preserve_selection=True)
        self._enabled()

    def _refresh_toc_rows(self) -> None:
        if self.session is not None:
            for page in self._marked:
                self._refresh_task_row(page)

    def _refresh_task_row(self, page: int) -> None:
        """Update or clear one page's TOC status and coloring."""
        item = self.pages.topLevelItem(page - 1)
        if self.session is None or item is None:
            return
        task = self._marked.get(page)
        status = task.status if task else None
        item.setText(2, status.value if status else "")
        item.setToolTip(2, task.error if task else "")
        font = item.font(2)
        font.setBold(status in (Status.DONE, Status.MODIFIED, Status.ERROR, Status.NEEDS_INFO))
        item.setFont(2, font)
        item.setForeground(0, QtGui.QBrush(theme_text_color("red", self.pages)) if task else QtGui.QBrush())
        color = STATUS_COLORS.get(status) if status else None
        item.setForeground(2, QtGui.QBrush(theme_text_color(color, self.pages)) if color else QtGui.QBrush())

    def _refresh_page_labels(self, indexes: Sequence[int]) -> None:
        """Apply changed zero-based label indexes to their existing page rows."""
        assert self.session is not None
        for index in indexes:
            item = self.pages.topLevelItem(index)
            label = self.session.labels[index]
            if item is not None and item.text(1) != label:
                item.setText(1, label)

    def _load_page(self) -> None:
        if self.session is None:
            return
        index = self.session.current_page - 1
        self.pages.select_page(index, preserve_selection=self.pages.displayed_page == index)
        self._loading = True
        task = self._marked.get(self.session.current_page)
        self.toolbar.page_number.setValue(self.session.current_page)
        self.angle.setValue(task.angle if task else 0)
        self.yaml.setPlainText(task.draft if task else "")
        self.trace.setPlainText("\n\n".join(reversed(task.history)) if task else "")
        self.yaml_label.setText(f"YAML draft — PDF page {self.session.current_page}" if task else "This page is not marked as TOC")
        self.yaml_status.setText(task.error if task and task.error else
            "Tree edits are final. Applying YAML replaces this page's tree entries.")
        self.yaml_status.setToolTip(task.error if task else "")
        set_text_style(self.yaml_status, "red" if task and task.error else None)
        # Keep diagnostics pinned to the queued page while browsing a paused PDF.
        if not self._recognition_paused:
            self._load_information()
        self._loading = False
        self._enabled()

    def _delete_pages(self) -> None:
        """Confirm deletion policies, then commit one irreversible session edit."""
        session = self.session
        if session is None or self.runner.busy or self._api_busy:
            return
        pages = sorted({int(item.text(0)) for item in self.pages.selectedItems()})
        if not pages:
            return
        if len(pages) == session.page_count:
            self._error("Retain at least one page in the PDF.")
            return
        buttons = QtWidgets.QMessageBox.StandardButton
        ranges = Input.format_integer_ranges(Input.merge_integer_ranges(pages))
        answer = QtWidgets.QMessageBox.question(self, "Delete pages",
            f"Delete pages {ranges}? This cannot be undone; bookmark undo history will be cleared.\n"
            "The source file is unchanged. Export writes the remaining pages.\n\n"
            "Shift subsequent bookmark targets forward to follow their original pages?\n"
            "No keeps their numeric targets; targets outside the remaining PDF must be fixed before export.",
            buttons.Yes | buttons.No | buttons.Cancel, buttons.Cancel)
        if answer not in (buttons.Yes, buttons.No):
            return
        shift = answer == buttons.Yes
        delete_bookmarks = True
        affected = sum(item.page in pages for item in session.bookmarks)
        if affected:
            dialog = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Warning, "Bookmarks on deleted pages",
                f"{affected} bookmark(s) target a deleted page.\n"
                "Delete these bookmarks, or move them to the preceding retained page?\n"
                "If none precedes it, use the first retained page. Retained children are promoted.",
                buttons.Cancel, self)
            delete = dialog.addButton("Delete bookmarks", QtWidgets.QMessageBox.ButtonRole.DestructiveRole)
            ButtonIcon.DELETE.apply_to(delete)
            move = dialog.addButton("Move to preceding page", QtWidgets.QMessageBox.ButtonRole.ActionRole)
            dialog.exec()
            if dialog.clickedButton() not in (delete, move):
                return
            delete_bookmarks = dialog.clickedButton() is delete
        self.draft_timer.stop()
        self._store_draft()
        marked_sources = {session.source_pages[page - 1] for page in self._marked}
        session.delete_pages(pages, shift=shift, delete_bookmarks=delete_bookmarks)
        self._marked = {page: task for page, task in session.toc.items()
                        if session.source_pages[page - 1] in marked_sources}
        self._undo.clear()
        self._queue.clear()
        self._active = None
        self._pending_turn = None
        self._last_image_count = 0
        self.usage.setText("Context: no request yet")
        self.preview_cache.clear()
        self._shown = None
        self.viewer.clear()
        self._loading = True
        for spin in (self.toc_first, self.toc_last, self.body_pdf):
            spin.setRange(1, session.page_count)
        self.toolbar.set_page_count(session.page_count)
        self.body_pdf.setValue(session.body_pdf)
        self.body_book.setValue(session.body_book)
        self._sync_toc_bounds(session.current_page)
        self.label_range.clear()
        self._loading = False
        self.pages.clearSelection()
        self._refresh_pages()
        page_item = self.pages.topLevelItem(session.current_page - 1)
        if page_item is not None:
            page_item.setSelected(True)
        self._refresh_tree()
        self._load_page()
        self._mark_dirty()
        self._render("preview")
        if session.mapping_required:
            QtWidgets.QMessageBox.information(self, "Body mapping",
                "The body anchor was deleted and no positive printed body page remains.\n"
                "Choose a new body page and printed start before scanning or applying YAML.")

    def _supplement(self) -> None:
        self.tabs.setCurrentWidget(self.recognition_scroll)
        self.recognition_scroll.ensureWidgetVisible(self.requirements)
        self.requirements.setFocus()
        self.requirements.moveCursor(QtGui.QTextCursor.MoveOperation.End)

    def _show_information(self) -> None:
        """Keep the global instructions visible alongside the paused page's reply."""
        self.result_tabs.setCurrentWidget(self.information_tab)
        if self._recognition_paused:
            self._supplement()
            if self._problem_page is not None:
                self.page_reply.setFocus()
        else:
            self.information.setFocus()

    def _go_to_task(self) -> None:
        if self._recognition_paused and self._queue:
            self.go_page(self._queue[0])

    def _result_tab_changed(self, _index: int) -> None:
        """Give Information the space used by YAML-only controls and duplicate errors."""
        show_yaml_controls = self.result_tabs.currentWidget() is not self.information_tab
        for widget in (self.yaml_label, self.yaml_status, self.yaml_actions):
            widget.setVisible(show_yaml_controls)

    def _load_information(self) -> None:
        """Display this page's parsed questions or local/transport error, without raw YAML."""
        session = self.session
        task = self._marked.get(self._queue[0] if self._recognition_paused else session.current_page) if session else None
        if task is None:
            self.information_status.setText("This page is not marked as TOC.")
            self.information.clear()
        else:
            if self._recognition_paused:
                self.go_to_task.setText(f"Go to page {task.page}")
            status = "Next in queue" if self._recognition_paused and not self._problem_page else task.status.value
            self.information_status.setText(f"PDF page {task.page} · {status}")
            details = "\n\n".join(f"Location: {issue.location}\nProblem: {issue.error_message}\nNeeded: {issue.needs}"
                                    for issue in task.issues)
            self.information.setPlainText(details or task.error or "No outstanding questions or errors.")

    def _retry_information(self) -> None:
        if self._recognition_paused:
            self._toggle_queue_pause()
        else:
            self._request_recognition(self._retry)

    def _requirements_changed(self) -> None:
        if self.session is not None:
            self.session.requirements = self.requirements.toPlainText()

    def _use_current_page(self, target: QtWidgets.QSpinBox) -> None:
        """Fill a physical-page field; remap body targets immediately when requested."""
        if self.session is None or self.runner.blocks_editing or self._api_busy:
            return
        target.setValue(self.session.current_page)
        if target is self.body_pdf:
            self._mapping_changed()

    def _set_selected_page(self, target: QtWidgets.QSpinBox) -> None:
        """Set a TOC bound or atomically commit a physical/printed body anchor."""
        if self.session is None or self.runner.blocks_editing or self._api_busy or self._pending_recognition is not None:
            return
        selected = self.pages.selectedItems()
        if len(selected) != 1:
            return
        page = int(selected[0].text(0))
        if target is self.body_pdf:
            printed, accepted = QtWidgets.QInputDialog.getInt(
                self, "First body PDF page", f"Physical PDF page {page}\nPrinted (logical) page number:",
                self.body_book.value(), self.body_book.minimum(), self.body_book.maximum())
            if not accepted:
                return
            with QtCore.QSignalBlocker(self.body_pdf), QtCore.QSignalBlocker(self.body_book):
                self.body_pdf.setValue(page)
                self.body_book.setValue(printed)
            self._mapping_changed()
            self.status.setText(f"Body: PDF page {page} = printed page {printed}")
        else:
            target.setValue(page)
            self.status.setText("TOC range updated. Run TOC to recognize it or Mark TOC to preview it.")

    def _sync_toc_bounds(self, fallback: int) -> None:
        """Keep the fields consistent with individual page toggles and PDF page deletions."""
        self.toc_first.setValue(min(self._marked, default=fallback))
        self.toc_last.setValue(max(self._marked, default=fallback))

    def _toc_selection(self) -> dict[int, TocPage] | None:
        """Resolve the fields without committing changes until preview or a validated run."""
        assert self.session is not None
        first, last = self.toc_first.value(), self.toc_last.value()
        if last < first:
            self._error("The last TOC page must not precede the first.")
            return None
        # Unchanged bounds preserve gaps made by explicit per-page exclusions.
        if self._marked and first == min(self._marked) and last == max(self._marked):
            return self._marked
        tasks = self.session.toc
        return {page: tasks.get(page) or TocPage(page) for page in range(first, last + 1)}

    def _show_toc_selection(self, tasks: dict[int, TocPage]) -> None:
        """Update only changed preview rows. Keep past results available when revisiting a range."""
        assert self.session is not None
        if tasks is self._marked:
            return
        previous = self._marked
        self._marked = tasks
        for page in previous.keys() ^ tasks.keys():
            if page in tasks:
                self.session.toc[page] = tasks[page]
            elif previous[page] == TocPage(page):
                # An untouched preview needs no storage once it leaves the selection.
                del self.session.toc[page]
            self._refresh_task_row(page)

    def _mark_toc(self) -> None:
        if self.session is None or self.runner.blocks_editing or self._api_busy or self._pending_recognition is not None:
            return
        tasks = self._toc_selection()
        if tasks is None:
            return
        if self.draft_timer.isActive():
            self._apply_yaml()
        self._show_toc_selection(tasks)
        self._preview_page(self.toc_first.value())

    def _clear_toc(self) -> None:
        """Clear all recognition tasks while retaining the current page and bookmarks."""
        if (self.session is None or not self.session.toc or self.runner.blocks_editing
                or self._api_busy or self._pending_recognition is not None):
            return
        self._remove_toc_tasks(set(self.session.toc))
        self._load_page()
        self._render("preview")

    def _remove_toc_tasks(self, removed: set[int]) -> None:
        """Only explicit Unmark and Clear TOC discard tasks and detach their bookmarks."""
        assert self.session is not None
        self.draft_timer.stop()
        self._active = None
        self._pending_turn = None
        for page in removed:
            del self.session.toc[page]
            if self._marked.pop(page, None) is not None:
                self._refresh_task_row(page)
        self.session.conversation = [turn for turn in self.session.conversation if turn.page not in removed]
        self._last_image_count = 0
        self.usage.setText("Context: updated; applies to next request")
        for item in self.session.bookmarks:
            if item.source_page in removed:
                item.source_page = None
                item.logical_page = None
        self._undo.clear()
        self._mark_dirty()

    def _toggle_selected_toc(self, checked: bool) -> None:
        """Toggle only the single selected page; preserve all other TOC tasks."""
        if self.session is None or self.runner.blocks_editing or self._api_busy or self._pending_recognition is not None:
            self._enabled()
            return
        selected = self.pages.selectedItems()
        if len(selected) != 1:
            return
        self._set_toc_page(int(selected[0].text(0)), checked)

    def _set_toc_page(self, page: int, marked: bool) -> None:
        """Apply one page's TOC membership and refresh its possibly rotated preview."""
        assert self.session is not None
        if marked == (page in self._marked):
            return
        if self.draft_timer.isActive() and page != self.session.current_page:
            self._apply_yaml()
        if marked:
            self._marked[page] = self.session.toc.setdefault(page, TocPage(page))
            self._refresh_task_row(page)
        else:
            self._remove_toc_tasks({page})
        self._sync_toc_bounds(page)
        if page == self.session.current_page:
            self._load_page()
            self._render("preview")
        else:
            self._enabled()

    def _mapping_changed(self) -> None:
        if self._loading or self.session is None:
            return
        self.session.remap(self.body_pdf.value(), self.body_book.value())
        self._refresh_tree()
        self._mark_dirty()

    def _unmark_toc(self) -> None:
        if self.session is None or self.runner.blocks_editing or self._api_busy or self._pending_recognition is not None:
            return
        self._set_toc_page(self.session.current_page, False)

    def _rotation_changed(self) -> None:
        if self._loading or self.session is None:
            return
        task = self._marked.get(self.session.current_page)
        if task and task.angle != self.angle.value():
            task.angle = self.angle.value()
            task.crop = (0, 0, 1, 1)
            self._mark_dirty()
            self._render("preview")

    def _crop_changed(self, crop: Rectangle) -> None:
        if self.session and self._shown == self._current_preview() and (task := self._marked.get(self.session.current_page)):
            task.crop = crop
            self._mark_dirty()

    def _whole_page(self) -> None:
        if self.session and (task := self._marked.get(self.session.current_page)):
            task.crop = (0, 0, 1, 1)
            self._mark_dirty()
            if self._shown == self._current_preview():
                self.viewer.set_crop(task.crop)

    def _step(self, delta: int) -> None:
        if self.session:
            self.go_page(self.session.current_page + delta)

    def _page_clicked(self, item: QtWidgets.QTreeWidgetItem, column: int) -> None:
        if not QtWidgets.QApplication.keyboardModifiers() & (QtCore.Qt.KeyboardModifier.ControlModifier | QtCore.Qt.KeyboardModifier.ShiftModifier):
            self.go_page(int(item.text(0)))

    def go_page(self, page: int) -> None:
        """Navigate to a physical page; a single serial render prevents task buildup."""
        paused = self._running and self._recognition_paused and self.client.reply is None
        if (self.session is None or self.runner.blocks_editing or self._api_busy and not paused
                or not 1 <= page <= self.session.page_count):
            return
        if page == self.session.current_page:
            return
        if self.draft_timer.isActive():
            self._apply_yaml()
        self._store_draft()
        self._preview_page(page)

    def _preview_page(self, page: int) -> None:
        """Load the newly selected task without writing the previous editor into it."""
        assert self.session is not None
        self.session.current_page = page
        self._load_page()
        self._render("preview")

    def _render(self, purpose: str) -> None:
        if self.session is None or self.runner.blocks_editing:
            return
        self._purpose = purpose
        page, angle = self._current_preview()
        cached = self.preview_cache.get(page)
        if cached is not None and cached[0] == angle:
            self._show_preview(page, angle, cached[1])
            return
        self.viewer.set_crop(None)
        self.viewer.set_crop_editing(False)
        self.status.setText(f"Loading preview for page {page}...")
        if self.runner.busy:
            return
        self._render_target = page, angle
        self.runner.start({"operation": "preview", "path": str(self.session.source), "password": self.password,
                           "page": page, "angle": angle,
                           "source_page": self.session.source_pages[page - 1],
                           "pixel_buffer": self.preview_buffer.name})

    def _current_preview(self) -> tuple[int, float]:
        assert self.session is not None
        page = self.session.current_page
        task = self._marked.get(page)
        return page, task.angle if task else 0

    def _show_preview(self, page: int, angle: float, pixmap: PageImage) -> None:
        assert self.session is not None
        self.viewer.set_pdf_page(pixmap, self.session.source, page, self.runner.entry, self.password,
                                 source_number=self.session.source_pages[page - 1],
                                 token=(str(self.session.source), page, angle))
        self._shown = page, angle
        task = self._marked.get(page)
        self.viewer.set_crop(task.crop if task else None)
        if self._purpose == "recognize" and self._running:
            self._send_image()
        else:
            self.status.setText(f"PDF page {page} / {self.session.page_count}" + (" — TOC recognition area in red" if task else ""))

    def _store_draft(self) -> None:
        if self.session and not self._loading and (task := self._marked.get(self.session.current_page)):
            task.draft = self.yaml.toPlainText()

    def _yaml_changed(self) -> None:
        if not self._loading and not self._running:
            self._store_draft()
            if self.session and (task := self._marked.get(self.session.current_page)):
                task.edited = True
            self._mark_dirty()
            self.draft_timer.start()

    def _apply_yaml(self) -> bool:
        self.draft_timer.stop()
        if self._loading or self.session is None or self.session.current_page not in self._marked or self._running:
            return False
        page = self.session.current_page
        task = self.session.toc[page]
        self._store_draft()
        try:
            self._accept_draft(page, task.draft)
            task.status = Status.MODIFIED
            self._refresh_task_row(page)
            set_text_style(self.yaml_status, None)
            self.yaml_status.setText("YAML applied. Comments retained; tree targets are physical PDF pages.")
            self._load_information()
            return True
        except ValueError as exc:
            task.error = str(exc)
            task.issues = list(exc.issues) if isinstance(exc, NeedsInformation) else []
            task.status = Status.NEEDS_INFO if isinstance(exc, NeedsInformation) else Status.ERROR
            task.draft_invalid = True
            self.yaml_status.setText(str(exc))
            self.yaml_status.setToolTip(str(exc))
            set_text_style(self.yaml_status, "red")
            self._refresh_task_row(page)
            self._load_information()
            return False

    def _accept_draft(self, page: int, text: str) -> None:
        assert self.session is not None
        before = [replace(item) for item in self.session.bookmarks]
        self.session.apply_draft(page, text)
        self._undo.append(before)
        self._undo = self._undo[-50:]
        if not self.append_existing.isChecked():
            self.session.bookmarks = [item for item in self.session.bookmarks if item.original_xref is None]
        self.session.close_level_gaps()
        if self._running and not self._queue:
            # Include the selected roots in the final page's undo step and single view refresh.
            self._insert_roots()
        self._refresh_tree()
        self._mark_dirty()

    def _tree_changed(self, rows: list[OutlineRow]) -> None:
        if self._loading or self.session is None:
            return
        existing = {item.id: item for item in self.session.bookmarks}
        self._remember_outline()
        if list(existing) != [value.id for value in rows]:
            for entry in existing.values():
                if entry.source_page:
                    self.session.toc[entry.source_page].edited = True
        entries: list[Bookmark] = []
        for row in rows:
            before = existing.get(row.id)
            if before is not None and (before.title, before.page, before.level) == (row.title, row.page, row.level):
                entries.append(before)
                continue
            item = replace(before) if before else Bookmark(row.title, row.page, row.level, id=row.id)
            if item.page != row.page:
                item.logical_page = None
            item.title, item.page, item.level = row.title, row.page, row.level
            if item.source_page:
                self.session.toc[item.source_page].edited = True
            entries.append(item)
        self.session.bookmarks = entries
        self._mark_dirty()

    def _insert_roots(self, *, manual: bool = False) -> bool:
        """Insert missing selected roots. Keep existing targets and entire subtrees intact."""
        session = self.session
        if session is None or not (self.include_cover.isChecked() or self.include_toc.isChecked()):
            return False
        cover = toc = None
        for index, item in enumerate(session.bookmarks):
            if item.level != 1:
                continue
            name = item.title.strip().casefold()
            if name == "cover":
                cover = index
            elif name == "table of contents":
                toc = index
            if cover is not None and toc is not None:
                return False
        roots: list[Bookmark] = []
        if self.include_cover.isChecked() and cover is None:
            roots.append(Bookmark("Cover", 1))
        if self.include_toc.isChecked() and toc is None:
            first = self.toc_first.value() if manual else min(self._marked)
            roots.append(Bookmark("Table of Contents", first))
        if not roots:
            return False
        insertion = 0
        if cover is not None:
            insertion = cover + 1
            while insertion < len(session.bookmarks) and session.bookmarks[insertion].level > 1:
                insertion += 1
        if manual:
            self._remember_outline()
        session.bookmarks[insertion:insertion] = roots
        return True

    def _add_roots(self) -> None:
        if self._insert_roots(manual=True):
            self._refresh_tree()
            self._mark_dirty()

    def _remember_outline(self) -> None:
        if self.session:
            self._undo.append([replace(item) for item in self.session.bookmarks])
            self._undo = self._undo[-50:]

    def _clear_bookmarks(self) -> None:
        if self.session:
            self.draft_timer.stop()
            self._remember_outline()
            self.session.bookmarks.clear()
            for task in self.session.toc.values():
                task.draft_invalid = False
            self._refresh_tree()
            self._mark_dirty()
            self.status.setText("Bookmarks cleared. YAML drafts retained; Undo restores the outline.")

    def _undo_bookmarks(self) -> None:
        if self.session and self._undo:
            self.draft_timer.stop()
            self.session.bookmarks = self._undo.pop()
            if not self.session.mapping_required:
                self.session.remap(self.session.body_pdf, self.session.body_book)
            self._refresh_tree()
            self._mark_dirty()

    def _page_labels(self, *, clear: bool = False) -> None:
        """Edit labels for the Pages selection, independent of the tab's range."""
        session = self.session
        if session is None or self.runner.blocks_editing or self._api_busy or self._pending_recognition is not None:
            return
        pages = sorted(int(item.text(0)) for item in self.pages.selectedItems())
        if not pages:
            return
        indexes = [page - 1 for page in pages]
        if clear:
            Pdf.clear_page_labels(session.labels, indexes)
        elif len(pages) == 1:
            index = indexes[0]
            label, accepted = QtWidgets.QInputDialog.getText(
                self, "Edit page label", f"Label for page {pages[0]}:", text=session.labels[index])
            if not accepted or label == session.labels[index]:
                return
            session.labels[index] = label
        else:
            self.label_range.setText(Input.format_integer_ranges(Input.merge_integer_ranges(pages)))
            self.tabs.setCurrentWidget(self.labels_tab)
            self.label_range.setFocus()
            QtWidgets.QToolTip.showText(
                self.label_range.mapToGlobal(self.label_range.rect().bottomLeft()),
                "Edit labels for the selected pages in Page labels, then click Apply numbered labels.",
                self.label_range)
            return
        self._refresh_page_labels(indexes)
        self._mark_dirty()

    def _selected_label_pages(self) -> tuple[int, ...]:
        assert self.session is not None
        if self.label_range.text().strip():
            return Input.parse_index_ranges(self.label_range.text(), item_count=self.session.page_count)
        selected = tuple(sorted(int(item.text(0)) - 1 for item in self.pages.selectedItems()))
        return selected or (self.session.current_page - 1,)

    def _label_numbered(self) -> None:
        if self.session:
            try:
                indexes = self._selected_label_pages()
                Pdf.number_page_labels(self.session.labels, indexes, self.label_first.value(), self.label_prefix.text())
                self._refresh_page_labels(indexes)
                self._mark_dirty()
            except ValueError as exc:
                self._error(str(exc))

    def _label_clear(self, all_pages: bool = False) -> None:
        if self.session:
            try:
                indexes = range(self.session.page_count) if all_pages else self._selected_label_pages()
                Pdf.clear_page_labels(self.session.labels, indexes)
                self._refresh_page_labels(indexes)
                self._mark_dirty()
            except ValueError as exc:
                self._error(str(exc))

    def _reset_page_labels(self, session: BookSession) -> None:
        """Apply the current TOC and body mapping to the navigation labels."""
        labels = session.labels.copy()
        Pdf.generate_page_labels(labels, session.body_pdf, session.body_book, list(self._marked))
        # Printed numbers retain gaps where source pages were deleted.
        if session.source_pages[-1] - session.source_pages[session.body_pdf - 1] != session.page_count - session.body_pdf:
            for index in range(session.body_pdf - 1, session.page_count):
                if index + 1 not in self._marked:
                    labels[index] = str(session.printed_page(index + 1))
        changed = [index for index, (old, new) in enumerate(zip(session.labels, labels)) if old != new]
        session.labels[:] = labels
        self._refresh_page_labels(changed)

    def _image(self) -> QtGui.QImage:
        if self.session is None or self.session.current_page not in self._marked:
            raise ValueError("Mark this page as TOC first.")
        task = self.session.toc[self.session.current_page]
        if self._shown != (task.page, task.angle):
            raise ValueError("Wait for this page's preview before using its image.")
        image = self.viewer._original.toImage()
        x0, y0, x1, y1 = task.crop
        rect = QtCore.QRectF(x0 * image.width(), y0 * image.height(),
                             (x1 - x0) * image.width(), (y1 - y0) * image.height()).toAlignedRect()
        return image.copy(rect.intersected(image.rect()))

    def _copy_image(self) -> None:
        try:
            copy_image_to_clipboard(self._image())
        except ValueError as exc:
            self._error(str(exc))

    def _request_recognition(self, action: Callable[[], None]) -> None:
        """Accept one click before editor focus-out can start a preview render."""
        if self.session is None or self._api_busy or self.runner.blocks_editing or self._pending_recognition is not None:
            return
        self._pending_recognition = action
        focused = self.focusWidget()
        if focused is not None:
            focused.clearFocus()
        self._enabled()
        if self.runner.busy:
            self.status.setText("Waiting for preview...")
        self._continue_recognition()

    def _continue_recognition(self) -> None:
        """Consume the accepted action once, after any focus-out render finishes."""
        if self.runner.busy or self._pending_recognition is None:
            return
        action, self._pending_recognition = self._pending_recognition, None
        try:
            if self.session is not None and not self._api_busy and not self._closing and not self._close_when_idle:
                action()
        finally:
            self._enabled()

    def _run_all(self) -> None:
        if self.session and (tasks := self._toc_selection()) is not None:
            self._start_queue(tasks)

    def _retry(self) -> None:
        if self.session and (task := self._marked.get(self.session.current_page)):
            self._start_queue({task.page: task}, retry=True)

    def _retry_all(self) -> None:
        if self._marked:
            self._start_queue(self._marked, retry=True)

    def _start_queue(self, tasks: dict[int, TocPage], *, retry: bool = False) -> None:
        if self.session is None or self._api_busy or self.runner.busy:
            return
        if self.session.mapping_required:
            self._error("Choose a new body page and printed start before recognition.")
            return
        if self.draft_timer.isActive():
            self._apply_yaml()
        pending_only = not retry and self.only_pending.isChecked()
        pages = sorted(page for page, task in tasks.items()
                       if not pending_only or task.status not in (Status.DONE, Status.MODIFIED))
        if not pages:
            # Even a completed range becomes the target of Retry all.
            if tasks is not self._marked:
                current = self.session.current_page
                previous = self._marked.get(current)
                self._show_toc_selection(tasks)
                if previous is not tasks.get(current):
                    self._preview_page(current)
            self.status.setText("No pending TOC pages in this range. Disable pending-only mode to recognize them again.")
            return
        if any(tasks[page].edited or tasks[page].status == Status.MODIFIED for page in pages):
            choice = QtWidgets.QMessageBox.question(self, "Replace edited results", "Recognition will replace edited entries on the selected TOC pages. Continue?")
            if choice != QtWidgets.QMessageBox.StandardButton.Yes:
                return
        self._sync_api()
        try:
            Llm.validate_settings(self.session.api)
        except ValueError as exc:
            self._error(str(exc))
            return
        if not retry:
            self._show_toc_selection(tasks)
        if self.clear_context.isChecked():
            self.session.conversation.clear()
            self.session.context_start = pages[0]
        self._retry_run = retry
        self._pending_turn = None
        self._queue = deque(pages)
        self._queue_total = len(self._queue)
        self._queue_done = 0
        self._queue_pause_requested = self._recognition_paused = False
        self._problem_page = None
        self._running = True
        self._enabled()
        self._next_task()

    def _toggle_queue_pause(self) -> None:
        """Pause between requests; never discard a response already in flight."""
        if not self._running:
            return
        if self._recognition_paused:
            self._resume_queue()
            return
        self._queue_pause_requested = not self._queue_pause_requested
        if self._queue_pause_requested:
            self.status.setText("Pausing after this page...")
        else:
            self.status.setText("Continuing...")
        self._enabled()

    def _pause_queue(self) -> None:
        """Keep the pending request visible while the user edits the prompt."""
        self._queue_pause_requested = self._recognition_paused = True
        self.status.setText(f"Paused · page {self._problem_page} needs attention" if self._problem_page else "Paused")
        self._load_information()
        self._enabled()
        self._show_information()

    def _resume_queue(self) -> None:
        """Apply edits once, then retry a failed page or continue a manual pause."""
        if self.session is None or self.runner.busy or self.client.reply is not None:
            return
        self._sync_api()
        try:
            Llm.validate_settings(self.session.api)
        except ValueError as exc:
            self._error(str(exc))
            return
        self._problem_page = None
        self._queue_pause_requested = self._recognition_paused = False
        if self._warning is not None:
            self._warning.close()
        self._next_task()

    def _end_queue(self) -> None:
        """Discard any unsent page reply and keep the book-wide instructions."""
        self._running = self._queue_pause_requested = self._recognition_paused = False
        self._problem_page = None
        self._queue.clear()
        if self._warning is not None:
            self._warning.close()
        self.page_reply.clear()

    def _next_task(self) -> None:
        if not self._running or self.session is None:
            return
        if not self._queue:
            self._end_queue()
            self._active = None
            if self.reset_page_labels.isChecked():
                self._reset_page_labels(self.session)
            self._enabled()
            summary = f"TOC pages recognized: {self._queue_done} of {self._queue_total}."
            self.status.setText(summary)
            show_pdf_completion(self, "Bookmark recognition complete",
                                f"{summary}\n\nReview the bookmarks before choosing Save PDF…")
            if self.refresh_balance_after_toc.isChecked():
                self._refresh_balance()
            return
        if self._queue_pause_requested:
            self._pause_queue()
            return
        self._active = self._queue.popleft()
        self._pending_turn = None
        self._last_image_count = 0
        self.session.current_page = self._active
        task = self.session.toc[self._active]
        task.status = Status.RUNNING
        task.request_trace = (f"PDF page {task.page} — {datetime.datetime.now().astimezone().isoformat(timespec='seconds')}\n"
                              + json.dumps({"api": asdict(self.session.api), "crop": task.crop, "rotation": task.angle,
                                            "body_pdf": self.session.body_pdf, "body_book": self.session.body_book},
                                           ensure_ascii=False, indent=2))
        self._load_page()
        self._refresh_task_row(task.page)
        self.status.setText(f"Preparing page {self._active}...")
        self._render("recognize")

    def _send_image(self) -> None:
        if not self._running or self.session is None or self._active is None:
            return
        try:
            buffer = QtCore.QBuffer()
            buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
            # QImageWriter's QByteArray format agrees with both Qt's runtime and stubs.
            writer = QtGui.QImageWriter(buffer, b"JPEG")
            writer.setQuality(92)
            if not writer.write(self._image()):
                raise ValueError("Cannot encode the recognition crop.")
            image = bytes(buffer.data().data())
            body, turn = build_request(self.session, self._active, image, retry=self._retry_run,
                                       page_reply=self.page_reply.toPlainText())
            # Trace text/context exactly as sent, without image bytes or credentials.
            messages = cast(list[dict[str, object]], body["messages"])
            content = cast(list[dict[str, object]], messages[-1]["content"])
            self._last_image_count = Llm.image_count(messages)
            # On the first request the active user message already contains the book instructions.
            book = (f"\nBook-wide instructions:\n{self.session.requirements}"
                    if len(messages) > 2 and self.session.requirements else "")
            self.session.toc[self._active].request_trace += (f"\nConversation turns: {len(self.session.conversation)}"
                f"\nImages sent (including current): {self._last_image_count}\nImage limit: {self.session.api.max_context_images}"
                f"\nSystem prompt:\n{SYSTEM_PROMPT}{book}\nPage request:\n{content[0]['text']}")
            self.client.send(self.session.api, self.api_key.text(), body)
            self.page_reply.clear()
            self._pending_turn = turn
            self.status.setText(f"Reading page {self._active}...")
        except (ValueError, RuntimeError) as exc:
            self._recognized("", 0, str(exc))

    def _recognized(self, text: str, tokens: int, error: str) -> None:
        if self.session is None or self._active is None:
            return
        task = self.session.toc[self._active]
        task.issues.clear()
        if text:
            task.raw_response = text
            task.draft = text
        self.session.last_prompt_tokens = tokens
        self.usage.setText(f"Last request: {tokens} input tokens (API reported); {self._last_image_count} image(s) sent.")
        if not self._running:
            task.status = Status.INTERRUPTED
            task.error = error or "Recognition stopped."
        elif error:
            task.status, task.error = Status.ERROR, error
        else:
            try:
                self._accept_draft(task.page, text)
                task.status = Status.DONE
            except ValueError as exc:
                task.status = Status.NEEDS_INFO if isinstance(exc, NeedsInformation) else Status.ERROR
                task.error = str(exc)
                task.issues = list(exc.issues) if isinstance(exc, NeedsInformation) else []
        if task.status != Status.DONE:
            task.draft_invalid = True
        if self._pending_turn is not None:
            self._pending_turn.response, self._pending_turn.error = text, task.error
            self.session.conversation.append(self._pending_turn)
            self._pending_turn = None
        record = (f"PDF page {task.page} | Result: {task.status.value}\nError: {task.error or '(none)'}"
                  f"\nInput tokens: {tokens}\nOriginal response:\n{text or '(no response)'}"
                  f"\n\nRequest details:\n{task.request_trace}")
        key = self.api_key.text()
        if key:
            record = record.replace(key, "[redacted]")
        if len(record) > MAX_DRAFT:
            record = record[:MAX_DRAFT] + "\n[History record truncated; latest response remains in the YAML draft.]"
        task.history.append(record)
        while len(task.history) > 1 and (len(task.history) > 10 or sum(len(record) for record in task.history) > 2 * MAX_DRAFT):
            task.history.pop(0)
        task.request_trace = ""
        blocked = self._running and task.status in (Status.ERROR, Status.NEEDS_INFO)
        if blocked:
            self._queue.appendleft(task.page)
            self._problem_page = task.page
        elif self._running:
            self._queue_done += 1
        self._mark_dirty()
        self._load_page()
        self._refresh_task_row(task.page)
        if blocked:
            self._pause_queue()
            self._show_recognition_warning(task.page, task.status.value, task.error)
        elif self._running:
            QtCore.QTimer.singleShot(0, self._next_task)
        elif self._close_when_idle:
            QtCore.QTimer.singleShot(0, self.close)

    def _stop(self) -> None:
        self._pending_recognition = None
        if self.balance_client.reply is not None:
            self.balance_client.cancel("Balance lookup stopped.")
            if not self._api_busy:
                return
        if self._fetching:
            self.client.cancel("Model lookup stopped.")
            return
        if self._testing:
            self.client.cancel("API test stopped.")
            return
        self._end_queue()
        if self.session and self._active is not None and self.session.toc[self._active].status == Status.RUNNING:
            self.session.toc[self._active].status = Status.INTERRUPTED
            self._mark_dirty()
            self._refresh_task_row(self._active)
        self.client.cancel()
        self.status.setText("Stopped")
        self._load_information()
        self._enabled()

    def _completed(self, message: dict[str, Json]) -> None:
        kind = message.get("kind")
        if kind == "cancelled":
            self._after_export = None
            self.status.setText("Export cancelled. Edit settings and export again.")
        elif (kind == "error" and self.session and self._purpose == "preview"
              and self._render_target != self._current_preview()):
            self._render("preview")
            self._continue_recognition()
        elif kind == "error":
            self._pending_recognition = None
            self._after_export = None
            if self._purpose == "inspect" and message.get("code") == "password":
                key = ask_pdf_password(self)
                if key is not None:
                    self.runner.start({"operation": "inspect", "path": str(self._source), "password": key})
            elif self._purpose == "recognize":
                self._recognized("", 0, str(message.get("message")))
            else:
                self._error(str(message.get("message")))
        elif kind == "opened":
            assert self._source is not None
            remember_directory(self, "open-pdf", self._source)
            count = int(cast(int, message["page_count"]))
            requirements = self._requirements_for_pdf(self._source)
            self.session = BookSession.from_data({
                "format": "pdf-bookmarks-session", "version": 1, "source": str(self._source),
                "page_count": count, "labels": message["labels"], "bookmarks": message["bookmarks"]}, Path.cwd())
            self._active = None
            self._pending_turn = None
            self.page_reply.clear()
            self.requirements.setPlainText(requirements)
            self.session.api = self._read_api()
            self.pages.clearSelection()
            self._undo.clear()
            self.password = str(message.get("password", ""))
            self._shown = None
            self.preview_cache.clear()
            self.viewer.clear()
            self.viewer.set_crop(None)
            self._loading = True
            for spin in (self.toc_first, self.toc_last, self.body_pdf):
                spin.setRange(1, count)
            self.toolbar.set_page_count(count)
            self.body_pdf.setValue(self.session.body_pdf)
            self.body_book.setValue(self.session.body_book)
            self._marked = self.session.toc.copy()
            self._sync_toc_bounds(1)
            self.api_url.setEditText(self.session.api.base_url)
            self.api_model.setCurrentText(self.session.api.model)
            self.temperature.setValue(self.session.api.temperature)
            self.max_tokens.setValue(self.session.api.max_tokens)
            self.timeout.setValue(self.session.api.timeout_seconds)
            self.context_images.setValue(self.session.api.max_context_images)
            self._refresh_reasoning_options(self.session.api.reasoning_effort)
            self.skip_certificate_verification.setChecked(self.session.api.skip_certificate_verification)
            self.append_existing.setChecked(self.session.keep_existing)
            self.include_cover.setChecked(True)
            self.include_toc.setChecked(True)
            self.only_pending.setChecked(self.session.pending_only)
            self.clear_context.setChecked(self.session.clear_context)
            self.reset_page_labels.setChecked(False)
            self._loading = False
            self.dirty = False
            self._refresh_tree()
            self._refresh_pages()
            self._load_page()
            self.setWindowTitle(f"PDF Bookmark Editor - {self.session.source.name}")
            self._render("preview")
        elif kind == "preview" and self.session:
            page = int(cast(int, message["page"]))
            angle = float(cast(float, message["angle"]))
            pixmap = self.preview_buffer.read_frame(message)
            self.preview_cache.put(page, (angle, pixmap))
            if (page, angle) == self._current_preview():
                self._show_preview(page, angle, pixmap)
            else:
                self._render("preview")
            self._continue_recognition()
        elif kind == "exported":
            assert self.session is not None
            self.status.setText(f"PDF saved: {message['path']}")
            self.dirty = False
            self.setWindowTitle(f"PDF Bookmark Editor - {self.session.source.name}")
            show_pdf_output(self, Path(str(message["path"])))
            callback, self._after_export = self._after_export, None
            if callback:
                QtCore.QTimer.singleShot(0, callback)
            elif message.get("source_replaced"):
                self.open_path(self.session.source)
        self._enabled()
        if self._close_when_idle and not self.runner.busy and not self._running and self.client.reply is None:
            QtCore.QTimer.singleShot(0, self.close)

    def _export(self) -> bool:
        if self.session is None or self.runner.busy or self._api_busy:
            return False
        if self.draft_timer.isActive() and not self._apply_yaml():
            self._error("Fix the current YAML draft before exporting, or restore its previous valid contents.")
            return False
        invalid = [str(page) for page, task in sorted(self.session.toc.items())
                   if task.draft_invalid]
        if invalid:
            self._error(f"Fix or reapply invalid YAML on TOC page(s): {', '.join(invalid)}.")
            return False
        try:
            # The tree is authoritative, including the actual depth of every displayed row.
            rows = self.tree.rows()
            if any(row.id != item.id for row, item in zip(rows, self.session.bookmarks, strict=True)):
                raise ValueError("The bookmark order changed. Review the outline before saving.")
            for row, item in zip(rows, self.session.bookmarks):
                if item.level != row.level:
                    item.level = row.level
            self.session.validate_export()
        except ValueError as exc:
            self._error(str(exc))
            return False
        try:
            choice = choose_pdf_output(self, self.session.source, "bookmarked")
        except OSError as exc:
            self._error(str(exc))
            return False
        if choice:
            selected, overwrite = choice
            self._purpose = "export"
            return self.runner.start(cast(dict[str, Json], {"operation": "export", "path": str(self.session.source),
                "password": self.password, "output": str(selected), "session": self.session.to_data(),
                "overwrite": overwrite}))
        return False

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        """Stop network work, retain results, and offer PDF export before exit."""
        self._pending_recognition = None
        if self.balance_client.reply is not None:
            self._close_when_idle = True
            self.balance_client.cancel("Balance lookup stopped.")
            event.ignore()
            return
        if self._api_busy or self.client.reply is not None:
            self._close_when_idle = True
            self._stop()
        if self.runner.busy or self.client.reply is not None or self.balance_client.reply is not None:
            self._close_when_idle = True
            self.runner.stop()
            event.ignore()
            return
        if not self._discard(self.close):
            self._close_when_idle = False
            event.ignore()
            return
        if not self._save_api_preferences():
            self._close_when_idle = False
            event.ignore()
            return
        self._closing = True
        self.runner.shutdown()
        self.preview_cache.clear()
        self.preview_buffer.close()
        event.accept()


def main(entry: Path, initial_tab: int = 0) -> int:
    """Launch the Fusion-themed bookmarks/labels desktop application."""
    application = QtWidgets.QApplication.instance()
    owns = application is None
    if application is None:
        application = QtWidgets.QApplication([sys.argv[0]])
    if not isinstance(application, QtWidgets.QApplication):
        raise RuntimeError("A GUI QApplication is required.")
    configure_qt_application(application)
    window = BookmarksWindow(entry)
    window.tabs.setCurrentIndex(initial_tab)
    window.show()
    if owns:
        return application.exec()
    application.setProperty("pdfBookmarksWindow", window)
    return 0
