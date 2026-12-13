"""Independent right-pane views of sources owned by the main Matrix Viewer."""

from dataclasses import dataclass

from PySide6 import QtCore, QtGui, QtWidgets

from ..core.coordinates import Axis
from ..core.data_model import ViewMode
from ..views.plot_support import pyside_graphics_view
from ..views.qt_widgets import NoWheelComboBox
from ..core.render_style import SurfaceColoring
from ..core.workspace import MatrixEntry, active_channel
from ..views.channel_navigation import ChannelView
from .channel_window import ChannelWindow


@dataclass(frozen=True)
class ComparisonSnapshot:
    """Initial channels, navigation and range locks copied from the primary view."""

    members: tuple[MatrixEntry, ...]
    navigation: ChannelView | None
    group_uid: int
    active_uid: int
    theme: str
    surface_background: str
    pan_limit: bool
    zoom_limit: bool
    endpoint_ticks: bool
    y_lock: bool
    y_histories: tuple[tuple[float, float] | None, ...]
    z_lock: bool
    z_history: tuple[float, float] | None
    color_lock: bool
    color_history: dict[Axis, tuple[float, float]]
    split: tuple[int, ...]
    overlay_coloring: SurfaceColoring


class ComparisonWindow(ChannelWindow):
    """Share one source group's arrays and own the channel settings, plots and camera."""

    return_requested = QtCore.Signal(int, object)
    active_changed = QtCore.Signal()
    closed = QtCore.Signal()

    def __init__(self, snapshot: ComparisonSnapshot) -> None:
        self.source_group = snapshot.group_uid
        self._initial_view = snapshot.navigation
        super().__init__()
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAcceptDrops(False)
        self.workspace_split.hide()
        self.open_file_button.setEnabled(False)
        self.cursor_panel.hide()
        self.info.hide()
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
        self.theme.setCurrentText(snapshot.theme)
        self.set_surface_background(snapshot.surface_background)
        for lock in self.appearance_locks.values():
            lock.setChecked(False)
        self.scaling.navigation.pan = snapshot.pan_limit
        self.scaling.navigation.zoom_out = snapshot.zoom_limit
        self.scaling.set_endpoint_ticks(snapshot.endpoint_ticks)
        self.scaling.set_y_range_lock(snapshot.y_lock)
        for local, source_history in zip(self.scaling._y_histories, snapshot.y_histories, strict=True):
            local.bounds = source_history
        self.scaling.set_z_range_lock(snapshot.z_lock)
        self.surface_view._locked_z_range = snapshot.z_history
        self.color_range_lock.setChecked(snapshot.color_lock)
        self._locked_color_limits = snapshot.color_history
        self._matrix_split = list(snapshot.split)
        self._overlay_coloring = snapshot.overlay_coloring
        self.session.import_snapshot(snapshot.members)
        self.session.reference_uid = snapshot.active_uid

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

    def activate_source(self) -> None:
        """Render the initial channel after the window is shown and connected to its owner."""
        self._activate(next(member for member in self.entries if member.visible))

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
            self.setWindowTitle(f"{entry.channel_label} — Matrix Viewer")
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
            self.active_changed.emit()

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
        if active is not None:
            self.return_requested.emit(self.source_group, active_channel(active))
        self.close()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self.closed.emit()
        if not self._closing:
            # Qt deletes these canvases with this window while pyqtgraph's
            # process-wide registry can still see their Python wrappers.
            for plot in (self.image_view.plot, self.image_view.bar,
                         self.profile_view.signal_pane.plot_item, self.profile_view.derivative_pane.plot_item,
                         self.overlay_profile.signal_pane.plot_item, self.overlay_profile.derivative_pane.plot_item):
                plot.getViewBox().unregister()
        super().closeEvent(event)
