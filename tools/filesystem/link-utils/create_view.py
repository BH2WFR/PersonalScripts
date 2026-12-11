"""Create-page interaction for the shared link batch operations."""

import os
from functools import partial
from itertools import islice
from typing import TYPE_CHECKING

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

from gui_tasks import Job, Rows
from link_creation import (
    DIRECTORY_LINK_TYPES, FILE_LINK_TYPES, TARGET_PATH_LABELS, CreationMode, CreationResult, LinkSources,
    classify_sources, directory_sources, target_path_modes, valid_link_name,
)
from link_jobs import create_batch
from link_inspection import LinkType
from utils.paths import Paths
from utils.qt_clipboard import copied_paths_from_text, read_clipboard_path_input
from utils.qt_styles import on_theme_change, set_button_style, theme_text_color

if TYPE_CHECKING:
    from app import MainWindow
    from filesystem_widgets.paths import PathList


TYPE_LABELS = {
    LinkType.SYMLINK: "Symbolic link", LinkType.SYMLINKD: "Directory symbolic link",
    LinkType.HARDLINK: "Hard link", LinkType.JUNCTION: "Junction",
}


RELATIVE_PREFIX = "Relative:"
type _SourceKeys = tuple[list[tuple[str, str]], list[tuple[str, str]]]


def _source_keys(sources: LinkSources, job: Job) -> _SourceKeys:
    """Resolve comparison keys off the GUI thread only when filtering is enabled."""
    return (Paths.entry_comparison_keys(sources.files, cancelled=job.isInterruptionRequested),
            Paths.entry_comparison_keys(sources.directories, cancelled=job.isInterruptionRequested))


class CreationResultDelegate(W.QStyledItemDelegate):
    """Color creation outcomes and emphasize the prefix of a relative target."""

    def initStyleOption(self, option: W.QStyleOptionViewItem, index: C.QModelIndex | C.QPersistentModelIndex) -> None:
        super().initStyleOption(option, index)
        state = W.QStyle.StateFlag
        if index.column() != 0 or option.state & state.State_Selected or not option.state & state.State_Enabled:
            return
        if option.text == "Failed":
            option.font.setBold(True)
            option.fontMetrics = G.QFontMetrics(option.font)
            option.palette.setColor(G.QPalette.ColorRole.Text, theme_text_color("red", option.widget))
        elif option.text == "Created":
            option.palette.setColor(G.QPalette.ColorRole.Text, theme_text_color("green", option.widget))

    def paint(self, painter: G.QPainter, option: W.QStyleOptionViewItem,
              index: C.QModelIndex | C.QPersistentModelIndex) -> None:
        state = W.QStyle.StateFlag
        if (index.column() != 2 or option.state & state.State_Selected or not option.state & state.State_Enabled
                or not str(index.data()).startswith(RELATIVE_PREFIX + " ")):
            super().paint(painter, option, index)
            return
        cell = W.QStyleOptionViewItem(option)
        self.initStyleOption(cell, index)
        style = cell.widget.style() if cell.widget else W.QApplication.style()
        rect = style.subElementRect(W.QStyle.SubElement.SE_ItemViewItemText, cell, cell.widget)
        margin = style.pixelMetric(W.QStyle.PixelMetric.PM_FocusFrameHMargin, cell, cell.widget) + 1
        rect.adjust(margin, 0, -margin, 0)
        text = cell.text.replace("\n", "  ·  ")
        cell.text = ""
        style.drawControl(W.QStyle.ControlElement.CE_ItemViewItem, cell, painter, cell.widget)
        painter.save()
        painter.setClipRect(rect, C.Qt.ClipOperation.IntersectClip)
        bold = G.QFont(cell.font)
        bold.setBold(True)
        painter.setFont(bold)
        painter.setPen(theme_text_color("blue", cell.widget))
        alignment = C.Qt.AlignmentFlag.AlignLeft | C.Qt.AlignmentFlag.AlignVCenter
        painter.drawText(rect, alignment, RELATIVE_PREFIX)
        rect.setLeft(rect.left() + G.QFontMetrics(bold).horizontalAdvance(RELATIVE_PREFIX))
        painter.setFont(cell.font)
        painter.setPen(cell.palette.color(G.QPalette.ColorRole.Text))
        suffix = cell.fontMetrics.elidedText(text[len(RELATIVE_PREFIX):], cell.textElideMode, max(0, rect.width()))
        painter.drawText(rect, alignment, suffix)
        painter.restore()


