"""Desktop tool list and launcher actions."""

import os
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from uuid import uuid4

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtNetwork import QHostAddress, QUdpSocket
from PySide6.QtUiTools import QUiLoader

from utils import ConfigStore, Environment, FLYellow, System
from utils.qt_button_icons import ButtonIcon
from utils.gui_colors import TextColor
from utils.qt_styles import (
    fluorescent_highlight_format, on_theme_change, set_button_style, theme_text_color,
)
from utils.qt_widgets import monospace_ui_font, set_bold, set_compact_table_rows
from launcher.catalog import (
    CONFIG_FILE_NAME, LAUNCHER_CONFIG, Tool, _load_launcher_config, _resolve_additional_directories, discover_tools,
)
from launcher.process import ROOT, LaunchMode, ReloadRequest, launch_tool, split_arguments
from launcher.shortcuts import install_shortcut
from launcher.tree import DirectoryTree, ENTRY_ROLE, ToolRow


PLATFORM_TAB = "platform-specified"
WINDOWS_LIST_MIN_POINTS = 10
RELOAD_TIMEOUT_MS = 90_000
CATEGORY_COLORS: tuple[TextColor, ...] = ("cyan", "magenta", "blue", "orange", "green", "brown")
FOLDER_TITLES = {
    "windows": PLATFORM_TAB,
    "linux": PLATFORM_TAB,
    "macos": PLATFORM_TAB,
    "IME": "IME",
    "input-and-text": "Input and Text",
}


class CategoryTab(QtWidgets.QPushButton):
    """A checkable button drawn with the platform's tab style."""

    def _option(self) -> QtWidgets.QStyleOptionTab:
        option = QtWidgets.QStyleOptionTab()
        option.initFrom(self)
        option.shape = QtWidgets.QTabBar.Shape.RoundedNorth
        option.text = self.text()
        option.position = QtWidgets.QStyleOptionTab.TabPosition.OnlyOneTab
        if self.isChecked():
            option.state |= QtWidgets.QStyle.StateFlag.State_Selected
        return option

    def sizeHint(self) -> QtCore.QSize:
        style = self.style()
        option = self._option()
        metric = QtWidgets.QStyle.PixelMetric
        size = self.fontMetrics().size(QtCore.Qt.TextFlag.TextSingleLine, self.text())
        size += QtCore.QSize(style.pixelMetric(metric.PM_TabBarTabHSpace, option, self),
                             style.pixelMetric(metric.PM_TabBarTabVSpace, option, self))
        return style.sizeFromContents(QtWidgets.QStyle.ContentsType.CT_TabBarTab, option, size, self)

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        painter = QtWidgets.QStylePainter(self)
        painter.drawControl(QtWidgets.QStyle.ControlElement.CE_TabBarTab, self._option())


