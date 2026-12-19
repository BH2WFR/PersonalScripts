"""Coordinate page previews, profile edits and the last successful PDF conversion."""

import base64
from dataclasses import replace
from enum import StrEnum
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from typing import Callable, cast

from PySide6 import QtCore, QtGui, QtWidgets
from utils.qt_button_icons import ButtonIcon
from utils.qt_styles import set_button_style, set_text_style
from utils.qt_widgets import configure_qt_application, on_layout_metrics_change

from utils import *
from ..common.page_toolbar import set_preview_tab_order
from ..common.jobs import EditorJobs
from utils.qt_file_drops import FileDropFilter
from ..common.file_actions import (ask_pdf_password, choose_pdf_output, configure_pdf_buttons, confirm_discard,
                                   show_pdf_completion, show_pdf_output)
from ..common.preferences import choose_open_file, choose_pdf_input, remember_directory
from ..common.tooltips import TooltipFilter
from ..common.range_input import PageRangeDialog
from ..common.pdf_images import ImageElement
from ..common.protocol import Json
from ..common.preview_buffer import PreviewBuffer
from ..common.viewer import RegionStyle, pixmap_from_png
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


def _size_summary(before: int, after: int) -> str:
    """Show exact PDF sizes and a signed change relative to the input."""
    def size(value: int) -> str:
        formatted = Console.format_size(value, 2)
        return f"{formatted} ({value:,} bytes)" if value >= 1024 else formatted

    delta = after - before
    sign = "+" if delta > 0 else "-" if delta < 0 else ""
    change = f"{sign}{Console.format_size(abs(delta), 2)}"
    if before:
        change += f" ({sign}{abs(delta) / before:.1%})"
    return f"Before: {size(before)}\nAfter: {size(after)}\nSize change: {change}"


class Operation(StrEnum):
    NONE = "none"
    INSPECT = "inspect"
    PREVIEW = "preview"
    BINARIZE = "binarize"
    SAVE = "save"
    EXPORT_PAGE = "export-page"


