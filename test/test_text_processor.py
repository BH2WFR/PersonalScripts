"""Regression coverage for lexical path round trips, Unicode and editor chaining."""

from pathlib import Path
from string import ascii_letters, digits
import os
import plistlib
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools/input-and-text"))

from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QFontDatabase
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFrame, QPushButton, QPlainTextEdit, QSpinBox, QTabWidget,
)
from text_processor.window import TextProcessor
from utils import ConfigStore, path_text as paths, text_transforms as text
from utils.qt_clipboard import read_clipboard_paths


class PathTests(unittest.TestCase):
    def test_file_url_round_trips(self) -> None:
        for original in (r"C:\中文\a #%?.txt", "\\\\server\\share\\a b", "../a b",
                         "folder/file", "./file", "/tmp/file", r"C:file", "//localhost/share/file"):
            with self.subTest(original=original):
                uri = paths.add_file_prefix(original)
                self.assertTrue(uri.startswith("file://"))
                self.assertEqual(paths.add_file_prefix(uri), uri)
                self.assertEqual(paths.remove_file_prefix(uri), paths.forward_path(original))
        self.assertEqual(paths.add_file_prefix(r"\\nas\docs\a b"), "file://nas/docs/a%20b")
        self.assertEqual(paths.remove_file_prefix("FILE://localhost/C:/a%20b"), "C:/a b")
        self.assertEqual(paths.remove_file_prefix(r"file://C:\text"), r"C:\text")

    def test_separators_and_msys_drive_boundaries(self) -> None:
        for sep in paths.SEPARATORS.values():
            for other in paths.SEPARATORS.values():
                with self.subTest(source=sep, target=other):
                    self.assertEqual(paths.convert_separators(sep * 2 + "s" + sep + "f", sep, other),
                                     other * 2 + "s" + other + "f")
            self.assertEqual(paths.from_msys("/c/a/b", sep), "C:" + sep + "a" + sep + "b")
        self.assertEqual(paths.to_msys(r"D:\\a\\b"), "/d/a/b")
        self.assertEqual(paths.to_msys("file://server/share/a"), "//server/share/a")
        self.assertEqual(paths.from_msys("/c", "\\"), "C:\\")
        self.assertEqual(paths.from_msys("/usr/bin", "/"), "/usr/bin")
        self.assertEqual(paths.to_msys("C:file"), "C:file")

    def test_quotes(self) -> None:
        self.assertEqual(paths.remove_quotes("  '\"C:/Jim's\"' "), "C:/Jim's")
        self.assertEqual(paths.remove_quotes(" 'abc\"  "), " 'abc\"  ")
        self.assertEqual(paths.remove_quotes(' " abc " '), " abc ")
        self.assertEqual(paths.add_quotes(" 'abc' ", "'"), " 'abc' ")
        self.assertEqual(paths.transform_quoted_path(' "C:/a" ', paths.to_msys), ' "/c/a" ')

    def test_variable_boundaries_and_syntax(self) -> None:
        env = {"USERPROFILE": r"C:\Users\Me", "APPDATA": r"C:\Users\Me\AppData\Roaming"}
        for style, expected in (("cmd", r"%APPDATA%\a"), ("PowerShell", r"$env:APPDATA\a"),
                                ("Bash", "$APPDATA/a")):
            short = paths.shorten_environment("c:/users/Me/AppData/Roaming/a", style, env)
            self.assertEqual(short, expected)
            self.assertEqual(paths.expand_environment(short, env), env["APPDATA"] + "\\a")
        self.assertEqual(paths.shorten_environment("C:/Users/MeToo", "cmd", env), "C:/Users/MeToo")
        self.assertEqual(paths.expand_environment("$UNKNOWN/a", env), "$UNKNOWN/a")

    def test_home_round_trips(self) -> None:
        home = r"C:\Users\Me"
        absolute = home + r"\my docs\a"
        for value in ("~/my docs/a", "%USERPROFILE%/my docs/a", "$env:USERPROFILE/my docs/a",
                      "$HOME/my docs/a", absolute, "file:///C:/Users/Me/my%20docs/a"):
            self.assertEqual(paths.home_path(value, "Absolute", home=home), absolute)
            self.assertEqual(paths.home_path(value, "~", home=home), "~/my docs/a")
            self.assertEqual(paths.home_path(value, "cmd", home=home), r"%USERPROFILE%\my docs\a")
        self.assertEqual(paths.home_path(home, "PowerShell", home=home), "$env:USERPROFILE")
        self.assertEqual(paths.home_path("~/x", "Bash", home="/home/me"), "$HOME/x")
        self.assertEqual(paths.home_path("$HOME/x", "Absolute", home="/home/me"), "/home/me/x")
        self.assertEqual(paths.home_path(r"C:\Users\Me2", "~", home=home), r"C:\Users\Me2")
        self.assertEqual(paths.home_path("~", "Absolute"), str(Path.home()))