class CategoryBar(QtWidgets.QWidget):
    """Wrap native-style category tabs, keeping the same buttons and selection on resize."""

    def __init__(self, pages: QtWidgets.QTabWidget) -> None:
        super().__init__()
        self.pages = pages
        self.group = QtWidgets.QButtonGroup(self)
        self.buttons: list[CategoryTab] = []
        for index in range(pages.count()):
            self._add_button(pages.tabText(index))
        set_bold(self.buttons[0])
        self.buttons[pages.currentIndex()].setChecked(True)
        self.group.idClicked.connect(pages.setCurrentIndex)
        pages.currentChanged.connect(lambda index: self.buttons[index].setChecked(True))
        policy = QtWidgets.QSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def _add_button(self, title: str) -> None:
        button = CategoryTab(title, self)
        button.setCheckable(True)
        self.group.addButton(button, len(self.buttons))
        self.buttons.append(button)
        button.show()

    def set_categories(self, titles: list[str]) -> None:
        """Update the category pages and buttons after returning the table to All."""
        for index, title in enumerate(titles, 1):
            if index == self.pages.count():
                page = QtWidgets.QWidget()
                QtWidgets.QVBoxLayout(page)
                self.pages.addTab(page, title)
                self._add_button(title)
            elif self.pages.tabText(index) != title:
                self.pages.setTabText(index, title)
                self.buttons[index].setText(title)
        while self.pages.count() > len(titles) + 1:
            index = self.pages.count() - 1
            page = self.pages.widget(index)
            self.pages.removeTab(index)
            if page is not None:
                page.deleteLater()
            button = self.buttons.pop()
            self.group.removeButton(button)
            button.hide()
            button.deleteLater()
        self.updateGeometry()
        self._arrange(self.width(), position=True)

    def _arrange(self, width: int, *, position: bool) -> int:
        x = y = row_height = 0
        for button in self.buttons:
            size = button.sizeHint()
            if x and x + size.width() > width:
                y += row_height
                x = row_height = 0
            if position:
                button.setGeometry(x, y, min(width, size.width()), size.height())
            x += size.width()
            row_height = max(row_height, size.height())
        return y + row_height

    def heightForWidth(self, width: int) -> int:
        return self._arrange(width, position=False)

    def sizeHint(self) -> QtCore.QSize:
        sizes = [button.sizeHint() for button in self.buttons]
        return QtCore.QSize(sum(size.width() for size in sizes), max(size.height() for size in sizes))

    def minimumSizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(max(button.sizeHint().width() for button in self.buttons), self.sizeHint().height())

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        self._arrange(event.size().width(), position=True)


class FilenameDelegate(QtWidgets.QStyledItemDelegate):
    """Paint filename accents and overlay search hits on enabled tools."""

    def __init__(self, table: QtWidgets.QAbstractItemView) -> None:
        super().__init__(table)
        self.table = table
        self.patterns: tuple[re.Pattern[str], ...] = ()
        self.marker = fluorescent_highlight_format()
        self.search_pattern: re.Pattern[str] | None = None

    @staticmethod
    def _ranges(name: str, visible: int, matches: list[tuple[int, int]],
                style: QtGui.QTextCharFormat) -> list[QtGui.QTextLayout.FormatRange]:
        """Clip source spans to visible text and convert them to Qt UTF-16 offsets."""
        ranges = []
        for start, end in matches:
            if start < visible and end > start:
                span = QtGui.QTextLayout.FormatRange()
                span.start = len(name[:start].encode("utf-16-le")) // 2
                span.length = len(name[start:min(end, visible)].encode("utf-16-le")) // 2
                span.format = style
                ranges.append(span)
        return ranges

    def paint(self, painter: QtGui.QPainter, option: QtWidgets.QStyleOptionViewItem,
              index: QtCore.QModelIndex | QtCore.QPersistentModelIndex) -> None:
        if (option.state & QtWidgets.QStyle.StateFlag.State_Selected
                or not index.flags() & QtCore.Qt.ItemFlag.ItemIsEnabled
                or (index.column() == 0 and index.data(ENTRY_ROLE) is None)):
            super().paint(painter, option, index)
            return

        name = index.data()
        matches = [m.span() for pattern in self.patterns for m in pattern.finditer(name)]
        hits = [m.span() for m in self.search_pattern.finditer(name)] if self.search_pattern else []
        if not matches and not hits:
            super().paint(painter, option, index)
            return

        opt = QtWidgets.QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = self.table.style()
        rect = style.subElementRect(QtWidgets.QStyle.SubElement.SE_ItemViewItemText, opt, self.table)
        margin = style.pixelMetric(QtWidgets.QStyle.PixelMetric.PM_FocusFrameHMargin, opt, self.table) + 1
        rect.adjust(margin, 0, -margin, 0)
        opt.text = ""
        style.drawControl(QtWidgets.QStyle.ControlElement.CE_ItemViewItem, opt, painter, self.table)
        text = opt.fontMetrics.elidedText(name, QtCore.Qt.TextElideMode.ElideRight, rect.width())
        layout = QtGui.QTextLayout(text, opt.font)
        visible = len(text) if text == name else max(0, len(text) - 1)
        if matches:
            blue = QtGui.QTextCharFormat()
            blue.setForeground(theme_text_color("blue", self.table))
            layout.setFormats(self._ranges(name, visible, matches, blue))
        highlights = self._ranges(name, visible, hits, self.marker)
        layout.beginLayout()
        line = layout.createLine()
        layout.endLayout()
        if not line.isValid():
            return
        group = (QtGui.QPalette.ColorGroup.Active if opt.state & QtWidgets.QStyle.StateFlag.State_Active
                 else QtGui.QPalette.ColorGroup.Inactive)
        painter.save()
        painter.setClipRect(rect, QtCore.Qt.ClipOperation.IntersectClip)
        painter.setPen(opt.palette.color(group, QtGui.QPalette.ColorRole.Text))
        layout.draw(painter, QtCore.QPointF(rect.x(), rect.y() + (rect.height() - line.height()) / 2), highlights)
        painter.restore()


