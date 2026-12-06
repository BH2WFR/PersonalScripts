"""Native Qt channel tree distinguishing checkbox clicks from row activation.

Requirements: PySide6. Usage: embedded by WorkspaceWindow. No custom widget theme.
Ctrl/Shift row selection forms processing candidates independently of visibility.
"""

from typing import TYPE_CHECKING, Protocol, cast

from PySide6 import QtCore, QtGui, QtWidgets

from utils.qt_styles import theme_text_color, theme_tint

if TYPE_CHECKING:
    from ..core.workspace import ChannelChoice


class _ViewItemOptionFields(Protocol):
    """Native view-item fields omitted by some PySide6 stub versions."""

    rect: QtCore.QRect
    features: QtWidgets.QStyleOptionViewItem.ViewItemFeature
    checkState: QtCore.Qt.CheckState
    palette: QtGui.QPalette
    backgroundBrush: QtGui.QBrush


class ChannelItem(QtWidgets.QTreeWidgetItem):
    """Sort siblings by manual position while Qt preserves selection and cell widgets."""

    rank: int = 0

    def __lt__(self, other: QtWidgets.QTreeWidgetItem) -> bool:
        return self.rank < other.rank if isinstance(other, ChannelItem) else super().__lt__(other)


class _ChannelDelegate(QtWidgets.QStyledItemDelegate):
    def initStyleOption(self, option: QtWidgets.QStyleOptionViewItem,
                        index: QtCore.QModelIndex | QtCore.QPersistentModelIndex) -> None:
        super().initStyleOption(option, index)
        tree = cast(ChannelTree, self.parent())
        if not tree.comparison_channels:
            return
        role = QtCore.Qt.ItemDataRole.UserRole
        row = index.sibling(index.row(), 0)
        parent = row.parent()
        group = (parent if parent.isValid() else row).data(role)
        channels = tree.comparison_channels.get(group)
        if channels is None or (parent.isValid() and row.data(role + 1) not in channels):
            return
        fields = cast(_ViewItemOptionFields, option)
        fields.backgroundBrush = QtGui.QBrush(theme_tint("green", tree))
        palette = fields.palette
        green = theme_text_color("green", tree)
        palette.setColor(QtGui.QPalette.ColorRole.Text, green)
        palette.setColor(QtGui.QPalette.ColorRole.HighlightedText, green)
        palette.setColor(QtGui.QPalette.ColorRole.Highlight, theme_tint("green", tree, selected=True))


