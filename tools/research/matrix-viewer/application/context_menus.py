"""Native context menus for workspace matrices and linked plot canvases.

Requirements: PySide6 and the existing viewer modules. Usage: WorkspaceMenus
attaches to WorkspaceWindow. Actions reuse its normal controls and validation;
opening a menu does not calculate derivatives or change channel visibility.
The 3D menu offers equal XYZ data-unit scaling for all visible layers.
Image, signal and derivative menus independently toggle equal X:Y unit scaling.
The matrix's signal menu can add visible slices as independent in-memory matrices.
The tree menu also packages every source matrix, checked or hidden, in one archive.
2D/3D Appearance menus contain rendering and marker controls; the sibling
Color / color range menu groups colormaps, scalar bounds, overlay colors,
opacity, slice/clipping colors and plot background. Hidden editing targets are
disabled here to avoid changing an unseen matrix from a displayed plot. Plot
backgrounds are shared by view type. Numeric menu editors ignore the wheel and synchronize
with their original controls. Signal/derivative menus expose native line
patterns and point shapes. In multiple mode, sizes are shared and other 1D
styles target the active channel.
Every canvas also opens the centralized View settings dialog on its own page.
1D quick style/color actions remain together in Appearance.
Scaling groups manual ranges/multipliers, one-shot fitting and equal-unit
presets. Camera orientation remains separate; neither menu computes derivatives.
Plot menus group view, appearance, slice, processing and export commands in a
fixed order. Tree menus group file, selection/display, data and close actions.
Raw menus offer selection/navigation/table controls without activating a matrix.
Menu captions omit source names; full matrix identity stays in tooltips/UI headers.
Matrix properties are available for tree, raw and plot targets; overlays offer
a source/channel submenu. Statistics are never calculated by opening a menu.
"""

from collections.abc import Callable
from functools import partial
from typing import TYPE_CHECKING

from PySide6 import QtCore, QtGui, QtWidgets
from utils.qt_styles import color_swatch_icon

from .processing_controller import CommandMenu
from ..core.data_model import ViewMode
from ..formats.bundle_export import BUNDLE_FORMATS
from ..formats.exporting import ExportFormat, ExportTarget, image_export_error
from ..views.figure_export import FigureView
from ..views.plot_support import pyside_graphics_view
from ..views.qt_widgets import NoWheelDoubleSpinBox, NoWheelSpinBox
from ..views.raw_view import DEFAULT_COLUMN_WIDTH
from ..core.workspace import MatrixEntry, collection_name
from .view_scaling import Axis, EqualAxes, FINE_ZOOM_STEP, ZOOM_STEP
from ..core.appearance import AppearancePage
from ..dialogs.matrix_properties import MatrixPropertiesDialog, capture_view_properties

if TYPE_CHECKING:
    from .channel_window import ChannelWindow
    from .workspace_window import WorkspaceWindow


class CanvasContextMenu(QtCore.QObject):
    """Distinguish a right click from a drag without replacing camera gestures.

    Args:
        canvas: Native widget receiving the plot's mouse events.

    Signals:
        requested: Global menu position after a click or keyboard request.

    Small right-button movements are withheld until Qt's drag threshold is
    reached. Native mouse context events are consumed to avoid duplicate menus
    on platforms that generate them on press rather than release.
    """

    requested = QtCore.Signal(QtCore.QPoint)

    def __init__(self, canvas: QtWidgets.QWidget) -> None:
        super().__init__(canvas)
        self.canvas = canvas
        self._origin: QtCore.QPointF | None = None
        self._dragged = False
        canvas.installEventFilter(self)

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """Track right-button gestures, passing other camera/plot events through.

        Args:
            watched: Canvas on which this filter was installed.
            event: Native Qt event; mouse and keyboard menu requests are handled.

        Returns:
            True for consumed context events or sub-threshold right drags.
        """
        if isinstance(event, QtGui.QContextMenuEvent):
            if event.reason() == QtGui.QContextMenuEvent.Reason.Keyboard:
                self.requested.emit(self.canvas.mapToGlobal(self.canvas.rect().center()))
            event.accept()
            return True
        if isinstance(event, QtGui.QMouseEvent):
            if event.type() == QtCore.QEvent.Type.MouseButtonPress and event.button() == QtCore.Qt.MouseButton.RightButton:
                self._origin = event.position()
                self._dragged = False
            elif event.type() == QtCore.QEvent.Type.MouseMove and self._origin is not None:
                self._dragged |= (event.position() - self._origin).manhattanLength() >= QtWidgets.QApplication.startDragDistance()
                if not self._dragged:
                    return True
            elif event.type() == QtCore.QEvent.Type.MouseButtonRelease and event.button() == QtCore.Qt.MouseButton.RightButton:
                clicked = self._origin is not None and not self._dragged
                if self._origin is not None:
                    clicked &= (event.position() - self._origin).manhattanLength() < QtWidgets.QApplication.startDragDistance()
                self._origin = None
                if clicked:
                    self.requested.emit(event.globalPosition().toPoint())
        if event.type() in (QtCore.QEvent.Type.Hide, QtCore.QEvent.Type.WindowDeactivate):
            self._origin = None
        return False