class TextTests(unittest.TestCase):
    def test_alphabets_and_irreversible_case(self) -> None:
        original = ascii_letters + digits
        for style in text.LETTER_STYLES:
            styled = text.style_letters(original, style)
            plain = text.plain_letters(styled)
            with self.subTest(style=style):
                self.assertEqual(plain.lower(), original.lower())
                if style not in {"Squared", "Negative squared", "Negative circled", "Superscript"}:
                    self.assertEqual(plain, original)
        self.assertEqual(text.plain_letters("🅰ⓩℬ𝐮𝟛❽全！㎏"), "AzBu38全！㎏")
        self.assertEqual(text.plain_letters("🅰️ ☀️"), "A ☀️")
        for style in text.LETTER_STYLES:
            with self.subTest(target=style):
                self.assertEqual(text.style_letters("𝟙②３Ⓐℬ🅲𝒶𝔟ｃ！中", style),
                                 text.style_letters("123ABCabc！中", style))

    def test_width_and_spaces(self) -> None:
        narrow = "A 1! ｶﾞﾊﾟ"
        self.assertEqual(text.to_fullwidth(narrow), "Ａ　１！　ガパ")
        self.assertEqual(text.to_halfwidth(text.to_fullwidth(narrow)), narrow)
        self.assertEqual(text.normalize_spaces("a\xa0\u2007\u202f\u3000b\t\n"), "a    b\t\n")
        self.assertEqual(text.expand_ligatures("ﬀ ﬁ ﬂ ﬃ ﬄ ﬅ ﬆ"), "ff fi fl ffi ffl st st")

    def test_case_with_accents_apostrophes_and_cyrillic(self) -> None:
        self.assertEqual(text.title_words("e\u0301COLE déjà ПРИВЕТ don't ǳUNGLE"),
                         "E\u0301cole Déjà Привет Don't ǲungle")

    def test_pdf_and_lines(self) -> None:
        self.assertEqual(text.clean_pdf("oﬃce\xa0text\u200e\r\nwraps.\x02\n中\n文。\nNext"),
                         "office text wraps.\n中文。\nNext")
        self.assertEqual(text.clean_pdf("hy\u00ad\nphen hy-\nphen"), "hyphen hy-phen")
        self.assertEqual(text.clean_pdf("par\x02\nagraph"), "paragraph")
        self.assertEqual(text.map_lines(" a\r\n\r\n b \n", str.strip), "a\r\n\r\nb\n")
        self.assertEqual(text.remove_blank_lines("\r\n a\r\n \t\r\nb\n  "), " a\r\nb\n")
        self.assertEqual(text.expand_tabs("中\tX\t", 4), "中  X   ")

    def test_hostname(self) -> None:
        self.assertEqual(text.url_hostname("https://user:pass@sub.example.com:443/path"), "sub.example.com")
        self.assertEqual(text.url_hostname("https://[2001:db8::1]:8080/"), "2001:db8::1")
        self.assertEqual(text.url_hostname("例子.测试/a"), "例子.测试")
        self.assertEqual(text.url_hostname("https://[invalid"), "https://[invalid")


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(ConfigStore, "directory", return_value=directory))
        self.window = TextProcessor()
        self.addCleanup(self.window.close)

    def test_editor_font_sizes(self) -> None:
        fixed_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        fixed_font.setPointSizeF(self.window.font().pointSizeF() - 2)
        with patch.object(QFontDatabase, "systemFont", return_value=fixed_font):
            window = TextProcessor()
        self.addCleanup(window.close)
        expected = window.font() if sys.platform == "darwin" else fixed_font
        for editor in (window.source, window.result):
            self.assertEqual(editor.document().defaultFont().pointSizeF(), expected.pointSizeF())

    def test_settings_persist_across_windows_and_merge_independent_changes(self) -> None:
        store = ConfigStore("text-processor.yaml")
        self.assertFalse(store.path.exists())
        self.assertTrue(self.window.chain.isChecked())
        self.assertEqual(self.window.variable_syntax.currentText(), "cmd" if sys.platform == "win32" else "Bash")
        other = TextProcessor()
        self.addCleanup(other.close)
        self.window.chain.click()
        other.variable_syntax.setCurrentText("PowerShell")
        self.assertEqual(store.load(), {"use_result_for_next_operation": False, "variable_syntax": "PowerShell"})
        self.window.close()
        other.close()
        reopened = TextProcessor()
        self.addCleanup(reopened.close)
        self.assertFalse(reopened.chain.isChecked())
        self.assertEqual(reopened.variable_syntax.currentText(), "PowerShell")

    @patch("utils.qt_clipboard._finder_paths", return_value=[])
    def test_startup_clipboard_preserves_text_and_prefers_native_files(self, _finder: Mock) -> None:
        clipboard = QApplication.clipboard()
        self.addCleanup(clipboard.clear)
        text = QMimeData()
        text.setText('"/tmp/一 a"\nfile:///tmp/b%20c')
        files = QMimeData()
        files.setUrls([QUrl.fromLocalFile("/tmp/一 a"), QUrl.fromLocalFile("/tmp/b c")])
        files.setText("display names")
        unsupported = QMimeData()
        unsupported.setData("application/octet-stream", b"data")
        first, second = (str(Path("/tmp") / name) for name in ("一 a", "b c"))
        for payload, expected in ((text, text.text()), (files, f"{first}\n{second}"), (unsupported, "")):
            clipboard.setMimeData(payload)
            with patch("text_processor.window.QMessageBox.warning") as warning:
                window = TextProcessor(from_clipboard=True)
                self.assertEqual(warning.call_count, int(payload is unsupported))
            try:
                self.assertEqual(window.source.toPlainText(), expected)
                self.assertEqual(window.result.toPlainText(), expected)
            finally:
                window.close()

    def click(self, label: str) -> None:
        button = next(b for b in self.window.findChildren(QPushButton) if (b.accessibleName() or b.text()) == label)
        button.click()

    def select(self, label: str) -> None:
        box = next(c for c in self.window.findChildren(QComboBox) if c.findText(label) >= 0)
        box.setCurrentText(label)

    def test_toolbar_and_group_layout(self) -> None:
        self.window.show()
        tabs = self.window.findChild(QTabWidget)
        assert tabs is not None
        buttons = {b.text(): b for b in self.window.findChildren(QPushButton)}
        get_paths = buttons["Load paths from clipboard"]
        paste = buttons["Load text from clipboard"]
        wrap = next(c for c in self.window.findChildren(QCheckBox) if c.text() == "Word wrap")
        self.assertTrue(get_paths.font().bold() and paste.font().bold())
        self.assertEqual((get_paths.styleSheet(), paste.styleSheet()), ("", ""))
        self.assertIn("background-color", buttons["Copy result"].styleSheet())
        self.assertLess(get_paths.geometry().right(), paste.x())
        self.assertTrue(any(frame.frameShape() == QFrame.Shape.VLine
                            and wrap.geometry().right() < frame.x() < get_paths.x()
                            and wrap.geometry().contains(wrap.x(), frame.geometry().center().y())
                            for frame in self.window.findChildren(QFrame)))
        for i in range(tabs.count()):
            tabs.setCurrentIndex(i)
            QApplication.processEvents()
            self.assertTrue(get_paths.isVisible() and paste.isVisible())
            page = tabs.currentWidget()
            if tabs.tabText(i) == "Letter Style":
                controls = [*page.findChildren(QComboBox), *page.findChildren(QPushButton)]
            elif tabs.tabText(i) == "Lines":
                controls = [page.findChildren(QComboBox)[-1], *page.findChildren(QSpinBox),
                            *(buttons[name] for name in ("Indent", "Unindent", "Tabs to spaces"))]
            else:
                continue
            center_y = controls[0].geometry().center().y()
            for control in controls:
                self.assertTrue(control.geometry().top() <= center_y <= control.geometry().bottom())
                self.assertTrue(page.rect().contains(control.geometry()))
                self.assertGreaterEqual(control.width(), control.minimumSizeHint().width())

    def test_spaced_letters_and_home_actions(self) -> None:
        self.window.source.setPlainText("t h i s  i s   a")
        self.select("Join spaced letters")
        self.click("Apply")
        self.assertEqual(self.window.result.toPlainText(), "this is a")
        self.click("Clear all")
        self.window.source.setPlainText("~/folder")
        self.click("To absolute")
        self.assertEqual(self.window.result.toPlainText(), str(Path.home() / "folder"))
        self.select("Bash")
        self.click("To home variable")
        self.assertEqual(self.window.result.toPlainText(), "$HOME/folder")
        self.click("To ~")
        self.assertEqual(self.window.result.toPlainText(), "~/folder")

    def test_drop_files_appends_native_paths_to_input(self) -> None:
        self.window.show()
        source = self.window.source
        self.window.result.setPlainText("previous result")
        source.setPlainText("existing input\n")
        previous_names: list[str] = []
        for platform, target, urls, expected, file_names in (
            ("darwin", source.viewport(), ["file:///Users/me/My%20file%2520"], "/Users/me/My file%20", "My file%20"),
            ("win32", self.window, ["file:///C:/a%20b", "file://nas/share/资料"], "C:\\a b\n\\\\nas\\share\\资料",
             "a b\n资料"),
            ("linux", self.window.result.viewport(), ["file:///tmp/a%23b", "https://example.org",
                                                      "file:///tmp/a%5Cb"], "/tmp/a#b\n/tmp/a\\b", "a#b\na\\b"),
        ):
            with self.subTest(platform=platform), patch("utils.qt_clipboard.sys", platform=platform):
                before = source.toPlainText()
                mime = QMimeData()
                mime.setUrls([QUrl(url) for url in urls])
                mime.setText("display names")
                args = (QPoint(2, 2), Qt.DropAction.CopyAction | Qt.DropAction.MoveAction, mime,
                        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
                for event in (QDragEnterEvent(*args), QDragMoveEvent(*args), QDropEvent(*args)):
                    QApplication.sendEvent(target, event)
                    self.assertTrue(event.isAccepted())
                    self.assertEqual(event.dropAction(), Qt.DropAction.CopyAction)
                expected_source = before.rstrip("\n") + "\n" + expected
                self.assertEqual(source.toPlainText(), expected_source)
                self.assertEqual(self.window.result.document().toRawText(), source.document().toRawText())
                self.click("Keep file names only")
                self.assertEqual(self.window.result.toPlainText(),
                                 "\n".join(("existing input", *previous_names, file_names)))
                self.assertEqual(source.toPlainText(), expected_source)
                previous_names.append(file_names)
                source.undo()
                self.assertEqual(source.toPlainText(), before)
                source.redo()

    def test_keep_file_names_from_pasted_paths(self) -> None:
        original = "\n".join(('"C:/Work/report.tar.gz"', r"\\nas\share\folder\\",
                              "file:///tmp/%20资料%23.txt%20", "", "/"))
        self.window.source.setPlainText(original)
        self.click("Keep file names only")
        self.assertEqual(self.window.result.toPlainText(), "report.tar.gz\nfolder\n 资料#.txt \n\n")
        self.assertEqual(self.window.source.toPlainText(), original)

    def test_clipboard_chaining_wrap_and_clearing(self) -> None:
        original = ' "file:///C:/a%20b" \n' + r"\\nas\share"
        QApplication.clipboard().setText(original)
        self.click("Load text from clipboard")
        self.assertEqual(self.window.result.toPlainText(), original)
        self.click("Quick clean paths")
        self.assertEqual(self.window.result.toPlainText(), "C:/a b\n//nas/share")
        self.assertTrue(self.window.chain.isChecked())
        self.click("Indent")
        self.assertEqual(self.window.result.toPlainText(), "    C:/a b\n    //nas/share")
        self.window.chain.setChecked(False)
        self.click("Indent")
        expected = "\n".join("    " + line for line in original.split("\n"))
        self.assertEqual(self.window.result.toPlainText(), expected)
        self.assertEqual(self.window.source.toPlainText(), original)
        wrap = next(c for c in self.window.findChildren(QCheckBox) if c.text() == "Word wrap")
        self.assertTrue(wrap.isChecked())
        wrap.click()
        self.assertEqual(self.window.result.lineWrapMode(), QPlainTextEdit.LineWrapMode.NoWrap)
        self.assertTrue(self.window.result.isReadOnly())
        self.click("Clear result")
        self.assertEqual(self.window.result.toPlainText(), "")
        self.assertEqual(self.window.source.toPlainText(), original)
        self.window.chain.setChecked(True)
        self.click("Quick clean paths")
        self.assertEqual(self.window.result.toPlainText(), "C:/a b\n//nas/share")
        self.click("Clear all")
        self.assertEqual(self.window.source.toPlainText(), "")
        self.assertEqual(self.window.result.toPlainText(), "")

    def test_paste_syncs_whole_input_after_replacing_selection(self) -> None:
        source = self.window.source
        source.setPlainText("before OLD after")
        self.assertTrue(source.find("OLD"))
        self.window.result.setPlainText("stale")
        self.window.chain.setChecked(False)
        QApplication.clipboard().setText("two\xa0words\n第二行")
        self.click("Load text from clipboard")
        self.assertEqual(source.document().toRawText(), "before two\xa0words\u2029第二行 after")
        self.assertEqual(self.window.result.document().toRawText(), source.document().toRawText())

    def test_load_text_warns_on_blank_or_nontext_clipboard_and_allows_retry(self) -> None:
        clipboard = QApplication.clipboard()
        self.addCleanup(clipboard.clear)
        self.window.source.setPlainText("input")
        self.window.source.selectAll()
        self.window.result.setPlainText("result")
        image = QMimeData()
        image.setData("image/png", b"image data")
        files = QMimeData()
        files.setUrls([QUrl.fromLocalFile("/tmp/example.txt")])
        blank = QMimeData()
        blank.setText(" \t\n\u3000")
        clipboard.clear()
        with patch("text_processor.window.QMessageBox.warning") as warning:
            for payload in (None, blank, image, files):
                if payload is not None:
                    clipboard.setMimeData(payload)
                self.click("Load text from clipboard")
                warning.assert_called_once_with(
                    self.window, "Load text from clipboard", "No non-blank text found on the clipboard."
                )
                warning.reset_mock()
                self.assertEqual(self.window.source.toPlainText(), "input")
                self.assertEqual(self.window.result.toPlainText(), "result")
            clipboard.setText("  重试成功 \n")
            self.click("Load text from clipboard")
            warning.assert_not_called()
            self.assertEqual(self.window.source.toPlainText(), "  重试成功 \n")
            self.assertEqual(self.window.result.toPlainText(), "  重试成功 \n")

    def test_editor_paste_of_empty_text_keeps_selection_and_result(self) -> None:
        source = self.window.source
        source.setPlainText("selected input")
        source.selectAll()
        self.window.result.setPlainText("previous result")
        clipboard = QApplication.clipboard()
        self.addCleanup(clipboard.clear)
        clipboard.setText("")
        with patch("text_processor.editor.QMessageBox.warning") as warning:
            source.paste()
            warning.assert_called_once()
            files = QMimeData()
            files.setUrls([QUrl.fromLocalFile("/example")])
            clipboard.setMimeData(files)
            source.paste()
            self.assertEqual(warning.call_count, 2)
        self.assertEqual(source.textCursor().selectedText(), "selected input")
        self.assertEqual(self.window.result.toPlainText(), "previous result")
        clipboard.setText("new input")
        source.paste()
        self.assertEqual(source.toPlainText(), "new input")
        self.assertEqual(self.window.result.toPlainText(), "new input")

    @patch("utils.qt_clipboard.sys", platform="win32")
    def test_get_paths_preserves_native_separators_in_both_editors(self, _platform: Mock) -> None:
        clipboard = QApplication.clipboard()
        mime = QMimeData()
        mime.setUrls([QUrl("file:///C:/a%20b/report%2520.txt"), QUrl("file://nas/share/资料"),
                      QUrl("file://localhost/D:/folder"), QUrl("file://localhost/share/doc")])
        mime.setText("Explorer display names")
        clipboard.setMimeData(mime)
        self.window.source.setPlainText("original")
        self.window.result.setPlainText("previous result")
        self.click("Load paths from clipboard")
        self.assertEqual(self.window.source.toPlainText(), "\n".join(
            [r"C:\a b\report%20.txt", r"\\nas\share\资料", r"D:\folder", r"\\localhost\share\doc"]))
        self.assertEqual(clipboard.text(), "Explorer display names")
        self.assertEqual(self.window.result.toPlainText(), self.window.source.toPlainText())
        self.assertEqual(len(clipboard.mimeData().urls()), 4)
        clipboard.setText('"C:\\a b.txt"\r\n"file://nas/share/x%20y"\r\n' + r"'file://D:\mix/one\\two'")
        self.click("Load paths from clipboard")
        source = "C:\\a b.txt\n//nas/share/x y\n" + r"D:\mix/one\\two"
        self.assertEqual(self.window.source.toPlainText(), source)
        self.assertEqual(self.window.result.toPlainText(), source)
        with patch("text_processor.window.QMessageBox.warning") as warning:
            for content in ("unrelated", "", "https://example.com/"):
                clipboard.setText(content)
                self.click("Load paths from clipboard")
                warning.assert_called_once_with(
                    self.window, "Load paths from clipboard", "No file paths found on the clipboard."
                )
                warning.reset_mock()
                self.assertEqual(self.window.result.toPlainText(), source)
                self.assertEqual(self.window.source.toPlainText(), source)
            clipboard.setText(r"C:\new.txt")
            self.click("Load paths from clipboard")
            warning.assert_not_called()
            self.assertEqual(self.window.source.toPlainText(), r"C:\new.txt")
            self.assertEqual(self.window.result.toPlainText(), r"C:\new.txt")

    def test_copy_as_path_fallback_when_urls_have_no_local_files(self) -> None:
        clipboard = QApplication.clipboard()
        self.addCleanup(clipboard.clear)
        for platform, source, expected in (
            ("win32", '"C:\\工作 A\\a.txt"\r\n"\\\\nas\\share\\b.txt"', [r"C:\工作 A\a.txt", r"\\nas\share\b.txt"]),
            ("linux", "'/tmp/a b'\nfile:///tmp/%2520", ["/tmp/a b", "/tmp/%20"]),
            ("darwin", "/Users/me/a b\n/Users/me/二", ["/Users/me/a b", "/Users/me/二"]),
        ):
            with (self.subTest(platform=platform), patch("utils.qt_clipboard.sys", platform=platform),
                  patch("utils.qt_clipboard._finder_paths", return_value=[])):
                mime = QMimeData()
                mime.setUrls([QUrl("https://example.org/display")])
                mime.setData("text/plain;charset=utf-8", source.encode("utf-8"))
                clipboard.setMimeData(mime)
                self.assertEqual(read_clipboard_paths(), (source, expected))
                self.assertEqual(read_clipboard_paths(parse_text_paths=False), (source, []))

    @patch("utils.qt_clipboard.sys", platform="linux")
    def test_linux_file_manager_clipboard_formats(self, _platform: Mock) -> None:
        clipboard = QApplication.clipboard()
        self.addCleanup(clipboard.clear)
        kind = "x-special/gnome-copied-files"
        urls = ["file:///home/me/Notes%20%E4%B8%AD", "file:///tmp/100%2520",
                "sftp://host/remote", "file:///tmp/a%5Cb"]
        expected = "/home/me/Notes 中\n/tmp/100%20\n/tmp/a\\b"
        for form in ("uri-list", "copy", "cut", "legacy", "kde"):
            with self.subTest(form=form):
                mime = QMimeData()
                if form == "uri-list":
                    mime.setUrls([QUrl(url) for url in urls])
                    mime.setData(kind, b"copy\nfile:///tmp/duplicate")
                    mime.setData("application/x-kde4-urilist", b"file:///tmp/other")
                elif form == "kde":
                    mime.setData("application/x-kde4-urilist", ("\r\n".join(urls) + "\r\n").encode())
                    mime.setData("application/x-kde-cutselection", b"1")
                elif form == "legacy":
                    mime.setText("\r\n".join(["x-special/nautilus-clipboard", "copy", *urls]))
                else:
                    mime.setData(kind, "\n".join([form, *urls]).encode("utf-8"))
                    mime.setText("display names")
                clipboard.setMimeData(mime)
                self.click("Load paths from clipboard")
                self.assertEqual(self.window.source.toPlainText(), expected)
                self.assertEqual(self.window.result.toPlainText(), expected)
                self.assertIs(clipboard.mimeData(), mime)

    @patch("utils.qt_clipboard.sys", platform="darwin")
    def test_finder_prefers_native_list_then_item_plists_then_file_urls(self, _platform: Mock) -> None:
        native = Mock()
        board = native.NSPasteboard.generalPasteboard.return_value
        board.types.return_value = ["NSFilenamesPboardType"]
        values = ["/Users/甲/file%20 ", r"/Users/甲/a\b"]
        board.propertyListForType_.return_value = values
        mime = QMimeData()
        mime.setUrls([QUrl("file:///Users/a/other%20folder")])
        QApplication.clipboard().setMimeData(mime)
        with patch.dict(sys.modules, {"AppKit": native}):
            self.click("Load paths from clipboard")
            self.assertEqual(self.window.result.toPlainText(), "\n".join(values))
            self.assertEqual(self.window.source.toPlainText(), "\n".join(values))
            board.propertyListForType_.return_value = None
            first, second = Mock(), Mock()
            for item in (first, second):
                item.types.return_value = ["NSFilenamesPboardType"]
            first.dataForType_.return_value = plistlib.dumps(values[:1], fmt=plistlib.FMT_BINARY)
            second.dataForType_.return_value = b"invalid"
            second.stringForType_.return_value = plistlib.dumps(values[1:]).decode()
            board.pasteboardItems.return_value = [first, second]
            self.click("Load paths from clipboard")
            self.assertEqual(self.window.source.toPlainText(), "\n".join(values))
            self.assertEqual(self.window.result.toPlainText(), "\n".join(values))
            board.pasteboardItems.return_value = []
            self.click("Load paths from clipboard")
            self.assertEqual(self.window.result.toPlainText(), "/Users/a/other folder")
            self.assertEqual(self.window.source.toPlainText(), "/Users/a/other folder")

    def test_dedicated_tabs_actions_and_reset_from_current_input(self) -> None:
        tabs = self.window.findChild(QTabWidget)
        assert tabs is not None
        pages = {tabs.tabText(i): tabs.widget(i) for i in range(tabs.count())}

        def press(page: str, label: str) -> None:
            tabs.setCurrentWidget(pages[page])
            next(b for b in tabs.currentWidget().findChildren(QPushButton) if b.text() == label).click()

        self.window.source.setPlainText("hello\xa0world\ncontinues.")
        press("Text", "Clean copied PDF text")
        self.assertEqual(self.window.result.toPlainText(), "hello world continues.")
        self.window.source.setPlainText("edited\xa0input")
        self.click("Reset")
        self.assertEqual(self.window.result.document().toRawText(), "edited\xa0input")
        styles = pages["Letter Style"].findChild(QComboBox)
        assert styles is not None
        self.assertEqual(styles.currentData(), "Normal")
        self.assertEqual(styles.count(), len(text.LETTER_STYLES))
        for i, style in enumerate(text.LETTER_STYLES):
            self.assertEqual(styles.itemData(i), style)
            self.assertEqual(styles.itemText(i).split(), [*style.split(), text.style_letters("123ABCabc", style)])
        styles.setCurrentIndex(styles.findData("Bold"))
        press("Letter Style", "Style letters and digits")
        self.assertIn("𝐞", self.window.result.toPlainText())
        styles.setCurrentIndex(styles.findData("Circled"))
        press("Letter Style", "Style letters and digits")
        self.assertIn("ⓔ", self.window.result.toPlainText())
        styles.setCurrentIndex(0)
        press("Letter Style", "Style letters and digits")
        self.assertEqual(self.window.result.document().toRawText(), "edited\xa0input")
        press("Letter Style", "Restore plain letters and digits")
        self.assertEqual(self.window.result.document().toRawText(), "edited\xa0input")
        self.window.chain.setChecked(False)
        self.window.source.setPlainText("https://a.example/path\nhttps://b.example/x")
        press("URL", "Extract URL hostnames")
        self.assertEqual(self.window.result.toPlainText(), "a.example\nb.example")
        self.click("Apply result to input")
        self.assertEqual(self.window.source.toPlainText(), "a.example\nb.example")
        self.assertEqual(self.window.result.toPlainText(), "a.example\nb.example")
        self.window.source.clear()
        self.click("Reset")
        self.assertEqual(self.window.result.toPlainText(), "")

    def test_regex_chains_and_keeps_failed_edit(self) -> None:
        self.window.source.setPlainText("one\xa0TWO")
        self.click("Indent")
        dialog = self.window.regex
        dialog.match_case.setChecked(False)
        dialog.pattern.setText(r"(?P<first>ONE)\xa0(TWO)")
        dialog.replacement.setText(r"\2 \g<first>")
        dialog._replace()
        self.assertEqual(self.window.result.toPlainText(), "    TWO one")
        dialog.replacement.setText(r"\g<absent>")
        dialog._replace()
        self.assertTrue(dialog.error.text())
        self.assertEqual(self.window.result.toPlainText(), "    TWO one")
        self.assertEqual(self.window.source.document().toRawText(), "one\xa0TWO")
