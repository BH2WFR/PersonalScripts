"""Independent right-pane views of sources owned by the main Matrix Viewer."""

from dataclasses import replace

from PySide6 import QtCore, QtGui, QtWidgets

from .app import JobKind
from .data_model import ViewMode
from .fourier import TransformResult
from .plot_support import pyside_graphics_view
from .qt_widgets import NoWheelComboBox
from .workspace import MatrixEntry, active_channel
from .workspace_window import ChannelView, WorkspaceWindow


class ComparisonWindow(WorkspaceWindow):
    """Share one source group's arrays and own the channel settings, plots and camera."""

    comparison_only = True

    def __init__(self, owner: WorkspaceWindow, source: MatrixEntry) -> None:
        self.owner = owner
        self.source_group = source.matrix_uid or source.uid
        self._initial_view: ChannelView | None = None
        super().__init__()
        if owner.preferences is not None:
            self.sampling_selected.connect(owner.preferences.remember_sampling)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAcceptDrops(False)
        self.workspace_split.hide()
        self.open_file_action.setEnabled(False)
        self.add_file_action.setEnabled(False)
        self.rename_shortcut.setEnabled(False)
        self.resize(owner.vertical.size())
        self.cursor_footer = QtWidgets.QLabel("Cursor values   —", self.right_panel)
        self.cursor_footer.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.cursor_footer.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Fixed)
        self.right_layout.insertWidget(self.right_layout.indexOf(self.hint), self.cursor_footer)
        for source_view in (self.image_view, self.surface_view.canvas, self.profile_view):
            source_view.single_cursor_sample.connect(self._show_cursor_value)
        self.surface_view.canvas.cursor_samples.connect(self._clear_cursor)
        self.tabs.currentChanged.connect(self._clear_cursor)
        self.profile_view.tabs.currentChanged.connect(self._clear_cursor)
        self._cursor_canvases = (self.surface_view.canvas, *(pyside_graphics_view(plot).viewport() for plot in
                                 (self.image_view.graphics, self.profile_view.plot, self.profile_view.derivative_pane.plot)))
        for canvas in self._cursor_canvases:
            canvas.installEventFilter(self)

        bar = QtWidgets.QToolBar("Matrix view", self)
        bar.setMovable(False)
        self.addToolBar(bar)
        self.channel_picker = NoWheelComboBox()
        self.channel_picker.setAccessibleName("Display channel")
        bar.addWidget(self.channel_picker)
        self.channel_picker.currentIndexChanged.connect(self._select_channel)
        self.tools_dock = QtWidgets.QDockWidget("Tools", self)
        self.tools_dock.setAllowedAreas(QtCore.Qt.DockWidgetArea.LeftDockWidgetArea |
                                        QtCore.Qt.DockWidgetArea.RightDockWidgetArea)
        self.tools_dock.setWidget(self.control_scroll)
        self.addDockWidget(QtCore.Qt.DockWidgetArea.LeftDockWidgetArea, self.tools_dock)
        self.tools_dock.hide()
        bar.addAction(self.tools_dock.toggleViewAction())
        bar.addSeparator()
        back = bar.addAction("Open in main window")
        back.triggered.connect(self.open_in_main)
        self.theme.setCurrentText(owner.theme.currentText())
        for lock in self.appearance_locks.values():
            lock.setChecked(False)
        self.scaling.navigation.pan = owner.scaling.navigation.pan
        self.scaling.navigation.zoom_out = owner.scaling.navigation.zoom_out
        self.scaling.set_endpoint_ticks(owner.scaling.endpoint_ticks)
        self.scaling.set_y_range_lock(owner.scaling.y_range_lock)
        for local, source_history in zip(self.scaling._y_histories, owner.scaling._y_histories, strict=True):
            local.bounds = source_history.bounds
        self.scaling.set_z_range_lock(owner.surface_view.z_range_lock)
        self.surface_view._locked_z_range = owner.surface_view._locked_z_range
        self.color_range_lock.setChecked(owner.color_range_lock.isChecked())
        self._locked_color_limits = owner._locked_color_limits
        self._matrix_split = list(owner.vertical.sizes() if owner._layout_mode == ViewMode.MATRIX else owner._matrix_split)
        self._geometry_glossy = owner._geometry_glossy

    def _show_cursor_value(self, source_label: str, value_label: str, source: str, value: str) -> None:
        self.cursor_footer.setText(f"Cursor values   {source_label}: {source}    {value_label}: {value}"
                                   if source != "—" else "Cursor values   —")

    def _clear_cursor(self) -> None:
        self.cursor_footer.setText("Cursor values   —")
        self.cursor_footer.setVisible(self.tabs.currentIndex() != 2 or
                                      (self._layout_mode == ViewMode.MATRIX and self.profile_area.isVisible()))

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if event.type() == QtCore.QEvent.Type.Leave and watched in getattr(self, "_cursor_canvases", ()):
            self._clear_cursor()
        return super().eventFilter(watched, event)

    def display_source(self, source: MatrixEntry) -> None:
        """Initialize from the main window's rendered or last recorded channel state."""
        owner = self.owner
        in_overlay = owner._overlay()
        members = owner._groups()[self.source_group]
        displayed = next((m for m in members if m.visible and (in_overlay or m.uid == owner._presentation_uid)), None)
        self._initial_view = owner.channel_views.get(source.uid)
        if displayed is not None and (source.visible or self._initial_view is None):
            self._initial_view = owner._current_channel_view()
        shared_presentation = owner._read_presentation() if displayed is not None else None
        for member in members:
            presentation = member.presentation or shared_presentation
            settings = owner._effective_settings(member)
            if member.uid == owner._presentation_uid:
                presentation = shared_presentation
                settings.update(owner._read_profile_settings())
            elif member.visible and in_overlay:
                presentation = owner._read_presentation()
                series = next((s for s in owner.overlay_profile._series if s.layer.uid == member.uid), None)
                index = series.index if series is not None else None
                presentation = replace(presentation, slice_index=index if index is not None else 0,
                                       slice_selected=index is not None)
                settings["curve_color"] = member.color
            frame = member.frame
            if member.uid == owner.active_uid and (owner._rebuild.isActive() or not owner._export_ready):
                frame = None
            clone = replace(member, settings=settings, manual_ranges=member.manual_ranges.copy(),
                            presentation=presentation, frame=frame, visible=member.uid == source.uid)
            self.entries.append(clone)
        self._uid = max(m.uid for m in self.entries)
        self.reference_uid = source.uid
        entry = next(m for m in self.entries if m.uid == source.uid)
        self._activate(entry)

    def _select_channel(self, index: int) -> None:
        if self.active_uid is None or index < 0:
            return
        entry = self._entry(self.channel_picker.itemData(index))
        if entry is not None and entry.uid != self.active_uid:
            self._clear_cursor()
            self._initial_view = None
            self._show_only(entry)

    def _update_matrix_info(self) -> None:
        super()._update_matrix_info()
        entry = self._entry()
        if entry is not None:
            self.setWindowTitle(f"{self._channel_label(entry)} — Matrix Viewer")
            # A local reinterpretation can add or remove channel rows.
            with QtCore.QSignalBlocker(self.channel_picker):
                choices = [(active_channel(m).label, m.uid) for m in self.entries]
                if choices != [(self.channel_picker.itemText(i), self.channel_picker.itemData(i))
                               for i in range(self.channel_picker.count())]:
                    self.channel_picker.clear()
                    for label, uid in choices:
                        self.channel_picker.addItem(label, uid)
                self.channel_picker.setCurrentIndex(self.channel_picker.findData(entry.uid))
            self.channel_picker.setVisible(len(self.entries) > 1)
            self.owner._sync_comparison_rows()

    def _show_frame(self, reset: bool) -> None:
        super()._show_frame(reset)
        self._clear_cursor()
        state = self._initial_view
        if state is None or self.frame is None:
            return
        self._initial_view = None
        if self.tabs.isTabVisible(state.tab):
            self.tabs.setCurrentIndex(state.tab)
        if self._layout_mode == ViewMode.MATRIX:
            self.profile_view.tabs.setCurrentIndex(state.profile_tab)
        self._restore_switch_view(state.navigation, state.navigation.surface_z_bounds is not None)

    def sync_source(self, members: list[MatrixEntry]) -> None:
        """Track source removal and renaming, independently of visibility and styling."""
        if not members:
            self.close()
        elif self.entries and self.entries[0].name != members[0].name:
            for member in self.entries:
                member.name = members[0].name
            self._update_matrix_info()
            self._sync_raw_view()

    def open_in_main(self) -> None:
        """Show the local channel in the owner using the owner's display settings."""
        active = self._entry()
        members = self.owner._groups().get(self.source_group, [])
        if active is not None and members:
            choice = active_channel(active)
            target = next((m for m in members if active_channel(m) == choice), None)
            if target is None:
                # The child can expose a channel absent from the owner's interpretation.
                target = next((m for m in members if m.uid == self.owner.active_uid), members[0])
            if target.visible:
                if self.owner.active_uid != target.uid:
                    self.owner._activate(target)
            elif self.owner.multiple_matrix_mode.isChecked() and self.owner._compatible(target) is None:
                self.owner._set_entry_visible(target, True)
            else:
                self.owner._show_only(target)
            if self.owner.isMinimized():
                self.owner.showNormal()
            self.owner.raise_()
            self.owner.activateWindow()
        self.close()

    def _add_transform_result(self, result: TransformResult, kind: JobKind, operation: str) -> None:
        if not self._closing and not self.owner._closing:
            self.owner._add_transform_result(result, kind, operation)

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self.owner.comparisons.discard(self)
        self.owner._sync_comparison_rows()
        if not self._closing:
            # Qt deletes these canvases with this window while pyqtgraph's
            # process-wide registry can still see their Python wrappers.
            for plot in (self.image_view.plot, self.image_view.bar,
                         self.profile_view.signal_pane.plot_item, self.profile_view.derivative_pane.plot_item,
                         self.overlay_profile.signal_pane.plot_item, self.overlay_profile.derivative_pane.plot_item):
                plot.getViewBox().unregister()
        super().closeEvent(event)
