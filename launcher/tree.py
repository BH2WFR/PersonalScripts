"""Directory groups for the launcher's All tab."""

from dataclasses import dataclass
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from launcher.catalog import Tool
from utils.qt_styles import theme_text_color


@dataclass(frozen=True, slots=True)
class ToolRow:
    """One script shared by the directory tree, flat categories and search results."""

    path: Path
    tool: Tool
    category: str
    folders: tuple[str, ...]


type Folder = tuple[str, ...]
type Child = Folder | ToolRow
ENTRY_ROLE = QtCore.Qt.ItemDataRole.UserRole


class DirectoryTree:
    """Keep unchanged branches and their expansion state across catalog refreshes."""

    def __init__(self, tree: QtWidgets.QTreeWidget) -> None:
        self.tree = tree
        self._folders: dict[Folder, QtWidgets.QTreeWidgetItem] = {(): tree.invisibleRootItem()}
        self._children: dict[Folder, list[Child]] = {}
        self._bold = QtGui.QFont()
        self._bold.setBold(True)
        self._gui = theme_text_color("green", tree)
        self._red = theme_text_color("red", tree)
        header = tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)

    @staticmethod
    def folder_path(folder: QtWidgets.QTreeWidgetItem) -> Path | None:
        """Resolve a group from its first descendant, including virtual script roots."""
        item = folder
        depth = 0
        while item.childCount():
            child = item.child(0)
            if child is None:
                return None
            item = child
            depth += 1
        entry = item.data(0, ENTRY_ROLE)
        if not isinstance(entry, ToolRow) or not depth:
            return None
        return entry.path.parents[depth - 1]

    def _leaf(self, entry: ToolRow) -> QtWidgets.QTreeWidgetItem:
        tool = entry.tool
        item = QtWidgets.QTreeWidgetItem([entry.path.name, "[GUI]" if tool.gui else "",
                                          "[SUDO]" if tool.elevated else ""])
        item.setData(0, ENTRY_ROLE, entry)
        tooltip = tool.unavailable or str(entry.path)
        for column in range(3):
            item.setToolTip(column, tooltip)
        item.setFont(0, self._bold)
        if tool.elevated:
            item.setFont(2, self._bold)
        if tool.unavailable:
            item.setFlags(QtCore.Qt.ItemFlag.NoItemFlags)
        else:
            self._color_leaf(item, tool)
        return item

    def _color_leaf(self, item: QtWidgets.QTreeWidgetItem, tool: Tool) -> None:
        if tool.gui:
            item.setForeground(0, self._gui)
            item.setForeground(1, self._gui)
        if tool.elevated:
            item.setForeground(2, self._red)

    def refresh_colors(self) -> None:
        """Follow palette changes without recreating expanded branches."""
        self._gui = theme_text_color("green", self.tree)
        self._red = theme_text_color("red", self.tree)
        for key, children in self._children.items():
            parent = self._folders[key]
            if key:
                parent.setForeground(0, self._red)
            for index, child in enumerate(children):
                if isinstance(child, ToolRow) and not child.tool.unavailable:
                    item = parent.child(index)
                    if item is not None:
                        self._color_leaf(item, child.tool)

    def sync(self, entries: list[ToolRow]) -> None:
        """Group scripts by source directory, including any test or additional root."""
        children: dict[Folder, list[Child]] = {(): []}
        for entry in entries:
            if entry.folders not in children:
                for depth in range(1, len(entry.folders) + 1):
                    key = entry.folders[:depth]
                    if key not in children:
                        children[key[:-1]].append(key)
                        children[key] = []
            children[entry.folders].append(entry)

        for key, items in children.items():
            previous = self._children.get(key, [])
            if previous != items:
                self._replace_range(self._folders[key], previous, items)
        for key in self._folders.keys() - children.keys():
            del self._folders[key]
        self._children = children

    def _replace_range(self, parent: QtWidgets.QTreeWidgetItem, old: list[Child], new: list[Child]) -> None:
        """Keep the common prefix and suffix attached, inserting changed siblings together."""
        start = 0
        while start < min(len(old), len(new)) and old[start] == new[start]:
            start += 1
        end, stop = len(old), len(new)
        while end > start and stop > start and old[end - 1] == new[stop - 1]:
            end -= 1
            stop -= 1

        expanded = {key for key in old[start:end] if isinstance(key, tuple) and self._folders[key].isExpanded()}
        if start == 0 and end == len(old):
            parent.takeChildren()
        else:
            for index in reversed(range(start, end)):
                parent.takeChild(index)
        inserted: list[QtWidgets.QTreeWidgetItem] = []
        for child in new[start:stop]:
            if isinstance(child, ToolRow):
                inserted.append(self._leaf(child))
            else:
                if child not in self._folders:
                    folder = QtWidgets.QTreeWidgetItem([child[-1]])
                    folder.setFont(0, self._bold)
                    folder.setForeground(0, self._red)
                    self._folders[child] = folder
                    expanded.add(child)
                inserted.append(self._folders[child])
        parent.insertChildren(start, inserted)
        for key in expanded:
            folder = self._folders[key]
            if folder.treeWidget() is not None:
                folder.setExpanded(True)