class BinarizeWindow(QtWidgets.QMainWindow, Ui_BinarizeWindow):
    """Own session settings, cached previews and the last successful PDF draft."""

    def __init__(self, entry: Path) -> None:
        super().__init__()
        self.project: Project | None = None
        self.draft: Path | None = None
        self._workspace: TemporaryDirectory[str] | None = None
        self._pending_workspace: TemporaryDirectory[str] | None = None
        self._draft_stamp = ""
        self._settings_changed_since_run = False
        self.password = ""
        self.labels: list[str] = []
        self.dirty = False
        self._loading = False
        self._original_warning = False
        self._close_after_job = False
        self._operation = Operation.NONE
        self._pending_source: Path | None = None
        self._pending_password = ""
        self._displayed_page: int | None = None
        self._preview_requested = False
        self._preview_revision = 0
        self._inflight_preview: PreviewState | None = None
        self.preview_cache = PreviewCache()
        self._region_boxes: list[tuple[float, float, float, float]] = []
        self._region_styles: tuple[RegionStyle, ...] = ()
        self._regions_available = False
        self._elevated = sys.platform == "win32" and System.is_elevated()
        self.runner = EditorJobs(entry, self, refresh=self._refresh_enabled, completed=self._completed)
        self.preview_buffer = PreviewBuffer()
        self.preview_timer = QtCore.QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.timeout.connect(self._start_preview)
        self.setAcceptDrops(True)
        self._build()
        self.tooltips = TooltipFilter(self)
        self.file_drops = FileDropFilter(self, self.open_path, lambda: not self.runner.busy, suffixes=(".pdf",))
        self._refresh_enabled()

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
        self.runner.controlStatus.connect(self.status.setText)
        ButtonIcon.ADD.apply_to(self.add_profile_button)
        ButtonIcon.APPLY.apply_to(self.apply_profile_button)
        if preserve_size:
            self.resize(size)
        configure_pdf_buttons(self.open_pdf_button, self.export_button, self.close_pdf_button)
        self.open_pdf_button.clicked.connect(lambda: self._invoke(self._choose_pdf))
        self.close_pdf_button.clicked.connect(lambda: self._invoke(self._close_pdf))
        self.open_pdf_button.setToolTip(ADMIN_DROP_HINT if self._elevated else "Open a PDF or drop one anywhere in this window")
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
        self.toolbar.bind_viewer(self.viewer)
        self.toolbar.zoom.setToolTip("100% matches the largest displayed image to physical screen pixels. "
                                     "Pages without images use the export raster as their reference.")
        self.viewer.bind_source_replacement(self.runner, self._reload_source,
                                            timer=self.preview_timer, ready=lambda: not self.dirty)
        self.toolbar.stepRequested.connect(self._step_page)
        self.toolbar.pageRequested.connect(lambda page: self.go_page(page - 1))
        self.toolbar.auto_fit.toggled.connect(self._auto_fit_changed)
        self.original = QtWidgets.QCheckBox("Show original")
        self.viewer.bind_original(self.original, lambda: self._schedule_preview(0))
        self.original.toggled.connect(self._original_changed)
        self.show_regions = QtWidgets.QCheckBox("Region boxes")
        self.show_regions.setChecked(Project.show_regions)
        self.show_regions.setToolTip("Red · pictures\nGreen · colored text\nPurple · shaded text\n"
                                     "Dashed orange · uncertain shaded text\nBlue · selected image\n"
                                     "Hover over a region for its preview encoding. Outlines are not exported.")
        self.show_regions.toggled.connect(self._show_regions_changed)
        self.tool_toolbar.addWidget(self.original)
        self.tool_toolbar.addWidget(self.show_regions)
        self.navigation.pageRequested.connect(self.go_page)
        self.navigation.imageSelected.connect(self.viewer.set_image_highlight)
        self.navigation.nativePixelsRequested.connect(self.viewer.zoom_to_image)
        self.content.setStretchFactor(0, 1)
        self.content.setSizes([720, 240])
        if self._elevated:
            self.status.setText("Administrator: Explorer drops blocked. Use Open PDF.")
        self.task_buttons.bind_runner(self.runner, with_progress=True)
        self.save_shown_page = self.viewer.addAction("Save shown page with binarizer settings",
                                                    lambda: self._invoke(lambda: self._export(one_page=True)))
        self.binarize_button.clicked.connect(self._binarize)
        self.export_button.clicked.connect(lambda: self._invoke(self._export))
        set_button_style(self.binarize_button, "blue")
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([390, 1050])
        set_preview_tab_order(self.open_pdf_button, self.close_pdf_button, self.profiles_box, self.settings,
                              self.binarize_button, self.toolbar, self.tool_toolbar,
                              self.content, self.task_buttons, self.export_button)

    def _resize_profile_list(self) -> None:
        """Fit four to twelve profile rows using the current font and header."""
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
        self.open_pdf_button.setEnabled(idle)
        self.close_pdf_button.setEnabled(loaded and idle)
        for widget in (self.original, self.show_regions, self.navigation):
            widget.setEnabled(editable)
        can_process = loaded and idle and self.settings.valid
        self.binarize_button.setEnabled(can_process)
        self.export_button.setEnabled(idle and self.draft is not None)
        self.save_shown_page.setEnabled(can_process and not self._preview_requested
                                        and self.project is not None and self._displayed_page == self.project.current_page)
        index = self.project.current_page if self.project else 0
        count = self.project.page_count if self.project else 0
        self.toolbar.set_navigation_enabled(editable, index + 1, count)
        identity = self.project.assignments[index] if self.project else SKIP_ID
        for tab in range(self.settings.count() - 1):
            page = self.settings.widget(tab)
            if page is not None:
                page.setEnabled(editable and identity != SKIP_ID)

    def _validity_changed(self, valid: bool) -> None:
        if not hasattr(self, "export_button"):
            return
        if not valid:
            self.preview_timer.stop()
            self.status.setText(f"Invalid settings: {self.settings.error.text()}")
        self._refresh_enabled()

    def _settings_edited(self) -> None:
        """Keep a completed draft available without implying it includes later edits."""
        if self.draft is not None and not self._settings_changed_since_run:
            self._settings_changed_since_run = True
            self.export_button.setText("Save previous PDF…")
            self.export_button.setToolTip("Run Binarize entire PDF again to include the new settings.")

    def _clear_draft(self) -> None:
        if self._workspace is not None:
            self._workspace.cleanup()
            self._workspace = None
        self.draft = None
        self._settings_changed_since_run = False
        self.export_button.setText("Save PDF…")
        self.export_button.setToolTip("Save the last completed whole-document conversion.")
        self._set_dirty(False)

    def _set_dirty(self, dirty: bool) -> None:
        self.dirty = dirty
        if self.project is not None:
            prefix = "* " if dirty else ""
            self.setWindowTitle(f"{prefix}PDF Binarizer - {self.project.source.name}")

    def _confirm_discard(self) -> bool:
        return not self.dirty or confirm_discard(self, "the unsaved binarized PDF")

    def _choose_pdf(self) -> None:
        if self.runner.busy:
            return
        if path := choose_pdf_input(self):
            self.open_path(path)

    def _reload_source(self, path: Path) -> None:
        self._set_dirty(False)
        self.open_path(path)

    def open_path(self, path: Path) -> None:
        """Open a PDF asynchronously, preserving the current session on failure."""
        if self.runner.busy or path.suffix.lower() != ".pdf":
            return
        self.preview_timer.stop()
        if not self._confirm_discard():
            self._resume_preview()
            return
        try:
            self._pending_source = path.resolve()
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
        self.project = Project.create(self._pending_source, count)
        self._clear_draft()
        remember_directory(self, "open-pdf", self.project.source)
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

    def _load_current_page(self, *, refresh_profiles: bool = True) -> None:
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
            self.toolbar.set_page_count(project.page_count)
            self.toolbar.page_number.setValue(index + 1)
            label = self.labels[index] if index < len(self.labels) else ""
            self.toolbar.page_total.setToolTip(f"PDF page label: {label}" if label else "Physical page count")
            self.original.setChecked(project.show_original)
            self.toolbar.auto_fit.setChecked(project.auto_fit)
            self.show_regions.setChecked(project.show_regions)
            self.workers.setValue(project.output.workers)
            self.save_regions.setChecked(project.output.export_regions)
            self.save_annotations.setChecked(project.output.annotate_regions)
            self.open_saved_preview.setChecked(project.output.open_preview)
            self.region_path.setText(str(project.output.region_input or ""))
            self.navigation.select_page(index, preserve_selection=True)
            if refresh_profiles:
                self._profile_summary()
        finally:
            self._loading = False
        self._warning_style()
        self._refresh_enabled()

    def _profile_summary(self) -> None:
        if self.project is None:
            return
        groups = self.project.pages_by_profile(one_based=True)
        self.navigation.set_profiles([self.project.profiles[value].name for value in self.project.assignments])
        for row in range(self.profile_list.topLevelItemCount()):
            item = self.profile_list.topLevelItem(row)
            if item is None:
                continue
            identity = item.data(0, PROFILE_ROLE)
            pages = groups.get(identity, [])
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
        self._settings_edited()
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
            self._settings_edited()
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
            self._settings_edited()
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
            self._settings_edited()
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
        self._clear_draft()
        self.project = None
        self.password = ""
        self.labels = []
        self.dirty = False
        self._pending_source = None
        self._pending_password = ""
        self._displayed_page = self._inflight_preview = None
        self._original_warning = False
        self._region_boxes = []
        self._region_styles = ()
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
        old = self.project.profiles[identity].config
        self.project.profiles[identity].config = config
        self._settings_edited()
        if old.preview_key() != config.preview_key():
            self._profile_changed_preview()

    def _output_changed(self) -> None:
        if self._loading or self.runner.blocks_editing or self.project is None:
            return
        options = self.project.output
        old_region = options.region_input
        old_review = options.export_regions, options.annotate_regions
        options.workers = self.workers.value()
        options.export_regions = self.save_regions.isChecked()
        options.annotate_regions = self.save_annotations.isChecked()
        options.open_preview = self.open_saved_preview.isChecked()
        text = self.region_path.text().strip()
        options.region_input = Path(text).expanduser().resolve() if text else None
        self.settings.imported_regions = options.region_input is not None
        self.settings._availability()
        if old_region != options.region_input or old_review != (options.export_regions, options.annotate_regions):
            self._settings_edited()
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
            self.toolbar.page_number.setValue(self.project.current_page + 1)
            return
        self.project.current_page = index
        self.navigation.select_page(index, preserve_selection=preserve_selection)
        if self.project.show_original:
            self._original_warning = True
        self._load_current_page(refresh_profiles=False)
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

    def _show_regions_changed(self, checked: bool) -> None:
        if self._loading or self.project is None:
            return
        self.project.show_regions = checked
        self.viewer.set_regions(self._region_boxes if checked else [], self._region_styles)
        if self.project.region_boxes_active and not self._regions_available:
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

    def _preview_project(self) -> Project:
        """Keep temporary comparison independent of saved settings and exports."""
        assert self.project is not None
        if self.project.show_original != self.viewer.showing_original:
            return replace(self.project, show_original=self.viewer.showing_original)
        return self.project

    def _schedule_preview(self, delay: int = PREVIEW_DELAY_MS) -> None:
        if self.project is None or not self.settings.valid:
            return
        self._preview_requested = True
        self.save_shown_page.setEnabled(False)
        self._preview_revision += 1
        self.preview_timer.stop()
        state = PreviewState.from_project(self._preview_project())
        if not self.runner.blocks_editing and (frame := self.preview_cache.get(state)) is not None:
            self._preview_requested = False
            self._display_preview(frame, cached=True)
            return
        self._regions_available = False
        self._region_boxes = []
        self._region_styles = ()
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
        project = self._preview_project()
        self._inflight_preview = PreviewState.from_project(project)
        self._operation = Operation.PREVIEW
        self.status.setText(f"Rendering page {self.project.current_page + 1}...")
        try:
            self.runner.start({"operation": self._operation.value, "path": str(project.source), "project": project.to_data(),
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
        state = PreviewState.from_project(self._preview_project())
        self.viewer.set_pdf_page(frame.pixmap, self.project.source, state.page + 1, self.runner.entry,
                                 self.password, token=(str(self.project.source), state.page))
        self.save_shown_page.setEnabled(not self.runner.busy and self.settings.valid)
        self.navigation.load_images(frame.images, page_size=frame.page_size,
                                    preview_pixels=(frame.pixmap.width(), frame.pixmap.height()))
        self._regions_available = frame.matches_regions(state)
        self._region_boxes = list(frame.regions) if self._regions_available else []
        self._region_styles = frame.region_styles if self._regions_available else ()
        self.viewer.set_regions(self._region_boxes if state.show_regions else [], self._region_styles)
        self._displayed_page = state.page
        profile = self.project.profiles[self.project.assignments[state.page]]
        mode = "Original" if state.original else "Processed"
        suffix = " (cached)" if cached else ""
        self.status.setText(f"{mode} page {state.page + 1} / {self.project.page_count} - {profile.name}{suffix}")

    def _binarize(self) -> None:
        """Run from the original input and retain the previous result until success."""
        if self.project is None or self.runner.busy or not self.settings.commit_pending():
            return
        try:
            workspace = TemporaryDirectory(prefix="pdf-binarizer-")
        except OSError as exc:
            self._error(f"Cannot create a working directory: {exc}")
            return
        self.preview_timer.stop()
        self._pending_workspace = workspace
        self._operation = Operation.BINARIZE
        self.status.setText("Binarizing PDF...")
        self.runner.start({"operation": self._operation.value, "path": str(self.project.source),
                           "project": self.project.to_data(), "password": self.password,
                           "output": str(Path(workspace.name) / "result.pdf")})

    def _export(self, one_page: bool = False) -> None:
        """Save a completed draft, or explicitly export the displayed page alone."""
        if self.project is None or self.runner.busy:
            return
        if one_page:
            if not self.settings.commit_pending():
                return
        elif self.draft is None:
            return
        elif self._settings_changed_since_run:
            buttons = QtWidgets.QMessageBox.StandardButton
            if QtWidgets.QMessageBox.question(self, "Save previous result?",
                    "Settings have changed. Save the last completed PDF without these changes?",
                    buttons.Save | buttons.Cancel, buttons.Cancel) != buttons.Save:
                return
        self.preview_timer.stop()
        suffix = f"preview_p{self.project.current_page + 1}" if one_page else "binarized"
        try:
            choice = choose_pdf_output(self, self.project.source, suffix, single_page=one_page,
                                       can_replace_source=lambda: not (one_page and self.dirty))
        except OSError as exc:
            self._error(str(exc))
            return
        if choice is None:
            return
        output, overwrite = choice
        self._operation = Operation.EXPORT_PAGE if one_page else Operation.SAVE
        request: dict[str, Json] = {"operation": self._operation.value, "path": str(self.project.source),
                                    "output": str(output), "overwrite": overwrite}
        if one_page:
            request.update(project=self.project.to_data(), password=self.password)
        else:
            request.update(draft=str(self.draft), source_stamp=self._draft_stamp)
        self.status.setText("Saving PDF...")
        self.runner.start(request)

    def _completed(self, message: dict[str, Json]) -> None:
        operation = self._operation
        self._operation = Operation.NONE
        kind = message.get("kind")
        if operation == Operation.BINARIZE and kind != "binarized" and self._pending_workspace is not None:
            self._pending_workspace.cleanup()
            self._pending_workspace = None
        if self._close_after_job:
            self._close_after_job = False
            if kind == "cancelled":
                self.close()
                return
            QtCore.QTimer.singleShot(0, self.close)
        if kind == "opened":
            self._adopt(message)
        elif kind == "preview" and self.project is not None:
            try:
                state = self._inflight_preview
                stale = message.get("revision") != self._preview_revision
                if stale:
                    # A short Space press may finish processing after the user has released it.
                    current = PreviewState.from_project(self._preview_project())
                    if state is None or state.original or replace(state, original=True) != current:
                        self._resume_preview()
                        return
                if state is None or int(cast(int, message["page"])) != state.page:
                    raise ValueError("The preview worker returned an unexpected page.")
                if message.get("pixel_buffer"):
                    pixmap = self.preview_buffer.read_frame(message)
                else:
                    pixmap = pixmap_from_png(base64.b64decode(str(message["png"])))
                boxes = tuple(cast(Rectangle, tuple(float(value) for value in row))
                              for row in cast(list[list[float]], message.get("regions", [])))

                def images(key: str) -> tuple[ImageElement, ...]:
                    return tuple(ImageElement.from_data(row) for row in
                                 cast(list[dict[str, object]], message.get(key, [])))

                page_size = tuple(float(value) for value in cast(list[float], message["page_size"]))
                if len(page_size) != 2 or any(value <= 0 for value in page_size):
                    raise ValueError("The preview worker returned an invalid page size.")
                frame = PreviewFrame(state, pixmap, boxes, bool(message.get("regions_available", False)),
                                     images("images"), cast(tuple[float, float], page_size), images("original_images"),
                                     tuple(RegionStyle(str(color), str(label), bool(dashed))
                                           for color, label, dashed in cast(list[list[object]],
                                                                            message.get("region_styles", []))))
                self.preview_cache.put(frame)
                self._inflight_preview = None
                if not stale:
                    self._display_preview(frame)
            except (ValueError, KeyError) as exc:
                self._error(str(exc))
        elif kind == "binarized":
            self._clear_draft()
            self._workspace, self._pending_workspace = self._pending_workspace, None
            self.draft = Path(str(message["path"]))
            self._draft_stamp = str(message["source_stamp"])
            self._set_dirty(True)
            before = int(cast(int, message["before_bytes"]))
            after = int(cast(int, message["after_bytes"]))
            self.status.setText(f"Binarization complete. Ready to save ({Console.format_size(after)}).")
            self._refresh_enabled()
            show_pdf_completion(
                self, "Binarization complete",
                f"{_size_summary(before, after)}\n\nSelect Save PDF… to choose a destination.")
        elif kind == "exported":
            if operation == Operation.SAVE:
                self._set_dirty(False)
            path = str(message["path"])
            self.status.setText(f"PDF saved: {path}")
            summary = ""
            if message.get("one_page"):
                summary = _size_summary(cast(int, message["before_bytes"]), cast(int, message["after_bytes"]))
                summary += "\nBefore includes the whole source PDF. After covers this page only."
            if message.get("review_error"):
                summary = f"{summary}\n\nCould not save region review files: {message['review_error']}".lstrip()
            open_path = show_pdf_output(self, Path(path), summary)
            if message.get("one_page") and self.open_saved_preview.isChecked() and not open_path:
                QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))
            if message.get("source_replaced"):
                self._reload_source(Path(path))
        elif kind == "cancelled":
            self.status.setText("Conversion cancelled." if operation == Operation.BINARIZE else "Save cancelled.")
        elif kind == "error":
            if (operation == Operation.PREVIEW and self.project is not None
                    and self._inflight_preview != PreviewState.from_project(self._preview_project())):
                self._inflight_preview = None
                self._resume_preview()
                return
            if operation == Operation.INSPECT and message.get("code") == "password":
                password = ask_pdf_password(self, retry=bool(self._pending_password))
                if password is not None:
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
        """Stop active work before discarding any unsaved whole-document result."""
        self.preview_timer.stop()
        if self.runner.busy:
            event.ignore()
            choice = QtWidgets.QMessageBox.question(self, "Task running", "Close after the current task stops?",
                QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No)
            if choice == QtWidgets.QMessageBox.StandardButton.Yes:
                if self.runner.busy:
                    self._close_after_job = True
                    self.runner.stop()
                else:
                    QtCore.QTimer.singleShot(0, self.close)
            return
        if not self._confirm_discard():
            self._resume_preview()
            event.ignore()
            return
        self._clear_draft()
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