class CreatePage:
    def __init__(self, window: "MainWindow") -> None:
        self.owner = window
        self.ui = ui = window.ui
        self.prepared = LinkSources()
        self.named_sources: tuple[str | None, str | None] = (None, None)
        self.results = Rows(ui.creationResults, ("Result", "Link path", "Details"))
        ui.creationResults.setItemDelegate(CreationResultDelegate(ui.creationResults))
        on_theme_change(ui.creationResults, ui.creationResults.viewport().update)
        header = ui.creationResults.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(1, W.QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, W.QHeaderView.ResizeMode.Stretch)
        ui.mode.addItem("Link sources directly", CreationMode.DIRECT)
        ui.mode.addItem("Link immediate contents", CreationMode.FLAT)
        ui.mode.addItem("Recursively mirror directory", CreationMode.RECURSIVE)
        ui.modeLabel.setToolTip("With one source folder, link the folder itself, its immediate contents, or a recursive mirror.")
        ui.mode.setToolTip(ui.modeLabel.toolTip())
        ui.folderType.setVisible(len(DIRECTORY_LINK_TYPES) > 1)
        ui.folderTypeLabel.setVisible(len(DIRECTORY_LINK_TYPES) > 1)
        for combo, types in ((ui.folderType, DIRECTORY_LINK_TYPES), (ui.fileType, FILE_LINK_TYPES)):
            for kind in types:
                combo.addItem(TYPE_LABELS[kind], kind)
            combo.currentIndexChanged.connect(self.update_types)
        ui.addFiles.clicked.connect(self.browse_files)
        ui.addFolders.clicked.connect(self.browse_folder)
        ui.enterPaths.clicked.connect(self.enter_paths)
        ui.pastePaths.clicked.connect(self.paste)
        ui.removeSources.clicked.connect(self.remove)
        ui.deduplicateSources.toggled.connect(self.toggle_deduplication)
        set_button_style(ui.create, "blue")
        ui.pastePaths.setToolTip("Import files, folders or path text from the clipboard.")
        for view in (ui.fileList, ui.folderList):
            view.setToolTip("Drop files and folders together on either list.")
            view.pathsDropped.connect(self.add)
            view.pasteRequested.connect(self.paste)
            view.removalRequested.connect(self.remove)
            view.setContextMenuPolicy(C.Qt.ContextMenuPolicy.CustomContextMenu)
            view.customContextMenuRequested.connect(partial(self.source_menu, view))
        ui.mode.currentIndexChanged.connect(self.prepare)
        ui.destination.edit.textChanged.connect(self.update_create)
        ui.create.clicked.connect(self.create)
        self.prepare()

    def browse_files(self) -> None:
        paths, _ = W.QFileDialog.getOpenFileNames(self.owner, "Add source files",
                                                  options=W.QFileDialog.Option.DontResolveSymlinks)
        self.add(paths)

    def browse_folder(self) -> None:
        folder = W.QFileDialog.getExistingDirectory(
            self.owner, "Add source folder",
            options=W.QFileDialog.Option.ShowDirsOnly | W.QFileDialog.Option.DontResolveSymlinks,
        )
        if folder:
            self.add([folder])

    def enter_paths(self) -> None:
        text, ok = W.QInputDialog.getMultiLineText(
            self.owner, "Add source paths", "One path per line (wildcards supported):"
        )
        if ok:
            self.add(copied_paths_from_text(text, allow_relative=True), patterns=True)

    def paste(self) -> None:
        selection = read_clipboard_path_input(allow_relative=True)
        if selection.paths:
            self.add(selection.paths, patterns=selection.from_text)
        else:
            self.owner.warn("The clipboard contains no file paths.")

    def toggle_deduplication(self, enabled: bool) -> None:
        """Index current sources once on enable and release the index on disable."""
        ui = self.ui
        files, folders = ui.fileList.items, ui.folderList.items
        if not enabled:
            files.clear_comparison_keys()
            folders.clear_comparison_keys()
            return
        if not (files.paths or folders.paths):
            return
        # Commit the switch only after both lists have been indexed successfully.
        with C.QSignalBlocker(ui.deduplicateSources):
            ui.deduplicateSources.setChecked(False)
        sources = LinkSources(files=files.paths, directories=folders.paths)

        def indexed(keys: _SourceKeys) -> None:
            files.apply_unique_paths(keys[0], existing=True)
            folders.apply_unique_paths(keys[1], existing=True)
            with C.QSignalBlocker(ui.deduplicateSources):
                ui.deduplicateSources.setChecked(True)
            self.prepare()

        self.owner.start_job("Checking existing sources…", lambda job: _source_keys(sources, job), indexed)

    def add(self, paths: list[str], *, patterns: bool = False) -> None:
        if not paths:
            return
        deduplicate = self.ui.deduplicateSources.isChecked()

        def collect(job: Job) -> tuple[LinkSources, _SourceKeys | None]:
            inputs = Paths.expand_input_patterns(paths) if patterns else paths
            sources = classify_sources(inputs, cancelled=job.isInterruptionRequested)
            return sources, _source_keys(sources, job) if deduplicate else None

        def loaded(result: tuple[LinkSources, _SourceKeys | None]) -> None:
            sources, keys = result
            files, folders = self.ui.fileList.items, self.ui.folderList.items
            if keys is None:
                files.append_paths(sources.files)
                folders.append_paths(sources.directories)
            else:
                files.apply_unique_paths(keys[0])
                folders.apply_unique_paths(keys[1])
            self.prepare()
            if sources.skipped:
                self.owner.warn(f"Skipped {len(sources.skipped)} missing or special path(s).", "\n".join(sources.skipped))

        self.owner.start_job("Reading sources…", collect, loaded)

    def remove(self) -> None:
        self.ui.fileList.remove_selected()
        self.ui.folderList.remove_selected()
        self.prepare()

    def source_menu(self, view: "PathList", position: C.QPoint) -> None:
        """Select or remove entries in the source list where the menu was opened."""
        if not view.items.rowCount():
            return
        index = view.indexAt(position)
        selection = view.selectionModel()
        if index.isValid() and not selection.isSelected(index):
            selection.setCurrentIndex(index, C.QItemSelectionModel.SelectionFlag.ClearAndSelect)
        menu = W.QMenu()
        select_all = menu.addAction("Select all")
        remove = menu.addAction("Remove selected from list")
        remove.setEnabled(selection.hasSelection())
        chosen = menu.exec(view.viewport().mapToGlobal(position))
        if chosen is select_all:
            view.selectAll()
        elif chosen is remove:
            view.remove_selected()
            self.prepare()

    def mode(self) -> CreationMode:
        return CreationMode(self.ui.mode.currentData())

    def prepare(self) -> None:
        ui = self.ui
        files, folders = ui.fileList.items.paths, ui.folderList.items.paths
        single_folder = len(folders) == 1 and not files
        if not single_folder:
            with C.QSignalBlocker(ui.mode):
                ui.mode.setCurrentIndex(0)
        ui.mode.setEnabled(single_folder)
        ui.folderGroup.setTitle(f"Source folders ({len(folders)})")
        ui.fileGroup.setTitle(f"Source files ({len(files)})")
        mode = self.mode()
        if mode is CreationMode.DIRECT:
            self.use_sources(LinkSources(files=files, directories=folders))
        else:
            folder = folders[0]
            self.use_sources(LinkSources())
            self.owner.start_job("Reading directory contents…", lambda job: directory_sources(
                folder, mode, cancelled=job.isInterruptionRequested), self.use_sources)

    def use_sources(self, sources: LinkSources) -> None:
        self.prepared = sources
        ui = self.ui
        recursive = self.mode() is CreationMode.RECURSIVE
        names = (sources.directories[0] if len(sources.directories) == 1 and not recursive else None,
                 sources.files[0] if len(sources.files) == 1 and not recursive else None)
        for edit, path, previous in zip((ui.folderName, ui.fileName), names, self.named_sources):
            if path != previous:
                edit.clear()
            edit.setPlaceholderText(os.path.basename(path) if path else "Use source name")
            edit.setEnabled(path is not None)
        self.named_sources = names
        ui.folderType.setEnabled(bool(sources.directories) and not recursive and len(DIRECTORY_LINK_TYPES) > 1)
        ui.fileType.setEnabled(bool(sources.files))
        self.update_types()
        if self.mode() is not CreationMode.DIRECT:
            self.owner.status(f"Directory contents: {len(sources.files)} files, {len(sources.directories)} folders.")
            if sources.skipped:
                self.owner.warn(f"Skipped {len(sources.skipped)} special path(s).", "\n".join(sources.skipped))

    def types(self) -> tuple[LinkType | None, LinkType | None]:
        sources = self.prepared
        folder_type = None
        if sources.directories and self.mode() is not CreationMode.RECURSIVE:
            folder_type = self.ui.folderType.currentData()
        return self.ui.fileType.currentData() if sources.files else None, folder_type

    def update_types(self) -> None:
        combo = self.ui.pathMode
        previous = combo.currentData()
        file_type, folder_type = self.types()
        modes = target_path_modes(file_type, folder_type)
        applies_to = []
        if file_type is LinkType.SYMLINK:
            applies_to.append("files")
        if folder_type in (LinkType.SYMLINK, LinkType.SYMLINKD):
            applies_to.append("folders")
        caption = f"Target path ({' and '.join(applies_to)})" if applies_to else "Symlink target path"
        self.ui.pathModeLabel.setText(caption)
        combo.clear()
        for mode in modes:
            combo.addItem(TARGET_PATH_LABELS[mode], mode)
        if previous in modes:
            combo.setCurrentIndex(modes.index(previous))
        combo.setEnabled(len(modes) > 1)
        self.update_create()

    def update_create(self) -> None:
        self.ui.create.setEnabled(bool((self.prepared.files or self.prepared.directories) and self.ui.destination.path()))

    def create(self) -> None:
        sources = self.prepared
        destination = self.ui.destination.path()
        if not destination or not (sources.files or sources.directories):
            return
        destination = os.path.abspath(destination)
        file_type, folder_type = self.types()
        mode = self.mode()
        path_mode = self.ui.pathMode.currentData()
        names = {path: edit.text().strip() for path, edit in
                 zip(self.named_sources, (self.ui.folderName, self.ui.fileName)) if path and edit.text().strip()}
        for name in names.values():
            if not valid_link_name(name):
                self.owner.warn(f"Invalid link name: {name!r}. Enter a single valid filename.")
                return
        folder_style = TYPE_LABELS[folder_type] if folder_type else ""
        if mode is CreationMode.RECURSIVE:
            folder_style = "real directories"
        summary = (f"Create links in {destination}?\n\n"
                   f"Files: {len(sources.files)}  {TYPE_LABELS[file_type] if file_type else ''}\n"
                   f"Folders: {len(sources.directories)}  {folder_style}\n"
                   f"Directory mode: {self.ui.mode.currentText()}")
        if self.ui.pathMode.isEnabled():
            summary += f"\n{self.ui.pathModeLabel.text()}: {TARGET_PATH_LABELS[path_mode]}"
        if names:
            summary += "\n" + "\n".join(f"{os.path.basename(path)} → {name}" for path, name in names.items())
        if not self.owner.confirm(summary):
            return
        total = len(sources.files) + (0 if mode is CreationMode.RECURSIVE else len(sources.directories))
        open_output = self.ui.openOutput.isChecked()
        administrator = self.owner.admin_tasks.isChecked()

        def work(job: Job) -> list[CreationResult]:
            if administrator:
                from admin_worker import run_admin
                batch = {"files": sources.files, "directories": sources.directories, "mirror_root": sources.mirror_root}
                rows = run_admin({"action": "create", "sources": batch, "destination": destination,
                                  "file_type": file_type.name if file_type else None,
                                  "folder_type": folder_type.name if folder_type else None,
                                  "path_mode": path_mode.name, "names": names}, job)
                return [CreationResult(**row) for row in rows]
            return create_batch(job, sources, destination, file_type, folder_type, path_mode, names)

        def done(results: list[CreationResult]) -> None:
            rows = []
            failed = 0
            skipped = 0
            for r in results:
                status = "Failed" if r.error else "Skipped" if r.skipped else "Created"
                target = f"{RELATIVE_PREFIX} {r.relative_target}" if r.relative_target else ""
                rows.append((status, r.path, "\n".join(filter(None, (target, r.warning, r.error)))))
                failed += bool(r.error)
                skipped += int(r.skipped)
            self.results.replace(rows)
            created = len(results) - failed - skipped
            if created < total and mode is CreationMode.DIRECT:
                # Direct creation yields one result per row, files before folders.
                outcomes = iter(results)
                for view in (self.ui.fileList, self.ui.folderList):
                    batch = islice(outcomes, len(view.items.paths))
                    view.items.remove_rows(i for i, result in enumerate(batch) if not result.error and not result.skipped)
                self.prepare()
            self.owner.status(f"Creation complete. Created: {created}. Skipped: {skipped}. Failed: {failed}.")
            if open_output:
                G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(destination))

        self.owner.start_job("Creating links…", work, done, keep_partial=True)