class ChannelTree(QtWidgets.QTreeWidget):
    """Expose whether the current mouse click targeted a native check indicator."""

    checkbox_click: bool = False
    selection_gesture: bool = False
    reordered = QtCore.Signal(object, object)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.comparison_channels: dict[int, set[ChannelChoice]] = {}
        self.setItemDelegate(_ChannelDelegate(self))
        self.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(QtCore.Qt.DropAction.MoveAction)
        self.setDropIndicatorShown(False)
        self._drag_ids: set[int] = set()
        self._drag_parent: int | None = None
        self._indicator = QtWidgets.QRubberBand(QtWidgets.QRubberBand.Shape.Line, self.viewport())

    def startDrag(self, supportedActions: QtCore.Qt.DropAction) -> None:
        """Drag selected siblings as a block. A selected matrix includes its children."""
        if self.checkbox_click:
            return
        rows = [item for item in self.selectedItems() if item.parent() is None or not item.parent().isSelected()]
        if not rows or any(item.parent() is not rows[0].parent() for item in rows):
            return
        role = QtCore.Qt.ItemDataRole.UserRole
        parent = rows[0].parent()
        self._drag_parent = int(parent.data(0, role)) if parent is not None else None
        self._drag_ids = {int(item.data(0, role)) for item in rows}
        drag = QtGui.QDrag(self)
        drag.setMimeData(self.mimeData(rows))
        try:
            drag.exec(QtCore.Qt.DropAction.MoveAction)
        finally:
            self._drag_ids.clear()
            self._indicator.hide()
            drag.deleteLater()

    def _drop_slot(self, point: QtCore.QPoint) -> tuple[QtWidgets.QTreeWidgetItem, int, int] | None:
        """Resolve a viewport position to a sibling insertion slot and its screen Y."""
        if not self.viewport().rect().contains(point):
            return None
        target = self.itemAt(point)
        root = self.invisibleRootItem()
        if target is None:
            target = root.child(root.childCount() - 1)
            if target is None:
                return None
            while target.isExpanded() and target.childCount():
                target = target.child(target.childCount() - 1)
            after = True
        else:
            after = point.y() >= self.visualItemRect(target).center().y()
        parent = target.parent()
        if self._drag_parent is None:
            if parent is not None:
                target, after = parent, True
            parent = root
        elif parent is None and int(target.data(0, QtCore.Qt.ItemDataRole.UserRole)) == self._drag_parent:
            return target, 0, self.visualItemRect(target).bottom()
        elif parent is None or int(parent.data(0, QtCore.Qt.ItemDataRole.UserRole)) != self._drag_parent:
            return None
        slot = parent.indexOfChild(target) + int(after)
        if after:
            while target.isExpanded() and target.childCount():
                target = target.child(target.childCount() - 1)
        rect = self.visualItemRect(target)
        return parent, slot, rect.bottom() if after else rect.top()

    def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:
        if event.source() is self and self._drag_ids:
            event.setDropAction(QtCore.Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()  # Let the window handle files dropped over the tree.

    def dragMoveEvent(self, event: QtGui.QDragMoveEvent) -> None:
        super().dragMoveEvent(event)  # Retain native edge auto-scroll.
        slot = self._drop_slot(event.position().toPoint()) if event.source() is self and self._drag_ids else None
        if slot is None:
            self._indicator.hide()
            event.ignore()
            return
        self._indicator.setGeometry(0, max(0, slot[2] - 1), self.viewport().width(), 2)
        self._indicator.show()
        event.setDropAction(QtCore.Qt.DropAction.MoveAction)
        event.accept()

    def dragLeaveEvent(self, event: QtGui.QDragLeaveEvent) -> None:
        self._indicator.hide()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QtGui.QDropEvent) -> None:
        slot = self._drop_slot(event.position().toPoint()) if event.source() is self and self._drag_ids else None
        if slot is None:
            event.ignore()
            return
        parent, index, _ = slot
        siblings = [parent.child(i) for i in range(parent.childCount())]
        role = QtCore.Qt.ItemDataRole.UserRole
        moved = [item for item in siblings if int(item.data(0, role)) in self._drag_ids]
        if len(moved) != len(self._drag_ids):
            event.ignore()
            return
        before = [item for item in siblings[:index] if int(item.data(0, role)) not in self._drag_ids]
        after = [item for item in siblings[index:] if int(item.data(0, role)) not in self._drag_ids]
        ordered = before + moved + after
        if ordered != siblings:
            for rank, item in enumerate(ordered):
                cast(ChannelItem, item).rank = rank
            parent.sortChildren(0, QtCore.Qt.SortOrder.AscendingOrder)
            self.reordered.emit(self._drag_parent, tuple(int(item.data(0, role)) for item in ordered))
        event.setDropAction(QtCore.Qt.DropAction.MoveAction)
        event.accept()

    def check_rect(self, item: QtWidgets.QTreeWidgetItem) -> QtCore.QRect:
        """Return the native checkbox rectangle, or an empty rectangle for groups."""
        if not item.flags() & QtCore.Qt.ItemFlag.ItemIsUserCheckable:
            return QtCore.QRect()
        option = QtWidgets.QStyleOptionViewItem()
        self.initViewItemOption(option)
        fields = cast(_ViewItemOptionFields, option)
        fields.rect = self.visualItemRect(item)
        # visualItemRect starts after the branch indentation, like the delegate.
        fields.features |= QtWidgets.QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
        fields.checkState = item.checkState(0)
        return self.style().subElementRect(QtWidgets.QStyle.SubElement.SE_ItemViewItemCheckIndicator, option, self)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        self.selection_gesture = bool(event.modifiers() & (
            QtCore.Qt.KeyboardModifier.ControlModifier | QtCore.Qt.KeyboardModifier.ShiftModifier))
        if event.button() == QtCore.Qt.MouseButton.RightButton:
            # The context menu selects its editing target without activating
            # single-mode visibility or toggling a checkbox under the pointer.
            self.checkbox_click = False
            event.accept()
            return
        item = self.itemAt(event.position().toPoint())
        self.checkbox_click = bool(item is not None and self.columnAt(int(event.position().x())) == 0
                                   and self.check_rect(item).contains(event.position().toPoint()))
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        """Keep right-click releases out of the normal row-activation signal."""
        if event.button() == QtCore.Qt.MouseButton.RightButton:
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        item = self.currentItem()
        self.checkbox_click = bool(event.key() == QtCore.Qt.Key.Key_Space and item is not None
                                   and item.flags() & QtCore.Qt.ItemFlag.ItemIsUserCheckable)
        super().keyPressEvent(event)
