"""Reusable physical-page, bookmark and image trees for PDF desktop tools."""

import math
from PySide6 import QtCore, QtGui, QtWidgets

from .pdf_images import ImageElement
from .viewer import page_key_step

PAGE_ROLE = QtCore.Qt.ItemDataRole.UserRole
COLLAPSED_VISIBLE_LEVELS = 3


def set_bookmark_tooltip(item: QtWidgets.QTreeWidgetItem, title: str, level: int, page: int) -> None:
    """Show the complete title, hierarchy level and target on every column."""
    tooltip = f"Title: {title}\nPage: {page}\nLevel: {level}"
    if item.toolTip(0) == tooltip:
        return
    for column in range(item.columnCount()):
        item.setToolTip(column, tooltip)


def compact_bookmark_indentation(tree: QtWidgets.QTreeWidget) -> None:
    """Reduce the style's tree indentation by one font-relative en space."""
    baseline = tree.style().pixelMetric(QtWidgets.QStyle.PixelMetric.PM_TreeViewIndentation, None, tree)
    en_width = tree.fontMetrics().horizontalAdvance("\u2002")
    tree.setIndentation(max(1, baseline - en_width))


def configure_bookmark_columns(tree: QtWidgets.QTreeWidget) -> None:
    """Give the title all remaining width after compact page/level columns.

    Args:
        tree: Bookmark tree whose headers have already been assigned.
    """
    header = tree.header()
    header.setStretchLastSection(False)
    header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
    for column in range(1, tree.columnCount()):
        header.setSectionResizeMode(column, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)


def add_bookmark_view_actions(menu: QtWidgets.QMenu, tree: QtWidgets.QTreeWidget) -> None:
    """Append display-only expansion actions without changing bookmark data.

    Args:
        menu: Context menu receiving Expand all and Collapse over level 3.
        tree: Target bookmark tree; empty trees disable both actions.
    """
    populated = tree.topLevelItemCount() > 0
    menu.addAction("Expand all", tree.expandAll).setEnabled(populated)
    # Qt depth is zero-based; expand levels 1 and 2 to leave level 3 visible.
    menu.addAction(f"Collapse over level {COLLAPSED_VISIBLE_LEVELS}",
                   lambda: tree.expandToDepth(COLLAPSED_VISIBLE_LEVELS - 2)).setEnabled(populated)


class PageTree(QtWidgets.QTreeWidget):
    """Physical pages with host-confirmed selection and focus-scoped page keys.

    Plain arrow/PgUp/PgDn keys request a page relative to the displayed page.
    The host confirms navigation through select_page; rejected requests do not
    move selection. Modified keys retain Qt's normal batch-selection behavior.
    """

    pageRequested = QtCore.Signal(int)  # Zero-based physical page.

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.displayed_page = -1
        self._restore_focus = False

    def focusOutEvent(self, event: QtGui.QFocusEvent) -> None:
        # Disabling the tree during rendering moves Qt's focus elsewhere. Only
        # recover that involuntary loss; ordinary clicks/Tab remain untouched.
        self._restore_focus = not self.isEnabled()
        super().focusOutEvent(event)

    def changeEvent(self, event: QtCore.QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.EnabledChange and self.isEnabled() and self._restore_focus:
            self._restore_focus = False
            self.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)

    def select_page(self, index: int, *, preserve_selection: bool = False) -> None:
        """Reveal a displayed page and select its row unless keeping the existing selection."""
        item = self.topLevelItem(index)
        if item is None:
            return
        self.displayed_page = index
        selection = QtCore.QItemSelectionModel.SelectionFlag
        flags = selection.ClearAndSelect | selection.Rows
        if preserve_selection and self.selectionModel().hasSelection():
            flags = selection.NoUpdate
        self.setCurrentItem(item, 0, flags)
        self.scrollToItem(item)

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        if step := page_key_step(event):
            target = self.displayed_page + step
            if self.isEnabled() and self.displayed_page >= 0 and 0 <= target < self.topLevelItemCount():
                self.pageRequested.emit(target)
            event.accept()
            return
        super().keyPressEvent(event)


