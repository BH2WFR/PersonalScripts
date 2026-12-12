"""PySide6 binarizer: profiles, lazy previews, shared navigation and JSON projects.

The left column owns file actions and profiles/settings for its full height.
A compact right toolbar owns page/view actions. PDF work uses one subprocess;
completed previews are cached in the GUI for immediate page revisits.
"""

import base64
from enum import StrEnum
from pathlib import Path
import sys
from typing import Callable, cast

from PySide6 import QtCore, QtGui, QtWidgets
from utils.qt_button_icons import ButtonIcon
from utils.qt_styles import set_button_style, set_text_style
from utils.qt_widgets import configure_qt_application, on_layout_metrics_change

from utils import *
from ..common.page_toolbar import TOOLBAR_STYLE, set_preview_tab_order
from ..common.jobs import JobRunner
from ..common.task_buttons import TaskButtons
from utils.qt_file_drops import FileDropFilter
from ..common.file_actions import choose_pdf_output, show_pdf_output
from ..common.preferences import choose_open_file, choose_save_file, remember_directory
from ..common.tooltips import TooltipFilter
from ..common.range_input import PageRangeDialog
from ..common.pdf_images import ImageElement
from ..common.protocol import Json
from ..common.preview_buffer import PreviewBuffer
from ..common.viewer import ViewMode, pixmap_from_png
from .preview_cache import PreviewCache, PreviewFrame, PreviewState, Rectangle
from .project import BUILTIN_IDS, DEFAULT_ID, SKIP_ID, Config, Project
from .settings import MAX_WORKERS
from .ui_mainwindow import Ui_BinarizeWindow
from .ui_output import Ui_OutputTab

PREVIEW_DELAY_MS = 300
PROFILE_ROLE = QtCore.Qt.ItemDataRole.UserRole
ADMIN_DROP_HINT = ("Windows blocks Explorer drops into administrator windows. "
                   "Use Open PDF, or restart this app without administrator rights.")
PROFILE_VISIBLE_ROWS = 6


class Operation(StrEnum):
    NONE = "none"
    INSPECT = "inspect"
    PREVIEW = "preview"
    EXPORT = "export"
    EXPORT_PAGE = "export-page"


