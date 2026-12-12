"""Scan results, target selection and link repairs."""

import os
import subprocess
from dataclasses import replace
from html import escape
from typing import TYPE_CHECKING

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

from gui_tasks import Job, Rows
from link_inspection import LinkInfo, LinkType, ScanCounts, absolute_link_path
from link_jobs import Change, LinkAction, change_batch, scan_batch
from retarget_dialog import RetargetDialog
from ui_scan_page import Ui_ScanPage
from utils.qt_button_icons import ButtonIcon
from utils.qt_styles import on_theme_change, set_button_style, theme_text_color
from utils.system import System
from utils.gui_colors import TextColor

if TYPE_CHECKING:
    from app import MainWindow


REPAIRABLE = "auto-repairable"
TYPE_COLORS: dict[str, TextColor] = {
    LinkType.HARDLINK.name: "magenta",
    LinkType.SYMLINKD.name: "green",
    LinkType.JUNCTION.name: "blue",
}


def describe(link: LinkInfo, status: str = "") -> tuple[str, ...]:
    """Format a scan row while retaining the original link record for operations."""
    if not status:
        if link.link_cycle:
            status = "Broken (link cycle)"
        elif link.auto_repairable:
            mismatch = "directory link to file" if link.directory_link_to_file else "file link to directory"
            status = f"Broken ({mismatch}, {REPAIRABLE})"
        else:
            status = "Broken" if link.broken else "Found"
    return (link.path, link.kind.name, link.target, str(link.hardlink_count) if link.kind is LinkType.HARDLINK else "", status)


class ScanResultDelegate(W.QStyledItemDelegate):
    """Color link types, targets and statuses using the current window theme."""

    def initStyleOption(self, option: W.QStyleOptionViewItem, index: C.QModelIndex | C.QPersistentModelIndex) -> None:
        super().initStyleOption(option, index)
        column = index.column()
        color: TextColor | None = None
        if column == 1:
            color = TYPE_COLORS.get(option.text)
        elif column == 4 and option.text.startswith("Broken"):
            option.font.setBold(True)
            option.fontMetrics = G.QFontMetrics(option.font)
            color = "orange" if REPAIRABLE in option.text else "red"
        elif column == 2 and option.text:
            status = index.sibling(index.row(), 4).data()
            if REPAIRABLE in status:
                color = "orange"
            elif status.startswith("Broken"):
                color = "red"
            elif status != "Removed" and not os.path.isabs(option.text):
                color = "blue"
        state = W.QStyle.StateFlag
        if color and option.state & state.State_Enabled and not option.state & state.State_Selected:
            option.palette.setColor(G.QPalette.ColorRole.Text, theme_text_color(color, option.widget))


def destination_path(path: str, stored: str) -> str:
    """Resolve a stored target relative to its link for copying or revealing it."""
    if not stored:
        return ""
    joined = os.path.join(os.path.dirname(path), stored)
    if os.name == "posix" and ".." in joined.split("/"):
        # A parent step after a symlink uses its physical parent. Keep the
        # final entry itself so a file manager can select a target that is a link.
        parent, name = os.path.split(joined)
        joined = os.path.join(os.path.realpath(parent), name)
    return absolute_link_path(joined)


