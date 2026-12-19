"""OCR controls that commit numeric edits on focus loss or completed keyboard entry."""

import numpy as np
from dataclasses import replace
from collections.abc import Sequence
from PySide6 import QtCore, QtGui, QtWidgets
from utils.qt_button_icons import ButtonIcon
from utils.qt_styles import color_swatch_icon
from utils.qt_widgets import NoWheelSpinBox, NoWheelDoubleSpinBox, on_layout_metrics_change, with_cjk_fallbacks
from ..common.preview_buffer import PageImage, PdfFrame
from .models import inventory
from .model import LANGUAGES, LANGUAGE_LABELS, MANUAL_ANGLE_LIMIT, Result, Settings
from .text_layout import TableRow, TextLine, page_lines, text_blocks
from .ui_settings import Ui_SettingsPanel


_BLOCK_COLOR = "#1677ff"
_LINE_COLOR = "#0097ad"
_TABLE_COLOR = "#a02bd6"
_VOTE_COLOR = "#00aa5c"
_EXCLUDED_COLOR = "#e07800"


def preview_legend(settings: Settings, *, analysis: bool) -> str:
    """Show swatches for the active overlay, using native text colors for the labels."""
    if analysis:
        items = [(_VOTE_COLOR, "Supporting line"), (_EXCLUDED_COLOR, "Excluded area")]
    else:
        items = [(_LINE_COLOR, "Single line")]
        if settings.text_grouping != "line":
            items.insert(0, (_BLOCK_COLOR, "Text block"))
            if settings.detect_tables:
                items.append((_TABLE_COLOR, "Table row"))
    return "&nbsp;&nbsp; ".join(f'<span style="color:{color}">■</span>&nbsp;{label}' for color, label in items)