class BinarizeWindow(QtWidgets.QMainWindow, Ui_BinarizeWindow):
    """Own the editable project and orchestrate one outstanding PDF operation.

    Args:
        entry: Path to the GUI launcher, used to start the isolated worker.

    The window never opens a PDF in its own process. User edits are committed to
    a validated project before a snapshot is sent to the worker. Navigation is
    delayed by 300 ms on processed cache misses. Original views and cache hits
    skip that delay. PDF-changing controls are locked while the worker runs.
    """

    def __init__(self, entry: Path) -> None:
        super().__init__()
        self.project: Project | None = None
        self.project_path: Path | None = None
        self.password = ""
        self.labels: list[str] = []
        self.dirty = False
        self._loading = False
        self._original_warning = False
        self._cursor_busy = False
        self._close_after_job = False
        self._closing = False
        self._operation = Operation.NONE
        self._pending_project: Project | None = None
        self._pending_project_path: Path | None = None
        self._pending_source: Path | None = None
        self._pending_password = ""
        self._pending_relocated = False
        self._displayed_page: int | None = None
        self._preview_requested = False
        self._preview_revision = 0
        self._inflight_preview: PreviewState | None = None
        self.preview_cache = PreviewCache()
        self._region_boxes: list[tuple[float, float, float, float]] = []
        self._regions_available = False
        self._elevated = sys.platform == "win32" and System.is_elevated()
        self.runner = JobRunner(entry, self)
        self.preview_buffer = PreviewBuffer()
        self.runner.busyChanged.connect(self._busy_changed)
        self.runner.completed.connect(self._completed)
        self.runner.progress.connect(self._progress)
        self.runner.controlChanged.connect(lambda: self._busy_changed(self.runner.busy))
        self.runner.controlStatus.connect(lambda text: self.status.setText(text))
        self.preview_timer = QtCore.QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.timeout.connect(self._start_preview)
        self.setAcceptDrops(True)
        self._build()
        self.tooltips = TooltipFilter(self)
        self.file_drops = FileDropFilter(self, self.open_path, lambda: not self.runner.busy, suffixes=(".pdf", ".json"))
        self._refresh_enabled()

    def _button(self, label: str, handler: Callable[[], object], *, compact: bool = False) -> QtWidgets.QAbstractButton:
        button = QtWidgets.QToolButton() if compact else QtWidgets.QPushButton()
        button.setText(label)
        button.clicked.connect(lambda: self._invoke(handler))
        return button

    def _invoke(self, handler: Callable[[], object]) -> None:
        """Suspend pending previews while dialogs run their nested event loops."""
        remaining = max(0, self.preview_timer.remainingTime())
        self.preview_timer.stop()
        try:
            handler()
        finally:
            if self._preview_requested and not self.runner.busy and not self.preview_timer.isActive():
                self._schedule_preview(remaining)

    def _build(self, *, preserve_size: bool = False) -> None:
        size = self.size()
        self.setupUi(self)
        ButtonIcon.ADD.apply_to(self.add_profile_button)
        ButtonIcon.APPLY.apply_to(self.apply_profile_button)
        if preserve_size:
            self.resize(size)
        self.file_toolbar.setStyleSheet(TOOLBAR_STYLE)
        self.open_pdf_button = self._button("Open PDF", self._choose_pdf, compact=True)
        self.open_project_button = self._button("Open project", self._choose_project, compact=True)
        self.save_project_button = self._button("Save", self._save_project, compact=True)
        self.save_as_button = self._button("Save as...", lambda: self._save_project(True), compact=True)
        self.close_pdf_button = self._button("Close", self._close_pdf, compact=True)
        ButtonIcon.OPEN.apply_to(self.open_pdf_button, self.open_project_button)
        ButtonIcon.SAVE.apply_to(self.save_project_button)
        ButtonIcon.SAVE_AS.apply_to(self.save_as_button)
        ButtonIcon.CLOSE.apply_to(self.close_pdf_button)
        self.open_pdf_button.setToolTip(ADMIN_DROP_HINT if self._elevated else "Open a PDF or drop one anywhere in this window")
        self.save_project_button.setToolTip("Save project")
        for button in (self.open_pdf_button, self.open_project_button):
            self.file_toolbar.addWidget(button)
        self.file_toolbar.addSeparator()
        for button in (self.save_project_button, self.save_as_button):
            self.file_toolbar.addWidget(button)
        self.file_toolbar.addSeparator()
        self.file_toolbar.addWidget(self.close_pdf_button)
        self.profile_list.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.profile_list.customContextMenuRequested.connect(self._profile_menu)
        on_layout_metrics_change(self.profile_list, self._resize_profile_list)
        self.profile_list.horizontalScrollBar().rangeChanged.connect(self._resize_profile_list)
        self.profile_list.currentItemChanged.connect(self._profile_selected)
        # Clicking the already-current profile must also apply it to a selection.
        self.profile_list.itemClicked.connect(lambda item, column: self._profile_selected(item, None))
        self.add_profile_button.clicked.connect(lambda: self._invoke(self._add_profile))
        self.apply_profile_button.clicked.connect(lambda: self._invoke(self._apply_profile_pages))
        self.settings.configChanged.connect(self._settings_changed)
        self.settings.validityChanged.connect(self._validity_changed)
        self.settings.interactionFinished.connect(self._resume_preview)
        self.output_tab = self._build_output()
        self.settings.addTab(self.output_tab, "Output")
        self.view_toolbar.bind_viewer(self.viewer)
        self.viewer.bind_source_replacement(self.runner, self._reload_source,
                                            timer=self.preview_timer)
        self.view_toolbar.stepRequested.connect(self._step_page)
        self.view_toolbar.pageRequested.connect(lambda page: self.go_page(page - 1))
        self.previous_button = self.view_toolbar.previous
        self.next_button = self.view_toolbar.next
        self.page_number = self.view_toolbar.page_number
        self.page_total = self.view_toolbar.page_total
        self.zoom = self.view_toolbar.zoom
        self.auto_fit = self.view_toolbar.add_auto_fit(self._auto_fit_changed)
        self.original = QtWidgets.QCheckBox("Show original")
        self.original.toggled.connect(self._original_changed)
        self.show_regions = QtWidgets.QCheckBox("Red boxes")
        self.show_regions.setToolTip("Overlay detected image regions; exported PDFs never include these boxes")
        self.show_regions.toggled.connect(self._show_regions_changed)
        self.tool_toolbar.addWidget(self.original)
        self.tool_toolbar.addWidget(self.show_regions)
        self.navigation.pageRequested.connect(self.go_page)
        self.navigation.imageSelected.connect(self.viewer.set_image_highlight)
        self.navigation.pages.itemSelectionChanged.connect(self._selection_summary)
        self.content.setStretchFactor(0, 1)
        self.content.setSizes([720, 240])
        if self._elevated:
            self.status.setText("Administrator: Explorer drops blocked. Use Open PDF.")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.task_buttons = TaskButtons(self.runner)
        self.pause_button = self.task_buttons.pause_button
        self.cancel_button = self.task_buttons.stop_button
        self.save_shown_page = self.viewer.addAction("Save shown page with binarizer settings",
                                                    lambda: self._invoke(lambda: self._export(True)))
        self.export_button.clicked.connect(lambda: self._invoke(lambda: self._export(False)))
        self.task_slot.addWidget(self.task_buttons)
        set_button_style(self.export_button, "blue")
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([390, 1050])
        set_preview_tab_order(self.file_toolbar, self.left, self.view_toolbar, self.tool_toolbar, self.content,
                              self.task_buttons, self.export_button)

    def _resize_profile_list(self) -> None:
        """Double the former list height, bounded to four through twelve rows."""
        row_height = max(self.profile_list.sizeHintForRow(0), self.profile_list.fontMetrics().height() + 4)
        rows = 2 * min(PROFILE_VISIBLE_ROWS, max(2, self.profile_list.topLevelItemCount()))
        bar = self.profile_list.horizontalScrollBar()
        self.profile_list.setFixedHeight(rows * row_height + self.profile_list.header().sizeHint().height()
                                        + 2 * self.profile_list.frameWidth() + (bar.sizeHint().height() if bar.maximum() else 0))

    def _build_output(self) -> QtWidgets.QScrollArea:
        scroll = QtWidgets.QScrollArea()
        ui = Ui_OutputTab()
        ui.setupUi(scroll)
        ButtonIcon.OPEN.apply_to(ui.browse_regions)
        ButtonIcon.CLEAR.apply_to(ui.clear_regions)
        self.workers = ui.workers
        self.workers.setRange(1, MAX_WORKERS)
        self.workers.setKeyboardTracking(False)
        self.workers.editingFinished.connect(self._output_changed)
        self.save_regions = ui.save_regions
        self.save_annotations = ui.save_annotations
        self.open_saved_preview = ui.open_saved_preview
        self.open_saved_preview.setChecked(True)
        for widget in (self.save_regions, self.save_annotations, self.open_saved_preview):
            widget.toggled.connect(self._output_changed)
        self.region_path = ui.region_path
        self.region_path.setPlaceholderText("Optional region JSON")
        self.region_path.editingFinished.connect(self._output_changed)
        ui.browse_regions.clicked.connect(lambda: self._invoke(self._browse_regions))
        ui.clear_regions.clicked.connect(lambda: self._invoke(self._clear_regions))
        return scroll

    def _refresh_enabled(self) -> None:
        loaded = self.project is not None
        idle = not self.runner.busy
        editable = loaded and not self.runner.blocks_editing
        self.profiles_box.setEnabled(editable)
        self.settings.setEnabled(editable)
        for button in (self.open_pdf_button, self.open_project_button):
            button.setEnabled(idle)
        for widget in (self.save_project_button, self.save_as_button, self.close_pdf_button):
            widget.setEnabled(loaded and idle)
        for widget in (self.original, self.auto_fit, self.show_regions, self.navigation):
            widget.setEnabled(editable)
        self.export_button.setEnabled(loaded and idle and self.settings.valid)
        self.save_shown_page.setEnabled(self.export_button.isEnabled() and not self._preview_requested
                                        and self.project is not None and self._displayed_page == self.project.current_page)
        exporting = self.runner.busy and self._operation in (Operation.EXPORT, Operation.EXPORT_PAGE)
        self.progress_bar.setVisible(exporting)
        index = self.project.current_page if self.project else 0
        count = self.project.page_count if self.project else 0
        self.view_toolbar.set_navigation_enabled(editable, index + 1, count)
        identity = self.project.assignments[index] if self.project else SKIP_ID
        for tab in range(self.settings.count() - 1):
            page = self.settings.widget(tab)
            if page is not None:
                page.setEnabled(editable and identity != SKIP_ID)

    def _busy_changed(self, busy: bool) -> None:
        working = busy and not self.runner.previewing and not self.runner.paused
        if working and not self._cursor_busy:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.BusyCursor)
            self._cursor_busy = True
        elif not working and self._cursor_busy:
            QtWidgets.QApplication.restoreOverrideCursor()
            self._cursor_busy = False
        self._refresh_enabled()

    def _validity_changed(self, valid: bool) -> None:
        if not hasattr(self, "export_button"):
            return
        if not valid:
            self.preview_timer.stop()
            self.status.setText(f"Invalid settings: {self.settings.error.text()}")
        self._refresh_enabled()

    def _mark_dirty(self) -> None:
        self._set_dirty(True)

    def _set_dirty(self, dirty: bool) -> None:
        self.dirty = dirty
        if self.project is not None:
            prefix = "* " if dirty else ""
            self.setWindowTitle(f"{prefix}PDF Binarizer - {self.project.source.name}")

    def _confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        choice = QtWidgets.QMessageBox.question(self, "Unsaved project", "Save your profile and page changes?",
            QtWidgets.QMessageBox.StandardButton.Save | QtWidgets.QMessageBox.StandardButton.Discard |
            QtWidgets.QMessageBox.StandardButton.Cancel, QtWidgets.QMessageBox.StandardButton.Save)
        if choice == QtWidgets.QMessageBox.StandardButton.Save:
            return self._save_project()
        return choice == QtWidgets.QMessageBox.StandardButton.Discard

    def _choose_pdf(self) -> None:
        if self.runner.busy:
            return
        path = choose_open_file(self, "Open PDF", "PDF files (*.pdf)")
        if path:
            self.open_path(Path(path))

    def _choose_project(self) -> None:
        if self.runner.busy:
            return
        path = choose_open_file(self, "Open project", "PDF projects (*.json)", kind="open-project")
        if path:
            self.open_path(Path(path))

    def _reload_source(self, path: Path) -> None:
        """Adopt the file just written after the user confirmed replacing the open document."""
        self._set_dirty(False)
        self.open_path(path)

    def open_path(self, path: Path) -> None:
        """Open a dropped/chosen PDF or project asynchronously, preserving old state on failure."""
        if self.runner.busy:
            return
        self.preview_timer.stop()
        if not self._confirm_discard():
            self._resume_preview()
            return
        try:
            self._pending_relocated = False
            pending = Project.load(path) if path.suffix.lower() == ".json" else None
            source = pending.source if pending else path
            if pending is not None and not source.is_file():
                replacement = choose_open_file(
                    self, f"Locate missing PDF: {source.name}", "PDF files (*.pdf)", fallback=path.parent)
                if not replacement:
                    return
                source = Path(replacement)
                pending.source = source
                self._pending_relocated = True
            self._pending_project = pending
            self._pending_project_path = path if pending else None
            self._pending_source = source.resolve()
            self._pending_password = ""
            self._inspect_pending()
        except (OSError, ValueError) as exc:
            self._error(str(exc))

    def _inspect_pending(self) -> None:
        if self._pending_source is None:
            return
        self._operation = Operation.INSPECT
        self.preview_timer.stop()
        self._preview_requested = False
        self.status.setText(f"Opening {self._pending_source.name}...")
        self.runner.start({"operation": self._operation.value, "path": str(self._pending_source),
                           "password": self._pending_password})

    def _adopt(self, message: dict[str, Json]) -> None:
        if self._pending_source is None:
            return
        count = int(cast(int, message["page_count"]))
        if self._pending_project and count != self._pending_project.page_count:
            dialog = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Critical, "Page count mismatch",
                f"This project expects {self._pending_project.page_count} pages; the PDF has {count}.", parent=self)
            choose = dialog.addButton("Choose PDF again", QtWidgets.QMessageBox.ButtonRole.AcceptRole)
            another = dialog.addButton("Open another project", QtWidgets.QMessageBox.ButtonRole.ActionRole)
            ButtonIcon.OPEN.apply_to(choose, another)
            dialog.addButton("Exit", QtWidgets.QMessageBox.ButtonRole.RejectRole)
            dialog.exec()
            if dialog.clickedButton() is choose:
                path = choose_open_file(self, "Select matching PDF", "PDF files (*.pdf)")
                if path:
                    self._pending_source = Path(path)
                    self._pending_project.source = Path(path)
                    self._pending_relocated = True
                    self._pending_password = ""
                    self._inspect_pending()
            elif dialog.clickedButton() is another:
                self._choose_project()
            return
        self.project = self._pending_project or Project.create(self._pending_source, count)
        self.project_path = self._pending_project_path
        remember_directory(self, "open-pdf", self.project.source)
        if self.project_path is not None:
            remember_directory(self, "open-project", self.project_path)
        self.password = str(message.get("password", ""))
        self.labels = cast(list[str], message["labels"])
        bookmarks = [(int(cast(int, row[0])), str(row[1]), int(cast(int, row[2])))
                     for row in cast(list[list[Json]], message["bookmarks"])]
        self.navigation.load(self.labels, bookmarks)
        self.viewer.clear()
        self.preview_cache.clear()
        self._inflight_preview = None
        self._displayed_page = None
        self.open_pdf_button.setToolTip(f"{self.project.source}\n{ADMIN_DROP_HINT}" if self._elevated else str(self.project.source))
        self._original_warning = False
        self._load_profiles()
        self._load_current_page()
        self._set_dirty(self._pending_relocated)
        self._schedule_preview()

    def _load_profiles(self) -> None:
        if self.project is None:
            return
        self._loading = True
        try:
            self.profile_list.clear()
            for identity, profile in self.project.profiles.items():
                item = QtWidgets.QTreeWidgetItem([profile.name, ""])
                item.setData(0, PROFILE_ROLE, identity)
                self.profile_list.addTopLevelItem(item)
            self._resize_profile_list()
        finally:
            self._loading = False

    def _load_current_page(self) -> None:
        if self.project is None:
            return
        self._loading = True
        try:
            project = self.project
            index = project.current_page
            identity = project.assignments[index]
            for row in range(self.profile_list.topLevelItemCount()):
                item = self.profile_list.topLevelItem(row)
                if item is not None and item.data(0, PROFILE_ROLE) == identity:
                    self.profile_list.setCurrentItem(item)
                    break
            self.settings.imported_regions = project.output.region_input is not None
            self.settings.set_config(project.profiles[identity].config)
            self.view_toolbar.set_page_count(project.page_count)
            self.page_number.setValue(index + 1)
            label = self.labels[index] if index < len(self.labels) else ""
            self.page_total.setToolTip(f"PDF page label: {label}" if label else "Physical page count")
            self.original.setChecked(project.show_original)
            self.auto_fit.setChecked(project.auto_fit)
            self.viewer.auto_fit = project.auto_fit
            self.show_regions.setChecked(project.show_regions)
            self.workers.setValue(project.output.workers)
            self.save_regions.setChecked(project.output.export_regions)
            self.save_annotations.setChecked(project.output.annotate_regions)
            self.open_saved_preview.setChecked(project.output.open_preview)
            self.region_path.setText(str(project.output.region_input or ""))
            self.navigation.select_page(index, preserve_selection=True)
            self._profile_summary()
        finally:
            self._loading = False
        self._warning_style()
        self._refresh_enabled()

    def _profile_summary(self) -> None:
        if self.project is None:
            return
        self._selection_summary()
        self.navigation.set_profiles([self.project.profiles[value].name for value in self.project.assignments])

    def _selection_summary(self) -> None:
        if self.project is None:
            return
        for row in range(self.profile_list.topLevelItemCount()):
            item = self.profile_list.topLevelItem(row)
            if item is None:
                continue
            identity = item.data(0, PROFILE_ROLE)
            pages = [index + 1 for index, value in enumerate(self.project.assignments) if value == identity]
            if identity == DEFAULT_ID:
                item.setText(1, "")
                item.setToolTip(1, f"Default profile: {len(pages)} page(s).")
                continue
            ranges = Input.format_integer_ranges(Input.merge_integer_ranges(pages))
            item.setText(1, ranges or "—")
            item.setToolTip(1, f"{len(pages)} page(s): {ranges}")

    def _profile_selected(self, current: QtWidgets.QTreeWidgetItem | None,
                          previous: QtWidgets.QTreeWidgetItem | None) -> None:
        if self._loading or self.runner.blocks_editing or self.project is None or current is None:
            return
        identity = str(current.data(0, PROFILE_ROLE))
        selected = self.navigation.selected_pages() or (self.project.current_page,)
        if all(self.project.assignments[index] == identity for index in selected):
            return
        if not self.settings.commit_pending():
            self._load_current_page()
            return
        for index in selected:
            self.project.assignments[index] = identity
        if self.project.current_page not in selected:
            self.project.current_page = selected[0]
        self._mark_dirty()
        self._load_current_page()
        self._profile_changed_preview()

    def _add_profile(self) -> None:
        if self.project is None or self.runner.blocks_editing:
            return
        if not self.settings.commit_pending():
            return
        try:
            name, accepted = QtWidgets.QInputDialog.getText(self, "Add profile", "Name:",
                                                           text=str(self.project.current_page + 1))
            if not accepted:
                return
            identity = self.project.add_profile(name, self.project.assignments[self.project.current_page])
            selected = self.navigation.selected_pages() or (self.project.current_page,)
            for index in selected:
                self.project.assignments[index] = identity
            if self.project.current_page not in selected:
                self.project.current_page = selected[0]
            self._load_profiles()
            self._load_current_page()
            self._mark_dirty()
            self._profile_changed_preview()
        except ValueError as exc:
            self._error(str(exc))

    def _rename_profile(self, identity: str | None = None) -> None:
        if self.project is None or self.runner.blocks_editing:
            return
        identity = identity or self.project.assignments[self.project.current_page]
        if identity in BUILTIN_IDS:
            return
        name, accepted = QtWidgets.QInputDialog.getText(self, "Rename profile", "Name:",
                                                       text=self.project.profiles[identity].name)
        if accepted:
            try:
                self.project.rename(identity, name)
                self._load_profiles()
                self._load_current_page()
                self._mark_dirty()
            except ValueError as exc:
                self._error(str(exc))

    def _delete_profile(self, identity: str | None = None) -> None:
        if self.project is None or self.runner.blocks_editing:
            return
        identity = identity or self.project.assignments[self.project.current_page]
        if identity in BUILTIN_IDS:
            return
        alternatives = [profile for profile in self.project.profiles.values() if profile.id != identity]
        name, accepted = QtWidgets.QInputDialog.getItem(self, "Delete profile",
            f"Replace it on {self.project.assignments.count(identity)} page(s) with:",
            [profile.name for profile in alternatives], 0, False)
        if accepted:
            replacement = next(profile.id for profile in alternatives if profile.name == name)
            self.project.remove(identity, replacement)
            self._load_profiles()
            self._load_current_page()
            self._mark_dirty()
            self._profile_changed_preview()

    def _apply_profile_pages(self, identity: str | None = None) -> None:
        if self.project is None or self.runner.blocks_editing or not self.settings.commit_pending():
            return
        identity = identity or self.project.assignments[self.project.current_page]
        value, accepted = PageRangeDialog.get_text(
            self, "Apply profile to pages", "Physical pages (1,2,4-10 or all; append |odd or |even):")
        if not accepted:
            return
        try:
            self.project.assign(identity, value)
            self._mark_dirty()
            self._load_current_page()
            self._profile_changed_preview()
        except ValueError as exc:
            self._error(str(exc))

    def _profile_menu(self, point: QtCore.QPoint) -> None:
        item = self.profile_list.itemAt(point)
        if item is None or self.project is None or self.runner.blocks_editing:
            return
        identity = str(item.data(0, PROFILE_ROLE))
        menu = QtWidgets.QMenu(self)
        menu.addAction("Apply to pages…", lambda: self._invoke(lambda: self._apply_profile_pages(identity)))
        menu.addSeparator()
        for label, callback in (("Rename", self._rename_profile), ("Delete", self._delete_profile)):
            action = menu.addAction(label, lambda checked=False, action=callback: self._invoke(lambda: action(identity)))
            action.setEnabled(identity not in BUILTIN_IDS)
        self._invoke(lambda: menu.exec(self.profile_list.viewport().mapToGlobal(point)))

    def _close_pdf(self) -> None:
        if self.project is None or self.runner.busy or not self._confirm_discard():
            return
        self.preview_timer.stop()
        self._preview_requested = False
        self.runner.shutdown()
        self.preview_buffer.close()
        self.preview_buffer = PreviewBuffer()
        self.preview_cache.clear()
        self.project = self.project_path = None
        self.password = ""
        self.labels = []
        self.dirty = False
        self._pending_project = self._pending_project_path = self._pending_source = None
        self._pending_password = ""
        self._pending_relocated = False
        self._displayed_page = self._inflight_preview = None
        self._original_warning = False
        self._region_boxes = []
        self._regions_available = False
        self._preview_revision += 1
        old = self.takeCentralWidget()
        if old:
            old.deleteLater()
        self._build(preserve_size=True)
        self._refresh_enabled()

    def _settings_changed(self, config: Config) -> None:
        if self._loading or self.runner.blocks_editing or self.project is None:
            return
        identity = self.project.assignments[self.project.current_page]
        if identity == SKIP_ID:
            return
        self.project.profiles[identity].config = config
        self._mark_dirty()
        self._profile_changed_preview()

    def _output_changed(self) -> None:
        if self._loading or self.runner.blocks_editing or self.project is None:
            return
        options = self.project.output
        old_region = options.region_input
        options.workers = self.workers.value()
        options.export_regions = self.save_regions.isChecked()
        options.annotate_regions = self.save_annotations.isChecked()
        options.open_preview = self.open_saved_preview.isChecked()
        text = self.region_path.text().strip()
        options.region_input = Path(text).expanduser().resolve() if text else None
        self.settings.imported_regions = options.region_input is not None
        self.settings._availability()
        self._mark_dirty()
        if old_region != options.region_input:
            self._profile_changed_preview()

    def _browse_regions(self) -> None:
        path = choose_open_file(self, "Import region JSON", "JSON files (*.json)", kind="open-regions")
        if path:
            self.region_path.setText(path)
            self._output_changed()

    def _clear_regions(self) -> None:
        self.region_path.clear()
        self._output_changed()

    def go_page(self, index: int, *, preserve_selection: bool = False) -> None:
        """Select a page, showing cache hits immediately and delaying processed misses.

        Args:
            index: Zero-based physical page number.
            preserve_selection: Keep the page-tree batch selection during tree navigation.
        """
        if self.project is None or self.runner.blocks_editing or not 0 <= index < self.project.page_count:
            return
        if index == self.project.current_page:
            return
        if not self.settings.commit_pending():
            self.page_number.setValue(self.project.current_page + 1)
            return
        self.project.current_page = index
        self.navigation.select_page(index, preserve_selection=preserve_selection)
        if self.project.show_original:
            self._original_warning = True
        self._load_current_page()
        self._schedule_preview()

    def _step_page(self, delta: int) -> None:
        if self.project is not None:
            self.go_page(self.project.current_page + delta)

    def _original_changed(self, checked: bool) -> None:
        if self._loading or self.runner.blocks_editing or self.project is None:
            return
        if not self.settings.commit_pending():
            with QtCore.QSignalBlocker(self.original):
                self.original.setChecked(self.project.show_original)
            return
        self.project.show_original = checked
        self._original_warning = False
        self._warning_style()
        self._schedule_preview(0)

    def _auto_fit_changed(self, checked: bool) -> None:
        if self._loading or self.project is None:
            return
        self.project.auto_fit = checked
        self.viewer.auto_fit = checked
        if checked:
            self.viewer.fit_page()
        else:
            self.viewer.mode = ViewMode.FREE
        self._mark_dirty()

    def _show_regions_changed(self, checked: bool) -> None:
        if self._loading or self.project is None:
            return
        self.project.show_regions = checked
        self._mark_dirty()
        self.viewer.set_regions(self._region_boxes if checked else [])
        if checked and not self._regions_available:
            self._schedule_preview(0)

    def _profile_changed_preview(self) -> None:
        if self.project is None:
            return
        if self.project.show_original:
            self._original_warning = True
            self._warning_style()
        self._schedule_preview(0)

    def _warning_style(self) -> None:
        skipped = bool(self.project and self.project.assignments[self.project.current_page] == SKIP_ID)
        warning = self.original.isChecked() and self._original_warning and not skipped
        set_text_style(self.original, "orange" if warning else None, bold=True)
        self.original.setToolTip("This page uses no-processing; its original content is retained." if skipped
                                else "Showing the original page. The processing changes are not displayed." if warning
                                else "Show the unprocessed source page")

    def _schedule_preview(self, delay: int = PREVIEW_DELAY_MS) -> None:
        if self.project is None or not self.settings.valid:
            return
        self._preview_requested = True
        self.save_shown_page.setEnabled(False)
        self._preview_revision += 1
        self.preview_timer.stop()
        state = PreviewState.from_project(self.project)
        if not self.runner.blocks_editing and (frame := self.preview_cache.get(state)) is not None:
            self._preview_requested = False
            self._display_preview(frame, cached=True)
            return
        self._regions_available = False
        self._region_boxes = []
        self.viewer.set_regions([])
        self.navigation.load_images(())
        if not self.runner.busy:
            self.preview_timer.start(0 if state.original else delay)
        previous = f"; displaying page {self._displayed_page + 1}" if self._displayed_page is not None else ""
        self.status.setText(f"Waiting to preview page {self.project.current_page + 1}{previous}...")

    def _start_preview(self) -> None:
        if self.project is None or self.runner.busy or not self.settings.valid or self.settings.has_active_edit():
            return
        self.preview_timer.stop()
        self._preview_requested = False
        self._inflight_preview = PreviewState.from_project(self.project)
        self._operation = Operation.PREVIEW
        self.status.setText(f"Rendering page {self.project.current_page + 1}...")
        try:
            self.runner.start({"operation": self._operation.value, "path": str(self.project.source), "project": self.project.to_data(),
                               "password": self.password, "revision": self._preview_revision,
                               "pixel_buffer": self.preview_buffer.name})
        except OSError as exc:
            self._error(f"Cannot allocate the preview buffer: {exc}")

    def _resume_preview(self) -> None:
        if self._preview_requested and not self._loading and not self.runner.busy:
            self._schedule_preview(0)

    def _display_preview(self, frame: PreviewFrame, *, cached: bool = False) -> None:
        if self.project is None:
            return
        state = PreviewState.from_project(self.project)
        self.viewer.set_pdf_page(frame.pixmap, self.project.source, state.page + 1, self.runner.entry,
                                 self.password, token=(str(self.project.source), state.page))
        self.save_shown_page.setEnabled(not self.runner.busy and self.settings.valid)
        self.navigation.load_images(frame.images, page_size=frame.page_size,
                                    preview_pixels=(frame.pixmap.width(), frame.pixmap.height()))
        self._regions_available = frame.matches_regions(state)
        self._region_boxes = list(frame.regions) if self._regions_available else []
        self.viewer.set_regions(self._region_boxes if state.show_regions else [])
        self._displayed_page = state.page
        profile = self.project.profiles[self.project.assignments[state.page]]
        mode = "Original" if state.original else "Processed"
        suffix = " (cached)" if cached else ""
        self.status.setText(f"{mode} page {state.page + 1} / {self.project.page_count} - {profile.name}{suffix}")

    def _save_project(self, save_as: bool = False) -> bool:
        if self.project is None:
            return False
        if not self.runner.busy and not self.settings.commit_pending():
            return False
        # Committing a focused editor may have scheduled a preview again.
        self.preview_timer.stop()
        path = self.project_path
        if save_as or path is None:
            default = path or self.project.source.with_suffix(".binarize.json")
            selected = choose_save_file(self, "Save project", default, "JSON project (*.json)", kind="save-project")
            if not selected:
                return False
            path = Path(selected)
            if path.suffix.lower() != ".json":
                path = path.with_suffix(".json")
        try:
            self.project.save(path)
            self.project_path = path
            self._set_dirty(False)
            self.status.setText(f"Project saved: {path}")
            return True
        except (ValueError, OSError) as exc:
            self._error(str(exc))
            return False

    def _export(self, one_page: bool) -> None:
        if self.project is None or self.runner.busy or not self.settings.valid:
            return
        if not self.settings.commit_pending():
            return
        self.preview_timer.stop()
        suffix = f"preview_p{self.project.current_page + 1}" if one_page else "binarized"
        try:
            choice = choose_pdf_output(self, self.project.source, suffix, single_page=one_page)
        except OSError as exc:
            self._error(str(exc))
            return
        if choice is None:
            return
        output, overwrite = choice
        self._preview_requested = False
        self._operation = Operation.EXPORT_PAGE if one_page else Operation.EXPORT
        self.progress_bar.setRange(0, self.project.page_count)
        self.progress_bar.setValue(0)
        self.status.setText("Starting PDF export...")
        self.runner.start({"operation": self._operation.value, "path": str(self.project.source), "project": self.project.to_data(),
                           "password": self.password, "output": str(output),
                           "overwrite": overwrite})

    def _cancel_export(self) -> None:
        self.runner.stop()

    def _progress(self, message: dict[str, Json]) -> None:
        if "total" in message:
            self.progress_bar.setRange(0, int(cast(int, message["total"])))
        if "done" in message:
            self.progress_bar.setValue(int(cast(int, message["done"])))
        self.status.setText(str(message.get("stage", "Processing...")))

    def _completed(self, message: dict[str, Json]) -> None:
        operation = self._operation
        self._operation = Operation.NONE
        kind = message.get("kind")
        if self._close_after_job:
            self._closing = True
            self.close()
            return
        if kind == "opened":
            self._adopt(message)
        elif kind == "preview" and self.project is not None:
            try:
                if message.get("revision") != self._preview_revision:
                    self._resume_preview()
                    return
                state = self._inflight_preview
                if state is None or int(cast(int, message["page"])) != state.page:
                    raise ValueError("The preview worker returned an unexpected page.")
                if message.get("pixel_buffer"):
                    pixmap = self.preview_buffer.read(int(cast(int, message["width"])), int(cast(int, message["height"])))
                else:
                    pixmap = pixmap_from_png(base64.b64decode(str(message["png"])))
                boxes = tuple(cast(Rectangle, tuple(float(value) for value in row))
                              for row in cast(list[list[float]], message.get("regions", [])))
                images = tuple(ImageElement.from_data(row) for row in
                               cast(list[dict[str, object]], message.get("images", [])))
                page_size = tuple(float(value) for value in cast(list[float], message["page_size"]))
                if len(page_size) != 2 or any(value <= 0 for value in page_size):
                    raise ValueError("The preview worker returned an invalid page size.")
                frame = PreviewFrame(state, pixmap, boxes, bool(message.get("regions_available", False)),
                                     images, cast(tuple[float, float], page_size))
                self.preview_cache.put(frame)
                self._inflight_preview = None
                self._display_preview(frame)
            except (ValueError, KeyError) as exc:
                self._error(str(exc))
        elif kind == "exported":
            path = str(message["path"])
            self.status.setText(f"PDF saved: {path}")
            self.progress_bar.setValue(self.progress_bar.maximum())
            before, after = int(cast(int, message.get("before_bytes", 0))), int(cast(int, message.get("after_bytes", 0)))
            sizes = f"Before: {before:,} bytes ({before / 1048576:.2f} MiB)\nAfter: {after:,} bytes ({after / 1048576:.2f} MiB)"
            if before:
                sizes += f"\nSize change: {(after / before - 1) * 100:+.1f}%"
            if message.get("one_page"):
                sizes += "\nBefore size refers to the complete source PDF; after size is this page only."
            open_path = show_pdf_output(self, "PDF processing complete", f"Saved:\n{path}\n\n{sizes}", Path(path))
            if message.get("one_page") and self.open_saved_preview.isChecked() and not open_path:
                QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))
            if message.get("source_replaced"):
                self._reload_source(Path(path))
        elif kind == "cancelled":
            self.status.setText("Conversion cancelled.")
        elif kind == "error":
            if (operation == Operation.PREVIEW and self.project is not None
                    and self._inflight_preview != PreviewState.from_project(self.project)):
                self._inflight_preview = None
                self._resume_preview()
                return
            if operation == Operation.INSPECT and message.get("code") == "password":
                password, accepted = QtWidgets.QInputDialog.getText(self, "PDF password", "Password:",
                                                                   QtWidgets.QLineEdit.EchoMode.Password)
                if accepted:
                    self._pending_password = password
                    self._inspect_pending()
                else:
                    self.status.setText("Opening cancelled.")
            else:
                self._error(str(message.get("message", "PDF operation failed.")))
        self._refresh_enabled()
        if self._preview_requested and not self.runner.busy:
            self._resume_preview()

    def _error(self, message: str) -> None:
        remaining = max(0, self.preview_timer.remainingTime())
        self.preview_timer.stop()
        self.status.setText(message)
        QtWidgets.QMessageBox.critical(self, "PDF Binarizer", message)
        if self._preview_requested and not self.runner.busy:
            self._schedule_preview(remaining)

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        """Save/discard edits and wait for cooperative cancellation before closing."""
        if self._closing:
            self.runner.shutdown()
            self.preview_buffer.close()
            self.preview_cache.clear()
            event.accept()
            return
        self.preview_timer.stop()
        if not self._confirm_discard():
            self._resume_preview()
            event.ignore()
            return
        if self.runner.busy:
            choice = QtWidgets.QMessageBox.question(self, "Task running", "Close after the current task stops?",
                QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No)
            if choice == QtWidgets.QMessageBox.StandardButton.Yes:
                self._close_after_job = True
                self._cancel_export()
            event.ignore()
            return
        self.runner.shutdown()
        self.preview_buffer.close()
        self.preview_cache.clear()
        event.accept()


def main(entry: Path) -> int:
    """Create the Fusion-themed application and run its event loop.

    Args:
        entry: GUI launcher used by the private worker subprocess.

    Returns:
        Qt event-loop exit status. Opens a desktop window; does not prompt in a terminal.
    """
    application = QtWidgets.QApplication.instance()
    owns_application = application is None
    if application is None:
        application = QtWidgets.QApplication([sys.argv[0]])
    if not isinstance(application, QtWidgets.QApplication):
        raise RuntimeError("A GUI QApplication is required.")
    configure_qt_application(application)
    window = BinarizeWindow(entry)
    window.show()
    if owns_application:
        return application.exec()
    # Keep the window alive when a host already owns the Qt event loop.
    application.setProperty("pdfBinarizeWindow", window)
    return 0
