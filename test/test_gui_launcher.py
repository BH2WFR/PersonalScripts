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

from launcher import gui, shortcuts
from launcher.process import ROOT, split_arguments
from utils import ConfigStore
from utils.qt_styles import set_window_theme_palette, theme_text_color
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
            for rel in ("macos/example.py", "windows/example.py", "windows/locale_launcher/private.py"):
                p = root / "tools" / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.touch()
            with (patch.object(gui, "ROOT", root),
                  patch.object(ConfigStore, "directory", return_value=root / "settings"),
                  patch("launcher.catalog._platform_key", return_value="windows")):
                view = gui.Launcher()
                self.addCleanup(view.window.close)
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
                                                   gui=False, unelevated=True, prefer_terminal=False)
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
        tools = [gui.Tool("active.py", True, True, ""), gui.Tool("inactive.py", True, True, "Unavailable")]
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(ConfigStore, "directory", return_value=Path(temp)),
              patch.object(gui, "discover_tools", return_value=tools),
              patch.object(gui, "_resolve_additional_directories", return_value=[])):
            view = gui.Launcher()
            self.addCleanup(view.window.close)
            layout = view.window.findChild(QtWidgets.QHBoxLayout, "actionsLayout")
            self.assertLess(layout.indexOf(view.unelevated), layout.indexOf(view.run))
            self.assertEqual(view.table.rowHeight(0), view.table.fontMetrics().height() + 4)
            view.table.selectRow(0)
            for background in ("white", "#202020", "white"):
                palette = QtGui.QPalette(view.window.palette())
                palette.setColor(QtGui.QPalette.ColorRole.Window, QtGui.QColor(background))
                set_window_theme_palette(view.window, palette)
                self.app.processEvents()
                for column, color in ((0, "cyan"), (2, "green"), (3, "red")):
                    self.assertEqual(view.table.item(0, column).foreground().color(), theme_text_color(color, view.table))
                for column in range(4):
                    self.assertIsNone(view.table.item(1, column).data(QtCore.Qt.ItemDataRole.ForegroundRole))
                for column in (1, 3):
                    self.assertTrue(view.table.item(0, column).font().bold())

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
            self.assertEqual(view.table.font().pointSize(), 10)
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