class OcrSettingsTabs(QtWidgets.QTabWidget, Ui_SettingsPanel):
    """Separate recognition settings from preview-only colors and fonts."""

    recognitionChanged = QtCore.Signal()
    appearanceChanged = QtCore.Signal()
    manualAngleChanged = QtCore.Signal()
    addPagesRequested = QtCore.Signal()
    addCurrentRequested = QtCore.Signal()
    removePagesRequested = QtCore.Signal()
    clearPagesRequested = QtCore.Signal()
    manageModelsRequested = QtCore.Signal()

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setupUi(self)
        ButtonIcon.ADD.apply_to(self.add_pages, self.add_current)
        ButtonIcon.REMOVE.apply_to(self.remove_pages)
        ButtonIcon.CLEAR.apply_to(self.clear_pages)

    def configure(self, settings: Settings, *, images: bool = False) -> None:
        """Initialize the form once with the saved settings for this OCR tool."""
        self.color = QtGui.QColor("#dc2020")
        self.preview_font = QtGui.QFont()
        self.preview_font.setPixelSize(40)
        self.controls: dict[str, NoWheelSpinBox | NoWheelDoubleSpinBox] = {}
        self.ignored_list.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.ignored_list.header().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.ignored_list.header().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.ignored_list.setToolTip("Physical pages excluded from OCR. Their original PDF content is retained.")
        for button, signal in ((self.add_pages, self.addPagesRequested), (self.add_current, self.addCurrentRequested),
                               (self.remove_pages, self.removePagesRequested), (self.clear_pages, self.clearPagesRequested)):
            button.clicked.connect(signal)
        if images:
            for row in range(4):
                self.ocr_form.setRowVisible(row, False)
            self.ocr_form.setRowVisible(self.ocr_note, False)
        self.language_list.setAlternatingRowColors(True)
        for language in LANGUAGES:
            item = QtWidgets.QListWidgetItem(LANGUAGE_LABELS[language], self.language_list)
            item.setData(QtCore.Qt.ItemDataRole.UserRole, language)
            item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(QtCore.Qt.CheckState.Checked if language in settings.languages else QtCore.Qt.CheckState.Unchecked)
        on_layout_metrics_change(self.language_list, self._size_language_list)
        self.language_list.horizontalScrollBar().rangeChanged.connect(self._size_language_list)
        self.language_list.setToolTip("Select only the languages needed for this document. Extension groups need a download from Manage models. Multiple models use more CPU and memory.")
        self.manage_models.clicked.connect(self.manageModelsRequested)
        for control, name, low, high, step, tip in (
            (self.dpi, "dpi", 72, 600, 25, "OCR input resolution; originals are never resampled in the output PDF."),
            (self.side, "side", 320, 4096, 128, "Detector image size in pixels. Increase for small text; higher values use more CPU and memory."),
            (self.threads, "threads", 1, 32, 1, "ONNX inference threads; pages are processed serially."),
            (self.threshold, "threshold", .01, .99, .05, "Lower values retain more possible text pixels."),
            (self.box_threshold, "box_threshold", .01, .99, .05, "Lower values retain more candidate text boxes."),
            (self.unclip, "unclip", 1., 3., .1, "Expansion around detected text; excessively large values merge adjacent lines."),
            (self.score, "score", 0., 1., .05, "Low values retain uncertain text for highlighting anchors."),
        ):
            self._configure_number(control, settings, name, low, high, step, tip)
        if images:
            self.recognition_form.setRowVisible(self.controls['dpi'], False)
        for label, mode in (("Off", "off"), ("−100° to +100°", "limited"), ("All directions", "full")):
            self.angle.addItem(label, mode)
        self.angle.setCurrentIndex(self.angle.findData(settings.angle))
        self.angle.setToolTip("Detected lines are straightened in every mode. Limit the reading direction "
                              "to protect upright text, or allow all directions for upside-down lines.")
        self.tiling_group.setCheckable(True)
        self.tiling_group.setChecked(settings.tiled)
        self._configure_number(self.tile_size, settings, "tile_size", 512, 4096, 128,
            "Square crops in rendered pixels. Overlap supplies context; tiles run serially. The detector max side still applies to each crop.")
        self._configure_number(self.tile_overlap, settings, "tile_overlap", 10, 50, 5,
            "Shared context between adjacent tiles. Increase if words are cut at seams; higher overlap costs more time.")
        self.english.addItem("Words", False)
        self.english.addItem("Characters", True)
        self.english.setCurrentIndex(int(settings.english_characters))
        self.english.setToolTip("Word or letter coordinates for English/numeric lines. Chinese character coordinates are already enabled.")
        for name, control in (("margin_x", self.margin_x), ("margin_y", self.margin_y)):
            self._configure_number(control, settings, name, -40., 50., 1.,
                "Percentage of the original anchor width/height on each side, along the text axes. Positive expands, negative shrinks. Updates preview/export without rerunning OCR.")
            self.controls[name].setSuffix(" %")
        self.anchors_group.setVisible(not images)
        self.deskew.setVisible(not images)
        self.normalize_rotation.setVisible(not images)
        self.deskew.setChecked(settings.deskew)
        self.deskew_method.addItem("Transform page objects", "matrix")
        self.deskew_method.addItem("Rebuild scan", "raster")
        self.deskew_method.setToolTip(
            "Transform page objects keeps the original image data. Rebuild scan rotates the main image pixels "
            "at their original resolution and reuses the source format. JPEG re-encoding may lose detail.")
        self.deskew_method.setCurrentIndex(self.deskew_method.findData(settings.deskew_method))
        self.deskew_shift.setChecked(settings.deskew_shift)
        self.rebuild_note.setVisible(settings.deskew_method == "raster")
        self.deskew_method.currentIndexChanged.connect(
            lambda: self.rebuild_note.setVisible(self.deskew_method.currentData() == "raster"))
        self.deskew_method.currentIndexChanged.connect(self.recognitionChanged)
        for control in (self.deskew, self.deskew_shift):
            control.toggled.connect(self.recognitionChanged)
        for label, value in (("Page body", "body"), ("Paragraph", "paragraph"), ("Line", "line")):
            self.text_grouping.addItem(label, value)
        self.text_grouping.setCurrentIndex(self.text_grouping.findData(settings.text_grouping))
        self.text_grouping.setToolTip("Join compatible lines within a column. Paragraph mode also breaks at indents and larger gaps.")
        for label, value in (("Maximum compression", "minimum"), ("Adaptive", "adaptive"),
                             ("Precise positions", "precise")):
            self.text_spacing.addItem(label, value)
        self.text_spacing.setCurrentIndex(self.text_spacing.findData(settings.text_spacing))
        self.text_spacing.setToolTip("Adaptive corrects drift. Precise follows detected word and character starts. "
                                     "Maximum compression fits a single string to each detected line.")
        self._configure_number(self.height_tolerance, settings, "height_tolerance", 0, 50, 1,
                               "Maximum difference in detected line height when joining body text, as a percentage.")
        self.height_tolerance.setSuffix(" %")
        self._configure_layout(settings)
        self.text_grouping.currentIndexChanged.connect(self._grouping_changed)
        self.text_spacing.currentIndexChanged.connect(self.recognitionChanged)
        self.grayscale.setChecked(settings.grayscale)
        for label, key in (("Off", "off"), ("Auto levels", "auto"), ("Local contrast (CLAHE)", "local")):
            self.contrast.addItem(label, key)
        self.contrast.setCurrentIndex(self.contrast.findData(settings.contrast))
        self.contrast.setToolTip("Auto levels stretch the 1st/99th luminance percentiles. Local contrast can help uneven gray backgrounds but may strengthen noise.")
        self._configure_number(self.contrast_clip, settings, "contrast_clip", 1., 8., .5,
            "CLAHE clip limit. Larger values strengthen local contrast and may amplify noise.")
        self.controls["contrast_clip"].setEnabled(settings.contrast == "local")
        for label, key in (("Off", "off"), ("Median 3 × 3", "median"), ("Gentle bilateral", "bilateral")):
            self.denoise.addItem(label, key)
        self.denoise.setCurrentIndex(self.denoise.findData(settings.denoise))
        self.denoise.setToolTip("Median filtering removes specks but can erase thin strokes. Bilateral filtering smooths mild noise while retaining edges.")
        self.color_button.clicked.connect(self._color)
        self.font_button.clicked.connect(self._font)
        if images:
            self.removeTab(self.indexOf(self.appearance))
            self.preprocessing_note.setText("Preprocessing applies to all images before recognition.")

        self.refresh_languages()
        self.language_list.itemChanged.connect(self._language_changed)
        self.angle.currentIndexChanged.connect(self.recognitionChanged)
        self.tiling_group.toggled.connect(self.recognitionChanged)
        self.english.currentIndexChanged.connect(self.recognitionChanged)
        self.grayscale.toggled.connect(self.recognitionChanged)
        self.contrast.currentIndexChanged.connect(self._contrast_changed)
        self.denoise.currentIndexChanged.connect(self.recognitionChanged)
        self.update_appearance()

    def _size_language_list(self) -> None:
        view = self.language_list
        rows = sum(view.sizeHintForRow(row) for row in range(min(6, view.count())))
        bar = view.horizontalScrollBar()
        view.setFixedHeight(rows + 2 * view.frameWidth() + (bar.sizeHint().height() if bar.maximum() else 0))

    def _configure_number(self, control: NoWheelSpinBox | NoWheelDoubleSpinBox, settings: Settings, name: str,
                          low: int | float, high: int | float, step: int | float, tip: str,
                          *, live: bool = False) -> None:
        """Configure one no-wheel number editor with deferred commit semantics."""
        if isinstance(control, NoWheelSpinBox):
            control.setRange(int(low), int(high))
            control.setSingleStep(int(step))
        else:
            control.setRange(float(low), float(high))
            control.setSingleStep(float(step))
        control.setValue(getattr(settings, name))
        control.setKeyboardTracking(False)
        control.setToolTip(tip)
        if live:
            control.valueChanged.connect(self.recognitionChanged)
        else:
            control.editingFinished.connect(self.recognitionChanged)
        self.controls[name] = control

    @staticmethod
    def _disclosure(toggle: QtWidgets.QToolButton, options: QtWidgets.QWidget) -> None:
        def expand(checked: bool) -> None:
            toggle.setArrowType(QtCore.Qt.ArrowType.DownArrow if checked else QtCore.Qt.ArrowType.RightArrow)
            options.setVisible(checked)

        toggle.toggled.connect(expand)
        expand(False)

    def _configure_layout(self, settings: Settings) -> None:
        self._disclosure(self.grouping_toggle, self.grouping_options)
        self._disclosure(self.deskew_toggle, self.deskew_options)
        ButtonIcon.RESET.apply_to(self.reset_grouping, self.reset_deskew)
        self.reset_grouping.clicked.connect(self._reset_grouping)
        self.reset_deskew.clicked.connect(self._reset_deskew)
        self._group_mode = settings.text_grouping
        self._limits = self._group_limits(settings)
        for control, name, low, high, step, suffix, tip in (
            (self.max_line_spacing, "body_line_spacing", 1., 6., .1, " ×",
             "Maximum distance between successive line starts in line heights. Saved separately for Page body and Paragraph."),
            (self.max_indent, "body_indent", 0., 5., .05, " ×",
             "Start a new block when the next line moves farther to the right, measured in line heights."),
            (self.max_direction_difference, "max_direction_difference", 1., 30., 1., "°",
             "Maximum difference in reading direction for lines in one block."),
            (self.min_column_gap, "min_column_gap", 1., 12., .5, " ×",
             "Minimum gap in line heights for aligned, wrapped text to read by column instead of by table row."),
            (self.deskew_min_angle, "deskew_min_angle", 0., 2., .05, "°",
             "Leave smaller automatic corrections unapplied."),
            (self.deskew_max_angle, "deskew_max_angle", 1., 30., .5, "°",
             "Ignore lines tilted farther from horizontal or vertical."),
            (self.deskew_min_lines, "deskew_min_lines", 2, 20, 1, "",
             "Minimum number of agreeing text lines or distinct borders. Short entries need at least 12 rows."),
            (self.deskew_tolerance, "deskew_tolerance", .1, 3., .1, "°",
             "Maximum deviation from the median angle for a line to support deskew."),
            (self.deskew_agreement, "deskew_agreement", 50, 100, 5, " %",
             "Minimum share of eligible text that agrees on the angle, weighted by line length."),
        ):
            self._configure_number(control, settings, name, low, high, step, tip, live=True)
            control.setSuffix(suffix)
        self.detect_tables.setChecked(settings.detect_tables)
        self.detect_tables.setToolTip("Copy aligned short table cells row by row. Turn off to read down each column.")
        self.detect_tables.toggled.connect(self.min_column_gap.setEnabled)
        self.min_column_gap.setEnabled(settings.detect_tables)
        self._load_group_limits()
        self.deskew_exclude_regions.setChecked(settings.deskew_exclude_regions)
        self.show_deskew_analysis.setChecked(settings.show_deskew_analysis)
        self.show_deskew_analysis.toggled.connect(self.analysis_note.setVisible)
        self.analysis_note.setVisible(settings.show_deskew_analysis)
        for checkbox in (self.detect_tables, self.deskew_exclude_regions, self.show_deskew_analysis):
            checkbox.toggled.connect(self.recognitionChanged)
        self.deskew_min_angle.valueChanged.connect(self._angle_limits)
        self.deskew_max_angle.valueChanged.connect(self._angle_limits)
        self._angle_limits()
        self.manual_angle.setRange(-MANUAL_ANGLE_LIMIT, MANUAL_ANGLE_LIMIT)
        self.manual_angle.setSuffix("°")
        self.manual_angle.setSingleStep(.05)
        self.manual_angle.setKeyboardTracking(False)
        self.manual_angle.valueChanged.connect(self.manualAngleChanged)
        self.manual_override.toggled.connect(self._manual_controls)
        self.manual_override.toggled.connect(self.manualAngleChanged)
        self.set_manual_angle(None)

    @staticmethod
    def _group_limits(settings: Settings) -> dict[str, tuple[float, float]]:
        return {"body": (settings.body_line_spacing, settings.body_indent),
                "paragraph": (settings.paragraph_line_spacing, settings.paragraph_indent)}

    def _load_group_limits(self) -> None:
        enabled = self._group_mode != "line"
        self.height_tolerance.setEnabled(enabled)
        self.grouping_toggle.setEnabled(enabled)
        self.grouping_options.setEnabled(enabled)
        if enabled:
            spacing, indent = self._limits[self._group_mode]
            with QtCore.QSignalBlocker(self.max_line_spacing), QtCore.QSignalBlocker(self.max_indent):
                self.max_line_spacing.setValue(spacing)
                self.max_indent.setValue(indent)

    def _save_group_limits(self) -> None:
        if self._group_mode != "line":
            self._limits[self._group_mode] = (self.max_line_spacing.value(), self.max_indent.value())

    def _angle_limits(self) -> None:
        self.deskew_min_angle.setMaximum(min(2., self.deskew_max_angle.value()))
        self.deskew_max_angle.setMinimum(max(1., self.deskew_min_angle.value()))

    def _reset_grouping(self) -> None:
        defaults = Settings()
        with QtCore.QSignalBlocker(self):
            self._limits = self._group_limits(defaults)
            self._load_group_limits()
            self.max_direction_difference.setValue(defaults.max_direction_difference)
            self.min_column_gap.setValue(defaults.min_column_gap)
            self.detect_tables.setChecked(defaults.detect_tables)
            self.height_tolerance.setValue(defaults.height_tolerance)
        self.recognitionChanged.emit()

    def _reset_deskew(self) -> None:
        defaults = Settings()
        with QtCore.QSignalBlocker(self):
            for name in ("deskew_min_angle", "deskew_max_angle", "deskew_min_lines",
                         "deskew_tolerance", "deskew_agreement"):
                self.controls[name].setValue(getattr(defaults, name))
            self.deskew_exclude_regions.setChecked(defaults.deskew_exclude_regions)
            self.show_deskew_analysis.setChecked(defaults.show_deskew_analysis)
        self.manual_override.setChecked(False)
        with QtCore.QSignalBlocker(self.manual_angle):
            self.manual_angle.setValue(0.)
        self.recognitionChanged.emit()

    def _manual_controls(self, checked: bool) -> None:
        self.manual_angle.setEnabled(checked)
        self.manual_note.setVisible(checked)
        self.show_deskew_analysis.setEnabled(not checked)
        self.analysis_note.setVisible(not checked and self.show_deskew_analysis.isChecked())

    def set_manual_angle(self, clockwise: float | None) -> None:
        """Load the current page override without writing it back during navigation."""
        with QtCore.QSignalBlocker(self):
            self.manual_override.setChecked(clockwise is not None)
            self.manual_angle.setValue(clockwise or 0.)
            self._manual_controls(clockwise is not None)

    def _contrast_changed(self) -> None:
        self.controls["contrast_clip"].setEnabled(self.contrast.currentData() == "local")
        self.recognitionChanged.emit()

    def _grouping_changed(self) -> None:
        self._save_group_limits()
        self._group_mode = self.text_grouping.currentData()
        self._load_group_limits()
        self.recognitionChanged.emit()

    def refresh_languages(self) -> None:
        """Disable missing extensions and recover a usable selection after deletion."""
        previous = self.selected_languages()
        installed = {row["key"] for row in inventory() if row["size"]}
        with QtCore.QSignalBlocker(self.language_list):
            for index, key in enumerate(LANGUAGES):
                item = self.language_list.item(index)
                enabled = key in ("chinese", "english", "japanese") or key in installed
                flags = item.flags()
                flag = QtCore.Qt.ItemFlag.ItemIsEnabled
                item.setFlags(flags | flag if enabled else flags & ~flag)
                suffix = "" if enabled else " (install separately)"
                item.setText(LANGUAGE_LABELS[key] + suffix)
                item.setToolTip("" if enabled else "Install this language separately in Manage models.")
                if not enabled:
                    item.setCheckState(QtCore.Qt.CheckState.Unchecked)
            if not self.selected_languages():
                for index in (0, 1):
                    self.language_list.item(index).setCheckState(QtCore.Qt.CheckState.Checked)
        if previous != self.selected_languages():
            self.recognitionChanged.emit()

    def selected_languages(self) -> tuple[str, ...]:
        """Return checked languages in stable display order."""
        return tuple(self.language_list.item(index).data(QtCore.Qt.ItemDataRole.UserRole)
                     for index in range(self.language_list.count())
                     if self.language_list.item(index).checkState() == QtCore.Qt.CheckState.Checked)

    def _language_changed(self, item: QtWidgets.QListWidgetItem) -> None:
        """Keep at least one language selected so recognition always has a model."""
        if not self.selected_languages():
            with QtCore.QSignalBlocker(self.language_list):
                item.setCheckState(QtCore.Qt.CheckState.Checked)
            return
        self.recognitionChanged.emit()

    def settings(self) -> Settings:
        """Read the committed form values."""
        self._save_group_limits()
        return Settings(languages=self.selected_languages(), angle=self.angle.currentData(),
            dpi=int(self.controls["dpi"].value()), side=int(self.controls["side"].value()),
            threads=int(self.controls["threads"].value()), threshold=float(self.controls["threshold"].value()),
            box_threshold=float(self.controls["box_threshold"].value()), unclip=float(self.controls["unclip"].value()),
            score=float(self.controls["score"].value()), tiled=self.tiling_group.isChecked(),
            tile_size=int(self.controls["tile_size"].value()), tile_overlap=int(self.controls["tile_overlap"].value()),
            english_characters=bool(self.english.currentData()), margin_x=float(self.controls["margin_x"].value()),
            margin_y=float(self.controls["margin_y"].value()), grayscale=self.grayscale.isChecked(),
            contrast=str(self.contrast.currentData()), contrast_clip=float(self.controls["contrast_clip"].value()),
            denoise=str(self.denoise.currentData()), text_grouping=self.text_grouping.currentData(),
            text_spacing=self.text_spacing.currentData(), height_tolerance=self.height_tolerance.value(),
            body_line_spacing=self._limits["body"][0], body_indent=self._limits["body"][1],
            paragraph_line_spacing=self._limits["paragraph"][0], paragraph_indent=self._limits["paragraph"][1],
            min_column_gap=self.min_column_gap.value(), max_direction_difference=self.max_direction_difference.value(),
            detect_tables=self.detect_tables.isChecked(), deskew_min_angle=self.deskew_min_angle.value(),
            deskew_max_angle=self.deskew_max_angle.value(), deskew_min_lines=self.deskew_min_lines.value(),
            deskew_tolerance=self.deskew_tolerance.value(), deskew_agreement=self.deskew_agreement.value(),
            deskew_exclude_regions=self.deskew_exclude_regions.isChecked(),
            show_deskew_analysis=self.show_deskew_analysis.isChecked(),
            deskew=self.deskew.isChecked(), deskew_shift=self.deskew_shift.isChecked(),
            deskew_method=self.deskew_method.currentData())

    def update_appearance(self) -> None:
        """Reflect current preview choices after loading preferences or editing."""
        self.color_button.setText(f"Text color: {self.color.name()}")
        self.color_button.setIcon(color_swatch_icon(self.color))
        self.font_button.setText(f"Text font: {self.preview_font.family()}")

    def _color(self) -> None:
        color = QtWidgets.QColorDialog.getColor(self.color, self, "Preview text color")
        if color.isValid():
            self.color = color
            self.update_appearance()
            self.appearanceChanged.emit()

    def _font(self) -> None:
        accepted, font = QtWidgets.QFontDialog.getFont(self.preview_font, self, "Preview text font")
        if accepted:
            font.setPixelSize(40)
            self.preview_font = font
            self.update_appearance()
            self.appearanceChanged.emit()


