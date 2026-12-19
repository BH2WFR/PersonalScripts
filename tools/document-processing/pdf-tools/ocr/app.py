"""Three-column local OCR desktop with explicit recognition and cached previews."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast

from PySide6 import QtCore, QtGui, QtWidgets
from utils import *
from utils.qt_button_icons import ButtonIcon
from utils.qt_styles import set_button_style, set_text_style
from utils.qt_widgets import configure_qt_application
from ..common.file_actions import (ask_pdf_password, choose_pdf_output, configure_pdf_buttons, confirm_discard,
                                   show_pdf_completion, show_pdf_output)
from utils.qt_file_drops import FileDropFilter
from ..common.jobs import EditorJobs
from ..common.page_toolbar import set_preview_tab_order
from ..common.navigation import PAGE_ROLE
from ..common.page_cache import PageCache, pixmap_bytes
from ..common.preferences import choose_pdf_input, read_preferences, save_preferences, remember_directory
from ..common.preview_buffer import PageImage, PdfFrame, PreviewBuffer
from ..common.protocol import Json
from ..common.range_input import PageRangeDialog
from ..common.tooltips import TooltipFilter
from .model import RECOGNITION_MAX_PIXELS, Result, Settings, adjusted_result
from .panel import overlay_analysis, overlay_text, preview_legend
from .model_dialog import ModelDialog
from .ui_pdf_mainwindow import Ui_OcrWindow


type _Preview = tuple[PageImage, QtCore.QSizeF, tuple, dict[str, Json]]


def _before_preview(frame: _Preview) -> PageImage | None:
    """Recover the unmarked page from a result before any pending rotation."""
    raw, _, _, geometry = frame
    if isinstance(raw, PdfFrame):
        return raw.comparison()
    return None if geometry.get("angle") else raw


class OcrWindow(QtWidgets.QMainWindow, Ui_OcrWindow):
    """Preview recognition and stage document edits until the user saves them."""

    def __init__(self, entry: Path) -> None:
        super().__init__()
        self.source: Path | None = None
        self.draft: Path | None = None
        self.applied_transforms: dict[str, list[float]] = {}
        self.manual_angles: dict[int, float] = {}
        self._workspace: TemporaryDirectory | None = None
        self.dirty = False
        self.suffix = "ocred"
        self.password = ""
        self.page_count = 0
        self.current_page = 1
        self.results: dict[int, Result] = {}
        self.ignored: set[int] = set()
        self.layer_policy: str | None = None
        self._normal_tab = 0
        self._request: dict[str, Json] = {}
        self.model_dialog: ModelDialog | None = None
        self.runner = EditorJobs(entry, self, refresh=self._enabled, completed=self._completed,
                                 progress=self._progress)
        self.preview_buffer = PreviewBuffer()
        self.cache = PageCache[_Preview](lambda frame: pixmap_bytes(frame[0]))
        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self._render)
        preferences = read_preferences(self, "ocr")
        try:
            # Re-encoding is opt-in for this session, including upgrades from a saved raster profile.
            self.settings = replace(Settings.from_data(preferences.get("settings", {})), deskew_method="matrix")
        except (ValueError, TypeError):
            self.settings = Settings()
        self._build()
        self.settings = self.panel.settings()
        color = QtGui.QColor(str(preferences.get("color", "#dc2020")))
        if color.isValid():
            self.panel.color = color
        if isinstance(preferences.get("font"), str):
            self.panel.preview_font.fromString(preferences["font"])
            self.panel.preview_font.setPixelSize(40)
        self.panel.update_appearance()
        self.drop_filter = FileDropFilter(self, self.open_path, lambda: not self.runner.busy, suffixes=(".pdf",))
        self.tooltips = TooltipFilter(self)
        self._enabled()

    def _build(self) -> None:
        self.setupUi(self)
        self.runner.controlStatus.connect(self.status.setText)
        configure_pdf_buttons(self.open_button, self.export_button, self.close_button)
        ButtonIcon.CLEAR.apply_to(self.clear_ocr_button)
        self.open_button.clicked.connect(self._open_dialog)
        self.close_button.clicked.connect(self._close_pdf)
        self.panel.configure(self.settings)
        self.panel.recognitionChanged.connect(self._settings_changed)
        self.panel.manualAngleChanged.connect(self._manual_angle_changed)
        self.panel.manageModelsRequested.connect(self._manage_models)
        self.panel.appearanceChanged.connect(self._appearance_changed)
        self.panel.addPagesRequested.connect(self._add_ignored_pages)
        self.panel.addCurrentRequested.connect(lambda: self._set_ignored([self.current_page - 1], True))
        self.panel.removePagesRequested.connect(self._remove_ignored_pages)
        self.panel.clearPagesRequested.connect(lambda: self._set_ignored(list(self.ignored), False))
        self.panel.ignored_list.itemSelectionChanged.connect(self._enabled)
        self.scan_button.clicked.connect(self._scan)
        self.ocr_button.clicked.connect(lambda: self._edit("ocr"))
        self.rotate_button.clicked.connect(lambda: self._edit("rotate"))
        self.panel.normalize_rotation.clicked.connect(lambda: self._edit("normalize"))
        self.clear_ocr_button.clicked.connect(lambda: self._edit("clear"))
        self.toolbar.bind_viewer(self.viewer)
        self.viewer.bind_source_replacement(self.runner, self.open_path,
                                            timer=self.timer, ready=lambda: self.draft is None)
        self.toolbar.stepRequested.connect(lambda step: self.go_page(self.current_page + step))
        self.toolbar.pageRequested.connect(self.go_page)
        self.original = QtWidgets.QCheckBox("Show original")
        self.viewer.bind_original(self.original, self._compare)
        self.original.setToolTip("Show the input page before deskew and other edits. Hold Space to compare.")
        self.original.toggled.connect(self._compare)
        self.tool_toolbar.addWidget(self.original)
        self.legend = QtWidgets.QLabel()
        self.legend.setTextFormat(QtCore.Qt.TextFormat.RichText)
        self.legend_action = self.tool_toolbar.addWidget(self.legend)
        self.legend_action.setVisible(False)
        self.tabs.currentChanged.connect(self._legend_visibility)
        self.text_scope.addItems(["Current page", "All recognized pages"])
        self.text_scope.currentIndexChanged.connect(self._update_text)
        self.text.setReadOnly(True)
        self.text.setPlaceholderText("Run OCR to view and copy recognized text.")
        self.navigation.removeTab(self.navigation.indexOf(self.navigation.image_tab))
        self.navigation.pages.setHeaderLabels(["Page", "Title", "OCR"])
        self.navigation.bookmarks.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.navigation.pageRequested.connect(lambda index: self.go_page(index + 1))
        self.navigation.contextActionsRequested.connect(self._context_actions)
        self.content.setSizes([740, 250])
        self.content.setStretchFactor(0, 1)
        self.status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.task_buttons.bind_runner(self.runner, with_progress=True)
        self.export_button.clicked.connect(self._export)
        set_button_style(self.ocr_button, "blue")
        set_button_style(self.rotate_button, "yellow", tone="light")
        set_button_style(self.panel.normalize_rotation, "yellow", tone="light")
        set_button_style(self.clear_ocr_button, "red")
        self.splitter.setSizes([365, 1055])
        set_preview_tab_order(self.open_button, self.close_button, self.panel, self.scan_button,
                              self.ocr_button, self.rotate_button, self.clear_ocr_button, self.toolbar,
                              self.tool_toolbar, self.content, self.task_buttons, self.export_button)

    def _enabled(self, *_args: object) -> None:
        if not hasattr(self, "export_button"):
            return
        idle, loaded = not self.runner.busy, self.source is not None
        editable = not self.runner.blocks_editing
        self.left.setEnabled(editable)
        self.open_button.setEnabled(idle)
        self.close_button.setEnabled(loaded and idle)
        recognize = self.layer_policy is None
        for widget in (self.panel.language_list, self.panel.language_list_label, self.panel.recognition_group,
                       self.panel.anchors_group, self.panel.tiling_group, self.panel.ocr_note):
            widget.setEnabled(recognize)
        for tab in (self.panel.preprocess_scroll, self.panel.appearance):
            self.panel.setTabEnabled(self.panel.indexOf(tab), recognize)
        self.tabs.setTabEnabled(self.tabs.indexOf(self.text_tab), recognize or bool(self.results))
        self.panel.manage_models.setEnabled(idle and recognize)
        self.scan_button.setEnabled(recognize and loaded and idle and self.current_page - 1 not in self.ignored)
        current_included = loaded and self.current_page - 1 not in self.ignored
        self.panel.manual_override.setEnabled(current_included)
        self.panel.manual_angle.setEnabled(current_included and self.panel.manual_override.isChecked())
        included = loaded and len(self.ignored) < self.page_count
        self.ocr_button.setEnabled(idle and included and recognize)
        self.rotate_button.setEnabled(idle and included and self.settings.deskew)
        self.panel.normalize_rotation.setEnabled(idle and included)
        self.clear_ocr_button.setEnabled(idle and loaded and not recognize)
        self.export_button.setEnabled(idle and self.draft is not None)
        self.panel.add_pages.setEnabled(loaded)
        self.panel.add_current.setEnabled(loaded and self.current_page - 1 not in self.ignored)
        self.panel.remove_pages.setEnabled(bool(self.panel.ignored_list.selectedItems()))
        self.panel.clear_pages.setEnabled(bool(self.ignored))
        self.navigation.setEnabled(loaded and editable)
        self.original.setEnabled(loaded and editable)
        self.toolbar.set_navigation_enabled(loaded and editable, self.current_page, self.page_count)

    def _preferences(self) -> None:
        save_preferences(self, "ocr", {"settings": replace(self.settings, deskew_method="matrix").to_data(),
            "color": self.panel.color.name(), "font": self.panel.preview_font.toString()})

    def _settings_changed(self) -> None:
        settings = self.panel.settings()
        if settings != self.settings:
            recognition_changed = settings.for_recognition() != self.settings.for_recognition()
            if recognition_changed:
                self.results.clear()
                if settings.deskew or self.settings.deskew:
                    self.cache.clear()
            self.settings = settings
            if recognition_changed:
                self._update_statuses()
                self._update_text()
            self._refresh_preview()
            self._enabled()
            self._preferences()

    def _manual_angle_changed(self) -> None:
        if self.source is None:
            return
        if self.panel.manual_override.isChecked():
            self.manual_angles[self.current_page] = self.panel.manual_angle.value()
        else:
            self.manual_angles.pop(self.current_page, None)
        self._refresh_preview()

    def _appearance_changed(self) -> None:
        self._refresh_preview()
        self._preferences()

    def _manage_models(self) -> None:
        if self.runner.busy:
            return
        self.timer.stop()
        dialog = ModelDialog(self.runner, self._start, self)
        self.model_dialog = dialog
        dialog.refresh()
        dialog.exec()
        self.model_dialog = None
        dialog.deleteLater()
        self.panel.refresh_languages()
        if self.source is not None and not self._show_cached():
            self.timer.start()
        elif self.source is None:
            self.status.setText("Open or drop a PDF. OCR runs only when requested.")

    def _add_ignored_pages(self) -> None:
        """Validate a batch expression before merging it into the ignored-page list."""
        if self.source is None or self.runner.blocks_editing:
            return
        self.timer.stop()
        text = ""
        while True:
            text, accepted = PageRangeDialog.get_text(self, "Ignore pages",
                "Physical pages to add (1,2,5-10; -1 = last):", text=text)
            if not accepted:
                break
            try:
                pages = Input.parse_index_ranges(text.strip() or "none", item_count=self.page_count)
            except ValueError as exc:
                QtWidgets.QMessageBox.warning(self, "Invalid pages", str(exc))
                continue
            self._set_ignored(list(pages), True)
            break
        if not self._show_cached():
            self.timer.start()

    def _remove_ignored_pages(self) -> None:
        """Include all selected ignored rows again without discarding OCR results."""
        self._set_ignored([int(item.data(0, PAGE_ROLE)) for item in self.panel.ignored_list.selectedItems()], False)

    def _context_actions(self, menu: QtWidgets.QMenu, tree: QtWidgets.QTreeWidget, point: QtCore.QPoint) -> None:
        if self.runner.blocks_editing:
            return
        item = tree.itemAt(point)
        if item is not None and not item.isSelected():
            tree.clearSelection()
            item.setSelected(True)
        pages = sorted({item.data(0, PAGE_ROLE) for item in tree.selectedItems()
                        if isinstance(item.data(0, PAGE_ROLE), int)})
        if not pages:
            return
        menu.addAction("Ignore selected pages", lambda: self._set_ignored(pages, True))
        menu.addAction("Include selected pages", lambda: self._set_ignored(pages, False))

    def _set_ignored(self, pages: list[int], ignored: bool) -> None:
        if self.runner.blocks_editing or self.source is None:
            return
        indexes = {index for index in pages if 0 <= index < self.page_count}
        self.ignored = self.ignored | indexes if ignored else self.ignored - indexes
        selected = {item.data(0, PAGE_ROLE) for item in self.panel.ignored_list.selectedItems()}
        with QtCore.QSignalBlocker(self.panel.ignored_list):
            self.panel.ignored_list.clear()
            for index in sorted(self.ignored):
                source_item = self.navigation.page_items[index]
                item = QtWidgets.QTreeWidgetItem([source_item.text(0), source_item.text(1)])
                item.setData(0, PAGE_ROLE, index)
                item.setToolTip(1, source_item.text(1))
                self.panel.ignored_list.addTopLevelItem(item)
                item.setSelected(index in selected)
        self._update_statuses()
        self._update_text()
        self._refresh_preview()
        self._enabled()

    def _update_statuses(self) -> None:
        self.navigation.set_profiles(["Ignored" if index in self.ignored else "Existing text mode" if self.layer_policy
                                     else "Recognized" if index + 1 in self.results else "Not run"
                                      for index in range(self.page_count)])

    def _update_text(self, *_args: object) -> None:
        if self.text_scope.currentIndex() == 0:
            result = self.results.get(self.current_page)
            value = result.text if result is not None else ""
        else:
            value = "\n\n".join(f"--- Page {number}{' (ignored)' if number - 1 in self.ignored else ''} ---\n{result.text}"
                                   for number, result in sorted(self.results.items()))
        if value != self.text.toPlainText():
            self.text.setPlainText(value)

    def _start(self, request: dict[str, Json]) -> bool:
        if self.runner.busy:
            return False
        self.timer.stop()
        self._request = {"path": str(self.draft or self.source or ""), "password": "" if self.draft else self.password,
            "existing_layer": self.layer_policy,
            "settings": self.settings.to_data(),
            "ignored": Input.format_integer_ranges(Input.merge_integer_ranges(index + 1 for index in self.ignored)) or "none", **request}
        if self.settings.deskew and self.manual_angles:
            if request["operation"] == "preview" and self.current_page in self.manual_angles:
                self._request["manual_angles"] = {str(self.current_page): self.manual_angles[self.current_page]}
            elif request.get("action") in ("ocr", "rotate"):
                self._request["manual_angles"] = {str(k): v for k, v in self.manual_angles.items()}
        self.status.setText(f"Working: {request['operation']}...")
        return self.runner.start(self._request)

    def _open_dialog(self) -> None:
        self.timer.stop()
        if path := choose_pdf_input(self):
            self.open_path(path)
        elif self.source is not None:
            self.timer.start()

    def open_path(self, path: Path) -> None:
        """Open a dropped or selected PDF without losing the current book on failure."""
        if not self.runner.busy and self._can_discard():
            self._start({"operation": "inspect", "path": str(path), "password": ""})

    def _can_discard(self) -> bool:
        return not self.dirty or confirm_discard(self, "the unsaved changes to this PDF")

    def _reset(self) -> None:
        self.timer.stop()
        if self.layer_policy:
            self.layer_policy = None
            self._enabled()
            self.panel.setCurrentIndex(self._normal_tab)
        self.source = None
        self.draft = None
        self.applied_transforms.clear()
        self.manual_angles.clear()
        self.panel.set_manual_angle(None)
        self.dirty = False
        if self._workspace is not None:
            self._workspace.cleanup()
            self._workspace = None
        self.password = ""
        self.page_count = 0
        self.current_page = 1
        self.results.clear()
        self.ignored.clear()
        self.panel.ignored_list.clear()
        self.cache.clear()
        self.viewer.clear()
        self._set_legend("")
        self.navigation.load([], [])
        self.text.clear()
        self.toolbar.set_page_count(0)
        self.setWindowTitle("PDF OCR")

    def _close_pdf(self) -> None:
        if self.runner.busy or not self._can_discard():
            return
        self.runner.shutdown()
        self.preview_buffer.close()
        self._reset()
        self.status.setText("Open or drop a PDF.")
        self._enabled()

    def go_page(self, number: int) -> None:
        """Select a page during preview and debounce uncached renders."""
        if self.runner.blocks_editing or not 1 <= number <= self.page_count:
            return
        self.current_page = number
        self.panel.set_manual_angle(self.manual_angles.get(number))
        self.toolbar.page_number.setValue(number)
        self.navigation.select_page(number - 1)
        self._update_text()
        if not self._show_cached():
            self.viewer.clear()
            self._set_legend("")
            self.status.setText(f"Page {number}: waiting for preview...")
            self.timer.start()
        else:
            self.timer.stop()
        self._enabled()

    def _preview_key(self) -> tuple:
        if not self.settings.deskew or self.current_page - 1 in self.ignored:
            return ()
        if self.current_page in self.manual_angles:
            return ("manual", self.manual_angles[self.current_page], self.settings.deskew_method,
                    self.settings.deskew_shift)
        if self.draft and not self.settings.show_deskew_analysis and (self.layer_policy or self.current_page not in self.results):
            return ()
        return (*self.settings.deskew_key(), self.layer_policy, self.current_page in self.results)

    def _refresh_preview(self, *_args: object) -> None:
        if self.source:
            if self._show_cached():
                self.timer.stop()
            else:
                self.timer.start()

    def _compare(self) -> None:
        """Respond immediately to Space and the checkbox, including a cold input page."""
        self.timer.stop()
        if self.runner.busy:
            self._show_cached()
        else:
            self._render()

    def _legend_visibility(self) -> None:
        self.legend_action.setVisible(bool(self.legend.text()) and self.tabs.currentWidget() is self.viewer)

    def _set_legend(self, value: str) -> None:
        if self.legend.text() != value:
            self.legend.setText(value)
            self._legend_visibility()

    def _cached_result(self) -> _Preview | None:
        """Resolve the result independently of the temporary comparison view."""
        frame = self.cache.get(self.current_page)
        key = self._preview_key()
        if frame is None or frame[2] == key:
            return frame
        if key or (plain := _before_preview(frame)) is None:
            return None
        return plain, frame[1], (), {}

    def _show_cached(self, *_args: object) -> bool:
        frame = self._cached_result()
        if frame is None:
            return False
        raw, page_size, _, geometry = frame
        comparison = None
        if self.viewer.showing_original:
            # A draft's embedded "before" page already includes previous edits.
            # Negative cache slots always hold the unedited input.
            comparison = None if self.draft else _before_preview(frame)
            if comparison is None:
                source = self.cache.get(-self.current_page)
                if source is None:
                    return False
                comparison = source[0]
        if isinstance(raw, PdfFrame) or isinstance(comparison, PdfFrame):
            import pymupdf

            reference = Pdf.render_size(pymupdf.Rect(0, 0, page_size.width(), page_size.height()),
                                        dpi=self.settings.dpi, max_pixels=RECOGNITION_MAX_PIXELS)
            if isinstance(raw, PdfFrame):
                raw = replace(raw, reference=reference, original=b"" if self.draft else raw.original)
            if isinstance(comparison, PdfFrame):
                comparison = replace(comparison, reference=reference)
        result = self.results.get(self.current_page)
        legend = ""
        if "supporting" in geometry:
            legend = preview_legend(self.settings, analysis=True)
            shown = overlay_analysis(raw, page_size, cast(list[float], geometry["matrix"]),
                                     cast(list[list[float]], geometry["supporting"]),
                                     cast(list[list[float]], geometry["excluded"]))
        elif result is None or not result.tokens:
            shown = raw
        else:
            legend = preview_legend(self.settings, analysis=False)
            shown = overlay_text(raw, adjusted_result(result, self.settings), self.panel.preview_font,
                                 self.panel.color, self.settings, page_size, cast(list[float] | None, geometry.get("matrix")),
                                 applied=self.applied_transforms.get(str(self.current_page)))
        assert self.source is not None
        self._set_legend(legend if comparison is None else "")
        self.viewer.set_pdf_page(shown, self.draft or self.source, self.current_page, self.runner.entry,
                                 "" if self.draft else self.password, comparison=comparison)
        set_text_style(self.original, "orange" if self.original.isChecked() else None)
        if comparison is not None:
            self.status.setText(f"Page {self.current_page} / {self.page_count} — Original input page")
            return True
        state = "Ignored" if self.current_page - 1 in self.ignored else "Not recognized" if result is None else f"{len(result.tokens)} text anchors"
        if self.layer_policy and self.current_page - 1 not in self.ignored:
            state = "Using the existing OCR layer"
        if str(self.current_page) in self.applied_transforms:
            state += " — Deskew applied"
        if "angle" in geometry:
            n = geometry["lines"]
            if "manual" in geometry:
                state += (f" — Manual rotation {float(cast(float, geometry['manual'])):+.2f}°"
                          if geometry["manual"] else " — Deskew skipped on this page (manual 0°)")
            elif n:
                estimate = float(cast(float, geometry.get("estimated_angle", geometry["angle"])))
                state += f" — Scan skew {estimate:+.2f}° ({n} supporting lines)"
                if estimate and not geometry["angle"]:
                    state += " — Below minimum angle"
            elif result is None and not self.layer_policy:
                state += " — Try OCR on this page to estimate skew."
            else:
                state += " — Insufficient consistent text or borders for deskew"
            if geometry["angle"]:
                if geometry.get("rebuilt") is False:
                    state += " — Object rotation preserves this scan's format"
                state += " — Preview only. Click Deskew to apply." if self.layer_policy else " — Preview only. Run OCR or Deskew to apply."
        self.status.setText(f"Page {self.current_page} / {self.page_count} — {state}")
        return True

    def _render(self) -> None:
        if self.source is None or self.runner.busy:
            return
        if QtWidgets.QApplication.activeModalWidget() is not None:
            self.timer.start()
            return
        if not self._show_cached():
            key = self._preview_key()
            request: dict[str, Json] = {"operation": "preview", "page": self.current_page,
                "pixel_buffer": self.preview_buffer.name, "original": not key, "preview_key": list(key)}
            if self.viewer.showing_original and self._cached_result() is not None:
                request.update(path=str(self.source), password=self.password, input_only=True)
            self._start(request)

    def _scan(self) -> None:
        if self.source is not None and not self.layer_policy and self.current_page - 1 not in self.ignored:
            self._start({"operation": "scan", "page": self.current_page})

    def _edit(self, action: str) -> None:
        """Apply one operation to a private PDF before offering to save it."""
        if self.source is None or self.runner.busy:
            return
        if self._workspace is None:
            self._workspace = TemporaryDirectory(prefix="pdf-ocr-")
        folder = Path(self._workspace.name)
        output = folder / ("second.pdf" if self.draft == folder / "first.pdf" else "first.pdf")
        self._start({"operation": "export", "action": action, "output": str(output)})

    def _export(self) -> None:
        if self.source is None or self.draft is None or self.runner.busy:
            return
        self.timer.stop()
        selected = choose_pdf_output(self, self.source, self.suffix)
        if selected:
            output, overwrite = selected
            self._start({"operation": "save", "path": str(self.source), "draft": str(self.draft),
                         "output": str(output), "overwrite": overwrite})
        else:
            self.timer.start()

    def _store_result(self, message: dict[str, Json]) -> None:
        number = int(cast(int, message["page"]))
        self.results[number] = Result.from_data(cast(dict, message["result"]))
        if 1 <= number <= len(self.navigation.page_items):
            self.navigation.page_items[number - 1].setText(2, "Ignored" if number - 1 in self.ignored else "Recognized")
        if number == self.current_page or self.text_scope.currentIndex() == 1:
            self._update_text()

    def _progress(self, message: dict[str, Json]) -> None:
        if "result" in message:
            self._store_result(message)
        if "stage" in message:
            self.status.setText(str(message["stage"]))
        elif "done" in message:
            self.status.setText(f"Recognized {message['done']} / {message['total']} pages")

    def _choose_layer(self) -> str | None:
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("Existing text layer")
        box.setText("This PDF already contains hidden OCR text.")
        box.setInformativeText("Keep it for deskew, or clear the hidden text from all pages. "
                               "After clearing, you can save the scan or run OCR again.")
        keep = box.addButton("Keep OCR layer", QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        clear = box.addButton("Clear OCR", QtWidgets.QMessageBox.ButtonRole.ActionRole)
        ButtonIcon.CLEAR.apply_to(clear)
        box.addButton(QtWidgets.QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(keep)
        box.exec()
        return "keep" if box.clickedButton() == keep else "clear" if box.clickedButton() == clear else None

    def _completed(self, message: dict[str, Json]) -> None:
        if str(self._request.get("operation", "")).startswith("model-"):
            if self.model_dialog is not None:
                self.model_dialog.completed(message)
            self.status.setText("Model operation finished." if message.get("kind") == "models" else
                                str(message.get("message", "Model operation stopped.")))
            self._enabled()
            return
        kind = message.get("kind")
        if (kind == "error" and self._request.get("operation") == "preview"
                and self._request.get("page") != self.current_page):
            self._render()
            return
        if kind == "opened":
            policy = self._choose_layer() if message.get("has_text") else None
            if message.get("has_text") and policy is None:
                return
            self._reset()
            self.layer_policy = "keep" if policy else None
            if policy:
                self._normal_tab = self.panel.currentIndex()
                self.panel.setCurrentWidget(self.panel.layout_scroll)
            self.source = Path(str(self._request["path"]))
            self.password = str(message.get("password", ""))
            self.page_count = int(cast(int, message["page_count"]))
            self.toolbar.set_page_count(self.page_count)
            self.navigation.load(cast(list[str], message["labels"]), cast(list[tuple[int, str, int]], message["bookmarks"]))
            remember_directory(self, "open-pdf", self.source)
            self.setWindowTitle(f"PDF OCR - {self.source.name}")
            self._update_statuses()
            self.go_page(1)
            if policy == "clear":
                self._edit("clear")
        elif kind == "preview":
            number = int(cast(int, message["page"]))
            pixmap = self.preview_buffer.read_frame(message)
            page_size = QtCore.QSizeF(float(cast(float, message["page_width"])), float(cast(float, message["page_height"])))
            key = tuple(cast(list, self._request.get("preview_key", [])))
            fields = ("angle", "matrix", "lines", "manual", "supporting", "excluded", "estimated_angle", "rebuilt")
            geometry = {k: message[k] for k in fields if k in message}
            self.cache.put(-number if self._request.get("input_only") else number, (pixmap, page_size, key, geometry))
            if not self._show_cached():
                self.timer.start()
        elif kind == "recognized":
            self._store_result(message)
            QtWidgets.QApplication.alert(self)
            self.original.setChecked(False)
            if not self._show_cached():
                self.timer.start()
        elif kind == "exported" and self._request.get("action"):
            action = self._request["action"]
            previous = self.draft
            self.draft = Path(str(message["path"]))
            if action != "normalize":
                self.applied_transforms = cast(dict[str, list[float]], message["transforms"])
            if self._request.get("manual_angles"):
                # The working copy now includes those rotations. Leave skipped pages pending.
                self.manual_angles = {n: v for n, v in self.manual_angles.items() if n - 1 in self.ignored}
            if previous:
                previous.unlink(missing_ok=True)
            self.dirty = True
            self.suffix = {"ocr": "ocred", "rotate": "deskewed", "clear": "ocr_removed",
                           "normalize": "rotation_normalized"}[str(action)]
            if action == "clear":
                self.layer_policy = None
                self._enabled()
                self.panel.setCurrentIndex(self._normal_tab)
            elif action == "ocr" and message["count"]:
                self._normal_tab = self.panel.currentIndex()
                self.layer_policy = "keep"
            if action in ("clear", "rotate"):
                self.results.clear()
            self.setWindowTitle(f"* PDF OCR - {self.source.name}" if self.source else "PDF OCR")
            # Keep the input for an immediate comparison on the active page.
            # Subsequent edits must never replace it with an intermediate draft.
            before = self.cache.get(-self.current_page if previous else self.current_page)
            self.cache.clear()
            if before is not None:
                source_frame = _before_preview(before)
                if source_frame is not None:
                    self.cache.put(-self.current_page, (source_frame, before[1], (), {}))
            self._update_statuses()
            self.go_page(self.current_page)
            if action == "clear":
                title = "OCR layer cleared"
                summary = "The hidden text was removed. You can run OCR again."
            elif action == "normalize":
                title = "Rotation normalized"
                summary = f"Set page rotation to 0° on {message['normalized']} pages."
            elif action == "rotate":
                title = "Deskew complete"
                summary = f"Deskewed {message['corrected']} of {message['pages']} included pages."
            else:
                title = "OCR complete"
                summary = f"Processed {message['pages']} pages. Placed {message['count']} text anchors."
                if self.settings.deskew:
                    summary += f" Deskewed {message['corrected']} pages."
            if message.get("object_fallbacks"):
                summary += f" Used object rotation on {message['object_fallbacks']} pages to preserve the scan format."
            self.status.setText(f"{summary} Ready to save.")
            self._enabled()
            show_pdf_completion(self, title, f"{summary}\n\nSelect Save PDF… to choose a destination.")
        elif kind == "exported":
            self.dirty = False
            if self.source:
                self.setWindowTitle(f"PDF OCR - {self.source.name}")
            self._show_cached()
            self.status.setText(f"Saved: {message['path']}")
            show_pdf_output(self, Path(str(message["path"])))
            if message.get("source_replaced"):
                self.open_path(Path(str(message["path"])))
        elif kind == "unchanged":
            if not self._show_cached():
                self.timer.start()
            self.status.setText(str(message["message"]))
            show_pdf_completion(self, "No changes needed", str(message["message"]))
        elif kind == "cancelled":
            self._show_cached()
            self.status.setText("Stopped. Completed OCR results remain available.")
        elif kind == "error":
            text = str(message.get("message", "Operation failed."))
            self.status.setText(text)
            if message.get("code") == "password" and self._request.get("operation") == "inspect":
                password = ask_pdf_password(self, retry=bool(self._request.get("password")))
                if password is not None:
                    self._start({**self._request, "password": password})
            else:
                QtWidgets.QMessageBox.warning(self, "PDF OCR", text)
        self._enabled()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        """Wait for active work and release the worker before releasing shared pixels."""
        if self.runner.busy:
            self.status.setText("Stop the task or wait for it to finish before closing.")
            event.ignore()
            return
        if not self._can_discard():
            event.ignore()
            return
        self.timer.stop()
        self._preferences()
        self.runner.shutdown()
        self.preview_buffer.close()
        self._reset()
        event.accept()


def main(entry: Path) -> int:
    """Check dependencies before opening a Fusion GUI with native high-DPI support."""
    import pymupdf
    import fontTools
    import rapidocr
    import onnxruntime

    System.enable_dpi_awareness()
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    assert isinstance(application, QtWidgets.QApplication)
    configure_qt_application(application)
    window = OcrWindow(entry)
    window.show()
    return application.exec()