class Launcher:
    """Connect the Designer form to the shared catalog and desktop launch actions."""

    def __init__(self) -> None:
        self.store = ConfigStore(LAUNCHER_CONFIG)
        ConfigStore.initialize()
        self.store.ensure({"additional-paths": []})
        window = QUiLoader().load(str(Path(__file__).with_name("window.ui")))
        if not isinstance(window, QtWidgets.QMainWindow):
            raise RuntimeError("window.ui must define a QMainWindow.")
        self.window = window
        self.elevated = System.is_elevated()
        if self.elevated:
            marker = "[ELEVATED]" if os.name == "nt" else "[SUDO]"
            window.setWindowTitle(f"{window.windowTitle()} {marker}")

        def required[T: QtCore.QObject](kind: type[T], name: str) -> T:
            child = window.findChild(kind, name)
            if child is None:
                raise RuntimeError(f"window.ui requires a {kind.__name__} named '{name}'.")
            return child

        main_layout = required(QtWidgets.QVBoxLayout, "mainLayout")
        self.table = required(QtWidgets.QTableWidget, "tools")
        self.tree = required(QtWidgets.QTreeWidget, "toolTree")
        self.tabs = required(QtWidgets.QTabWidget, "categories")
        # Both views inherit the page font, including when the table changes tabs.
        # Windows' default 9 pt text is smaller than the macOS list text.
        if sys.platform == "win32":
            font = self.tabs.font()
            if 0 < font.pointSizeF() < WINDOWS_LIST_MIN_POINTS:
                font.setPointSize(WINDOWS_LIST_MIN_POINTS)
                self.tabs.setFont(font)
                # Clear the form loader's explicit header font so it inherits the same size.
                self.table.horizontalHeader().setFont(QtGui.QFont())
        self.directories = DirectoryTree(self.tree)
        self.table.hide()
        self.tab_rows: dict[str, set[int]] = {}
        toolbar = required(QtWidgets.QToolBar, "launcherToolbar")
        menu_button = QtWidgets.QToolButton(toolbar)
        menu_button.setText("Launcher")
        menu_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QtWidgets.QMenu(menu_button)
        self.refresh_action = required(QtGui.QAction, "refresh")
        self.refresh_action.setIcon(window.style().standardIcon(QtWidgets.QStyle.StandardPixmap.SP_BrowserReload))
        self.refresh_action.triggered.connect(self.refresh)
        menu.addAction(self.refresh_action)
        self.reload_action = required(QtGui.QAction, "reload")
        if self.elevated:
            self.reload_action.setText("Reload Unelevated")
        self.reload_action.triggered.connect(self.reload)
        menu.addAction(self.reload_action)
        self._pending_reload: ReloadRequest | None = None
        self._reload_socket = QUdpSocket(window)
        self._reload_socket.readyRead.connect(self._reload_reply)
        self._reload_timer = QtCore.QTimer(window, singleShot=True)
        self._reload_timer.timeout.connect(self._reload_timeout)
        self.terminal = required(QtGui.QAction, "terminal")
        self.terminal.setVisible(os.name == "nt")
        if os.name == "nt" or sys.platform == "darwin":
            install = required(QtGui.QAction, "installShortcut")
            install.triggered.connect(self.install)
            menu.addAction(install)
            menu.addAction(self.terminal)
        menu_button.setMenu(menu)
        toolbar.addWidget(menu_button)
        policy = QtWidgets.QSizePolicy.Policy
        spacer = QtWidgets.QWidget(toolbar)
        spacer.setSizePolicy(policy.Expanding, policy.Preferred)
        toolbar.addWidget(spacer)
        self.search_text = QtWidgets.QLineEdit(toolbar)
        self.search_text.setFixedWidth(315)
        self.search_text.setPlaceholderText("Search by tool name")
        self.search_text.setAccessibleName("Search tools")
        self.search_text.setClearButtonEnabled(True)
        toolbar.addWidget(self.search_text)
        self.search_button = QtWidgets.QPushButton("Search", toolbar)
        ButtonIcon.FIND.apply_to(self.search_button)
        set_button_style(self.search_button, "yellow", tone="light")
        toolbar.addWidget(self.search_button)
        self.search_query = ""
        self.search_text.editingFinished.connect(self.apply_search)
        self.search_text.textChanged.connect(self.reset_search_if_empty)
        self.search_button.clicked.connect(self.apply_search)
        self.arguments = required(QtWidgets.QLineEdit, "arguments")
        self.arguments.setFont(monospace_ui_font())
        exit_button = required(QtWidgets.QPushButton, "exitButton")
        ButtonIcon.EXIT.apply_to(exit_button)
        set_button_style(exit_button, "red")
        exit_button.clicked.connect(self.window.close)
        self.run = required(QtWidgets.QPushButton, "run")
        self.alternate = required(QtWidgets.QPushButton, "runAlternate")
        if self.elevated:
            self.run.setText("Run Elevated")
            self.alternate.setText("Run Unelevated")
            self._elevated_button, self._unelevated_button = self.run, self.alternate
        else:
            self._elevated_button, self._unelevated_button = self.alternate, self.run
        set_button_style(self.run, "blue")
        set_button_style(self.alternate, "orange", tone="light")
        ButtonIcon.RUN.apply_to(self.run, self.alternate)
        # Reserve the wider styled caption before the initial empty selection disables both buttons.
        buttons = (self.run, self.alternate)
        width = max(max(button.minimumWidth(), button.sizeHint().width()) for button in buttons)
        for button in buttons:
            button.setMinimumWidth(width)
        self.entries: list[ToolRow] = []
        self._category_colors: dict[str, TextColor] = {}
        self._initial_path = os.environ.get("PATH")
        self.filename_delegate = FilenameDelegate(self.table)
        self.table.setItemDelegateForColumn(1, self.filename_delegate)
        self.tree_delegate = FilenameDelegate(self.tree)
        self.tree.setItemDelegateForColumn(0, self.tree_delegate)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Fixed)
        set_compact_table_rows(self.table)
        self.terminal.setChecked(self.store.load().get("prefer-windows-terminal", True) is True)
        self.terminal.toggled.connect(self.save_terminal)
        for view in (self.tree, self.table):
            view.itemSelectionChanged.connect(self.selection_changed)
            view.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
            view.customContextMenuRequested.connect(self.show_context_menu)
            shortcut = QtGui.QShortcut(view)
            shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetShortcut)
            shortcut.setAutoRepeat(False)
            shortcut.setKeys([QtGui.QKeySequence(QtCore.Qt.Key.Key_Return),
                              QtGui.QKeySequence(QtCore.Qt.Key.Key_Enter)])
            shortcut.activated.connect(self._run_default)
        self.tree.itemDoubleClicked.connect(self._open_tree_item)
        self.tree.itemCollapsed.connect(self._folder_collapsed)
        self.table.itemDoubleClicked.connect(self._open_table_item)
        self.run.clicked.connect(lambda: self.start(False))
        self.alternate.clicked.connect(lambda: self.start(True))
        self.tabs.tabBar().hide()
        self.category_bar = CategoryBar(self.tabs)
        main_layout.insertWidget(0, self.category_bar)
        self.tabs.currentChanged.connect(self.show_category)
        self.populate()
        on_theme_change(self.table, self.refresh_colors)
        on_theme_change(self.tree, self.directories.refresh_colors)

    def reload(self) -> None:
        """Switch launcher privileges without closing the current window during authorization."""
        if self._pending_reload is not None:
            return
        self.reload_action.setEnabled(False)
        try:
            if not self._reload_socket.bind(QHostAddress.SpecialAddress.LocalHost, 0):
                raise OSError(self._reload_socket.errorString())
            request = ReloadRequest(not self.elevated, self._reload_socket.localPort(), uuid4())
            self._pending_reload = request
            request.start()
            if self._pending_reload is request:
                self._reload_timer.start(RELOAD_TIMEOUT_MS)
        except Exception as exc:
            self._finish_reload()
            QtWidgets.QMessageBox.warning(self.window, "Cannot reload launcher", str(exc) or type(exc).__name__)

    def _reload_reply(self) -> None:
        request = self._pending_reload
        while self._reload_socket.hasPendingDatagrams():
            message = self._reload_socket.receiveDatagram().data()
            if request is None:
                continue
            ready = message == request.reply(True)
            if not ready and message != request.reply(False):
                continue
            self._finish_reload()
            if ready:
                self.window.close()
            return

    def _finish_reload(self) -> None:
        self._reload_timer.stop()
        self._reload_socket.close()
        self._pending_reload = None
        self.reload_action.setEnabled(True)

    def _reload_timeout(self) -> None:
        self._finish_reload()
        QtWidgets.QMessageBox.warning(self.window, "Cannot reload launcher",
                                     "The new launcher did not confirm startup. This window will stay open.")

    def refresh(self) -> None:
        """Reload the catalog, closing the launcher after a fatal error is acknowledged."""
        try:
            self.populate()
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self.window, "Cannot refresh PersonalScripts Launcher",
                                          str(exc) or type(exc).__name__)
            self.window.close()
            QtWidgets.QApplication.exit(1)

    def populate(self) -> None:
        """Load all configured public entries, marking unavailable items as disabled."""
        try:
            config = _load_launcher_config(str(ROOT))
        except ValueError as exc:
            if CONFIG_FILE_NAME in str(exc):
                raise
            raise ValueError(f"Cannot load {CONFIG_FILE_NAME}: {exc}") from exc
        # Reapply only this configuration's paths, even after repeated refreshes.
        if self._initial_path is None:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = self._initial_path
        Environment.prepend_path(config.extra_env_paths)
        roots = [("", config.script_root)]
        if config.test_enabled and config.test_root:
            roots.append(("Test", config.test_root))
        extra = _resolve_additional_directories(str(ROOT), config)
        for i, root in enumerate(extra, 1):
            roots.append((f"Additional [{i}]", root))
        entries: list[ToolRow] = []
        tab_rows: dict[str, set[int]] = {}
        category_colors: dict[str, TextColor] = {}

        def scan_failed(error: OSError) -> None:
            raise error

        for group, root in roots:
            directory = Path(root)
            if not directory.is_dir():
                raise FileNotFoundError(f"Script directory not found: {root}")
            aliases: dict[str, set[int]] = {}
            folder_tabs: set[str] = set()
            for tool in discover_tools(root, config, on_error=scan_failed):
                relative = Path(tool.relative_path)
                category = relative.parent.as_posix()
                if group:
                    category = group if category == "." else f"{group} / {category}"
                if not tool.unavailable and category not in category_colors:
                    category_colors[category] = CATEGORY_COLORS[len(category_colors) % len(CATEGORY_COLORS)]
                row = len(entries)
                folder = relative.parts[0] if len(relative.parts) > 1 else "General"
                title = FOLDER_TITLES.get(folder, folder.replace("-", " ").title())
                tab_rows.setdefault(group or title, set()).add(row)
                if not group:
                    if len(relative.parts) > 1:
                        folder_tabs.add(title)
                    for alias in config.category_aliases.get(relative.as_posix(), []):
                        aliases.setdefault(alias, set()).add(row)
                folders = relative.parts[:-1]
                if group:
                    folders = (group, *folders)
                entries.append(ToolRow(directory / relative, tool, category, folders or ("General",)))
            for title in folder_tabs.intersection(aliases):
                tab_rows[title].update(aliases[title])

        # Reset the query first so clear() updates the built-in clear button without filtering old rows.
        self.search_query = ""
        self.filename_delegate.search_pattern = None
        self.search_text.clear()
        self.filename_delegate.patterns = tuple(
            rule.pattern for rule in config.script_name_rules if rule.color == FLYellow
        )
        self.tree_delegate.patterns = self.filename_delegate.patterns
        categories_changed = self.tab_rows.keys() != tab_rows.keys()
        self.tab_rows = tab_rows
        with QtCore.QSignalBlocker(self.table), QtCore.QSignalBlocker(self.tree):
            self.tree.selectionModel().clear()
            self.table.setCurrentCell(-1, -1)
            self._update_rows(entries, category_colors)
            if self.tabs.currentIndex():
                self.tabs.setCurrentIndex(0)
            else:
                self._show_results()
            self.tree.scrollToTop()
        if categories_changed:
            titles = sorted(tab_rows, key=lambda name: (name == PLATFORM_TAB, name.casefold()))
            self.category_bar.set_categories(titles)
        self.tree.viewport().update()

    def _update_rows(self, entries: list[ToolRow], category_colors: dict[str, TextColor]) -> None:
        """Resize in one batch before the unchanged suffix and replace only changed rows."""
        old_end, new_end = len(self.entries), len(entries)
        if old_end != new_end:
            while old_end and new_end and self.entries[old_end - 1] == entries[new_end - 1]:
                old_end -= 1
                new_end -= 1
            if new_end > old_end:
                self.table.model().insertRows(old_end, new_end - old_end)
            else:
                self.table.model().removeRows(new_end, old_end - new_end)

        changed: list[int] = []
        bold = QtGui.QFont()
        bold.setBold(True)
        for row in range(new_end):
            entry = entries[row]
            if row < old_end and self.entries[row] == entry:
                continue
            changed.append(row)
            tool = entry.tool
            tooltip = tool.unavailable or str(entry.path)
            for column, value in enumerate((entry.category, entry.path.name, "[GUI]" if tool.gui else "",
                                            "[SUDO]" if tool.elevated else "")):
                item = QtWidgets.QTableWidgetItem(value)
                item.setToolTip(tooltip)
                if column == 1 or (column == 3 and tool.elevated):
                    item.setFont(bold)
                if tool.unavailable:
                    item.setFlags(QtCore.Qt.ItemFlag.NoItemFlags)
                self.table.setItem(row, column, item)
        if changed or len(self.entries) != len(entries):
            self.directories.sync(entries)
        self.entries = entries
        # Removing an entire category can change the colors of surviving categories.
        recolor = any(self._category_colors.get(name, color) != color for name, color in category_colors.items())
        self._category_colors = category_colors
        if changed or recolor:
            self.refresh_colors(None if recolor else changed)

    def show_category(self, index: int) -> None:
        """Use the directory tree for All and the shared flat list for categories and searches."""
        page = self.tabs.widget(index)
        if page is None:
            return
        layout = page.layout()
        if layout is None:
            raise RuntimeError(f"Missing layout for category '{self.tabs.tabText(index)}'.")
        self.table.clearSelection()
        self.tree.clearSelection()
        layout.addWidget(self.table)
        self._show_results()

    def _using_tree(self) -> bool:
        return self.tabs.currentIndex() == 0 and not self.search_query

    def _show_results(self) -> None:
        tree = self._using_tree()
        self.tree.setVisible(tree)
        if tree:
            self.table.hide()
            if self.table.verticalHeader().hiddenSectionCount():
                self.filter_rows()
        else:
            self.filter_rows()
            self.table.show()
            self.table.scrollToTop()
        self.selection_changed()

    def reset_search_if_empty(self, text: str) -> None:
        if not text:
            self.apply_search()

    def apply_search(self) -> None:
        """Commit the search box contents on Enter, focus loss, button click or clearing."""
        query = self.search_text.text().strip()
        if query != self.search_query:
            was_tree = self._using_tree()
            self.search_query = query
            self.filename_delegate.search_pattern = re.compile(re.escape(query), re.IGNORECASE) if query else None
            if was_tree != self._using_tree():
                self.tree.clearSelection()
                self.table.clearSelection()
                self._show_results()
            else:
                self.filter_rows()
            self.table.viewport().update()

    def filter_rows(self) -> None:
        """Show matches within the active tab and discard a selection that becomes hidden."""
        index = self.tabs.currentIndex()
        members = self.tab_rows.get(self.tabs.tabText(index)) if index else None
        pattern = self.filename_delegate.search_pattern
        selection = self.table.selectionModel().selectedRows()
        selected_row = selection[0].row() if selection else -1
        for row, entry in enumerate(self.entries):
            hidden = ((members is not None and row not in members)
                      or (pattern is not None and pattern.search(entry.path.name) is None))
            if hidden and row == selected_row:
                self.table.clearSelection()
            self.table.setRowHidden(row, hidden)

    def refresh_colors(self, rows: Iterable[int] | None = None) -> None:
        """Refresh available entries while leaving disabled rows to the native palette."""
        palette = {color: theme_text_color(color, self.table) for color in CATEGORY_COLORS}
        gui = theme_text_color("green", self.table)
        elevated = theme_text_color("red", self.table)
        if rows is None:
            rows = range(len(self.entries))
        for row in rows:
            entry = self.entries[row]
            tool = entry.tool
            if tool.unavailable:
                continue
            self._cell(row, 0).setForeground(palette[self._category_colors[entry.category]])
            if tool.gui:
                self._cell(row, 1).setForeground(gui)
                self._cell(row, 2).setForeground(gui)
            if tool.elevated:
                self._cell(row, 3).setForeground(elevated)

    def _cell(self, row: int, column: int) -> QtWidgets.QTableWidgetItem:
        """Return a cell created by populate()."""
        item = self.table.item(row, column)
        if item is None:
            raise RuntimeError(f"Missing launcher table item at row {row}, column {column}.")
        return item

    def selected(self) -> tuple[Path, Tool] | None:
        """Return the active view's selected runnable leaf, ignoring folder selections."""
        if self._using_tree():
            items = self.tree.selectedItems()
            entry = items[0].data(0, ENTRY_ROLE) if items else None
            if isinstance(entry, ToolRow) and not entry.tool.unavailable:
                return entry.path, entry.tool
            return None
        rows = self.table.selectionModel().selectedRows()
        if rows:
            entry = self.entries[rows[0].row()]
            if not entry.tool.unavailable:
                return entry.path, entry.tool
        return None

    def selection_changed(self) -> None:
        entry = self.selected()
        elevation_only = entry is not None and entry[1].elevated
        if not self.elevated and self.run.isHidden() != elevation_only:
            if elevation_only:
                set_button_style(self.alternate, "blue")
            else:
                set_button_style(self.alternate, "orange", tone="light")
        self._elevated_button.setEnabled(entry is not None)
        self._unelevated_button.setHidden(elevation_only)
        self._unelevated_button.setEnabled(entry is not None and not elevation_only)

    def _run_default(self) -> None:
        """Prefer the primary action unless the selected tool requires elevation."""
        button = self.run if self.run.isEnabled() else self.alternate
        button.click()

    def _open_table_item(self, item: QtWidgets.QTableWidgetItem) -> None:
        if not self._using_tree() and not self.entries[item.row()].tool.unavailable:
            self.table.selectRow(item.row())
            self._run_default()

    def _open_tree_item(self, item: QtWidgets.QTreeWidgetItem, column: int) -> None:
        entry = item.data(0, ENTRY_ROLE)
        if self._using_tree() and isinstance(entry, ToolRow) and not entry.tool.unavailable:
            self.tree.setCurrentItem(item)
            self._run_default()

    def _folder_collapsed(self, folder: QtWidgets.QTreeWidgetItem) -> None:
        """Avoid an active Run button for a tool hidden inside a collapsed folder."""
        for item in self.tree.selectedItems():
            parent = item.parent()
            while parent is not None:
                if parent is folder:
                    self.tree.clearSelection()
                    return
                parent = parent.parent()

    def _collapse_all(self) -> None:
        self.tree.clearSelection()
        self.tree.collapseAll()

    def _context_menu(self, position: QtCore.QPoint) -> QtWidgets.QMenu:
        """Target the clicked row, including unavailable tools for Copy Path."""
        view = self.tree if self._using_tree() else self.table
        index = view.indexAt(position)
        folder = None
        entry = None
        if index.isValid():
            if isinstance(view, QtWidgets.QTreeWidget):
                item = view.itemAt(position)
                if item is not None:
                    entry = item.data(0, ENTRY_ROLE)
                    if entry is None:
                        folder = item
            else:
                entry = self.entries[index.row()]
        if index.flags() & QtCore.Qt.ItemFlag.ItemIsEnabled:
            select = QtCore.QItemSelectionModel.SelectionFlag
            view.selectionModel().setCurrentIndex(index, select.ClearAndSelect | select.Rows)
        else:
            view.clearSelection()

        menu = QtWidgets.QMenu(view)
        for button in (self.run, self.alternate):
            action = menu.addAction(button.icon(), button.text())
            action.setEnabled(button.isEnabled())
            action.triggered.connect(button.click)
        menu.addSeparator()
        path = entry.path if isinstance(entry, ToolRow) else None
        if folder is not None:
            path = self.directories.folder_path(folder)
        copy = menu.addAction("Copy Path")
        copy.setEnabled(path is not None)
        if path is not None:
            copy.triggered.connect(lambda: QtWidgets.QApplication.clipboard().setText(str(path)))
        menu.addAction(self.refresh_action)
        if self._using_tree():
            menu.addSeparator()
            if folder is not None:
                toggle = menu.addAction("Collapse" if folder.isExpanded() else "Expand")
                toggle.triggered.connect(lambda: folder.setExpanded(not folder.isExpanded()))
            menu.addAction("Expand All", self.tree.expandAll).setEnabled(bool(self.entries))
            menu.addAction("Collapse All", self._collapse_all).setEnabled(bool(self.entries))
        return menu

    def show_context_menu(self, position: QtCore.QPoint) -> None:
        """Open the active list or tree menu at a viewport-relative position."""
        view = self.tree if self._using_tree() else self.table
        menu = self._context_menu(position)
        try:
            menu.exec(view.viewport().mapToGlobal(position))
        finally:
            menu.deleteLater()

    def save_terminal(self, checked: bool) -> None:
        try:
            self.store.update({"prefer-windows-terminal": checked})
        except (OSError, ValueError) as exc:
            with QtCore.QSignalBlocker(self.terminal):
                self.terminal.setChecked(not checked)
            QtWidgets.QMessageBox.warning(self.window, "Cannot save preference", str(exc))

    def start(self, alternate: bool) -> None:
        """Run with the primary or alternate privileges shown on the buttons."""
        entry = self.selected()
        if entry is None:
            return
        path, tool = entry
        if self.elevated:
            if alternate and tool.elevated:
                return
            mode = LaunchMode.UNELEVATED if alternate else LaunchMode.INHERIT
        else:
            mode = LaunchMode.ELEVATED if alternate or tool.elevated else LaunchMode.INHERIT
        try:
            launch_tool(path, split_arguments(self.arguments.text()), gui=tool.gui,
                        mode=mode, prefer_terminal=self.terminal.isChecked(),
                        keep_terminal_after_exit=tool.keep_terminal_after_exit)
        except Exception as exc:
            # Qt slots have no caller to report native shell or process errors to.
            QtWidgets.QMessageBox.warning(self.window, "Cannot launch tool", str(exc))
            return
        self.arguments.clear()

    def install(self) -> None:
        try:
            location = install_shortcut()
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self.window, "Cannot install shortcut", str(exc))
            return
        QtWidgets.QMessageBox.information(self.window, "Shortcut installed", str(location))