class SettingsPanel(OcrSettingsTabs):
    """Construct a standalone panel with an existing recognition profile."""

    def __init__(self, settings: Settings, parent: QtWidgets.QWidget | None = None, *, images: bool = False) -> None:
        super().__init__(parent)
        self.configure(settings, images=images)


def _group_outline(group: list[TextLine], page: np.ndarray, scale: np.ndarray) -> QtGui.QPainterPath:
    """Trace the union of the group's occupied line bands, including the space between lines."""
    dx, dy = group[0].direction
    axes = np.array([[dx, dy], [-dy, dx]])
    rows: list[QtCore.QRectF] = []
    for line in group:
        corners = np.asarray([token.quad for token in line.tokens]).reshape(-1, 2)
        projected = (corners * page) @ axes.T
        left, top = projected.min(axis=0)
        right, bottom = projected.max(axis=0)
        rect = QtCore.QRectF(left, top, right - left, bottom - top)
        if rows and isinstance(group, TableRow):
            rows[-1] = rows[-1].united(rect)
        else:
            rows.append(rect)

    path = QtGui.QPainterPath()
    path.setFillRule(QtCore.Qt.FillRule.WindingFill)
    for upper, lower in zip(rows, rows[1:]):
        if upper.bottom() < lower.top():
            mid = (upper.bottom() + lower.top()) / 2
            upper.setBottom(mid)
            lower.setTop(mid)
    for row in rows:
        path.addRect(row)
    transform = QtGui.QTransform(dx * scale[0], dy * scale[1], -dy * scale[0], dx * scale[1], 0., 0.)
    return transform.map(path.simplified())