class NavigationPane(QtWidgets.QTabWidget):
    """Show all pages and the original bookmark hierarchy without owning a PDF.

    Signals:
        pageRequested: Zero-based physical page selected by the user. The host
            decides when navigation is permitted and how to schedule its rendering.
        imageSelected: Normalized image placement selected by the user, or None.
        contextActionsRequested: Mutable menu, originating tree and local point;
            hosts may append actions before the shared menu is shown.
    """

    pageRequested = QtCore.Signal(int)
    imageSelected = QtCore.Signal(object)  # Normalized visible bounds, or None.
    nativePixelsRequested = QtCore.Signal(object, int)  # Bounds and page width at the image's DPI.
    contextActionsRequested = QtCore.Signal(object, object, object)  # Menu, tree, local point.

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.pages = PageTree()
        self.pages.pageRequested.connect(self.pageRequested)
        self.pages.setHeaderLabels(["Page", "Title", "Profile"])
        self.pages.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.pages.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.pages.customContextMenuRequested.connect(self._page_context_menu)
        self.pages.setToolTip("Click or use arrow/PgUp/PgDn keys to turn pages. Ctrl/Shift selects multiple pages for batch actions.")
        self.bookmarks = QtWidgets.QTreeWidget()
        compact_bookmark_indentation(self.bookmarks)
        self.bookmarks.setHeaderLabels(["Bookmark", "Page"])
        configure_bookmark_columns(self.bookmarks)
        self.bookmarks.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.bookmarks.customContextMenuRequested.connect(self._bookmark_context_menu)
        self.images = QtWidgets.QTreeWidget()
        self.images.setHeaderLabels(["Image / pixels", "Format", "DPI", "Position (pt)"])
        self.images.setRootIsDecorated(False)
        self.images.setToolTip("Click to outline an image. Right-click to inspect its native pixels. "
                               "Click again, empty space, or Esc to clear.")
        self.images.headerItem().setToolTip(1, "Encoding of the cached preview. Export uses the current settings.")
        self.images.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.images.customContextMenuRequested.connect(self._image_menu)
        self._image_data: tuple[ImageElement, ...] = ()
        self._image_page_size: tuple[float, float] | None = None
        self.image_tab = QtWidgets.QWidget()
        image_layout = QtWidgets.QVBoxLayout(self.image_tab)
        image_layout.setContentsMargins(6, 6, 6, 6)
        image_layout.setSpacing(3)
        self.page_size_label = QtWidgets.QLabel("Page: —")
        self.scan_dpi_label = QtWidgets.QLabel("Main scan: —")
        self.preview_dpi_label = QtWidgets.QLabel("Image export: —")
        self.scan_dpi_label.setToolTip("Effective DPI of the largest displayed image. PDF pages have no intrinsic DPI.")
        self.preview_dpi_label.setToolTip("Resolution used for copying and image export, independent of preview zoom.")
        for label in (self.page_size_label, self.scan_dpi_label, self.preview_dpi_label):
            label.setWordWrap(True)
            image_layout.addWidget(label)
        image_layout.addWidget(self.images, 1)
        self.addTab(self.pages, "Pages")
        self.addTab(self.bookmarks, "Bookmarks")
        self.addTab(self.image_tab, "Images")
        self.page_items: list[QtWidgets.QTreeWidgetItem] = []
        self._first_bookmark_by_page: dict[int, QtWidgets.QTreeWidgetItem] = {}
        for tree in (self.pages, self.bookmarks):
            tree.setAlternatingRowColors(True)
            tree.setUniformRowHeights(True)
            tree.itemClicked.connect(self._activate)
            tree.itemActivated.connect(self._activate)
        self.images.setAlternatingRowColors(True)
        self.images.setUniformRowHeights(True)
        self.images.itemClicked.connect(self._image_clicked)
        self.images.itemSelectionChanged.connect(self._image_selection_changed)
        self.images.viewport().installEventFilter(self)
        QtGui.QShortcut(QtGui.QKeySequence(QtCore.Qt.Key.Key_Escape), self.images,
                        self.images.clearSelection)
        self._last_image_click: QtWidgets.QTreeWidgetItem | None = None
        self.setMinimumWidth(190)

    def load(self, labels: list[str], bookmarks: list[tuple[int, str, int]]) -> None:
        """Replace navigation data; bookmark page numbers are one-based, as in PDFs."""
        self.pages.displayed_page = -1
        self.pages.clear()
        self._first_bookmark_by_page.clear()
        self.bookmarks.clear()
        self.load_images(())
        self.page_items.clear()
        titles: dict[int, list[str]] = {}
        roots: list[QtWidgets.QTreeWidgetItem] = []
        parents: list[QtWidgets.QTreeWidgetItem] = []
        for level, title, number in bookmarks:
            item = QtWidgets.QTreeWidgetItem([title, str(number) if number > 0 else ""])
            set_bookmark_tooltip(item, title, level, number)
            if 1 <= number <= len(labels):
                page = number - 1
                item.setData(0, PAGE_ROLE, page)
                self._first_bookmark_by_page.setdefault(page, item)
                titles.setdefault(page, []).append(title)
            del parents[max(0, level - 1):]
            if parents:
                parents[-1].addChild(item)
            else:
                roots.append(item)
            parents.append(item)
        self.bookmarks.addTopLevelItems(roots)
        for index, label in enumerate(labels):
            number = str(index + 1) if label == str(index + 1) or not label else f"{index + 1} [{label}]"
            item = QtWidgets.QTreeWidgetItem([number, " / ".join(titles.get(index, [])), ""])
            item.setData(0, PAGE_ROLE, index)
            self.page_items.append(item)
        self.pages.addTopLevelItems(self.page_items)
        self.bookmarks.expandToDepth(1)
        self.pages.resizeColumnToContents(0)

    def _bookmark_context_menu(self, point: QtCore.QPoint) -> None:
        menu = QtWidgets.QMenu(self)
        self.contextActionsRequested.emit(menu, self.bookmarks, point)
        if menu.actions():
            menu.addSeparator()
        add_bookmark_view_actions(menu, self.bookmarks)
        menu.exec(self.bookmarks.viewport().mapToGlobal(point))
        menu.deleteLater()

    def _page_context_menu(self, point: QtCore.QPoint) -> None:
        menu = QtWidgets.QMenu(self)
        self.contextActionsRequested.emit(menu, self.pages, point)
        if menu.actions():
            menu.exec(self.pages.viewport().mapToGlobal(point))
        menu.deleteLater()

    @staticmethod
    def _dpi_text(x: float, y: float) -> str:
        return f"{x:.0f}" if abs(x - y) < .5 else f"{x:.0f} × {y:.0f}"

    def load_images(self, images: tuple[ImageElement, ...], *,
                    page_size: tuple[float, float] | None = None,
                    preview_pixels: tuple[int, int] | None = None) -> None:
        """Replace the displayed page's summary and images; clear its outline."""
        unchanged = images is self._image_data and page_size == self._image_page_size
        with QtCore.QSignalBlocker(self.images):
            if unchanged:
                self.images.clearSelection()
            else:
                self.images.clear()
        self._last_image_click = None
        self.imageSelected.emit(None)
        self._image_data = images
        self._image_page_size = page_size
        self.page_size_label.setText("Page: —")
        self.scan_dpi_label.setText("Main scan: —")
        self.preview_dpi_label.setText("Image export: —")
        if page_size is not None and all(math.isfinite(value) and value > 0 for value in page_size):
            width, height = page_size
            self.page_size_label.setText(
                f"Page: {width:.1f} × {height:.1f} pt ({width * 25.4 / 72:.1f} × {height * 25.4 / 72:.1f} mm)")
            if preview_pixels is not None:
                px_width, px_height = preview_pixels
                self.preview_dpi_label.setText(
                    f"Image export: {self._dpi_text(px_width * 72 / width, px_height * 72 / height)} DPI"
                    f" · {px_width} × {px_height} px")
            dominant = max(images, key=lambda image: image.coverage, default=None)
            if dominant is not None:
                self.scan_dpi_label.setText(
                    f"Main scan: {self._dpi_text(dominant.dpi_x, dominant.dpi_y)} DPI")
        if unchanged or not images:
            return
        items: list[QtWidgets.QTreeWidgetItem] = []
        for number, image in enumerate(images, 1):
            x0, y0, x1, y1 = image.position
            dpi = self._dpi_text(image.dpi_x, image.dpi_y)
            item = QtWidgets.QTreeWidgetItem([
                f"{number}. {image.width} × {image.height}", image.codec, dpi,
                f"{x0:.1f}, {y0:.1f} · {x1 - x0:.1f} × {y1 - y0:.1f}"])
            item.setData(0, PAGE_ROLE, image.bounds)
            item.setToolTip(3, f"x={x0:.2f}, y={y0:.2f}, width={x1-x0:.2f}, height={y1-y0:.2f} pt")
            items.append(item)
        self.images.addTopLevelItems(items)
        for column in range(3):
            self.images.resizeColumnToContents(column)

    def _image_menu(self, point: QtCore.QPoint) -> None:
        item = self.images.itemAt(point)
        if item is None or self._image_page_size is None:
            return
        images = self._image_data
        image = images[self.images.indexOfTopLevelItem(item)]
        width, _ = image.reference_pixels(*self._image_page_size)
        menu = QtWidgets.QMenu(self.images)
        zoom = menu.addAction("Zoom to native pixels")
        if menu.exec(self.images.viewport().mapToGlobal(point)) is zoom and images is self._image_data:
            self.nativePixelsRequested.emit(image.bounds, width)
        menu.deleteLater()

    def _image_selection_changed(self) -> None:
        self._last_image_click = None
        selected = self.images.selectedItems()
        self.imageSelected.emit(selected[0].data(0, PAGE_ROLE) if selected else None)

    def _image_clicked(self, item: QtWidgets.QTreeWidgetItem, column: int) -> None:
        if item is self._last_image_click:
            self.images.clearSelection()
            self._last_image_click = None
        else:
            self._last_image_click = item

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if (watched is self.images.viewport()
                and event.type() == QtCore.QEvent.Type.MouseButtonPress
                and isinstance(event, QtGui.QMouseEvent)
                and self.images.itemAt(event.position().toPoint()) is None):
            self.images.clearSelection()
        return super().eventFilter(watched, event)

    def set_profiles(self, labels: list[str]) -> None:
        """Attach optional tool-specific profile labels to the all-pages view."""
        for item, label in zip(self.page_items, labels):
            item.setText(2, label)

    def selected_pages(self) -> tuple[int, ...]:
        """Return sorted, zero-based page indexes selected for host batch actions."""
        return tuple(sorted(int(item.data(0, PAGE_ROLE)) for item in self.pages.selectedItems()))

    def select_page(self, index: int, *, preserve_selection: bool = False) -> None:
        """Highlight a host-selected page without emitting a navigation request."""
        self.pages.select_page(index, preserve_selection=preserve_selection)
        current = self.bookmarks.currentItem()
        if current is not None and current.data(0, PAGE_ROLE) == index and current.isSelected():
            return
        bookmark = self._first_bookmark_by_page.get(index)
        if bookmark is not None:
            self.bookmarks.setCurrentItem(bookmark)
        elif self.bookmarks.selectionModel().hasSelection():
            self.bookmarks.clearSelection()

    def _activate(self, item: QtWidgets.QTreeWidgetItem, column: int) -> None:
        modifiers = QtWidgets.QApplication.keyboardModifiers()
        tree = item.treeWidget()
        if tree is not None and tree.selectionMode() == QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection and modifiers & (
                QtCore.Qt.KeyboardModifier.ControlModifier | QtCore.Qt.KeyboardModifier.ShiftModifier):
            return  # Multi-selection never starts PDF work or locks the next click.
        number = item.data(0, PAGE_ROLE)
        if isinstance(number, int) and (tree is not self.bookmarks or number != self.pages.displayed_page):
            self.pageRequested.emit(number)