class ViewMenus[WindowT: "ChannelWindow"](QtCore.QObject):
    """Build context-appropriate actions without duplicating data operations.

    Args:
        window: Fully constructed workspace with its standard controls/actions.

    Side effects:
        Installs tree and canvas event handlers and owns their popup menus.
    """

    def __init__(self, window: WindowT) -> None:
        super().__init__(window)
        self.window = window
        self.menu: QtWidgets.QMenu | None = None
        self.filters: list[CanvasContextMenu] = []
        self._attach(pyside_graphics_view(window.image_view.graphics).viewport(), FigureView.IMAGE)
        self._attach(window.surface_view.canvas, FigureView.SURFACE)
        for profile in (window.profile_view, window.overlay_profile):
            self._attach(profile.signal_pane.native_view.viewport(), FigureView.SIGNAL)
            self._attach(profile.derivative_pane.native_view.viewport(), FigureView.DERIVATIVE)
        window.raw_view.table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        window.raw_view.table.customContextMenuRequested.connect(self._raw_requested)

    def _attach(self, canvas: object, view: FigureView) -> None:
        # Third-party Qt stubs may select PyQt even though runtime is PySide6.
        if not isinstance(canvas, QtWidgets.QWidget):
            raise TypeError("Plot context menus require a PySide6 widget.")
        handler = CanvasContextMenu(canvas)
        handler.requested.connect(partial(self._view_requested, view))
        self.filters.append(handler)

    @staticmethod
    def _add(menu: QtWidgets.QMenu, text: str, callback: Callable[[], object], *,
             enabled: bool = True, checked: bool | None = None) -> QtGui.QAction:
        action = menu.addAction(text)
        action.setEnabled(enabled)
        if checked is not None:
            action.setCheckable(True)
            action.setChecked(checked)
        action.triggered.connect(lambda _checked=False: callback())
        return action

    def _popup(self, menu: QtWidgets.QMenu, position: QtCore.QPoint) -> None:
        if self.menu is not None:
            self.menu.close()
            self.menu.deleteLater()
        self.menu = menu
        menu.popup(position)


    def selected_targets(self, entry: MatrixEntry | None) -> tuple[MatrixEntry, ...]:
        return (entry,) if entry is not None else ()

    def _view_requested(self, view: FigureView, point: QtCore.QPoint) -> None:
        self._popup(self.view_menu(view), point)

    def view_for_tabs(self, tabs: QtWidgets.QTabWidget) -> FigureView:
        """Resolve a canvas toolbar without switching tabs or preparing data."""
        if tabs is self.window.tabs and self.window._layout_mode not in (ViewMode.SIGNAL, ViewMode.XY):
            return FigureView.SURFACE if tabs.currentIndex() == 1 else FigureView.IMAGE
        return FigureView.DERIVATIVE if tabs.currentIndex() == 1 else FigureView.SIGNAL

    def bind_toolbar(self, toolbar: QtWidgets.QToolBar, action: QtGui.QAction, tabs: QtWidgets.QTabWidget) -> None:
        """Open the active tab's canvas or table menu below its toolbar button."""
        def show() -> None:
            rect = toolbar.actionGeometry(action)
            point = toolbar.mapToGlobal(rect.bottomLeft() + QtCore.QPoint(0, 1))
            if tabs.currentWidget() is self.window.raw_view:
                self._popup(self.raw_menu(), point)
            else:
                self._view_requested(self.view_for_tabs(tabs), point)

        action.triggered.connect(show)

    def _raw_requested(self, point: QtCore.QPoint) -> None:
        self._popup(self.raw_menu(), self.window.raw_view.table.viewport().mapToGlobal(point))

    def _processing(self, menu: QtWidgets.QMenu, targets: tuple[MatrixEntry, ...] = ()) -> None:
        window = self.window
        entry = window._entry()
        targets = targets or self.selected_targets(entry)
        batch = len(targets) > 1
        name = entry.opening_mode.data_name if entry else "matrix"
        processing = menu.addMenu(f"Process selected {collection_name(targets)}" if batch else f"Process active {name}")
        processing.setEnabled(window.matrix_box.isEnabled() and bool(targets) and (batch or not targets[0].document.is_text))
        processing.menuAction().setToolTip(f"{len(targets)} selected rows" if batch else
                                           entry.channel_label if entry else "No active matrix")
        window.processing.add_conversions(processing, targets)
        if batch:
            processing.addSection(f"Active {name}")
        else:
            processing.addSeparator()
        window.processing.add_to(processing, CommandMenu.CONTEXT)

    def _add_slice_actions(self, menu: QtWidgets.QMenu) -> None:
        """Workspace menus extend this section with actions that create matrices."""

    def _show_properties(self, entry: MatrixEntry) -> None:
        """Inspect a snapshot of the chosen channel without activating it."""
        window = self.window
        window._remember_locked_appearance()
        settings = dict(window._read_settings() if entry is window._entry() else window._effective_settings(entry))
        settings.update({f"appearance_lock_{page.name.lower()}": lock.isChecked()
                         for page, lock in window.appearance_locks.items()})
        locks = {axis.name if axis is not None else "Matrix": limits
                 for axis, limits in window.color_range_locks.items()}
        settings.update({"shared_locked_color_range": str(locks),
                         "signal_y_lock": window.scaling.y_range_lock,
                         "geometry_z_lock": window.surface_view.z_range_lock,
                         "geometry_z_range": str(window.surface_view.effective_z_range),
                         "scene_xyz_scale": str(window.surface_view.canvas.axis_scale)})
        dialog = MatrixPropertiesDialog(entry, settings, window, view=capture_view_properties(window, entry))
        dialog.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.exec()

    def _properties(self, menu: QtWidgets.QMenu, entries: tuple[MatrixEntry, ...]) -> None:
        """Provide a direct entry or select among the matrices actually shown."""
        if len(entries) <= 1:
            title = entries[0].opening_mode.data_title if entries else "Matrix"
            self._add(menu, f"{title} properties…",
                      partial(self._show_properties, entries[0]) if entries else lambda: None,
                      enabled=bool(entries))
        else:
            submenu = menu.addMenu("Properties" if any(e.selection.mode == ViewMode.POINTS for e in entries) else "Matrix properties")
            for entry in entries:
                self._add(submenu, entry.channel_label, partial(self._show_properties, entry))

    def _export(self, target: ExportTarget, *, channel: bool = False) -> None:
        self.window._open_export_dialog(target, channel=channel)

    def _export_settings(self) -> None:
        self.window._open_export_dialog()

    def _data_exports(self, menu: QtWidgets.QMenu) -> None:
        """Add numeric exports for the active entry, retaining scope choices."""
        window = self.window
        entry = window._entry()
        ready = (entry is not None and not entry.document.is_text and entry.frame is not None and window._export_ready
                 and window.matrix_box.isEnabled() and not window._rebuild.isActive()
                 and not window._export_busy)
        name = entry.opening_mode.data_name if entry else "matrix"
        menu.addSection(f"Active {name}")
        if entry is not None and entry.document.image_source is not None:
            source = entry.document.image_source
            issue = image_export_error(source.pixels.dtype, len(source.channels), ExportFormat.PNG)
            self._add(menu, "Image…", lambda: window._open_image_export(), enabled=ready and issue is None)
        title = entry.opening_mode.data_title if entry else "Matrix"
        self._add(menu, f"{title}…", partial(self._export, ExportTarget.RESULT), enabled=ready)
        if (entry is not None and entry.selection.mode == ViewMode.POINTS
                and entry.frame is not None and entry.frame.raw_topology is None):
            patches = entry.frame.patch_cache.get(window.surface_view.patch_options)
            action = self._add(menu, "Surface patches + points (PLY)…", partial(self._export, ExportTarget.PATCHES),
                               enabled=ready and patches is not None and bool(patches.faces.size))
            action.setToolTip("Build Surface patches first. Save the triangles and all unconnected points together.")
        if window._has_export_channels():
            self._add(menu, "Current channel…", partial(self._export, ExportTarget.RESULT, channel=True), enabled=ready)
        if entry is not None and entry.selection.mode == ViewMode.MATRIX:
            self._add(menu, "Current slice…", partial(self._export, ExportTarget.SLICE, channel=True),
                      enabled=ready and window._profile_selected)
        self._add(menu, f"Original {name}…", partial(self._export, ExportTarget.ORIGINAL), enabled=ready)
        self._add(menu, "Export options…", self._export_settings, enabled=ready).setToolTip(
            "Choose the current geometry or all visible datasets, file format and PLY settings."
            if entry is not None and entry.selection.mode == ViewMode.POINTS else
            "Choose a single matrix/channel or all visible matrices, plus crop, layout and file format."
        )


    def _combo_menu(self, menu: QtWidgets.QMenu, title: str, combo: QtWidgets.QComboBox,
                    enabled: bool = True) -> QtWidgets.QMenu:
        submenu = menu.addMenu(title)
        submenu.setEnabled(enabled and combo.isEnabled())
        submenu.setToolTipsVisible(True)
        group = QtGui.QActionGroup(submenu)
        for index in range(combo.count()):
            action = self._add(submenu, combo.itemText(index), partial(combo.setCurrentIndex, index), checked=index == combo.currentIndex())
            if tooltip := combo.itemData(index, QtCore.Qt.ItemDataRole.ToolTipRole):
                action.setToolTip(str(tooltip))
            group.addAction(action)
        return submenu

    @staticmethod
    def _number_editor(field: QtWidgets.QSpinBox | QtWidgets.QDoubleSpinBox) -> QtWidgets.QSpinBox | QtWidgets.QDoubleSpinBox:
        """Mirror a live numeric field without moving it or accepting the wheel."""
        editor: QtWidgets.QSpinBox | QtWidgets.QDoubleSpinBox
        if isinstance(field, QtWidgets.QDoubleSpinBox):
            editor = NoWheelDoubleSpinBox()
            editor.setDecimals(field.decimals())
            editor.setRange(field.minimum(), field.maximum())
            editor.setSingleStep(field.singleStep())
            editor.setValue(field.value())
            editor.valueChanged.connect(field.setValue)
            field.valueChanged.connect(editor.setValue)
        else:
            editor = NoWheelSpinBox()
            editor.setRange(field.minimum(), field.maximum())
            editor.setSingleStep(field.singleStep())
            editor.setValue(field.value())
            editor.valueChanged.connect(field.setValue)
            field.valueChanged.connect(editor.setValue)
        editor.setPrefix(field.prefix())
        editor.setSuffix(field.suffix())
        editor.setKeyboardTracking(False)
        editor.setToolTip(field.toolTip())
        return editor

    def _number_menu(self, menu: QtWidgets.QMenu, title: str, field: QtWidgets.QSpinBox | QtWidgets.QDoubleSpinBox,
                     enabled: bool = True) -> None:
        """Expose a numeric field with validation/drawing in its existing slots."""
        submenu = menu.addMenu(title)
        submenu.setEnabled(enabled and field.isEnabled())
        action = QtWidgets.QWidgetAction(submenu)
        editor = self._number_editor(field)
        editor.setToolTip(field.toolTip() or title)
        action.setDefaultWidget(editor)
        submenu.addAction(action)

    def raw_menu(self) -> QtWidgets.QMenu:
        """Build table actions for the selected channel or geometry table.

        Returns:
            A window-owned menu. Navigation/formatting reuse RawDataView and do
            not activate its matrix or change plot selection.
        """
        raw = self.window.raw_view
        ready = raw.model.rowCount() > 0 and raw.model.columnCount() > 0
        selection = raw.table.selectionModel()
        selected = selection is not None and selection.hasSelection()
        menu = QtWidgets.QMenu(self.window)
        entry = self.window._entry()
        self._properties(menu, (entry,) if entry is not None and raw.frame is not None and entry.frame is raw.frame else ())
        menu.addSection("Selection")
        menu.addAction(raw.copy_action)
        self._add(menu, "Select all", raw.table.selectAll, enabled=ready)
        self._add(menu, "Clear selection", raw.table.clearSelection, enabled=selected)

        menu.addSection("Navigation")
        navigation = menu.addMenu("Go to cell…")
        navigation.setEnabled(ready)
        content = QtWidgets.QWidget()
        layout = QtWidgets.QFormLayout(content)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        for label, field in (("Row", raw.row), ("Column", raw.column)):
            editor = self._number_editor(field)
            editor.setAccessibleName(label)
            layout.addRow(label, editor)
        go = QtWidgets.QPushButton("Go to cell")
        go.clicked.connect(raw._go_to)
        go.clicked.connect(menu.close)
        layout.addRow(go)
        action = QtWidgets.QWidgetAction(navigation)
        action.setDefaultWidget(content)
        navigation.addAction(action)

        menu.addSection("Table")
        self._number_menu(menu, "Column width", raw.column_width)
        self._add(menu, "Reset column width", partial(raw.column_width.setValue, DEFAULT_COLUMN_WIDTH))
        if not raw.hex_checkbox.isHidden():
            self._add(menu, "Hexadecimal", raw.hex_checkbox.toggle,
                      enabled=raw.hex_checkbox.isEnabled(), checked=raw.hex_checkbox.isChecked())
        return menu

    def _matrix_appearance(self, menu: QtWidgets.QMenu, view: FigureView, ready: bool) -> QtWidgets.QMenu:
        """Offer applicable 2D/3D appearance settings for the visible active entry."""
        window = self.window
        active = window._entry()
        editable = (ready and active is not None and active.visible and active.frame is not None
                    and window.controls.isEnabled())
        appearance = menu.addMenu("Appearance")
        appearance.setEnabled(editable)
        appearance.setToolTipsVisible(True)
        appearance.menuAction().setToolTip("Select a visible matrix/channel to edit its rendering style and markers.")
        is_image = view == FigureView.IMAGE
        lock = window.appearance_locks[AppearancePage.IMAGE if is_image else AppearancePage.SURFACE]
        self._add(appearance, "Lock appearance across matrices", lock.toggle, checked=lock.isChecked())
        appearance.addSeparator()
        surface = window.surface_view
        if not is_image and surface.can_patch_cloud:
            action = self._add(appearance, "Surface patches (experimental)", window.patch_enabled.click,
                               checked=surface.cloud_patches, enabled=window.patch_enabled.isEnabled())
            action.setToolTip(window.patch_enabled.toolTip())
            self._add(appearance, window.patch_settings.text(), window.patch_settings.click,
                      enabled=window.patch_settings.isEnabled())
        else:
            self._combo_menu(appearance, "Rendering style", window.image_style if is_image else window.surface_style)
        self._number_menu(appearance, "Point size", window.image_point_size if is_image else window.point_size)
        return appearance

    def _share_color_settings(self, menu: QtWidgets.QMenu) -> None:
        lock = self.window.appearance_locks[AppearancePage.COLORS]
        action = self._add(menu, lock.text(), lock.toggle, checked=lock.isChecked(), enabled=lock.isEnabled())
        action.setToolTip(lock.toolTip())

    def _lighting_menus(self, colors: QtWidgets.QMenu) -> None:
        """Open the scene light editor and keep material shortcuts per layer."""
        window = self.window
        light = window.light_properties_button
        self._add(colors, light.text(), light.click, enabled=light.isEnabled())


        material = colors.addMenu("Material")
        button = window.material_properties_button
        material.setEnabled(button.isEnabled())
        self._add(material, button.text(), button.click)
        entry = window._entry()
        override = entry.surface_profile.material_color if entry is not None else None
        editable = not window.surface_view.coloring.uses_color_map
        choose = self._add(material, "Material color…", window.render_controls.choose_material, enabled=editable)
        if editable and override is not None:
            choose.setIcon(color_swatch_icon(QtGui.QColor(override)))
        self._add(material, "Clear material color", partial(window.render_controls.set_material_color, None),
                  enabled=editable and override is not None)

    def _matrix_colors(self, menu: QtWidgets.QMenu, view: FigureView, editable: bool) -> None:
        """Group 2D/3D color controls one level below the canvas context menu."""
        window = self.window
        active = window._entry()
        colors = menu.addMenu("Color / color range")
        colors.setEnabled(editable)
        colors.setToolTipsVisible(True)
        self._share_color_settings(colors)
        overlay = window._overlay()
        if view == FigureView.SURFACE and window.model_color_mode.isEnabled():
            self._combo_menu(colors, "Color mode", window.model_color_mode)
            self._lighting_menus(colors)
            if not window.face_edges.isHidden():
                self._combo_menu(colors, "Face edges", window.face_edges)
            if not window.mesh_lines.isHidden():
                self._add(colors, window.mesh_lines.text(), window.mesh_lines.toggle,
                          enabled=window.mesh_lines.isEnabled(), checked=window.mesh_lines.isChecked())
        if window.scaling.color_available(view):
            colors.addSection("Scalar colors")
            if active is not None and active.selection.mode == ViewMode.POINTS:
                self._combo_menu(colors, window.color_axis_label.text(), window.color_axis)
            self._combo_menu(colors, "Color map", window.colormap)
            self._add(colors, "Color range…", partial(window.scaling.show_for, view))
            lock = window.color_range_lock
            self._add(colors, window.color_lock_button.text(), lock.toggle, checked=lock.isChecked()).setToolTip(lock.toolTip())
        colors.addSection("Overlay")
        color = self._add(colors, "Solid color…", window._choose_layer_color,
                          enabled=overlay and window.layer_color.isEnabled())
        color.setToolTip("Per-channel solid color used for overlaid matrices.")
        self._number_menu(colors, "Opacity", window.layer_opacity, overlay)
        colors.addSection("Annotations")
        self._add(colors, "Clipping color…", window.clip_color_button.click,
                  enabled=window.clip_color_button.isEnabled())
        if window._layout_mode == ViewMode.MATRIX:
            is_image = view == FigureView.IMAGE
            self._add(colors, "2D slice color…" if is_image else "3D slice color…",
                      window._choose_profile_color_2d if is_image else window._choose_profile_color_3d)
        colors.addSeparator()
        if view == FigureView.SURFACE:
            choose = self._add(colors, "3D background…", window.surface_background_button.click)
            choose.setIcon(window.surface_background_button.icon())
            self._add(colors, "Reset 3D background", window.reset_surface_background.click,
                      enabled=window.reset_surface_background.isEnabled())
        else:
            self._combo_menu(colors, "1D / 2D background", window.theme)

    def _projection(self) -> None:
        self.window.parallel.toggle()

    def _camera_view(self, callback: Callable[[], None]) -> None:
        """Choose an orientation and refit using any explicit geometry range."""
        callback()
        self.window.surface_view.fit_camera()

    def _scaling(self, menu: QtWidgets.QMenu, view: FigureView) -> None:
        """Use the same per-axis controls and presets as the scaling dialog."""
        controller = self.window.scaling
        scale = menu.addMenu("Scaling")
        scale.setEnabled(controller.available(view))
        self._add(scale, "Manual scaling…", partial(controller.show_for, view))
        self._add(scale, "Apply auto scaling", partial(controller.apply_auto, view))
        if view != FigureView.SURFACE:
            original = self._add(scale, "Original size (1:1)", partial(controller.original_size, view))
            original.setToolTip("One physical screen pixel per sample interval. Uses the visible alignment reference in overlays.")
        automatic = controller.auto_ticks(view)
        self._add(scale, "Auto-update ticks", partial(controller.set_auto_ticks, view, not automatic), checked=automatic)
        if view in (FigureView.SIGNAL, FigureView.DERIVATIVE):
            self._add(scale, "Lock Y range (expand only)",
                      partial(controller.set_y_range_lock, not controller.y_range_lock), checked=controller.y_range_lock)
        elif view == FigureView.SURFACE:
            locked = self.window.surface_view.equal_xy_locked
            self._add(scale, "Lock X:Y = 1:1", partial(controller.equal_xy, view, not locked), checked=locked)
            self._add(scale, "Lock Z range (expand only)",
                      partial(controller.set_z_range_lock, not self.window.surface_view.z_range_lock),
                      checked=self.window.surface_view.z_range_lock)
        scale.addSeparator()
        if view == FigureView.SURFACE:
            for preset in EqualAxes:
                action = self._add(scale, preset.value, partial(controller.equal_axes, view, preset))
                action.setToolTip("Match data units once, resetting stretch on matched axes and height to 1 for Z presets. Manual scaling remains available.")
        else:
            locked = controller.box(view).state["aspectLocked"] is not False
            self._add(scale, "Lock X:Y = 1:1", partial(controller.equal_xy, view, not locked), checked=locked)
        scale.addSeparator()
        for axis in tuple(Axis) if view == FigureView.SURFACE else (Axis.X, Axis.Y):
            axis_menu = scale.addMenu(f"{axis.name} axis")
            self._add(axis_menu, "Enlarge ×2", partial(controller.zoom_from_menu, view, axis, ZOOM_STEP))
            self._add(axis_menu, "Enlarge ×1.2", partial(controller.zoom_from_menu, view, axis, FINE_ZOOM_STEP))
            self._add(axis_menu, "Shrink ÷1.2", partial(controller.zoom_from_menu, view, axis, 1 / FINE_ZOOM_STEP))
            self._add(axis_menu, "Shrink ÷2", partial(controller.zoom_from_menu, view, axis, 1 / ZOOM_STEP))
            axis_menu.addSeparator()
            reset = self._add(axis_menu, "Reset", partial(controller.reset_from_menu, view, axis))
            reset.setToolTip("Restore this scene axis multiplier to 1; locked X/Y reset together. Keep matrix heights."
                             if view == FigureView.SURFACE else
                             "Fit this axis to displayed data once; keep the other axis range.")
        scale.addSeparator()
        limits = controller.navigation
        for label, attr, tip in (
            ("Limit zoom out", "zoom_out", "Each axis keeps at least 30 px or half its fitted length, whichever is smaller."),
            ("Limit panning", "pan", "Allow up to 10 px past each content edge. In 3D, use the projected mesh bounds."),
        ):
            action = scale.addAction(label)
            action.setCheckable(True)
            action.setChecked(getattr(limits, attr))
            action.setToolTip(tip)
            action.toggled.connect(partial(setattr, limits, attr))

    def view_menu(self, view: FigureView) -> QtWidgets.QMenu:
        """Offer plot-specific actions without computing hidden derivatives.

        Args:
            view: Image, surface, signal or derivative canvas requesting a menu.

        Returns:
            A window-owned menu with actions enabled for the current data state.
        """
        window = self.window
        profile = window.overlay_profile if window._profile_uses_overlay else window.profile_view
        visible = any(entry.visible and entry.frame is not None for entry in window.entries)
        ready = visible and window.matrix_box.isEnabled() and not window._preparing and not window._rebuild.isActive()
        matrix = window._layout_mode == ViewMode.MATRIX
        menu = QtWidgets.QMenu(window)
        menu.addSection("View")
        pane = profile.derivative_pane if view == FigureView.DERIVATIVE else profile.signal_pane
        self._add(menu, "Fit this view", partial(window.scaling.fit_view, view), enabled=ready)
        self._add(menu, "Fit all views", window._fit_views, enabled=ready)
        parameters = menu.addMenu("View parameters")
        parameters.setEnabled(window.positions.available(view))
        parameters.setToolTipsVisible(True)
        self._add(parameters, "Edit view…", partial(window.positions.show, view))
        self._add(parameters, "Copy view", partial(window.positions.copy, view))
        self._add(parameters, "Paste view", partial(window.positions.paste, view)).setToolTip(
            "Keep the same visible coordinates or 3D camera in displayed units.")
        self._add(parameters, "Paste relative", partial(window.positions.paste, view, relative=True)).setToolTip(
            "Scale the framing to the center and size of the current data.")
        if not window.comparison_only and window._layout_mode != ViewMode.POINTS:
            menu.addAction(window.keep_same_shape_view)
        active = window._entry()
        appearance_ready = (ready and active is not None and active.visible and active.frame is not None
                            and window.controls.isEnabled())
        self._scaling(menu, view)
        if view == FigureView.SURFACE:
            camera = menu.addMenu("Camera")
            camera.setEnabled(ready)
            canvas = window.surface_view.canvas
            renderer = canvas.renderer
            for text, callback in (("Isometric", renderer.view_isometric), ("XY / top", renderer.view_xy),
                                   ("XZ / front", renderer.view_xz), ("YZ / side", renderer.view_yz)):
                self._add(camera, text, partial(self._camera_view, callback))
            camera.addSeparator()
            self._add(camera, "Parallel projection", self._projection, checked=bool(canvas.camera.GetParallelProjection()))

        # Appearance edits the active channel; navigation applies to the view.
        if view in (FigureView.IMAGE, FigureView.SURFACE):
            appearance = self._matrix_appearance(menu, view, ready)
            self._matrix_colors(menu, view, appearance_ready)
        else:
            appearance = menu.addMenu("Appearance")
            appearance.setEnabled(appearance_ready)
            appearance.menuAction().setToolTip("Appearance of the active matrix/channel. The background is shared by 1D and 2D plots.")
            lock = window.appearance_locks[AppearancePage.SIGNAL]
            self._add(appearance, "Lock appearance across matrices", lock.toggle,
                      checked=lock.isChecked(), enabled=lock.isEnabled())
            appearance.addSeparator()
            self._combo_menu(appearance, "Rendering style", profile.style_selector)
            self._combo_menu(appearance, "Line style", profile.line_style)
            self._number_menu(appearance, "Dash scale", profile.dash_scale)
            self._combo_menu(appearance, "Point shape", profile.point_shape)
            shared = " (all matrices)" if window.session.multiple else ""
            self._number_menu(appearance, f"Line width{shared}", profile.line_width)
            self._number_menu(appearance, f"Point size{shared}", profile.point_size)
            self._share_color_settings(appearance)
            if window._profile_uses_overlay:
                self._add(appearance, "Solid color…", window._choose_layer_color)
            else:
                self._add(appearance, "Line color…", profile.color_button.click, enabled=profile.color_button.isEnabled())
            grid = bool(pane.plot_item.getAxis("bottom").grid)
            self._add(appearance, "Grid", lambda: pane.plot_item.showGrid(x=not grid, y=not grid, alpha=.2), checked=grid)
            self._combo_menu(appearance, "1D / 2D background", window.theme)

        if view != FigureView.DERIVATIVE:
            markers = appearance.addMenu("Value markers")
            lock = window.appearance_locks[AppearancePage.MARKERS]
            self._add(markers, "Lock marker appearance (all views)", lock.toggle, checked=lock.isChecked())
            markers.addSeparator()
            if view in (FigureView.IMAGE, FigureView.SIGNAL):
                self._add(markers, "Show Inf / -Inf / NaN", window.show_nonfinite.toggle,
                          checked=window.show_nonfinite.isChecked())
            self._add(markers, "Highlight clipped values", window.highlight_clipped.toggle,
                      enabled=window.highlight_clipped.isEnabled(), checked=window.highlight_clipped.isChecked())
            if view == FigureView.SIGNAL:
                self._add(markers, "Clipping color…", window.clip_color_button.click,
                          enabled=window.clip_color_button.isEnabled())
        appearance.addSeparator()
        self._add(appearance, "View settings…", partial(window.view_settings.show_for, view), enabled=appearance_ready)

        # A source slice is distinct from its derivative's rendered curve.
        if matrix:
            slice_menu = menu.addMenu("Slice")
            slice_menu.setEnabled(ready)
            self._combo_menu(slice_menu, "Direction", window.profile_direction)
            self._add(slice_menu, "Clear selection" if window._profile_selected else "Select slice", window.profile_toggle.click)
            slice_menu.addSeparator()
            if view == FigureView.SURFACE:
                self._combo_menu(slice_menu, "3D slice style", window.profile_style)
            elif view in (FigureView.SIGNAL, FigureView.DERIVATIVE):
                self._add(slice_menu, "Auto Y on slice change",
                          partial(window._set_profile_auto_y, not window._profile_auto_y), checked=window._profile_auto_y,
                          enabled=not window.scaling.y_range_lock)
            if view == FigureView.SIGNAL:
                self._add_slice_actions(slice_menu)

        menu.addSection("Data")
        self._processing(menu)
        self._properties(menu, tuple(entry for entry in window.entries if entry.visible and entry.frame is not None))
        editable = active is not None and window.controls.isEnabled() and window.matrix_box.isEnabled()
        limits = menu.addMenu("Reset data limits")
        limits.setEnabled(editable)
        limits.menuAction().setToolTip("Reset limits for the active matrix/channel.")
        self._add(limits, "Index crop", window._reset_crop, enabled=window.crop_box.isEnabled())
        self._add(limits, "Value bounds", window._reset_value_bounds,
                  enabled=editable and window.revert_value_bounds.isEnabled())

        export = menu.addMenu("Export")
        export.addSection("Rendered view")
        self._add(export, "This view as image…", partial(window._export_figure, preferred=view), enabled=ready)
        self._data_exports(export)
        return menu