def overlay_analysis(pixmap: PageImage, page_size: QtCore.QSizeF, matrix: Sequence[float],
                     supporting: Sequence[Sequence[float]], excluded: Sequence[Sequence[float]]) -> PageImage:
    """Mark the actual deskew votes and excluded areas on the transformed preview."""
    if not supporting and not excluded:
        return pixmap
    rendered = QtGui.QPicture() if isinstance(pixmap, PdfFrame) else pixmap.copy()
    painter = QtGui.QPainter(rendered)
    try:
        scale = QtGui.QTransform.fromScale(pixmap.width() / page_size.width(), pixmap.height() / page_size.height())
        painter.setTransform(QtGui.QTransform(*matrix) * scale)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        width = min(page_size.width(), page_size.height()) / 350
        painter.setPen(QtGui.QPen(QtGui.QColor(_EXCLUDED_COLOR), width, QtCore.Qt.PenStyle.DashLine))
        painter.setBrush(QtGui.QColor(255, 147, 0, 32))
        for x0, y0, x1, y1 in excluded:
            painter.drawRect(QtCore.QRectF(x0, y0, x1 - x0, y1 - y0))
        if supporting:
            color = QtGui.QColor(_VOTE_COLOR)
            color.setAlpha(210)
            painter.setPen(QtGui.QPen(color, width * 1.4))
            painter.drawLines([QtCore.QLineF(*line) for line in supporting])
    finally:
        painter.end()
    if isinstance(rendered, QtGui.QPicture):
        assert isinstance(pixmap, PdfFrame)
        return replace(pixmap, overlay=rendered)
    return rendered


