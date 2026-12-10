"""Desktop launcher regression tests with an isolated catalog and user settings."""

import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtTest import QTest

from launcher import gui, process, shortcuts
from launcher.process import ROOT, split_arguments
from utils import ConfigStore
from utils.qt_styles import button_stylesheet, set_window_theme_palette, theme_text_color
from utils.qt_widgets import configure_qt_application


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        configure_qt_application(cls.app)

    def test_selection_arguments_and_preference(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shutil.copyfile(ROOT / "launcher-config.yaml", root / "launcher-config.yaml")
            settings = root / "settings"
            settings.mkdir()
            (settings / "launcher-config.patch.yaml").write_text(
                "keep-terminal-after-exit: [windows/example.py]", encoding="utf-8",
            )
            for rel in ("macos/example.py", "windows/example.py", "windows/locale_launcher/private.py"):
                p = root / "tools" / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.touch()
            with (patch.object(gui, "ROOT", root),
                  patch.object(ConfigStore, "directory", return_value=settings),
                  patch("launcher.catalog._platform_key", return_value="windows")):
                view = gui.Launcher()
                self.addCleanup(view.window.close)
                toolbar = view.window.findChild(QtWidgets.QToolBar, "launcherToolbar")
                self.assertEqual(view.window.toolBarArea(toolbar), QtCore.Qt.ToolBarArea.TopToolBarArea)
                controls = [toolbar.widgetForAction(action) for action in toolbar.actions()]
                self.assertEqual(controls[-2:], [view.search_text, view.search_button])
                view.window.show()
                self.app.processEvents()
                def check_search_widths() -> None:
                    self.app.processEvents()
                    self.assertEqual(view.search_text.width(), 315)
                    button = view.search_button
                    option = QtWidgets.QStyleOptionButton()
                    button.initStyleOption(option)
                    content = button.style().subElementRect(QtWidgets.QStyle.SubElement.SE_PushButtonContents,
                                                            option, button)
                    self.assertGreaterEqual(content.width(), button.fontMetrics().horizontalAdvance(button.text()))

                view.arguments.setFocus()
                check_search_widths()
                view.search_text.setFocus()
                QTest.keyClicks(view.search_text, "example")
                check_search_widths()
                view.arguments.setFocus()
                check_search_widths()
                view.search_text.clear()
                check_search_widths()
                right_margin = toolbar.width() - view.search_button.geometry().right()
                search_x = view.search_text.x()
                self.assertGreater(controls[-3].width(), 0)
                self.assertLess(right_margin, view.search_button.width())
                view.window.resize(view.window.width() + 200, view.window.height())
                check_search_widths()
                self.assertEqual(view.search_text.x(), search_x + 200)
                self.assertEqual(toolbar.width() - view.search_button.geometry().right(), right_margin)
                if os.name == "nt" or sys.platform == "darwin":
                    install, terminal = controls[0].menu().actions()
                    self.assertIs(terminal, view.terminal)
                    self.assertEqual(terminal.isVisible(), os.name == "nt")
                    with patch.object(gui, "install_shortcut", return_value=root) as shortcut, \
                            patch.object(QtWidgets.QMessageBox, "information"):
                        install.trigger()
                        shortcut.assert_called_once_with()
                self.assertEqual(view.table.rowCount(), 2)
                self.assertFalse(view.table.item(0, 0).flags() & QtCore.Qt.ItemFlag.ItemIsEnabled)
                self.assertFalse(view.run.isEnabled())
                view.table.selectRow(1)
                self.assertTrue(view.run.isEnabled())
                self.assertFalse(view.arguments.text())
                view.terminal.setChecked(False)
                self.assertIs(view.store.load()["prefer-windows-terminal"], False)
                view.arguments.setText('--dir "space here" ""')
                with patch.object(gui, "launch_tool") as launch:
                    view.unelevated.click()
                    launch.assert_called_once_with(root / "tools/windows/example.py", ["--dir", "space here", ""],
                                                   gui=False, unelevated=True, prefer_terminal=False,
                                                   keep_terminal_after_exit=True)
                    self.assertFalse(view.arguments.text())
                    view.arguments.setText("--help")
                    view.table.itemDoubleClicked.emit(view.table.item(1, 1))
                    self.assertFalse(launch.call_args.kwargs["unelevated"])
                    self.assertFalse(view.arguments.text())
                    view.arguments.setText("retry")
                    launch.side_effect = OSError("launch failed")
                    with patch.object(QtWidgets.QMessageBox, "warning") as warning:
                        view.run.click()
                        warning.assert_called_once()
                    self.assertEqual(view.arguments.text(), "retry")
                reopened = gui.Launcher()
                self.addCleanup(reopened.window.close)
                self.assertFalse(reopened.terminal.isChecked())
                self.assertFalse(reopened.arguments.text())

    def test_column_styles_follow_theme_and_skip_disabled_rows(self) -> None:
        tools = [gui.Tool("first/active.py", True, True, ""), gui.Tool("disabled/inactive.py", True, True, "Unavailable")]
        tools.extend(gui.Tool(f"category-{i}/active.py", False, False, "") for i in range(len(gui.CATEGORY_COLORS)))
        tools.append(gui.Tool("first/another.py", False, False, ""))
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(ConfigStore, "directory", return_value=Path(temp)),
              patch.object(gui, "discover_tools", return_value=tools),
              patch.object(gui, "_resolve_additional_directories", return_value=[])):
            view = gui.Launcher()
            self.addCleanup(view.window.close)
            layout = view.window.findChild(QtWidgets.QHBoxLayout, "actionsLayout")
            self.assertLess(layout.indexOf(view.unelevated), layout.indexOf(view.run))
            view.table.selectRow(0)
            for background in ("white", "#202020", "white"):
                palette = QtGui.QPalette(view.window.palette())
                palette.setColor(QtGui.QPalette.ColorRole.Window, QtGui.QColor(background))
                set_window_theme_palette(view.window, palette)
                self.app.processEvents()
                self.assertEqual(view.search_button.styleSheet(), button_stylesheet("yellow", view.window, tone="light"))
                for column, color in ((0, "cyan"), (1, "green"), (2, "green"), (3, "red")):
                    self.assertEqual(view.table.item(0, column).foreground().color(), theme_text_color(color, view.table))
                colors = [theme_text_color(color, view.table) for color in gui.CATEGORY_COLORS]
                active_rows = [0, *range(2, len(tools) - 1)]
                self.assertEqual([view.table.item(row, 0).foreground().color() for row in active_rows],
                                 [*colors, colors[0]])
                self.assertEqual(view.table.item(len(tools) - 1, 0).foreground().color(), colors[0])
                for column in range(4):
                    self.assertIsNone(view.table.item(1, column).data(QtCore.Qt.ItemDataRole.ForegroundRole))
                for column in (1, 3):
                    self.assertTrue(view.table.item(0, column).font().bold())

    def test_compact_rows_follow_content_and_font_changes(self) -> None:
        tools = [gui.Tool("tools/" + "long-filename-" * 10 + ".py", True, True, "")]
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(ConfigStore, "directory", return_value=Path(temp)),
              patch.object(gui, "discover_tools", return_value=tools),
              patch.object(gui, "_resolve_additional_directories", return_value=[])):
            view = gui.Launcher()
            self.addCleanup(view.window.close)
            view.window.show()
            table = view.table
            table.selectRow(0)
            original = table.font()
            larger = QtGui.QFont(original)
            larger.setPointSizeF(original.pointSizeF() * 1.5)
            heights = []
            for font in (original, larger, original):
                table.setFont(font)
                self.app.processEvents()
                height = table.rowHeight(0)
                self.assertGreaterEqual(height, table.sizeHintForRow(0))
                self.assertGreaterEqual(height, table.fontMetrics().height())
                self.assertEqual(table.currentRow(), 0)
                heights.append(height)
            self.assertLess(heights[0], table.verticalHeader().defaultSectionSize())
            self.assertGreater(heights[1], heights[0])
            self.assertEqual(heights[2], heights[0])

    def test_alias_tabs_filter_rows_without_changing_the_launch_target(self) -> None:
        tools = [gui.Tool("windows/keyboard-remapper.py", True, True, ""),
                 gui.Tool("filesystem/git-demo.py", False, False, "Unavailable"),
                 gui.Tool("linux/example.sh", False, False, "Unavailable"),
                 gui.Tool("macos/example.py", False, False, "Unavailable"),
                 gui.Tool("research/example.py", False, False, "")]
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(ConfigStore, "directory", return_value=Path(temp)),
              patch.object(gui, "discover_tools", return_value=tools),
              patch.object(gui, "_resolve_additional_directories", return_value=[])):
            view = gui.Launcher()
            self.addCleanup(view.window.close)
            tabs = {view.tabs.tabText(i): i for i in range(view.tabs.count())}
            self.assertEqual(list(tabs), ["All", "Filesystem", "Research", "platform-specified"])
            self.assertEqual([view.table.item(i, 0).text() for i in (0, 2, 3)], ["windows", "linux", "macos"])
            self.assertEqual(view.table.font().pointSizeF(), self.app.font().pointSizeF())
            self.assertEqual(view.table.item(0, 2).text(), "[GUI]")
            self.assertEqual(view.table.item(0, 3).text(), "[SUDO]")
            self.assertTrue(view.terminal.isCheckable())
            self.assertNotIn("Input and Text", tabs)
            self.assertTrue(view.category_bar.buttons[0].font().bold())
            for name, visible in (("platform-specified", [0, 2, 3]), ("Filesystem", [0, 1]), ("All", [0, 1, 2, 3, 4])):
                view.category_bar.buttons[tabs[name]].click()
                self.assertEqual(view.table.parentWidget(), view.tabs.currentWidget())
                self.assertEqual([i for i in range(len(tools)) if not view.table.isRowHidden(i)], visible)
                self.assertEqual(view.table.item(0, 0).text(), "windows")
                self.assertFalse(view.run.isEnabled())
                view.table.selectRow(0)
                self.assertEqual(view.selected()[0], ROOT / "tools/windows/keyboard-remapper.py")

    def test_search_commit_clear_and_category_scope(self) -> None:
        tools = [gui.Tool("network/git-http-server.py", True, False, ""),
                 gui.Tool("network/dns.py", False, False, "Unavailable"),
                 gui.Tool("research/http-demo.py", False, False, "")]
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(ConfigStore, "directory", return_value=Path(temp)),
              patch.object(gui, "discover_tools", return_value=tools),
              patch.object(gui, "_resolve_additional_directories", return_value=[])):
            view = gui.Launcher()
            self.addCleanup(view.window.close)
            view.window.show()
            view.search_text.setFocus()
            self.app.processEvents()

            def visible() -> list[int]:
                return [i for i in range(len(tools)) if not view.table.isRowHidden(i)]

            def filename_colors(row: int) -> set[int]:
                rect = view.table.visualItemRect(view.table.item(row, 1))
                image = view.table.viewport().grab(rect).toImage()
                return {image.pixel(x, y) for y in range(image.height()) for x in range(image.width())}

            yellow = QtGui.QColor("#ffff66").rgb()
            green = theme_text_color("green", view.table).rgb()
            blue = theme_text_color("blue", view.table).rgb()
            QTest.keyClicks(view.search_text, "HTTP")
            self.assertEqual(visible(), [0, 1, 2])
            QTest.keyClick(view.search_text, QtCore.Qt.Key.Key_Return)
            self.assertEqual(visible(), [0, 2])
            self.assertTrue({green, blue, yellow} <= filename_colors(0))
            view.category_bar.buttons[1].click()  # Network
            self.assertEqual(visible(), [0])
            view.table.selectRow(0)
            view.search_text.setFocus()
            view.search_text.selectAll()
            QTest.keyClicks(view.search_text, "dns")
            self.assertEqual(visible(), [0])
            QTest.keyClick(view.search_text, QtCore.Qt.Key.Key_Tab)
            self.assertEqual(visible(), [1])
            self.assertNotIn(yellow, filename_colors(1))
            self.assertFalse(view.run.isEnabled())
            self.assertFalse(view.table.item(1, 0).flags() & QtCore.Qt.ItemFlag.ItemIsEnabled)
            clear = view.search_text.findChild(QtWidgets.QToolButton)
            QTest.mouseClick(clear, QtCore.Qt.MouseButton.LeftButton)
            self.assertEqual(view.search_text.text(), "")
            self.assertEqual(visible(), [0, 1])
            view.search_text.setText("network")
            view.search_button.click()
            self.assertEqual(visible(), [])
            view.search_text.selectAll()
            QTest.keyClick(view.search_text, QtCore.Qt.Key.Key_Backspace)
            self.assertEqual(visible(), [0, 1])
            view.search_text.setText("GIT")
            view.search_button.click()
            palette = view.table.palette()
            selected_text = QtGui.QColor("#ffebd2")
            palette.setColor(QtGui.QPalette.ColorRole.HighlightedText, selected_text)
            palette.setColor(QtGui.QPalette.ColorRole.Highlight, QtGui.QColor("#25375d"))
            view.table.setPalette(palette)
            view.table.selectRow(0)
            colors = filename_colors(0)
            self.assertIn(selected_text.rgb(), colors)
            self.assertFalse({green, blue, yellow} & colors)
            view.table.clearSelection()
            self.assertTrue({green, yellow} <= filename_colors(0))
            view.table.selectRow(0)
            view.search_text.clear()
            colors = filename_colors(0)
            self.assertIn(selected_text.rgb(), colors)
            self.assertFalse({green, blue, yellow} & colors)
            view.table.clearSelection()
            self.assertTrue({green, blue} <= filename_colors(0))

    def test_category_tabs_wrap_and_preserve_selection(self) -> None:
        pages = QtWidgets.QTabWidget()
        for label in ("All", "Document Processing", "Filesystem", "Input and Text", "Network", "Windows"):
            pages.addTab(QtWidgets.QWidget(), label)
        bar = gui.CategoryBar(pages)
        self.addCleanup(bar.close)
        wide = bar.sizeHint().width()
        bar.buttons[-1].click()
        bar.show()
        for width in (wide // 2, wide, wide // 2):
            bar.resize(width, bar.heightForWidth(width))
            self.app.processEvents()
            rows = {button.y() for button in bar.buttons}
            self.assertEqual(len(rows) == 1, width == wide)
            self.assertTrue(all(bar.rect().contains(button.geometry()) for button in bar.buttons))
            self.assertTrue(bar.buttons[-1].isChecked())
            self.assertEqual(pages.currentIndex(), pages.count() - 1)

    @unittest.skipUnless(os.name == "nt", "Windows argument parser")
    def test_windows_argument_round_trip(self) -> None:
        args = ["", "a b", 'embedded"quote', "D:\\data files\\", "semi;colon"]
        self.assertEqual(split_arguments(subprocess.list2cmdline(args)), args)

    @unittest.skipUnless(os.name == "nt", "Windows console launch")
    def test_keep_terminal_in_windows_terminal_and_console(self) -> None:
        path = ROOT / "tools/filesystem/disk-inventory.py"
        dispatcher = str(ROOT / "launcher/execute.py")
        flag = "--keep-terminal-after-exit"
        for prefer, wt, fail, args, terminal in (
            (True, "wt.exe", False, ["with space"], True),
            (True, "wt.exe", True, ["--help"], False),
            (True, "wt.exe", False, ["", "a;b"], False),
            (True, None, False, [], False),
            (False, None, False, ["--help"], False),
        ):
            with (self.subTest(prefer=prefer, wt=wt, fail=fail, args=args),
                  patch.object(process.shutil, "which", return_value=wt),
                  patch.object(process, "_start_windows", side_effect=[OSError(), None] if fail else None) as start):
                process.launch_tool(path, args, gui=False, unelevated=True, prefer_terminal=prefer,
                                    keep_terminal_after_exit=True)
                child = [str(process.windows_python(False)), dispatcher, flag, str(path), *args]
                if terminal:
                    start.assert_called_once_with(["wt.exe", "-w", "new", "new-tab", "-d", str(ROOT), *child],
                                                  False, True)
                else:
                    self.assertEqual(start.call_args.args, (child, True, True))
        for is_gui, keep in ((False, False), (True, True)):
            with self.subTest(gui=is_gui, keep=keep), patch.object(process, "_start_windows") as start:
                process.launch_tool(path, [flag], gui=is_gui, unelevated=False, prefer_terminal=False,
                                    keep_terminal_after_exit=keep)
                start.assert_called_once_with([str(process.windows_python(is_gui)), dispatcher, str(path), flag],
                                              not is_gui, False)

    @unittest.skipUnless(os.name == "nt", "Windows Shell Link")
    def test_windows_shortcut_target_and_refresh(self) -> None:
        import pythoncom
        from win32com.shell import shell
        with tempfile.TemporaryDirectory() as temp:
            destination = shortcuts.windows_shortcut(Path(temp))
            self.assertEqual(shortcuts.windows_shortcut(Path(temp)), destination)
            link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                              shell.IID_IShellLink)
            link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(destination))
            self.assertEqual(Path(link.GetPath(0)[0]), Path(sys.executable).with_name("pythonw.exe"))
            self.assertEqual(split_arguments(link.GetArguments()), [str(ROOT / "run-script-gui.py")])
            self.assertEqual(Path(link.GetWorkingDirectory()), ROOT)

    def test_mac_bundle_install_update_and_name_collision(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            target = shortcuts.mac_shortcut(Path(temp))
            info = target / "Contents/Info.plist"
            metadata = plistlib.loads(info.read_bytes())
            executable = target / "Contents/MacOS" / metadata["CFBundleExecutable"]
            self.assertIn("run-script-gui.py", executable.read_text(encoding="utf-8"))
            self.assertEqual(target, shortcuts.mac_shortcut(Path(temp)))
            metadata["CFBundleIdentifier"] = "other.bundle"
            info.write_bytes(plistlib.dumps(metadata))
            with self.assertRaises(FileExistsError):
                shortcuts.mac_shortcut(Path(temp))
