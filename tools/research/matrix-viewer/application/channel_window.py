"""Shared channel-view controller for matrix workspaces and independent comparison windows."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import cast

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from utils.qt_button_icons import ButtonIcon
from .app import DEFAULT_MAX_EDGE, PLY_EXPORT_HINT, ViewerWindow
from .channel_controls import ChannelControls
from .jobs import JobKind
from ..core.overlay_layers import build_overlay_layers
from ..core.channel_session import ChannelEdits, ChannelSession
from ..core.coordinates import AxisMap
from .context_menus import ViewMenus
from .processing_controller import ProcessingController
from ..views.channel_navigation import ChannelNavigation, ChannelView, SwitchViewState
from ..views.cursor_readings import CursorPanel
from ..dialogs.view_settings import ViewSettingsDialog
from ..dialogs.material_dialog import MaterialDialog
from ..core.appearance import APPEARANCE_SETTINGS, PROFILE_SIZE_SETTINGS, AppearancePage, ChannelAppearance
from .view_scaling import Axis, ViewScaling
from ..core.data_model import (Component, Document, Frame, Selection, ViewMode,
                               image_channel_selection, prepare_frame, select_image_member)
from ..processing.complex_merge import MergeInput
from ..processing.conversion_batch import ConversionSource
from ..dialogs.export_dialog import ComplexExportChoice, choose_complex_export, sync_export_choices
from ..formats.exporting import ExportFormat, ExportLayout, ExportOptions, ExportSnapshot, ExportTarget
from ..formats.excel_io import serialize_excel
from ..dialogs.figure_dialog import FigureExportDialog
from ..views.figure_export import FigureSource, FigureView, figure_stem, plot_source, surface_source
from .view_extrema import ViewExtrema
from ..views.plot_support import pyside_graphics_view
from ..views.qt_widgets import NoWheelComboBox
from ..views.raw_view import DEFAULT_COLUMN_WIDTH
from ..core.render_style import ImageStyle, SurfaceColoring
from ..views.surface_view import ProfileStyle
from ..core.workspace import (AUTO_HEIGHT_FRACTION, Alignment, MatrixEntry, PlotPresentation,
                              RenderLayer, Setting, active_channel, channel_choices, collection_name, coordinate_bounds,
                              family, overlay_auto_height, profile_series)
from ..formats.workspace_export import (ExportScope, default_stem, mat_variable_names,
                               prepare_displayed_export, serialize_displayed_mat)
from ..forms.ui_overlay_colors import Ui_OverlayColors
from ..forms.ui_workspace_actions import Ui_WorkspaceActions

PROFILE_SETTINGS: tuple[str, ...] = ("jump_mode", "jump_threshold", "curve_style", "curve_color", "profile_point_size",
                                    "profile_line_width", "profile_line_style", "profile_dash_scale", "profile_point_shape")


@dataclass(frozen=True)
class PreparedEntry:
    """One worker result, guarded by a per-entry revision token."""

    uid: int
    revision: int
    frame: Frame | None
    error: str = ""
    document: Document | None = None
    selection: Selection | None = None


class ChannelWindow(ViewerWindow):
    """Display session-owned channels using an independent ViewerPanel and local tools."""

    derived_matrix = QtCore.Signal(object, object, str)
    derived_batch = QtCore.Signal(object)
    comparison_only = True

    def __init__(self, max_edge: int | None = None, initial_mode: str | None = None,
                 initial_channel_axis: int | None = None) -> None:
        self.session = ChannelSession()
        self.navigation = ChannelNavigation()
        self._view_override: MatrixEntry | None = None
        self._restoring = False
        self._painting_active = False
        self._rendering = False
        self._workspace_ready = False
        self._profile_uses_overlay = False
        self._overlay_coloring = SurfaceColoring.SCALAR
        self._render_layers: tuple[RenderLayer, ...] = ()
        self._preparing: dict[int, int] = {}
        self._preparation_jobs: dict[int, tuple[tuple[int, int], ...]] = {}
        self._single_render_key: tuple[int, int] | None = None
        self._loading_channel_uid: int | None = None
        self.appearance_locks: dict[AppearancePage, QtWidgets.QCheckBox] = {}
        super().__init__(DEFAULT_MAX_EDGE if max_edge is None else max_edge, initial_mode, initial_channel_axis)
        self.overlay_profile.settings_changed.connect(self._profile_settings_changed)
        self.channel_controls = ChannelControls(self)
        self._defaults = self._read_settings()
        self._restore_plot_ranges = False
        self._default_presentation = self._read_presentation()
        self._appearance = ChannelAppearance(self._defaults)
        for page in APPEARANCE_SETTINGS:
            label = ("Lock colors across matrices (single matrix mode)" if page == AppearancePage.COLORS else
                     "Lock value marker appearance across matrices" if page == AppearancePage.MARKERS else
                     "Lock appearance across matrices")
            lock = QtWidgets.QCheckBox(label)
            lock.setChecked(True)
            lock.setToolTip("Keep line color, coloring coordinate, colormap and value-marker colors across matrices/channels in single matrix mode. "
                            "Multiple matrices always use their own colors. Color range and native RGB channel colors are unchanged."
                            if page == AppearancePage.COLORS else
                            "Keep 1D rendering, line pattern, point shape and sizes across matrices in single mode. "
                            "Multiple mode always shares line width/point size; other styles belong to the selected matrix/channel."
                            if page == AppearancePage.SIGNAL else
                            "Keep rendering styles and sizes when switching matrices/channels. Ranges and data settings are excluded. "
                            "Unlock to restore saved per-matrix appearance. Colors and shared value markers have separate locks.")
            self.appearance_locks[page] = lock
            lock.toggled.connect(partial(self._appearance_lock_changed, page))
        for name in tuple(self._defaults):
            if name.startswith("crop_"):
                self._defaults.pop(name)
        self.processing = ProcessingController(self)
        self._build_workspace()
        self.raw_view.hex_checkbox.toggled.connect(self._raw_style_changed)
        self.raw_view.column_width.valueChanged.connect(self._raw_style_changed)
        self.export_scope = NoWheelComboBox()
        for scope in ExportScope:
            self.export_scope.addItem(scope.value, scope.value)
        self.export_form.insertRow(0, "Scope", self.export_scope)
        self.export_scope.currentIndexChanged.connect(self._export_scope_changed)
        self.figure_export_button = QtWidgets.QPushButton("Export figure…")
        ButtonIcon.SAVE_AS.apply_to(self.figure_export_button)
        self.figure_export_button.setToolTip("Save the current plot/camera, including visible overlays, as an image.")
        self.figure_export_button.clicked.connect(self._export_figure)
        self.export_form.addRow(self.figure_export_button)
        self._workspace_ready = True
        self.scaling = ViewScaling(self)
        self.context_menus = self._create_menus()
        self.view_settings = ViewSettingsDialog(self)
        for button in (self.material_properties_button, self.model_properties_button):
            ButtonIcon.EDIT.apply_to(button)
            button.clicked.connect(self._choose_material_properties)
        tab_actions = QtWidgets.QToolBar()
        ui = Ui_WorkspaceActions()
        ui.setupUi(tab_actions)
        self.view_settings_button = ui.view_settings_button
        self.view_settings_button.triggered.connect(self.view_settings.show_current)
        self.profile_fit_button = ui.profile_fit_button
        self.profile_fit_button.triggered.connect(
            lambda: (self.overlay_profile if self._profile_uses_overlay else self.profile_view).reset_view())
        self.extrema_button = ui.extrema_button
        self.tab_actions_separator = ui.tab_actions_separator
        self.color_lock_button = ui.color_lock_button
        self.color_lock_button.setChecked(self.color_range_lock.isChecked())
        self.color_lock_button.setToolTip(self.color_range_lock.toolTip())
        self.color_lock_button.toggled.connect(self.color_range_lock.setChecked)
        self.color_range_lock.toggled.connect(self.color_lock_button.setChecked)
        self.profile_y_lock_button = ui.profile_y_lock_button
        for button in (self.profile_y_lock_button, self.profile_view.y_lock_button, self.overlay_profile.y_lock_button):
            button.setCheckable(True)
            button.setToolTip(self.view_settings.y_lock.toolTip())
            button.toggled.connect(self.scaling.set_y_range_lock)
        self.spatial_fit_button = ui.spatial_fit_button
        self.spatial_fit_button.triggered.connect(lambda: self.scaling.fit_view(
            FigureView.SURFACE if self.tabs.currentIndex() == 1 else FigureView.IMAGE))
        self.tabs.setCornerWidget(tab_actions, QtCore.Qt.Corner.TopRightCorner)
        self.context_menus.bind_toolbar(tab_actions, ui.canvas_menu, self.tabs)
        self.view_extrema = ViewExtrema(self)
        self.tabs.currentChanged.connect(self.view_settings.refresh)
        for profile in (self.profile_view, self.overlay_profile):
            self.context_menus.bind_toolbar(profile.tab_actions, profile.canvas_menu, profile.tabs)
            profile.settings_button.triggered.connect(self.view_settings.show_profile)
        self.view_settings.refresh()
        self.tabs.tabBar().setFocus()
        self._theme_changed()

    @property
    def entries(self) -> list[MatrixEntry]:
        return self.session.entries

    @property
    def active_uid(self) -> int | None:
        return self.session.active_uid

    @property
    def reference_uid(self) -> int | None:
        return self.session.reference_uid

    def _entry(self, uid: int | None = None) -> MatrixEntry | None:
        if uid is None and self._view_override is not None:
            return self._view_override
        return self.session.entry(uid)

    @contextmanager
    def _single_view_context(self) -> Iterator[None]:
        """Render the checked source while retaining an unchecked editing target.

        Temporarily supplies the existing single-view renderer with its source
        and settings. Signals are blocked by _restore_settings; editing controls
        are restored before Qt paints, while curve controls belong to the view.
        """
        shown = next((entry for entry in self.entries if entry.visible), None)
        edited = self._entry()
        if (not self._workspace_ready or self._view_override is not None or self._overlay()
                or shown is None or shown is edited or shown.frame is None or edited is None):
            yield
            return
        saved = self.document, self.frame, self.frame_selection, self._restoring
        editing_settings = self._read_settings()
        self._store_visible_profile_settings()
        self._view_override = shown
        self._restoring = True
        try:
            self.document, self.frame, self.frame_selection = shown.document, shown.frame, shown.selection
            self._restore_settings(shown)
            yield
        finally:
            self.document, self.frame, self.frame_selection, restoring = saved
            self._restore_settings(replace(edited, settings=editing_settings), restore_views=False)
            self._view_override = None
            self._restoring = restoring

    def _overlay(self) -> bool:
        return self._workspace_ready and self.session.is_overlay()

    def _groups(self) -> dict[int, list[MatrixEntry]]:
        return self.session.groups()

    def _read_profile_settings(self) -> dict[str, Setting]:
        profile = self.overlay_profile if self._profile_uses_overlay else self.profile_view
        return self.channel_controls.read_profile(profile)

    def _read_presentation(self) -> PlotPresentation:
        profile = self.overlay_profile if self._profile_uses_overlay else self.profile_view
        return self.channel_controls.read_presentation(profile)

    def _switch_presentation(self, entry: MatrixEntry | None, overlay: bool) -> None:
        """Bind shared plot controls to their next owner before rendering its frame."""
        uid = entry.uid if entry is not None else None
        if uid == self.session.presentation_uid:
            return
        previous = self.session.entry(self.session.presentation_uid) if self.session.presentation_uid is not None else None
        if previous is not None and not self._restore_plot_ranges:
            self.scaling.capture_manual_ranges(previous)
        state = self.session.switch_presentation(entry, self._read_presentation(), self._default_presentation)
        if entry is not None and entry.presentation is None:
            topology = entry.document.topology
            if topology is not None and topology.edge_colors is not None:
                # A colored CAD curve should already be visible on the first switch to Glossy.
                state = replace(state, mesh_lines=(state.mesh_lines[0], True))
        self._restore_plot_ranges = entry is not None and bool(entry.manual_ranges)
        profile = self.overlay_profile if overlay else self.profile_view
        self.channel_controls.apply_presentation(state, profile, y_locked=self.scaling.y_range_lock)

    def _checked_appearance_pages(self) -> set[AppearancePage]:
        return {page for page, lock in self.appearance_locks.items() if lock.isChecked()}

    def _remember_locked_appearance(self) -> None:
        if not self._restoring and self.appearance_locks:
            self._appearance.capture(self._live_settings(), self._checked_appearance_pages())

    def _effective_settings(self, entry: MatrixEntry) -> dict[str, Setting]:
        return self._appearance.effective(entry.settings, self._checked_appearance_pages())

    def _appearance_lock_changed(self, page: AppearancePage, enabled: bool) -> None:
        """Start sharing current styles, or restore saved styles without refitting."""
        settings = self._live_settings()
        if not self._restoring:
            self._appearance.capture(settings, self._checked_appearance_pages())
        if enabled:
            values = {name: settings[name] for name in APPEARANCE_SETTINGS[page]}
            self._appearance.values.update(values)
            entry = self._entry()
            if entry is not None:
                entry.settings.update(values)
        entry = self._entry()
        if entry is not None:
            # Save non-appearance settings/colors before restoring stored styles.
            self._store_entry_for_appearance_toggle(entry, page, settings)
            self._restoring = True
            try:
                self._restore_settings(entry, restore_views=entry.visible or self._overlay())
            finally:
                self._restoring = False
            self._single_render_key = None
            self._render_workspace()

    def _store_entry_for_appearance_toggle(self, entry: MatrixEntry, page: AppearancePage,
                                          settings: dict[str, Setting]) -> None:
        """Retain unsaved controls while excluding shared/toggled appearance keys."""
        excluded = self._appearance.active_keys(self._checked_appearance_pages())
        excluded.update(APPEARANCE_SETTINGS[page])
        if not self._appearance.single:
            excluded.update(PROFILE_SIZE_SETTINGS)
        entry.settings.update({name: value for name, value in settings.items() if name not in excluded})

    def _store_visible_profile_settings(self, live: dict[str, Setting] | None = None) -> None:
        """Keep curve settings with the checked source while editing a hidden one."""
        entry = self._entry()
        if entry is not None and not entry.visible and not self._overlay():
            shown = next((member for member in self.entries if member.visible), None)
            if shown is not None and self.navigation.last_displayed is not None and shown.uid == self.navigation.last_displayed[0]:
                profile = live if live is not None else self._read_profile_settings()
                shared = self._appearance.active_keys(self._checked_appearance_pages())
                shown.settings.update({key: profile[key] for key in PROFILE_SETTINGS if key not in shared})

    def _live_settings(self) -> dict[str, Setting]:
        profile = self.overlay_profile if self._profile_uses_overlay else self.profile_view
        return self.channel_controls.read_settings(profile)

    def _read_settings(self) -> dict[str, Setting]:
        return self._settings_for_editor(self._live_settings(), self._entry())

    def _settings_for_editor(self, settings: dict[str, Setting], entry: MatrixEntry | None) -> dict[str, Setting]:
        """Assign the visible curve settings to the correct owner when editing a hidden channel."""
        if self._workspace_ready and not self._overlay() and entry is not None and not entry.visible:
            for name in PROFILE_SETTINGS:
                settings[name] = entry.settings.get(name, settings[name])
        return settings

    def _store_entry(self, *, apply_limits: bool = False) -> None:
        entry = self._entry()
        if entry is not None and (edits := self._read_edits(entry, apply_limits=apply_limits)) is not None:
            self.session.save(entry, edits)

    def _read_edits(self, entry: MatrixEntry, *, apply_limits: bool = False) -> ChannelEdits | None:
        if self._restoring or entry.uid == self._loading_channel_uid or not entry.channel_loaded:
            return None
        live = self._live_settings()
        checked = self._checked_appearance_pages()
        self._store_visible_profile_settings(live)
        self._appearance.capture(live, checked)
        settings = self._settings_for_editor(live, entry)
        saved = self._appearance.retained(settings, entry.settings, self._defaults, checked)
        try:
            selection = self._selection()
        except ValueError:
            selection = None
        limits = None
        if selection is not None and (apply_limits or self._rebuild.isActive()):
            try:
                limits = self._value_limits(selection)
            except ValueError:
                pass  # The current field is a draft. Keep the last applied bounds.
        return ChannelEdits(saved, self._crop, selection, limits)

    def _restore_settings(self, entry: MatrixEntry, *, restore_views: bool = True) -> None:
        self.channel_controls.apply_settings(self._effective_settings(entry), entry.selection.mode, restore_views=restore_views)

    def _current_channel_view(self) -> ChannelView:
        profile = self.overlay_profile if self._profile_uses_overlay else self.profile_view
        return self.right_panel.capture_navigation(profile, surface_reset=self._surface_reset)

    def _restore_switch_view(self, state: SwitchViewState, keep_camera: bool) -> None:
        self.right_panel.restore_navigation(state, keep_camera=keep_camera, parallel=self.parallel.isChecked())
        if keep_camera:
            self._surface_reset = False

    def _activate(self, entry: MatrixEntry, *, exclusive: bool = False, edits_saved: bool = False) -> None:
        previous = self._entry()
        edits = self._read_edits(previous) if previous is not None and not edits_saved else None
        entry = self.session.activate(entry, edits=edits, exclusive=exclusive,
                                      invalidate_previous=self._rebuild.isActive() or not self._export_ready)
        self.navigation.begin(entry, self._current_channel_view, presentation_uid=self.session.presentation_uid,
                              remember_previous=not self.comparison_only,
                              keep_same_shape=not self.session.multiple and self.keep_same_shape_view.isChecked())
        self._rebuild.stop()
        self._latest[JobKind.FRAME] = -1
        self._latest[JobKind.LOAD] = -1
        self._loading_channel_uid = None
        if entry.document.image_source is not None and entry.image_key is not None and entry.document.key != entry.image_key:
            self._loading_channel_uid = entry.uid
            self.document, self.frame, self.frame_selection = entry.document, None, None
            self.controls.setEnabled(False)
            self.raw_view.clear(f"Loading {entry.channel_label}…")
            self._refresh_list()
            self._render_workspace(reset=entry.visible)
            self._submit(JobKind.LOAD, partial(select_image_member, entry.document, entry.image_key))
            self._prepare_missing()
            return
        self._restoring = True
        try:
            self._install_document(entry.document, entry.selection)
            if not entry.visible or self.navigation.pending is not None:
                self._reset_pending = False
            self._restore_settings(entry, restore_views=entry.visible or self._overlay())
            self._crop = entry.crop
            self.frame, self.frame_selection = entry.frame, entry.selection
            self._sync_source_selectors(entry.selection.component)
            self._update_matrix_info()
            self._sync_alignment()
        finally:
            self._restoring = False
        self._refresh_list()
        if entry.frame is not None:
            self._show_frame(self._reset_pending)
            self._reset_pending = False
        else:
            self._request_frame()
            self._render_workspace(reset=entry.visible)
        self._prepare_missing()

    def _update_matrix_info(self) -> None:
        entry = self._entry()
        if entry is None:
            self.info.setText("No data loaded")
            self.info.setToolTip("")
            return
        document = entry.document
        summary = f"{document.array.shape} · {document.array.dtype} · {document.array.nbytes / 1024**2:,.3f} MiB"
        if document.is_complex:
            summary = f"Complex matrix · Display: {active_channel(entry).label}\n{summary}"
        elif document.is_text:
            summary = f"String array · Raw data only\n{summary}"
        source = document.image_source
        if source is not None:
            summary = f"{summary}\n{source.layout} · {source.metadata.depth}"
        self.info.setText(summary)
        detail = f"{entry.source_label}\n{document.path}\nDisplay: {active_channel(entry).label}\nIndices start at 0."
        if document.transform is not None:
            detail = f"{detail}\n\n{document.transform.description}"
        if document.laplace is not None:
            detail = f"{detail}\n\n{document.laplace.description}"
        if document.is_complex:
            detail = f"{detail}\nComplex source: full real + imaginary values available for export."
        if document.complex_provenance:
            detail = f"{detail}\n\n{document.complex_provenance}"
        if document.conversion_provenance:
            detail = f"{detail}\n\n{document.conversion_provenance}"
        if document.import_provenance:
            detail = f"{detail}\n\n{document.import_provenance}"
        self.info.setToolTip(detail)

    def _refresh_control_visibility(self) -> None:
        super()._refresh_control_visibility()
        if self._workspace_ready:
            self.axes_form.setRowVisible(self.channel, False)
        if hasattr(self, "view_settings"):
            self.view_settings.refresh()

    def _sync_alignment(self) -> None:
        entry = self._entry()
        if entry is None:
            return
        with QtCore.QSignalBlocker(self.alignment_x), QtCore.QSignalBlocker(self.alignment_y), QtCore.QSignalBlocker(self.alignment_z), QtCore.QSignalBlocker(self.layer_opacity):
            self.alignment_x.setCurrentIndex(self.alignment_x.findData(entry.align_x.value))
            self.alignment_y.setCurrentIndex(self.alignment_y.findData(entry.align_y.value))
            self.alignment_z.setCurrentIndex(self.alignment_z.findData(entry.align_z.value))
            self.layer_opacity.setValue(entry.opacity)
        self.alignment_x.setEnabled(entry.uid != self.reference_uid)
        self.alignment_y.setEnabled(entry.uid != self.reference_uid and family(entry.selection.mode) != ViewMode.SIGNAL)
        spatial = family(entry.selection.mode) != ViewMode.SIGNAL
        self.alignment_z.setEnabled(entry.uid != self.reference_uid and spatial)
        form = self.alignment_box.layout()
        if isinstance(form, QtWidgets.QFormLayout):
            form.setRowVisible(self.alignment_z, spatial)
        self._set_color_icon(self.layer_color, QtGui.QColor(entry.color))

    def _show_only(self, entry: MatrixEntry) -> None:
        if entry.uid != self.active_uid:
            self._activate(entry, exclusive=True)
            return
        self._store_entry()
        self.session.show_only(entry)
        self._refresh_list()
        self._render_workspace(reset=True)

    def _compatible(self, entry: MatrixEntry) -> str | None:
        return self.session.compatibility_error(entry)

    def _set_entry_visible(self, entry: MatrixEntry, checked: bool) -> None:
        """Apply a checkbox/menu visibility change with the same overlay validation."""
        if checked and not self.session.multiple:
            self._show_only(entry)
            return
        problem = self.session.set_checked(entry, checked)
        if problem:
            QtWidgets.QMessageBox.warning(self, "Incompatible overlay", problem)
        if entry.visible and entry.uid != self.active_uid:
            self._activate(entry)
            return
        self._refresh_list()
        self._prepare_missing()
        self._render_workspace(reset=True)

    def _choose_layer_color(self) -> None:
        entry = self._entry()
        if entry is None:
            return
        self._choose_entry_color(entry.uid)

    def _choose_entry_color(self, uid: int, checked: bool = False) -> None:
        entry = self._entry(uid)
        if entry is None:
            return
        chosen = QtWidgets.QColorDialog.getColor(QtGui.QColor(entry.color), self, f"Overlay color — {entry.label}")
        if chosen.isValid():
            entry.color = chosen.name()
            self._sync_alignment()
            self._refresh_list()
            self._render_workspace()

    def _alignment_changed(self) -> None:
        if self._restoring:
            return
        entry = self._entry()
        if entry is not None:
            entry.align_x = Alignment(self.alignment_x.currentData())
            entry.align_y = Alignment(self.alignment_y.currentData())
            entry.align_z = Alignment(self.alignment_z.currentData())
            entry.opacity = self.layer_opacity.value()
            self._render_workspace(reset=True)

    def _reference_changed(self) -> None:
        uid = self.reference.currentData()
        entry = self._entry(int(uid)) if uid is not None else None
        visible = next((item for item in self.entries if item.visible), None)
        if entry is not None and visible is not None and (family(entry.selection.mode) != family(visible.selection.mode)
                                                          or not self.session.same_domain(entry, visible)):
            QtWidgets.QMessageBox.warning(self, "Incompatible reference", "The alignment reference must have the same interpreted type as the displayed matrices.")
            self._refresh_list()
            return
        self.session.reference_uid = entry.uid if entry else None
        self._sync_alignment()
        self._prepare_missing()
        self._render_workspace(reset=True)

    def _conversion_sources(self, targets: tuple[MatrixEntry, ...]) -> tuple[ConversionSource, ...]:
        """Snapshot highlighted channels and their source-relative slices without rendering them."""
        overlay = self._overlay()
        live_row = self.profile_direction.currentIndex() == 0
        overlay_indices = ({s.layer.uid: s.index for s in self.overlay_profile._series}
                           if overlay and self._profile_selected else {})
        sources: list[ConversionSource] = []
        for entry in targets:
            if overlay and entry.visible:
                row, index = live_row, overlay_indices.get(entry.uid)
            elif self.session.presentation_uid == entry.uid:
                row, index = live_row, self._export_profile_index() if self._profile_selected else None
            else:
                state = entry.presentation or self._default_presentation
                row, index = state.slice_direction == 0, state.slice_index if state.slice_selected else None
            sources.append(ConversionSource(entry.matrix_uid or entry.uid, entry.label, active_channel(entry).label,
                                            entry.document, entry.selection, entry.crop, entry.limits, entry.image_key, row, index))
        return tuple(sources)

    def _document_loaded(self, document: Document) -> None:
        entry = self._entry()
        if entry is not None:
            entry.document = document
            entry.image_key = document.key if document.image_source is not None else None
            entry.selection = image_channel_selection(document, entry.selection)
            entry.frame = None
            entry.revision += 1
            self._loading_channel_uid = None
            self._restoring = True
            try:
                self._activate(entry)
            finally:
                self._restoring = False
            return
        super()._document_loaded(document)
        self._update_matrix_info()

    def _request_frame(self) -> None:
        if self._restoring:
            return
        self._store_entry(apply_limits=True)
        entry = self._entry()
        if entry is not None:
            entry.revision += 1
            problem = self._compatible(entry) if self._overlay() and entry.visible else None
            if problem:
                entry.visible = False
                QtWidgets.QMessageBox.warning(self, "Incompatible overlay", problem)
        super()._request_frame()
        self._prepare_missing()

    def _mode_changed(self) -> None:
        entry = self._entry()
        component = entry.selection.component if entry is not None else Component.REAL
        super()._mode_changed()
        if entry is not None and np.iscomplexobj(entry.document.array):
            with QtCore.QSignalBlocker(self.display_channel):
                self.display_channel.setCurrentIndex(self.display_channel.findData(component.value))

    def _schedule_frame(self) -> None:
        if not self._restoring:
            super()._schedule_frame()

    def _prepare_missing(self) -> None:
        requested = [(entry.uid, entry.revision, entry.document, entry.selection, entry.image_key, entry.limits, entry.crop,
                      int(entry.settings.get("max_edge", self._defaults["max_edge"])),
                      int(entry.settings.get("max_points", self._defaults["max_points"])))
                     for entry in self.entries if entry.uid != self.active_uid and entry.frame is None
                     and self._preparing.get(entry.uid) != entry.revision
                     and (entry.visible or entry.uid == self.reference_uid)]
        if not requested:
            return

        def prepare() -> tuple[PreparedEntry, ...]:
            results: list[PreparedEntry] = []
            for uid, revision, document, selection, image_key, limits, crop, edge, points in requested:
                try:
                    if image_key is not None and document.key != image_key:
                        document = select_image_member(document, image_key)
                        selection = image_channel_selection(document, selection)
                    frame = prepare_frame(document, selection, limits, edge if selection.mode == ViewMode.MATRIX else 0, crop, max_points=points)
                    results.append(PreparedEntry(uid, revision, frame, document=document, selection=selection))
                except (ValueError, MemoryError) as exc:
                    results.append(PreparedEntry(uid, revision, None, str(exc)))
            return tuple(results)

        for uid, revision, *_ in requested:
            self._preparing[uid] = revision
        self._submit(JobKind.OVERLAY_FRAMES, prepare)
        self._preparation_jobs[self._serial] = tuple((item[0], item[1]) for item in requested)

    def _finish_preparation(self, number: int) -> None:
        for uid, revision in self._preparation_jobs.pop(number, ()):
            if self._preparing.get(uid) == revision:
                self._preparing.pop(uid)

    def _show_frame(self, reset: bool) -> None:
        entry = self._entry()
        if entry is not None and self.frame is not None and self.frame_selection is not None:
            entry.frame, entry.selection = self.frame, self.frame_selection
            self._store_entry()
        self._export_ready = self.frame is not None
        self._sync_frame_controls()
        self._single_render_key = None
        if self._workspace_ready:
            self._refresh_list()
            self._render_workspace(reset and (entry is None or entry.visible))

    def _raw_style_changed(self) -> None:
        """Remember table formatting for the selected channel."""
        entry = self._entry(self.active_uid)
        if entry is not None and entry.frame is not None and self.raw_view.frame is entry.frame:
            entry.raw_column_width = self.raw_view.column_width.value()
            entry.raw_hexadecimal = self.raw_view.hex_checkbox.isChecked()

    def _sync_raw_view(self) -> None:
        """Use the same channel as the workspace tree, even during overlay rendering."""
        if self._view_override is not None:
            return
        entry = self._entry()
        if entry is None or not entry.visible or entry.frame is None:
            message = (f"Hidden: {entry.channel_label}. Check this channel to view its raw data."
                       if entry is not None and not entry.visible else
                       f"Loading raw data: {entry.channel_label}…" if entry is not None else "No data loaded")
            self.raw_view.clear(message)
            return
        if self.raw_view.frame is not entry.frame:
            labels = entry.document.csv_headers if entry.selection.x_axis == 1 else ()
            width, hexadecimal = entry.raw_column_width, entry.raw_hexadecimal
            self.raw_view.set_frame(entry.frame, labels, document=entry.document, source_name=entry.channel_label)
            self.raw_view.column_width.setValue(width or DEFAULT_COLUMN_WIDTH)
            self.raw_view.hex_checkbox.setChecked(hexadecimal and self.raw_view.model.hex_available)
        else:
            self.raw_view.set_source_name(entry.channel_label)

    def _clear_views(self) -> None:
        self.cursor_panel.clear_samples()
        if self.navigation.pending is None:
            self.navigation.last_displayed = None
        self._render_layers = ()
        self._single_render_key = None
        self._surface_dirty = True
        self.image_view.set_layers(())
        self.image_view.set_profile(True, None)
        self.surface_view.set_layers(())
        self.profile_view.clear_selection()
        self.overlay_profile.clear_selection()
        self.profile_controls.setEnabled(False)
        self._sync_raw_view()
        self._sync_export_controls()
        self.view_settings.refresh()

    def _set_view_layout(self, mode: ViewMode) -> None:
        if not (self._overlay() and self._painting_active):
            super()._set_view_layout(mode)
            if self._workspace_ready:
                self.cursor_panel.set_spatial(mode in (ViewMode.MATRIX, ViewMode.POINTS))

    def _sync_frame_controls(self) -> None:
        if self._view_override is None:
            super()._sync_frame_controls()

    def _show_signal_tab(self) -> None:
        super()._show_signal_tab()
        if self._overlay() and self.tabs.currentIndex() in (0, 1):
            self.overlay_profile.tabs.setCurrentIndex(self.tabs.currentIndex())

    def _make_layers(self) -> tuple[RenderLayer, ...]:
        visible = [entry for entry in self.entries if entry.visible and entry.frame is not None]
        if not visible:
            return ()
        reference = self._entry(self.reference_uid)
        if reference is None or (family(reference.selection.mode) != family(visible[0].selection.mode)
                                  or not self.session.same_domain(reference, visible[0])):
            reference = visible[0]
            self.session.reference_uid = reference.uid
            self._refresh_list()
            self._sync_alignment()
        checked = self._checked_appearance_pages()
        styled = [replace(entry, settings=self._appearance.effective(entry.settings, checked)) for entry in visible]
        return build_overlay_layers(styled, reference)

    def _render_workspace(self, reset: bool = False) -> None:
        if not self._workspace_ready or self._restoring or self._painting_active or self._rendering:
            return
        self._rendering = True
        try:
            overlay = self._overlay()
            shown = next((member for member in self.entries if member.visible), None)
            self._switch_presentation(None if overlay else shown, overlay)
            matrix = self._single_surface_entry()
            coloring = matrix.surface_coloring if matrix is not None else self._overlay_coloring
            if coloring == SurfaceColoring.ORIGINAL and not any(
                    item.visible and item.frame is not None and item.frame.surface is not None
                    and item.frame.surface.has_model_colors for item in self.entries):
                coloring = SurfaceColoring.SCALAR
            if self.surface_view.coloring != coloring:
                self.surface_view.set_coloring(coloring)
                self._surface_dirty = True
            self._profile_uses_overlay = overlay
            self.profile_view.setVisible(not overlay)
            self.overlay_profile.setVisible(overlay)
            if shown is None:
                self.navigation.pending = None
                self._clear_views()
                return
            if any(entry.visible and entry.document.is_text for entry in self.entries):
                self._clear_views()
                self._set_view_layout(ViewMode.RAW)
                self.profile_controls.hide()
                self.overlay_profile.hide()
                self._sync_raw_view()
                return
            if not overlay:
                self._render_layers = ()
                entry = shown
                if entry.frame is not None:
                    key = (entry.uid, id(entry.frame))
                    if self._single_render_key != key or reset:
                        self.cursor_panel.clear_samples()
                        retained = self.navigation.retained(entry.uid)
                        keep_camera = False
                        if retained is not None:
                            reset = self._reset_pending = False
                            if entry.selection.mode == ViewMode.MATRIX:
                                keep_camera = (retained.surface_z_bounds is not None
                                               and retained.surface_z_bounds == entry.frame.visible_bounds)
                                self._surface_reset = not keep_camera
                        self._painting_active = True
                        try:
                            with self._single_view_context():
                                super()._show_frame(reset)
                        finally:
                            self._painting_active = False
                        self._single_render_key = key
                        self.navigation.displayed(entry)
                        if retained is not None:
                            self._restore_switch_view(retained, keep_camera)
                            self.navigation.pending = None
                        if self._restore_plot_ranges:
                            self.scaling.restore_manual_ranges(entry)
                            self._restore_plot_ranges = False
                    if entry.selection.mode in (ViewMode.SIGNAL, ViewMode.XY):
                        self.profile_view.title.setText(entry.channel_label)
                        self.profile_view.title.setToolTip(entry.channel_label)
                else:
                    self._clear_views()
                self._sync_raw_view()
                self._sync_export_controls()
                return
            self._single_render_key = None
            layers = self._make_layers()
            changed = tuple(layer.signature for layer in layers) != tuple(layer.signature for layer in self._render_layers)
            if changed:
                self.cursor_panel.clear_samples()
            self._render_layers = layers
            selected_layer = next((layer for layer in layers if layer.uid == self.active_uid), None)
            if selected_layer is not None and self.auto_height.isChecked():
                with QtCore.QSignalBlocker(self.height_scale):
                    self.height_scale.setValue(selected_layer.height)
                self._sync_height_slider()
            if changed:
                self._surface_dirty = True
            visible = next((entry for entry in self.entries if entry.visible), None)
            mode = family(visible.selection.mode) if visible is not None else self._layout_mode or ViewMode.MATRIX
            self._set_view_layout(mode)
            self.overlay_profile.set_external_tabs(mode == ViewMode.SIGNAL)
            self.overlay_profile.set_derivative_enabled(mode != ViewMode.POINTS)
            if mode == ViewMode.SIGNAL and self.tabs.currentIndex() in (0, 1):
                self.overlay_profile.tabs.setCurrentIndex(self.tabs.currentIndex())
            self.profile_controls.setVisible(mode == ViewMode.MATRIX)
            self.profile_controls.setEnabled(mode == ViewMode.MATRIX)
            self._sync_raw_view()
            if mode == ViewMode.MATRIX:
                self.image_view.set_layers(layers, reset)
                self._configure_profile_range()
                if reset:
                    self.overlay_profile.reset_view()
            elif mode == ViewMode.SIGNAL:
                series = tuple(item for layer in layers if (item := profile_series(layer)) is not None)
                self.overlay_profile.set_series(series, reset)
            else:
                self.overlay_profile.clear_selection()
            if mode != ViewMode.SIGNAL and self.tabs.currentIndex() == 1:
                self.surface_view.set_layers(layers, reset, reference_uid=self.reference_uid)
                self._surface_dirty = False
                if mode == ViewMode.MATRIX:
                    self.surface_view.set_layer_profiles(self.profile_direction.currentIndex() == 0,
                                                        self._profile_position() if self._profile_selected else None)
            self._sync_export_controls()
        finally:
            self._rendering = False
            if hasattr(self, "view_settings"):
                self.view_settings.refresh()

    def _configure_profile_range(self) -> None:
        if not self._overlay():
            with self._single_view_context():
                super()._configure_profile_range()
            return
        if self._painting_active:
            return
        row = self.profile_direction.currentIndex() == 0
        bounds: list[tuple[float, float]] = []
        for layer in self._render_layers:
            if layer.frame.scalar.ndim != 2:
                continue
            x, y = coordinate_bounds(layer.frame)
            a, b = y if row else x
            mapping = layer.y if row else layer.x
            bounds.append((mapping.forward(a), mapping.forward(b)))
        if bounds:
            mapping = self._profile_mapping()
            low = int(np.floor(mapping.inverse(min(a for a, _ in bounds))))
            high = int(np.ceil(mapping.inverse(max(b for _, b in bounds))))
            with QtCore.QSignalBlocker(self.profile_index), QtCore.QSignalBlocker(self.profile_slider):
                self.profile_index.setRange(low, high)
                self.profile_slider.setRange(low, high)
                self.profile_slider.setValue(self.profile_index.value())
        self._update_profile()

    def _update_profile(self) -> None:
        self._sync_profile_selector()
        if not self._overlay():
            with self._single_view_context():
                entry = self._entry()
                if entry is not None and entry.visible:
                    super()._update_profile()
            return
        if self._restoring or self._painting_active:
            return
        row, position = self.profile_direction.currentIndex() == 0, self._profile_position()
        series = tuple(item for layer in self._render_layers
                       if self._profile_selected and (item := profile_series(layer, row, position)) is not None)
        self.overlay_profile.set_series(series)
        self._sync_export_controls()
        self.image_view.set_profile(row, position if self._profile_selected else None)
        if self.tabs.currentIndex() == 1 and not self._surface_dirty:
            self.surface_view.set_layer_profiles(row, position if self._profile_selected else None)

    def _set_profile_auto_y(self, enabled: bool) -> None:
        super()._set_profile_auto_y(enabled)
        if self._workspace_ready:
            self.overlay_profile.set_y_auto_range(enabled)

    def _profile_mapping(self) -> AxisMap:
        reference = (self._entry(self.reference_uid) if self._overlay() else
                     next((entry for entry in self.entries if entry.visible), None))
        if reference is None or reference.frame is None:
            return AxisMap()
        frame = reference.frame
        return frame.y_mapping if self.profile_direction.currentIndex() == 0 else frame.x_mapping

    def _profile_position(self) -> float:
        return self._profile_mapping().forward(self.profile_index.value())

    def _export_profile_index(self) -> int:
        if self._overlay():
            series = next((item for item in self.overlay_profile._series if item.layer.uid == self.active_uid), None)
            if series is not None and series.index is not None:
                return series.index
        return super()._export_profile_index()

    def _sync_export_controls(self) -> None:
        if self._view_override is not None:
            return
        if self.document is not None and self.document.is_text:
            self.export_save.setEnabled(False)
            self.export_box.setEnabled(False)
            if hasattr(self, "figure_export_button"):
                self.figure_export_button.setEnabled(False)
            return
        if not hasattr(self, "export_scope"):
            super()._sync_export_controls()
            return
        entry = self._entry()
        name = entry.opening_mode.data_name if entry is not None else "matrix"
        visible = [item for item in self.entries if item.visible]
        plural = collection_name(visible or ([entry] if entry is not None else []))
        scopes = [(ExportScope.SELECTED, f"Selected {name}")]
        if self._has_export_channels():
            scopes.append((ExportScope.CHANNEL, ExportScope.CHANNEL.value))
        scopes.append((ExportScope.VISIBLE, f"All visible {plural} (as displayed)"))
        sync_export_choices(self.export_scope, [(scope.value, label) for scope, label in scopes])
        if hasattr(self, "figure_export_button"):
            ready = any(item.frame is not None and not item.document.is_text for item in visible)
            self.figure_export_button.setEnabled(ready and not self._preparing and not self._rebuild.isActive())
        displayed = self.export_scope.currentData() == ExportScope.VISIBLE
        for field in (self.export_xy, self.export_z):
            self.export_form.setRowVisible(field, not displayed and (entry is None or entry.document.supports_crop))
        if displayed:
            self._sync_displayed_export_controls(plural)
            return
        super()._sync_export_controls()
        if self.document is not None and (self._overlay() or (entry is not None and not entry.visible)):
            if entry is not None and entry.selection.mode != ViewMode.POINTS:
                self.export_hint.setText(f"{entry.label}\n{self.export_hint.text()}")
            if self.export_target.currentData() == ExportTarget.SLICE:
                series = next((item for item in self.overlay_profile._series if item.layer.uid == self.active_uid), None)
                if entry is None or not entry.visible or series is None or series.index is None:
                    self.export_save.setEnabled(False)
                    self.export_hint.setText("The selected matrix has no visible slice at this aligned position.")
        elif hasattr(self, "export_box"):
            self.export_box.setTitle("Export")
        if entry is not None:
            label = entry.channel_label if self._export_channel_only() else entry.label
            self.export_box.setTitle("Export selected channel" if self._export_channel_only() else f"Export selected {name}")
            if entry.selection.mode == ViewMode.POINTS:
                self.export_dialog.setWindowTitle(f"Export {name} — {label}")
                doc = entry.document
                count = doc.array.shape[entry.selection.x_axis]
                details = [f"{count:,} points"]
                if doc.topology is not None and entry.selection.coordinate_axis == 1:
                    details = [f"{count:,} vertices", f"{len(doc.topology.edges):,} edges",
                               f"{sum(map(len, doc.topology.face_groups)):,} faces"]
                if entry.selection.has_model_colors(doc):
                    details.append("Source colors")
                self.export_dialog.source_info.setText(f"Source: {label}\n{' · '.join(details)}")
                return
            self.export_dialog.setWindowTitle(f"Export — {label}")
            kind = "Complex matrix (real + imaginary)" if entry.document.is_complex else "Real-valued source"
            self.export_dialog.source_info.setText(f"Source: {entry.label}\n{kind} · Current channel: {active_channel(entry).label}")
        else:
            self.export_dialog.source_info.clear()

    def _has_export_channels(self) -> bool:
        entry = self._entry()
        return entry is not None and (entry.document.is_complex or len(channel_choices(entry)) > 1)

    def _export_channel_only(self) -> bool:
        return hasattr(self, "export_scope") and self.export_scope.currentData() == ExportScope.CHANNEL

    def _export_all_channels(self) -> bool:
        if not hasattr(self, "export_scope") or self.export_scope.currentData() != ExportScope.SELECTED:
            return False
        entry = self._entry()
        if entry is None:
            return False
        source = entry.document.image_source
        return (source is not None and len(source.channels) > 1) or entry.selection.channel_axis is not None

    def _export_scope_changed(self) -> None:
        with QtCore.QSignalBlocker(self.export_complex):
            self.export_complex.setChecked(not self._export_channel_only())
        self._sync_export_controls()

    def _open_export_dialog(self, target: ExportTarget | None = None, *, channel: bool = False) -> None:
        """Show persistent export settings for the active matrix or its channel.

        Args:
            target: Optional menu-selected result/original/slice target. None
                retains the dialog's current scope and target.
            channel: With a target, prefer the active channel. Complex sources
                explicitly choose current-channel or complex-data export first.

        Side effects:
            Runs a modal dialog; saves still use the existing background worker.
        """
        self._sync_export_controls()
        entry = self._entry()
        if entry is None or entry.document.is_text:
            return
        selected_target = target or ExportTarget(self.export_target.currentData())
        complex_choice: ComplexExportChoice | None = None
        if (entry is not None and entry.document.is_complex
                and (target is not None or self.export_scope.currentData() != ExportScope.VISIBLE)):
            preferred = not channel if target is not None else self.export_complex.isChecked() and not self._export_channel_only()
            complex_choice = choose_complex_export(self, entry.label, active_channel(entry).label,
                                                   prefer_complex=preferred, slice_only=selected_target == ExportTarget.SLICE)
            if complex_choice is None:
                return
            channel = complex_choice == ComplexExportChoice.CHANNEL
        if target is not None or complex_choice is not None:
            scope = ExportScope.CHANNEL if channel and self._has_export_channels() else ExportScope.SELECTED
            self.export_scope.setCurrentIndex(self.export_scope.findData(scope))
            self.export_complex.setChecked(scope != ExportScope.CHANNEL)
            if complex_choice == ComplexExportChoice.CHANNEL and selected_target == ExportTarget.ORIGINAL:
                # Original-source export always preserves its dtype. Export the
                # full display component via the unprocessed result instead.
                selected_target = ExportTarget.RESULT
                self.export_xy.setChecked(False)
                self.export_z.setChecked(False)
            self.export_target.setCurrentIndex(self.export_target.findData(selected_target))
            if entry.document.image_source is not None and self.export_format.currentData() in (ExportFormat.PNG, ExportFormat.BMP):
                # The previous visible-matrices scope only offered coordinate tables.
                self.export_layout.setCurrentText(ExportLayout.ARRAY)
            if complex_choice == ComplexExportChoice.COMPLEX and self.export_format.currentData() in (ExportFormat.PNG, ExportFormat.BMP):
                self.export_format.setCurrentIndex(self.export_format.findData(ExportFormat.NPY))
        self._sync_export_controls()
        self.export_dialog.status.clear()
        self.export_dialog.exec()

    def _visible_export_layers(self) -> tuple[RenderLayer, ...]:
        if self._overlay():
            return self._render_layers
        entry = next((member for member in self.entries if member.visible), None)
        if entry is None or entry.frame is None:
            return ()
        return (RenderLayer(entry.uid, entry.label, entry.frame, entry.color, entry.opacity),)

    def _sync_displayed_export_controls(self, plural: str) -> None:
        self.export_box.setTitle(f"Export visible {plural}")
        self.export_dialog.setWindowTitle(f"Export — all visible {plural}")
        self.export_form.setRowVisible(self.export_complex, False)
        self.export_save.setText("Export…")
        layers = self._visible_export_layers()
        first = self._entry(layers[0].uid) if layers else None
        mode = family(first.selection.mode) if first is not None else self._layout_mode
        geometry = mode == ViewMode.POINTS
        previous_layout = self._sync_export_formats(geometry)
        self.export_dialog.source_info.setText(
            f"Sources: all visible {plural}. Each source keeps its own XYZ coordinates with XY alignment applied."
            if geometry else "Sources: all visible matrices / channels, exported as displayed scalar values.")
        targets = [ExportTarget.RESULT, ExportTarget.SLICE] if mode == ViewMode.MATRIX else [ExportTarget.RESULT]
        sliced = self._sync_export_targets(targets, "geometry" if geometry else "") == ExportTarget.SLICE
        choices = ((ExportLayout.XY_COLUMNS, ExportLayout.XY_ROWS) if sliced or mode == ViewMode.SIGNAL
                   else (ExportLayout.XYZ_COLUMNS, ExportLayout.XYZ_ROWS))
        format_ = ExportFormat(self.export_format.currentData())
        ply_supported = ExportLayout.XYZ_COLUMNS in choices
        self.export_form.setRowVisible(self.export_layout, not (geometry and format_ == ExportFormat.PLY))
        self.export_form.setRowVisible(self.export_ply_precision, format_ == ExportFormat.PLY and ply_supported)
        self.export_form.setRowVisible(self.export_ply_colors, format_ == ExportFormat.PLY and ply_supported
                                       and any(layer.frame.surface is not None and layer.frame.surface.has_model_colors
                                               for layer in layers))
        if format_ == ExportFormat.PLY and ply_supported:
            choices = (ExportLayout.XYZ_COLUMNS,)
        sync_export_choices(self.export_layout, [(item.value, item.value) for item in choices], previous_layout)
        storage = ("One MAT file with one named variable per source." if format_ == ExportFormat.MAT
                   else "One XLSX workbook with one worksheet per source." if format_ == ExportFormat.XLSX
                   else "One file per source. Cancelling any save cancels the entire batch.")
        hint = (f"{len(layers)} visible matrices. Current channels, crop, value bounds and XY alignment are applied. "
                "Full-resolution values; camera zoom, 3D height scaling and 3D Z alignment are excluded. "
                "XY gaps remain NaN; nonfinite XYZ points are omitted. "
                f"{storage}")
        if geometry:
            hint = (f"{len(layers)} visible sources. Full resolution with applied crop and Z bounds. "
                    f"Nonfinite points are omitted. Camera and display scaling are excluded. {storage}")
            if format_ != ExportFormat.PLY:
                hint += "\nXYZ coordinates only. Use PLY to include colors, edges and faces."
        if any(layer.frame.composite for layer in layers):
            hint = f"{hint}\nColor views export grayscale values; select a channel to export its values."
        if any((entry := self._entry(layer.uid)) is not None and entry.document.is_complex for layer in layers):
            hint = f"{hint}\nComplex sources export their displayed components here. Choose Selected matrix and Export complex matrix to retain real + imaginary values."
        if sliced:
            hint = f"{hint}\nOnly matrices intersecting the current slice are included."
        image_format = format_ in (ExportFormat.PNG, ExportFormat.BMP)
        if image_format:
            hint = f"{hint}\nPNG/BMP need one real 2D array: choose Selected matrix/channel. Use Export figure for an image of the overlay."
        if format_ == ExportFormat.PLY:
            hint += f"\n{PLY_EXPORT_HINT}" if ply_supported else "\nPLY requires XYZ geometry."
        self.export_hint.setText(hint)
        pending = bool(self._preparing) or self._rebuild.isActive() or not self._export_ready
        self.export_save.setEnabled(bool(layers) and not pending and not self._export_busy and not image_format
                                    and (format_ != ExportFormat.PLY or ply_supported)
                                    and (not sliced or self._profile_selected))

    def _export_stem(self, suggested: str, options: ExportOptions) -> str:
        entry = self._entry()
        if entry is not None and entry.name:
            return default_stem(entry, options.target, row=options.row, index=options.index,
                                preserve_complex=options.preserve_complex, preserve_channels=options.preserve_channels)
        return suggested

    def _export_figure(self, checked: bool = False, *, preferred: FigureView | None = None) -> None:
        """Open the figure preview without changing selection or numeric exports.

        Args:
            checked: Unused checked state supplied by Qt button/action signals.
            preferred: Canvas requested by a context menu; None uses the active
                main tab. Unavailable choices fall back to the active view.

        Side effects:
            Opens a modal dialog and restores the previous tabs when it closes.
        """
        visible = [entry for entry in self.entries if entry.visible and entry.frame is not None]
        if not visible:
            QtWidgets.QMessageBox.information(self, "No visible data", "Select a matrix or channel before exporting a figure.")
            return
        if self._preparing or self._rebuild.isActive():
            QtWidgets.QMessageBox.information(self, "Data is updating", "Wait for the current matrix update before exporting a figure.")
            return
        mode = family(visible[0].selection.mode)
        profile = self.overlay_profile if self._profile_uses_overlay else self.profile_view
        choices: list[FigureView] = []
        if mode == ViewMode.MATRIX:
            choices.extend((FigureView.IMAGE, FigureView.SURFACE))
        elif mode == ViewMode.POINTS:
            choices.append(FigureView.SURFACE)
        has_curve = bool(self.overlay_profile._series) if self._profile_uses_overlay else profile.values is not None
        if mode != ViewMode.POINTS and has_curve:
            choices.append(FigureView.SIGNAL)
            if profile.tabs.isTabEnabled(1):
                choices.append(FigureView.DERIVATIVE)
        if not choices:
            return
        original_tab = self.tabs.currentIndex()
        original_profile_tab = profile.tabs.currentIndex()
        if mode == ViewMode.SIGNAL:
            initial = FigureView.DERIVATIVE if original_tab == 1 else FigureView.SIGNAL
        else:
            initial = FigureView.SURFACE if original_tab == 1 else choices[0]
        if preferred is not None and preferred in choices:
            initial = preferred
        directory = self._export_directory or visible[0].document.path.parent
        dialog = FigureExportDialog(tuple(choices), initial, self._prepare_figure, directory, self._export_parent())
        try:
            dialog.exec()
            if dialog.saved_path is not None:
                self._export_directory = dialog.saved_path.parent
                self.statusBar().showMessage(f"Figure saved: {dialog.saved_path}")
        finally:
            profile.tabs.setCurrentIndex(original_profile_tab)
            self.tabs.setCurrentIndex(original_tab)
            dialog.deleteLater()

    def _prepare_figure(self, view: FigureView) -> FigureSource:
        """Activate only the requested canvas; lazily calculate a derivative.

        Args:
            view: A view offered by the modal export dialog.

        Returns:
            Painter and full legend names for the currently visible data.

        Raises:
            ValueError: The workspace has no visible, prepared matrices.
            RuntimeError: A requested 3D frame could not be rendered.
        """
        visible = [entry for entry in self.entries if entry.visible and entry.frame is not None]
        if not visible:
            raise ValueError("No visible matrices are ready to export.")
        mode = family(visible[0].selection.mode)
        profile = self.overlay_profile if self._profile_uses_overlay else self.profile_view
        names = tuple(entry.channel_label for entry in visible)
        title = names[0] if len(names) == 1 else f"Overlay: {len(names)} channels"
        stem = figure_stem(title, view)
        legend = tuple((name, entry.color) for name, entry in zip(names, visible)) if len(names) > 1 else ()
        if view in (FigureView.IMAGE, FigureView.SURFACE):
            self.tabs.setCurrentIndex(0 if view == FigureView.IMAGE else 1)
            self._tab_changed()
        else:
            index = 1 if view == FigureView.DERIVATIVE else 0
            # Showing a signal page also resumes the existing derivative cache;
            # a matrix slice keeps the upper plot selected while its page changes.
            if mode == ViewMode.SIGNAL:
                self.tabs.setCurrentIndex(index)
                self._show_signal_tab()
            profile.tabs.setCurrentIndex(index)
            if view == FigureView.DERIVATIVE:
                profile._ensure_derivative()
        # Settle tab/layout and automatic axis sizing before measuring the plot.
        # This is a one-off UI event flush, not a polling timer.
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        if view == FigureView.IMAGE:
            source = plot_source(view, self.image_view.plot, pyside_graphics_view(self.image_view.graphics),
                                 title, stem, legend)
            return replace(source, top_caption=self.image_view.color_range_label.text())
        if view == FigureView.SURFACE:
            if self._surface_dirty:
                raise RuntimeError("The 3D scene is not ready. Open the 3D tab and check its rendering status.")
            source = surface_source(self.surface_view.canvas, title, stem, legend,
                                    f"Uses the current 3D mesh / point sampling. {self.surface_view.resolution.text()}")
            return replace(source, top_caption=self.surface_view.color_range_label.text(),
                           bottom_caption=" | ".join(text for text in (
                               self.surface_view.extrema_label.text(), self.surface_view.z_range_label.text()) if text))
        pane = profile.derivative_pane if view == FigureView.DERIVATIVE else profile.signal_pane
        if len(names) == 1:
            title = f"{title} / {profile.title.text()}" if mode == ViewMode.MATRIX else title
        elif mode == ViewMode.MATRIX:
            row = self.profile_direction.currentIndex() == 0
            title = f"{title} / {'Row at Y' if row else 'Column at X'}={self._profile_position():g}"
        stem = figure_stem(title, view)
        if view == FigureView.DERIVATIVE:
            title = f"{title} / Derivative"
        legend = profile.legend_bar.entries
        if not legend:
            legend = ((profile.title.text(), profile.color.name()),)
        source = plot_source(view, pane.plot_item, pane.native_view, title, stem, legend, (pane.crosshair,))
        return replace(source, note="Red derivative dots mark undefined / omitted samples, not zero values."
                       if view == FigureView.DERIVATIVE else "")

    def _save_export(self) -> None:
        if self.export_scope.currentData() == ExportScope.VISIBLE:
            self._save_displayed_export()
            return
        entry = self._entry()
        if self.export_target.currentData() == ExportTarget.SLICE and (self._overlay() or (entry is not None and not entry.visible)):
            self._sync_export_controls()
            if not self.export_save.isEnabled():
                return
        super()._save_export()

    def _save_displayed_export(self) -> None:
        self._sync_export_controls()
        if not self.export_save.isEnabled():
            return
        target = ExportTarget(self.export_target.currentData())
        row = self.profile_direction.currentIndex() == 0
        position = self._profile_position()
        layout = ExportLayout(self.export_layout.currentText())
        snapshots: list[ExportSnapshot] = []
        try:
            for layer in self._visible_export_layers():
                entry = self._entry(layer.uid)
                assert entry is not None
                snapshot = prepare_displayed_export(entry, layer, target, row=row, position=position)
                if snapshot is not None:
                    if layout in (ExportLayout.XY_ROWS, ExportLayout.XYZ_ROWS):
                        snapshot = replace(snapshot, values=snapshot.values.T)
                    snapshots.append(snapshot)
        except (ValueError, MemoryError) as exc:
            QtWidgets.QMessageBox.warning(self._export_parent(), "Cannot export visible data", str(exc))
            return
        if not snapshots:
            QtWidgets.QMessageBox.warning(self._export_parent(), "Nothing to export", "No displayed matrix intersects the selected slice.")
            return
        captured = tuple(snapshots)
        format_ = ExportFormat(self.export_format.currentData())
        directory = self._export_directory or (self.document.path.parent if self.document else Path.cwd())
        if format_ in (ExportFormat.MAT, ExportFormat.XLSX):
            stem = snapshots[0].stem
            if len(captured) > 1:
                stem = f"{stem[:100]}_and_{len(captured) - 1}_matrices"
            defaults = (directory / f"{stem}.{format_.value}",)
        else:
            defaults = tuple(directory / f"{snapshot.stem}.{format_.value}" for snapshot in captured)
        choices = self._choose_export_files(defaults, format_, self.export_box.title())
        if choices is None:
            return
        paths = tuple(path for path, _ in choices)
        if not self._confirm_export_destinations(paths):
            return
        self._export_directory = paths[-1].parent
        self._export_busy = True
        self.export_box.setEnabled(False)
        self.statusBar().showMessage(f"Exporting {len(captured)} visible sources…")
        if format_ == ExportFormat.MAT:
            def write_mat() -> str:
                self._write_payloads(((paths[0], serialize_displayed_mat(captured)),))
                return f"Saved: {paths[0]} | Variables: {', '.join(mat_variable_names(captured))}"
            self._submit(JobKind.EXPORT, write_mat)
        elif format_ == ExportFormat.XLSX:
            def write_excel() -> str:
                data = serialize_excel(tuple((snapshot.stem, snapshot.values) for snapshot in captured))
                self._write_payloads(((paths[0], data),))
                return f"Saved: {paths[0]} | {len(captured)} worksheets"
            self._submit(JobKind.EXPORT, write_excel)
        else:
            outputs = tuple((snapshot, path, selected_format)
                            for snapshot, (path, selected_format) in zip(captured, choices, strict=True))
            self._submit_snapshots(outputs)

    def _single_surface_entry(self) -> MatrixEntry | None:
        """Keep each single 3D source's material choice with its matrix entry."""
        if self._overlay():
            return None
        return next((entry for entry in self.entries if entry.visible and entry.selection.mode in
                     (ViewMode.MATRIX, ViewMode.POINTS)), None)

    def _material_override(self) -> str | None:
        if self._overlay():
            entry = self._entry()
            return entry.presentation.material_color if entry and entry.presentation else None
        return super()._material_override()

    def _set_material_color(self, color: str | None) -> None:
        if self._overlay():
            entry = self._entry()
            if entry is not None and entry.visible:
                entry.presentation = replace(entry.presentation or self._default_presentation, material_color=color)
                self._render_workspace()
        else:
            super()._set_material_color(color)

    def _choose_material_properties(self) -> None:
        entry = self._entry()
        if entry is None or not entry.visible:
            return
        uid = entry.uid if self._overlay() else None
        state = entry.presentation or self._default_presentation
        surface = self.surface_view
        initial = state.material_properties if uid is not None else surface.canvas.material.properties
        parent = self.view_settings if self.view_settings.isVisible() else self
        dialog = MaterialDialog(parent, initial)
        dialog.changed.connect(partial(surface.preview_material, uid=uid))
        values = initial
        try:
            if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                values = dialog.values()
        finally:
            dialog.deleteLater()
            surface.finish_material_preview(values, uid)
        if uid is not None and values != initial:
            entry.presentation = replace(state, material_properties=values)
            self._render_layers = tuple(replace(layer, material_properties=values) if layer.uid == uid else layer
                                        for layer in self._render_layers)

    def _set_alpha_background(self, rgb: tuple[int, int, int]) -> None:
        self._store_entry()
        super()._set_alpha_background(rgb)

    def _set_surface_coloring(self, coloring: SurfaceColoring) -> None:
        matrix = self._single_surface_entry()
        if matrix is not None:
            matrix.surface_coloring = coloring
        else:
            self._overlay_coloring = coloring
        super()._set_surface_coloring(coloring)
        self.view_settings.refresh()

    def _refresh_surface(self) -> None:
        if self._overlay():
            self._render_workspace()
        else:
            with self._single_view_context():
                if (entry := self._entry()) is not None and entry.visible:
                    super()._refresh_surface()

    def _presentation_changed(self, *, reset: bool = False) -> None:
        self._remember_locked_appearance()
        self.image_point_size.setEnabled(self.image_style.currentText() == ImageStyle.POINTS)
        if self._overlay():
            if not self._restoring and not self._painting_active:
                self._store_entry()
                self._render_workspace(reset)
        else:
            with self._single_view_context():
                if (entry := self._entry()) is not None and entry.visible:
                    super()._presentation_changed(reset=reset)

    def _height_changed(self) -> None:
        if self._overlay():
            self._sync_height_slider()
            self._store_entry()
            self._render_workspace()
        else:
            with self._single_view_context():
                super()._height_changed()

    def _equal_xyz_scale(self, axes: tuple[Axis, ...] = (Axis.X, Axis.Y, Axis.Z)) -> None:
        """Match chosen data-unit axes for every visible surface or cloud.

        Args:
            axes: X/Y/Z indices to match. The default restores all three to
                unit scale; a pair matches the second axis to the first.

        Side effects:
            For pairs involving Z, disables automatic height and sets height
            multipliers to one. Resets stretch alignment on matched axes. Pure
            translation alignments are retained. Refreshes controls and fits
            only the 3D camera, preserving its orientation and projection.
            Source samples, crops and physical coordinate grids are unchanged;
            pixel indices are not converted into calibrated spatial units.
        """
        if self._layout_mode not in (ViewMode.MATRIX, ViewMode.POINTS):
            return
        visible = [entry for entry in self.entries if entry.visible and entry.frame is not None]
        if not visible:
            return
        self._store_entry()
        unstretched = False
        for entry in visible:
            if Axis.Z in axes:
                entry.settings["auto_height"] = False
                entry.settings["height_scale"] = 1.0
            for axis in axes:
                attribute = ("align_x", "align_y", "align_z")[axis]
                if getattr(entry, attribute) == Alignment.STRETCH:
                    setattr(entry, attribute, Alignment.ORIGINAL)
                    unstretched = True
        if Axis.Z in axes and self._entry() in visible:
            with QtCore.QSignalBlocker(self.auto_height), QtCore.QSignalBlocker(self.height_scale):
                self.auto_height.setChecked(False)
                self.height_scale.setValue(1.0)
            self._update_height_controls()
        self._sync_alignment()
        self._single_render_key = None
        self._render_workspace()
        scales = list(self.surface_view.canvas.axis_scale)
        target = 1.0 if len(axes) == 3 else scales[axes[0]]
        for axis in axes:
            scales[axis] = target
        self.surface_view.set_axis_scale((scales[0], scales[1], scales[2]), fit=True)
        names = ":".join(("X", "Y", "Z")[axis] for axis in axes)
        ratio = ":".join("1" for _axis in axes)
        message = f"{names} = {ratio} in data units for visible layers. Pixel coordinates are not physical distances."
        if unstretched:
            message = f"{message} Stretch alignment reset to original coordinates."
        self.statusBar().showMessage(message)

    def _auto_3d_scale(self) -> None:
        """Apply the usual height balance once, retaining manual control after it.

        Matrix heights span about 30 percent of the largest XY extent. Point
        clouds retain unit height. Overlay matrices share a height factor;
        alignment settings remain unchanged. The camera orientation is retained.
        """
        visible = [entry for entry in self.entries if entry.visible and entry.frame is not None]
        if not visible or self._layout_mode not in (ViewMode.MATRIX, ViewMode.POINTS):
            return
        self._store_entry()
        reference = self._entry(self.reference_uid)
        if reference is None or reference not in visible:
            reference = visible[0]
        # The shared estimator normally excludes manual layers. An explicit
        # auto-scaling command must include them, including after equal-axis use.
        for entry in visible:
            entry.settings["auto_height"] = True
        common = overlay_auto_height(visible, reference)
        for entry in visible:
            frame = entry.frame
            if frame is None:
                continue
            height = 1.0
            if frame.scalar.ndim == 2:
                extent = max(frame.scalar.shape[1] * abs(frame.x_mapping.scale),
                             frame.scalar.shape[0] * abs(frame.y_mapping.scale))
                span = frame.limits[1] - frame.limits[0]
                height = common if self._overlay() else extent * AUTO_HEIGHT_FRACTION / span
            entry.settings["auto_height"] = False
            entry.settings["height_scale"] = height
        selected = self._entry()
        if selected is not None and selected in visible:
            with QtCore.QSignalBlocker(self.auto_height), QtCore.QSignalBlocker(self.height_scale):
                self.auto_height.setChecked(False)
                self.height_scale.setValue(float(selected.settings["height_scale"]))
            self._update_height_controls()
        self._single_render_key = None
        self._render_workspace()
        self.surface_view.set_axis_scale((1.0, 1.0, 1.0), fit=True)
        self.statusBar().showMessage("Automatic 3D scaling applied once; manual axis scaling remains available.")

    def _choose_clip_color(self) -> None:
        super()._choose_clip_color()
        if self._overlay() or ((entry := self._entry()) is not None and not entry.visible):
            self._store_entry()
            self._single_render_key = None
            self._render_workspace()

    def _markers_changed(self) -> None:
        """Keep annotation flags/colors with the active channel, including overlays."""
        self._sync_marker_controls()
        if not self._workspace_ready:
            return
        self._store_entry()
        self._single_render_key = None
        self._render_workspace()

    def _profile_appearance_changed(self) -> None:
        if self._overlay():
            style = ProfileStyle(self.profile_style.currentText())
            self.profile_style_options.setCurrentIndex(0 if style == ProfileStyle.RAISED_CURVE else 1)
            self.surface_view.profile_style = style
            self.surface_view.profile_color = self._profile_color_3d.name()
            self.surface_view.profile_lift = self.profile_lift.value() / 100
            self.surface_view.section_opacity = self.profile_opacity.value() / 100
            self._render_workspace()
        else:
            with self._single_view_context():
                super()._profile_appearance_changed()

    def _profile_settings_changed(self) -> None:
        if not self._restoring:
            self._store_entry()
            self._render_workspace()

    def _theme_changed(self) -> None:
        super()._theme_changed()
        if self._workspace_ready:
            self.overlay_profile.set_theme(self.theme.currentIndex() == 0)

    def _fit_views(self) -> None:
        if not self._overlay():
            for entry in self.entries:
                if entry.visible:
                    entry.manual_ranges.clear()
        if self._overlay():
            self._render_workspace(reset=True)
            self.overlay_profile.reset_view()
        else:
            with self._single_view_context():
                super()._fit_views()

    def _build_workspace(self) -> None:
        self.keep_same_shape_view = QtGui.QAction("Keep view for same shape", self)
        self.keep_same_shape_view.setCheckable(True)
        self.keep_same_shape_view.setChecked(True)
        self.keep_same_shape_view.setToolTip(
            "Keep pan and zoom for matching array dimensions in Single matrix mode. "
            "A matrix surface also needs matching visible Z minima and maxima to keep its camera.")
        self.file_bar.hide()
        left = self.controls.layout()
        assert isinstance(left, QtWidgets.QVBoxLayout)
        left.removeWidget(self.info)
        self.cursor_panel = CursorPanel(self.controls)
        left.insertWidget(0, self.cursor_panel)
        for source in (self.image_view, self.surface_view.canvas, self.overlay_profile):
            source.cursor_samples.connect(self.cursor_panel.show_samples)
        for source in (self.image_view, self.surface_view.canvas, self.profile_view):
            source.single_cursor_sample.connect(self.cursor_panel.show_single_sample)
        self.tabs.currentChanged.connect(self.cursor_panel.clear_samples)
        self.overlay_profile.tabs.currentChanged.connect(self.cursor_panel.clear_samples)
        self.profile_view.tabs.currentChanged.connect(self.cursor_panel.clear_samples)
        self.archive_label.hide()
        self.archive_key.hide()
        self.display_label.hide()
        self.display_channel.hide()

        self.reference.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.reference.setMinimumContentsLength(16)
        self.reference.currentIndexChanged.connect(self._reference_changed)
        for combo, start, end in ((self.alignment_x, "Left", "Right"),
                                  (self.alignment_y, "Top / minimum Y", "Bottom / maximum Y"),
                                  (self.alignment_z, "Minimum Z", "Maximum Z")):
            for mode in Alignment:
                label = start if mode == Alignment.START else end if mode == Alignment.END else mode.value
                combo.addItem(label, mode.value)
            combo.currentIndexChanged.connect(self._alignment_changed)
        self.overlay_appearance = QtWidgets.QGroupBox(self.appearance_storage)
        overlay_colors_ui = Ui_OverlayColors()
        overlay_colors_ui.setupUi(self.overlay_appearance)
        self.layer_color = overlay_colors_ui.layer_color
        self.layer_color.clicked.connect(self._choose_layer_color)
        self.layer_opacity = overlay_colors_ui.layer_opacity
        self.layer_opacity.setRange(0.05, 1)
        self.layer_opacity.setSingleStep(0.05)
        self.layer_opacity.setDecimals(2)
        self.layer_opacity.setValue(0.65)
        self.layer_opacity.valueChanged.connect(self._alignment_changed)
        self.alignment_box.hide()

    def _refresh_channels(self) -> dict[int, list[MatrixEntry]]:
        for members in tuple(self._groups().values()):
            self.session.expand_channels(next((item for item in members if item.uid == self.active_uid), members[0]))
        groups = self._groups()
        self.navigation.discard_closed(self.entries)
        return groups

    def _job_done(self, number: int, kind_text: str, result: object) -> None:
        kind = JobKind(kind_text)
        if self.processing.finish(number, kind, result=result):
            return
        if kind != JobKind.OVERLAY_FRAMES:
            super()._job_done(number, kind_text, result)
            return
        self._jobs.pop(number, None)
        if self._closing:
            return
        self._finish_preparation(number)
        problems: list[str] = []
        for prepared in cast(tuple[PreparedEntry, ...], result):
            entry = self._entry(prepared.uid)
            if entry is None or entry.revision != prepared.revision:
                continue
            entry.frame = prepared.frame
            if prepared.document is not None and prepared.selection is not None:
                entry.document, entry.selection = prepared.document, prepared.selection
            if prepared.error:
                entry.visible = False
                problems.append(f"{entry.label}: {prepared.error}")
        self._refresh_list()
        self._render_workspace(reset=True)
        if problems:
            QtWidgets.QMessageBox.warning(self, "Cannot prepare overlays", "\n".join(problems))

    def _job_failed(self, number: int, kind_text: str, message: str) -> None:
        kind = JobKind(kind_text)
        if kind == JobKind.LOAD and not self._closing and self._latest.get(kind) == number:
            super()._job_failed(number, kind_text, message)
            entry = self._entry()
            if entry is not None:
                entry.visible = False
            self._loading_channel_uid = None
            self.controls.setEnabled(False)
            self._refresh_list()
            self._render_workspace()
            return
        if self.processing.finish(number, kind, error=message):
            return
        if kind != JobKind.OVERLAY_FRAMES:
            super()._job_failed(number, kind_text, message)
            return
        self._jobs.pop(number, None)
        if self._closing:
            return
        self._finish_preparation(number)
        self.matrix_box.setEnabled(True)
        self.controls.setEnabled(self.document is not None)
        self._sync_source_selectors(self.frame_selection.component if self.frame_selection else Component.REAL)
        QtWidgets.QMessageBox.warning(self, "Cannot prepare overlays", message)
        self.statusBar().showMessage(f"Error: {message}")

    def _create_menus(self) -> ViewMenus:
        return ViewMenus(self)

    def _refresh_list(self, *, keep_current: bool = False) -> None:
        self._refresh_channels()
        self._update_matrix_info()
        self.processing.refresh()
        self._sync_raw_view()

    def _image_merge_sources(self) -> tuple[MergeInput, ...]:
        return ()