def overlay_text(pixmap: PageImage, result: Result, font: QtGui.QFont,
                 color: QtGui.QColor, settings: Settings, page_size: QtCore.QSizeF,
                 matrix: Sequence[float] | None = None, *, applied: Sequence[float] | None = None) -> PageImage:
    """Outline each export group in its reading direction and overlay the detected glyphs."""
    if not result.tokens:
        return pixmap
    font = with_cjk_fallbacks(font)
    rendered = QtGui.QPicture() if isinstance(pixmap, PdfFrame) else pixmap.copy()
    painter = QtGui.QPainter(rendered)
    try:
        # Group in PDF page units, as for export, before scaling to the rounded preview size.
        page = np.array([page_size.width(), page_size.height()])
        scale = np.array([pixmap.width(), pixmap.height()]) / page
        correction = QtGui.QTransform.fromScale(1 / scale[0], 1 / scale[1])
        if applied is not None:
            correction *= QtGui.QTransform(*applied)
        if matrix is not None:
            correction *= QtGui.QTransform(*matrix)
        correction *= QtGui.QTransform.fromScale(*scale)
        painter.setTransform(correction)
        lines = page_lines(result, page_size.width(), page_size.height(), lambda: None)
        width = max(1.25, min(pixmap.width(), pixmap.height()) / 800)
        block_pen = QtGui.QPen(QtGui.QColor(_BLOCK_COLOR), width)
        line_pen = QtGui.QPen(QtGui.QColor(_LINE_COLOR), width)
        table_pen = QtGui.QPen(QtGui.QColor(_TABLE_COLOR), width)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        for group in text_blocks(lines, settings):
            painter.setPen(table_pen if isinstance(group, TableRow) else line_pen if len(group) == 1 else block_pen)
            painter.drawPath(_group_outline(group, page, scale))
        painter.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing)
        painter.setFont(font)
        painter.setPen(color)
        metrics = QtGui.QFontMetricsF(font)
        for token in result.tokens:
            if len(token.quad) != 4 or not token.text.strip():
                continue
            points = [QtCore.QPointF(x * pixmap.width(), y * pixmap.height()) for x, y in token.quad]
            width = metrics.horizontalAdvance(token.text)
            height = metrics.height()
            if width <= 0 or height <= 0:
                continue
            across, down = points[1] - points[0], points[3] - points[0]
            painter.setTransform(QtGui.QTransform(across.x() / width, across.y() / width,
                                                  down.x() / height, down.y() / height,
                                                  points[0].x(), points[0].y()) * correction)
            painter.drawText(QtCore.QPointF(0, metrics.ascent()), token.text)
    finally:
        painter.end()
    if isinstance(rendered, QtGui.QPicture):
        assert isinstance(pixmap, PdfFrame)
        return replace(pixmap, overlay=rendered)
    return rendered
