"""Qt application coordinating asynchronous data loading and linked views.

Signal/XY modes use full-height plot, derivative and raw-data tabs in one row.
Matrix modes restore the image/surface viewer above its linked profile.
Optional Inf/-Inf/NaN markers use blue/green/magenta by default in 1D/2D;
1D marker size is adjustable from 0.5 to 20 pixels, defaulting to 3 pixels.
clipping emphasis defaults on and can be disabled without changing bounds.
Slice-index changes automatically fit Y by default; the profile context menu
can disable this to retain Y scale. Manual Fit commands still fit data.
The workspace selects source entries and retains their image channels or complex
components independently. The base window also supports ordinary single views.
Drag/drop forwards every local URL as one batch to the workspace import queue.
The raw table follows the selected channel and can inspect mesh connectivity.
The workspace Fourier dialog creates complex FFT/IFFT entries with physical
coordinates shared by plots, surface picking, profiles and exports.
The Transform menu also provides 1D Laplace planes (sigma/omega) and inverse
contour reconstruction, retaining sampling metadata in the current session.
Pointwise dB, angle, logarithm and affine conversions create separate matrices.
The modal Export dialog saves originals, processed results or slices as numeric
files, real 2D matrices as normalized PNG/BMP, or images in fixed pixel units.
PNG retains alpha and offers 16- or 8-bit output for uint16 and float images.
The image dialog maps floating-point samples with explicit input limits. Settings stay
outside the left sidebar; save workers report their status inside the dialog.
Workspace bundles reuse the save-file dialog and atomic writer; NPZ is offered
by the workspace bundle menu, not by the single-array export format selector.
Value bounds share one input row and can be reverted independently of XY/color limits.
Complex Phase disables Z/value-bound controls; X/Y cropping remains available.
Fusion keeps native widget painting with 2 px layout padding/vertical gaps and
4 px horizontal gaps; the main content margins are 6 px except 2 px at the top.
Dialog outer left/right/bottom margins are 6 px; their top margin is preserved.
Splitter handles are blue, turning amber on hover and orange while dragging.
2D/3D matrices offer discrete points with independent pixel diameters. Their
sampling shares Maximum grid edge; image pixels and signal data stay full size.
Grid sampling defaults to viewport-based Auto; presets include all samples, 512 and 1024. Newly opened matrices
start without a selected slice; the index field stays blank until selection.
All spin boxes ignore wheel events, including focused controls and dialogs.
The sidebar contains interpretation, cropping, sampling and XYZ coloring controls.
View settings hosts the appearance panels. Slice navigation and Fit remain beside
the plots. The optional color-range lock expands bounds across scalar views with
separate histories for X, Y and Z. Turning it off restores per-channel manual
settings. Image composites and solid overlays are excluded.

Requirements: numpy, opencv-python, Pillow, matplotlib, PySide6, pyqtgraph,
pyvista, pyvistaqt, vtk, scipy and h5py. Usage: run the matrix-viewer.py launcher.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace
import math
from pathlib import Path
import sys
from typing import Protocol, cast

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from utils.qt_button_icons import ButtonIcon
from utils.qt_styles import color_swatch_icon
from utils.qt_widgets import configure_qt_application

from .jobs import Job, JobKind
from ..core.coordinates import Axis, AxisCoordinates
from ..core.point_table import COLOR_RANGE_HINT, PointColorRange
from ..formats.ply_export import PlyPrecision, coordinate_dtype
from ..core.data_model import (ALPHA_GRAYSCALE, WHITE_BACKGROUND, COLORMAPS, DEFAULT_CLIP_COLOR, DEFAULT_MAX_POINTS, IMAGE_EXTENSIONS, TEXT_EXTENSIONS, Array, Component, Crop, Document, FilterMode, Frame, ImageMember,
                         Limits, OpeningMode, RealArray, Selection, ViewMode, default_selection,
                         is_phase_view, prepare_frame, select_image_member)
from ..core.source_types import EXCEL_EXTENSIONS
from ..dialogs.export_dialog import MatrixExportDialog, sync_export_choices
from ..dialogs.image_export_dialog import ImageExportDialog, ImageExportSettings
from ..formats.exporting import (ExportFormat, ExportLayout, ExportOptions, ExportSnapshot, ExportTarget,
                                image_export_error, output_paths, prepare_export)
from ..views.qt_widgets import NoWheelSpinBox
from ..core.render_style import (DEFAULT_POINT_SIZE, FaceEdges, ImageStyle, LightSource, SurfaceColoring, SurfaceStyle,
                                MIN_POINT_SIZE, MAX_POINT_SIZE)
from ..core.grid_sampling import AUTO_EDGE
from ..core.cloud_sampling import AUTO_POINTS
from ..views.surface_lighting import DEFAULT_MATERIAL_COLOR
from ..views.surface_view import (DEFAULT_PROFILE_COLOR, DEFAULT_PROFILE_LIFT,
                           DEFAULT_SECTION_OPACITY, DEFAULT_SURFACE_BACKGROUND, ProfileStyle, SurfaceView)
from ..core.value_markers import DEFAULT_MARKER_SIZE, MAX_MARKER_SIZE, MIN_MARKER_SIZE, MarkerStyle, NonfiniteKind
from ..forms.ui_background_controls import Ui_BackgroundControls
from ..forms.ui_color_settings import Ui_ColorSettings
from ..forms.ui_export_controls import Ui_ExportControls
from ..forms.ui_image_settings import Ui_ImageSettings
from ..forms.ui_mainwindow import Ui_ViewerWindow
from ..forms.ui_slice_appearance import Ui_SliceAppearance
from ..forms.ui_surface_settings import Ui_SurfaceSettings
from ..forms.ui_value_markers import Ui_ValueMarkers

DEFAULT_MAX_EDGE = AUTO_EDGE
MAX_QT_INDEX = 2_147_483_647
PLY_EXPORT_HINT = "Binary PLY saves XYZ points and any complete imported edges and faces."
REBUILD_DELAY_MS = 120
HEIGHT_SLIDER_STEPS_PER_DECADE = 100
HEIGHT_MIN_EXPONENT = -9
HEIGHT_MAX_EXPONENT = 9
DEFAULT_MATRIX_SPLIT: tuple[int, int] = (580, 290)
CONTENT_MARGIN = 2
DIALOG_SIDE_MARGIN = 6
VERTICAL_SPACING = 2
HORIZONTAL_SPACING = 4
SPLITTER_COLOR = "#2496ed"
SPLITTER_HOVER_COLOR = "#f5ae27"
SPLITTER_DRAG_COLOR = "#f47721"
LAYOUT_MARGIN_METRICS: frozenset[QtWidgets.QStyle.PixelMetric] = frozenset((
    QtWidgets.QStyle.PixelMetric.PM_LayoutLeftMargin,
    QtWidgets.QStyle.PixelMetric.PM_LayoutTopMargin,
    QtWidgets.QStyle.PixelMetric.PM_LayoutRightMargin,
    QtWidgets.QStyle.PixelMetric.PM_LayoutBottomMargin,
))
SIGNAL_HINT = "1D wheel: zoom X · Ctrl+wheel: zoom XY · Left drag: pan"
SURFACE_HINT = "3D middle / Ctrl+left: orbit at cursor · Ctrl+middle: pan · Right / Alt+left / Alt+middle: roll at cursor"
FILE_FILTER = "Matrices, geometry and images (*.npy *.npz *.mat *.xlsx *.xlsm *.xls *.csv *.txt *.ply *.stp *.step *.msh *.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp);;3D geometry (*.ply *.stp *.step *.msh);;Excel workbooks (*.xlsx *.xlsm *.xls);;MATLAB arrays (*.mat);;Text tables (*.csv *.txt);;All files (*)"


class _StyleOptionFields(Protocol):
    """Native QStyleOption fields omitted by some PySide6 stub versions."""

    state: QtWidgets.QStyle.StateFlag
    rect: QtCore.QRect


class DialogMargins(QtCore.QObject):
    """Give every Qt dialog six-pixel side/bottom margins, retaining its top."""

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """Apply outer dialog spacing once it is fully constructed and shown."""
        if event.type() == QtCore.QEvent.Type.Show and isinstance(watched, QtWidgets.QDialog):
            layout = watched.layout()
            if layout is not None:
                top = layout.contentsMargins().top()
                layout.setContentsMargins(DIALOG_SIDE_MARGIN, top, DIALOG_SIDE_MARGIN, DIALOG_SIDE_MARGIN)
        return False


class CompactFusionStyle(QtWidgets.QProxyStyle):
    """Use compact Fusion layouts with colored splitter handles.

    Applies to existing and lazily created controls, including group boxes,
    scroll-area content layouts and dialogs. Native title and control sizes
    remain intact; explicitly zero-margin plot layouts retain their settings.
    Only splitter backgrounds use custom colors; other painting stays native.
    """

    def __init__(self) -> None:
        super().__init__("Fusion")
        self._dialog_margins = DialogMargins(self)
        application = QtWidgets.QApplication.instance()
        if application is not None:
            application.installEventFilter(self._dialog_margins)

    def pixelMetric(self, metric: QtWidgets.QStyle.PixelMetric,
                    option: QtWidgets.QStyleOption | None = None,
                    widget: QtWidgets.QWidget | None = None) -> int:
        """Return compact layout metrics and delegate other metrics to Fusion.

        Args:
            metric: Requested Qt style measurement.
            option: Optional native control style context.
            widget: Optional widget requesting the measurement.

        Returns:
            Size in logical pixels; Qt handles display scaling.
        """
        if metric in LAYOUT_MARGIN_METRICS:
            return CONTENT_MARGIN
        if metric == QtWidgets.QStyle.PixelMetric.PM_LayoutVerticalSpacing:
            return VERTICAL_SPACING
        if metric == QtWidgets.QStyle.PixelMetric.PM_LayoutHorizontalSpacing:
            return HORIZONTAL_SPACING
        return super().pixelMetric(metric, option, widget)

    def drawControl(self, element: QtWidgets.QStyle.ControlElement,
                    option: QtWidgets.QStyleOption, painter: QtGui.QPainter,
                    widget: QtWidgets.QWidget | None = None) -> None:
        """Highlight splitter handles without changing their native drag behavior.

        Args:
            element: Native control element being painted.
            option: Paint rectangle and current hover/pressed state.
            painter: Active Qt painter for the control.
            widget: Optional control owning the painted element.
        """
        if element == QtWidgets.QStyle.ControlElement.CE_Splitter:
            fields = cast(_StyleOptionFields, option)
            if fields.state & QtWidgets.QStyle.StateFlag.State_Sunken:
                color = SPLITTER_DRAG_COLOR
            elif fields.state & QtWidgets.QStyle.StateFlag.State_MouseOver:
                color = SPLITTER_HOVER_COLOR
            else:
                color = SPLITTER_COLOR
            painter.fillRect(fields.rect, QtGui.QColor(color))
            return
        super().drawControl(element, option, painter, widget)


class ViewerWindow(QtWidgets.QMainWindow, Ui_ViewerWindow):
    """A matrix/signal workbench with synchronized source coordinates.

    Args:
        max_edge: Grid edge limit, AUTO_EDGE for viewport sampling or zero for full resolution.
        initial_mode: Optional CLI interpretation override for the first file.
        initial_channel_axis: Optional CLI channel-axis override.
    """

    sampling_selected = QtCore.Signal(str, int)

    def __init__(self, max_edge: int = DEFAULT_MAX_EDGE, initial_mode: str | None = None,
                 initial_channel_axis: int | None = None) -> None:
        super().__init__()
        self.document: Document | None = None
        self.frame: Frame | None = None
        self.frame_selection: Selection | None = None
        self._next_selection: Selection | None = None
        self._initial_mode = ViewMode(initial_mode) if initial_mode else None
        self._initial_channel_axis = initial_channel_axis
        self._updating = False
        self._closing = False
        self._reset_pending = True
        self._surface_dirty = True
        self._surface_reset = True
        self._locked_color_limits: dict[Axis, tuple[float, float]] = {}
        self.color_ranges: dict[Axis, tuple[str, str]] = {}
        self.active_color_axis = Axis.Z
        self._serial = 0
        self._latest: dict[JobKind, int] = {}
        self._jobs: dict[int, Job] = {}
        self._slice_spins: dict[int, QtWidgets.QSpinBox] = {}
        self._profile_selected = False
        self._profile_auto_y = True
        self._layout_mode: ViewMode | None = None
        self._export_busy = False
        self._export_ready = False
        self._export_directory: Path | None = None
        self._matrix_split = list(DEFAULT_MATRIX_SPLIT)
        self._matrix_tab = 0
        self._crop = Crop()
        self._clip_color = QtGui.QColor(DEFAULT_CLIP_COLOR)
        self._nonfinite_colors: dict[NonfiniteKind, QtGui.QColor] = {
            kind: QtGui.QColor(color) for kind, color in MarkerStyle().colors()}
        self._profile_color_2d = QtGui.QColor(DEFAULT_PROFILE_COLOR)
        self._profile_color_3d = QtGui.QColor(DEFAULT_PROFILE_COLOR)
        self._pool = QtCore.QThreadPool(self)
        self._pool.setMaxThreadCount(2)
        self._rebuild = QtCore.QTimer(self)
        self._rebuild.setSingleShot(True)
        self._rebuild.setInterval(REBUILD_DELAY_MS)
        self._rebuild.timeout.connect(self._request_frame)

        self.setupUi(self)
        ButtonIcon.OPEN.apply_to(self.open_file_button)
        ButtonIcon.FIT.apply_to(self.fit_views_button)
        ButtonIcon.APPLY.apply_to(self.crop_apply, self.viewer_controls_apply_filter)
        ButtonIcon.RESET.apply_to(self.crop_reset)
        ButtonIcon.REVERT.apply_to(self.revert_value_bounds)
        self.right_layout = self.right_panel.right_layout
        self.vertical = self.right_panel.vertical
        self.tabs = self.right_panel.tabs
        self.primary_view = self.right_panel.primary_view
        self.image_view = self.right_panel.image_view
        self.secondary_view = self.right_panel.secondary_view
        self.surface_view = self.right_panel.surface_view
        self.raw_view = self.right_panel.raw_view
        self.profile_area = self.right_panel.profile_area
        self.profile_layout = self.right_panel.profile_layout
        self.profile_controls = self.right_panel.profile_controls
        self.profile_direction = self.right_panel.profile_direction
        self.profile_index = self.right_panel.profile_index
        self.profile_slider = self.right_panel.profile_slider
        self.profile_toggle = self.right_panel.profile_toggle
        self.profile_view = self.right_panel.profile_view
        self.overlay_profile = self.right_panel.overlay_profile
        self.hint = self.right_panel.hint
        self.matrix_box.hide()
        self.alignment_box.hide()
        self.overlay_profile.hide()
        self.appearance_storage = QtWidgets.QWidget(self)
        self.appearance_storage.hide()
        self._configure_file_bar()
        self._controls(max_edge)
        self._profile_controls()
        self.tabs.currentChanged.connect(self._tab_changed)
        self.vertical.setSizes(self._matrix_split)
        self.main_split.setSizes([370, 1010])
        self.main_split.setStretchFactor(1, 1)
        self.hint.setText(f"{SIGNAL_HINT} · {SURFACE_HINT}")
        self.export_dialog = MatrixExportDialog(self.export_box, self)
        self.statusBar().messageChanged.connect(self.export_dialog.status.setText)
        self.image_export_dialog = ImageExportDialog(self)
        self.image_export_dialog.buttons.accepted.connect(self._save_image_export)
        self.statusBar().messageChanged.connect(self.image_export_dialog.status.setText)
        self.statusBar().showMessage("Open or drop an NPY, NPZ, MAT, CSV, TXT or image file. All indices are zero-based.")
        self.controls.setEnabled(False)
        self.profile_controls.setEnabled(False)
        self._theme_changed()

    def _configure_file_bar(self) -> None:
        self.archive_key.setEnabled(False)
        self.display_channel.setEnabled(False)
        self.display_channel.currentIndexChanged.connect(self._display_channel_changed)
        self.fit_views_button.clicked.connect(self._fit_views)

    def _controls(self, max_edge: int) -> None:
        self.info.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        axes_box = self.viewer_controls_axes_box
        form = self.viewer_controls_form
        self.axes_box, self.axes_form = axes_box, form
        self.alpha_background_button.clicked.connect(self._choose_alpha_background)
        self.reset_alpha_background.clicked.connect(lambda: self._set_alpha_background(WHITE_BACKGROUND))
        self.axes_form.setRowVisible(self.alpha_background_controls, False)
        self.mode.addItem(OpeningMode.MATRIX.value, ViewMode.MATRIX.value)
        self.mode.addItem(OpeningMode.SIGNAL.value, ViewMode.SIGNAL.value)
        self.mode.addItem(OpeningMode.XY.value, ViewMode.XY.value)
        self.mode.addItem(OpeningMode.CLOUD.value, ViewMode.POINTS.value)
        self.mode.addItem(OpeningMode.RAW.value, ViewMode.RAW.value)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        for combo in (self.x_axis, self.y_axis, self.channel_axis):
            combo.currentIndexChanged.connect(self._axes_changed)
        self.channel.setKeyboardTracking(False)
        self.channel.valueChanged.connect(self._schedule_frame)
        self.coordinate_axis.currentIndexChanged.connect(self._coordinate_layout_changed)
        self.point_color_range.addItems([scale.value for scale in PointColorRange])
        self.point_color_range.setToolTip(COLOR_RANGE_HINT)
        self.point_color_range.currentIndexChanged.connect(self._schedule_frame)
        self.coordinate_columns = [self.coord_x, self.coord_y, self.coord_z]
        self.coordinate_labels = [self.coord_x_label, self.coord_y_label, self.coord_z_label]
        for combo in self.coordinate_columns:
            combo.currentIndexChanged.connect(self._schedule_frame)
        swap = self.viewer_controls_swap
        swap.clicked.connect(self._swap_coordinates)
        self.coordinate_box.hide()
        self.model_coloring.hide()
        self._bind_crop_controls()

        # ── data bounds and separate marker appearance ─────
        self.filter_mode.addItems([mode.value for mode in FilterMode])
        self.filter_mode.currentIndexChanged.connect(self._schedule_frame)
        self.marker_controls = QtWidgets.QGroupBox(self.appearance_storage)
        value_markers_ui = Ui_ValueMarkers()
        value_markers_ui.setupUi(self.marker_controls)
        self.clip_color_button = value_markers_ui.clip_color_button
        self._set_color_icon(self.clip_color_button, self._clip_color)
        self.clip_color_button.clicked.connect(self._choose_clip_color)
        self.highlight_clipped = value_markers_ui.highlight_clipped
        self.highlight_clipped.setChecked(True)
        self.highlight_clipped.toggled.connect(self._markers_changed)
        self.show_nonfinite = value_markers_ui.show_nonfinite
        self.show_nonfinite.toggled.connect(self._markers_changed)
        self.nonfinite_color_row = value_markers_ui.nonfinite_color_row
        nonfinite_colors = value_markers_ui.nonfinite_colors
        self.nonfinite_color_buttons: dict[NonfiniteKind, QtWidgets.QPushButton] = {}
        for kind, color in self._nonfinite_colors.items():
            button = QtWidgets.QPushButton(f"{kind.value} color")
            self._set_color_icon(button, color)
            button.clicked.connect(lambda _checked=False, selected=kind: self._choose_nonfinite_color(selected))
            nonfinite_colors.addWidget(button)
            self.nonfinite_color_buttons[kind] = button
        self.nonfinite_color_row.setEnabled(False)
        self.nonfinite_size = value_markers_ui.nonfinite_size
        self.nonfinite_size.setRange(MIN_MARKER_SIZE, MAX_MARKER_SIZE)
        self.nonfinite_size.setDecimals(1)
        self.nonfinite_size.setSingleStep(0.5)
        self.nonfinite_size.setValue(DEFAULT_MARKER_SIZE)
        self.nonfinite_size.setSuffix(" px")
        self.nonfinite_size.setKeyboardTracking(False)
        self.nonfinite_size.setEnabled(False)
        self.nonfinite_size.valueChanged.connect(self._markers_changed)
        filter_hint = self.viewer_controls_filter_hint
        self.filter_hint = filter_hint
        apply_filter = self.viewer_controls_apply_filter
        self.apply_value_bounds = apply_filter
        apply_filter.clicked.connect(self._schedule_frame)
        self.revert_value_bounds.clicked.connect(self._reset_value_bounds)
        for entry in (self.filter_low, self.filter_high):
            entry.returnPressed.connect(self._schedule_frame)
        self._export_controls()

        self.magnitude_controls.hide()
        display_box = QtWidgets.QGroupBox(self.appearance_storage)
        color_settings_ui = Ui_ColorSettings()
        color_settings_ui.setupUi(display_box)
        ButtonIcon.RESET.apply_to(color_settings_ui.reset_limits)
        display = color_settings_ui.display
        self.display_box, self.display_form = display_box, display
        self.db_floor.setRange(-600, -1)
        self.db_floor.setValue(-120)
        self.db_floor.setSuffix(" dB")
        self.db_floor.setKeyboardTracking(False)
        self.db_floor.valueChanged.connect(self._schedule_frame)
        self.image_controls = QtWidgets.QGroupBox(self.appearance_storage)
        image_settings_ui = Ui_ImageSettings()
        image_settings_ui.setupUi(self.image_controls)
        self.image_form = image_settings_ui.image_form
        self.image_style = image_settings_ui.image_style
        self.image_style.addItems([style.value for style in ImageStyle])
        self.image_style.currentIndexChanged.connect(self._presentation_changed)
        self.image_point_size = image_settings_ui.image_point_size
        self.image_point_size.setRange(MIN_POINT_SIZE, MAX_POINT_SIZE)
        self.image_point_size.setSingleStep(0.5)
        self.image_point_size.setValue(DEFAULT_POINT_SIZE)
        self.image_point_size.setSuffix(" px")
        self.image_point_size.setKeyboardTracking(False)
        self.image_point_size.valueChanged.connect(self._presentation_changed)
        self.colormap = color_settings_ui.colormap
        self.settings_color_axis = color_settings_ui.color_axis
        self.settings_color_axis.setToolTip(self.color_axis.toolTip())
        for combo in (self.color_axis, self.settings_color_axis):
            combo.addItems([axis.name for axis in Axis])
            combo.setCurrentIndex(Axis.Z)
        self.color_axis.currentIndexChanged.connect(self._color_axis_changed)
        self.settings_color_axis.currentIndexChanged.connect(self.color_axis.setCurrentIndex)
        self.colormap.addItems(COLORMAPS)
        self.colormap.currentIndexChanged.connect(self._presentation_changed)
        self.color_low, self.color_high = QtWidgets.QLineEdit(), QtWidgets.QLineEdit()
        self.color_low.setPlaceholderText("Auto minimum")
        self.color_high.setPlaceholderText("Auto maximum")
        display.insertRow(display.rowCount() - 2, "Color minimum", self.color_low)
        display.insertRow(display.rowCount() - 2, "Color maximum", self.color_high)
        for entry in (self.color_low, self.color_high):
            entry.editingFinished.connect(self._presentation_changed)
        self.color_range_lock = color_settings_ui.color_range_lock
        self.color_range_lock.toggled.connect(self._color_range_lock_changed)
        self.background_controls = QtWidgets.QWidget(self.appearance_storage)
        background_controls_ui = Ui_BackgroundControls()
        background_controls_ui.setupUi(self.background_controls)
        self.theme = background_controls_ui.theme
        self.theme.addItems(["Dark", "Light"])
        self.theme.setCurrentIndex(1)
        self.theme.currentIndexChanged.connect(self._theme_changed)
        self.surface_background_button = background_controls_ui.surface_background_button
        self.reset_surface_background = background_controls_ui.reset_surface_background
        self.surface_background_button.setToolTip(self.model_background_button.toolTip())
        self.reset_surface_background.setToolTip(self.reset_model_background.toolTip())
        for button in (self.surface_background_button, self.model_background_button):
            button.clicked.connect(self._choose_surface_background)
        for reset in (self.reset_surface_background, self.reset_model_background):
            reset.clicked.connect(lambda: self.set_surface_background(DEFAULT_SURFACE_BACKGROUND))
        self.set_surface_background(DEFAULT_SURFACE_BACKGROUND)
        reset_limits = color_settings_ui.reset_limits
        self.reset_limits_button = reset_limits
        reset_limits.clicked.connect(self._reset_color_limits)

        surface_box = QtWidgets.QGroupBox(self.appearance_storage)
        surface_settings_ui = Ui_SurfaceSettings()
        surface_settings_ui.setupUi(surface_box)
        self.surface_style = surface_settings_ui.surface_style
        self.surface_style.addItems([style.value for style in SurfaceStyle])
        self.surface_style.currentIndexChanged.connect(self._presentation_changed)
        self.glossy_material = surface_settings_ui.glossy_material
        self.glossy_color_map = surface_settings_ui.glossy_color_map
        self.original_colors = surface_settings_ui.original_colors
        for mode in (SurfaceColoring.SCALAR, SurfaceColoring.GLOSSY):
            self.model_color_mode.addItem(mode.value, mode.value)
        self.model_color_mode.setItemData(self.model_color_mode.findData(SurfaceColoring.GLOSSY.value),
                                          self.glossy_material.toolTip(), QtCore.Qt.ItemDataRole.ToolTipRole)
        self.face_edges = surface_settings_ui.face_edges
        self.face_edges.setToolTip(self.model_edges.toolTip())
        self.surface_form = surface_settings_ui.surface
        self.light_source = surface_settings_ui.light_source
        self.model_light_source.setToolTip(self.light_source.toolTip())
        for combo in (self.model_light_source, self.light_source):
            combo.addItems([source.value for source in LightSource])
            combo.currentTextChanged.connect(self._set_light_source)
        for combo in (self.model_edges, self.face_edges):
            combo.addItems([item.value for item in FaceEdges])
            combo.currentTextChanged.connect(self._set_face_edges)
        self.mesh_lines = surface_settings_ui.mesh_lines
        self.mesh_lines.setChecked(self.surface_view.show_mesh_lines)
        self.mesh_lines.toggled.connect(self._set_mesh_lines)
        self.material_color_button = surface_settings_ui.material_color_button
        self.material_properties_button = surface_settings_ui.material_properties_button
        self.material_properties_button.setToolTip(self.model_properties_button.toolTip())
        self.clear_material = surface_settings_ui.clear_material
        self.model_material_button.setToolTip(self.material_color_button.toolTip())
        self.model_material_button.clicked.connect(self._choose_material_color)
        for clear_button in (self.clear_material, self.model_clear_material):
            clear_button.clicked.connect(lambda: self._set_material_color(None))
        self.glossy_material.toggled.connect(lambda on: self._set_surface_coloring(
            SurfaceColoring.GLOSSY if on else SurfaceColoring.SCALAR))
        self.glossy_color_map.toggled.connect(lambda on: self._set_surface_coloring(
            SurfaceColoring.SCALAR_GLOSSY if on else SurfaceColoring.SCALAR))
        self.original_colors.toggled.connect(lambda on: self._set_surface_coloring(
            SurfaceColoring.ORIGINAL if on else SurfaceColoring.SCALAR))
        self.model_color_mode.currentIndexChanged.connect(
            lambda: self._set_surface_coloring(SurfaceColoring(self.model_color_mode.currentData())))
        self.material_color_button.clicked.connect(self._choose_material_color)
        sampling = self.viewer_controls_sampling
        self.sampling_form = sampling
        self.max_edge.setRange(AUTO_EDGE, MAX_QT_INDEX)
        self.max_edge.setSingleStep(128)
        self.max_edge.setSpecialValueText("Auto")
        self.max_edge.setValue(max_edge)
        self.max_edge.setKeyboardTracking(False)
        self.max_edge.valueChanged.connect(self._schedule_frame)
        self.max_points.setRange(AUTO_POINTS, MAX_QT_INDEX)
        self.max_points.setSpecialValueText("Auto")
        self.max_points.setValue(DEFAULT_MAX_POINTS)
        self.max_points.setKeyboardTracking(False)
        self.max_points.valueChanged.connect(self._schedule_frame)
        self._sampling_edits: dict[QtWidgets.QSpinBox, str] = {}
        for button, field, choices in (
            (self.grid_sampling_presets, self.max_edge, (("Auto", AUTO_EDGE), ("All samples", 0), ("512", 512), ("1024", 1024))),
            (self.cloud_sampling_presets, self.max_points, (("Auto", AUTO_POINTS), ("All points", 0),
                                                           ("50,000", 50_000), ("200,000", 200_000), ("1,000,000", 1_000_000))),
        ):
            field.lineEdit().textEdited.connect(lambda text, spin=field: self._sampling_edits.update({spin: text}))
            field.valueChanged.connect(lambda value, spin=field: self._sampling_changed(spin, value))
            field.editingFinished.connect(lambda spin=field: self._finish_sampling_edit(spin))
            button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
            presets = QtWidgets.QMenu(button)
            for name, value in choices:
                action = presets.addAction(name)
                action.triggered.connect(lambda _checked=False, spin=field, limit=value: self._select_sampling_preset(spin, limit))
            button.setMenu(presets)
        self.point_size = surface_settings_ui.point_size
        self.point_size.setRange(MIN_POINT_SIZE, MAX_POINT_SIZE)
        self.point_size.setSingleStep(0.5)
        self.point_size.setSuffix(" px")
        self.point_size.setKeyboardTracking(False)
        self.point_size.setValue(DEFAULT_POINT_SIZE)
        self.point_size.valueChanged.connect(self._presentation_changed)
        self.auto_height = surface_settings_ui.auto_height
        self.auto_height.setChecked(True)
        self.auto_height.toggled.connect(self._auto_height_changed)
        self.height_scale = surface_settings_ui.height_scale
        self.height_scale.setDecimals(9)
        self.height_scale.setRange(10.0 ** HEIGHT_MIN_EXPONENT, 10.0 ** HEIGHT_MAX_EXPONENT)
        self.height_scale.setValue(1)
        self.height_scale.setKeyboardTracking(False)
        self.height_scale.setEnabled(False)
        self.height_scale.valueChanged.connect(self._height_changed)
        self.height_slider = surface_settings_ui.height_slider
        self.height_slider.setRange(HEIGHT_MIN_EXPONENT * HEIGHT_SLIDER_STEPS_PER_DECADE,
                                    HEIGHT_MAX_EXPONENT * HEIGHT_SLIDER_STEPS_PER_DECADE)
        self.height_slider.setValue(0)
        self.height_slider.setEnabled(False)
        self.height_slider.valueChanged.connect(self._height_slider_changed)
        self.parallel = surface_settings_ui.parallel
        self.parallel.toggled.connect(self._projection_changed)
        hint = self.viewer_controls_hint
        self.sampling_hint = hint
        self.surface_controls = surface_box

    def sync_model_color_mode(self, *, overlay: bool, colored: bool) -> None:
        """Keep the selected mode stable when the available colors or overlay label change."""
        combo = self.model_color_mode
        tooltip = QtCore.Qt.ItemDataRole.ToolTipRole
        with QtCore.QSignalBlocker(combo):
            scalar = SurfaceColoring.SCALAR.value
            combo.setItemText(combo.findData(scalar), "Solid colors" if overlay else scalar)
            mapped = SurfaceColoring.SCALAR_GLOSSY.value
            index = combo.findData(mapped)
            if not overlay and index < 0:
                combo.insertItem(1, mapped, mapped)
                combo.setItemData(1, self.glossy_color_map.toolTip(), tooltip)
            elif overlay and index >= 0:
                combo.removeItem(index)
            original = SurfaceColoring.ORIGINAL.value
            index = combo.findData(original)
            if colored and index < 0:
                combo.addItem(original, original)
                combo.setItemData(combo.count() - 1, self.original_colors.toolTip(), tooltip)
            elif not colored and index >= 0:
                combo.removeItem(index)
            combo.setCurrentIndex(max(0, combo.findData(self.surface_view.coloring.value)))
            combo.setToolTip(combo.currentData(tooltip) or "")

    def _set_surface_coloring(self, coloring: SurfaceColoring) -> None:
        self.surface_view.set_coloring(coloring)
        self._surface_dirty = True
        self._refresh_surface()

    def _set_light_source(self, text: str) -> None:
        self.surface_view.set_light_source(LightSource(text))
        for combo in (self.model_light_source, self.light_source):
            with QtCore.QSignalBlocker(combo):
                combo.setCurrentText(text)

    def _set_face_edges(self, text: str) -> None:
        self.surface_view.set_face_edges(FaceEdges(text))
        for combo in (self.model_edges, self.face_edges):
            with QtCore.QSignalBlocker(combo):
                combo.setCurrentText(text)
        self._surface_dirty = True
        self._refresh_surface()

    def _set_mesh_lines(self, visible: bool) -> None:
        self.surface_view.set_mesh_lines(visible)
        self._surface_dirty = True
        self._refresh_surface()

    def _material_override(self) -> str | None:
        return self.surface_view.canvas.material.color

    def _sync_material_controls(self, enabled: bool) -> None:
        override = self._material_override()
        text = override.upper() if override else "Auto…"
        icon = color_swatch_icon(QtGui.QColor(override)) if override else QtGui.QIcon()
        for button in (self.material_color_button, self.model_material_button):
            button.setText(f"Material color: {text}" if button is self.material_color_button else text)
            button.setIcon(icon)
            button.setEnabled(enabled)
        for clear_button in (self.clear_material, self.model_clear_material):
            clear_button.setEnabled(enabled and override is not None)

    def _set_material_color(self, color: str | None) -> None:
        self.surface_view.set_material_color(color)
        self._sync_material_controls(self.glossy_material.isChecked())

    def _choose_material_color(self) -> None:
        initial = self._material_override() or DEFAULT_MATERIAL_COLOR
        color = QtWidgets.QColorDialog.getColor(QtGui.QColor(initial), self, "Material color")
        if color.isValid():
            self._set_material_color(color.name())

    def set_surface_background(self, color: str) -> None:
        """Update the window's 3D background and both color swatches."""
        selected = QtGui.QColor(color)
        if not selected.isValid():
            return
        name = selected.name()
        self.surface_view.set_background_color(name)
        for button in (self.surface_background_button, self.model_background_button):
            self._set_color_icon(button, selected)
            button.setText(name.upper())
        for reset in (self.reset_surface_background, self.reset_model_background):
            reset.setEnabled(name != DEFAULT_SURFACE_BACKGROUND)

    def _choose_surface_background(self) -> None:
        previous = self.surface_view.canvas.background_color.hex_rgb
        dialog = QtWidgets.QColorDialog(QtGui.QColor(previous), self)
        dialog.setWindowTitle("3D background")
        dialog.currentColorChanged.connect(lambda color: self.set_surface_background(color.name()))
        try:
            accepted = dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted
            self.set_surface_background(dialog.selectedColor().name() if accepted else previous)
        finally:
            dialog.deleteLater()

    def _choose_alpha_background(self) -> None:
        if self.document is None:
            return
        initial = QtGui.QColor(*self.document.alpha_background)
        color = QtWidgets.QColorDialog.getColor(initial, self, "Grayscale alpha background")
        if color.isValid():
            self._set_alpha_background((color.red(), color.green(), color.blue()))

    def _set_alpha_background(self, rgb: tuple[int, int, int]) -> None:
        document = self.document
        if (document is None or document.image_source is None or document.key not in ALPHA_GRAYSCALE
                or document.alpha_background == rgb):
            return
        key = document.key
        self._rebuild.stop()
        self._latest[JobKind.FRAME] = -1
        self.controls.setEnabled(False)
        self._submit(JobKind.LOAD, lambda: select_image_member(replace(document, alpha_background=rgb), key))

    def _choose_clip_color(self) -> None:
        color = QtWidgets.QColorDialog.getColor(self._clip_color, self, "Clipping color")
        if color.isValid():
            self._clip_color = color
            self._set_color_icon(self.clip_color_button, color)
            self.image_view.set_clip_color(color)
            self.profile_view.set_clip_color(color)
            self.surface_view.set_clip_color(color.name())

    def _marker_style(self) -> MarkerStyle:
        return MarkerStyle(self.show_nonfinite.isChecked(), self.highlight_clipped.isChecked(),
                           self._nonfinite_colors[NonfiniteKind.POSITIVE].name(),
                           self._nonfinite_colors[NonfiniteKind.NEGATIVE].name(),
                           self._nonfinite_colors[NonfiniteKind.NAN].name(), self.nonfinite_size.value())

    def _sync_marker_controls(self) -> None:
        cloud = self.mode.currentData() == ViewMode.POINTS.value
        can_crop = self.document is not None and self.document.supports_crop
        self.crop_box.setEnabled(can_crop)
        self.viewer_controls_filter_box.setEnabled(can_crop)
        phase = (self.document is not None and self.document.is_complex
                 and self.display_channel.currentData() == Component.PHASE)
        for widget in (self.filter_low, self.filter_high, self.filter_mode, self.apply_value_bounds,
                       self.revert_value_bounds, self.highlight_clipped):
            widget.setEnabled(can_crop and not phase)
        self.filter_hint.setText("Phase does not use Z/value bounds. X/Y cropping remains available." if phase else
                                "Clamp retains boundary values. Highlighting is optional; nonfinite and clipped samples stay excluded from derivatives.")
        self.show_nonfinite.setEnabled(not cloud)
        self.nonfinite_color_row.setEnabled(self.show_nonfinite.isChecked() and not cloud)
        self.nonfinite_size.setEnabled(self.show_nonfinite.isChecked() and not cloud)
        self.clip_color_button.setEnabled(can_crop and self.highlight_clipped.isChecked() and not phase)

    def _choose_nonfinite_color(self, kind: NonfiniteKind) -> None:
        color = QtWidgets.QColorDialog.getColor(self._nonfinite_colors[kind], self, f"{kind.value} marker color")
        if color.isValid():
            self._nonfinite_colors[kind] = color
            self._set_color_icon(self.nonfinite_color_buttons[kind], color)
            self._markers_changed()

    def _markers_changed(self) -> None:
        """Apply appearance options without rebuilding samples or derivatives."""
        self._sync_marker_controls()
        style = self._marker_style()
        self.image_view.set_marker_style(style)
        self.profile_view.set_marker_style(style)
        if self.surface_view.highlight_clipped != style.highlight_clipped:
            self._surface_dirty = True
            self._refresh_surface()

    def _bind_crop_controls(self) -> None:
        form = self.index_crop_form
        self.crop_form = form
        form.setRowVisible(self.crop_point_x_label, False)
        form.setRowVisible(self.crop_point_y_label, False)
        for field in (self.crop_point_x_min, self.crop_point_x_max, self.crop_point_y_min, self.crop_point_y_max):
            field.setToolTip("Inclusive source coordinate. Leave blank for no limit.")
            field.returnPressed.connect(self._apply_crop)
        for spin in (self.crop_x_start, self.crop_x_end, self.crop_y_start, self.crop_y_end):
            spin.setRange(0, MAX_QT_INDEX)
            spin.setKeyboardTracking(False)
        self.crop_apply.clicked.connect(self._apply_crop)
        self.crop_reset.clicked.connect(self._reset_crop)

    def _export_controls(self) -> QtWidgets.QGroupBox:
        """Build the single export entry point, using the applied viewer settings."""
        self.export_box = QtWidgets.QGroupBox()
        ui = Ui_ExportControls()
        ui.setupUi(self.export_box)
        ButtonIcon.SAVE_AS.apply_to(ui.export_save)
        self.export_form = ui.export_form
        self.export_target = ui.export_target
        for target in ExportTarget:
            self.export_target.addItem(target.value, target.value)
        self.export_xy = ui.export_xy
        self.export_xy.setChecked(True)
        self.export_z = ui.export_z
        self.export_z.setChecked(True)
        self.export_complex = ui.export_complex
        self.export_complex.setChecked(True)
        self.export_complex.hide()
        self.export_layout = ui.export_layout
        self.export_ply_precision = ui.export_ply_precision
        self.export_ply_precision.addItems([option.value for option in PlyPrecision])
        self.export_form.setRowVisible(self.export_ply_precision, False)
        self.export_ply_colors = ui.export_ply_colors
        self.export_form.setRowVisible(self.export_ply_colors, False)
        self.export_format = ui.export_format
        self._exporting_geometry = False
        self._last_export_settings = {False: (ExportFormat.NPY, ExportLayout.ARRAY),
                                      True: (ExportFormat.PLY, ExportLayout.XYZ_COLUMNS)}
        for format_ in ExportFormat:
            if format_ != ExportFormat.NPZ:
                self.export_format.addItem(format_.value.upper(), format_.value)
        self.export_hint = ui.export_hint
        self.export_save = ui.export_save
        self.export_save.clicked.connect(self._save_export)
        self.export_target.currentIndexChanged.connect(self._sync_export_controls)
        self.export_format.currentIndexChanged.connect(self._sync_export_controls)
        self.export_layout.currentIndexChanged.connect(self._sync_export_controls)
        self.export_complex.toggled.connect(self._sync_export_controls)
        self.export_box.setEnabled(False)
        return self.export_box

    def _sync_export_formats(self, geometry: bool) -> str:
        """Switch format lists and return the layout last used for this type of data."""
        if geometry == self._exporting_geometry:
            return self.export_layout.currentText()
        if self.export_layout.count():
            self._last_export_settings[self._exporting_geometry] = (
                ExportFormat(self.export_format.currentData()), ExportLayout(self.export_layout.currentText()))
        self._exporting_geometry = geometry
        preferred, layout = self._last_export_settings[geometry]
        formats = [(item.value, item.value.upper()) for item in ExportFormat if item != ExportFormat.NPZ
                   and not (geometry and item in (ExportFormat.PNG, ExportFormat.BMP))]
        sync_export_choices(self.export_format, formats, preferred.value)
        return layout.value

    def _sync_export_targets(self, targets: list[ExportTarget], geometry: str = "") -> ExportTarget:
        """Keep target IDs stable when switching between matrix and geometry labels."""
        labels = {ExportTarget.RESULT: f"Current {geometry}", ExportTarget.ORIGINAL: f"Original {geometry}"} if geometry else {}
        sync_export_choices(self.export_target, [(item.value, labels.get(item, item.value)) for item in targets])
        return ExportTarget(self.export_target.currentData())

    def _sync_export_controls(self) -> None:
        """Offer slice and coordinate layouts only for compatible current data."""
        document, frame, selection = self.document, self.frame, self.frame_selection
        if document is None or frame is None or selection is None or document.is_text:
            self.export_save.setEnabled(False)
            return
        matrix = selection.mode == ViewMode.MATRIX
        channel_only = self._export_channel_only()
        all_channels = self._export_all_channels()
        geometry = selection.mode == ViewMode.POINTS
        previous_layout = self._sync_export_formats(geometry)
        targets = [ExportTarget.RESULT] if channel_only else [ExportTarget.RESULT, ExportTarget.ORIGINAL]
        if matrix:
            targets.insert(1, ExportTarget.SLICE)
        target = self._sync_export_targets(targets, selection.opening_mode(document).data_name if geometry else "")
        original = target == ExportTarget.ORIGINAL
        all_channels = all_channels and target != ExportTarget.SLICE
        complex_input = document.is_complex
        keep_complex = complex_input and not channel_only and (original or all_channels or self.export_complex.isChecked())
        self.export_xy.setEnabled(document.supports_crop and not original)
        self.export_z.setEnabled(document.supports_crop and not original and not keep_complex)
        self.export_form.setRowVisible(self.export_complex, complex_input and not original and not channel_only and not all_channels)
        crop_label = "Apply X / Y crop" if matrix else "Apply sample-index crop"
        if selection.mode == ViewMode.POINTS:
            crop_label = "Apply point index and X / Y crop"
        self.export_xy.setText(crop_label)
        self.export_z.setText("Apply Z bounds" if geometry else "Apply value bounds (Z / signal Y)")
        choices = [ExportLayout.ARRAY]
        shape = ((document.image_source.pixels.shape if document.image_source is not None else document.array.shape)
                 if all_channels else document.array.shape if original else frame.scalar.shape)
        complex_source = keep_complex
        signal = (len(shape) == 1 if original else
                  target == ExportTarget.SLICE or selection.mode in (ViewMode.SIGNAL, ViewMode.XY))
        if not complex_source and not all_channels:
            if signal:
                choices.extend((ExportLayout.XY_COLUMNS, ExportLayout.XY_ROWS))
            elif (len(shape) == 2 if original else matrix or selection.mode == ViewMode.POINTS):
                choices.extend((ExportLayout.XYZ_COLUMNS, ExportLayout.XYZ_ROWS))
        format_ = ExportFormat(self.export_format.currentData())
        ply_supported = ExportLayout.XYZ_COLUMNS in choices
        self.export_form.setRowVisible(self.export_layout, not (geometry and format_ == ExportFormat.PLY))
        self.export_form.setRowVisible(self.export_ply_precision, format_ == ExportFormat.PLY and ply_supported)
        self.export_form.setRowVisible(self.export_ply_colors, format_ == ExportFormat.PLY and ply_supported
                                       and selection.has_model_colors(document))
        if format_ == ExportFormat.PLY and ply_supported:
            choices = [ExportLayout.XYZ_COLUMNS]
        sync_export_choices(self.export_layout, [(item.value, item.value) for item in choices], previous_layout)
        text_format = format_ in (ExportFormat.CSV, ExportFormat.TXT)
        image_format = format_ in (ExportFormat.PNG, ExportFormat.BMP)
        supported = not (len(shape) > 2
                         and (text_format or format_ == ExportFormat.XLSX))
        hint = ("Original source values; ignores crop and bounds. Array layout keeps the source shape."
                if original else "Full resolution, current displayed component. Bounds use the applied Clamp / Hide mode; gaps become NaN.")
        if geometry:
            hint = ("Full source, ignoring crop and Z bounds." if original else
                    "Full resolution before display sampling. Only the selected crop and Z bounds are applied.")
            if not document.supports_crop:
                hint = "Full imported geometry. Cropping is disabled for PLY models."
            if format_ != ExportFormat.PLY:
                hint += ("\nSource array only." if original and self.export_layout.currentText() == ExportLayout.ARRAY
                         else "\nXYZ coordinates only.")
                hint += " Use PLY to include separate colors, edges and faces."
        elif not document.supports_crop:
            hint = "Full PLY vertex table. Open points only to enable cropping."
        if all_channels:
            hint = ("All source channels, preserving their original order and axes."
                    " Crop applies to the spatial/sample axes; value bounds apply independently to every channel."
                    if not original else "All original source channels; ignores crop and bounds.")
        elif frame.composite and not original:
            hint = f"{hint}\nColor views export grayscale. Select an individual image channel to export it."
        if keep_complex and not original:
            hint = "Full-resolution complex values, with optional XY crop. Value bounds are not applied."
        if complex_input:
            hint = f"{hint}\n" + ("Complex source detected: NPY / MAT retain both real and imaginary parts in one matrix." if keep_complex else
                                    f"Exports {selection.component.value}; choose Selected matrix to preserve complex source values.")
        if complex_source and text_format:
            hint = f"{hint}\nCreates two files: *_real.{format_.value} and *_imag.{format_.value}."
        if complex_source and format_ == ExportFormat.XLSX:
            hint = f"{hint}\nOne workbook with matrix_real and matrix_imag worksheets."
        if not supported:
            hint = f"{hint}\nText / Excel support 1D/2D only. Select an image channel or use NPY / MAT."
        if self.export_layout.currentText() in (ExportLayout.XYZ_COLUMNS, ExportLayout.XYZ_ROWS):
            description = "XYZ uses the assigned coordinate columns/rows." if selection.mode == ViewMode.POINTS else "XYZ = source column, row, value."
            hint = f"{hint}\n{description} Nonfinite points are omitted."
        if format_ == ExportFormat.PLY:
            supported = ply_supported
            hint += (f"\n{PLY_EXPORT_HINT}" if supported else
                     "\nPLY requires a point cloud or a real 2D matrix in XYZ layout.")
        if format_ == ExportFormat.MAT:
            hint = f"{hint}\nMAT variable: matrix. 1D arrays are saved as column vectors."
        if format_ == ExportFormat.XLSX:
            hint = f"{hint}\n1D arrays become columns. Large integers and NaN/Inf use numeric text to preserve values."
        if image_format:
            source = document.image_source
            supported = (matrix and target != ExportTarget.SLICE and not keep_complex
                         and (len(shape) == 2 or (all_channels and source is not None))
                         and self.export_layout.currentText() == ExportLayout.ARRAY)
            if not supported:
                hint += "\nChoose a real 2D matrix or image in Array layout. For plots or overlays, use Export figure."
            elif source is not None:
                dtype = source.pixels.dtype
                issue = image_export_error(dtype, len(source.channels) if all_channels else 1, format_)
                if issue:
                    supported = False
                    hint += f"\n{issue}"
                else:
                    hint += "\nContinue to image settings to choose bit depth and pixel mapping."
            else:
                hint = f"{hint}\nPNG/BMP: 8-bit grayscale, finite min/max normalized to 0/255 after crop/bounds. Constant values and NaN/Inf are black. One source cell per pixel; no axes or colormap."
        self.export_save.setText("Image settings…" if image_format and document.image_source is not None else "Export…")
        self.export_hint.setText(hint)
        self.export_save.setEnabled(supported and not self._export_busy
                                    and (target != ExportTarget.SLICE or self._profile_selected))

    def _export_channel_only(self) -> bool:
        """Return whether the workspace explicitly requested its current channel."""
        return False

    def _export_all_channels(self) -> bool:
        """Return whether the workspace requested all stored source channels."""
        return False

    def _export_parent(self) -> QtWidgets.QWidget:
        """Parent save dialogs to the visible modal export window, if any."""
        if self.image_export_dialog.isVisible():
            return self.image_export_dialog
        return self.export_dialog if self.export_dialog.isVisible() else self

    def _configure_crop(self) -> None:
        document = self.document
        if document is None:
            return
        x_axis, y_axis = self.x_axis.currentIndex(), self.y_axis.currentIndex()
        if self.mode.currentData() in (ViewMode.XY.value, ViewMode.POINTS.value):
            axis = self.coordinate_axis.currentData()
            if axis is None:
                return
            x_axis = 1 - int(axis)
        if x_axis < 0 or y_axis < 0:
            return
        matrix = self.mode.currentIndex() == 0
        width = document.array.shape[x_axis]
        height = document.array.shape[y_axis] if matrix else 1
        for start, end, extent in ((self.crop_x_start, self.crop_x_end, width),
                                    (self.crop_y_start, self.crop_y_end, height)):
            start.setRange(0, min(extent - 1, MAX_QT_INDEX))
            end.setRange(0, min(extent - 1, MAX_QT_INDEX))
            start.setValue(0)
            end.setValue(min(extent - 1, MAX_QT_INDEX))
        self.crop_y_start.setEnabled(matrix)
        self.crop_y_end.setEnabled(matrix)
        self.crop_form.setRowVisible(1, matrix)
        cloud = self.mode.currentData() == ViewMode.POINTS.value
        self.crop_form.setRowVisible(self.crop_point_x_label, cloud)
        self.crop_form.setRowVisible(self.crop_point_y_label, cloud)
        self.crop_box.setTitle("Crop point cloud (inclusive)" if cloud else "Crop by source index (inclusive)")
        self.crop_x_fields_label.setText("Point index" if cloud else "X range")
        for field in (self.crop_point_x_min, self.crop_point_x_max, self.crop_point_y_min, self.crop_point_y_max):
            field.clear()
        self._crop = Crop()

    def _apply_crop(self) -> None:
        if self.document is None or not self.document.supports_crop:
            return
        matrix = self.mode.currentIndex() == 0
        x_start, x_end = self.crop_x_start.value(), self.crop_x_end.value()
        y_start, y_end = self.crop_y_start.value(), self.crop_y_end.value()
        if x_start > x_end or (matrix and y_start > y_end):
            self.statusBar().showMessage("Invalid crop: each start index must be no greater than its end index.")
            return
        try:
            crop = Crop(x_start, x_end, y_start if matrix else 0, y_end if matrix else None)
            if self.mode.currentData() == ViewMode.POINTS.value:
                crop = replace(crop, point_x=(self._bound(self.crop_point_x_min), self._bound(self.crop_point_x_max)),
                               point_y=(self._bound(self.crop_point_y_min), self._bound(self.crop_point_y_max)))
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "Invalid coordinate crop", str(exc))
            return
        self._crop = crop
        self._reset_pending = True
        self._schedule_frame()

    def _reset_crop(self) -> None:
        if self.document is None or not self.document.supports_crop:
            return
        self._configure_crop()
        self._reset_pending = True
        self._schedule_frame()

    def _profile_controls(self) -> None:
        self.profile_direction.currentIndexChanged.connect(self._profile_direction_changed)
        self.profile_index.setKeyboardTracking(False)
        self.profile_index.valueChanged.connect(self.profile_slider.setValue)
        self.profile_slider.valueChanged.connect(self.profile_index.setValue)
        self.profile_index.valueChanged.connect(self._profile_index_changed)
        self.profile_index.selection_requested.connect(self._profile_index_changed)
        self.profile_slider.sliderReleased.connect(self._profile_slider_released)
        self.profile_toggle.clicked.connect(self._toggle_profile_selection)

        # ── independent image/3D marker appearance ──────────
        self.slice_appearance = QtWidgets.QGroupBox(self.appearance_storage)
        slice_appearance_ui = Ui_SliceAppearance()
        slice_appearance_ui.setupUi(self.slice_appearance)
        self.profile_color_2d_button = QtWidgets.QPushButton("2D color")
        self.profile_color_3d_button = slice_appearance_ui.profile_color_3d_button
        self._set_color_icon(self.profile_color_2d_button, self._profile_color_2d)
        self._set_color_icon(self.profile_color_3d_button, self._profile_color_3d)
        self.profile_color_2d_button.clicked.connect(self._choose_profile_color_2d)
        self.profile_color_3d_button.clicked.connect(self._choose_profile_color_3d)
        self.image_form.addRow("Slice marker color", self.profile_color_2d_button)
        self.profile_style = slice_appearance_ui.profile_style
        self.profile_style.addItems([style.value for style in ProfileStyle])
        self.profile_style.currentIndexChanged.connect(self._profile_appearance_changed)
        self.profile_lift = slice_appearance_ui.profile_lift
        self.profile_lift.setRange(0, 1000)
        self.profile_lift.setDecimals(2)
        self.profile_lift.setValue(DEFAULT_PROFILE_LIFT * 100)
        self.profile_lift.setPrefix("Lift: ")
        self.profile_lift.setSuffix(" %")
        self.profile_lift.setKeyboardTracking(False)
        self.profile_lift.valueChanged.connect(self._profile_appearance_changed)
        self.profile_opacity = slice_appearance_ui.profile_opacity
        self.profile_opacity.setRange(1, 100)
        self.profile_opacity.setValue(round(DEFAULT_SECTION_OPACITY * 100))
        self.profile_opacity.setPrefix("Opacity: ")
        self.profile_opacity.setSuffix(" %")
        self.profile_opacity.valueChanged.connect(self._profile_appearance_changed)
        self.profile_style_options = slice_appearance_ui.profile_style_options

    @staticmethod
    def _set_color_icon(button: QtWidgets.QPushButton, color: QtGui.QColor) -> None:
        button.setIcon(color_swatch_icon(color))

    def _choose_profile_color_2d(self) -> None:
        color = QtWidgets.QColorDialog.getColor(self._profile_color_2d, self, "2D selection color")
        if color.isValid():
            self._profile_color_2d = color
            self._set_color_icon(self.profile_color_2d_button, color)
            self.image_view.set_profile_color(color)

    def _choose_profile_color_3d(self) -> None:
        color = QtWidgets.QColorDialog.getColor(self._profile_color_3d, self, "3D selection color")
        if color.isValid():
            self._profile_color_3d = color
            self._set_color_icon(self.profile_color_3d_button, color)
            self._profile_appearance_changed()

    def _profile_appearance_changed(self) -> None:
        style = ProfileStyle(self.profile_style.currentText())
        self.profile_style_options.setCurrentIndex(0 if style == ProfileStyle.RAISED_CURVE else 1)
        self.surface_view.set_profile_style(style, self._profile_color_3d.name(),
                                            self.profile_lift.value() / 100,
                                            self.profile_opacity.value() / 100)

    def _toggle_profile_selection(self) -> None:
        self._profile_selected = not self._profile_selected
        self._update_profile()

    def _profile_index_changed(self) -> None:
        # Apply the Y fitting preference before replacing samples so disabling
        # automatic fitting preserves the previous slice's scale.
        self._set_profile_auto_y(self._profile_auto_y)
        self._profile_selected = True
        self._update_profile()

    def _profile_slider_released(self) -> None:
        """Allow selecting the retained slider index even without moving it."""
        if not self._profile_selected:
            self._profile_index_changed()

    def _sync_profile_selector(self) -> None:
        """Keep the index blank whenever no slice is selected."""
        self.profile_index.set_empty(not self._profile_selected)
        self.profile_toggle.setText("Clear selection" if self._profile_selected else "Select current")

    def _set_profile_auto_y(self, enabled: bool) -> None:
        """Choose whether slice movements refit Y; X zoom is unaffected."""
        self._profile_auto_y = enabled
        self.profile_view.set_y_auto_range(enabled)

    def _export_profile_index(self) -> int:
        """Return the selected source index, independently of display alignment."""
        return self.profile_index.value()

    def _export_stem(self, suggested: str, options: ExportOptions) -> str:
        """Allow the workspace to include a session alias in the default name."""
        return suggested

    def _open_image_export(self, options: ExportOptions = ExportOptions(target=ExportTarget.ORIGINAL),
                           format_: ExportFormat = ExportFormat.PNG) -> None:
        """Open native pixel settings from the context menu or matrix dialog."""
        document = self.document
        if document is None or document.image_source is None or self._export_busy or not self._export_ready:
            return
        source = document.image_source
        channel = source.member_label(document.key) if document.key else source.layout
        dialog = self.image_export_dialog
        dialog.configure(source, document.path.name, channel, options, format_)
        dialog.exec()

    def _save_image_export(self) -> None:
        try:
            settings = self.image_export_dialog.capture()
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self.image_export_dialog, "Invalid image range", str(exc))
            return
        self._save_selection(settings.options, settings.format, settings)

    def _save_export(self) -> None:
        """Capture export choices, confirm actual destinations, and save in a worker.

        Each file is staged with QSaveFile before replacement. Complex text has
        two actual destinations, both included in the overwrite confirmation.
        Cancelling the dialog writes nothing. Errors are reported by the job.
        """
        document, frame, selection = self.document, self.frame, self.frame_selection
        if document is None or frame is None or selection is None or self._export_busy or not self._export_ready:
            return
        self._sync_export_controls()
        if not self.export_save.isEnabled():
            return
        target = ExportTarget(self.export_target.currentData())
        all_channels = self._export_all_channels() and target != ExportTarget.SLICE
        options = ExportOptions(target,
                                ExportLayout(self.export_layout.currentText()),
                                self.export_xy.isChecked() and self.export_xy.isEnabled(),
                                self.export_z.isChecked() and self.export_z.isEnabled(),
                                self.profile_direction.currentIndex() == 0, self._export_profile_index(),
                                not self._export_channel_only() and (self.export_complex.isChecked() or all_channels),
                                all_channels)
        if options.target == ExportTarget.SLICE and not self._profile_selected:
            return
        format_ = ExportFormat(self.export_format.currentData())
        if document.image_source is not None and format_ in (ExportFormat.PNG, ExportFormat.BMP):
            self._open_image_export(options, format_)
            return
        self._save_selection(options, format_)

    def _save_selection(self, options: ExportOptions, format_: ExportFormat,
                        image: ImageExportSettings | None = None) -> None:
        """Share snapshot preparation, destination checks and staging across both dialogs."""
        document, frame, selection = self.document, self.frame, self.frame_selection
        if document is None or frame is None or selection is None or self._export_busy or not self._export_ready:
            return
        try:
            snapshot = prepare_export(document, selection, frame, options)
            snapshot = replace(snapshot, stem=self._export_stem(snapshot.stem, options))
            if image is not None:
                snapshot = replace(snapshot, image_depth=image.depth, image_range=image.input_range)
        except (ValueError, MemoryError) as exc:
            QtWidgets.QMessageBox.warning(self._export_parent(), "Cannot export data", str(exc))
            return
        directory = self._export_directory or document.path.parent
        default_path = directory / f"{snapshot.stem}.{format_.value}"
        # Avoid suggesting a name that already exists, including split text files.
        suffix = 2
        while any(path.exists() for path in output_paths(default_path, snapshot.values, format_)):
            default_path = directory / f"{snapshot.stem}_{suffix}.{format_.value}"
            suffix += 1
        defaults = output_paths(default_path, snapshot.values, format_)
        subject = "image" if image else selection.opening_mode(document).data_name
        choices = self._choose_export_files(defaults, format_, f"Export {subject}")
        if choices is None:
            return
        destinations = tuple(path for path, _ in choices)
        if not self._confirm_export_destinations(destinations):
            return
        self._export_directory = destinations[-1].parent
        self._export_busy = True
        if image is not None:
            self.image_export_dialog.set_busy(True)
        self.export_box.setEnabled(False)
        self.statusBar().showMessage(f"Exporting {snapshot.values.shape} as {format_.value.upper()}…")
        arrays = (snapshot.values.real, snapshot.values.imag) if len(choices) == 2 else (snapshot.values,)
        outputs = tuple((replace(snapshot, values=array), path, selected_format)
                        for array, (path, selected_format) in zip(arrays, choices, strict=True))
        self._submit_snapshots(outputs)

    def _submit_snapshots(self, outputs: tuple[tuple[ExportSnapshot, Path, ExportFormat], ...]) -> None:
        """Freeze the PLY settings on the GUI thread for the entire export."""
        include_colors = self.export_ply_colors.isChecked()
        precision = PlyPrecision(self.export_ply_precision.currentText())
        self._submit(JobKind.EXPORT, lambda: self._write_snapshots(
            outputs, include_colors=include_colors, ply_precision=precision))

    def _choose_export_files(self, defaults: tuple[Path, ...], format_: ExportFormat,
                             title: str) -> tuple[tuple[Path, ExportFormat], ...] | None:
        """Collect distinct destinations sequentially; cancellation cancels the batch.

        Each proposed name avoids existing files and earlier choices. No writes
        occur here. CSV/TXT extensions may be selected independently per file.
        """
        choices: list[tuple[Path, ExportFormat]] = []
        reserved: set[Path] = set()
        directory = defaults[0].parent if defaults else Path.cwd()
        for index, default in enumerate(defaults):
            proposal = directory / default.name
            suffix = 2
            while proposal.exists() or proposal.resolve() in reserved:
                proposal = directory / f"{default.stem}_{suffix}{default.suffix}"
                suffix += 1
            while True:
                chosen = self._choose_export_destination(proposal, format_, f"{title} ({index + 1}/{len(defaults)}) — {default.stem}")
                if chosen is None:
                    return None
                path, selected_format = chosen
                resolved = path.resolve()
                if resolved not in reserved:
                    break
                QtWidgets.QMessageBox.warning(self._export_parent(), "Duplicate export path", "Each file needs a different output filename.")
            reserved.add(resolved)
            choices.append((path, selected_format))
            directory = path.parent
        return tuple(choices)

    def _choose_export_destination(self, default_path: Path, format_: ExportFormat,
                                   title: str) -> tuple[Path, ExportFormat] | None:
        """Ask for one filename; cancellation or an invalid extension writes nothing."""
        dialog = QtWidgets.QFileDialog(self._export_parent(), title, str(default_path),
                                      f"{format_.value.upper()} files (*.{format_.value})")
        dialog.setAcceptMode(QtWidgets.QFileDialog.AcceptMode.AcceptSave)
        dialog.setFileMode(QtWidgets.QFileDialog.FileMode.AnyFile)
        dialog.setDefaultSuffix(format_.value)
        dialog.setOption(QtWidgets.QFileDialog.Option.DontConfirmOverwrite, True)
        accepted = dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted
        paths = dialog.selectedFiles() if accepted else []
        dialog.deleteLater()
        if not paths:
            return None
        target = Path(paths[0])
        # CSV/TXT are interchangeable text extensions; other mismatches are explicit.
        if target.suffix.lower() in (".csv", ".txt") and format_ in (ExportFormat.CSV, ExportFormat.TXT):
            format_ = ExportFormat(target.suffix.lower()[1:])
        elif target.suffix.lower() != f".{format_.value}":
            QtWidgets.QMessageBox.warning(self._export_parent(), "Cannot export data",
                                          f"Choose a .{format_.value} filename or change the export format.")
            return None
        return target, format_

    def _confirm_export_destinations(self, destinations: tuple[Path, ...]) -> bool:
        """Confirm every existing destination together before staging any files."""
        existing = [str(path) for path in destinations if path.exists()]
        if existing:
            message = "Replace the following files?\n\n" + "\n".join(existing)
            answer = QtWidgets.QMessageBox.question(self._export_parent(), "Confirm overwrite", message,
                QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
                QtWidgets.QMessageBox.StandardButton.No)
            if answer != QtWidgets.QMessageBox.StandardButton.Yes:
                return False
        return True

    @staticmethod
    def _write_export(values: Array, destinations: tuple[Path, ...], format_: ExportFormat) -> str:
        """Stage all outputs before committing, reporting any partial commit precisely.

        Args:
            values: Owned numeric snapshot.
            destinations: Confirmed single output or real/imaginary pair.
            format_: Serialization format, consistent with destination suffixes.

        Returns:
            Success message including paths, shape and dtype.

        Raises:
            OSError: Staging/commit failure; already committed paths are listed.
            ValueError: The selected format cannot represent this array.
        """
        arrays = (values.real, values.imag) if len(destinations) == 2 else (values,)
        return ViewerWindow._write_snapshots(tuple((ExportSnapshot(array, path.stem), path, format_)
                                                   for path, array in zip(destinations, arrays, strict=True)))

    @staticmethod
    def _write_snapshots(outputs: tuple[tuple[ExportSnapshot, Path, ExportFormat], ...], *,
                         include_colors: bool = True, ply_precision: PlyPrecision = PlyPrecision.AUTO) -> str:
        """Stage snapshots with source image units, geometry and color choices intact."""
        ViewerWindow._write_payloads((path, item.serialize(format_, include_colors=include_colors, ply_precision=ply_precision))
                                     for item, path, format_ in outputs)

        def storage(item: ExportSnapshot, format_: ExportFormat) -> str:
            if format_ == ExportFormat.PLY:
                return coordinate_dtype(item.values, ply_precision).name
            return item.image_depth.name.lower() if item.image_depth else item.values.dtype.name

        saved = ", ".join(f"{path} [{item.values.shape}, {storage(item, format_)}]"
                          for item, path, format_ in outputs)
        return f"Saved: {saved}"

    @staticmethod
    def _write_payloads(payloads: Iterable[tuple[Path, bytes]]) -> None:
        """Stage all files before committing and report any partial commit.

        Args:
            payloads: Lazily serialized destinations and complete file contents.

        Raises:
            OSError: Staging or commit failure; already committed paths are listed.
            ValueError: A serializer rejected the requested format.

        Side effects:
            Replaces the previously confirmed destination files on success.
        """
        staged: list[QtCore.QSaveFile] = []
        destinations: list[Path] = []
        committed: list[Path] = []
        try:
            for path, payload in payloads:
                destinations.append(path)
                output = QtCore.QSaveFile(str(path))
                staged.append(output)
                if not output.open(QtCore.QIODevice.OpenModeFlag.WriteOnly):
                    raise OSError(f"{path}: {output.errorString()}")
                if output.write(payload) != len(payload):
                    raise OSError(f"{path}: {output.errorString()}")
            for path, output in zip(destinations, staged, strict=True):
                if not output.commit():
                    raise OSError(f"{path}: {output.errorString()}")
                committed.append(path)
        except Exception as exc:
            for output in staged:
                output.cancelWriting()
            if committed:
                saved = ", ".join(str(path) for path in committed)
                raise OSError(f"Export incomplete. Already saved: {saved}. Failure: {exc}") from exc
            raise

    def _submit(self, kind: JobKind, work: Callable[[], object]) -> int:
        self._serial += 1
        number = self._serial
        self._latest[kind] = number
        task = Job(number, kind, work)
        task.signals.done.connect(self._job_done)
        task.signals.failed.connect(self._job_failed)
        self._jobs[number] = task
        self._pool.start(task)
        return number

    def take_job_result(self, number: int, kind: JobKind) -> bool:
        """Release a completed job and check whether its generation still owns the result."""
        self._jobs.pop(number, None)
        return not self._closing and self._latest.get(kind) == number

    @QtCore.Slot(int, str, object)
    def _job_done(self, number: int, kind_text: str, result: object) -> None:
        kind = JobKind(kind_text)
        if not self.take_job_result(number, kind):
            return
        if kind == JobKind.EXPORT:
            self._export_busy = False
            self.image_export_dialog.set_busy(False)
            self.export_box.setEnabled(self._export_ready)
            self._sync_export_controls()
            self.statusBar().showMessage(str(result))
            return
        if kind == JobKind.LOAD:
            self._document_loaded(cast(Document, result))
        else:
            self.frame = cast(Frame, result)
            self.frame_selection = self._next_selection
            self._show_frame(self._reset_pending)
            self._reset_pending = False

    @QtCore.Slot(int, str, str)
    def _job_failed(self, number: int, kind_text: str, message: str) -> None:
        kind = JobKind(kind_text)
        if not self.take_job_result(number, kind):
            return
        if kind == JobKind.EXPORT:
            self._export_busy = False
            self.image_export_dialog.set_busy(False)
            self.export_box.setEnabled(self._export_ready)
            self._sync_export_controls()
            self.statusBar().showMessage(f"Export failed: {message}")
            QtWidgets.QMessageBox.warning(self._export_parent(), "Cannot export data", message)
            return
        self.controls.setEnabled(self.document is not None)
        if kind == JobKind.LOAD:
            self._sync_source_selectors(self.frame_selection.component if self.frame_selection else Component.REAL)
            self._export_ready = self.frame is not None
            self.export_box.setEnabled(self._export_ready and not self._export_busy)
            print(f"[Viewer] Load failed: {message}", flush=True)
        self.statusBar().showMessage(f"Error: {message}")
        title = "Cannot open file" if kind == JobKind.LOAD else "Cannot update viewer"
        QtWidgets.QMessageBox.warning(self, title, message)

    def _document_loaded(self, document: Document) -> None:
        self._install_document(document)

    def _install_document(self, document: Document, selection: Selection | None = None) -> None:
        """Install a source, using its workspace interpretation directly on reactivation."""
        previous = self.document
        previous_selection = self.frame_selection
        same_image = (document.image_source is not None and previous is not None
                      and document.image_source is previous.image_source)
        saved_crop, saved_selected = self._crop, self._profile_selected
        self.document = document
        if selection is None:
            self._profile_selected = saved_selected if same_image else False
        self.frame = None
        self.frame_selection = None
        self._reset_pending = True
        self.path_label.setText(str(document.path))
        self.path_label.setCursorPosition(0)
        self.setWindowTitle(f"{document.path.name} — Matrix Viewer")
        self._sync_source_selectors()
        details = ""
        source = document.image_source
        if source is not None:
            channels = ", ".join(channel.value for channel in source.channels)
            details = (f"Image: {source.metadata.format} | {source.layout}\nChannels: {channels}\n"
                       f"File mode: {source.metadata.mode}\nFile depth: {source.metadata.depth}\n"
                       f"Decoded: {source.pixels.dtype.itemsize * 8}-bit per channel ({source.pixels.dtype})\n"
                       f"Matrix: {document.key}\n")
            if document.key in ALPHA_GRAYSCALE:
                details += f"Alpha background: {QtGui.QColor(*document.alpha_background).name()}.\n"
            elif document.key == ImageMember.RGB_MEAN:
                details += "Grayscale = (R + G + B) / 3.\n"
            elif document.key == ImageMember.RGB_GRAY:
                details += "Grayscale = 0.2126 R + 0.7152 G + 0.0722 B.\n"
            elif document.key == ImageMember.MONO_COLOR:
                details += "2D / 3D use black and white at the source bit-depth scale; height = grayscale.\nAlpha is ignored.\n"
            elif document.key in (ImageMember.RGB_COLOR, ImageMember.RGBA_COLOR):
                details += "2D / 3D use image colors; height = RGB grayscale.\n"
                details += "Alpha is ignored.\n" if document.key == ImageMember.RGB_COLOR else "Alpha controls opacity, not height.\n"
                details += "Profiles and derivatives show each displayed channel separately.\n"
                if document.key == ImageMember.RGBA_COLOR:
                    details += "Profile R/G/B/M are multiplied by normalized alpha; A remains a separate source-value curve.\n"
        self.info.setText(f"{details}Shape: {document.array.shape}\nDtype: {document.array.dtype}\n"
                          f"Size: {document.array.nbytes / (1024 ** 2):,.2f} MiB\nIndices start at 0.")
        if document.path.suffix.lower() in TEXT_EXTENSIONS | EXCEL_EXTENSIONS:
            header_text = ", ".join(document.csv_headers) if document.csv_headers else "none"
            self.info.setText(f"{self.info.text()}\nTable headers: {header_text}\nEmpty cells are NaN.")
        preserve_crop = (selection is None and same_image and previous_selection is not None
                         and previous_selection.mode == ViewMode.MATRIX
                         and {previous_selection.x_axis, previous_selection.y_axis} == {0, 1})
        if selection is None:
            try:
                selection = default_selection(document, self._initial_mode, self._initial_channel_axis)
            except ValueError as exc:
                self.statusBar().showMessage(str(exc))
                selection = default_selection(document)
        self._initial_mode = None
        self._initial_channel_axis = None
        if preserve_crop and previous_selection is not None:
            selection = replace(selection, x_axis=previous_selection.x_axis, y_axis=previous_selection.y_axis)
        self._configure_selection(selection)
        if preserve_crop:
            self._crop = saved_crop
            self.crop_x_start.setValue(saved_crop.x_start)
            self.crop_x_end.setValue(saved_crop.x_end if saved_crop.x_end is not None else self.crop_x_end.maximum())
            self.crop_y_start.setValue(saved_crop.y_start)
            self.crop_y_end.setValue(saved_crop.y_end if saved_crop.y_end is not None else self.crop_y_end.maximum())
        self.controls.setEnabled(not document.is_text)
        self._request_frame()

    def _sync_source_selectors(self, component: Component = Component.REAL) -> None:
        """Refresh array and display choices without issuing load/frame requests.

        Args:
            component: Complex component to select, including restoration after
                a failed file/member load. Images instead use their member key.
        """
        document = self.document
        with QtCore.QSignalBlocker(self.archive_key), QtCore.QSignalBlocker(self.display_channel):
            self.archive_key.clear()
            self.display_channel.clear()
            self.archive_key.setEnabled(False)
            self.display_channel.setEnabled(False)
            self.archive_label.setText("Source")
            self.archive_key.setToolTip("Current source file.")
            self.display_channel.setToolTip("")
            if document is None:
                return
            if document.keys and not document.is_image:
                self.archive_label.setText("MAT variable" if document.path.suffix.lower() == ".mat" else
                                           "Worksheet" if document.path.suffix.lower() in EXCEL_EXTENSIONS else "NPZ array")
                self.archive_key.addItems(list(document.keys))
                self.archive_key.setCurrentText(document.key or "")
                self.archive_key.setEnabled(True)
                self.archive_key.setToolTip(f"Choose the source array. Current: {document.key}")
            else:
                self.archive_key.addItem(document.path.name)
            if document.image_source is not None:
                self.display_channel.addItems(list(document.keys))
                self.display_channel.setCurrentText(document.key or "")
                self.display_channel.setEnabled(True)
                self.display_channel.setToolTip(f"Choose an image channel or combination. Current: {document.key}")
            elif np.iscomplexobj(document.array):
                for item in Component:
                    self.display_channel.addItem(item.value, item.value)
                self.display_channel.setCurrentIndex(self.display_channel.findData(component.value))
                self.display_channel.setEnabled(True)
                self.display_channel.setToolTip("Display Real, Imaginary, Magnitude, Phase (rad), or Magnitude (dB). Use Data conversion for degrees or custom dB references.")
            else:
                self.display_channel.addItem("Value", Component.REAL.value)
                self.display_channel.setToolTip("This real-valued array has no image channels or complex components.")

    def _configure_selection(self, selection: Selection) -> None:
        document = self.document
        if document is None:
            return
        self.profile_view.set_derivative_enabled(selection.mode not in (ViewMode.POINTS, ViewMode.RAW))
        self._updating = True
        geometry = OpeningMode.MODEL if document.topology is not None else OpeningMode.CLOUD
        if selection.mode == ViewMode.POINTS:
            geometry = selection.opening_mode(document)
        self.mode.setItemText(self.mode.findData(ViewMode.POINTS.value), geometry.value)
        self.mode.setCurrentIndex(self.mode.findData(selection.mode.value))
        mode_model = self.mode.model()
        if isinstance(mode_model, QtGui.QStandardItemModel):
            for index in range(self.mode.count()):
                item = mode_model.item(index)
                if item is not None:
                    item.setEnabled((self.mode.itemData(index) == ViewMode.RAW.value) == document.is_text)
            for mode in (ViewMode.XY, ViewMode.POINTS):
                item = mode_model.item(self.mode.findData(mode.value))
                if item is not None:
                    item.setEnabled(bool(document.coordinate_axes(mode)))
        for combo in (self.x_axis, self.y_axis, self.channel_axis):
            combo.clear()
        self.channel_axis.addItem("None", -1)
        for axis, size in enumerate(document.array.shape):
            label = f"Axis {axis} ({size})"
            for combo in (self.x_axis, self.y_axis, self.channel_axis):
                combo.addItem(label, axis)
        self.x_axis.setCurrentIndex(selection.x_axis)
        self.y_axis.setCurrentIndex(selection.y_axis if selection.y_axis is not None else 0)
        self.channel_axis.setCurrentIndex(0 if selection.channel_axis is None else selection.channel_axis + 1)
        self.channel_axis.setEnabled(document.image_source is None)
        self.mode.setEnabled(document.image_source is None or document.key not in (
            ImageMember.RGB_COLOR, ImageMember.RGBA_COLOR, ImageMember.MONO_COLOR,
        ))
        self.y_axis.setEnabled(selection.mode == ViewMode.MATRIX)
        if np.iscomplexobj(document.array):
            self.display_channel.setCurrentIndex(self.display_channel.findData(selection.component.value))
        with QtCore.QSignalBlocker(self.db_floor):
            self.db_floor.setValue(selection.db_floor)
        coordinates = selection.mode in (ViewMode.XY, ViewMode.POINTS)
        self.coordinate_box.setVisible(coordinates)
        self.model_coloring.setVisible(selection.mode == ViewMode.POINTS)
        self.display_form.setRowVisible(self.settings_color_axis, selection.mode == ViewMode.POINTS)
        self.sync_color_axis(selection.mode)
        self.point_color_range.setCurrentText(selection.point_color_range.value)
        if coordinates:
            count = 2 if selection.mode == ViewMode.XY else 3
            self.coordinate_axis.clear()
            axes = document.coordinate_axes(selection.mode)
            for axis, label in ((1, "Columns (N x coordinates)"), (0, "Rows (coordinates x N)")):
                if axis in axes:
                    self.coordinate_axis.addItem(label, axis)
            self.coordinate_axis.setCurrentIndex(self.coordinate_axis.findData(selection.coordinate_axis))
            self._sync_point_color_range()
            self.viewer_controls_coordinate_form.setRowVisible(
                self.coordinate_axis, selection.mode == ViewMode.XY or self.coordinate_axis.count() > 1)
            for index, combo in enumerate(self.coordinate_columns):
                combo.clear()
                combo.addItems([str(i) for i in range(count)])
                combo.setCurrentIndex(selection.coordinate_order[index] if index < count else 0)
                combo.setVisible(index < count)
                self.coordinate_labels[index].setVisible(index < count)
        self._updating = False
        self._refresh_axis_controls()
        if not coordinates:
            for axis, spin in self._slice_spins.items():
                with QtCore.QSignalBlocker(spin):
                    spin.setValue(selection.slices[axis])
        with QtCore.QSignalBlocker(self.channel):
            self.channel.setValue(selection.channel)
        self._configure_crop()

    def _mode_changed(self) -> None:
        if self._updating or self.document is None:
            return
        mode = ViewMode(self.mode.currentData())
        try:
            selection = default_selection(self.document, mode)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc))
            with QtCore.QSignalBlocker(self.mode):
                self.mode.setCurrentIndex(self.mode.findData(self.frame_selection.mode.value) if self.frame_selection else 0)
            return
        if self.document.point_color_columns:
            selection = replace(selection, point_color_range=PointColorRange(self.point_color_range.currentText()))
        self._configure_selection(selection)
        self._reset_pending = True
        self._schedule_frame()

    def _sync_point_color_range(self) -> None:
        """Only ordinary tables read colors from columns after XYZ."""
        width = self.document.point_color_columns if self.document is not None else 0
        colored = (self.mode.currentData() == ViewMode.POINTS and self.coordinate_axis.currentData() == 1
                   and width > 0)
        self.viewer_controls_coordinate_form.setRowVisible(self.point_color_range, colored)
        if colored:
            self.point_color_range_label.setText("Grayscale range" if width == 1 else "RGB range")

    def _coordinate_layout_changed(self) -> None:
        if not self._updating and self.document is not None:
            self._sync_point_color_range()
            self._configure_crop()
            self._reset_pending = True
            self._schedule_frame()

    def _swap_coordinates(self) -> None:
        x, y = self.coordinate_columns[:2]
        a, b = x.currentIndex(), y.currentIndex()
        with QtCore.QSignalBlocker(x), QtCore.QSignalBlocker(y):
            x.setCurrentIndex(b)
            y.setCurrentIndex(a)
        self._reset_pending = True
        self._schedule_frame()

    def _axes_changed(self) -> None:
        if self._updating:
            return
        self._refresh_axis_controls()
        self._configure_crop()
        self._reset_pending = True
        self._schedule_frame()

    def _refresh_axis_controls(self) -> None:
        if self.document is None:
            return
        shape = self.document.array.shape
        coordinates = self.mode.currentData() in (ViewMode.XY.value, ViewMode.POINTS.value)
        for widget in (self.x_axis, self.y_axis, self.channel_axis, self.channel):
            widget.setEnabled(not coordinates)
        if coordinates:
            self.slice_box.hide()
            self._refresh_control_visibility()
            return
        self.channel_axis.setEnabled(self.document.image_source is None)
        channel_axis = self.channel_axis.currentIndex() - 1
        matrix = self.mode.currentIndex() == 0
        self.y_axis.setEnabled(matrix)
        self._updating = True
        self.channel.setEnabled(channel_axis >= 0 and self.document.image_source is None)
        count = shape[channel_axis] if channel_axis >= 0 else 1
        rgb = matrix and channel_axis >= 0 and count in (3, 4) and not np.iscomplexobj(self.document.array)
        self.channel.setSpecialValueText("RGB / luminance" if rgb else "")
        self.channel.setRange(-1 if rgb else 0, min(count - 1, MAX_QT_INDEX))
        if not rgb and self.channel.value() < 0:
            self.channel.setValue(0)
        previous = {axis: widget.value() for axis, widget in self._slice_spins.items()}
        while self.slice_form.rowCount():
            self.slice_form.removeRow(0)
        self._slice_spins.clear()
        used = {self.x_axis.currentIndex(), channel_axis}
        if matrix:
            used.add(self.y_axis.currentIndex())
        for axis, size in enumerate(shape):
            if axis in used:
                continue
            spin = NoWheelSpinBox()
            spin.setRange(0, min(size - 1, MAX_QT_INDEX))
            spin.setValue(previous.get(axis, 0))
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(self._schedule_frame)
            self._slice_spins[axis] = spin
            self.slice_form.addRow(f"Axis {axis}", spin)
        self.slice_box.setVisible(bool(self._slice_spins))
        self._updating = False
        self._refresh_control_visibility()

    def _refresh_control_visibility(self) -> None:
        """Hide irrelevant signal controls while preserving editable axes/channels."""
        document = self.document
        if document is None:
            return
        mode = ViewMode(self.mode.currentData())
        signal = mode in (ViewMode.SIGNAL, ViewMode.XY)
        indexed = mode == ViewMode.SIGNAL
        multiple_axes = document.array.ndim > 1
        rows = (
            (self.mode, not signal or multiple_axes),
            (self.x_axis, not signal or (indexed and multiple_axes)),
            (self.y_axis, not signal),
            (self.channel_axis, not signal or (indexed and multiple_axes and document.image_source is None)),
            (self.channel, not signal or (indexed and self.channel_axis.currentIndex() > 0)),
        )
        for field, visible in rows:
            self.axes_form.setRowVisible(field, visible)
        self.axes_box.setVisible(any(visible for _, visible in rows))
        alpha_gray = document.image_source is not None and document.key in ALPHA_GRAYSCALE
        self.axes_form.setRowVisible(self.alpha_background_controls, alpha_gray)
        if alpha_gray:
            background = QtGui.QColor(*document.alpha_background)
            self._set_color_icon(self.alpha_background_button, background)
            self.alpha_background_button.setText(background.name().upper())
            self.reset_alpha_background.setEnabled(document.alpha_background != WHITE_BACKGROUND)
        for field in (self.colormap, self.color_low, self.color_high):
            self.display_form.setRowVisible(field, not signal)
        self.image_controls.setVisible(mode == ViewMode.MATRIX)
        self.display_box.setVisible(not signal)
        self.magnitude_controls.setVisible(np.iscomplexobj(document.array)
                                          and self.display_channel.currentData() == Component.MAGNITUDE_DB)
        self.surface_controls.setVisible(not signal)
        self.sampling_controls.setVisible(not signal)
        self.sampling_form.setRowVisible(self.grid_sampling_controls, mode == ViewMode.MATRIX)
        mesh = mode == ViewMode.POINTS and document.topology is not None and self.coordinate_axis.currentData() == 1
        self.sampling_form.setRowVisible(self.cloud_sampling_controls, mode == ViewMode.POINTS and not mesh)
        self.sampling_hint.setText(
            "Auto refines 2D points and 3D grids as you zoom. Use 0 for all samples."
            if mode == ViewMode.MATRIX else "Mesh preview keeps all retained vertices and their complete faces and edges."
            if mesh else "Auto refines visible points after navigation. Use 0 for all points. Numeric exports keep full resolution.")
        self.slice_appearance.setVisible(mode == ViewMode.MATRIX)
        self._sync_marker_controls()

    def _selection(self) -> Selection:
        assert self.document is not None
        if self.document.is_text:
            return default_selection(self.document)
        mode = ViewMode(self.mode.currentData())
        if mode in (ViewMode.XY, ViewMode.POINTS):
            count = 2 if mode == ViewMode.XY else 3
            axis = int(self.coordinate_axis.currentData())
            return Selection(mode, 1 - axis, None, None, 0, (0, 0), coordinate_axis=axis,
                             coordinate_order=tuple(combo.currentIndex() for combo in self.coordinate_columns[:count]),
                             point_color_range=PointColorRange(self.point_color_range.currentText()))
        channel_axis = self.channel_axis.currentIndex() - 1
        matrix = self.mode.currentIndex() == 0
        slices = tuple(self._slice_spins[axis].value() if axis in self._slice_spins else 0
                       for axis in range(self.document.array.ndim))
        return Selection(ViewMode.MATRIX if matrix else ViewMode.SIGNAL,
                         self.x_axis.currentIndex(), self.y_axis.currentIndex() if matrix else None,
                         channel_axis if channel_axis >= 0 else None, self.channel.value(), slices,
                         Component(self.display_channel.currentData()) if np.iscomplexobj(self.document.array) else Component.REAL,
                         db_floor=self.db_floor.value(), point_color_range=PointColorRange(self.point_color_range.currentText()))

    @staticmethod
    def _bound(entry: QtWidgets.QLineEdit) -> float | None:
        text = entry.text().strip()
        if not text:
            return None
        value = float(text)
        if not np.isfinite(value):
            raise ValueError("Bounds must be finite numbers, or blank for automatic limits.")
        return value

    def _value_limits(self, selection: Selection) -> Limits:
        """Read current bounds, ignoring any stale settings for complex phase."""
        if self.document is not None and (not self.document.supports_crop or self.document.is_text
                                          or is_phase_view(self.document, selection)):
            return Limits()
        return Limits(self._bound(self.filter_low), self._bound(self.filter_high),
                      FilterMode(self.filter_mode.currentText()))

    def _select_sampling_preset(self, spin: QtWidgets.QSpinBox, value: int) -> None:
        # The active matrix can already use this preset while the default for
        # new matrices differs. Re-selecting it is still an explicit choice.
        if spin.value() == value:
            self._sampling_changed(spin, value)
        else:
            spin.setValue(value)

    def _sampling_changed(self, spin: QtWidgets.QSpinBox, value: int) -> None:
        self._sampling_edits.pop(spin, None)
        self.sampling_selected.emit(spin.objectName(), value)

    def _finish_sampling_edit(self, spin: QtWidgets.QSpinBox) -> None:
        # With keyboard tracking off, retyping the current value commits the
        # edit without valueChanged. Simply leaving the field is not a choice.
        typed = self._sampling_edits.pop(spin, None)
        if typed is not None and typed.strip().casefold() in (spin.text().casefold(), str(spin.value())):
            self.sampling_selected.emit(spin.objectName(), spin.value())

    def _schedule_frame(self) -> None:
        if not self._updating and self.document is not None:
            self._export_ready = False
            self.export_box.setEnabled(False)
            self._latest[JobKind.FRAME] = -1
            self._rebuild.start()

    def _request_frame(self) -> None:
        document = self.document
        if document is None or self._closing:
            return
        self._export_ready = False
        self.export_box.setEnabled(False)
        try:
            selection = self._selection()
            limits = self._value_limits(selection)
            # Reject invalid color fields before starting expensive work.
            if selection.mode in (ViewMode.MATRIX, ViewMode.POINTS):
                self._color_levels(self.frame.color_limits(self.active_color_axis) if self.frame else (0, 1))
            axes = [selection.x_axis, selection.y_axis, selection.channel_axis]
            active = [axis for axis in axes if axis is not None]
            if len(set(active)) != len(active):
                raise ValueError("Row, column/sample and channel axes must be different.")
            if selection.mode in (ViewMode.XY, ViewMode.POINTS):
                if len(set(selection.coordinate_order)) != len(selection.coordinate_order):
                    raise ValueError("X, Y and Z must use distinct source rows/columns.")
        except ValueError as exc:
            self.statusBar().showMessage(f"Invalid setting: {exc}")
            return
        self._next_selection = selection
        edge = self.max_edge.value() if selection.mode == ViewMode.MATRIX else 0
        points = self.max_points.value()
        crop = self._crop
        self.statusBar().showMessage("Preparing views…")
        self._submit(JobKind.FRAME, lambda: prepare_frame(document, selection, limits, edge, crop, max_points=points))

    def sync_color_axis(self, mode: ViewMode, *, restoring: bool = False) -> None:
        """Switch the range editor to the selected coordinate or the ordinary value scale."""
        with QtCore.QSignalBlocker(self.settings_color_axis):
            self.settings_color_axis.setCurrentIndex(self.color_axis.currentIndex())
        axis = Axis(self.color_axis.currentIndex()) if mode == ViewMode.POINTS else Axis.Z
        if not restoring:
            if axis == self.active_color_axis:
                return
            self.color_ranges[self.active_color_axis] = self.color_low.text(), self.color_high.text()
        self.active_color_axis = axis
        low, high = self.color_ranges.get(axis, ("", ""))
        self.color_low.setText(low)
        self.color_high.setText(high)

    def _color_axis_changed(self, _index: int) -> None:
        self.sync_color_axis(ViewMode(self.mode.currentData()))
        self._presentation_changed()

    def _color_levels(self, automatic: tuple[float, float]) -> tuple[float, float]:
        if self.frame is not None and self.frame.composite:
            return automatic
        lower, upper = self._bound(self.color_low), self._bound(self.color_high)
        lower = automatic[0] if lower is None else lower
        upper = automatic[1] if upper is None else upper
        if lower >= upper:
            raise ValueError("Color minimum must be less than color maximum.")
        return lower, upper

    def _color_range_lock_changed(self, _enabled: bool) -> None:
        """Start/end a shared color-range session without editing channel settings."""
        self._locked_color_limits.clear()
        self._presentation_changed()

    def _display_color_levels(self, automatic: tuple[float, float]) -> tuple[float, float]:
        """Expand the locked range only when rendering a finite scalar view.

        Validation uses _color_levels separately, so unread/hidden matrices and
        failed preparations cannot pollute the shared range. The lock never
        writes per-channel manual bounds or changes source/cropped samples.
        """
        levels = self._color_levels(automatic)
        if (not self.color_range_lock.isChecked() or self.frame is None or self.frame.composite
                or (self.frame.point_coordinates is not None and not self.surface_view.coloring.uses_color_map)):
            return levels
        previous = self._locked_color_limits.get(self.active_color_axis)
        if not np.any(self.frame.valid):
            return previous or levels
        if previous is not None:
            levels = min(levels[0], previous[0]), max(levels[1], previous[1])
        self._locked_color_limits[self.active_color_axis] = levels
        return levels

    def _show_frame(self, reset: bool) -> None:
        frame, selection = self.frame, self.frame_selection
        if frame is None or selection is None:
            return
        if selection.mode == ViewMode.RAW:
            self._set_view_layout(ViewMode.RAW)
            self.profile_controls.hide()
            self.profile_view.clear_selection()
            self._sync_raw_view()
            self._sync_frame_controls()
            return
        matrix = selection.mode == ViewMode.MATRIX
        cloud = selection.mode == ViewMode.POINTS
        self._sync_frame_controls()
        style = self._marker_style()
        self.image_view.set_marker_style(style)
        self.profile_view.set_marker_style(style)
        self._set_view_layout(selection.mode)
        self.profile_controls.setVisible(matrix)
        self.profile_controls.setEnabled(matrix)
        self._sync_raw_view()
        self._surface_dirty = True
        self._surface_reset |= reset
        self._presentation_changed(reset=reset)
        if matrix:
            self._configure_profile_range()
            if reset:
                self.profile_view.reset_view()
        elif not cloud:
            self.profile_view.set_data(frame.scalar, frame.valid, "XY signal" if frame.xy else "Signal", reset, x_start=frame.x_start,
                                       display_values=frame.display_scalar, clipped=frame.clip_kind != 0,
                                       limits=frame.value_limits, x_values=frame.x_values)
            self._profile_axis_label(frame.x_grid)
        else:
            self.profile_view.clear_selection()

    def _sync_frame_controls(self) -> None:
        """Refresh settings/export availability without drawing a data view."""
        frame, selection = self.frame, self.frame_selection
        if frame is None or selection is None:
            return
        if selection.mode == ViewMode.RAW:
            self._export_ready = False
            self.export_box.setEnabled(False)
            self.controls.setEnabled(False)
            self.statusBar().showMessage("String array · Raw data only; plotting and numeric processing are unavailable.")
            return
        matrix = selection.mode == ViewMode.MATRIX
        cloud = selection.mode == ViewMode.POINTS
        self._export_ready = True
        self.export_box.setEnabled(not self._export_busy)
        self._sync_export_controls()
        self._refresh_control_visibility()
        self.surface_controls.setEnabled(matrix or cloud)
        self.max_edge.setEnabled(matrix)
        mesh = frame.surface is not None and frame.surface.lines is not None
        self.max_points.setEnabled(cloud and not mesh)
        self.surface_style.setEnabled(matrix or mesh)
        self.point_size.setEnabled(matrix or cloud)
        crop_text = f"X: {frame.x_start}..{frame.x_start + frame.scalar.shape[-1] - 1}"
        if matrix:
            crop_text = f"{crop_text}; Y: {frame.y_start}..{frame.y_start + frame.scalar.shape[0] - 1}"
        if self.document is not None and not self.document.supports_crop:
            self.crop_info.setText("Open this PLY with “Open points only” to enable cropping.")
        elif cloud:
            self.crop_info.setText(f"{frame.scalar.size:,} points in crop. Empty coordinate bounds are unrestricted.")
        else:
            self.crop_info.setText(f"Displayed {crop_text}\nShape: {frame.scalar.shape}. Ends included; original indices.")
        visible = int(np.count_nonzero(frame.valid))
        self.statusBar().showMessage(
            f"Ready | Visible samples: {visible:,} / {frame.scalar.size:,}"
            + (f" | Clamped: {np.count_nonzero(frame.clip_kind):,}" if np.any(frame.clip_kind) else "")
            + (" | Image colors; surface height uses grayscale" if frame.composite else "")
        )

    def _sync_raw_view(self) -> None:
        """Display the base window's single source; workspaces choose their own."""
        frame, selection = self.frame, self.frame_selection
        if frame is None or selection is None:
            self.raw_view.clear()
            return
        labels = self.document.csv_headers if self.document is not None and selection.x_axis == 1 else ()
        self.raw_view.set_frame(frame, labels, document=self.document, source_name=self._raw_source_name())

    def _raw_source_name(self) -> str:
        document = self.document
        return (f"{document.path.name} / {document.key}" if document.key else document.path.name) if document is not None else ""

    def _set_view_layout(self, mode: ViewMode) -> None:
        """Expose flat signal/derivative tabs or restore the linked matrix split."""
        signal = mode in (ViewMode.SIGNAL, ViewMode.XY)
        was_signal = self._layout_mode in (ViewMode.SIGNAL, ViewMode.XY)
        matrix, cloud = mode == ViewMode.MATRIX, mode == ViewMode.POINTS
        changed = mode != self._layout_mode
        keep_raw = self.tabs.currentWidget() is self.raw_view and self._layout_mode != ViewMode.RAW
        if self._layout_mode == ViewMode.MATRIX and changed:
            self._matrix_split = self.vertical.sizes()
            self._matrix_tab = self.tabs.currentIndex()
        with QtCore.QSignalBlocker(self.tabs):
            self.profile_view.set_external_tabs(signal)
            if signal and changed:
                # Reset the page before reparenting: showing an old derivative
                # must not compute it while the new frame is being installed.
                with QtCore.QSignalBlocker(self.profile_view.tabs):
                    self.profile_view.tabs.setCurrentIndex(0)
                self.profile_layout.setContentsMargins(0, 0, 0, 0)
            elif not signal and was_signal:
                self.profile_area.hide()
                for host in (self.primary_view, self.secondary_view):
                    host.removeWidget(self.profile_area)
                self.primary_view.setCurrentWidget(self.image_view)
                self.secondary_view.setCurrentWidget(self.surface_view)
                self.vertical.addWidget(self.profile_area)
                self.profile_layout.setContentsMargins(0, CONTENT_MARGIN, 0, 0)
            self.tabs.setTabText(0, "1D plot" if signal else "2D image")
            self.tabs.setTabText(1, "1D Derivative" if signal else "3D View")
            self.tabs.setTabVisible(0, not cloud and mode != ViewMode.RAW)
            self.tabs.setTabEnabled(0, not cloud and mode != ViewMode.RAW)
            self.tabs.setTabVisible(1, mode != ViewMode.RAW)
            self.tabs.setTabEnabled(1, mode != ViewMode.RAW)
            if changed:
                if keep_raw or mode == ViewMode.RAW:
                    self.tabs.setCurrentWidget(self.raw_view)
                else:
                    self.tabs.setCurrentIndex(self._matrix_tab if matrix else 1 if cloud else 0)
            if signal:
                self._show_signal_tab()
            self.profile_area.setVisible(not cloud and mode != ViewMode.RAW)
            if changed and matrix:
                self.vertical.setSizes(self._matrix_split)
        self._layout_mode = mode
        self.hint.setText("String array · Raw data only · Ctrl+C: copy selection" if mode == ViewMode.RAW else
                          SIGNAL_HINT if signal else SURFACE_HINT if cloud else f"{SIGNAL_HINT} · {SURFACE_HINT}")

    def _show_signal_tab(self) -> None:
        """Move the shared profile/toolbar into the selected full-height page.

        Keeping one profile preserves plot ranges and derivative caches. The
        inactive host hides it on Raw data, pausing pending derivative work.
        """
        index = self.tabs.currentIndex()
        if index not in (0, 1):
            return
        host = self.primary_view if index == 0 else self.secondary_view
        other = self.secondary_view if index == 0 else self.primary_view
        if host.indexOf(self.profile_area) < 0:
            self.profile_area.hide()
            other.removeWidget(self.profile_area)
            host.addWidget(self.profile_area)
        host.setCurrentWidget(self.profile_area)
        self.profile_area.show()
        self.profile_view.tabs.setCurrentIndex(index)

    def _presentation_changed(self, *, reset: bool = False) -> None:
        if self._updating or self.frame is None:
            return
        if self.frame_selection is not None and self.frame_selection.mode in (ViewMode.SIGNAL, ViewMode.XY):
            return
        for control in (self.colormap, self.color_low, self.color_high):
            control.setEnabled(not self.frame.composite)
        try:
            levels = self._display_color_levels(self.frame.color_limits(self.active_color_axis))
        except ValueError as exc:
            self.statusBar().showMessage(f"Invalid setting: {exc}")
            return
        matrix = self.frame.scalar.ndim == 2
        self.image_point_size.setEnabled(self.image_style.currentText() == ImageStyle.POINTS)
        self._update_height_controls()
        if matrix:
            self.image_view.set_frame(self.frame, self.colormap.currentText(), levels, reset,
                                      style=ImageStyle(self.image_style.currentText()),
                                      point_size=self.image_point_size.value())
        self._surface_dirty = True
        self._surface_reset |= reset
        self._refresh_surface()

    def _update_height_controls(self) -> None:
        automatic = self.auto_height.isChecked()
        self.height_scale.setEnabled(not automatic)
        self.height_slider.setEnabled(not automatic)
        if automatic and self.frame is not None and self.frame.scalar.ndim == 2:
            span = self.frame.limits[1] - self.frame.limits[0]
            frame = self.frame
            extent = max(frame.scalar.shape[1] * frame.x_mapping.scale,
                         frame.scalar.shape[0] * frame.y_mapping.scale)
            value = extent * 0.3 / span
            with QtCore.QSignalBlocker(self.height_scale):
                self.height_scale.setValue(value)
        elif automatic and self.frame is not None and self.frame.point_coordinates is not None:
            with QtCore.QSignalBlocker(self.height_scale):
                self.height_scale.setValue(1.0)
        self._sync_height_slider()

    def _sync_height_slider(self) -> None:
        position = round(math.log10(self.height_scale.value()) * HEIGHT_SLIDER_STEPS_PER_DECADE)
        with QtCore.QSignalBlocker(self.height_slider):
            self.height_slider.setValue(position)

    def _auto_height_changed(self) -> None:
        self._update_height_controls()
        self._height_changed()

    def _height_slider_changed(self, position: int) -> None:
        self.height_scale.setValue(10.0 ** (position / HEIGHT_SLIDER_STEPS_PER_DECADE))

    def _height_changed(self) -> None:
        self._sync_height_slider()
        if self.frame is None or self.frame.surface is None:
            return
        if not self._surface_dirty:
            self.surface_view.set_height_scale(self.height_scale.value())

    def _refresh_surface(self) -> None:
        if (self._layout_mode not in (ViewMode.MATRIX, ViewMode.POINTS)
                or self.frame is None or self.frame.surface is None or self.tabs.currentIndex() != 1):
            return
        if self._surface_dirty:
            try:
                levels = self._display_color_levels(self.frame.color_limits(self.active_color_axis))
                self.surface_view.set_frame(self.frame, self.colormap.currentText(),
                                            levels, self.height_scale.value(),
                                            self._surface_reset, self.point_size.value(),
                                            color_axis=self.active_color_axis,
                                            highlight_clipped=self.highlight_clipped.isChecked(),
                                            style=SurfaceStyle(self.surface_style.currentText()))
            except (ValueError, RuntimeError) as exc:
                self.statusBar().showMessage(f"3D rendering error: {exc}")
                return
            self._surface_dirty = False
            self._surface_reset = False
        self._update_profile()

    def _tab_changed(self) -> None:
        if self._layout_mode in (ViewMode.SIGNAL, ViewMode.XY):
            self._show_signal_tab()
        else:
            self._refresh_surface()

    def _profile_direction_changed(self) -> None:
        self._profile_selected = True
        self._configure_profile_range()

    def _configure_profile_range(self) -> None:
        if self.frame is None or self.frame.scalar.ndim != 2:
            return
        by_row = self.profile_direction.currentIndex() == 0
        extent = self.frame.scalar.shape[0 if by_row else 1]
        start = self.frame.y_start if by_row else self.frame.x_start
        with QtCore.QSignalBlocker(self.profile_index), QtCore.QSignalBlocker(self.profile_slider):
            self.profile_index.setRange(start, min(start + extent - 1, MAX_QT_INDEX))
            self.profile_slider.setRange(start, min(start + extent - 1, MAX_QT_INDEX))
            self.profile_slider.setValue(self.profile_index.value())
        self._update_profile()

    def _update_profile(self) -> None:
        self._sync_profile_selector()
        frame = self.frame
        self._sync_export_controls()
        if frame is None or frame.scalar.ndim != 2:
            return
        row = self.profile_direction.currentIndex() == 0
        if not self._profile_selected:
            self.profile_view.clear_selection()
            self.image_view.set_profile(row, None)
            self.surface_view.set_profile(row, None)
            return
        index = self.profile_index.value()
        local_index = index - (frame.y_start if row else frame.x_start)
        if not 0 <= local_index < frame.scalar.shape[0 if row else 1]:
            return
        values = frame.scalar[local_index, :] if row else frame.scalar[:, local_index]
        valid = frame.valid[local_index, :] if row else frame.valid[:, local_index]
        shown = frame.display_scalar[local_index, :] if row else frame.display_scalar[:, local_index]
        clipped = (frame.clip_kind[local_index, :] if row else frame.clip_kind[:, local_index]) != 0
        grid = frame.x_grid if row else frame.y_grid
        start = frame.x_start if row else frame.y_start
        channel_values: RealArray | None = None
        channel_names: tuple[ImageMember, ...] = ()
        document = self.document
        if (document is not None and document.image_source is not None
                and document.key in (ImageMember.RGB_COLOR, ImageMember.RGBA_COLOR)
                and frame.raw is not None and frame.raw.ndim == 3):
            # Color members contain real source RGB(A), even for gray+alpha.
            pixels = cast(RealArray, frame.raw)
            channel_values = pixels[local_index, :, :] if row else pixels[:, local_index, :]
            if ImageMember.MONO in document.image_source.channels:
                channel_values = channel_values[:, (0, 3)]
                channel_names = (ImageMember.MONO, ImageMember.ALPHA)
            else:
                channel_names = (ImageMember.RED, ImageMember.GREEN, ImageMember.BLUE)
                if channel_values.shape[1] == 4:
                    channel_names += (ImageMember.ALPHA,)
        self.profile_view.set_data(values, valid, f"{'Row' if row else 'Column'} {index}",
                                    reset=self._reset_pending, x_start=frame.x_start if row else frame.y_start,
                                    display_values=shown, clipped=clipped, limits=frame.value_limits,
                                    channel_values=channel_values, channel_names=channel_names,
                                    x_values=grid.values(start, len(values)) if grid is not None else None,
                                    alpha_weighted=bool(channel_names) and document is not None and document.key == ImageMember.RGBA_COLOR)
        self._profile_axis_label(grid)
        self.image_view.set_profile(row, index)
        if self.tabs.currentIndex() == 1 and not self._surface_dirty:
            self.surface_view.set_profile(row, index)

    def _profile_axis_label(self, grid: "AxisCoordinates | None") -> None:
        for pane in (self.profile_view.signal_pane, self.profile_view.derivative_pane):
            pane.plot_item.getAxis("bottom").enableAutoSIPrefix(grid is None)
            if grid is not None:
                pane.plot_item.setLabel("bottom", grid.label())

    def _projection_changed(self) -> None:
        self.surface_view.canvas.set_parallel_projection(self.parallel.isChecked())

    def _theme_changed(self) -> None:
        dark = self.theme.currentIndex() == 0
        self.image_view.set_theme(dark)
        self.profile_view.set_theme(dark)

    def _reset_value_bounds(self) -> None:
        """Clear both value bounds and refresh views, retaining spatial/color settings."""
        for entry in (self.filter_low, self.filter_high):
            entry.clear()
        self._schedule_frame()

    def _reset_color_limits(self) -> None:
        """Restore automatic color scaling without changing data bounds."""
        self.color_low.clear()
        self.color_high.clear()
        self._presentation_changed()

    def _reset_limits(self) -> None:
        for entry in (self.color_low, self.color_high):
            entry.clear()
        self._reset_value_bounds()

    def _fit_views(self) -> None:
        mode = self.frame_selection.mode if self.frame_selection is not None else None
        if mode == ViewMode.MATRIX:
            self.image_view.reset_view()
        if mode != ViewMode.POINTS:
            self.profile_view.reset_view()
        if mode in (ViewMode.MATRIX, ViewMode.POINTS):
            self.surface_view.reset_view()

    def _display_channel_changed(self) -> None:
        """Change image composition or complex projection within the source array."""
        document = self.document
        if self._updating or document is None or self.display_channel.currentIndex() < 0:
            return
        if document.image_source is not None:
            key = self.display_channel.currentText()
            if key == document.key:
                return
            self._rebuild.stop()
            self._latest[JobKind.FRAME] = -1
            self.controls.setEnabled(False)
            self.archive_key.setEnabled(False)
            self.display_channel.setEnabled(False)
            self.statusBar().showMessage(f"Preparing image matrix: {key}…")
            self._submit(JobKind.LOAD, lambda: select_image_member(document, key))
        elif np.iscomplexobj(document.array):
            self._schedule_frame()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        """Stop preparation and release VTK before closing the Qt window.

        Args:
            event: Native Qt close event.
        """
        self._closing = True
        self._rebuild.stop()
        if not self._export_busy:
            self._pool.clear()
        self._pool.waitForDone()
        self.surface_view.shutdown()
        event.accept()


def run(paths: Sequence[Path], key: str | None, mode: str | None,
        channel_axis: int | None, max_edge: int | None) -> int:
    """Create the Qt application and run the viewer until its window closes.

    Args:
        paths: Initial files in load order; empty opens a blank workspace.
        key: Optional NPZ member, MAT variable or image matrix label per file.
        mode: Optional interpretation of the first imported matrix per file.
        channel_axis: Optional channel axis of the first imported matrix per file.
        max_edge: Optional grid sampling override; None restores the saved preference.

    Returns:
        Qt event-loop exit code.

    Side effects:
        Creates and shows a desktop window; starts asynchronous file loading.
    """
    existing = QtWidgets.QApplication.instance()
    if isinstance(existing, QtWidgets.QApplication):
        application = existing
    else:
        application = QtWidgets.QApplication([sys.argv[0]])
    configure_qt_application(application, CompactFusionStyle())
    from .workspace_window import WorkspaceWindow
    window = WorkspaceWindow(max_edge, mode, channel_axis)
    window.show()
    if paths:
        QtCore.QTimer.singleShot(0, lambda: window.open_paths(paths, key))
    return application.exec()
