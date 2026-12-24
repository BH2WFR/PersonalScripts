"""Terminal path input, including space-separated file manager drops."""

from contextlib import redirect_stdout
import glob
from io import StringIO
import os
from pathlib import Path
import shlex
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils import Console, Input, Paths  # noqa: E402
from utils.path_text import TerminalPathBatch, decode_terminal_path, split_terminal_paths  # noqa: E402


MAC_DROP = r"/Users/demo/Downloads/项目\ 指南（2026\ 年\ 10\ 月）.pdf"
MAC_PATH = "/Users/demo/Downloads/项目 指南（2026 年 10 月）.pdf"


class InputPathTests(unittest.TestCase):
    def _check_paths(
        self, text: str, expected: list[str], *, answer: str | None = None,
        platform: str = "win32", interactive: bool = True,
    ) -> None:
        """Exercise the real line reader and menu, including its Enter default."""
        with (
            patch("sys.stdin", StringIO(text)),
            patch("sys.platform", platform),
            patch.object(Console, "has_interactive_input", return_value=interactive),
            patch("builtins.input", side_effect=[] if answer is None else [answer]) as prompt,
            redirect_stdout(StringIO()),
        ):
            result = Input.resolve_input_paths_multi(validate_exists=False, expand_env_vars=False)
        self.assertEqual(prompt.call_count, int(answer is not None))
        self.assertEqual(result, [os.path.abspath(path) for path in expected])

    def test_explorer_drop_preserves_backslashes_and_quoted_spaces(self) -> None:
        self._check_paths('"C:\\Program Files" C:\\Program_Files\\\n',
                          [r"C:\Program Files", "C:\\Program_Files\\"], answer="")
        self._check_paths(r'"\\server\shared docs\"   "C:\other docs\"',
                          ["\\\\server\\shared docs\\", "C:\\other docs\\"], answer="")
        self._check_paths("C:\\folder\\ D:\\other\\", ["C:\\folder\\", "D:\\other\\"], answer="")

    def test_explorer_plain_text_multiline_defaults_to_one_per_line(self) -> None:
        paths = ["C:\\Program Files\\", "C:\\Program_Files\\", r"C:\a'a"]
        text = "\r\n".join(paths) + "\r\n"
        with (
            patch("sys.platform", "win32"),
            patch("sys.stdin", StringIO(text)),
            patch.object(Console, "has_interactive_input", return_value=True),
            patch("builtins.input", side_effect=[""]) as prompt,
            redirect_stdout(StringIO()),
        ):
            self.assertEqual(Input._read_path_fields("Paths"), paths)
            prompt.assert_called_once()
        self._check_paths(text, paths, answer="")

    def test_macos_single_path_in_both_prompts(self) -> None:
        with (
            patch("sys.platform", "darwin"),
            patch.object(Console, "has_interactive_input", return_value=True),
            patch("builtins.input", side_effect=[MAC_DROP, "", MAC_PATH, r"new\ copy.pdf", "e"]),
            patch.object(Input, "_path_status", return_value=(False, False)),
            redirect_stdout(StringIO()),
        ):
            self.assertEqual(Input.resolve_input_path("", validate_exists=False), os.path.abspath(MAC_PATH))
            self.assertEqual(Input.resolve_input_path("", validate_exists=False), os.path.abspath(MAC_PATH))
            self.assertEqual(Input.resolve_output_path("default.pdf"), os.path.abspath("new copy.pdf"))
        self._check_paths(MAC_DROP, [MAC_PATH], platform="darwin", answer="")
        self._check_paths(f"{MAC_DROP}\n'/tmp/other file'\n{MAC_PATH}\n",
                          [MAC_PATH, "/tmp/other file"], platform="darwin", answer="")

    def test_macos_dragged_list(self) -> None:
        first = "/Users/demo/Downloads/folder"
        last = "/Users/demo/Downloads/app-macos-aarch64.dmg"
        line = f"  {first} {MAC_DROP} {last}  "
        fields = split_terminal_paths(line, platform="darwin")
        self.assertEqual(fields, [first, MAC_DROP, last])
        self.assertEqual([decode_terminal_path(field, platform="darwin") for field in fields],
                         [first, MAC_PATH, last])
        self._check_paths(line, [first, MAC_PATH, last], platform="darwin", answer="m")
        self._check_paths(f'"one file" {MAC_DROP}  three', ["one file", MAC_PATH, "three"],
                          platform="darwin", answer="")
        self._check_paths(r"one\ path with spaces", ["one path", "with", "spaces"], platform="darwin", answer="m")
        self._check_paths(r"one\ path with spaces", ["one path with spaces"], platform="darwin", answer="s")
        self._check_paths("one two", ["one", "two"], platform="darwin", answer="m")
        self._check_paths(MAC_PATH, [MAC_PATH], platform="darwin", answer="")
        self._check_paths(f"{first} {last}", [first, last], platform="darwin", answer="m")
        self._check_paths(f"{first} {last}", [f"{first} {last}"], platform="darwin", answer="s")
        self._check_paths('"/tmp/one two"', ["/tmp/one two"], platform="darwin")
        self._check_paths(r"one\ \ path", ["one  path"], platform="darwin", answer="")

    def test_posix_escapes_do_not_change_other_backslashes(self) -> None:
        self.assertEqual(decode_terminal_path(MAC_DROP, platform="win32"), MAC_DROP)
        for platform in ("linux", "darwin"):
            with self.subTest(platform=platform):
                self._check_paths(r"/tmp/a\_b\c\ d", [r"/tmp/a\_b\c d"], platform=platform, answer="")
                self.assertEqual(decode_terminal_path(r"/tmp/a\ \(1\)\\b", platform=platform), r"/tmp/a (1)\b")
                self._check_paths(r"/tmp/\[draft\]\#1\,v2\!.pdf", ["/tmp/[draft]#1,v2!.pdf"],
                                  platform=platform, answer="")

    def test_backslash_choices_in_single_input_and_output(self) -> None:
        for platform in ("linux", "darwin"):
            for raw, decoded in ((r"a\\b", r"a\b"), (r"a\ b", "a b"), (r"a\'b", "a'b")):
                with (
                    self.subTest(platform=platform, raw=raw),
                    patch("sys.platform", platform),
                    patch.object(Console, "has_interactive_input", return_value=True),
                    patch("builtins.input", side_effect=[raw, "", raw, "l"]) as prompt,
                    patch.object(Input, "_path_status", return_value=(False, False)),
                    patch.object(Input, "_normalize_path", return_value="result") as normalize,
                    redirect_stdout(StringIO()),
                ):
                    Input.resolve_input_path("", validate_exists=False)
                    Input.resolve_output_path("default.pdf")
                    self.assertEqual(prompt.call_count, 4)
                    self.assertEqual([call.args[0] for call in normalize.call_args_list], [decoded, raw])

    def test_only_ambiguous_backslashes_prompt_once_for_the_whole_batch(self) -> None:
        lines = [r"/tmp/a\ b", r"/tmp/c\\d", r"/tmp/a\'a", r"/tmp/a\b", r'"/tmp/x\\y"']
        for platform in ("linux", "darwin"):
            for answer, expected in (
                ("", ["/tmp/a b", r"/tmp/c\d", "/tmp/a'a", lines[3], r"/tmp/x\\y"]),
                ("l", [*lines[:-1], r"/tmp/x\\y"]),
            ):
                with (
                    self.subTest(platform=platform, answer=answer),
                    patch("sys.platform", platform),
                    patch("sys.stdin", StringIO("\n".join(lines))),
                    patch.object(Console, "has_interactive_input", return_value=True),
                    patch("builtins.input", side_effect=[answer]) as prompt,
                    redirect_stdout(StringIO()),
                ):
                    self.assertEqual(Input._read_path_fields("Paths"), expected)
                    prompt.assert_called_once()
                    self.assertIn("3 ambiguous lines", prompt.call_args.args[0])
            self._check_paths(r'/tmp/a\b' + "\n" + r'"/tmp/x\\y"', [lines[3], r"/tmp/x\\y"], platform=platform)
        self._check_paths(r"\\server\share\folder", [r"\\server\share\folder"])

    def test_mixed_separators_and_escapes_share_one_question(self) -> None:
        lines = [r"a\ b c", r"d\\e", "two words", r"f\\ g", r"h\\\ i"]
        for platform in ("linux", "darwin"):
            for answer, expected in (
                ("", ["a b c", r"d\e", "two words", r"f\ g", r"h\ i"]),
                ("m", ["a b", "c", r"d\e", "two", "words", "f\\", "g", r"h\ i"]),
                ("l", lines),
                ("b", [r"a\ b", "c", r"d\\e", "two", "words", "f\\\\", "g", r"h\\\ i"]),
            ):
                with (
                    self.subTest(platform=platform, answer=answer),
                    patch("sys.platform", platform),
                    patch.object(Console, "has_interactive_input", return_value=True),
                    patch("sys.stdin", StringIO("\n".join(lines))),
                    patch("builtins.input", side_effect=[answer]) as prompt,
                    redirect_stdout(StringIO()),
                ):
                    self.assertEqual(Input._read_path_fields("Paths"), expected)
                    prompt.assert_called_once()
                    self.assertIn("5 ambiguous lines", prompt.call_args.args[0])

    def test_escaped_trailing_space_survives_both_readers(self) -> None:
        for platform in ("linux", "darwin"):
            with (
                self.subTest(platform=platform),
                patch("sys.platform", platform),
                patch("sys.stdin", StringIO("  /tmp/a\\   /tmp/b\\\\   \n")),
                patch.object(Console, "has_interactive_input", return_value=True),
                patch("builtins.input", side_effect=["  /tmp/a\\   ", "", "m"]),
                patch.object(Input, "_normalize_path", return_value="/tmp/a ") as normalize,
                redirect_stdout(StringIO()),
            ):
                Input.resolve_input_path("", validate_exists=False)
                normalize.assert_called_once_with("/tmp/a ", base_dir=".", expand_env_vars=True)
                self.assertEqual(Input._read_path_fields("Paths"), ["/tmp/a ", "/tmp/b\\"])

    def test_literal_apostrophe_in_a_name_is_not_a_quote_boundary(self) -> None:
        for platform in ("win32", "linux", "darwin"):
            with self.subTest(platform=platform):
                self._check_paths("O'Brien Report.pdf", ["O'Brien Report.pdf"], platform=platform, answer="")
                self._check_paths('"O\'Brien Report.pdf"', ["O'Brien Report.pdf"], platform=platform)
                self.assertEqual(decode_terminal_path("James' notes", platform=platform), "James' notes")
        self._check_paths(r"C:\a'a C:\b", [r"C:\a'a", r"C:\b"], answer="")
        self._check_paths(r'''"C:\O'Brien files" C:\a'a''', [r"C:\O'Brien files", r"C:\a'a"], answer="")

    def test_terminal_apostrophes_in_single_and_batch_prompts(self) -> None:
        cases = (
            ("win32", r"C:\a'a", r"C:\a'a"),
            ("darwin", r"/Users/demo/Downloads/a\'a", "/Users/demo/Downloads/a'a"),
            ("linux", r"'/home/demo/a'\''a'", "/home/demo/a'a"),
            ("linux", r"'/home/demo/O'\''Brien notes'", "/home/demo/O'Brien notes"),
        )
        for platform, field, expected in cases:
            with self.subTest(platform=platform, field=field):
                self.assertEqual(decode_terminal_path(field, platform=platform), expected)
                answers = [""] if platform == "darwin" else []
                with (
                    patch("sys.platform", platform),
                    patch.object(Console, "has_interactive_input", return_value=True),
                    patch("builtins.input", side_effect=[field, *answers]),
                    redirect_stdout(StringIO()),
                ):
                    self.assertEqual(Input.resolve_input_path("", validate_exists=False), os.path.abspath(expected))
                self._check_paths(field, [expected], platform=platform, answer="" if answers else None)

    def test_linux_desktop_drop_formats(self) -> None:
        # GNOME, Xfce, MATE and LXQt quote every path. Konsole can mix bare and quoted paths.
        quoted = r"'/home/demo/Desktop' '/home/demo/a vvv' '/home/demo/a'\''a' "
        mixed = r"/tmp/plain '/tmp/O'\''Brien file' /tmp/other "
        kitty = shlex.join(["/tmp/one", "/tmp/Jack's old files", "/tmp/'' two '"])
        self._check_paths(
            "\n".join((quoted, mixed, kitty)),
            ["/home/demo/Desktop", "/home/demo/a vvv", "/home/demo/a'a",
             "/tmp/plain", "/tmp/O'Brien file", "/tmp/other",
             "/tmp/one", "/tmp/Jack's old files", "/tmp/'' two '"],
            platform="linux", answer="",
        )
        self._check_paths(r"/tmp/O\'Brien\ file /tmp/a\ b", ["/tmp/O'Brien file", "/tmp/a b"],
                          platform="linux", answer="m")
        self._check_paths(r"/tmp/O\'Brien\ file /tmp/a\ b", ["/tmp/O'Brien file", "/tmp/a b"],
                          platform="darwin", answer="m")

    def test_spliced_apostrophes_preserve_spaces_and_reject_extra_paths(self) -> None:
        for platform in ("win32", "linux", "darwin"):
            with self.subTest(platform=platform):
                field = r"'A '\'' B'\'''\'' C'"
                self.assertEqual(split_terminal_paths(f"{field} 'next path'", platform=platform),
                                 [field, "'next path'"])
                self.assertEqual(decode_terminal_path(field, platform=platform), "A ' B'' C")
                with self.assertRaises(ValueError):
                    decode_terminal_path(f"{field} 'next path'", platform=platform)

    def test_globs_and_literal_paths_are_validated_and_deduplicated_after_splitting(self) -> None:
        directory = Path(__file__).resolve().parents[1] / "utils"
        literal = directory / "input.py"
        pattern = glob.escape(str(directory)) + "/inpu[t].py"
        other = directory / "path_text.py"
        with (
            patch("sys.stdin", StringIO(f'"{pattern}" "{other}" "{literal}"')),
            patch.object(Console, "has_interactive_input", return_value=True),
            patch("builtins.input", side_effect=[""]),
            redirect_stdout(StringIO()),
        ):
            self.assertEqual(Input.resolve_input_paths_multi(path_type="file", glob=True), [str(literal), str(other)])

    def test_existing_literal_name_can_also_be_a_pattern_or_variable(self) -> None:
        for globbing, text in ((True, "[1].txt"), (False, "$MY_FILE")):
            literal = os.path.abspath(text)
            expanded = os.path.abspath("1.txt")
            for answer, expected in (("", literal), ("e", expanded), (None, literal)):
                with (
                    self.subTest(text=text, answer=answer),
                    patch("sys.stdin", StringIO(text)),
                    patch.object(Console, "has_interactive_input", return_value=answer is not None),
                    patch("builtins.input", side_effect=[] if answer is None else [answer]) as prompt,
                    patch.object(Paths, "resolve_vars", return_value=expanded),
                    patch("os.path.lexists", return_value=True),
                    patch("glob.iglob", return_value=iter([expanded])),
                    redirect_stdout(StringIO()),
                ):
                    paths = Input.resolve_input_paths_multi(
                        glob=globbing, expand_env_vars=not globbing, validate_exists=False,
                    )
                    self.assertEqual(paths, [expected])
                    self.assertEqual(prompt.call_count, int(answer is not None))

    def test_empty_variable_does_not_resolve_to_the_current_directory(self) -> None:
        with (
            patch.object(Paths, "resolve_vars", side_effect=["", "good", ""]),
            patch("os.path.lexists", return_value=False),
            patch("builtins.input", side_effect=["$EMPTY", "good"]),
            patch("sys.stdin", StringIO("$EMPTY\n")),
            redirect_stdout(StringIO()) as output,
        ):
            self.assertEqual(Input.resolve_input_path("", validate_exists=False), os.path.abspath("good"))
            with self.assertRaises(SystemExit) as status:
                Input.resolve_input_paths_multi(validate_exists=False)
        self.assertEqual(status.exception.code, 1)
        self.assertEqual(output.getvalue().count("empty string"), 2)

    def test_expansion_choice_is_shared_only_by_conflicts_in_the_same_batch(self) -> None:
        for answer, expected in (("", ["[1]", "[2]", "3"]), ("e", ["1", "2", "3"])):
            with (
                self.subTest(answer=answer),
                patch("sys.stdin", StringIO("[1]\n[2]\n[3]")),
                patch.object(Console, "has_interactive_input", return_value=True),
                patch("builtins.input", side_effect=[answer]) as prompt,
                patch("os.path.lexists", side_effect=[True, True, False]),
                patch("glob.iglob", side_effect=[[os.path.abspath(name)] for name in "123"]),
                redirect_stdout(StringIO()),
            ):
                paths = Input.resolve_input_paths_multi(glob=True, validate_exists=False)
                self.assertEqual(paths, [os.path.abspath(name) for name in expected])
                prompt.assert_called_once()

    def test_redirected_missing_path_fails_without_prompt(self) -> None:
        with (
            patch("sys.stdin", StringIO("missing\n")),
            patch.object(Input, "_path_status", return_value=(False, False)),
            patch("builtins.input", side_effect=AssertionError("Unexpected prompt")),
            redirect_stdout(StringIO()),
            self.assertRaises(SystemExit) as status,
        ):
            Input.resolve_input_paths_multi()
        self.assertEqual(status.exception.code, 1)

    def test_default_depends_on_platform_and_drive_prefixes(self) -> None:
        line = r"C:\first C:\second"
        self._check_paths(line, [r"C:\first", r"C:\second"], answer="")
        self._check_paths(r"c:\first D:\second", [r"c:\first", r"D:\second"], answer="")
        self._check_paths(line, [line], platform="linux", answer="")
        for text in (r"C:\Program Files", "two words", r"$ENV:HOME\my file"):
            with self.subTest(text=text):
                self._check_paths(text, [text], answer="")

    def test_quotes_default_to_multiple_on_prompting_platforms(self) -> None:
        for platform in ("win32", "linux", "darwin"):
            for quote in ("'", '"'):
                with self.subTest(platform=platform, quote=quote):
                    self._check_paths(f"one   {quote}two words{quote} three",
                                      ["one", "two words", "three"], platform=platform, answer="")

    def test_explicit_choice_overrides_default(self) -> None:
        self._check_paths("first  second first", ["first", "second"], answer="m")
        self._check_paths("first  second", ["first  second"], answer="s")

    def test_windows_counts_colons_even_with_extended_path_prefixes(self) -> None:
        first, second = r"\\?\C:\first", r"\\?\D:\second"
        self._check_paths(f"{first} {second}", [first, second], answer="")

    def test_only_spaces_between_fields_trigger_a_choice(self) -> None:
        self._check_paths('  "one path"  \n', ["one path"])
        self._check_paths("'one path'", ["one path"])
        self._check_paths("plain", ["plain"])
        self._check_paths('first path\n"second path"\n\'third path\'\n',
                          ["first path", "second path", "third path"], answer="")
        self._check_paths("first path\nfirst path\n", ["first path"], answer="")
        self._check_paths("piped path\n", ["piped path"], interactive=False)

    def test_one_choice_for_all_ambiguous_lines_preserves_order(self) -> None:
        text = 'one item\r\n  \r\n"two words"\r\nplain\r\nthree four  five\r\n'
        for platform in ("win32", "linux", "darwin"):
            with self.subTest(platform=platform):
                self._check_paths(text, ["one item", "two words", "plain", "three four  five"],
                                  platform=platform, answer="")
                self._check_paths(text, ["one", "item", "two words", "plain", "three", "four", "five"],
                                  platform=platform, answer="m")
                self._check_paths(text, ["one item", "two words", "plain", "three four  five"],
                                  platform=platform, interactive=False)

    def test_default_uses_evidence_from_later_lines(self) -> None:
        self._check_paths("one two\nC:\\first C:\\second", ["one", "two", r"C:\first", r"C:\second"], answer="")
        self._check_paths('one two\n"three four" five', ["one", "two", "three four", "five"],
                          platform="linux", answer="")

    def test_macos_mixed_pastes_and_drops(self) -> None:
        text = f'/tmp/my file.pdf\n{MAC_DROP} /tmp/b\n"/tmp/c d"\nreport copy.txt'
        self._check_paths(text, ["/tmp/my file.pdf", f"{MAC_PATH} /tmp/b", "/tmp/c d", "report copy.txt"],
                          platform="darwin", answer="")
        self._check_paths(text, ["/tmp/my", "file.pdf", MAC_PATH, "/tmp/b", "/tmp/c d", "report", "copy.txt"],
                          platform="darwin", answer="m")

    def test_macos_batch_keeps_quoted_paths_literal_and_plain_names_ambiguous(self) -> None:
        lines = [r'"C:\Program Files\" "D:\other folder"', r'"/tmp/a\ b" /tmp/c\ d',
                 "My Report.pdf", "/tmp/a b.txt", MAC_DROP]
        batch = TerminalPathBatch(lines, platform="darwin")
        self.assertEqual(batch.ambiguous_count, 5)
        self.assertTrue(batch.prefer_multiple)
        with self.assertRaisesRegex(ValueError, "line 1"):
            batch.decode(split_ambiguous=False)
        self.assertEqual(batch.decode(split_ambiguous=True),
                         ["C:\\Program Files\\", r"D:\other folder", r"/tmp/a\ b", "/tmp/c d",
                          "My", "Report.pdf", "/tmp/a", "b.txt", MAC_PATH])

    def test_separators_and_unicode_whitespace_do_not_damage_names(self) -> None:
        for platform in ("win32", "linux", "darwin"):
            with self.subTest(platform=platform):
                self._check_paths('\t"one path"\t', ["one path"], platform=platform)
                self._check_paths('"one path"\t"two paths"', ["one path", "two paths"], platform=platform, answer="")
                self._check_paths("a\tb", ["a\tb"], platform=platform, answer="s")
                self._check_paths("a\u2028b\nc\u00a0d", ["a\u2028b", "c\u00a0d"], platform=platform)
                with self.assertRaisesRegex(ValueError, "null"):
                    decode_terminal_path("a\0b", platform=platform)

    def test_empty_quotes_do_not_select_the_working_directory(self) -> None:
        self._check_paths('"" "valid path" \'\'', ["valid path"], answer="")
        with patch("builtins.input", side_effect=['""', '"a file"']), redirect_stdout(StringIO()):
            self.assertEqual(Input.resolve_input_path("", validate_exists=False), os.path.abspath("a file"))

    def test_invalid_single_path_reprompts_even_without_existence_checks(self) -> None:
        for platform in ("win32", "linux", "darwin"):
            for text in ('a "n" c', "a 'n' c", '"a" "b"', "'a' 'b'", '""nested""', "'unpaired", r"'a'\''b"):
                with (
                    self.subTest(text=text, platform=platform),
                    patch("sys.platform", platform),
                    patch("builtins.input", side_effect=[text, "'a path'"]),
                    redirect_stdout(StringIO()) as output,
                ):
                    self.assertEqual(Input.resolve_input_path("", validate_exists=False), os.path.abspath("a path"))
                    self.assertIn("Invalid path", output.getvalue())

    def test_multiple_colons_are_invalid_only_on_windows(self) -> None:
        for value in (r"C:\a D:\b", r'"C:\a:b"', "no:drive:prefix"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "colon"):
                decode_terminal_path(value, platform="win32")
        for platform in ("darwin", "linux"):
            self.assertEqual(decode_terminal_path("a:b:c", platform=platform), "a:b:c")
        with (
            patch("sys.platform", "win32"), patch("builtins.input", side_effect=["a:b:c", "output.pdf"]),
            patch.object(Input, "_path_status", return_value=(False, False)) as check,
            redirect_stdout(StringIO()) as output,
        ):
            self.assertEqual(Input.resolve_output_path("default.pdf"), os.path.abspath("output.pdf"))
            self.assertIn("colon", output.getvalue())
            check.assert_called_once()

    def test_single_choice_validates_the_whole_line_before_any_file_checks(self) -> None:
        with (
            patch("sys.platform", "win32"),
            patch.object(Console, "has_interactive_input", return_value=True),
            patch.object(Input, "read_stdin_multiline", return_value="ok\nC:\\one D:\\two") as read,
            patch("builtins.input", side_effect=["s", "m"]),
            patch.object(Input, "_path_status", return_value=(True, True)) as check,
            redirect_stdout(StringIO()) as output,
        ):
            self.assertEqual(Input.resolve_input_paths_multi(),
                             [os.path.abspath(path) for path in ("ok", r"C:\one", r"D:\two")])
            self.assertIn("Invalid path on line 2", output.getvalue())
            read.assert_called_once()
            self.assertEqual(check.call_count, 3)

    def test_reenter_discards_only_the_unconfirmed_input(self) -> None:
        with (
            patch.object(Console, "has_interactive_input", return_value=True),
            patch.object(Input, "read_stdin_multiline", side_effect=["one two", '"one two"\nthree']),
            patch("builtins.input", side_effect=["r"]),
            redirect_stdout(StringIO()),
        ):
            self.assertEqual(Input._read_path_fields("Paths"), ["one two", "three"])

    def test_malformed_batch_does_not_offer_a_second_invalid_interpretation(self) -> None:
        with (
            patch.object(Console, "has_interactive_input", return_value=True),
            patch.object(Input, "read_stdin_multiline", side_effect=['a b\n\n"incomplete', "valid"]) as read,
            patch("builtins.input", side_effect=["s"]) as prompt,
            redirect_stdout(StringIO()) as output,
        ):
            self.assertEqual(Input._read_path_fields("Paths"), ["valid"])
            self.assertIn("Invalid path on line 3", output.getvalue())
            prompt.assert_called_once()
            self.assertEqual(read.call_count, 2)

    def test_redirected_posix_input_never_reads_answers(self) -> None:
        with (
            patch("sys.platform", "darwin"),
            patch("sys.stdin", StringIO("a\\ b\nc\\\\d\nplain name\n")),
            patch("builtins.input", side_effect=AssertionError("Unexpected prompt")),
            redirect_stdout(StringIO()),
        ):
            self.assertEqual(Input._read_path_fields("Paths"), ["a b", r"c\d", "plain name"])

    def test_invalid_redirected_input_fails_without_retry(self) -> None:
        with (
            patch("sys.stdin", StringIO('ok\n\na "n" c\n')),
            patch("builtins.input", side_effect=AssertionError("Unexpected prompt")),
            redirect_stdout(StringIO()) as output,
            self.assertRaises(SystemExit) as status,
        ):
            Input.resolve_input_paths_multi(validate_exists=False)
        self.assertEqual(status.exception.code, 1)
        self.assertIn("Invalid path on line 3", output.getvalue())


if __name__ == "__main__":
    unittest.main()
