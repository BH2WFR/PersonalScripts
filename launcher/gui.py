"""Desktop tool list and launcher actions."""

from pathlib import Path
import os
import re
import sys

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtUiTools import QUiLoader

from utils import ConfigStore, Environment, FLYellow
from utils.qt_button_icons import ButtonIcon
from utils.gui_colors import TextColor
from utils.qt_styles import fluorescent_highlight_format, on_theme_change, set_button_style, theme_text_color
from utils.qt_widgets import monospace_ui_font, set_bold
from launcher.catalog import LAUNCHER_CONFIG, Tool, _load_launcher_config, _resolve_additional_directories, discover_tools
from launcher.process import ROOT, launch_tool, split_arguments
from launcher.shortcuts import install_shortcut


PLATFORM_TAB = "platform-specified"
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
        self.group = QtWidgets.QButtonGroup(self)
        self.buttons: list[CategoryTab] = []
        for index in range(pages.count()):
            button = CategoryTab(pages.tabText(index), self)
            button.setCheckable(True)
            if index == 0:
                set_bold(button)
            self.group.addButton(button, index)
            self.buttons.append(button)
        self.buttons[pages.currentIndex()].setChecked(True)
        self.group.idClicked.connect(pages.setCurrentIndex)
        pages.currentChanged.connect(lambda index: self.buttons[index].setChecked(True))
        policy = QtWidgets.QSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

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

    def __init__(self, table: QtWidgets.QTableWidget, patterns: tuple[re.Pattern[str], ...]) -> None:
        super().__init__(table)
        self.table = table
        self.patterns = patterns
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
        if option.state & QtWidgets.QStyle.StateFlag.State_Selected or not index.flags() & QtCore.Qt.ItemFlag.ItemIsEnabled:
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

        def required[T: QtCore.QObject](kind: type[T], name: str) -> T:
            child = window.findChild(kind, name)
            if child is None:
                raise RuntimeError(f"window.ui requires a {kind.__name__} named '{name}'.")
            return child

        main_layout = required(QtWidgets.QVBoxLayout, "mainLayout")
        self.table = required(QtWidgets.QTableWidget, "tools")
        self.tabs = required(QtWidgets.QTabWidget, "categories")
        self.tab_rows: dict[str, set[int]] = {}
        toolbar = required(QtWidgets.QToolBar, "launcherToolbar")
        self.terminal = required(QtGui.QAction, "terminal")
        self.terminal.setVisible(os.name == "nt")
        if os.name == "nt" or sys.platform == "darwin":
            menu_button = QtWidgets.QToolButton(toolbar)
            menu_button.setText("Launcher")
            menu_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
            menu = QtWidgets.QMenu(menu_button)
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
        self.unelevated = required(QtWidgets.QPushButton, "unelevated")
        ButtonIcon.RUN.apply_to(self.run, self.unelevated)
        self.entries: list[tuple[Path, Tool]] = []
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        set_button_style(self.run, "blue")
        self.terminal.setChecked(self.store.load().get("prefer-windows-terminal", True) is True)
        self.terminal.toggled.connect(self.save_terminal)
        self.table.itemSelectionChanged.connect(self.selection_changed)
        self.table.itemDoubleClicked.connect(lambda _: self.start(False))
        self.run.clicked.connect(lambda: self.start(False))
        self.unelevated.clicked.connect(lambda: self.start(True))
        self.populate()
        for title in sorted(self.tab_rows, key=lambda name: (name == PLATFORM_TAB, name.casefold())):
            page = QtWidgets.QWidget()
            QtWidgets.QVBoxLayout(page)
            self.tabs.addTab(page, title)
        self.tabs.currentChanged.connect(self.show_category)
        self.tabs.tabBar().hide()
        self.category_bar = CategoryBar(self.tabs)
        main_layout.insertWidget(0, self.category_bar)
        self.refresh_colors()
        on_theme_change(self.table, self.refresh_colors)
        self.selection_changed()

    def populate(self) -> None:
        """Load all configured public entries, marking unavailable items as disabled."""
        config = _load_launcher_config(str(ROOT))
        patterns = tuple(rule.pattern for rule in config.script_name_rules if rule.color == FLYellow)
        self.filename_delegate = FilenameDelegate(self.table, patterns)
        self.table.setItemDelegateForColumn(1, self.filename_delegate)
        Environment.prepend_path(config.extra_env_paths)
        roots = [("", config.script_root)]
        if config.test_enabled and config.test_root:
            roots.append(("Test", config.test_root))
        extra = _resolve_additional_directories(str(ROOT), config)
        for i, root in enumerate(extra, 1):
            roots.append((f"Additional [{i}]", root))
        for group, root in roots:
            if not Path(root).is_dir():
                raise FileNotFoundError(f"Script directory not found: {root}")
            aliases: dict[str, set[int]] = {}
            folder_tabs: set[str] = set()
            for tool in discover_tools(root, config):
                path = Path(root, tool.relative_path)
                category = Path(tool.relative_path).parent.as_posix()
                if group:
                    category = group if category == "." else f"{group} / {category}"
                row = len(self.entries)
                relative = Path(tool.relative_path)
                folder = relative.parts[0] if len(relative.parts) > 1 else "General"
                title = FOLDER_TITLES.get(folder, folder.replace("-", " ").title())
                self.tab_rows.setdefault(group or title, set()).add(row)
                if not group:
                    if len(relative.parts) > 1:
                        folder_tabs.add(title)
                    for alias in config.category_aliases.get(relative.as_posix(), []):
                        aliases.setdefault(alias, set()).add(row)
                self.entries.append((path, tool))
                self.table.insertRow(row)
                for column, value in enumerate((category, path.name, "[GUI]" if tool.gui else "",
                                                "[SUDO]" if tool.elevated else "")):
                    item = QtWidgets.QTableWidgetItem(value)
                    item.setToolTip(tool.unavailable or str(path))
                    if column == 1 or (column == 3 and tool.elevated):
                        font = self.table.font()
                        font.setBold(True)
                        item.setFont(font)
                    if tool.unavailable:
                        item.setFlags(QtCore.Qt.ItemFlag.NoItemFlags)
                    self.table.setItem(row, column, item)
            for title in folder_tabs.intersection(aliases):
                self.tab_rows[title].update(aliases[title])

    def show_category(self, index: int) -> None:
        """Move the shared list into the active tab and show only its members."""
        page = self.tabs.widget(index)
        if page is None:
            return
        layout = page.layout()
        if layout is None:
            raise RuntimeError(f"Missing layout for category '{self.tabs.tabText(index)}'.")
        self.table.clearSelection()
        layout.addWidget(self.table)
        self.filter_rows()
        self.table.scrollToTop()
        self.table.show()

    def reset_search_if_empty(self, text: str) -> None:
        if not text:
            self.apply_search()

    def apply_search(self) -> None:
        """Commit the search box contents on Enter, focus loss, button click or clearing."""
        query = self.search_text.text().strip()
        if query != self.search_query:
            self.search_query = query
            self.filename_delegate.search_pattern = re.compile(re.escape(query), re.IGNORECASE) if query else None
            self.filter_rows()
            self.table.viewport().update()

    def filter_rows(self) -> None:
        """Show matches within the active tab and discard a selection that becomes hidden."""
        index = self.tabs.currentIndex()
        members = self.tab_rows.get(self.tabs.tabText(index)) if index else None
        pattern = self.filename_delegate.search_pattern
        for row, (path, _) in enumerate(self.entries):
            in_tab = members is None or row in members
            matches = pattern is None or pattern.search(path.name) is not None
            hidden = not (in_tab and matches)
            if hidden and self._cell(row, 0).isSelected():
                self.table.clearSelection()
            self.table.setRowHidden(row, hidden)

    def refresh_colors(self) -> None:
        """Refresh available entries while leaving disabled rows to the native palette."""
        palette = [theme_text_color(color, self.table) for color in CATEGORY_COLORS]
        category_colors: dict[str, QtGui.QColor] = {}
        gui = theme_text_color("green", self.table)
        elevated = theme_text_color("red", self.table)
        for row, (_, tool) in enumerate(self.entries):
            if tool.unavailable:
                continue
            item = self._cell(row, 0)
            category = item.text()
            if category not in category_colors:
                category_colors[category] = palette[len(category_colors) % len(palette)]
            item.setForeground(category_colors[category])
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
        rows = self.table.selectionModel().selectedRows()
        if rows:
            entry = self.entries[rows[0].row()]
            if not entry[1].unavailable:
                return entry
        return None

    def selection_changed(self) -> None:
        entry = self.selected()
        self.run.setEnabled(entry is not None)
        self.unelevated.setEnabled(entry is not None)

    def save_terminal(self, checked: bool) -> None:
        try:
            self.store.update({"prefer-windows-terminal": checked})
        except (OSError, ValueError) as exc:
            with QtCore.QSignalBlocker(self.terminal):
                self.terminal.setChecked(not checked)
            QtWidgets.QMessageBox.warning(self.window, "Cannot save preference", str(exc))

    def start(self, unelevated: bool) -> None:
        entry = self.selected()
        if entry is None:
            return
        path, tool = entry
        try:
            launch_tool(path, split_arguments(self.arguments.text()), gui=tool.gui,
                        unelevated=unelevated, prefer_terminal=self.terminal.isChecked(),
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
