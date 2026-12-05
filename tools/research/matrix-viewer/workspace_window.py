"""Channel-checkbox workspace with independent controls and automatic overlays.

Requirements: the existing viewer dependencies; no additional packages.
Usage: constructed by app.run. Open and replace resets the session; Open appends
files. Both dialogs allow multi-selection and use the batch import queue,
selecting NPZ/MAT/Excel members before loading. Excel/CSV/TXT offer per-table
row/column ranges and headers. Dropping a file into a populated session appends.
Multi-file drops use the same sequential queue as command-line batches. Entries
are registered first; activation, tree refresh and view preparation run after
the batch, so hidden intermediate matrices do not generate disposable frames.
Duplicate source paths/members prompt to open another instance, replace a chosen instance,
or skip. The choice can apply to later duplicates in the same import. Replacing
still asks for a target when several instances match. Replacement commits only
after loading and interpretation succeed.
Numeric 3D arrays prompt for an axis to split into independent 2D matrices or
skip that member. Skipping all incoming members retains the existing session.
NPZ selection also offers a filename-prefix checkbox, including single-member
archives. Short names retain full source tooltips. Tree columns resize manually
and scroll horizontally; refreshes preserve widths. Each completed import batch
fits the name column once, leaving subsequent manual resizing intact.
Scaling menus and View settings share view-wide ranges and XYZ multipliers.
Auto scaling fits once; equal-axis presets reset only matched stretch alignments
and reset matrix height for Z pairs. Numerical exports retain source coordinates.
Numeric 2-by-N/N-by-2 sources (N > 2) prompt for XY or matrix interpretation;
3-by-N/N-by-3 sources (N > 3) prompt for XYZ point cloud or matrix interpretation
before insertion, unless --mode was supplied. Cancel preserves the workspace.
Interpretation and 3D split/skip prompts optionally reuse choices in the current
import (including queued files). 2D rules match coordinate axis/length and
real/complex type; 3D rules match chosen axis/length, with the latest rule first.
New explicit opens reset all rules; member/range selection remains per file.
Single-matrix mode is the default: clicking a channel clears other selections.
Keep view for same shape retains flat-view ranges across equally shaped arrays.
Matrix surfaces also require equal visible Z extrema to retain the camera.
Point clouds and models always fit on a source switch.
Multiple-matrix mode permits compatible checkbox selections to overlay.
Hide controls are exposed only in multiple mode. Auto Y on slice change is
enabled by default; disabling it fixes both signal and derivative Y ranges.
The 3D context menu can restore XYZ 1:1:1 data-unit scaling for visible layers,
disabling automatic height scaling and removing stretched axis alignment.
Nonfinite annotations and optional clipping emphasis retain per-channel settings;
they do not change numeric exports or invalidate cached derivatives.
2D image/points, 3D surface/points and 1D/2D/3D point diameters are retained per
channel, including mixed point/surface overlays. Grid sampling is shared by
2D points and 3D; full-resolution images, signals and numeric exports are unchanged.
Multichannel matrices are noncheckable expandable groups; single-channel matrices
are checkable leaves without a child row. In multiple mode, row clicks only edit.
Removal only releases session entries.
Ctrl/Shift row selection independently chooses image-merge candidates; visibility
checkboxes still control plots. RGB/RGBA/MA composition creates an ImageSource
with per-channel ranges/gains and preview, preserving native/fusion subchannels.
The 1D slice context menu can add every visible curve as an independent signal,
including RGB(A) traces and overlay slices. Copies keep crop, axis coordinates,
alpha weighting and value-bound settings. They are added unchecked so the 2D
view remains available; this persists only in the current session, not on disk.
Complex sources ask for displayed channels or one raw complex slice. Each source
is asked once; identical complex slices of its visible channels are consolidated.
Complex copies ignore scalar bounds, matching complex slice file exports.
Raw data has an independent matrix-name dropdown; unchecked channels stay hidden.
After Fourier calculation, Yes displays only the new result; No adds it unchecked
and retains the current selection, visibility and views.
The Transform menu also offers finite-record 1D Laplace planes and contour-based
inversion; both use the same background jobs and result-selection question.
Data conversion and forward Laplace ask complex sources for the active channel
or full complex input when both are supported. Inverse Laplace explicitly
requires both parts; its question disables current-channel input with a reason.
Data conversion adds dB, angle, magnitude, logarithm, affine and normalization operations with
full/crop/slice scopes; results retain sample coordinates and are separate entries.
Export figure opens a modal preview for current 2D/3D/signal/derivative views,
including overlays, titles and legends, with pixel width and print DPI settings.
File commands and Fit views share the matrix panel; the old top bar is hidden.
Rename is available through the tree context menu/F2; Close all is in Close's
arrow menu. Numeric export settings live in a separate modal window. Complex
sources first ask for the current channel or both complex components, including
signal and slice exports; cancellation leaves settings unchanged. The active
source is explicitly identified as complex in the matrix panel and export dialog.
The matrix context menu can save all source groups in one NPZ/MAT/XLSX bundle,
including hidden and generated matrices. Full original arrays are copied in a
worker; view settings, bounds and crops are excluded. Images split native channels,
complex arrays stay intact in NPZ/MAT and use paired real/imag sheets in XLSX.
Multichannel sources offer Export channel, retaining just the selected component.
Whole image/numeric-channel exports preserve source channels; PNG/BMP normalize
one real 2D matrix to grayscale. PNG also preserves RGB/RGBA/MA uint8 pixels,
independently of plot image exports.
Native context menus reuse processing/export controls. Tree right-click chooses
an editing target without altering visibility; canvas clicks open menus while
right drags retain the existing 3D camera gesture.
View settings beside each plot opens one shared appearance dialog with 1D, 2D,
3D, Colors and Markers pages. The sidebar retains interpretation, data crops,
display sampling and overlay alignment; it has no standalone style buttons.
Slice navigation stays beside the profile; its colors/lift/opacity live with
the relevant 2D/3D settings. Context menus keep consistent Appearance shortcuts.
Appearance locks default on for 1D/slices, 2D and 3D rendering, with a separate
shared lock for value marker flags/sizes. Locked styles override saved channel
settings without overwriting them; unlocking restores the local styles. A
separate default-on color lock retains line/colormap/value-marker colors only
in single matrix mode, suspending its snapshot while multiple mode uses local
colors. Derivative thresholds, data crops and numerical/scaling ranges are excluded.
In multiple mode, 1D appearance locking is suspended: rendering mode, line
pattern and point shape remain per-channel, while line width and point size
always use one shared snapshot, including for hidden entries when activated.
"""

from collections import deque
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from enum import Enum, auto
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, cast

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from vtkmodules.vtkRenderingCore import vtkCamera

from .app import DEFAULT_MAX_EDGE, FILE_FILTER, JobKind, ViewerWindow
from .coordinates import AxisMap
from .bundle_export import BUNDLE_FORMATS, prepare_bundle, serialize_bundle
from .context_menus import WorkspaceMenus, supports_unit_conversion
from .cursor_readings import CursorPanel
from .channel_tree import ChannelItem
from .view_settings import AppearancePage, ViewSettingsDialog
from .view_scaling import Axis, ViewScaling
from .data_model import (Component, Document, FilterMode, Frame, ImageMember, Limits, RealArray,
                         Selection, ViewMode, default_selection, image_channel_selection, prepare_frame, select_image_member)
from .fourier import TransformDirection, TransformOptions, TransformResult, run_transform
from .fourier_dialog import FourierDialog
from .laplace import LaplaceDirection, LaplaceOptions, run_laplace
from .laplace_dialog import LaplaceDialog
from .complex_merge import MergeInput, MergeMatrix, MergeMode, PhaseUnit, run_merge
from .complex_merge_dialog import ComplexMergeDialog
from .image_merge_dialog import ImageMergeDialog
from .cloud_outlier_dialog import CloudOutlierDialog
from .complex_input import ComplexDataChoice, choose_complex_data
from .conversion_batch import ConversionSource, run_conversions, validate_sources
from .data_conversion import COMPLEX_CONVERSIONS, Conversion, ConversionOptions
from .data_conversion_dialog import DataConversionDialog
from .import_catalog import INSPECT_EXTENSIONS, ImportCatalog, ImportChoice, SplitAxis, inspect_source
from .import_dialog import ImportDialog, SplitArrayDialog, choose_ply_geometry
from .ply_loader import PlyAction
from .export_dialog import ComplexExportChoice, choose_complex_export
from .exporting import ExportFormat, ExportLayout, ExportSnapshot, ExportTarget
from .excel_io import serialize_excel
from .figure_dialog import FigureExportDialog
from .figure_export import FigureSource, FigureView, figure_stem, plot_source, surface_source
from .view_extrema import ViewExtrema
from .plot_support import pyside_graphics_view
from .qt_widgets import NoWheelComboBox
from .profile_view import CHANNEL_COLORS, JumpMode
from .preferences import ViewerPreferences
from .raw_view import DEFAULT_COLUMN_WIDTH
from .render_style import (DEFAULT_DASH_SCALE, DEFAULT_LINE_COLOR, DEFAULT_LINE_WIDTH, DEFAULT_POINT_SIZE,
                           CurveStyle, ImageStyle, LineStyle, PointShape, SurfaceStyle)
from .surface_view import ProfileStyle
from .slice_snapshot import freeze_slice
from .value_markers import DEFAULT_MARKER_SIZE, MarkerStyle
from .workspace import (COLORS, Alignment, ChannelChoice, LoadedFile, MatrixEntry, PlotPresentation, RenderLayer, Setting,
                        active_channel, align_axis, channel_choices, coordinate_bounds, duplicate_matrix, duplicate_names,
                        family, height_bounds, load_file,
                        overlay_auto_height, profile_series, AUTO_HEIGHT_FRACTION)
from .workspace_export import (ExportScope, default_stem, mat_variable_names,
                               prepare_displayed_export, serialize_displayed_mat)
from .ui_overlay_colors import Ui_OverlayColors
from .ui_workspace_actions import Ui_WorkspaceActions

if TYPE_CHECKING:
    from .comparison_window import ComparisonWindow

SETTINGS: tuple[str, ...] = (
    "filter_low", "filter_high", "filter_mode", "color_low", "color_high", "colormap",
    "max_edge", "max_points", "point_size", "auto_height", "height_scale", "db_floor",
    "image_style", "image_point_size", "surface_style",
    "crop_x_start", "crop_x_end", "crop_y_start", "crop_y_end",
    "crop_point_x_min", "crop_point_x_max", "crop_point_y_min", "crop_point_y_max",
    "show_nonfinite", "highlight_clipped", "nonfinite_size",
)
PROFILE_SETTINGS: tuple[str, ...] = ("jump_mode", "jump_threshold", "curve_style", "curve_color", "profile_point_size",
                                    "profile_line_width", "profile_line_style", "profile_dash_scale", "profile_point_shape")
PROFILE_SIZE_SETTINGS: tuple[str, ...] = ("profile_point_size", "profile_line_width")
APPEARANCE_SETTINGS: dict[AppearancePage, tuple[str, ...]] = {
    AppearancePage.SIGNAL: ("curve_style", "profile_point_size", "profile_line_width", "profile_line_style",
                            "profile_dash_scale", "profile_point_shape"),
    AppearancePage.IMAGE: ("image_style", "image_point_size"),
    AppearancePage.SURFACE: ("surface_style", "point_size"),
    AppearancePage.COLORS: ("curve_color", "colormap", "clip_color", "nonfinite_positive_color",
                            "nonfinite_negative_color", "nonfinite_nan_color"),
    AppearancePage.MARKERS: ("show_nonfinite", "highlight_clipped", "nonfinite_size"),
}
MATRIX_COLUMN_WIDTHS: tuple[int, ...] = (320, 140, 60, 90)


class DuplicateChoice(Enum):
    """Explicit decisions for an already loaded source matrix."""

    NEW = auto()
    REPLACE = auto()
    SKIP = auto()


@dataclass(frozen=True)
class SwitchViewState:
    """Presentation-only snapshot retained until a replacement frame is ready."""

    ranges: tuple[tuple[tuple[float, float], tuple[float, float]], ...]
    camera: vtkCamera
    derivative_ready: bool
    surface_z_bounds: tuple[float, float] | None


@dataclass(frozen=True)
class ChannelView:
    """Visible tabs and navigation at the last single-channel display."""

    tab: int
    profile_tab: int
    navigation: SwitchViewState


@dataclass(frozen=True)
class PreparedEntry:
    """One worker result, guarded by a per-entry revision token."""

    uid: int
    revision: int
    frame: Frame | None
    error: str = ""
    document: Document | None = None
    selection: Selection | None = None


