"""Processing commands shared by the Transform button and canvas/tree menus."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from enum import Enum, Flag, auto
from typing import TYPE_CHECKING, cast

from PySide6 import QtGui, QtWidgets

from ..core.data_model import Component, ImageMember, ViewMode
from ..core.workspace import MatrixEntry, active_channel
from ..dialogs.cloud_outlier_dialog import CloudOutlierDialog
from ..dialogs.complex_input import ComplexDataChoice, choose_complex_data
from ..dialogs.complex_merge_dialog import ComplexMergeDialog
from ..dialogs.data_conversion_dialog import DataConversionDialog
from ..dialogs.fourier_dialog import FourierDialog
from ..dialogs.image_merge_dialog import ImageMergeDialog
from ..dialogs.laplace_dialog import LaplaceDialog
from ..processing.complex_merge import MergeInput, MergeMatrix, MergeMode, PhaseUnit, run_merge
from ..processing.conversion_batch import run_conversions, validate_sources
from ..processing.data_conversion import (COMPLEX_CONVERSIONS, UNIT_CONVERSIONS, Conversion, ConversionOptions,
                                          can_clip_values, can_convert_unit_phase)
from ..processing.fourier import TransformOptions, run_transform
from ..processing.laplace import LaplaceOptions, run_laplace
from ..processing.results import TransformResult
from .jobs import JobKind

if TYPE_CHECKING:
    from .channel_window import ChannelWindow


def supports_unit_conversion(operation: Conversion, targets: tuple[MatrixEntry, ...]) -> bool:
    """Check channel eligibility for the tree, canvas and Transform menus."""
    if not targets or not all(can_convert_unit_phase(operation, e.document, e.selection) for e in targets):
        return False
    if operation == Conversion.UNIT_TO_PHASE:
        return len({(e.matrix_uid or e.uid, e.selection.channel) for e in targets}) == len(targets)
    return True


class CommandGroup(Enum):
    CONVERSION = auto()
    TRANSFORM = auto()
    MERGE = auto()


class CommandMenu(Flag):
    """Menus that expose a processing command."""

    TRANSFORM = auto()
    CONTEXT = auto()
    TREE = auto()


@dataclass(frozen=True)
class ProcessingCommand:
    """One QAction and its availability rule, shared across menu locations."""

    action: QtGui.QAction
    available: Callable[[], bool]
    group: CommandGroup
    menus: CommandMenu
    hide_unavailable: bool = False
    on_open: bool = False


type ProcessingDialog = FourierDialog | LaplaceDialog | DataConversionDialog | ImageMergeDialog | ComplexMergeDialog


@dataclass
class ProcessingTask:
    dialog: ProcessingDialog | None
    complete: Callable[[object], None]
    error_title: str


class ProcessingController:
    """Bind processing operations once per window, evaluating against its current inputs."""

    def __init__(self, window: "ChannelWindow") -> None:
        self.window = window
        self.pending: dict[int, ProcessingTask] = {}
        self.commands: list[ProcessingCommand] = []
        self._register("Data conversion…", self._choose_data_conversion, self._can_convert, CommandGroup.CONVERSION, menus=CommandMenu.TRANSFORM)
        self._register(
            f"{Conversion.UNIT_TO_PHASE.value}…", partial(self._choose_data_conversion, operation=Conversion.UNIT_TO_PHASE),
            lambda: supports_unit_conversion(Conversion.UNIT_TO_PHASE, self._targets()), CommandGroup.CONVERSION, menus=CommandMenu.TRANSFORM, on_open=True)
        self._register("Fourier…", self._choose_fourier, self._can_fourier, CommandGroup.TRANSFORM)
        self._register("Laplace…", self._choose_laplace, self._can_laplace, CommandGroup.TRANSFORM)
        self._register("Remove point cloud outliers…", self._choose_cloud_outliers, self._can_filter_cloud, CommandGroup.TRANSFORM,
                       hide_unavailable=True)
        self._register("Remove model colors", self._remove_model_colors, self._can_remove_model_colors,
                       CommandGroup.TRANSFORM, hide_unavailable=True)
        self._register("Complex matrix merge…", self._choose_complex_merge, self._can_merge, CommandGroup.MERGE)
        self._register("Image merge (selected rows)…", self._choose_image_merge,
            lambda: window.matrix_box.isEnabled() and bool(window._image_merge_sources()), CommandGroup.MERGE, menus=CommandMenu.TRANSFORM | CommandMenu.TREE)

    def _register(self, label: str, run: Callable[[], object], available: Callable[[], bool], group: CommandGroup,
                  *, menus: CommandMenu = CommandMenu.TRANSFORM | CommandMenu.CONTEXT,
                  hide_unavailable: bool = False, on_open: bool = False) -> None:
        action = QtGui.QAction(label, self.window)
        action.setEnabled(False)
        action.triggered.connect(lambda _checked=False: run())
        self.commands.append(ProcessingCommand(action, available, group, menus, hide_unavailable, on_open))

    def _targets(self) -> tuple[MatrixEntry, ...]:
        return self.window.context_menus.selected_targets(self.window._entry())

    def _can_convert(self) -> bool:
        active = self.window._entry()
        return active is not None and (not active.document.is_text or len(self._targets()) > 1)

    def _can_fourier(self) -> bool:
        active = self.window._entry()
        return (active is not None and active.channel_loaded
                and active.selection.mode not in (ViewMode.POINTS, ViewMode.RAW))

    def _can_laplace(self) -> bool:
        active = self.window._entry()
        return (active is not None and active.channel_loaded and not active.document.is_image
                and (active.selection.mode in (ViewMode.SIGNAL, ViewMode.XY)
                     or active.selection.mode == ViewMode.MATRIX and active.document.is_complex))

    def _can_filter_cloud(self) -> bool:
        active = self.window._entry()
        return active is not None and active.selection.mode == ViewMode.POINTS and active.document.topology is None

    def _can_remove_model_colors(self) -> bool:
        active = self.window._entry()
        return active is not None and active.selection.mode == ViewMode.POINTS and active.document.has_model_colors

    def _remove_model_colors(self) -> None:
        """Publish a colorless copy of the full source, retaining its XYZ interpretation."""
        self.window._store_entry()
        entry = self.window._entry()
        if entry is None or not self._can_remove_model_colors():
            return
        result = TransformResult(entry.document.without_model_colors(), f"{entry.label} (no colors)", entry.selection)
        self.window.derived_matrix.emit(result, JobKind.REMOVE_COLORS, "Remove model colors")

    def _can_merge(self) -> bool:
        active = self.window._entry()
        return active is not None and not active.document.is_text and bool(self._merge_sources())

    def refresh(self) -> bool:
        """Update shared actions; defer the unit-magnitude check until the menu opens."""
        for command in self.commands:
            if not command.on_open:
                command.action.setEnabled(command.available())
        return any(command.action.isEnabled() for command in self.commands if not command.on_open)

    def add_to(self, menu: QtWidgets.QMenu, location: CommandMenu = CommandMenu.TRANSFORM) -> None:
        """Populate a menu from the registered command locations and current availability."""
        previous = None
        for command in self.commands:
            if location not in command.menus:
                continue
            if location == CommandMenu.CONTEXT and command.hide_unavailable and not command.action.isEnabled():
                continue
            if previous is not None and command.group != previous:
                menu.addSeparator()
            menu.addAction(command.action)
            previous = command.group
        if location == CommandMenu.TRANSFORM:
            menu.aboutToShow.connect(self._refresh_on_open)

    def _refresh_on_open(self) -> None:
        for command in self.commands:
            if command.on_open:
                command.action.setEnabled(command.available())

    def add_conversions(self, menu: QtWidgets.QMenu, targets: tuple[MatrixEntry, ...]) -> None:
        """Capture context-menu targets before any dialog changes the tree selection."""
        for operation in Conversion:
            if operation in (Conversion.DEG2RAD, Conversion.ABSOLUTE, Conversion.LOG10, Conversion.AFFINE):
                menu.addSeparator()
            action = menu.addAction(f"{operation.value}…")
            if operation == Conversion.VALUE_CLIP:
                action.setEnabled(all(can_clip_values(item.document, item.selection) for item in targets))
            elif operation in UNIT_CONVERSIONS:
                action.setEnabled(supports_unit_conversion(operation, targets))
            action.triggered.connect(lambda _checked=False, op=operation: self._choose_data_conversion(operation=op, targets=targets))

    def _choose_fourier(self) -> None:
        self.window._store_entry()
        entry = self.window._entry()
        if entry is None or not self._can_fourier():
            return
        # Capture settings now; workers only receive these immutable values.
        document, selection, crop, limits, label = entry.document, entry.selection, entry.crop, entry.limits, entry.label
        index = self.window._export_profile_index() if self.window._profile_selected else None
        dialog = FourierDialog(document, selection, crop, label,
                               self.window.profile_direction.currentIndex() == 0, index, self.window, limits=limits)

        def generate(options: TransformOptions, name: str) -> None:
            self._submit(JobKind.FOURIER, dialog,
                         partial(run_transform, document, selection, crop, limits, options, label, name),
                         lambda result: self._publish(dialog, result, JobKind.FOURIER, "Fourier transform"))

        dialog.generate_requested.connect(generate)
        self._run_dialog(dialog)

    def _choose_laplace(self) -> None:
        """Capture a signal/plane and open on-demand Laplace settings."""
        self.window._store_entry()
        entry = self.window._entry()
        if entry is None or not self._can_laplace():
            return
        document, selection, crop, limits, label = entry.document, entry.selection, entry.crop, entry.limits, entry.label
        display_component = False
        if document.is_complex:
            inverse = selection.mode == ViewMode.MATRIX
            choice = choose_complex_data(self.window, label, active_channel(entry).label,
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
        dialog = LaplaceDialog(document, selection, crop, label, self.window, display_component=display_component)

        def generate(options: LaplaceOptions, name: str) -> None:
            self._submit(JobKind.LAPLACE, dialog,
                         partial(run_laplace, document, selection, crop, limits, options, label, name),
                         lambda result: self._publish(dialog, result, JobKind.LAPLACE, "Laplace transform"))

        dialog.generate_requested.connect(generate)
        self._run_dialog(dialog)

    def _merge_sources(self) -> tuple[MergeMatrix, ...]:
        """Offer stored channel interpretations, including unchecked source rows."""
        matrices: list[MergeMatrix] = []
        for members in self.window._groups().values():
            channels: list[MergeInput] = []
            for entry in members:
                channel = active_channel(entry)
                if entry.selection.mode in (ViewMode.POINTS, ViewMode.RAW) or channel.image_key in (
                    ImageMember.RGB_COLOR, ImageMember.RGBA_COLOR, ImageMember.MONO_COLOR,
                ):
                    continue
                channels.append(MergeInput(entry.document, entry.selection, entry.channel_label,
                                           channel.image_key, channel.label))
            if channels:
                matrices.append(MergeMatrix(members[0].label, tuple(channels)))
        return tuple(matrices)

    def _choose_image_merge(self) -> None:
        """Compose only explicitly selected tree candidates, never all open files."""
        self.window._store_entry()
        sources = self.window._image_merge_sources()
        if not sources:
            QtWidgets.QMessageBox.information(self.window, "Image merge", "Ctrl/Shift-select numeric 2D matrices or channels in the matrix tree first.")
            return
        dialog = ImageMergeDialog(sources, self.window)
        dialog.generated.connect(lambda result: self._publish(dialog, result, JobKind.IMAGE_MERGE, "Image merge"))
        self._run_dialog(dialog)

    def _choose_cloud_outliers(self) -> None:
        """Preview filtering on the active cloud and publish an accepted result to its owner."""
        self.window._store_entry()
        entry = self.window._entry()
        if entry is None or not self._can_filter_cloud():
            return
        dialog = CloudOutlierDialog(entry.document, entry.selection, entry.crop, entry.limits, entry.label, self.window)
        try:
            if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted and dialog.classification is not None:
                result = dialog.classification.result
                if result is not None:
                    self.window.derived_matrix.emit(result, JobKind.CLOUD_OUTLIERS, "Point cloud outlier removal")
        finally:
            dialog.deleteLater()

    def _choose_complex_merge(self) -> None:
        self.window._store_entry()
        matrices = self._merge_sources()
        if not matrices:
            return
        entry = self.window._entry()
        initial = next((index for index, item in enumerate(matrices) if entry is not None and item.label == entry.label), 0)
        dialog = ComplexMergeDialog(matrices, initial, self.window)

        def generate(first: MergeInput, second: MergeInput, mode: MergeMode, unit: PhaseUnit, name: str) -> None:
            self._submit(JobKind.COMPLEX_MERGE, dialog,
                         partial(run_merge, first, second, mode, unit, name),
                         lambda result: self._publish(dialog, result, JobKind.COMPLEX_MERGE, "Complex matrix merge"), error_title="Cannot merge components")

        dialog.generate_requested.connect(generate)
        self._run_dialog(dialog)

    def _choose_data_conversion(self, *, operation: Conversion | None = None,
                                targets: tuple[MatrixEntry, ...] = ()) -> None:
        """Validate highlighted rows, then collect settings for the captured inputs."""
        self.window._store_entry()
        targets = targets or self.window.context_menus.selected_targets(self.window._entry())
        if not targets:
            return
        sources = self.window._conversion_sources(targets)
        if (operation is None and any(s.selection.component == Component.MAGNITUDE_DB for s in sources)
                and supports_unit_conversion(Conversion.UNIT_TO_PHASE, targets)):
            operation = Conversion.UNIT_TO_PHASE
        try:
            validate_sources(sources, operation)
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self.window, "Incompatible conversion selection", str(exc))
            return
        first = sources[0]
        document, selection = first.document, first.selection
        full_complex = False
        if operation == Conversion.UNIT_TO_PHASE:
            full_complex = True
        elif len(sources) == 1 and document.is_complex and (operation is None or operation in COMPLEX_CONVERSIONS):
            choice = choose_complex_data(self.window, first.matrix, first.channel,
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
                                      first.row, first.index, self.window, full_complex=full_complex,
                                      initial_operation=operation, sources=sources)

        def generate(options: ConversionOptions, name: str) -> None:
            self._submit(JobKind.DATA_CONVERSION, dialog,
                         partial(run_conversions, sources, options, name),
                         partial(self._publish_batch, dialog))

        dialog.generate_requested.connect(generate)
        self._run_dialog(dialog)

    def _run_dialog(self, dialog: ProcessingDialog) -> None:
        try:
            dialog.exec()
        finally:
            for task in self.pending.values():
                if task.dialog is dialog:
                    task.dialog = None
            dialog.deleteLater()

    def _submit[T](self, kind: JobKind, dialog: ProcessingDialog, work: Callable[[], T],
                   complete: Callable[[T], None], *, error_title: str = "Cannot transform matrix") -> None:
        dialog.set_busy(True)
        number = self.window._submit(kind, work)
        self.pending[number] = ProcessingTask(dialog, lambda value: complete(cast(T, value)), error_title)

    def discard_results(self) -> None:
        """Ignore results from workers still finishing after their workspace was closed."""
        for task in self.pending.values():
            task.dialog = None

    def finish(self, number: int, kind: JobKind, *, result: object = None, error: str | None = None) -> bool:
        """Consume a processing job on the GUI thread. Closed dialogs and obsolete jobs are ignored."""
        task = self.pending.pop(number, None)
        if task is None:
            return False
        if not self.window.take_job_result(number, kind) or task.dialog is None:
            return True
        if error is None:
            task.complete(result)
        else:
            task.dialog.set_busy(False)
            QtWidgets.QMessageBox.warning(task.dialog, task.error_title, error)
        return True

    def _publish(self, dialog: ProcessingDialog, result: TransformResult, kind: JobKind, title: str) -> None:
        dialog.set_busy(False)
        dialog.accept()
        self.window.derived_matrix.emit(result, kind, title)

    def _publish_batch(self, dialog: ProcessingDialog, results: tuple[TransformResult, ...]) -> None:
        if len(results) == 1:
            self._publish(dialog, results[0], JobKind.DATA_CONVERSION, "Data conversion")
        else:
            dialog.set_busy(False)
            dialog.accept()
            self.window.derived_batch.emit(results)