class WorkspaceMenus(ViewMenus["WorkspaceWindow"]):
    """Main-window menus that operate on highlighted rows and the source collection."""

    def __init__(self, window: "WorkspaceWindow") -> None:
        super().__init__(window)
        window.matrix_list.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        window.matrix_list.customContextMenuRequested.connect(self._tree_requested)

    def _add_slice_actions(self, slice_menu: QtWidgets.QMenu) -> None:
        window = self.window
        slice_menu.addSeparator()
        freeze = self._add(slice_menu, "Add visible slices to matrices", window._add_slice_matrices,
                           enabled=window._can_add_slices())
        freeze.setToolTip("Copy current slices into independent 1D matrices. Complex sources ask for the current channel or both complex parts (without value bounds). Added unchecked; no file is saved.")

    def _tree_requested(self, point: QtCore.QPoint) -> None:
        tree = self.window.matrix_list
        if not tree.isEnabled():
            return
        item = tree.itemAt(point)
        entry = self.window._tree_entry(item) if item is not None else None
        if item is not None and entry is None:
            members = self.window._groups().get(int(item.data(0, QtCore.Qt.ItemDataRole.UserRole)), [])
            entry = next((member for member in members if member.uid == self.window.active_uid), None)
            entry = entry or next((member for member in members if member.visible), None) or (members[0] if members else None)
        targets = self.selected_targets(entry, item)
        if entry is not None and entry.uid != self.window.active_uid:
            self.window._activate(entry)
        self._popup(self.matrix_menu(entry, targets), tree.viewport().mapToGlobal(point))

    def selected_targets(self, entry: MatrixEntry | None,
                         item: QtWidgets.QTreeWidgetItem | None = None) -> tuple[MatrixEntry, ...]:
        """Resolve highlighted rows in tree order, preferring selected children to their parent."""
        if entry is None:
            return ()
        if item is not None and not item.isSelected():
            return (entry,)
        groups = self.window._groups()
        result: list[MatrixEntry] = []
        tree = self.window.matrix_list
        for index in range(tree.topLevelItemCount()):
            root = tree.topLevelItem(index)
            if root is None:
                continue
            channels = [member for n in range(root.childCount()) if (child := root.child(n)) is not None and child.isSelected()
                        and (member := self.window._tree_entry(child)) is not None]
            if channels:
                result.extend(channels)
            elif root.isSelected():
                members = groups[int(root.data(0, QtCore.Qt.ItemDataRole.UserRole))]
                selected = next((m for m in members if m.uid == self.window.active_uid), None)
                result.append(selected or next((m for m in members if m.visible), members[0]))
        return tuple(result) or (entry,)

    def _hide_matrix(self, entry: MatrixEntry) -> None:
        for member in self.window._groups().get(entry.matrix_uid or entry.uid, []):
            member.visible = False
        self.window._refresh_list()
        self.window._render_workspace()

    def _file_actions(self, menu: QtWidgets.QMenu) -> None:
        menu.addActions([self.window.add_file_action, self.window.open_file_action])

    def _bundle_exports(self, menu: QtWidgets.QMenu) -> None:
        """Reuse the existing archive writer for checked and hidden matrices."""
        window = self.window
        menu.addSection("Session")
        geometry = any(entry.selection.mode == ViewMode.POINTS for entry in window.entries)
        bundle = menu.addMenu("All source arrays as…" if geometry else "All matrices as…")
        bundle.setEnabled(bool(window.entries) and not any(entry.document.is_text for entry in window.entries)
                          and window.matrix_box.isEnabled() and not window._export_busy)
        if any(entry.document.is_text for entry in window.entries):
            bundle.setToolTip("String arrays support Raw data viewing only. Close them before exporting the numeric session.")
        bundle.setToolTipsVisible(True)
        for format_ in BUNDLE_FORMATS:
            action = self._add(bundle, f"{format_.value.upper()}…", partial(window._save_all_matrices, format_))
            action.setToolTip("Save all original arrays, including hidden ones. Separate model colors, edges and faces "
                              "are omitted. Use PLY for geometry." if geometry else
                              "All source matrices, including hidden ones, without crop or value bounds. Images split native channels; NPZ/MAT preserve complex arrays, XLSX splits real/imaginary sheets. View settings are not saved.")

    def matrix_menu(self, entry: MatrixEntry | None, targets: tuple[MatrixEntry, ...] = ()) -> QtWidgets.QMenu:
        """Create a menu for the active tree target, or for empty list space.

        Args:
            entry: Already activated channel, or None for an empty tree area.

        Returns:
            A window-owned menu; the caller retains it while displayed.
        """
        window = self.window
        menu = QtWidgets.QMenu(window)
        multiple = window.multiple_matrix_mode.isChecked()
        menu.addSection("File")
        self._file_actions(menu)
        if (entry.selection.mode if entry is not None else window._layout_mode) != ViewMode.POINTS:
            menu.addSection("View")
            menu.addAction(window.keep_same_shape_view)
        if entry is not None:
            targets = targets or self.selected_targets(entry)
            menu.addSection(f"Selected {entry.opening_mode.data_name}")
            self._add(menu, "View in independent window", partial(window.open_comparisons, targets))
            self._properties(menu, (entry,))
            self._add(menu, "Rename…", window._rename_selected)
            self._add(menu, "Duplicate", partial(window.duplicate_matrices, targets))
            self._add(menu, "Copy source path", lambda: QtWidgets.QApplication.clipboard().setText(str(entry.document.path)))
            display = menu.addMenu("Display")
            self._add(display, "Show only this channel", partial(window._show_only, entry))
            if multiple:
                self._add(display, "Hide channel" if entry.visible else "Show channel",
                          partial(window._set_entry_visible, entry, not entry.visible))
            if multiple and len(window._groups().get(entry.matrix_uid or entry.uid, [])) > 1:
                self._add(display, "Hide whole matrix", partial(self._hide_matrix, entry))
            display.addSeparator()
            self._add(display, "Channel color…", partial(window._choose_entry_color, entry.uid), enabled=not entry.document.is_text)
            self._add(display, "Set as alignment reference", lambda: window.reference.setCurrentIndex(window.reference.findData(entry.uid)),
                      enabled=multiple and not entry.document.is_text)
            display.addSeparator()
            self._add(display, "Fit all views", window._fit_views,
                      enabled=any(member.visible and not member.document.is_text for member in window.entries))
            if multiple:
                self._add(display, "Hide all", window._hide_all, enabled=bool(window.entries))
            menu.addSection("Data")
            self._processing(menu, targets)
        window.processing.add_to(menu, CommandMenu.TREE)
        export = menu.addMenu("Export")
        if entry is not None:
            self._data_exports(export)
        self._bundle_exports(export)
        menu.addSeparator()
        if entry is not None:
            self._add(menu, "Close", partial(window._close_matrix_groups, {entry.matrix_uid or entry.uid}))
        menu.addAction(window.remove_all)
        return menu
