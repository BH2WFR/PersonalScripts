"""Create links from one file, one directory or its contents."""

import os
from typing import TYPE_CHECKING

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

from create_view import TYPE_LABELS, CreationResults, set_target_modes, start_creation
from link_creation import (DIRECTORY_LINK_TYPES, FILE_LINK_TYPES, CreationMode, CreationResult, LinkSources,
                           classify_sources, directory_sources, valid_link_name)
from link_inspection import LinkType
from ui_single_page import Ui_SinglePage
from utils.qt_button_icons import ButtonIcon
from utils.qt_clipboard import read_clipboard_path_input
from utils.qt_file_drops import FileDropTarget
from utils.qt_styles import set_button_style

if TYPE_CHECKING:
    from app import MainWindow


class SinglePage(W.QWidget):
    """Keep one source and its link settings independent of the batch page."""

    def __init__(self, window: "MainWindow") -> None:
        super().__init__(window)
        self.owner = window
        self.ui = ui = Ui_SinglePage()
        ui.setupUi(self)
        self.sources = LinkSources()
        self.prepared = self.sources
        self.directory_mode = CreationMode.DIRECT
        self.results = CreationResults(ui.creationResults)
        ui.mode.addItem("Link the folder itself", CreationMode.DIRECT)
        ui.mode.addItem("Link immediate contents", CreationMode.FLAT)
        ui.mode.addItem("Recursively mirror directory", CreationMode.RECURSIVE)
        ui.mode.currentIndexChanged.connect(self.change_mode)
        for combo, kinds in ((ui.linkType, FILE_LINK_TYPES), (ui.folderType, DIRECTORY_LINK_TYPES)):
            for kind in kinds:
                combo.addItem(TYPE_LABELS[kind], kind)
            combo.currentIndexChanged.connect(self.update_types)
        self.drop = FileDropTarget(ui.source, lambda paths: self.select_source(paths[0]),
                                   accepts=lambda paths: len(paths) == 1, all_local=True)
        ui.chooseFile.clicked.connect(self.browse_file)
        ui.chooseFolder.clicked.connect(self.browse_folder)
        ui.paste.clicked.connect(self.paste)
        ui.destination.edit.textChanged.connect(self.update_create)
        ui.linkName.textChanged.connect(self.update_create)
        ui.pathMode.currentIndexChanged.connect(ui.result.clear)
        ui.create.clicked.connect(self.create)
        icons = W.QStyle.StandardPixmap
        ui.chooseFile.setIcon(self.style().standardIcon(icons.SP_FileIcon))
        ui.chooseFolder.setIcon(self.style().standardIcon(icons.SP_DirOpenIcon))
        ButtonIcon.PASTE.apply_to(ui.paste)
        set_button_style(ui.create, "blue")
        self.use_sources(CreationMode.DIRECT, self.sources)

    def browse_file(self) -> None:
        path, _ = W.QFileDialog.getOpenFileName(self, "Select source file",
                                                options=W.QFileDialog.Option.DontResolveSymlinks)
        if path:
            self.select_source(path)

    def browse_folder(self) -> None:
        path = W.QFileDialog.getExistingDirectory(
            self, "Select source folder", options=W.QFileDialog.Option.ShowDirsOnly | W.QFileDialog.Option.DontResolveSymlinks)
        if path:
            self.select_source(path)

    def paste(self) -> None:
        selection = read_clipboard_path_input(allow_relative=True)
        if len(selection.paths) == 1:
            self.select_source(selection.paths[0])
        else:
            self.owner.warn("Paste exactly one file or folder.")

    def select_source(self, path: str) -> None:
        """Accept one ordinary file or folder and offer its supported link types."""
        def loaded(sources: LinkSources) -> None:
            if sources.skipped:
                self.owner.warn("Choose an existing regular file or folder.", path)
                return
            self.sources = sources
            source, = sources.files or sources.directories
            ui = self.ui
            if source != ui.source.text():
                ui.linkName.clear()
            ui.source.setText(source)
            ui.linkName.setPlaceholderText(os.path.basename(source) or "Enter a link name")
            self.use_sources(CreationMode.DIRECT, sources)

        self.owner.start_job("Reading source…", lambda _: classify_sources([os.path.expanduser(path)]), loaded)

    def change_mode(self) -> None:
        """Preview folder contents in a worker before committing the selected mode."""
        ui = self.ui
        mode = CreationMode(ui.mode.currentData())
        if mode is CreationMode.DIRECT:
            self.use_sources(mode, self.sources)
            return
        with C.QSignalBlocker(ui.mode):
            ui.mode.setCurrentIndex(ui.mode.findData(self.directory_mode))
        folder = ui.source.text()
        self.owner.start_job("Reading directory contents…", lambda job: directory_sources(
            folder, mode, cancelled=job.isInterruptionRequested), lambda sources: self.use_sources(mode, sources))

    def use_sources(self, mode: CreationMode, sources: LinkSources) -> None:
        ui = self.ui
        self.directory_mode, self.prepared = mode, sources
        with C.QSignalBlocker(ui.mode):
            ui.mode.setCurrentIndex(ui.mode.findData(mode))
        ui.mode.setEnabled(bool(self.sources.directories))
        direct = mode is CreationMode.DIRECT
        ui.linkName.setEnabled(direct)
        ui.nameLabel.setEnabled(direct)
        ui.create.setText("Create link…" if direct else "Create links…")
        icons = W.QStyle.StandardPixmap
        ui.create.setIcon(self.style().standardIcon(
            icons.SP_DirLinkIcon if direct and self.sources.directories else icons.SP_FileLinkIcon))
        ui.typeLabel.setText("Link type" if direct else "File link type")
        show_file_type = not direct or not self.sources.directories
        ui.typeLabel.setVisible(show_file_type)
        ui.linkType.setVisible(show_file_type)
        ui.linkType.setEnabled(bool(sources.files))
        show_folder_type = bool(self.sources.directories) and mode is not CreationMode.RECURSIVE
        ui.folderTypeLabel.setVisible(show_folder_type)
        ui.folderType.setVisible(show_folder_type)
        ui.folderType.setEnabled(show_folder_type and bool(sources.directories) and len(DIRECTORY_LINK_TYPES) > 1)
        ui.creationResults.setVisible(not direct)
        self.results.replace([])
        self.update_types()
        if not direct:
            self.owner.status(f"Directory contents: {len(sources.files)} files, {len(sources.directories)} folders.")
            if sources.skipped:
                self.owner.warn(f"Skipped {len(sources.skipped)} special path(s).", "\n".join(sources.skipped))

    def types(self) -> tuple[LinkType | None, LinkType | None]:
        link_folders = bool(self.prepared.directories) and self.directory_mode is not CreationMode.RECURSIVE
        return (self.ui.linkType.currentData() if self.prepared.files else None,
                self.ui.folderType.currentData() if link_folders else None)

    def update_types(self) -> None:
        set_target_modes(self.ui.pathMode, *self.types())
        self.update_create()

    def update_create(self) -> None:
        ui = self.ui
        ui.result.clear()
        ready = self.prepared.files or self.prepared.directories or self.prepared.mirror_root
        ui.create.setEnabled(bool(ready and ui.destination.path()))

    def create(self) -> None:
        ui = self.ui
        source = ui.source.text()
        name = ui.linkName.text().strip() or os.path.basename(source)
        direct = self.directory_mode is CreationMode.DIRECT
        if direct and not valid_link_name(name):
            self.owner.warn(f"Invalid link name: {name!r}. Enter a single valid filename.")
            return
        destination = os.path.abspath(ui.destination.path())
        output = os.path.join(destination, name)
        file_type, folder_type = self.types()
        mode = ui.pathMode.currentData()
        if direct:
            kind = self.ui.linkType.currentData() if self.sources.files else self.ui.folderType.currentData()
            summary = f"Create {TYPE_LABELS[kind].lower()}?\n\nLink: {output}\nTarget: {source}"
        else:
            summary = (f"{ui.mode.currentText()}?\n\nSource: {source}\nDestination: {destination}"
                       f"\nFiles: {len(self.prepared.files)}\nFolders: {len(self.prepared.directories)}")
        if not self.owner.confirm(summary):
            return
        open_output = ui.openOutput.isChecked()

        def done(results: list[CreationResult]) -> None:
            if not direct:
                created, skipped, failed = self.results.display(results)
                ui.result.setText(f"Links created: {created}. Skipped: {skipped}. Failed: {failed}.")
                if open_output and os.path.isdir(destination):
                    G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(destination))
            elif results:
                result, = results
                if result.error:
                    self.owner.warn(f"Could not create link: {output}", result.error)
                    return
                status = "Skipped" if result.skipped else "Created"
                ui.result.setText("\n".join(filter(None, (f"{status}: {result.path}", result.warning))))
                if open_output and not result.skipped:
                    G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(destination))

        ui.result.clear()
        start_creation(self.owner, self.prepared, destination, file_type, folder_type, mode,
                       {source: name} if direct else {}, done)
