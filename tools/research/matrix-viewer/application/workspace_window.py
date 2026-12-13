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
Raw data follows the selected channel. Unchecked channels stay hidden.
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
Whole image exports preserve source channels. PNG retains alpha and offers
16- or 8-bit output for uint16 and float images. Floats use a preset or custom range.
Only non-image matrices use min/max scaling for grayscale PNG/BMP export.
Native context menus reuse processing/export controls. Tree right-click chooses
an editing target without altering visibility; canvas clicks open menus while
right drags retain the existing 3D camera gesture.
View settings beside each plot opens one shared appearance dialog with 1D, 2D,
3D, Colors and Markers pages. The sidebar retains interpretation, data crops,
display sampling, overlay alignment and coloring controls for XYZ models.
Slice navigation stays beside the profile; its colors/lift/opacity live with
the relevant 2D/3D settings. Context menus keep consistent Appearance shortcuts.
Appearance locks default on for 1D/slices, 2D and 3D rendering, with a separate
shared lock for value marker flags/sizes. Locked styles override saved channel
settings without overwriting them; unlocking restores the local styles. A
separate default-on color lock retains line colors, coloring coordinates,
colormaps and marker colors in single mode. Multiple mode uses local
colors. Derivative thresholds, data crops and numerical/scaling ranges are excluded.
In multiple mode, 1D appearance locking is suspended: rendering mode, line
pattern and point shape remain per-channel, while line width and point size
always use one shared snapshot, including for hidden entries when activated.
"""

from collections import deque
from collections.abc import Sequence
from dataclasses import replace
from enum import Enum, auto
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, cast

from PySide6 import QtCore, QtGui, QtWidgets

from utils.qt_button_icons import ButtonIcon
from utils.qt_file_drops import FileDropTarget

from .app import FILE_FILTER
from .jobs import JobKind
from ..formats.bundle_export import BUNDLE_FORMATS, prepare_bundle, serialize_bundle
from .context_menus import WorkspaceMenus
from ..views.channel_tree import ChannelItem
from ..core.appearance import AppearancePage
from ..core.source_types import EXCEL_EXTENSIONS, IMAGE_EXTENSIONS, TEXT_EXTENSIONS
from ..core.data_model import (Component, Document, FilterMode, Frame, ImageMember, Limits, RealArray,
                               Selection, ViewMode, default_selection)
from ..processing.complex_merge import MergeInput
from ..processing.fourier import TransformDirection
from ..processing.laplace import LaplaceDirection
from ..processing.results import TransformResult
from ..formats.import_catalog import INSPECT_EXTENSIONS, ImportCatalog, ImportChoice, SplitAxis, inspect_source
from ..dialogs.import_dialog import ImportDialog, SplitArrayDialog, choose_ply_geometry
from ..formats.ply_loader import PlyAction
from ..formats.exporting import ExportFormat
from ..views.qt_widgets import NoWheelComboBox
from .preferences import ViewerPreferences
from ..core.workspace import CHANNEL_COLORS, ChannelChoice, MatrixEntry, Setting, active_channel, duplicate_matrix, duplicate_names
from ..formats.document_loader import LoadedFile, load_file
from ..forms.ui_matrix_selector import Ui_MatrixSelector

from ..core.coordinates import AxisMap
from ..dialogs.export_dialog import ComplexExportChoice, choose_complex_export
from ..processing.slice_snapshot import freeze_slice
from .channel_window import ChannelWindow

if TYPE_CHECKING:
    from .comparison_window import ComparisonSnapshot, ComparisonWindow

DROP_SUFFIXES = IMAGE_EXTENSIONS | TEXT_EXTENSIONS | EXCEL_EXTENSIONS | {".npy", ".npz", ".mat", ".ply", ".step", ".stp"}
MATRIX_COLUMN_WIDTHS: tuple[int, ...] = (320, 140, 60, 90)


class DuplicateChoice(Enum):
    """Explicit decisions for an already loaded source matrix."""

    NEW = auto()
    REPLACE = auto()
    SKIP = auto()


class WorkspaceWindow(ChannelWindow):
    """Own file imports, the matrix selector and independent comparison windows."""

    comparison_only = False

    def __init__(self, max_edge: int | None = None, initial_mode: str | None = None,
                 initial_channel_axis: int | None = None) -> None:
        self.comparisons: set[ComparisonWindow] = set()
        self._append_pending = False
        self._pending_files: deque[tuple[Path, str | None, ViewMode | None, int | None]] = deque()
        self._pending_activation: int | None = None
        self._resolved_import_paths: dict[Path, Path] = {}
        self._name_fit_pending = False
        self._duplicate_choice: DuplicateChoice | None = None
        self._ply_action: PlyAction | None = None
        self._opening_modes: dict[tuple[int, int, bool], ViewMode] = {}
        self._split_choices: dict[tuple[SplitAxis, int], bool] = {}
        self._import_dialog: ImportDialog | SplitArrayDialog | None = None
        super().__init__(max_edge, initial_mode, initial_channel_axis)
        self.derived_matrix.connect(self._add_transform_result)
        self.derived_batch.connect(self._add_conversion_batch)
        self.preferences = ViewerPreferences(self, grid_override=max_edge)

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
        self._activate(entry, exclusive=True, edits_saved=True)

    def _transform_entry(self, result: TransformResult, kind: JobKind) -> MatrixEntry:
        uid = self.session.new_uid()
        document = result.document
        mode = ViewMode.SIGNAL if document.array.ndim == 1 else ViewMode.MATRIX
        forward = ((document.transform is not None and document.transform.direction == TransformDirection.FORWARD)
                   or (document.laplace is not None and document.laplace.direction == LaplaceDirection.FORWARD))
        selection = result.selection or replace(default_selection(document, mode),
                            component=Component.MAGNITUDE if forward or kind == JobKind.COMPLEX_MERGE else Component.REAL)
        return MatrixEntry(uid, document, selection, self.session.default_color(uid),
                           limits=Limits(mode=FilterMode(str(self._defaults["filter_mode"]))),
                           settings=self._defaults.copy(), name=result.name, visible=False)

    def _can_add_slices(self) -> bool:
        """Allow snapshots only while a prepared matrix slice is displayed."""
        return (self._layout_mode == ViewMode.MATRIX and self._profile_selected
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
                        label = entry.channel_label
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
            uid = self.session.new_uid()
            self.entries.append(MatrixEntry(uid, document, default_selection(document, ViewMode.SIGNAL),
                                            color, visible=False, limits=limits, settings=settings, name=name))
            print(f"[Slice] Added: {name}; shape={document.array.shape}; dtype={document.array.dtype}; session only", flush=True)
        self._refresh_list()
        self.statusBar().showMessage(f"Added {len(staged)} independent 1D Slice matrices (unchecked; session only). Select one in the matrix list to view it.")

    def _add_conversion_batch(self, results: tuple[TransformResult, ...]) -> None:
        self._store_entry()
        entries = [self._transform_entry(result, JobKind.DATA_CONVERSION) for result in results]
        self.entries.extend(entries)
        self._refresh_list(keep_current=True)
        self.statusBar().showMessage(f"Batch conversion complete. Added {len(entries)} matrices.")

    def _create_menus(self) -> WorkspaceMenus:
        return WorkspaceMenus(self)

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        for child in tuple(self.comparisons):
            child.close()
        self.preferences.save()
        super().closeEvent(event)

    def _build_workspace(self) -> None:
        self.file_drops = FileDropTarget(
            self, lambda paths: self._open_dropped_paths(tuple(map(Path, paths))),
            accepts=lambda paths: any(Path(path).suffix.lower() in DROP_SUFFIXES for path in paths),
        )
        self.open_file_button.clicked.connect(self._choose_file)
        self.archive_key.currentIndexChanged.connect(self._key_changed)
        self.matrix_box.show()
        selector = Ui_MatrixSelector()
        selector.setupUi(self.matrix_box)
        self.matrix_panel_layout = selector.matrix_panel_layout
        self.add_overlay = selector.add_overlay
        self.fourier_button = selector.fourier_button
        self.single_matrix_mode = selector.single_matrix_mode
        self.multiple_matrix_mode = selector.multiple_matrix_mode
        self.matrix_panel_actions = selector.matrix_panel_actions
        self.remove_matrix = selector.remove_matrix
        self.none_visible = selector.none_visible
        self.matrix_list = selector.matrix_list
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
        ButtonIcon.OPEN.apply_to(self.add_overlay)
        self.add_overlay.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        file_menu = QtWidgets.QMenu(self.add_overlay)
        file_menu.addActions([self.add_file_action, self.open_file_action])
        self.add_overlay.setMenu(file_menu)
        self.fourier_button.setEnabled(False)
        transform_menu = QtWidgets.QMenu(self.fourier_button)
        self.processing.add_to(transform_menu)
        self.fourier_button.setMenu(transform_menu)
        actions = self.matrix_panel_actions
        self.none_visible.setVisible(self.session.multiple)
        self.none_visible.clicked.connect(self._hide_all)
        self.remove_action = QtGui.QAction("Close", self)
        self.remove_action.setToolTip("Close the highlighted matrices and all their channels.")
        self.remove_action.triggered.connect(self._remove_selected)
        self.remove_matrix.setDefaultAction(self.remove_action)
        ButtonIcon.CLOSE.apply_to(self.remove_matrix)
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
        self.workspace_split.setSizes([270, 570])
        self.workspace_split.setStretchFactor(1, 1)
        super()._build_workspace()
        self.info.setParent(self.matrix_box)
        layout.addWidget(self.info)

    def _display_mode_changed(self, multiple: bool) -> None:
        """Switch selection policy, retaining at most one checked channel in single mode."""
        if not self._workspace_ready:
            return
        self.session.multiple = multiple
        self.keep_same_shape_view.setEnabled(not multiple)
        self.navigation.reset_transition()
        self._store_entry()
        self._appearance.enter_mode(multiple, self._read_profile_settings() if multiple else {})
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
            retained = self.session.single_target()
            if retained is not None:
                self._activate(retained, exclusive=True, edits_saved=True)
                return
        self._refresh_list()
        self._sync_alignment()
        self._prepare_missing()
        self._render_workspace(reset=True)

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
        groups = self._refresh_channels()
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
                    swatch.setToolTip(f"Change color — {member.channel_label}")
                    self.reference.addItem(member.channel_label, member.uid)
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
        multiple = self.session.multiple
        cursor_entries = tuple((item.uid, item.channel_label, item.color if multiple else None)
                               for item in self.entries if item.visible and not item.document.is_text)
        self.cursor_panel.set_entries(cursor_entries)
        self.cursor_panel.setVisible(multiple or bool(cursor_entries))
        self.alignment_box.setVisible(multiple)
        self.none_visible.setVisible(multiple)
        self.remove_matrix.setEnabled(bool(self.entries))
        self.remove_action.setEnabled(bool(self.entries))
        self.remove_all.setEnabled(bool(self.entries))
        self.fit_views_button.setEnabled(any(item.visible and not item.document.is_text for item in self.entries))
        self._update_matrix_info()
        self._sync_processing_actions()

        self._sync_raw_view()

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
        if not targets:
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
                if member.uid == self.session.presentation_uid:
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
            group = self.session.new_uid()
            for index, member in enumerate(members):
                member.uid = self.session.new_uid() if index else group
                member.matrix_uid, member.name = group, name
            self.entries.extend(members)
        self._refresh_list()
        message = f"Created {names[0]}" if len(names) == 1 else f"Created {len(names)} duplicate matrices"
        self.statusBar().showMessage(f"{message}.")

    def comparison_snapshot(self, source: MatrixEntry) -> "ComparisonSnapshot":
        """Capture channel-local settings and navigation while sharing immutable source buffers."""
        in_overlay = self._overlay()
        members = self._groups()[source.matrix_uid or source.uid]
        displayed = next((m for m in members if m.visible and (in_overlay or m.uid == self.session.presentation_uid)), None)
        initial_view = self.navigation.saved.get(source.uid)
        if displayed is not None and (source.visible or initial_view is None):
            initial_view = self._current_channel_view()
        shared_presentation = self._read_presentation() if displayed is not None else None
        copies: list[MatrixEntry] = []
        for member in members:
            presentation = member.presentation
            if presentation is None and shared_presentation is not None:
                presentation = replace(shared_presentation, material_color=None,
                                       material_properties=self._default_presentation.material_properties)
            settings = self._effective_settings(member)
            if member.uid == self.session.presentation_uid:
                presentation = shared_presentation
                settings.update(self._read_profile_settings())
            elif member.visible and in_overlay:
                local = presentation or self._default_presentation
                presentation = replace(self._read_presentation(), material_color=local.material_color,
                                       material_properties=local.material_properties)
                series = next((s for s in self.overlay_profile._series if s.layer.uid == member.uid), None)
                index = series.index if series is not None else None
                presentation = replace(presentation, slice_index=index if index is not None else 0,
                                       slice_selected=index is not None)
                settings["curve_color"] = member.color
            frame = member.frame
            if member.uid == self.active_uid and (self._rebuild.isActive() or not self._export_ready):
                frame = None
            clone = replace(member, settings=settings, manual_ranges=member.manual_ranges.copy(),
                            presentation=presentation, frame=frame, visible=member.uid == source.uid)
            if in_overlay and member.visible and member.frame is not None and not member.frame.composite:
                clone.surface_coloring = self._overlay_coloring
            copies.append(clone)
        from .comparison_window import ComparisonSnapshot

        return ComparisonSnapshot(
            members=tuple(copies), navigation=initial_view, group_uid=source.matrix_uid or source.uid,
            active_uid=source.uid, theme=self.theme.currentText(), pan_limit=self.scaling.navigation.pan,
            surface_background=self.surface_view.canvas.background_color.hex_rgb,
            zoom_limit=self.scaling.navigation.zoom_out, endpoint_ticks=self.scaling.endpoint_ticks,
            y_lock=self.scaling.y_range_lock, y_histories=tuple(history.bounds for history in self.scaling._y_histories),
            z_lock=self.surface_view.z_range_lock, z_history=self.surface_view._locked_z_range,
            color_lock=self.color_range_lock.isChecked(), color_history=self._locked_color_limits.copy(),
            split=tuple(self.vertical.sizes() if self._layout_mode == ViewMode.MATRIX else self._matrix_split),
            overlay_coloring=self._overlay_coloring)

    def open_comparisons(self, targets: tuple[MatrixEntry, ...]) -> None:
        """Open one viewing window per selected channel, sharing loaded source data."""
        from .comparison_window import ComparisonWindow

        self._store_entry()
        for entry in targets:
            if self._entry(entry.uid) is entry:
                snapshot = self.comparison_snapshot(entry)
                child = ComparisonWindow(snapshot)
                child.resize(self.vertical.size())
                child.sampling_selected.connect(self.preferences.remember_sampling)
                child.return_requested.connect(self._return_to_source)
                child.derived_matrix.connect(self._add_transform_result)
                child.derived_batch.connect(self._add_conversion_batch)
                child.active_changed.connect(self._sync_comparison_rows)
                child.closed.connect(partial(self._comparison_closed, child))
                self.comparisons.add(child)
                child.show()
                child.activate_source()

    def _return_to_source(self, source_group: int, choice: ChannelChoice) -> None:
        """Resolve a comparison's channel against the current primary workspace."""
        members = self._groups().get(source_group, [])
        if members:
            target = next((m for m in members if active_channel(m) == choice), None)
            if target is None:
                # The child can expose a channel absent from the owner's interpretation.
                target = next((m for m in members if m.uid == self.active_uid), members[0])
            if target.visible:
                if self.active_uid != target.uid:
                    self._activate(target)
            elif self.multiple_matrix_mode.isChecked() and self._compatible(target) is None:
                self._set_entry_visible(target, True)
            else:
                self._show_only(target)
            if self.isMinimized():
                self.showNormal()
            self.raise_()
            self.activateWindow()

    def _comparison_closed(self, child: "ComparisonWindow") -> None:
        self.comparisons.discard(child)
        self._sync_comparison_rows()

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
        if not self.session.multiple:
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

    def _list_checked(self, item: QtWidgets.QTreeWidgetItem, column: int) -> None:
        if column != 0 or not item.flags() & QtCore.Qt.ItemFlag.ItemIsUserCheckable:
            return
        entry = self._tree_entry(item)
        if entry is None:
            return
        checked = item.checkState(0) == QtCore.Qt.CheckState.Checked
        self._set_entry_visible(entry, checked)

    def _list_color(self, item: QtWidgets.QTreeWidgetItem, column: int) -> None:
        entry = self._tree_entry(item)
        if column == 2 and entry is not None:
            self._choose_entry_color(entry.uid)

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
        closed = self.session.close_sources(groups)
        if not closed.changed:
            return
        if not self.entries:
            self._remove_all()
            return
        self.matrix_list.clearSelection()
        if closed.replacement is not None:
            self._activate(closed.replacement)
            return
        self._refresh_list()
        self._sync_alignment()
        self._prepare_missing()
        self._render_workspace()

    def _remove_all(self) -> None:
        self.navigation.reset_transition()
        self._pending_files.clear()
        self._pending_activation = None
        self._resolved_import_paths.clear()
        self._opening_modes = {}
        self._split_choices = {}
        self._duplicate_choice = None
        self._rebuild.stop()
        self._ply_action = None
        self.processing.discard_results()
        for kind in (JobKind.FRAME, JobKind.LOAD, JobKind.BUNDLE, JobKind.INSPECT):
            self._latest[kind] = -1
        self.session.clear()
        self._preparing.clear()
        self._preparation_jobs.clear()
        self._loading_channel_uid = None
        self.document = self.frame = self.frame_selection = None
        self._export_ready = False
        self.controls.setEnabled(False)
        self.matrix_box.setEnabled(True)
        self.display_channel.clear()
        self.path_label.clear()
        self._refresh_list()
        self._clear_views()
        self.statusBar().showMessage("All matrices closed.")

    def _key_changed(self) -> None:
        document = self.document
        if document is None or document.is_image or not document.keys or self.archive_key.currentIndex() < 0:
            return
        key = self.archive_key.currentText()
        if key == document.key:
            return
        self.open_path(document.path, key)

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
        start = self.preferences.open_directory()
        title = "Open matrices or images" if append else "Open matrices or images and replace"
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(self, title, start, FILE_FILTER)
        if paths:
            self.preferences.remember_open(Path(paths[0]))
            self.open_paths(tuple(Path(path) for path in paths), append=append)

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
            sources.append(MergeInput(entry.document, entry.selection, entry.channel_label,
                                      channel.image_key, channel.label))
        return tuple(sources)

    def _sync_processing_actions(self) -> None:
        self.fourier_button.setEnabled(self.processing.refresh())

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
        ButtonIcon.OPEN.apply_to(new_button)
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
        if kind != JobKind.BUNDLE:
            super()._job_done(number, kind_text, result)
            return
        self._jobs.pop(number, None)
        if self._closing or self._latest.get(kind) != number:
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
            self.session.clear()
        multiple = self.session.multiple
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
                    self.session.active_uid = None
            uid = self.session.new_uid()
            entry = MatrixEntry(uid, document, selection, self.session.default_color(uid, document.key if document.is_image else None),
                                visible=multiple or not added,
                                limits=Limits(mode=FilterMode(str(self._defaults["filter_mode"]))), settings=self._defaults.copy())
            duplicates = [item.instance for item in self.entries
                          if not item.is_workspace_copy and item.document.path.name == document.path.name
                          and (item.document.key if not item.document.is_image else None) == (document.key if not document.is_image else None)]
            entry.instance = max(duplicates, default=0) + 1
            if replacement is not None:
                entry.name, entry.instance, entry.color = replacement.name, replacement.instance, replacement.color
                if self.reference_uid in removed:
                    self.session.reference_uid = entry.uid
            problem = self._compatible(entry) if multiple else None
            if problem:
                entry.visible = False
                problems.append(problem)
            self.entries.insert(insertion, entry)
            self.session.expand_channels(entry)
            added.append(entry)
        self.session.reference_uid = (self.reference_uid or self.entries[0].uid) if multiple else added[0].uid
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
        if kind not in (JobKind.INSPECT, JobKind.BUNDLE):
            super()._job_failed(number, kind_text, message)
            return
        self._jobs.pop(number, None)
        if self._closing or self._latest.get(kind) != number:
            return
        self.matrix_box.setEnabled(True)
        self.controls.setEnabled(self.document is not None)
        self._sync_source_selectors(self.frame_selection.component if self.frame_selection else Component.REAL)
        QtWidgets.QMessageBox.warning(self, "Cannot open file", message)
        self.statusBar().showMessage(f"Error: {message}")
        self._open_next_path()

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
