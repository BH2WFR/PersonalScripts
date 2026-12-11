"""Create-page interaction for the shared link batch operations."""

import glob
import os
from typing import TYPE_CHECKING

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

from gui_tasks import Job, Rows
from link_creation import (
    DIRECTORY_LINK_TYPES, FILE_LINK_TYPES, CreationMode, CreationResult, LinkSources, TargetPathMode,
    classify_sources, directory_sources, target_path_modes, valid_link_name,
)
from link_jobs import create_batch
from link_inspection import LinkType
from utils.paths import Paths
from utils.qt_clipboard import read_clipboard_paths
from utils.qt_styles import set_button_style

if TYPE_CHECKING:
    from app import MainWindow


TYPE_LABELS = {
    LinkType.SYMLINK: "Symbolic link", LinkType.SYMLINKD: "Directory symbolic link",
    LinkType.HARDLINK: "Hard link", LinkType.JUNCTION: "Junction",
}
PATH_LABELS = {
    TargetPathMode.ABSOLUTE: "Absolute", TargetPathMode.RELATIVE: "Relative to link directory",
    TargetPathMode.WIN_DRIVE_ROOT: "Relative to drive root",
}


class CreatePage:
    def __init__(self, window: "MainWindow") -> None:
        self.owner = window
        self.ui = ui = window.ui
        self.prepared = LinkSources()
        self.named_sources: tuple[str | None, str | None] = (None, None)
        self.results = Rows(ui.creationResults, ("Result", "Link path", "Details"))
        header = ui.creationResults.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(1, W.QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, W.QHeaderView.ResizeMode.Stretch)
        ui.mode.addItem("Link sources directly", CreationMode.DIRECT)
        ui.mode.addItem("Link immediate contents", CreationMode.FLAT)
        ui.mode.addItem("Recursively mirror directory", CreationMode.RECURSIVE)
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
        set_button_style(ui.create, "blue")
        ui.pastePaths.setToolTip("Import files, folders or path text from the clipboard.")
        for view in (ui.fileList, ui.folderList):
            view.setToolTip("Drop files and folders together on either list.")
            view.pathsDropped.connect(self.add)
            view.pasteRequested.connect(self.paste)
            view.removalRequested.connect(self.remove)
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
            self.add(text.splitlines(), patterns=True)

    def paste(self) -> None:
        text, native = read_clipboard_paths(parse_text_paths=False)
        if native:
            self.add(native)
        elif text.strip():
            self.add(text.splitlines(), patterns=True)
        else:
            self.owner.warn("The clipboard contains no file paths.")

    def add(self, paths: list[str], *, patterns: bool = False) -> None:
        if not paths:
            return

        def collect(job: Job) -> LinkSources:
            inputs = []
            for path in paths:
                if job.isInterruptionRequested():
                    break
                if patterns:
                    path = Paths.resolve_vars(path.strip().strip("'\""))
                    if not path:
                        continue
                    if glob.has_magic(path) and not os.path.lexists(path):
                        inputs.extend(sorted(glob.glob(path)) or [path])
                        continue
                inputs.append(path)
            return classify_sources(inputs, cancelled=job.isInterruptionRequested)

        def loaded(sources: LinkSources) -> None:
            self.ui.fileList.items.append_paths(sources.files)
            self.ui.folderList.items.append_paths(sources.directories)
            self.prepare()
            if sources.skipped:
                self.owner.warn(f"Skipped {len(sources.skipped)} missing or special path(s).", "\n".join(sources.skipped))

        self.owner.start_job("Reading sources…", collect, loaded)

    def remove(self) -> None:
        self.ui.fileList.remove_selected()
        self.ui.folderList.remove_selected()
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
        if sources.directories:
            folder_type = DIRECTORY_LINK_TYPES[0] if self.mode() is CreationMode.RECURSIVE else self.ui.folderType.currentData()
        return self.ui.fileType.currentData() if sources.files else None, folder_type

    def update_types(self) -> None:
        combo = self.ui.pathMode
        previous = combo.currentData()
        modes = target_path_modes(*self.types())
        combo.clear()
        for mode in modes:
            combo.addItem(PATH_LABELS[mode], mode)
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
                   f"Directory mode: {self.ui.mode.currentText()}\nTarget path: {PATH_LABELS[path_mode]}")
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
            failed = set()
            skipped = 0
            for r in results:
                status = "Failed" if r.error else "Skipped" if r.skipped else "Created"
                rows.append((status, r.path, "\n".join(filter(None, (r.warning, r.error)))))
                if r.error or r.skipped:
                    failed.add(r.source)
                skipped += int(r.skipped)
            self.results.replace(rows)
            if (failed or len(results) < total) and mode is CreationMode.DIRECT:
                completed = {r.source for r in results if not r.error and not r.skipped}
                for view in (self.ui.fileList, self.ui.folderList):
                    view.items.remove_rows(i for i, path in enumerate(view.items.paths) if path in completed)
                self.prepare()
            self.owner.status(f"Creation complete. Created: {len(results) - len(failed)}. Skipped: {skipped}. Failed: {len(failed) - skipped}.")
            if open_output:
                G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(destination))

        self.owner.start_job("Creating links…", work, done, keep_partial=True)