class ScanPage(W.QWidget):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__(window)
        self.owner = window
        self.ui = ui = Ui_ScanPage()
        ui.setupUi(self)
        self.table = Rows(ui.results, ("Link path", "Type", "Stored target", "Link count", "Status"))
        self.proxy = C.QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.table)
        self.proxy.setFilterKeyColumn(4)
        ui.results.setModel(self.proxy)
        for column in (1, 2, 4):
            ui.results.setItemDelegateForColumn(column, ScanResultDelegate(ui.results))
        on_theme_change(ui.results, ui.results.viewport().update)
        ui.results.setContextMenuPolicy(C.Qt.ContextMenuPolicy.CustomContextMenu)
        ui.results.customContextMenuRequested.connect(self.show_menu)
        header = ui.results.horizontalHeader()
        header.setStretchLastSection(False)
        header.setResizeContentsPrecision(32)
        header.setSectionResizeMode(W.QHeaderView.ResizeMode.Interactive)
        self.columns_fitted = False
        self.resize_timer = C.QTimer(self)
        self.resize_timer.setSingleShot(True)
        self.resize_timer.timeout.connect(self.fit_columns)
        ui.results.installEventFilter(self)
        ui.filter.addItem("All links", "")
        ui.filter.addItem("Broken targets", "Broken")
        if os.name == "nt":
            ui.filter.addItem("Automatically repairable", REPAIRABLE)
        self.links: dict[str, tuple[int, LinkInfo]] = {}
        self.broken: dict[str, LinkInfo] = {}
        self.repairable: dict[str, LinkInfo] = {}
        self.hardlink_paths: dict[tuple[int, int], set[str]] = {}
        self.file_manager_available = False
        set_button_style(ui.scan, "blue")
        ButtonIcon.FIND.apply_to(ui.scan)
        delete_icon = self.style().standardIcon(W.QStyle.StandardPixmap.SP_TrashIcon)
        ui.removeBroken.setIcon(delete_icon)
        ui.deleteAll.setIcon(delete_icon)
        set_button_style(ui.repair, "green", tone="light")
        set_button_style(ui.removeBroken, "red", tone="light")
        set_button_style(ui.deleteAll, "red", tone="light")
        ui.scan.clicked.connect(self.scan)
        ui.removeBroken.clicked.connect(lambda: self.act(False))
        ui.deleteAll.clicked.connect(self.delete_all)
        ui.repair.clicked.connect(lambda: self.act(True))
        ui.root.edit.textChanged.connect(self.clear)
        ui.filter.currentIndexChanged.connect(self.filter_changed)
        ui.results.selectionModel().selectionChanged.connect(self.update_actions)
        self.clear()

    def clear(self) -> None:
        self.load([])

    def eventFilter(self, watched: C.QObject, event: C.QEvent) -> bool:
        if watched is self.ui.results:
            if isinstance(event, G.QResizeEvent) and event.size().width() != event.oldSize().width():
                self.resize_timer.start(0)
            elif event.type() == C.QEvent.Type.Show and not self.columns_fitted:
                self.resize_timer.start(0)
        return super().eventFilter(watched, event)

    def fit_columns(self) -> None:
        """Measure content once, then share the available width between the path columns."""
        view = self.ui.results
        if not view.isVisible() or (not self.columns_fitted and not self.proxy.rowCount()):
            return
        header = view.horizontalHeader()
        fixed = (1, 3, 4)
        if not self.columns_fitted:
            for column in fixed:
                view.resizeColumnToContents(column)
            self.columns_fitted = True
        minimum = header.minimumSectionSize()
        space = max(2 * minimum, view.viewport().width() - sum(header.sectionSize(i) for i in fixed))
        left, right = header.sectionSize(0), header.sectionSize(2)
        first = max(minimum, min(space - minimum, round(space * left / max(1, left + right))))
        header.resizeSection(0, first)
        header.resizeSection(2, space - first)

    def load(self, links: list[LinkInfo]) -> None:
        self.links.clear()
        self.broken.clear()
        self.repairable.clear()
        self.hardlink_paths.clear()
        rows = []
        for index, link in enumerate(links):
            self.links[link.path] = (index, link)
            if link.auto_repairable:
                self.repairable[link.path] = link
            elif link.broken:
                self.broken[link.path] = link
            if link.kind is LinkType.HARDLINK and link.identity is not None:
                self.hardlink_paths.setdefault(link.identity, set()).add(link.path)
            rows.append(describe(link))
        self.table.replace(rows)
        if rows and not self.columns_fitted:
            self.resize_timer.start(0)
        self.update_actions()
        self.owner.update_scan_counts()

    def filter_changed(self) -> None:
        self.proxy.setFilterFixedString(self.ui.filter.currentData())
        if not self.columns_fitted:
            self.resize_timer.start(0)
        self.update_actions()

    def show_menu(self, position: C.QPoint) -> None:
        view = self.ui.results
        index = view.indexAt(position)
        if not index.isValid():
            return
        selection = view.selectionModel()
        if not selection.isSelected(index):
            view.selectRow(index.row())
        selected = sorted(selection.selectedRows(), key=lambda item: item.row())
        rows = [self.table.rows[self.proxy.mapToSource(item).row()] for item in selected]
        menu = self.result_menu(rows)
        try:
            menu.exec(view.viewport().mapToGlobal(position))
        finally:
            menu.deleteLater()

    def result_menu(self, rows: list[tuple[str, ...]]) -> W.QMenu:
        """Build actions for the selected result rows in their visible order."""
        menu = W.QMenu(self)
        single = len(rows) == 1
        path, _, stored, _, status = rows[0]
        dest = destination_path(path, stored) if single else ""
        live = [self.links[row[0]][1] for row in rows if row[0] in self.links]

        def copy_info() -> None:
            blocks = []
            for row in rows:
                fields = [f"{name}: {value}" for name, value in zip(self.table.headers, row) if value]
                if row[2]:
                    fields.append(f"Destination path: {destination_path(row[0], row[2])}")
                blocks.append("\n".join(fields))
            self.owner.copy_text("\n\n".join(blocks))

        menu.addAction("Copy info", copy_info)
        if single:
            menu.addAction("Copy source path", lambda: self.owner.copy_text(path))
            if dest:
                relative = not os.path.isabs(stored)
                if relative:
                    menu.addAction("Copy relative dest path", lambda: self.owner.copy_text(stored))
                label = "Copy absolute dest path" if relative else "Copy dest path"
                menu.addAction(label, lambda: self.owner.copy_text(dest))
            if self.file_manager_available:
                menu.addSeparator()
                if status != "Removed" and os.path.lexists(path):
                    menu.addAction("Open source path", lambda: self.reveal(path))
                if dest and os.path.lexists(dest):
                    menu.addAction("Open dest path", lambda: self.reveal(dest))
        menu.addSeparator()
        if single and live and (live[0].broken or live[0].auto_repairable):
            menu.addAction("Try fix…", lambda: self.try_fix(live[0]))
        if live:
            menu.addAction("Delete", lambda: self.delete_selected(live))
        return menu

    def reveal(self, path: str) -> None:
        try:
            if not os.path.lexists(path):
                raise FileNotFoundError(f"Path no longer exists: {path}")
            System.reveal_file(path, require_selection=True)
        except (OSError, subprocess.SubprocessError) as exc:
            self.owner.warn(f"Could not select the path in the file manager.\n{path}", str(exc))

    def delete_all(self) -> None:
        if self.links:
            self.delete_selected([link for _, link in self.links.values()], all_scanned=True)

    def delete_selected(self, links: list[LinkInfo], *, all_scanned: bool = False) -> None:
        names = "\n".join(link.path for link in links[:8])
        if len(links) > 8:
            names += f"\n… and {len(links) - 8} more"
        scope = (f"all {len(links)} scanned link(s) under {self.ui.root.path()}"
                 if all_scanned else f"{len(links)} selected link(s)")
        message = f"Delete {scope}?\n\n{names}"
        if any(link.kind is LinkType.HARDLINK for link in links):
            message += "\n\nDeleting every hard-link name deletes the file data."
        if self.owner.confirm(message):
            self.change_links(links, "delete")

    def update_actions(self) -> None:
        scope = self.ui.filter.currentData()
        can_remove = bool(self.broken) and scope in ("", "Broken")
        can_repair = bool(self.repairable)
        selection = self.ui.results.selectionModel()
        if selection.hasSelection() and (can_remove or can_repair):
            selected = selection.selectedRows()
            can_remove = can_remove and any(index.data() in self.broken for index in selected)
            can_repair = can_repair and any(index.data() in self.repairable for index in selected)
        self.ui.removeBroken.setVisible(can_remove)
        self.ui.deleteAll.setVisible(bool(self.links))
        self.ui.repair.setVisible(os.name == "nt" and can_repair)

    def scan(self) -> None:
        path = self.ui.root.path()
        administrator = self.owner.admin_tasks.isChecked()
        if not path or (not administrator and not os.path.isdir(path)):
            self.owner.warn("Choose an existing directory to scan.")
            return
        root = os.path.abspath(path)

        def collect(job: Job) -> tuple[list[LinkInfo], ScanCounts, bool]:
            if administrator:
                from admin_worker import run_admin, unpack_links
                result = run_admin({"action": "scan", "root": root}, job)
                links, counts = unpack_links(result["links"]), ScanCounts(**result["counts"])
            else:
                links, counts = scan_batch(job, root)
            return links, counts, System.can_reveal_file()

        def display(result: tuple[list[LinkInfo], ScanCounts, bool]) -> None:
            links, counts, self.file_manager_available = result
            self.load(links)
            self.owner.status(f"Scan complete. {len(links)} link(s).")
            self.show_summary(root, counts)

        self.owner.start_job("Scanning directory…", collect, display)

    @property
    def broken_count(self) -> int:
        return len(self.broken) + len(self.repairable)

    @property
    def repairable_count_text(self) -> str:
        """Format the Windows type-error count for both scan summaries."""
        return f"Repairable link type errors: {len(self.repairable):,}"

    def show_summary(self, root: str, counts: ScanCounts) -> None:
        red = theme_text_color("red", self).name()
        lines = [f"Path: {escape(root)}", f"Files scanned: {counts.files:,}",
                 f"Folders scanned: {counts.folders:,}", f"Links found: {len(self.links):,}",
                 f'<b style="color:{red}">Broken targets: {self.broken_count:,}</b>']
        if os.name == "nt":
            orange = theme_text_color("orange", self).name()
            lines.append(f'<span style="color:{orange}">{self.repairable_count_text}</span>')
        box = W.QMessageBox(W.QMessageBox.Icon.Information, "Scan complete", "<br>".join(lines), parent=self)
        if hasattr(W.QMessageBox, "setOption"):
            box.setOption(W.QMessageBox.Option.DontUseNativeDialog, True)
        box.setTextFormat(C.Qt.TextFormat.RichText)
        box.exec()
        box.deleteLater()

    def try_fix(self, link: LinkInfo) -> None:
        if link.auto_repairable:
            self.confirm_repair([link])
            return
        dialog = RetargetDialog(link, self)
        if dialog.exec() == W.QDialog.DialogCode.Accepted:
            destination, relative = dialog.destination.text(), dialog.relative.isChecked()
            self.change_links([link], "retarget", destination=destination, relative=relative)
        dialog.deleteLater()

    def confirm_repair(self, links: list[LinkInfo]) -> None:
        if self.owner.confirm(f"Recreate {len(links)} incorrectly typed link(s) as symbolic links to their current targets?"):
            self.change_links(links, "repair")

    def act(self, repair: bool) -> None:
        eligible = self.repairable if repair else self.broken
        selected = self.ui.results.selectionModel().selectedRows()
        if selected:
            links = [eligible[path] for index in selected if (path := index.data()) in eligible]
        else:
            links = list(eligible.values())
        if not links:
            self.owner.warn("Select an eligible link or clear the selection to use all matching links.")
            return
        if repair:
            self.confirm_repair(links)
            return
        if self.owner.confirm(f"Delete {len(links)} broken link(s)?"):
            self.change_links(links, "remove_broken")

    def change_links(self, links: list[LinkInfo], action: LinkAction, *, destination: str = "", relative: bool = False) -> None:
        verb = "Repair" if action in ("repair", "retarget") else "Delete"
        administrator = self.owner.admin_tasks.isChecked()
        originals = {link.path: link for link in links}
        cycles = {link.cycle_members[0]: link.cycle_members for link in links if link.cycle_members}
        for members in cycles.values():
            for path in members:
                if path in self.links:
                    originals.setdefault(path, self.links[path][1])

        def apply(job: Job) -> list[Change]:
            if administrator:
                from admin_worker import pack_links, run_admin, unpack_changes
                return unpack_changes(run_admin({"action": action, "links": pack_links(links),
                                                 "destination": destination, "relative": relative}, job))
            return change_batch(job, links, action, destination, relative)

        def done(changes: list[Change]) -> None:
            self.apply_changes(changes, originals)
            errors = [f"{c.path}: {c.error}" for c in changes if c.error]
            succeeded = sum(not c.error and not c.refreshed for c in changes)
            self.owner.status(f"{verb} complete. Succeeded: {succeeded}. Failed: {len(errors)}.")
            if errors:
                self.owner.warn(f"{len(errors)} link(s) could not be changed.", "\n".join(errors))
        self.owner.start_job(f"{verb} links…", apply, done, keep_partial=True)

    def apply_changes(self, changes: list[Change], originals: dict[str, LinkInfo]) -> None:
        updates = []
        counts: dict[tuple[int, int], int] = {}
        for change in changes:
            path = change.path
            record = self.links.get(path)
            if change.error or record is None or record[1] != originals.get(path):
                continue
            index, old = record
            identity = old.identity
            if identity is not None and change.hardlinks_left is not None:
                counts[identity] = change.hardlinks_left
                if identity in self.hardlink_paths:
                    self.hardlink_paths[identity].discard(path)
            self.broken.pop(path, None)
            self.repairable.pop(path, None)
            if change.current is None:
                del self.links[path]
                updates.append((index, describe(old, "Removed")))
            else:
                current = change.current
                self.links[path] = (index, current)
                if current.auto_repairable:
                    self.repairable[path] = current
                elif current.broken:
                    self.broken[path] = current
                updates.append((index, describe(current, "" if change.refreshed else "Repaired")))
        for identity, count in counts.items():
            paths = self.hardlink_paths.get(identity)
            if paths is None:
                continue
            for path in paths:
                index, link = self.links[path]
                if count <= 1:
                    del self.links[path]
                    updates.append((index, (path, "FILE", "", str(count), "No longer hard-linked")))
                else:
                    current = replace(link, hardlink_count=count)
                    self.links[path] = (index, current)
                    updates.append((index, describe(current)))
            if count <= 1 or not paths:
                del self.hardlink_paths[identity]
        self.table.update_rows(updates)
        self.update_actions()
        self.owner.update_scan_counts()