class WorkspaceWindow(ViewerWindow):
    """Extend the single-matrix workbench with independently configured entries.

    Args:
        max_edge: Optional session override for the saved grid sampling default.
        initial_mode: Optional interpretation override for the first source.
        initial_channel_axis: Optional channel axis for the first source.
    """

    comparison_only = False

    def __init__(self, max_edge: int | None = None, initial_mode: str | None = None,
                 initial_channel_axis: int | None = None) -> None:
        self.entries: list[MatrixEntry] = []
        self.comparisons: set[ComparisonWindow] = set()
        self.channel_views: dict[int, ChannelView] = {}
        self.active_uid: int | None = None
        self._view_override: MatrixEntry | None = None
        self._raw_matrix_uid: int | None = None
        self._raw_display_uid: int | None = None
        self.reference_uid: int | None = None
        self._uid = 0
        self._restoring = False
        self._painting_active = False
        self._rendering = False
        self._append_pending = False
        self._pending_files: deque[tuple[Path, str | None, ViewMode | None, int | None]] = deque()
        self._pending_activation: int | None = None
        self._resolved_import_paths: dict[Path, Path] = {}
        self._name_fit_pending = False
        self._duplicate_choice: DuplicateChoice | None = None
        self._ply_action: PlyAction | None = None
        self._opening_modes: dict[tuple[int, int, bool], ViewMode] = {}
        self._split_choices: dict[tuple[SplitAxis, int], bool] = {}
        self._workspace_ready = False
        self._profile_uses_overlay = False
        self._geometry_glossy = False
        self._render_layers: tuple[RenderLayer, ...] = ()
        self._preparing: dict[int, int] = {}
        self._preparation_jobs: dict[int, tuple[tuple[int, int], ...]] = {}
        self._fourier_dialog: FourierDialog | None = None
        self._laplace_dialog: LaplaceDialog | None = None
        self._merge_dialog: ComplexMergeDialog | None = None
        self._image_merge_dialog: ImageMergeDialog | None = None
        self._conversion_dialog: DataConversionDialog | None = None
        self._import_dialog: ImportDialog | SplitArrayDialog | None = None
        self._single_render_key: tuple[int, int] | None = None
        self._last_single_view: tuple[int, ViewMode, tuple[int, ...]] | None = None
        self._switch_view: tuple[int, SwitchViewState] | None = None
        self._loading_channel_uid: int | None = None
        self.appearance_locks: dict[AppearancePage, QtWidgets.QCheckBox] = {}
        self._locked_appearance: dict[str, Setting] = {}
        self._color_lock_single_mode = True
        self._shared_profile_sizes: dict[str, Setting] = {}
        super().__init__(DEFAULT_MAX_EDGE if max_edge is None else max_edge, initial_mode, initial_channel_axis)
        self.overlay_profile.settings_changed.connect(self._profile_settings_changed)
        self._defaults = self._read_settings()
        self._presentation_uid: int | None = None
        self._restore_plot_ranges = False
        self._default_presentation = self._read_presentation()
        self._overlay_presentation = self._default_presentation
        self._shared_profile_sizes = {name: self._defaults[name] for name in PROFILE_SIZE_SETTINGS}
        for page, names in APPEARANCE_SETTINGS.items():
            label = ("Lock colors across matrices (single matrix mode)" if page == AppearancePage.COLORS else
                     "Lock value marker appearance across matrices" if page == AppearancePage.MARKERS else
                     "Lock appearance across matrices")
            lock = QtWidgets.QCheckBox(label)
            lock.setChecked(True)
            lock.setToolTip("Keep line color, scalar colormap and value-marker colors across matrices/channels in single matrix mode. "
                            "Multiple matrices always use their own colors. Color range and native RGB channel colors are unchanged."
                            if page == AppearancePage.COLORS else
                            "Keep 1D rendering, line pattern, point shape and sizes across matrices in single mode. "
                            "Multiple mode always shares line width/point size; other styles belong to the selected matrix/channel."
                            if page == AppearancePage.SIGNAL else
                            "Keep rendering styles and sizes when switching matrices/channels. Ranges and data settings are excluded. "
                            "Unlock to restore saved per-matrix appearance. Colors and shared value markers have separate locks.")
            self.appearance_locks[page] = lock
            self._locked_appearance.update({name: self._defaults[name] for name in names})
            lock.toggled.connect(partial(self._appearance_lock_changed, page))
        for name in tuple(self._defaults):
            if name.startswith("crop_"):
                self._defaults.pop(name)
        self.matrix_box.show()
        self._build_workspace()
        self.raw_view.matrix_combo.currentIndexChanged.connect(self._raw_matrix_changed)
        self.raw_view.hex_checkbox.toggled.connect(self._raw_style_changed)
        self.raw_view.column_width.valueChanged.connect(self._raw_style_changed)
        self.export_scope = NoWheelComboBox()
        for scope in ExportScope:
            self.export_scope.addItem(scope.value, scope.value)
        self.export_form.insertRow(0, "Scope", self.export_scope)
        self.export_scope.currentIndexChanged.connect(self._export_scope_changed)
        self.figure_export_button = QtWidgets.QPushButton("Export figure…")
        self.figure_export_button.setToolTip("Save the current plot/camera, including visible overlays, as an image.")
        self.figure_export_button.clicked.connect(self._export_figure)
        self.export_form.addRow(self.figure_export_button)
        self._workspace_ready = True
        self.scaling = ViewScaling(self)
        self.context_menus = WorkspaceMenus(self)
        self.view_settings = ViewSettingsDialog(self)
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
        self.preferences = None if self.comparison_only else ViewerPreferences(self, grid_override=max_edge)

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        for child in tuple(self.comparisons):
            child.close()
        if self.preferences is not None:
            self.preferences.save()
        super().closeEvent(event)

    def _build_workspace(self) -> None:
        layout = self.matrix_panel_layout
        self.selection_modes = QtWidgets.QButtonGroup(self)
        self.selection_modes.addButton(self.single_matrix_mode)
        self.selection_modes.addButton(self.multiple_matrix_mode)
        self.single_matrix_mode.setChecked(True)
        self.multiple_matrix_mode.toggled.connect(self._display_mode_changed)
        self.open_file_action = QtGui.QAction("Open and replace…", self)
        self.open_file_action.setShortcut(QtGui.QKeySequence.StandardKey.Open)
        self.open_file_action.setToolTip("Open one or more files and replace the current session.")
        self.open_file_action.triggered.connect(self._choose_file)
        self.addAction(self.open_file_action)
        self.open_file_button.setShortcut(QtGui.QKeySequence())
        self.add_file_action = QtGui.QAction("Open…", self)
        self.add_file_action.setShortcut(QtGui.QKeySequence("Ctrl+Shift+O"))
        self.add_file_action.setToolTip("Open one or more files in this session. Existing matrices remain in the list.")
        self.add_file_action.triggered.connect(self._choose_overlay)
        self.addAction(self.add_file_action)
        self.add_overlay.setDefaultAction(self.add_file_action)
        self.add_overlay.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        file_menu = QtWidgets.QMenu(self.add_overlay)
        file_menu.addActions([self.add_file_action, self.open_file_action])
        self.add_overlay.setMenu(file_menu)
        self.fourier_button.setEnabled(False)
        transform_menu = QtWidgets.QMenu(self.fourier_button)
        self.conversion_action = transform_menu.addAction("Data conversion…")
        self.conversion_action.triggered.connect(self._choose_data_conversion)
        inverse = Conversion.UNIT_TO_PHASE
        self.unit_to_phase_action = transform_menu.addAction(f"{inverse.value}…")
        self.unit_to_phase_action.triggered.connect(lambda: self._choose_data_conversion(operation=inverse))
        transform_menu.aboutToShow.connect(self._update_unit_to_phase_action)
        transform_menu.addSeparator()
        self.fourier_action = transform_menu.addAction("Fourier…")
        self.fourier_action.triggered.connect(self._choose_fourier)
        self.laplace_action = transform_menu.addAction("Laplace…")
        self.laplace_action.triggered.connect(self._choose_laplace)
        self.cloud_outlier_action = transform_menu.addAction("Remove point cloud outliers…")
        self.cloud_outlier_action.setEnabled(False)
        self.cloud_outlier_action.triggered.connect(self._choose_cloud_outliers)
        transform_menu.addSeparator()
        self.merge_action = transform_menu.addAction("Complex matrix merge…")
        self.merge_action.setEnabled(False)
        self.merge_action.triggered.connect(self._choose_complex_merge)
        self.image_merge_action = transform_menu.addAction("Image merge (selected rows)…")
        self.image_merge_action.setEnabled(False)
        self.image_merge_action.triggered.connect(self._choose_image_merge)
        self.fourier_button.setMenu(transform_menu)
        actions = self.matrix_panel_actions
        self.none_visible.setVisible(self.multiple_matrix_mode.isChecked())
        self.none_visible.clicked.connect(self._hide_all)
        self.remove_action = QtGui.QAction("Close", self)
        self.remove_action.setToolTip("Close the highlighted matrices and all their channels.")
        self.remove_action.triggered.connect(self._remove_selected)
        self.remove_matrix.setDefaultAction(self.remove_action)
        self.remove_matrix.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.remove_all = QtGui.QAction("Close all", self)
        self.remove_all.triggered.connect(self._remove_all)
        self.remove_all.setToolTip("Close all matrices in this session. Source files are unchanged.")
        remove_menu = QtWidgets.QMenu(self.remove_matrix)
        remove_menu.addActions([self.remove_action, self.remove_all])
        self.remove_matrix.setMenu(remove_menu)
        old_bar = self.file_bar.layout()
        assert old_bar is not None
        old_bar.removeWidget(self.fit_views_button)
        actions.addWidget(self.fit_views_button)
        self.keep_same_shape_view = QtGui.QAction("Keep view for same shape", self)
        self.keep_same_shape_view.setCheckable(True)
        self.keep_same_shape_view.setChecked(True)
        self.keep_same_shape_view.setToolTip(
            "Keep pan and zoom for matching array dimensions in Single matrix mode. "
            "A matrix surface also needs matching visible Z minima and maxima to keep its camera.")
        self.file_bar.hide()
        self.matrix_list.setHeaderLabels(["Matrix / channel", "Shape · type", "Color", "Opened as"])
        self.matrix_list.header().moveSection(3, 2)
        self.matrix_list.setRootIsDecorated(True)
        self.matrix_list.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.matrix_list.header().setStretchLastSection(False)
        self.matrix_list.header().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        self.matrix_list.header().setToolTip("Drag column dividers to resize. Scroll horizontally to see columns outside the panel.")
        for column, width in enumerate(MATRIX_COLUMN_WIDTHS):
            self.matrix_list.setColumnWidth(column, width)
        self.matrix_list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.matrix_list.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.matrix_list.itemClicked.connect(self._list_clicked)
        self.matrix_list.itemActivated.connect(self._list_activated)
        self.matrix_list.itemChanged.connect(self._list_checked)
        self.matrix_list.itemDoubleClicked.connect(self._list_color)
        self.matrix_list.itemSelectionChanged.connect(self._sync_processing_actions)
        self.matrix_list.reordered.connect(self._tree_reordered)
        self.matrix_list.setToolTip(f"{self.matrix_list.toolTip()}\nDrag matrices or sibling channels to reorder them. "
                                   "Ctrl/Shift-click rows to select image-merge candidates without changing plotted channels.")
        self.rename_shortcut = QtGui.QShortcut(QtGui.QKeySequence("F2"), self.matrix_list)
        self.rename_shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.rename_shortcut.activated.connect(self._rename_selected)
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
        self.info.setParent(self.matrix_box)
        layout.addWidget(self.info)
        self.workspace_split.setSizes([270, 570])
        self.workspace_split.setStretchFactor(1, 1)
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

    def _entry(self, uid: int | None = None) -> MatrixEntry | None:
        if uid is None and self._view_override is not None:
            return self._view_override
        wanted = self.active_uid if uid is None else uid
        return next((entry for entry in self.entries if entry.uid == wanted), None)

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
        checked = [entry for entry in self.entries if entry.visible]
        return (self._workspace_ready and self.multiple_matrix_mode.isChecked()
                and (len(checked) > 1 or bool(checked and (checked[0].uid != self.active_uid
                     or self.reference_uid not in (None, checked[0].uid)))))

    def _display_mode_changed(self, multiple: bool) -> None:
        """Switch selection policy, retaining at most one checked channel in single mode."""
        if not self._workspace_ready:
            return
        self.keep_same_shape_view.setEnabled(not multiple)
        self._switch_view = None
        self._last_single_view = None
        self._store_entry()
        if multiple:
            settings = self._read_profile_settings()
            self._shared_profile_sizes.update({name: settings[name] for name in PROFILE_SIZE_SETTINGS})
        self._color_lock_single_mode = not multiple
        self.appearance_locks[AppearancePage.COLORS].setEnabled(not multiple)
        self.appearance_locks[AppearancePage.SIGNAL].setEnabled(not multiple)
        entry = self._entry()
        if entry is not None:
            self._restoring = True
            try:
                self._restore_settings(entry, restore_views=entry.visible or self._overlay())
            finally:
                self._restoring = False
        self.add_overlay.setText("Open…")
        if not multiple:
            selected = self._entry()
            retained = selected if selected is not None and selected.visible else next(
                (entry for entry in self.entries if entry.visible), None)
            if retained is not None:
                for entry in self.entries:
                    entry.visible = entry.uid == retained.uid
                self.reference_uid = retained.uid
                self._activate(retained)
                return
        self._refresh_list()
        self._sync_alignment()
        self._prepare_missing()
        self._render_workspace(reset=True)

    def _groups(self) -> dict[int, list[MatrixEntry]]:
        groups: dict[int, list[MatrixEntry]] = {}
        for entry in self.entries:
            groups.setdefault(entry.matrix_uid or entry.uid, []).append(entry)
        return groups

    def _expand_channels(self, entry: MatrixEntry) -> None:
        """Create lightweight channel states; hidden images are decoded only on use."""
        group = entry.matrix_uid or entry.uid
        entry.matrix_uid = group
        existing = {active_channel(item) for item in self.entries if (item.matrix_uid or item.uid) == group}
        for choice in channel_choices(entry):
            if choice in existing:
                continue
            self._uid += 1
            color = self._default_color(self._uid, choice.image_key)
            clone = replace(entry, uid=self._uid, matrix_uid=group, visible=False, frame=None,
                            selection=replace(entry.selection, component=choice.component, channel=choice.channel),
                            color=color, settings=entry.settings.copy(), manual_ranges=entry.manual_ranges.copy(),
                            image_key=choice.image_key)
            self.entries.append(clone)

    @staticmethod
    def _default_color(uid: int, image_key: str | None = None) -> str:
        fallback = COLORS[(uid - 1) % len(COLORS)]
        return CHANNEL_COLORS.get(ImageMember(image_key), fallback) if image_key is not None else fallback

    @staticmethod
    def _channel_label(entry: MatrixEntry) -> str:
        return f"{entry.label} / {active_channel(entry).label}"

    @staticmethod
    def _channel_loaded(entry: MatrixEntry) -> bool:
        return entry.image_key is None or entry.image_key == entry.document.key

    def _read_profile_settings(self) -> dict[str, Setting]:
        """Read curve controls from the visible single/overlay profile widget."""
        profile = self.overlay_profile if self._profile_uses_overlay else self.profile_view
        return {"jump_mode": profile.jump_mode.currentIndex(),
                "jump_threshold": profile.jump_threshold.value(),
                "curve_style": profile.style_selector.currentIndex(),
                "profile_point_size": profile.point_size.value(),
                "profile_line_width": profile.line_width.value(),
                "profile_line_style": int(profile.line_style.currentData()),
                "profile_dash_scale": profile.dash_scale.value(),
                "profile_point_shape": str(profile.point_shape.currentData()),
                "curve_color": self.profile_view.color.name()}

    def _read_presentation(self) -> PlotPresentation:
        """Snapshot controls owned by the displayed plot, independently of the editing row."""
        surface = self.surface_view
        material = surface.canvas.material
        dx, dy, dz = material.offset
        profile = self.overlay_profile if self._profile_uses_overlay else self.profile_view
        return PlotPresentation(
            slice_direction=self.profile_direction.currentIndex(),
            slice_index=self.profile_index.value(), slice_selected=self._profile_selected,
            slice_auto_y=self._profile_auto_y, slice_style=self.profile_style.currentText(),
            slice_lift=self.profile_lift.value(), slice_opacity=self.profile_opacity.value(),
            slice_colors=(self._profile_color_2d.name(), self._profile_color_3d.name()),
            signal_grid=bool(profile.signal_pane.plot_item.getAxis("bottom").grid),
            derivative_grid=bool(profile.derivative_pane.plot_item.getAxis("bottom").grid),
            image_equal_xy=self.image_view.equal_xy_override,
            signal_equal_xy=profile.signal_pane.view_box.state["aspectLocked"] is not False,
            derivative_equal_xy=profile.derivative_pane.view_box.state["aspectLocked"] is not False,
            material_color=material.color, light_offset=(float(dx), float(dy), float(dz)),
            mesh_lines=surface.mesh_line_preferences, parallel=self.parallel.isChecked(),
            axis_scale=surface.canvas.axis_scale, equal_xy=surface.equal_xy_locked, z_range=surface.z_view_range)

    def _switch_presentation(self, entry: MatrixEntry | None, overlay: bool) -> None:
        """Bind shared plot controls to their next owner before rendering its frame."""
        uid = entry.uid if entry is not None else None
        if uid == self._presentation_uid:
            return
        if self._presentation_uid is None:
            self._overlay_presentation = self._read_presentation()
        elif (previous := self._entry(self._presentation_uid)) is not None:
            previous.presentation = self._read_presentation()
            if not self._restore_plot_ranges:
                self.scaling.capture_manual_ranges(previous)
        self._presentation_uid = uid
        self._restore_plot_ranges = entry is not None and bool(entry.manual_ranges)
        state = (entry.presentation or self._default_presentation) if entry is not None else self._overlay_presentation
        surface = self.surface_view
        material = surface.canvas.material
        material.color = state.material_color
        material.offset = np.array(state.light_offset)
        surface.mesh_line_preferences = state.mesh_lines
        surface.canvas.axis_scale = state.axis_scale
        surface.equal_xy_locked = state.equal_xy
        surface.z_view_range = state.z_range
        self._set_color_icon(self.material_color_button, QtGui.QColor(material.color))
        with QtCore.QSignalBlocker(self.parallel):
            self.parallel.setChecked(state.parallel)
        surface.canvas.set_parallel_projection(state.parallel)
        self._profile_color_2d, self._profile_color_3d = map(QtGui.QColor, state.slice_colors)
        self._set_color_icon(self.profile_color_2d_button, self._profile_color_2d)
        self._set_color_icon(self.profile_color_3d_button, self._profile_color_3d)
        self.image_view.set_profile_color(self._profile_color_2d)
        with (QtCore.QSignalBlocker(self.profile_direction), QtCore.QSignalBlocker(self.profile_index),
              QtCore.QSignalBlocker(self.profile_style), QtCore.QSignalBlocker(self.profile_lift),
              QtCore.QSignalBlocker(self.profile_opacity)):
            self.profile_direction.setCurrentIndex(state.slice_direction)
            # The incoming crop may lie outside the previous spin box range.
            self.profile_index.setRange(min(self.profile_index.minimum(), state.slice_index),
                                        max(self.profile_index.maximum(), state.slice_index))
            self.profile_index.setValue(state.slice_index)
            self.profile_style.setCurrentText(state.slice_style)
            self.profile_lift.setValue(state.slice_lift)
            self.profile_opacity.setValue(state.slice_opacity)
        self._profile_selected = state.slice_selected
        surface.profile_style = ProfileStyle(state.slice_style)
        self.profile_style_options.setCurrentIndex(0 if surface.profile_style == ProfileStyle.RAISED_CURVE else 1)
        surface.profile_color = self._profile_color_3d.name()
        surface.profile_lift = state.slice_lift / 100
        surface.section_opacity = state.slice_opacity / 100
        if state.slice_auto_y != self._profile_auto_y:
            self._set_profile_auto_y(state.slice_auto_y)
        profile = self.overlay_profile if overlay else self.profile_view
        self.image_view.set_equal_xy(state.image_equal_xy)
        for pane, grid, equal_xy in ((profile.signal_pane, state.signal_grid, state.signal_equal_xy),
                                      (profile.derivative_pane, state.derivative_grid, state.derivative_equal_xy)):
            pane.view_box.setAspectLocked(equal_xy and not self.scaling.y_range_lock, ratio=1)
            pane.plot_item.showGrid(x=grid, y=grid, alpha=.2)

    def _appearance_lock_enabled(self, page: AppearancePage) -> bool:
        """Suspend color/1D-style sharing in multiple mode; sizes stay shared."""
        return self.appearance_locks[page].isChecked() and (
            page not in (AppearancePage.COLORS, AppearancePage.SIGNAL) or self._color_lock_single_mode)

    def _remember_locked_appearance(self) -> None:
        """Capture live view styles without overwriting per-matrix settings."""
        if self._restoring or not self.appearance_locks:
            return
        settings = self._read_settings()
        settings.update(self._read_profile_settings())
        if not self._color_lock_single_mode:
            self._shared_profile_sizes.update({name: settings[name] for name in PROFILE_SIZE_SETTINGS})
        for page, names in APPEARANCE_SETTINGS.items():
            if self._appearance_lock_enabled(page):
                self._locked_appearance.update({name: settings[name] for name in names})

    def _effective_settings(self, entry: MatrixEntry) -> dict[str, Setting]:
        """Overlay applicable style/color locks on a copy; data settings stay local."""
        settings = entry.settings.copy()
        for page, names in APPEARANCE_SETTINGS.items():
            if self._appearance_lock_enabled(page):
                settings.update({name: self._locked_appearance[name] for name in names})
        if not self._color_lock_single_mode:
            settings.update(self._shared_profile_sizes)
        return settings

    def _appearance_lock_changed(self, page: AppearancePage, enabled: bool) -> None:
        """Start sharing current styles, or restore saved styles without refitting."""
        self._remember_locked_appearance()
        settings = self._read_settings()
        settings.update(self._read_profile_settings())
        if enabled:
            values = {name: settings[name] for name in APPEARANCE_SETTINGS[page]}
            self._locked_appearance.update(values)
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
        excluded = {name for group, names in APPEARANCE_SETTINGS.items()
                    if group == page or self._appearance_lock_enabled(group) for name in names}
        if not self._color_lock_single_mode:
            excluded.update(PROFILE_SIZE_SETTINGS)
        entry.settings.update({name: value for name, value in settings.items() if name not in excluded})

    def _store_visible_profile_settings(self) -> None:
        """Keep curve settings with the checked source while editing a hidden one."""
        entry = self._entry()
        if entry is not None and not entry.visible and not self._overlay():
            shown = next((member for member in self.entries if member.visible), None)
            if shown is not None and self._last_single_view is not None and shown.uid == self._last_single_view[0]:
                profile = self._read_profile_settings()
                if self._appearance_lock_enabled(AppearancePage.SIGNAL):
                    profile = {key: value for key, value in profile.items() if key not in APPEARANCE_SETTINGS[AppearancePage.SIGNAL]}
                if self._appearance_lock_enabled(AppearancePage.COLORS):
                    profile.pop("curve_color", None)
                shown.settings.update(profile)

    def _read_settings(self) -> dict[str, Setting]:
        settings: dict[str, Setting] = {}
        for name in SETTINGS:
            widget = getattr(self, name)
            if isinstance(widget, QtWidgets.QLineEdit):
                settings[name] = widget.text()
            elif isinstance(widget, QtWidgets.QComboBox):
                settings[name] = widget.currentText()
            elif isinstance(widget, QtWidgets.QCheckBox):
                settings[name] = widget.isChecked()
            elif isinstance(widget, (QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox)):
                settings[name] = widget.value()
        settings.update(self._read_profile_settings())
        settings["clip_color"] = self._clip_color.name()
        settings.update({f"nonfinite_{kind.name.lower()}_color": color.name()
                         for kind, color in self._nonfinite_colors.items()})
        entry = self._entry()
        if self._workspace_ready and not self._overlay() and entry is not None and not entry.visible:
            for name in PROFILE_SETTINGS:
                settings[name] = entry.settings.get(name, settings[name])
        return settings

    def _store_entry(self, *, apply_limits: bool = False) -> None:
        entry = self._entry()
        if entry is None or self._restoring or entry.uid == self._loading_channel_uid or not self._channel_loaded(entry):
            return
        self._store_visible_profile_settings()
        self._remember_locked_appearance()
        settings = self._read_settings()
        for page, names in APPEARANCE_SETTINGS.items():
            if self._appearance_lock_enabled(page):
                settings.update({name: entry.settings.get(name, self._defaults[name]) for name in names})
        if not self._color_lock_single_mode:
            settings.update({name: entry.settings.get(name, self._defaults[name]) for name in PROFILE_SIZE_SETTINGS})
        entry.settings = settings
        entry.crop = self._crop
        try:
            selection = self._selection()
        except ValueError:
            return
        previous = entry.selection
        entry.selection = selection
        if apply_limits or self._rebuild.isActive():
            try:
                entry.limits = self._value_limits(selection)
            except ValueError:
                pass  # Keep the last applied limits while the field contains a draft.
        # Axis interpretation belongs to the source, while each channel keeps
        # its own component, crop, value bounds and rendering settings.
        if (entry.document.image_source is None and
                replace(previous, component=selection.component, channel=selection.channel,
                        db_floor=selection.db_floor) != selection):
            self._reconcile_channels(entry)

    def _reconcile_channels(self, entry: MatrixEntry) -> None:
        """Rebuild a numeric source's channel choices after axis/mode changes."""
        group = entry.matrix_uid or entry.uid
        members = self._groups()[group]
        selection = entry.selection
        count = entry.document.array.shape[selection.channel_axis] if selection.channel_axis is not None else 1
        kept: dict[ChannelChoice, MatrixEntry] = {active_channel(entry): entry}
        removed: set[int] = set()
        for member in members:
            if member is entry:
                continue
            member.selection = replace(selection, component=member.selection.component,
                                       channel=min(max(member.selection.channel, 0), count - 1),
                                       db_floor=member.selection.db_floor)
            choice = active_channel(member)
            if choice in kept:
                kept[choice].visible |= member.visible
                removed.add(member.uid)
                continue
            kept[choice] = member
            member.frame = None
            member.revision += 1
            member.crop = entry.crop
            for name in SETTINGS:
                if name.startswith("crop_") and name in entry.settings:
                    member.settings[name] = entry.settings[name]
        self.entries[:] = [member for member in self.entries if member.uid not in removed]
        if self.reference_uid in removed:
            self.reference_uid = entry.uid
        self._expand_channels(entry)

    def _restore_settings(self, entry: MatrixEntry, *, restore_views: bool = True) -> None:
        entry = replace(entry, settings=self._effective_settings(entry))
        for name in SETTINGS:
            if name not in entry.settings:
                continue
            value = entry.settings[name]
            widget = getattr(self, name)
            with QtCore.QSignalBlocker(widget):
                if isinstance(widget, QtWidgets.QLineEdit):
                    widget.setText(str(value))
                elif isinstance(widget, QtWidgets.QComboBox):
                    widget.setCurrentText(str(value))
                elif isinstance(widget, QtWidgets.QCheckBox):
                    widget.setChecked(bool(value))
                elif isinstance(widget, QtWidgets.QSpinBox):
                    widget.setValue(int(value))
                elif isinstance(widget, QtWidgets.QDoubleSpinBox):
                    widget.setValue(float(value))
        for profile in (self.profile_view, self.overlay_profile) if restore_views else ():
            previous_jump = (profile.jump_mode.currentIndex(), profile.jump_threshold.value())
            with (QtCore.QSignalBlocker(profile.jump_mode), QtCore.QSignalBlocker(profile.jump_threshold),
                  QtCore.QSignalBlocker(profile.style_selector), QtCore.QSignalBlocker(profile.point_size),
                  QtCore.QSignalBlocker(profile.line_width), QtCore.QSignalBlocker(profile.line_style),
                  QtCore.QSignalBlocker(profile.point_shape), QtCore.QSignalBlocker(profile.dash_scale)):
                profile.jump_mode.setCurrentIndex(int(entry.settings.get("jump_mode", JumpMode.GAPS_ONLY)))
                profile.jump_threshold.setValue(float(entry.settings.get("jump_threshold", 1.0)))
                profile.style_selector.setCurrentIndex(int(entry.settings.get("curve_style", 0)))
                profile.point_size.setValue(float(entry.settings.get("profile_point_size", DEFAULT_POINT_SIZE)))
                profile.line_width.setValue(float(entry.settings.get("profile_line_width", DEFAULT_LINE_WIDTH)))
                profile.line_style.setCurrentIndex(profile.line_style.findData(int(entry.settings.get("profile_line_style", LineStyle.SOLID.value))))
                profile.dash_scale.setValue(float(entry.settings.get("profile_dash_scale", DEFAULT_DASH_SCALE)))
                profile.sync_dash_control()
                profile.point_shape.setCurrentIndex(profile.point_shape.findData(str(entry.settings.get("profile_point_shape", PointShape.CIRCLE.value))))
                profile.sync_jump_controls()
            if profile is self.profile_view and previous_jump != (profile.jump_mode.currentIndex(), profile.jump_threshold.value()):
                profile._invalidate_derivative()
        self._clip_color = QtGui.QColor(str(entry.settings.get("clip_color", "#ff0000")))
        self._set_color_icon(self.clip_color_button, self._clip_color)
        for kind, default in MarkerStyle().colors():
            color = QtGui.QColor(str(entry.settings.get(f"nonfinite_{kind.name.lower()}_color", default)))
            self._nonfinite_colors[kind] = color
            self._set_color_icon(self.nonfinite_color_buttons[kind], color)
        self._sync_marker_controls()
        if restore_views:
            self.profile_view.color = QtGui.QColor(str(entry.settings.get("curve_color", DEFAULT_LINE_COLOR)))
            self.image_view.set_marker_style(self._marker_style())
            self.profile_view.set_marker_style(self._marker_style())
            self.image_view.set_clip_color(self._clip_color)
            self.profile_view.set_clip_color(self._clip_color)
            self.surface_view.set_clip_color(self._clip_color.name())
        self._sync_height_slider()
        self.height_scale.setEnabled(not self.auto_height.isChecked())
        self.height_slider.setEnabled(not self.auto_height.isChecked())

    @staticmethod
    def _view_shape(entry: MatrixEntry) -> tuple[ViewMode, tuple[int, ...]]:
        """Compare interpreted dimensions, excluding channels and spatial crops."""
        selection = entry.selection
        shape = entry.document.array.shape
        if entry.document.image_source is not None:
            return ViewMode.MATRIX, tuple(entry.document.image_source.pixels.shape[:2])
        if selection.mode in (ViewMode.XY, ViewMode.POINTS):
            assert selection.coordinate_axis is not None
            return family(selection.mode), (shape[1 - selection.coordinate_axis],)
        axes = (selection.y_axis, selection.x_axis) if selection.mode == ViewMode.MATRIX else (selection.x_axis,)
        return family(selection.mode), tuple(shape[axis] for axis in axes if axis is not None)

    def _capture_switch_view(self, entry: MatrixEntry) -> None:
        """Capture once before activation, including asynchronous image channels."""
        if self._switch_view is not None and self._switch_view[0] == entry.uid:
            return
        pending = self._switch_view
        self._switch_view = None
        previous = self._last_single_view
        if (not self.comparison_only and previous is not None and previous[0] != entry.uid
                and previous[0] == self._presentation_uid and pending is None):
            self.channel_views[previous[0]] = self._current_channel_view()
        if (not entry.visible or self.multiple_matrix_mode.isChecked() or not self.keep_same_shape_view.isChecked()
                or previous is None or (previous[0] == entry.uid and pending is None)
                or previous[1:] != self._view_shape(entry)
                or entry.selection.mode in (ViewMode.RAW, ViewMode.POINTS)):
            return
        if pending is not None:
            self._switch_view = (entry.uid, pending[1])
            return
        cached = self.channel_views.get(previous[0])
        navigation = cached.navigation if cached is not None else self._current_channel_view().navigation
        self._switch_view = (entry.uid, navigation)

    def _current_channel_view(self) -> ChannelView:
        """Copy the plot ranges and camera without sharing mutable VTK state."""
        profile = self.overlay_profile if self._profile_uses_overlay else self.profile_view
        boxes = (self.image_view.view_box, profile.view_box, profile.derivative_pane.view_box)
        ranges = tuple(((float(x[0]), float(x[1])), (float(y[0]), float(y[1])))
                       for box in boxes for x, y in (box.viewRange(),))
        camera = vtkCamera()
        camera.DeepCopy(self.surface_view.canvas.camera)
        surface_frame = self.surface_view.canvas.frame
        bounds = surface_frame.visible_bounds if not self._surface_reset and surface_frame is not None else None
        navigation = SwitchViewState(ranges, camera, not profile._derivative_reset, bounds)
        return ChannelView(self.tabs.currentIndex(), profile.tabs.currentIndex(), navigation)

    def _restore_switch_view(self, state: SwitchViewState, keep_camera: bool) -> None:
        """Restore visible ranges without computing hidden derivatives or meshes."""
        boxes = (self.image_view.view_box, self.profile_view.view_box, self.profile_view.derivative_pane.view_box)
        for box, (x, y) in zip(boxes, state.ranges):
            box.setRange(xRange=x, yRange=y, padding=0)
        self.profile_view._derivative_reset = not state.derivative_ready
        if keep_camera:
            self.surface_view.canvas.camera.DeepCopy(state.camera)
            self.surface_view.canvas.set_parallel_projection(self.parallel.isChecked())
            self.surface_view.canvas.reset_camera_clipping_range()
            self.surface_view.canvas.render()
            self._surface_reset = False

    def _activate(self, entry: MatrixEntry) -> None:
        self._capture_switch_view(entry)
        self._store_entry()
        previous = self._entry()
        if previous is not None and (self._rebuild.isActive() or not self._export_ready):
            previous.frame = None
            previous.revision += 1
        self._rebuild.stop()
        self._latest[JobKind.FRAME] = -1
        self._latest[JobKind.LOAD] = -1
        self.active_uid = entry.uid
        self._raw_matrix_uid = entry.matrix_uid or entry.uid
        self._loading_channel_uid = None
        if entry.document.image_source is not None and entry.image_key is not None and entry.document.key != entry.image_key:
            self._loading_channel_uid = entry.uid
            self.document, self.frame, self.frame_selection = entry.document, None, None
            self.controls.setEnabled(False)
            self.raw_view.clear(f"Loading {self._channel_label(entry)}…")
            self._refresh_list()
            self._render_workspace(reset=entry.visible)
            self._submit(JobKind.LOAD, partial(select_image_member, entry.document, entry.image_key))
            self._prepare_missing()
            return
        self._restoring = True
        try:
            self._install_document(entry.document, entry.selection)
            if not entry.visible or self._switch_view is not None:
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

    def _tree_reordered(self, parent_uid: int | None, order: tuple[int, ...]) -> None:
        """Apply the tree order to overlays, readouts, exports and merge candidates."""
        groups = self._groups()
        if parent_uid is None:
            self.entries[:] = [entry for group in order for entry in groups[group]]
        else:
            members = {entry.uid: entry for entry in groups[parent_uid]}
            groups[parent_uid] = [members[uid] for uid in order]
            self.entries[:] = [entry for group in groups.values() for entry in group]
        self._refresh_list(keep_current=True)
        self._render_workspace()

    def _refresh_list(self, *, keep_current: bool = False) -> None:
        # Row selection is an independent processing input, not plot visibility.
        selected_keys = {(int(item.data(0, QtCore.Qt.ItemDataRole.UserRole)), item.parent() is None)
                         for item in self.matrix_list.selectedItems()}
        preserve_selection = len(selected_keys) > 1
        for members in tuple(self._groups().values()):
            self._expand_channels(next((item for item in members if item.uid == self.active_uid), members[0]))
        groups = self._groups()
        if self.channel_views:
            live_ids = {member.uid for member in self.entries}
            for uid in self.channel_views.keys() - live_ids:
                del self.channel_views[uid]
        for child in tuple(self.comparisons):
            child.sync_source(groups.get(child.source_group, []))
        with QtCore.QSignalBlocker(self.matrix_list), QtCore.QSignalBlocker(self.reference):
            existing: list[int] = []
            for row in range(self.matrix_list.topLevelItemCount()):
                item = self.matrix_list.topLevelItem(row)
                if item is not None:
                    existing.append(int(item.data(0, QtCore.Qt.ItemDataRole.UserRole)))
            rebuild = existing != list(groups)
            if rebuild:
                self.matrix_list.clear()
            self.reference.clear()
            for row, (group, members) in enumerate(groups.items()):
                entry = next((member for member in members if member.uid == self.active_uid), members[0])
                if rebuild:
                    item = ChannelItem()
                    self.matrix_list.addTopLevelItem(item)
                else:
                    item = self.matrix_list.topLevelItem(row)
                    assert item is not None
                for column, text in enumerate((entry.label, f"{entry.document.array.shape} · {entry.document.array.dtype}", "")):
                    item.setText(column, text)
                item.setData(0, QtCore.Qt.ItemDataRole.UserRole, group)
                multiple_channels = len(members) > 1
                modes = {member.opening_mode for member in members}
                item.setText(3, entry.opening_mode.value if len(modes) == 1 else "Mixed modes")
                item.setToolTip(3, item.text(3))
                if multiple_channels:
                    item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsUserCheckable)
                    item.setData(0, QtCore.Qt.ItemDataRole.CheckStateRole, None)
                    item.setData(0, QtCore.Qt.ItemDataRole.UserRole + 1, None)
                    font = item.font(0)
                    font.setBold(False)
                    item.setFont(0, font)
                    if self.matrix_list.itemWidget(item, 2) is not None:
                        self.matrix_list.removeItemWidget(item, 2)
                detail = (f"{entry.source_label}\n{entry.document.path}\n"
                          f"Shape: {entry.document.array.shape}\nDtype: {entry.document.array.dtype}\n"
                          f"Size: {entry.document.array.nbytes / 1024**2:,.3f} MiB\n"
                          f"Opened as: {item.text(3)}\nIndices start at 0.")
                if entry.document.transform is not None:
                    detail = f"{detail}\n\n{entry.document.transform.description}"
                if entry.document.laplace is not None:
                    detail = f"{detail}\n\n{entry.document.laplace.description}"
                if entry.document.complex_provenance:
                    detail = f"{detail}\n\n{entry.document.complex_provenance}"
                if entry.document.conversion_provenance:
                    detail = f"{detail}\n\n{entry.document.conversion_provenance}"
                if entry.document.import_provenance:
                    detail = f"{detail}\n\n{entry.document.import_provenance}"
                item.setToolTip(0, detail)
                item.setToolTip(1, detail)
                children = {int(child.data(0, QtCore.Qt.ItemDataRole.UserRole)): child
                            for index in range(item.childCount()) if (child := item.child(index)) is not None}
                valid_uids = {member.uid for member in members} if multiple_channels else set()
                for uid, child in children.items():
                    if uid not in valid_uids:
                        item.takeChild(item.indexOfChild(child))
                for member in members:
                    choice = active_channel(member)
                    child = children.get(member.uid) if multiple_channels else item
                    if child is None:
                        child = ChannelItem(item)
                        child.setData(0, QtCore.Qt.ItemDataRole.UserRole, member.uid)
                    child.setFlags(child.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
                    if multiple_channels:
                        child.setText(0, choice.label)
                        child.setText(3, member.opening_mode.value)
                        child.setToolTip(3, member.opening_mode.value)
                    child.setData(0, QtCore.Qt.ItemDataRole.UserRole + 1, choice)
                    hint = (f"{entry.label} / {choice.label}\nSingle matrix: click to show only this channel. "
                            "Multiple matrices: click to edit; checkbox to add/remove from the overlay.")
                    child.setToolTip(0, hint if multiple_channels else f"{detail}\n\n{hint}")
                    child.setCheckState(0, QtCore.Qt.CheckState.Checked if member.visible else QtCore.Qt.CheckState.Unchecked)
                    chosen = member.uid == self.active_uid
                    font = child.font(0)
                    font.setBold(chosen)
                    child.setFont(0, font)
                    if multiple_channels:
                        child.setText(1, "Editing" if chosen else "")
                    swatch = self.matrix_list.itemWidget(child, 2)
                    if not isinstance(swatch, QtWidgets.QPushButton) or swatch.property("entry_uid") != member.uid:
                        swatch = QtWidgets.QPushButton()
                        swatch.setProperty("entry_uid", member.uid)
                        swatch.clicked.connect(partial(self._choose_entry_color, member.uid))
                        self.matrix_list.setItemWidget(child, 2, swatch)
                    self._set_color_icon(swatch, QtGui.QColor(member.color))
                    swatch.setToolTip(f"Change color — {self._channel_label(member)}")
                    self.reference.addItem(self._channel_label(member), member.uid)
                    if chosen and not keep_current:
                        if preserve_selection:
                            self.matrix_list.setCurrentItem(child, 0, QtCore.QItemSelectionModel.SelectionFlag.NoUpdate)
                        else:
                            self.matrix_list.setCurrentItem(child)
                if rebuild:
                    item.setExpanded(any(member.uid == self.active_uid for member in members))
            self.reference.setCurrentIndex(self.reference.findData(self.reference_uid))
            if preserve_selection:
                iterator = QtWidgets.QTreeWidgetItemIterator(self.matrix_list)
                while (node := iterator.value()) is not None:
                    node.setSelected((int(node.data(0, QtCore.Qt.ItemDataRole.UserRole)), node.parent() is None) in selected_keys)
                    iterator += 1
        multiple = self.multiple_matrix_mode.isChecked()
        cursor_entries = tuple((item.uid, self._channel_label(item), item.color if multiple else None)
                               for item in self.entries if item.visible and not item.document.is_text)
        self.cursor_panel.set_entries(cursor_entries)
        self.cursor_panel.setVisible(not self.comparison_only and (multiple or bool(cursor_entries)))
        self.alignment_box.setVisible(multiple)
        self.none_visible.setVisible(multiple)
        self.remove_matrix.setEnabled(bool(self.entries))
        self.remove_action.setEnabled(bool(self.entries))
        self.remove_all.setEnabled(bool(self.entries))
        self.fit_views_button.setEnabled(any(item.visible and not item.document.is_text for item in self.entries))
        selected = self._entry()
        self.fourier_action.setEnabled(selected is not None and self._channel_loaded(selected)
                                       and selected.selection.mode not in (ViewMode.POINTS, ViewMode.RAW))
        self.merge_action.setEnabled(selected is not None and not selected.document.is_text and bool(self._merge_sources()))
        self.laplace_action.setEnabled(selected is not None and self._channel_loaded(selected)
            and not selected.document.is_image and (selected.selection.mode in (ViewMode.SIGNAL, ViewMode.XY)
                or (selected.selection.mode == ViewMode.MATRIX and np.iscomplexobj(selected.document.array))))
        self._update_matrix_info()
        self._sync_processing_actions()

        self._sync_raw_view()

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

    def _rename_selected(self) -> None:
        entry = self._entry()
        if entry is None:
            return
        name, accepted = QtWidgets.QInputDialog.getText(self, "Rename matrix", "Session name (source file is unchanged):",
                                                       text=entry.label)
        if accepted and name.strip():
            for member in self._groups()[entry.matrix_uid or entry.uid]:
                member.name = name.strip()
            self._refresh_list()
            self._render_workspace()
            self._sync_export_controls()

    def duplicate_matrices(self, targets: tuple[MatrixEntry, ...]) -> None:
        """Duplicate each targeted matrix once, including hidden channels and their settings."""
        if self.comparison_only or not targets:
            return
        self._store_entry()
        groups = self._groups()
        snapshots: list[tuple[MatrixEntry, ...]] = []
        for group in dict.fromkeys(target.matrix_uid or target.uid for target in targets):
            if group not in groups:
                continue
            members: list[MatrixEntry] = []
            for member in groups[group]:
                snapshot = replace(member, settings=member.settings.copy(), manual_ranges=member.manual_ranges.copy(),
                                   frame=None, visible=False, revision=0, is_workspace_copy=True)
                if member.uid == self._presentation_uid:
                    snapshot.presentation = self._read_presentation()
                    if not self._restore_plot_ranges:
                        self.scaling.capture_manual_ranges(snapshot)
                members.append(snapshot)
            snapshots.append(tuple(members))
        if snapshots:
            self.statusBar().showMessage(f"Duplicating {len(snapshots)} matrices…")
            self._submit(JobKind.DUPLICATE, lambda: tuple(duplicate_matrix(group) for group in snapshots))

    def _duplicates_done(self, copies: tuple[tuple[MatrixEntry, ...], ...]) -> None:
        groups = self._groups()
        # Closing or replacing a source while the worker is copying it cancels its pending copy.
        copies = tuple(members for members in copies if (members[0].matrix_uid or members[0].uid) in groups)
        if not copies:
            return
        names = duplicate_names([members[0].label for members in copies], [members[0].label for members in groups.values()])
        for members, name in zip(copies, names, strict=True):
            group = self._uid + 1
            for member in members:
                self._uid += 1
                member.uid, member.matrix_uid, member.name = self._uid, group, name
            self.entries.extend(members)
        self._refresh_list()
        message = f"Created {names[0]}" if len(names) == 1 else f"Created {len(names)} duplicate matrices"
        self.statusBar().showMessage(f"{message}.")

    def open_comparisons(self, targets: tuple[MatrixEntry, ...]) -> None:
        """Open one viewing window per selected channel, sharing loaded source data."""
        from .comparison_window import ComparisonWindow

        if self.comparison_only:
            return
        self._store_entry()
        for entry in targets:
            if self._entry(entry.uid) is entry:
                child = ComparisonWindow(self, entry)
                self.comparisons.add(child)
                child.show()
                child.display_source(entry)

    def _sync_comparison_rows(self) -> None:
        """Mark each source and channel still shown in at least one independent window."""
        channels: dict[int, set[ChannelChoice]] = {}
        for child in self.comparisons:
            entry = child._entry(child.active_uid)
            if entry is not None:
                channels.setdefault(child.source_group, set()).add(active_channel(entry))
        if self.matrix_list.comparison_channels != channels:
            self.matrix_list.comparison_channels = channels
            self.matrix_list.viewport().update()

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

    def _list_clicked(self, item: QtWidgets.QTreeWidgetItem, column: int) -> None:
        if column == 2 or self.matrix_list.checkbox_click or self.matrix_list.selection_gesture:
            return
        self._list_activated(item, column)

    def _list_activated(self, item: QtWidgets.QTreeWidgetItem, column: int = 0) -> None:
        if column == 2 or self.matrix_list.checkbox_click:
            return
        if item.parent() is None:
            members = self._groups().get(int(item.data(0, QtCore.Qt.ItemDataRole.UserRole)), [])
            if len(members) > 1:
                item.setExpanded(True)
                entry = next((member for member in members if member.uid == self.active_uid), None)
                entry = entry or next((member for member in members if member.visible), members[0])
                if entry.uid != self.active_uid:
                    self._activate(entry)
                self.matrix_list.setCurrentItem(item)
                return
        entry = self._tree_entry(item)
        if entry is None:
            return
        if self.single_matrix_mode.isChecked():
            if entry.uid != self.active_uid or not entry.visible:
                self._show_only(entry)
        elif entry.uid != self.active_uid:
            self._activate(entry)

    def _tree_entry(self, item: QtWidgets.QTreeWidgetItem) -> MatrixEntry | None:
        """Resolve a channel leaf, including a flattened single-channel matrix.

        Root rows store matrix-group IDs, which can differ from the remaining
        channel's ID after changing its interpretation. Group rows return None.
        """
        uid = int(item.data(0, QtCore.Qt.ItemDataRole.UserRole))
        if item.parent() is not None:
            return self._entry(uid)
        members = self._groups().get(uid, [])
        return members[0] if len(members) == 1 else None

    def _show_only(self, entry: MatrixEntry) -> None:
        # Save the currently displayed curve before changing visibility; its
        # controls must not overwrite the newly selected matrix's appearance.
        self._store_entry()
        self._raw_matrix_uid = entry.matrix_uid or entry.uid
        for member in self.entries:
            member.visible = member.uid == entry.uid
        self.reference_uid = entry.uid
        if entry.uid != self.active_uid:
            self._activate(entry)
        else:
            self._refresh_list()
            self._render_workspace(reset=True)

    def _compatible(self, entry: MatrixEntry) -> str | None:
        other = next((item for item in self.entries if item.visible and item.uid != entry.uid), None)
        if entry.document.is_text and (other is None or other.document.is_text):
            # Raw tables are selected individually; no axes are overlaid.
            return None
        if other is not None and family(other.selection.mode) != family(entry.selection.mode):
            return (f"Cannot overlay {entry.label} ({entry.selection.mode.value}) with "
                    f"{other.label} ({other.selection.mode.value}).\nChange the selected matrix's interpretation or hide conflicting entries. "
                    "Indexed 1D and XY signals are compatible.")
        if other is not None and not self._same_domain(entry, other):
            return (f"Cannot overlay {entry.label} with {other.label}: coordinate domains or units differ. "
                    "Hide the conflicting source/frequency matrices first.")
        return None

    @staticmethod
    def _domain(entry: MatrixEntry) -> tuple[tuple[bool, str | None], ...]:
        selection, document = entry.selection, entry.document
        axes = (selection.y_axis, selection.x_axis) if selection.y_axis is not None else (selection.x_axis,)
        grids = (document.axes[axis] if document.axes and axis is not None else None for axis in axes)
        return tuple((grid.frequency, grid.unit) if grid is not None else (False, None) for grid in grids)

    @classmethod
    def _same_domain(cls, first: MatrixEntry, second: MatrixEntry) -> bool:
        a, b = cls._domain(first), cls._domain(second)
        return len(a) == len(b) and all(fa == fb and (ua is None or ub is None or ua == ub)
                                       for (fa, ua), (fb, ub) in zip(a, b, strict=True))

    def _list_checked(self, item: QtWidgets.QTreeWidgetItem, column: int) -> None:
        if column != 0 or not item.flags() & QtCore.Qt.ItemFlag.ItemIsUserCheckable:
            return
        entry = self._tree_entry(item)
        if entry is None:
            return
        checked = item.checkState(0) == QtCore.Qt.CheckState.Checked
        self._set_entry_visible(entry, checked)

    def _set_entry_visible(self, entry: MatrixEntry, checked: bool) -> None:
        """Apply a checkbox/menu visibility change with the same overlay validation."""
        if checked and self.single_matrix_mode.isChecked():
            self._show_only(entry)
            return
        problem = self._compatible(entry) if checked else None
        entry.visible = checked and problem is None
        if problem:
            QtWidgets.QMessageBox.warning(self, "Incompatible overlay", problem)
        if entry.visible and entry.uid != self.active_uid:
            self._activate(entry)
            return
        self._refresh_list()
        self._prepare_missing()
        self._render_workspace(reset=True)

    def _list_color(self, item: QtWidgets.QTreeWidgetItem, column: int) -> None:
        entry = self._tree_entry(item)
        if column == 2 and entry is not None:
            self._choose_entry_color(entry.uid)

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
                                                          or not self._same_domain(entry, visible)):
            QtWidgets.QMessageBox.warning(self, "Incompatible reference", "The alignment reference must have the same interpreted type as the displayed matrices.")
            self._refresh_list()
            return
        self.reference_uid = entry.uid if entry else None
        self._sync_alignment()
        self._prepare_missing()
        self._render_workspace(reset=True)

    def _hide_all(self) -> None:
        for entry in self.entries:
            entry.visible = False
        self._refresh_list()
        self._render_workspace()

    def _remove_selected(self) -> None:
        groups = {int((item.parent() or item).data(0, QtCore.Qt.ItemDataRole.UserRole))
                  for item in self.matrix_list.selectedItems()}
        if not groups and (entry := self._entry()) is not None:
            groups.add(entry.matrix_uid or entry.uid)
        self._close_matrix_groups(groups)

    def _close_matrix_groups(self, groups: set[int]) -> None:
        """Close each selected source once, including its hidden and visible channels."""
        remaining = [entry for entry in self.entries if (entry.matrix_uid or entry.uid) not in groups]
        if len(remaining) == len(self.entries):
            return
        if not remaining:
            self._remove_all()
            return
        active = self._entry()
        index = self.entries.index(active) if active is not None else 0
        next_index = sum((member.matrix_uid or member.uid) not in groups for member in self.entries[:index])
        self.entries[:] = remaining
        self.matrix_list.clearSelection()
        if self.reference_uid is None or self._entry(self.reference_uid) is None:
            self.reference_uid = next((member.uid for member in remaining if member.visible), remaining[0].uid)
        if active in remaining:
            self._refresh_list()
            self._sync_alignment()
            self._prepare_missing()
            self._render_workspace()
            return
        self.active_uid = None
        neighbor = remaining[min(next_index, len(remaining) - 1)]
        replacement = next((member for member in remaining if member.visible), neighbor)
        if self.single_matrix_mode.isChecked():
            replacement.visible = True
        self._activate(replacement)

    def _remove_all(self) -> None:
        self._switch_view = None
        self._last_single_view = None
        self._pending_files.clear()
        self._pending_activation = None
        self._resolved_import_paths.clear()
        self._opening_modes = {}
        self._split_choices = {}
        self._duplicate_choice = None
        self._rebuild.stop()
        self._ply_action = None
        for kind in (JobKind.FRAME, JobKind.LOAD, JobKind.BUNDLE, JobKind.INSPECT, JobKind.FOURIER, JobKind.LAPLACE, JobKind.COMPLEX_MERGE, JobKind.DATA_CONVERSION):
            self._latest[kind] = -1
        self.entries.clear()
        self._preparing.clear()
        self._preparation_jobs.clear()
        self.active_uid = self.reference_uid = self._loading_channel_uid = None
        self._raw_matrix_uid = None
        self.document = self.frame = self.frame_selection = None
        self._export_ready = False
        self.controls.setEnabled(False)
        self.matrix_box.setEnabled(True)
        self.display_channel.clear()
        self.path_label.clear()
        self._refresh_list()
        self._clear_views()
        self.statusBar().showMessage("All matrices closed.")

    def _open_dropped_paths(self, paths: tuple[Path, ...]) -> None:
        self.open_paths(paths, append=bool(self.entries))

    def _choose_overlay(self) -> None:
        """Append the files selected in the multi-file Open dialog."""
        self._choose_files(append=True)

    def _choose_file(self) -> None:
        """Replace the session with files selected in the multi-file Open dialog."""
        self._choose_files(append=False)

    def _choose_files(self, *, append: bool) -> None:
        """Queue selected files, preserving the session if the dialog is canceled."""
        if self.preferences is None:
            return
        start = self.preferences.open_directory()
        title = "Open matrices or images" if append else "Open matrices or images and replace"
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(self, title, start, FILE_FILTER)
        if paths:
            self.preferences.remember_open(Path(paths[0]))
            self.open_paths(tuple(Path(path) for path in paths), append=append)

    def _choose_fourier(self) -> None:
        self._store_entry()
        entry = self._entry()
        if entry is None or not self._channel_loaded(entry) or entry.selection.mode in (ViewMode.POINTS, ViewMode.RAW):
            return
        # Capture settings now; workers only receive these immutable values.
        document, selection, crop, limits, label = entry.document, entry.selection, entry.crop, entry.limits, entry.label
        index = self._export_profile_index() if self._profile_selected else None
        dialog = FourierDialog(document, selection, crop, label,
                               self.profile_direction.currentIndex() == 0, index, self, limits=limits)
        self._fourier_dialog = dialog

        def generate(options: TransformOptions, name: str) -> None:
            dialog.set_busy(True)
            self._submit(JobKind.FOURIER, partial(run_transform, document, selection, crop, limits, options, label, name))

        dialog.generate_requested.connect(generate)
        dialog.exec()
        self._fourier_dialog = None
        dialog.deleteLater()

    def _choose_laplace(self) -> None:
        """Capture a signal/plane and open on-demand Laplace settings."""
        self._store_entry()
        entry = self._entry()
        if entry is None or not self._channel_loaded(entry) or entry.document.is_image:
            return
        if (entry.selection.mode not in (ViewMode.SIGNAL, ViewMode.XY)
                and not (entry.selection.mode == ViewMode.MATRIX and np.iscomplexobj(entry.document.array))):
            return
        document, selection, crop, limits, label = entry.document, entry.selection, entry.crop, entry.limits, entry.label
        display_component = False
        if document.is_complex:
            inverse = selection.mode == ViewMode.MATRIX
            choice = choose_complex_data(self, label, active_channel(entry).label,
                title="Inverse Laplace — complex input" if inverse else "Laplace — complex input",
                action="inverse-transformed" if inverse else "transformed", prefer_complex=inverse,
                details=("Inversion uses one complete frequency row, ignoring crop and value bounds."
                         if inverse else "Transforms one 1D signal into a 2D complex Laplace plane. "
                         "Full complex input retains both parts and ignores value bounds. "
                         "The next dialog selects sampling and the input range."),
                channel_unavailable=("Inverse Laplace requires the complete complex spectrum; "
                                     "a display component cannot restore the original signal." if inverse else None))
            if choice is None:
                return
            display_component = choice == ComplexDataChoice.CHANNEL
        dialog = LaplaceDialog(document, selection, crop, label, self, display_component=display_component)
        self._laplace_dialog = dialog

        def generate(options: LaplaceOptions, name: str) -> None:
            dialog.set_busy(True)
            self._submit(JobKind.LAPLACE, partial(run_laplace, document, selection, crop, limits, options, label, name))

        dialog.generate_requested.connect(generate)
        dialog.exec()
        self._laplace_dialog = None
        dialog.deleteLater()

    def _merge_sources(self) -> tuple[MergeMatrix, ...]:
        """Offer stored channel interpretations, including unchecked source rows."""
        matrices: list[MergeMatrix] = []
        for members in self._groups().values():
            channels: list[MergeInput] = []
            for entry in members:
                channel = active_channel(entry)
                if entry.selection.mode in (ViewMode.POINTS, ViewMode.RAW) or channel.image_key in (
                    ImageMember.RGB_COLOR, ImageMember.RGBA_COLOR, ImageMember.MONO_COLOR,
                ):
                    continue
                channels.append(MergeInput(entry.document, entry.selection, self._channel_label(entry),
                                           channel.image_key, channel.label))
            if channels:
                matrices.append(MergeMatrix(members[0].label, tuple(channels)))
        return tuple(matrices)

    def _image_merge_sources(self) -> tuple[MergeInput, ...]:
        """Offer selected numeric channels in tree order, independent of active row."""
        selected: dict[int, MatrixEntry] = {}
        iterator = QtWidgets.QTreeWidgetItemIterator(self.matrix_list)
        while (item := iterator.value()) is not None:
            parent = item.parent()
            chosen = item.isSelected() or (parent is not None and parent.isSelected())
            if chosen and item.childCount() == 0 and (entry := self._tree_entry(item)) is not None:
                selected[entry.uid] = entry
            iterator += 1
        sources: list[MergeInput] = []
        for entry in selected.values():
            channel = active_channel(entry)
            if entry.selection.mode != ViewMode.MATRIX or entry.document.is_text or channel.image_key in (
                ImageMember.RGB_COLOR, ImageMember.RGBA_COLOR, ImageMember.MONO_COLOR,
            ):
                continue
            sources.append(MergeInput(entry.document, entry.selection, self._channel_label(entry),
                                      channel.image_key, channel.label))
        return tuple(sources)

    def _sync_processing_actions(self) -> None:
        selected = self._entry()
        self.cloud_outlier_action.setEnabled(selected is not None and selected.selection.mode == ViewMode.POINTS
                                             and selected.document.topology is None)
        self.conversion_action.setEnabled(selected is not None and
            (len(self.matrix_list.selectedItems()) > 1 or not selected.document.is_text))
        self.image_merge_action.setEnabled(bool(self._image_merge_sources()) and self.matrix_box.isEnabled())
        self.fourier_button.setEnabled(self.fourier_action.isEnabled() or self.merge_action.isEnabled()
                                       or self.conversion_action.isEnabled() or self.image_merge_action.isEnabled())

    def _update_unit_to_phase_action(self) -> None:
        targets = self.context_menus.selected_targets(self._entry())
        self.unit_to_phase_action.setEnabled(supports_unit_conversion(Conversion.UNIT_TO_PHASE, targets))

    def _choose_image_merge(self) -> None:
        """Compose only explicitly selected tree candidates, never all open files."""
        self._store_entry()
        sources = self._image_merge_sources()
        if not sources:
            QtWidgets.QMessageBox.information(self, "Image merge", "Ctrl/Shift-select numeric 2D matrices or channels in the matrix tree first.")
            return
        dialog = ImageMergeDialog(sources, self)
        self._image_merge_dialog = dialog
        dialog.generated.connect(partial(self._transform_done, kind=JobKind.IMAGE_MERGE))
        dialog.exec()
        self._image_merge_dialog = None
        dialog.deleteLater()

    def _choose_cloud_outliers(self) -> None:
        """Preview filtering on the active cloud and publish an accepted result to its owner."""
        self._store_entry()
        entry = self._entry()
        if entry is None or entry.selection.mode != ViewMode.POINTS or entry.document.topology is not None:
            return
        dialog = CloudOutlierDialog(entry.document, entry.selection, entry.crop, entry.limits, entry.label, self)
        try:
            if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted and dialog.classification is not None:
                result = dialog.classification.result
                if result is not None:
                    self._add_transform_result(result, JobKind.CLOUD_OUTLIERS, "Point cloud outlier removal")
        finally:
            dialog.deleteLater()

    def _choose_complex_merge(self) -> None:
        self._store_entry()
        matrices = self._merge_sources()
        if not matrices:
            return
        entry = self._entry()
        initial = next((index for index, item in enumerate(matrices) if entry is not None and item.label == entry.label), 0)
        dialog = ComplexMergeDialog(matrices, initial, self)
        self._merge_dialog = dialog

        def generate(first: MergeInput, second: MergeInput, mode: MergeMode, unit: PhaseUnit, name: str) -> None:
            dialog.set_busy(True)
            self._submit(JobKind.COMPLEX_MERGE, partial(run_merge, first, second, mode, unit, name))

        dialog.generate_requested.connect(generate)
        dialog.exec()
        self._merge_dialog = None
        dialog.deleteLater()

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
            elif self._presentation_uid == entry.uid:
                row, index = live_row, self._export_profile_index() if self._profile_selected else None
            else:
                state = entry.presentation or self._default_presentation
                row, index = state.slice_direction == 0, state.slice_index if state.slice_selected else None
            sources.append(ConversionSource(entry.matrix_uid or entry.uid, entry.label, active_channel(entry).label,
                                            entry.document, entry.selection, entry.crop, entry.limits, entry.image_key, row, index))
        return tuple(sources)

    def _choose_data_conversion(self, *, operation: Conversion | None = None,
                                targets: tuple[MatrixEntry, ...] = ()) -> None:
        """Validate highlighted rows, then collect settings for the captured inputs."""
        self._store_entry()
        targets = targets or self.context_menus.selected_targets(self._entry())
        if not targets:
            return
        sources = self._conversion_sources(targets)
        if (operation is None and any(s.selection.component == Component.MAGNITUDE_DB for s in sources)
                and supports_unit_conversion(Conversion.UNIT_TO_PHASE, targets)):
            operation = Conversion.UNIT_TO_PHASE
        try:
            validate_sources(sources, operation)
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "Incompatible conversion selection", str(exc))
            return
        first = sources[0]
        document, selection = first.document, first.selection
        full_complex = False
        if operation == Conversion.UNIT_TO_PHASE:
            full_complex = True
        elif len(sources) == 1 and document.is_complex and (operation is None or operation in COMPLEX_CONVERSIONS):
            choice = choose_complex_data(self, first.matrix, first.channel,
                title=f"{operation.value if operation else 'Data conversion'} — complex input",
                action="converted", prefer_complex=False,
                details=("Current channel updates the selected component in a new complex matrix. "
                         "Full complex input uses both components: magnitude and amplitude dB produce real results, "
                         "while scale/offset produces complex results. Value bounds apply only to channel conversions."))
            if choice is None:
                return
            full_complex = choice == ComplexDataChoice.COMPLEX
        label = first.matrix if document.is_complex else first.label
        dialog = DataConversionDialog(document, selection, label,
                                      first.row, first.index, self, full_complex=full_complex,
                                      initial_operation=operation, sources=sources)
        self._conversion_dialog = dialog

        def generate(options: ConversionOptions, name: str) -> None:
            dialog.set_busy(True)
            self._submit(JobKind.DATA_CONVERSION, partial(run_conversions, sources, options, name))

        dialog.generate_requested.connect(generate)
        dialog.exec()
        self._conversion_dialog = None
        dialog.deleteLater()

    def _operation_dialog(self, kind: JobKind) -> FourierDialog | LaplaceDialog | ComplexMergeDialog | ImageMergeDialog | DataConversionDialog | None:
        if kind == JobKind.IMAGE_MERGE:
            return self._image_merge_dialog
        if kind == JobKind.DATA_CONVERSION:
            return self._conversion_dialog
        if kind == JobKind.COMPLEX_MERGE:
            return self._merge_dialog
        return self._laplace_dialog if kind == JobKind.LAPLACE else self._fourier_dialog

    def _transform_done(self, result: TransformResult, kind: JobKind = JobKind.FOURIER) -> None:
        """Add a completed result and ask whether to display it exclusively."""
        dialog = self._operation_dialog(kind)
        operation = ("Data conversion" if kind == JobKind.DATA_CONVERSION else
                     "Image merge" if kind == JobKind.IMAGE_MERGE else
                     "Complex matrix merge" if kind == JobKind.COMPLEX_MERGE else
                     "Laplace transform" if kind == JobKind.LAPLACE else "Fourier transform")
        if dialog is not None:
            dialog.set_busy(False)
            dialog.accept()
        self._add_transform_result(result, kind, operation)

    def _add_transform_result(self, result: TransformResult, kind: JobKind, operation: str) -> None:
        """Register a derived matrix in the owning workspace."""
        self._store_entry()
        entry = self._transform_entry(result, kind)
        self.entries.append(entry)
        answer = QtWidgets.QMessageBox.question(
            self, f"{operation} complete",
            f"Created: {entry.label}\n\nDisplay only this new matrix?\n"
            "Yes: uncheck all other matrices and select this result.\n"
            "No: keep the current display and add the result unchecked.",
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
            QtWidgets.QMessageBox.StandardButton.Yes,
        )
        if answer != QtWidgets.QMessageBox.StandardButton.Yes:
            self._refresh_list()
            self.statusBar().showMessage(f"{operation} complete: {entry.label} added unchecked. Current display retained.")
            return
        for previous in self.entries:
            previous.visible = False
        entry.visible = True
        self.reference_uid = entry.uid
        self._activate(entry)

    def _transform_entry(self, result: TransformResult, kind: JobKind) -> MatrixEntry:
        self._uid += 1
        document = result.document
        mode = ViewMode.SIGNAL if document.array.ndim == 1 else ViewMode.MATRIX
        forward = ((document.transform is not None and document.transform.direction == TransformDirection.FORWARD)
                   or (document.laplace is not None and document.laplace.direction == LaplaceDirection.FORWARD))
        selection = result.selection or replace(default_selection(document, mode),
                            component=Component.MAGNITUDE if forward or kind == JobKind.COMPLEX_MERGE else Component.REAL)
        return MatrixEntry(self._uid, document, selection, COLORS[(self._uid - 1) % len(COLORS)],
                           limits=Limits(mode=FilterMode(str(self._defaults["filter_mode"]))),
                           settings=self._defaults.copy(), name=result.name, visible=False)

    def _conversion_done(self, results: tuple[TransformResult, ...]) -> None:
        if len(results) == 1:
            self._transform_done(results[0], JobKind.DATA_CONVERSION)
            return
        self._store_entry()
        entries = [self._transform_entry(result, JobKind.DATA_CONVERSION) for result in results]
        self.entries.extend(entries)
        if self._conversion_dialog is not None:
            self._conversion_dialog.set_busy(False)
            self._conversion_dialog.accept()
        self._refresh_list(keep_current=True)
        self.statusBar().showMessage(f"Batch conversion complete. Added {len(entries)} matrices.")

    def open_paths(self, paths: Sequence[Path], key: str | None = None, *, append: bool = False) -> None:
        """Load dialog-selected, dropped or CLI files sequentially into a workspace.

        Args:
            paths: Files in argument order; an empty sequence starts no load.
            key: Initial archive member or image channel applied to each file.
            append: Keep existing matrices before loading the first file.

        Side effects:
            Starts asynchronous loading and queues the remaining files. Initial
            mode/channel-axis overrides apply to each file's first matrix.
            Failed or canceled imports continue to the next queued file.
            Activates the last successful file only after the queue drains.
            A subsequent explicit open_path call discards the remaining queue.
        """
        if self.comparison_only:
            return
        self._pending_files.clear()
        self._pending_activation = None
        self._resolved_import_paths.clear()
        self._duplicate_choice = None
        self._ply_action = None
        if not paths:
            return
        self._opening_modes = {}
        self._split_choices = {}
        mode, channel_axis = self._initial_mode, self._initial_channel_axis
        self._pending_files.extend((path, key, mode, channel_axis) for path in paths[1:])
        self._start_open_path(paths[0], key, append=append)

    def _duplicate_entries(self, document: Document) -> list[MatrixEntry]:
        """Find source groups by resolved path and member, independent of aliases."""
        # Resolve each distinct path once per import, not once per comparison.
        paths = self._resolved_import_paths
        groups = self._groups()
        for source in (document.path, *(members[0].document.path for members in groups.values())):
            if source not in paths:
                paths[source] = source.resolve()
        path = paths[document.path]
        key = None if document.is_image else document.key
        return [members[0] for members in groups.values()
                if not members[0].is_workspace_copy and paths[members[0].document.path] == path
                and members[0].document.transform is None and members[0].document.laplace is None
                and not members[0].document.complex_provenance and not members[0].document.conversion_provenance
                and not members[0].document.import_provenance.startswith("Slice snapshot:")
                and (None if members[0].document.is_image else members[0].document.key) == key]

    def _choose_duplicate(
        self, document: Document, matches: list[MatrixEntry],
    ) -> tuple[DuplicateChoice, MatrixEntry | None, bool]:
        """Return the action, replacement target and whether to reuse the action."""
        dialog = QtWidgets.QMessageBox(self)
        dialog.setOption(QtWidgets.QMessageBox.Option.DontUseNativeDialog)
        dialog.setIcon(QtWidgets.QMessageBox.Icon.Warning)
        dialog.setWindowTitle("Matrix already open")
        dialog.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        name = document.path.name if document.is_image or document.key is None else f"{document.path.name} :: {document.key}"
        dialog.setText(f"{name} is already open.")
        dialog.setInformativeText(f"{document.path}\n\nOpen another instance, replace an existing matrix, or skip this matrix. Source files are unchanged.")
        apply_all = QtWidgets.QCheckBox("Apply to remaining duplicates in this import", dialog)
        apply_all.setToolTip("When several open instances match, Replace will still ask which one to replace.")
        dialog.setCheckBox(apply_all)
        target = NoWheelComboBox()
        for entry in matches:
            target.addItem(entry.label)
        if len(matches) > 1:
            layout = dialog.layout()
            if isinstance(layout, QtWidgets.QGridLayout):
                row = layout.rowCount()
                layout.addWidget(QtWidgets.QLabel("Matrix to replace:"), row, 0, 1, 2)
                layout.addWidget(target, row + 1, 0, 1, layout.columnCount())
        new_button = dialog.addButton("Open as new matrix", QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        replace_button = dialog.addButton("Replace", QtWidgets.QMessageBox.ButtonRole.DestructiveRole)
        skip_button = dialog.addButton("Do not open", QtWidgets.QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(skip_button)
        # Closing or pressing Escape skips only this matrix, even with Apply checked.
        dismiss = dialog.addButton(QtWidgets.QMessageBox.StandardButton.Cancel)
        dismiss.hide()
        dialog.setEscapeButton(dismiss)
        dialog.exec()
        chosen = dialog.clickedButton()
        replacement = None
        if chosen is replace_button:
            choice = DuplicateChoice.REPLACE
            replacement = matches[target.currentIndex()]
        elif chosen is new_button:
            choice = DuplicateChoice.NEW
        else:
            choice = DuplicateChoice.SKIP
        remember = apply_all.isChecked() and chosen in (new_button, replace_button, skip_button)
        target.deleteLater()
        dialog.deleteLater()
        return choice, replacement, remember

    def _open_next_path(self) -> None:
        """Continue loading, or activate the last successful import at batch end."""
        if self._closing:
            return
        if not self._pending_files:
            self._duplicate_choice = None
            self._ply_action = None
            if self._pending_activation is not None:
                uid = self._pending_activation
                self._pending_activation = None
                entry = self._entry(uid)
                if entry is not None:
                    self.matrix_box.setEnabled(True)
                    self._activate(entry)
            self._resolved_import_paths.clear()
            if self._name_fit_pending:
                self._name_fit_pending = False
                self.matrix_list.resizeColumnToContents(0)
                self.matrix_list.setColumnWidth(0, max(self.matrix_list.columnWidth(column)
                                                       for column in range(self.matrix_list.columnCount())))
                self.matrix_list.horizontalScrollBar().setValue(0)
            return
        path, key, mode, channel_axis = self._pending_files.popleft()
        self._initial_mode, self._initial_channel_axis = mode, channel_axis
        self._start_open_path(path, key, append=True)

    def open_path(self, path: Path, key: str | None = None, *, append: bool = False) -> None:
        """Load one file asynchronously, replacing or appending session entries.

        Args:
            path: Supported numeric/image file.
            key: Optional archive member to select first.
            append: True retains loaded matrices. Single mode displays only the
                new file's first member; multiple mode adds compatible overlays.

        Side effects:
            Discards queued imports and batch choices, then starts this file's load.
        """
        self.open_paths((path,), key, append=append)

    def _start_open_path(self, path: Path, key: str | None, *, append: bool) -> None:
        """Start one asynchronous import without changing the pending file queue.

        Args:
            path: Supported numeric/image file.
            key: Initial archive member or image channel, or None for the default.
            append: Retain existing workspace entries when True.

        Side effects:
            Disables controls and submits background inspection or loading.
        """
        self._store_entry()
        self._append_pending = append and bool(self.entries)
        self._rebuild.stop()
        self._latest[JobKind.FRAME] = -1
        self._latest[JobKind.LOAD] = -1
        self.controls.setEnabled(False)
        self.matrix_box.setEnabled(False)
        self.display_channel.setEnabled(False)
        self.statusBar().showMessage(f"Loading {path.name}…")
        self._latest[JobKind.BUNDLE] = -1
        self._latest[JobKind.INSPECT] = -1
        if path.suffix.lower() in INSPECT_EXTENSIONS:
            self._submit(JobKind.INSPECT, partial(inspect_source, path, key))
        else:
            self._submit(JobKind.BUNDLE, partial(load_file, path, key))

    def _choose_import(self, catalog: ImportCatalog, number: int) -> None:
        """Select archive members/ranges before allocating their numeric arrays."""
        geometry = catalog.ply_geometry
        if geometry is not None and geometry.needs_choice:
            action = self._ply_action
            if action is None:
                action, remember = choose_ply_geometry(self, catalog.path.name, geometry)
                if self._closing or self._latest.get(JobKind.INSPECT) != number:
                    return
                if remember:
                    self._ply_action = action
            choices = () if action == PlyAction.SKIP else (ImportChoice(None, ply_vertices_only=action == PlyAction.POINTS),)
        elif catalog.tabular or len(catalog.members) > 1 or catalog.path.suffix.lower() == ".npz":
            dialog = ImportDialog(catalog, self)
            self._import_dialog = dialog
            try:
                accepted = dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted
                choices = dialog.choices() if accepted else ()
            finally:
                self._import_dialog = None
                dialog.deleteLater()
        else:
            choices = tuple(ImportChoice(member.key) for member in catalog.members if not member.error)
        if self._closing or self._latest.get(JobKind.INSPECT) != number:
            return
        resolved: list[ImportChoice] = []
        split_choices = self._split_choices
        for choice in choices:
            member = next(member for member in catalog.members if member.key == choice.key)
            if len(member.shape) != 3:
                resolved.append(choice)
                continue
            matching = next(((axis, should_open) for (axis, size), should_open in reversed(split_choices.items())
                             if member.shape[axis] == size), None)
            if matching is not None:
                axis, should_open = matching
                if should_open:
                    resolved.append(replace(choice, split_axis=axis))
                continue
            split_dialog = SplitArrayDialog(catalog.path.name, member, self)
            self._import_dialog = split_dialog
            try:
                accepted = split_dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted
                if self._closing or self._latest.get(JobKind.INSPECT) != number:
                    return
                axis = split_dialog.axis()
                if accepted:
                    resolved.append(replace(choice, split_axis=axis))
                if split_dialog.apply_matching.isChecked() and (accepted or split_dialog.skipped_explicitly):
                    split_choices[(axis, member.shape[axis])] = accepted
            finally:
                self._import_dialog = None
                split_dialog.deleteLater()
            if self._closing or self._latest.get(JobKind.INSPECT) != number:
                return
        choices = tuple(resolved)
        if not choices:
            self._cancel_opening()
            return
        self.statusBar().showMessage(f"Loading {len(choices)} selected matrices from {catalog.path.name}…")
        self._submit(JobKind.BUNDLE, partial(load_file, catalog.path, choices=choices))

    def _cancel_opening(self) -> None:
        """Restore the unchanged workspace after cancelling an import dialog."""
        if self._pending_files or self._pending_activation is not None:
            self._open_next_path()
            return
        self.matrix_box.setEnabled(True)
        self.controls.setEnabled(self.document is not None and not self.document.is_text)
        self._sync_source_selectors(self.frame_selection.component if self.frame_selection else Component.REAL)
        self._refresh_list()
        self._render_workspace()
        entry = self._entry()
        if entry is not None and entry.frame is None:
            self._request_frame()
        self.statusBar().showMessage("Opening canceled; the current workspace was kept.")
        self._open_next_path()

    def _opening_selection(self, document: Document, mode: ViewMode | None = None,
                           channel_axis: int | None = None) -> Selection | None:
        """Resolve an incoming source's interpretation before changing the session.

        Args:
            document: Newly loaded file or archive member.
            mode: Explicit initial CLI mode; skips the ambiguity prompt.
            channel_axis: Optional initial CLI channel-axis assignment.

        Returns:
            Chosen axis selection, or None when the user cancels opening.
            Numeric 2-by-N/N-by-2 with N > 2 offer XY; 3-by-N/N-by-3
            with N > 3 offer XYZ. Images and other shapes retain their usual
            defaults. Complex arrays cannot supply XY/XYZ coordinates.
        """
        if document.is_text:
            return default_selection(document)
        if document.split_axis is not None:
            return default_selection(document, ViewMode.MATRIX)
        try:
            selection = default_selection(document, mode, channel_axis)
        except ValueError:
            selection = default_selection(document)
        shape = document.array.shape
        if mode is not None or document.is_image or document.is_xyz_source or len(shape) != 2:
            return selection
        count = 2 if 2 in shape and max(shape) > 2 else 3 if 3 in shape and max(shape) > 3 else 0
        if not count:
            return selection
        source = f"{document.path.name} :: {document.key}" if document.key is not None else document.path.name
        coordinates = "columns" if shape[1] == count else "rows"
        coordinate_mode = ViewMode.XY if count == 2 else ViewMode.POINTS
        match_key = (1 if coordinates == "columns" else 0, count, document.is_complex)
        opening_modes = self._opening_modes
        if match_key in opening_modes:
            return default_selection(document, opening_modes[match_key])
        dialog = QtWidgets.QMessageBox(self)
        dialog.setWindowTitle("Choose matrix interpretation")
        dialog.setIcon(QtWidgets.QMessageBox.Icon.Question)
        dialog.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        dialog.setText(f"{source}\nShape: {shape[0]} × {shape[1]}\nHow should this matrix be opened?")
        explanation = (f"1D XY: use the two {coordinates} as X and Y (first = X, second = Y). You can swap X/Y later."
                       if count == 2 else
                       f"Point cloud: use the three {coordinates} as X, Y and Z (in that order). You can change the coordinate assignments later.")
        explanation = f"{explanation}\n2D matrix: keep rows and columns as a matrix for image, surface and slice views."
        coordinate_button = dialog.addButton("1D XY" if count == 2 else "Point cloud (XYZ)",
                                             QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        matrix = dialog.addButton("2D matrix", QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        cancel = dialog.addButton(QtWidgets.QMessageBox.StandardButton.Cancel)
        if document.is_complex:
            coordinate_button.setEnabled(False)
            explanation = f"{explanation}\n\n{'XY' if count == 2 else 'XYZ'} coordinates require real values; this complex matrix can be opened in 2D mode."
        dialog.setInformativeText(explanation)
        apply_matching = QtWidgets.QCheckBox("Apply to matching arrays in this import", dialog)
        apply_matching.setToolTip(
            f"Apply to later {'complex' if document.is_complex else 'real'} matrices with {count} {coordinates} "
            f"and more than {count} elements on the other axis. "
            "Row and column layouts are remembered separately. A new import resets this choice.")
        dialog.setCheckBox(apply_matching)
        dialog.setDefaultButton(matrix)
        dialog.setEscapeButton(cancel)
        dialog.exec()
        chosen = dialog.clickedButton()
        remember = apply_matching.isChecked()
        dialog.deleteLater()
        if chosen is not coordinate_button and chosen is not matrix:
            return None
        chosen_mode = coordinate_mode if chosen is coordinate_button else ViewMode.MATRIX
        if remember:
            opening_modes[match_key] = chosen_mode
        return default_selection(document, chosen_mode)

    def _job_done(self, number: int, kind_text: str, result: object) -> None:
        kind = JobKind(kind_text)
        if kind == JobKind.DUPLICATE:
            self._jobs.pop(number, None)
            if not self._closing:
                self._duplicates_done(cast(tuple[tuple[MatrixEntry, ...], ...], result))
            return
        if kind == JobKind.INSPECT:
            self._jobs.pop(number, None)
            if not self._closing and self._latest.get(kind) == number:
                self._choose_import(cast(ImportCatalog, result), number)
            return
        if kind in (JobKind.FOURIER, JobKind.LAPLACE, JobKind.COMPLEX_MERGE, JobKind.DATA_CONVERSION):
            self._jobs.pop(number, None)
            if not self._closing and self._latest.get(kind) == number:
                if kind == JobKind.DATA_CONVERSION:
                    self._conversion_done(cast(tuple[TransformResult, ...], result))
                else:
                    self._transform_done(cast(TransformResult, result), kind)
            return
        if kind not in (JobKind.BUNDLE, JobKind.OVERLAY_FRAMES):
            super()._job_done(number, kind_text, result)
            return
        self._jobs.pop(number, None)
        if self._closing or (kind == JobKind.BUNDLE and self._latest.get(kind) != number):
            return
        if kind == JobKind.OVERLAY_FRAMES:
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
            return
        loaded = cast(LoadedFile, result)
        selections: list[tuple[Document, Selection, MatrixEntry | None]] = []
        keep_existing = self._append_pending
        for document in loaded.documents:
            replacement: MatrixEntry | None = None
            matches = self._duplicate_entries(document)
            if matches:
                choice = self._duplicate_choice
                if choice is None or (choice is DuplicateChoice.REPLACE and len(matches) > 1):
                    choice, replacement, remember = self._choose_duplicate(document, matches)
                    if self._closing or self._latest.get(kind) != number:
                        return
                    if remember:
                        self._duplicate_choice = choice
                elif choice is DuplicateChoice.REPLACE:
                    replacement = matches[0]
                # Preserve unrelated matrices even when invoked through Open and replace.
                keep_existing = True
                if choice == DuplicateChoice.SKIP:
                    continue
            selection = self._opening_selection(document, self._initial_mode if not selections else None,
                                                 self._initial_channel_axis if not selections else None)
            # A modal dialog runs Qt events; discard choices for superseded loads.
            if self._closing or self._latest.get(kind) != number:
                return
            if selection is None:
                self._cancel_opening()
                return
            selections.append((document, selection, replacement))
        if not selections:
            self._cancel_opening()
            if loaded.errors:
                QtWidgets.QMessageBox.warning(self, "Some matrices were not displayed", "\n\n".join(loaded.errors))
            return
        self._append_pending = keep_existing
        self.matrix_box.setEnabled(True)
        if not self._append_pending:
            self.entries.clear()
            self.active_uid = self.reference_uid = None
        multiple = self.multiple_matrix_mode.isChecked()
        if not multiple:
            for previous in self.entries:
                previous.visible = False
        added: list[MatrixEntry] = []
        problems = list(loaded.errors)
        for document, selection, replacement in selections:
            insertion = len(self.entries)
            removed: set[int] = set()
            if replacement is not None:
                group = replacement.matrix_uid or replacement.uid
                removed = {member.uid for member in self.entries if (member.matrix_uid or member.uid) == group}
                insertion = next((index for index, member in enumerate(self.entries) if member.uid in removed), insertion)
                self.entries[:] = [member for member in self.entries if member.uid not in removed]
                if self.active_uid in removed:
                    self.active_uid = None
            self._uid += 1
            entry = MatrixEntry(self._uid, document, selection, self._default_color(self._uid, document.key if document.is_image else None),
                                visible=multiple or not added,
                                limits=Limits(mode=FilterMode(str(self._defaults["filter_mode"]))), settings=self._defaults.copy())
            duplicates = [item.instance for item in self.entries
                          if not item.is_workspace_copy and item.document.path.name == document.path.name
                          and (item.document.key if not item.document.is_image else None) == (document.key if not document.is_image else None)]
            entry.instance = max(duplicates, default=0) + 1
            if replacement is not None:
                entry.name, entry.instance, entry.color = replacement.name, replacement.instance, replacement.color
                if self.reference_uid in removed:
                    self.reference_uid = entry.uid
            problem = self._compatible(entry) if multiple else None
            if problem:
                entry.visible = False
                problems.append(problem)
            self.entries.insert(insertion, entry)
            self._expand_channels(entry)
            added.append(entry)
        self.reference_uid = (self.reference_uid or self.entries[0].uid) if multiple else added[0].uid
        self._initial_mode = None
        self._initial_channel_axis = None
        self._name_fit_pending = True
        # Do not activate every intermediate file: each activation otherwise
        # rebuilds the entire tree and starts a frame immediately invalidated
        # by the next file. Keep the last successful import even if later files
        # fail or are skipped; _open_next_path activates it when the queue drains.
        self._pending_activation = added[0].uid
        if problems:
            QtWidgets.QMessageBox.warning(self, "Some matrices were not displayed", "\n\n".join(problems))
        self._open_next_path()

    def _job_failed(self, number: int, kind_text: str, message: str) -> None:
        kind = JobKind(kind_text)
        if kind == JobKind.DUPLICATE:
            self._jobs.pop(number, None)
            if not self._closing:
                self.statusBar().showMessage("Matrix duplication failed.")
                QtWidgets.QMessageBox.warning(self, "Cannot duplicate matrices", message)
            return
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
        if kind in (JobKind.FOURIER, JobKind.LAPLACE, JobKind.COMPLEX_MERGE, JobKind.DATA_CONVERSION):
            self._jobs.pop(number, None)
            if not self._closing and self._latest.get(kind) == number:
                dialog = self._operation_dialog(kind)
                if dialog is not None:
                    dialog.set_busy(False)
                QtWidgets.QMessageBox.warning(dialog or self, "Cannot merge components" if kind == JobKind.COMPLEX_MERGE else "Cannot transform matrix", message)
            return
        if kind not in (JobKind.BUNDLE, JobKind.OVERLAY_FRAMES, JobKind.INSPECT):
            super()._job_failed(number, kind_text, message)
            return
        self._jobs.pop(number, None)
        if self._closing or (kind in (JobKind.BUNDLE, JobKind.INSPECT) and self._latest.get(kind) != number):
            return
        if kind == JobKind.OVERLAY_FRAMES:
            self._finish_preparation(number)
        self.matrix_box.setEnabled(True)
        self.controls.setEnabled(self.document is not None)
        self._sync_source_selectors(self.frame_selection.component if self.frame_selection else Component.REAL)
        QtWidgets.QMessageBox.warning(self, "Cannot open file" if kind in (JobKind.BUNDLE, JobKind.INSPECT) else "Cannot prepare overlays", message)
        self.statusBar().showMessage(f"Error: {message}")
        if kind in (JobKind.BUNDLE, JobKind.INSPECT):
            self._open_next_path()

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

    def _raw_source_name(self) -> str:
        entry = self._entry()
        return self._channel_label(entry) if entry is not None else ""

    def _raw_matrix_changed(self, index: int) -> None:
        """Browse a source group without changing editing or plot state."""
        groups = list(self._groups())
        if 0 <= index < len(groups):
            self._raw_matrix_uid = groups[index]
            self._sync_raw_view()

    def _raw_style_changed(self) -> None:
        """Store raw display preferences against the row shown by the raw selector."""
        if self._raw_display_uid is not None and (entry := self._entry(self._raw_display_uid)) is not None:
            entry.raw_column_width = self.raw_view.column_width.value()
            entry.raw_hexadecimal = self.raw_view.hex_checkbox.isChecked()

    def _sync_raw_view(self) -> None:
        """Keep raw source names and data synchronized with workspace groups."""
        if self._view_override is not None:
            return
        groups = self._groups()
        group_ids = list(groups)
        active = self._entry()
        if self._raw_matrix_uid not in groups:
            self._raw_matrix_uid = (active.matrix_uid or active.uid) if active is not None else next(iter(groups), None)
        index = group_ids.index(self._raw_matrix_uid) if self._raw_matrix_uid is not None else -1
        self.raw_view.set_matrices(tuple(members[0].label for members in groups.values()), index)
        members = groups.get(self._raw_matrix_uid, []) if self._raw_matrix_uid is not None else []
        entry = next((member for member in members if member.uid == self.active_uid), None)
        if entry is None:
            entry = next((member for member in members if member.visible), members[0] if members else None)
        if entry is None or not entry.visible or entry.frame is None:
            self._raw_display_uid = None
            message = (f"Hidden: {self._channel_label(entry)}. Check this channel to view its raw data."
                       if entry is not None and not entry.visible else
                       f"Loading raw data: {self._channel_label(entry)}…" if entry is not None else "No data loaded")
            self.raw_view.clear(message)
            return
        if self.raw_view.frame is not entry.frame:
            self._raw_display_uid = None
            labels = entry.document.csv_headers if entry.selection.x_axis == 1 else ()
            self.raw_view.set_frame(entry.frame, labels, image_source=entry.document.image_source,
                                    source_name=self._channel_label(entry))
            self.raw_view.column_width.setValue(entry.raw_column_width or DEFAULT_COLUMN_WIDTH)
            self.raw_view.hex_checkbox.setChecked(entry.raw_hexadecimal and self.raw_view.model.hex_available)
            self._raw_display_uid = entry.uid
        else:
            self.raw_view.set_source_name(self._channel_label(entry))

    def _clear_views(self) -> None:
        self.cursor_panel.clear_samples()
        if self._switch_view is None:
            self._last_single_view = None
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
                                  or not self._same_domain(reference, visible[0])):
            reference = visible[0]
            self.reference_uid = reference.uid
            self._refresh_list()
            self._sync_alignment()
        if reference.frame is None:
            return ()
        rx, ry = coordinate_bounds(reference.frame)
        auto_height = overlay_auto_height(visible, reference)
        reference_height = auto_height if reference.settings.get("auto_height", True) else float(reference.settings.get("height_scale", 1))
        align_heights = family(reference.selection.mode) != ViewMode.SIGNAL and any(
            entry.uid != reference.uid and entry.align_z != Alignment.ORIGINAL for entry in visible)
        rz = height_bounds(reference.frame, reference_height) if align_heights else (0.0, 0.0)
        layers: list[RenderLayer] = []
        for entry in visible:
            entry = replace(entry, settings=self._effective_settings(entry))
            frame = entry.frame
            assert frame is not None
            x, y = coordinate_bounds(frame)
            own_reference = entry.uid == reference.uid
            height = auto_height if entry.settings.get("auto_height", True) else float(entry.settings.get("height_scale", 1))
            z = (align_axis(height_bounds(frame, height), rz, entry.align_z)
                 if align_heights and not own_reference and entry.align_z != Alignment.ORIGINAL else AxisMap())
            jump = JumpMode(int(entry.settings.get("jump_mode", JumpMode.GAPS_ONLY)))
            threshold = (None if jump == JumpMode.GAPS_ONLY else float(np.pi) if jump == JumpMode.RADIANS
                         else 180.0 if jump == JumpMode.DEGREES else float(entry.settings.get("jump_threshold", 1)))
            layers.append(RenderLayer(entry.uid, self._channel_label(entry), frame, entry.color, entry.opacity,
                align_axis(x, rx, Alignment.ORIGINAL if own_reference else entry.align_x),
                align_axis(y, ry, Alignment.ORIGINAL if own_reference else entry.align_y),
                height,
                float(entry.settings.get("point_size", 2)), str(entry.settings.get("clip_color", "#ff0000")), threshold,
                (id(entry.document.array), entry.selection, frame.x_start, frame.y_start, frame.scalar.shape, frame.value_limits), z,
                MarkerStyle(bool(entry.settings.get("show_nonfinite", False)),
                            bool(entry.settings.get("highlight_clipped", True)),
                            str(entry.settings.get("nonfinite_positive_color", "#0000ff")),
                            str(entry.settings.get("nonfinite_negative_color", "#00ff00")),
                            str(entry.settings.get("nonfinite_nan_color", "#ff00ff")),
                            float(entry.settings.get("nonfinite_size", DEFAULT_MARKER_SIZE))),
                image_style=ImageStyle(str(entry.settings.get("image_style", ImageStyle.IMAGE))),
                image_point_size=float(entry.settings.get("image_point_size", DEFAULT_POINT_SIZE)),
                surface_style=SurfaceStyle(str(entry.settings.get("surface_style", SurfaceStyle.SURFACE))),
                profile_point_size=float(entry.settings.get("profile_point_size", DEFAULT_POINT_SIZE)),
                profile_line_width=float(entry.settings.get("profile_line_width", DEFAULT_LINE_WIDTH)),
                profile_curve_style=CurveStyle(int(entry.settings.get("curve_style", CurveStyle.LINE))),
                profile_line_style=LineStyle(int(entry.settings.get("profile_line_style", LineStyle.SOLID))),
                profile_dash_scale=float(entry.settings.get("profile_dash_scale", DEFAULT_DASH_SCALE)),
                profile_point_shape=PointShape(str(entry.settings.get("profile_point_shape", PointShape.CIRCLE)))))
        return tuple(layers)

    def _render_workspace(self, reset: bool = False) -> None:
        if not self._workspace_ready or self._restoring or self._painting_active or self._rendering:
            return
        self._rendering = True
        try:
            overlay = self._overlay()
            shown = next((member for member in self.entries if member.visible), None)
            self._switch_presentation(None if overlay else shown, overlay)
            matrix = self._single_surface_entry()
            glossy = matrix.glossy_surface if matrix is not None else self._geometry_glossy
            if self.surface_view.glossy_requested != glossy:
                self.surface_view.set_glossy(glossy)
                self._surface_dirty = True
            self._profile_uses_overlay = overlay
            self.profile_view.setVisible(not overlay)
            self.overlay_profile.setVisible(overlay)
            if shown is None:
                self._switch_view = None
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
                        retained = self._switch_view[1] if self._switch_view is not None and self._switch_view[0] == entry.uid else None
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
                        self._last_single_view = (entry.uid, *self._view_shape(entry))
                        if retained is not None:
                            self._restore_switch_view(retained, keep_camera)
                            self._switch_view = None
                        if self._restore_plot_ranges:
                            self.scaling.restore_manual_ranges(entry)
                            self._restore_plot_ranges = False
                    if entry.selection.mode in (ViewMode.SIGNAL, ViewMode.XY):
                        self.profile_view.title.setText(self._channel_label(entry))
                        self.profile_view.title.setToolTip(self._channel_label(entry))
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

    def _can_add_slices(self) -> bool:
        """Allow snapshots only while a prepared matrix slice is displayed."""
        return (not self.comparison_only and self._layout_mode == ViewMode.MATRIX and self._profile_selected
                and self.matrix_box.isEnabled() and self._export_ready
                and not self._preparing and not self._rebuild.isActive()
                and any(entry.visible and entry.frame is not None for entry in self.entries))

    def _add_slice_matrices(self) -> None:
        """Add owned scalar/complex slice copies without changing the view.

        Each curve becomes one unchecked 1D matrix. Applied crop, bounds,
        coordinates, alpha weighting and colors are retained independently;
        source removal or later slice movement cannot alter the copies.
        Complex sources ask for displayed channels or raw complex data once per
        matrix. Identical raw complex slices are copied only once, without value
        bounds. Cancelling any question aborts the batch before insertion.
        No file is written and no derivative calculation is requested.
        """
        if not self._can_add_slices():
            return
        self._store_entry()
        row = self.profile_direction.currentIndex() == 0
        profile = self.overlay_profile if self._profile_uses_overlay else self.profile_view
        staged: list[tuple[Document, str, dict[str, Setting], str, Limits]] = []
        names = {entry.label for entry in self.entries}
        choices: dict[int, ComplexExportChoice] = {}
        complex_slices: set[tuple[int, int, int, int, AxisMap]] = set()

        def capture(entry: MatrixEntry, frame: Frame, values: RealArray, index: int,
                    label: str, color: str, alignment: AxisMap = AxisMap()) -> bool:
            """Stage a curve, returning False when the user cancels the batch."""
            preserve_complex = False
            if entry.document.is_complex:
                group = entry.matrix_uid or entry.uid
                if group not in choices:
                    channels = ", ".join(active_channel(member).label for member in self.entries
                                         if (member.matrix_uid or member.uid) == group and member.visible)
                    choice = choose_complex_export(self, entry.label, channels, prefer_complex=False,
                                                   slice_only=True, in_memory=True)
                    if choice is None:
                        return False
                    choices[group] = choice
                preserve_complex = choices[group] == ComplexExportChoice.COMPLEX
                if preserve_complex:
                    start = frame.x_start if row else frame.y_start
                    key = (group, index, start, len(values), alignment)
                    if key in complex_slices:
                        return True
                    complex_slices.add(key)
                    label = f"{entry.label} / Complex"
            base = f"{label} · Slice {'Row' if row else 'Column'} {index}"
            name, suffix = base, 2
            while name in names:
                name, suffix = f"{base} ({suffix})", suffix + 1
            names.add(name)
            document = freeze_slice(entry.document, frame, values, row=row, index=index,
                                    name=label, alignment=alignment, preserve_complex=preserve_complex)
            limits = Limits() if preserve_complex else frame.value_limits
            settings = self._defaults.copy()
            settings.update(self._effective_settings(entry))
            settings.update({"filter_low": "" if limits.lower is None else str(limits.lower),
                             "filter_high": "" if limits.upper is None else str(limits.upper),
                             "filter_mode": limits.mode.value, "curve_color": color,
                             "crop_x_start": 0, "crop_x_end": len(values) - 1,
                             "crop_y_start": 0, "crop_y_end": 0})
            staged.append((document, name, settings, color, limits))
            return True

        # Capture every buffer before changing the workspace; a failed copy
        # must not leave a partially inserted set of curves.
        try:
            if self._profile_uses_overlay:
                for series in self.overlay_profile._series:
                    entry = self._entry(series.layer.uid)
                    if entry is not None and series.index is not None:
                        if not capture(entry, series.layer.frame, series.values, series.index,
                                       series.layer.label, series.layer.color, series.mapping):
                            return
            else:
                entry = next((entry for entry in self.entries if entry.visible and entry.frame is not None), None)
                if entry is not None and entry.frame is not None:
                    for trace in self.profile_view.signal_traces:
                        label = self._channel_label(entry)
                        if trace.channel is not None:
                            label = f"{label} / {trace.label}"
                        color = CHANNEL_COLORS[trace.channel] if trace.channel is not None else self.profile_view.color.name()
                        if not capture(entry, entry.frame, trace.values, self.profile_index.value(), label, color):
                            return
        except (ValueError, MemoryError) as exc:
            QtWidgets.QMessageBox.warning(self, "Cannot add Slice matrices", str(exc))
            return
        if not staged:
            return
        for document, name, settings, color, limits in staged:
            self._uid += 1
            self.entries.append(MatrixEntry(self._uid, document, default_selection(document, ViewMode.SIGNAL),
                                            color, visible=False, limits=limits, settings=settings, name=name))
            print(f"[Slice] Added: {name}; shape={document.array.shape}; dtype={document.array.dtype}; session only", flush=True)
        self._refresh_list()
        self.statusBar().showMessage(f"Added {len(staged)} independent 1D Slice matrices (unchecked; session only). Select one in the matrix list to view it.")

    def _sync_export_controls(self) -> None:
        if self._view_override is not None:
            return
        if self.document is not None and self.document.is_text:
            self.export_save.setEnabled(False)
            self.export_box.setEnabled(False)
            if hasattr(self, "figure_export_button"):
                self.figure_export_button.setEnabled(False)
            return
        if hasattr(self, "export_scope"):
            scopes = [ExportScope.SELECTED]
            if self._has_export_channels():
                scopes.append(ExportScope.CHANNEL)
            scopes.append(ExportScope.VISIBLE)
            if [self.export_scope.itemData(index) for index in range(self.export_scope.count())] != scopes:
                previous_scope = self.export_scope.currentData()
                with QtCore.QSignalBlocker(self.export_scope):
                    self.export_scope.clear()
                    for scope in scopes:
                        self.export_scope.addItem(scope.value, scope.value)
                    self.export_scope.setCurrentIndex(max(0, self.export_scope.findData(previous_scope)))
        previous_layout = self.export_layout.currentText()
        previous_target = self.export_target.currentText()
        super()._sync_export_controls()
        if not hasattr(self, "export_scope"):
            return
        if hasattr(self, "figure_export_button"):
            ready = any(entry.visible and entry.frame is not None and not entry.document.is_text for entry in self.entries)
            self.figure_export_button.setEnabled(ready and not self._preparing and not self._rebuild.isActive())
        displayed = self.export_scope.currentData() == ExportScope.VISIBLE
        for field in (self.export_xy, self.export_z):
            self.export_form.setRowVisible(field, not displayed)
        if displayed:
            self._sync_displayed_export_controls(previous_layout, previous_target)
            return
        entry = self._entry()
        if self.document is not None and (self._overlay() or (entry is not None and not entry.visible)):
            self.export_box.setTitle("Export selected matrix")
            if entry is not None:
                self.export_hint.setText(f"{entry.label}\n{self.export_hint.text()}")
            if self.export_target.currentText() == ExportTarget.SLICE:
                series = next((item for item in self.overlay_profile._series if item.layer.uid == self.active_uid), None)
                if entry is None or not entry.visible or series is None or series.index is None:
                    self.export_save.setEnabled(False)
                    self.export_hint.setText("The selected matrix has no visible slice at this aligned position.")
        elif hasattr(self, "export_box"):
            self.export_box.setTitle("Export")
        if entry is not None:
            label = self._channel_label(entry) if self._export_channel_only() else entry.label
            self.export_box.setTitle("Export selected channel" if self._export_channel_only() else "Export selected matrix")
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
        selected_target = target or ExportTarget(self.export_target.currentText())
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
            self.export_target.setCurrentText(selected_target)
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

    def _sync_displayed_export_controls(self, previous_layout: str, previous_target: str) -> None:
        self.export_box.setTitle("Export visible matrices")
        self.export_dialog.setWindowTitle("Export — all visible matrices")
        self.export_dialog.source_info.setText("Sources: all visible matrices / channels, exported as displayed scalar values.")
        self.export_form.setRowVisible(self.export_complex, False)
        layers = self._visible_export_layers()
        first = self._entry(layers[0].uid) if layers else None
        mode = family(first.selection.mode) if first is not None else self._layout_mode
        targets = [ExportTarget.RESULT, ExportTarget.SLICE] if mode == ViewMode.MATRIX else [ExportTarget.RESULT]
        with QtCore.QSignalBlocker(self.export_target):
            self.export_target.clear()
            self.export_target.addItems([target.value for target in targets])
            self.export_target.setCurrentText(previous_target if previous_target in targets else ExportTarget.RESULT)
        sliced = self.export_target.currentText() == ExportTarget.SLICE
        choices = ((ExportLayout.XY_COLUMNS, ExportLayout.XY_ROWS) if sliced or mode == ViewMode.SIGNAL
                   else (ExportLayout.XYZ_COLUMNS, ExportLayout.XYZ_ROWS))
        format_ = ExportFormat(self.export_format.currentData())
        ply_supported = ExportLayout.XYZ_COLUMNS in choices
        if format_ == ExportFormat.PLY and ply_supported:
            choices = (ExportLayout.XYZ_COLUMNS,)
        with QtCore.QSignalBlocker(self.export_layout):
            self.export_layout.clear()
            self.export_layout.addItems([choice.value for choice in choices])
            self.export_layout.setCurrentText(previous_layout if previous_layout in choices else choices[0])
        storage = ("One MAT file, with one named variable per matrix." if format_ == ExportFormat.MAT
                   else "One XLSX workbook, with one worksheet per matrix." if format_ == ExportFormat.XLSX
                   else "One file per matrix; choose each filename in sequence. Cancel cancels the entire batch.")
        hint = (f"{len(layers)} visible matrices. Current channels, crop, value bounds and XY alignment are applied. "
                "Full-resolution values; camera zoom, 3D height scaling and 3D Z alignment are excluded. "
                "XY gaps remain NaN; nonfinite XYZ points are omitted. "
                f"{storage}")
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
            hint += "\nBinary PLY saves XYZ vertices only." if ply_supported else "\nPLY requires XYZ geometry."
        self.export_hint.setText(hint)
        pending = bool(self._preparing) or self._rebuild.isActive() or not self._export_ready
        self.export_save.setEnabled(bool(layers) and not pending and not self._export_busy and not image_format
                                    and (format_ != ExportFormat.PLY or ply_supported)
                                    and (not sliced or self._profile_selected))

    def _export_stem(self, suggested: str) -> str:
        entry = self._entry()
        if entry is not None and entry.name:
            return default_stem(entry, ExportTarget(self.export_target.currentText()),
                                row=self.profile_direction.currentIndex() == 0, index=self._export_profile_index(),
                                preserve_complex=self.export_complex.isChecked() and not self._export_channel_only(),
                                preserve_channels=self._export_all_channels())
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
        names = tuple(self._channel_label(entry) for entry in visible)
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
        if self.export_target.currentText() == ExportTarget.SLICE and (self._overlay() or (entry is not None and not entry.visible)):
            self._sync_export_controls()
            if not self.export_save.isEnabled():
                return
        super()._save_export()

    def _save_displayed_export(self) -> None:
        self._sync_export_controls()
        if not self.export_save.isEnabled():
            return
        target = ExportTarget(self.export_target.currentText())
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
            QtWidgets.QMessageBox.warning(self._export_parent(), "Cannot export visible matrices", str(exc))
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
        choices = self._choose_export_files(defaults, format_, "Export visible matrices")
        if choices is None:
            return
        paths = tuple(path for path, _ in choices)
        if not self._confirm_export_destinations(paths):
            return
        self._export_directory = paths[-1].parent
        self._export_busy = True
        self.export_box.setEnabled(False)
        self.statusBar().showMessage(f"Exporting {len(captured)} visible matrices…")
        if format_ == ExportFormat.MAT:
            def write_mat() -> str:
                self._write_payloads(((paths[0], serialize_displayed_mat(captured)),))
                return f"Saved: {paths[0]} | Variables: {', '.join(mat_variable_names(captured))}"
            self._submit(JobKind.EXPORT, write_mat)
        elif format_ == ExportFormat.XLSX:
            def write_excel() -> str:
                data = serialize_excel(tuple((snapshot.stem, snapshot.values) for snapshot in captured))
                self._write_payloads(((paths[0], data),))
                return f"Saved: {paths[0]} | {len(captured)} matrix worksheets"
            self._submit(JobKind.EXPORT, write_excel)
        else:
            outputs = tuple((snapshot.values, path, selected_format)
                            for snapshot, (path, selected_format) in zip(captured, choices, strict=True))
            self._submit(JobKind.EXPORT, lambda: self._write_arrays(outputs))

    def _save_all_matrices(self, format_: ExportFormat) -> None:
        """Save each matrix group once, including unchecked and derived sources.

        Args:
            format_: NPZ, MAT or XLSX selected from the matrix context menu.

        Side effects:
            Asks for one destination, then copies/serializes the captured sources
            in the export worker. Uses existing overwrite checks and atomic save.
            No selection, source buffer or display setting is changed.
        """
        if (not self.entries or any(entry.document.is_text for entry in self.entries)
                or self._export_busy or not self.matrix_box.isEnabled()
                or format_ not in BUNDLE_FORMATS):
            return
        sources = tuple((members[0].label, members[0].document) for members in self._groups().values())
        directory = self._export_directory or sources[0][1].path.parent
        default = directory / f"matrices_{len(sources)}.{format_.value}"
        choices = self._choose_export_files((default,), format_, "Save all matrices — original data, including hidden matrices")
        if choices is None:
            return
        path, selected_format = choices[0]
        if not self._confirm_export_destinations((path,)):
            return
        self._export_directory = path.parent
        self._export_busy = True
        self.export_box.setEnabled(False)
        self.statusBar().showMessage(f"Saving all {len(sources)} matrices to {path.name}…")

        def write_bundle() -> str:
            snapshots = prepare_bundle(sources)
            self._write_payloads(((path, serialize_bundle(snapshots, selected_format)),))
            print(f"[Bundle export] Saved {len(sources)} matrices ({len(snapshots)} arrays) to {path}", flush=True)
            return f"Saved: {path} | {len(sources)} matrices; {len(snapshots)} original arrays"

        self._submit(JobKind.EXPORT, write_bundle)

    def _single_surface_entry(self) -> MatrixEntry | None:
        """Keep each single 3D source's material choice with its matrix entry."""
        if self._overlay():
            return None
        return next((entry for entry in self.entries if entry.visible and entry.selection.mode in
                     (ViewMode.MATRIX, ViewMode.POINTS)), None)

    def _set_glossy_material(self, enabled: bool) -> None:
        matrix = self._single_surface_entry()
        if matrix is not None:
            matrix.glossy_surface = enabled
        else:
            self._geometry_glossy = enabled
        super()._set_glossy_material(enabled)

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
