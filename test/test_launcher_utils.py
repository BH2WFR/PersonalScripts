"""Characterize launcher behavior while moving shared logic into utils.

Run with conda run -n base python -m unittest discover -s test -p
test_launcher_utils.py. Fixtures are isolated under the ignored project tmp
directory; no real Conda environment is created or modified.
"""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SPEC = importlib.util.spec_from_file_location("launcher_utils_test_target", ROOT / "run-script.py")
assert SPEC is not None and SPEC.loader is not None
launcher = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = launcher
SPEC.loader.exec_module(launcher)

from launcher import execute as dispatcher
from launcher.catalog import discover_tools


class ScratchCase(unittest.TestCase):
    """Provide an isolated project directory with deterministic launcher config."""

    def setUp(self) -> None:
        """Create only test fixtures within the repository scratch directory."""
        (ROOT / "tmp").mkdir(exist_ok=True)
        directory = tempfile.TemporaryDirectory(prefix="launcher-utils-", dir=ROOT / "tmp")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.enterContext(patch.object(launcher.ConfigStore, "directory", return_value=self.root / "user-config"))
        (self.root / "tools").mkdir()
        (self.root / "deps").mkdir()
        config: dict[str, object] = {
            "launcher": {
                "script-root": "tools", "test": {"enabled": False, "test-root": "test"},
                "requirements-file": "requirements.txt",
                "excluded-paths": [],
                "script-types": {name: {"extension": extension, "color": "CRst"} for name, extension in (
                    ("python", ".py"), ("bash", ".sh"), ("powershell", ".ps1"))},
            },
            "display": {"default-folder-color": "CRst", "test-header-color": "CRst", "additional-header-color": "CRst"},
            "script-name-highlight-pattern": {}, "folder-name-highlight-pattern": {},
            "ignore-list": {"all-platforms": [], "platform-specific": {}},
            "extra-env-paths": {"all-platforms": ["deps", "missing-dep", "./deps"]},
        }
        (self.root / "launcher-config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")


class PathTests(ScratchCase):
    """Retain the launcher's permissive expansion and lexical path behavior."""

    def test_keep_terminal_matches_only_configured_cli_paths(self) -> None:
        (self.root / "launcher-config.yaml").write_bytes((ROOT / "launcher-config.yaml").read_bytes())
        tools = self.root / "tools"
        names = ["filesystem/disk-inventory.py", "others/disk-inventory.py", "filesystem/link-utils-gui.py"]
        for name in names:
            path = tools / name
            path.parent.mkdir(exist_ok=True)
            path.touch()

        def selected() -> set[str]:
            config = launcher._load_launcher_config(str(self.root))
            return {Path(t.relative_path).as_posix() for t in discover_tools(str(tools), config)
                    if t.keep_terminal_after_exit}

        self.assertEqual(selected(), {names[0]})
        override = self.root / "user-config/launcher-config.patch.yaml"
        override.parent.mkdir(exist_ok=True)
        override.write_text("keep-terminal-after-exit: [others/disk-inventory.py, filesystem/link-utils-gui.py]",
                            encoding="utf-8")
        self.assertEqual(selected(), {names[1]})
        override.write_text("keep-terminal-after-exit: []", encoding="utf-8")
        self.assertEqual(selected(), set())

    def test_native_expansion_preserves_undefined_variables_and_literal_placeholders(self) -> None:
        with patch.dict(os.environ, {"LAUNCHER_TEST_ROOT": str(self.root), "LAUNCHER_TEST_HOME": "~"}):
            for text in ("./tools/../deps", "${LAUNCHER_TEST_ROOT}/deps", "${LAUNCHER_UNDEFINED}/x", "{{schema_dir}}/x", "${LAUNCHER_TEST_HOME}/x"):
                with self.subTest(text=text):
                    expanded = os.path.expanduser(os.path.expandvars(text))
                    expected = os.path.abspath(os.path.join(self.root, expanded))
                    self.assertEqual(launcher.Paths.resolve_path(text, self.root), expected)

    def test_preexpanded_input_stays_literal_and_symlink_resolution_is_opt_in(self) -> None:
        with patch.dict(os.environ, {"LAUNCHER_TEST_LITERAL": "expanded"}):
            expected = str(self.root / "${LAUNCHER_TEST_LITERAL}")
            self.assertEqual(launcher.Paths.resolve_path("${LAUNCHER_TEST_LITERAL}", self.root, expand_environment=False), expected)
        with patch.object(Path, "resolve", return_value=Path("/resolved")) as resolve:
            launcher.Paths.resolve_path("dir/../file", self.root)
            resolve.assert_not_called()
            self.assertEqual(launcher.Paths.resolve_path("dir/../file", self.root, resolve_symlinks=True), str(Path("/resolved")))
            resolve.assert_called_once()

    def test_directories_deduplicate_and_report_missing_once(self) -> None:
        file_path = self.root / "plain-file"
        file_path.touch()
        missing: list[str] = []
        result = launcher.Paths.resolve_directories(
            ["deps", "./deps", "missing", "./missing", "plain-file", "tools"],
            self.root, on_missing=missing.append,
        )
        self.assertEqual(result, (str(self.root / "deps"), str(self.root / "tools")))
        self.assertEqual(missing, [str(self.root / "missing"), str(file_path)])

    def test_gui_list_controls_labels_and_headless_discovery_independently(self) -> None:
        """Desktop-dependent CLI exclusions must not acquire a GUI label."""
        path = self.root / "launcher-config.yaml"
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        document["gui-tools-list"] = ["others/viewer.py"]
        document["elevation-needed-list"] = ["others/viewer.py", "others/admin.py"]
        document["ignore-list"]["linux-gui-specific"] = {
            "no-gui": ["others/hook.py"], "wayland": ["others/capture.py"], "x11": [],
        }
        path.write_text(yaml.safe_dump(document), encoding="utf-8")
        for platform_key, desktop in (("windows", None), ("macos", None),
                                      ("linux", "x11"), ("linux", "wayland"), ("linux", "no-gui")):
            with self.subTest(platform=platform_key, desktop=desktop), patch(
                "launcher.catalog._platform_key", return_value=platform_key,
            ), patch.object(launcher.System, "get_linux_gui", return_value=desktop):
                config = launcher._load_launcher_config(str(self.root))
                combined = f" {launcher.FLYellow}[GUI]{launcher.CRst}{launcher.FLCyan}[SUDO]{launcher.CRst}"
                self.assertTrue(launcher._format_script_path(r"others\viewer.py", config).endswith(combined))
                self.assertTrue(launcher._format_script_path("others/admin.py", config).endswith(
                    f" {launcher.FLCyan}[SUDO]{launcher.CRst}"))
                self.assertNotIn("[SUDO]", launcher._format_script_path("others/hook.py", config))
                self.assertNotIn("[GUI]", launcher._format_script_path("others/hook.py", config))
                self.assertIn("[GUI]", launcher._format_script_path("others/viewer.py", config, "test"))
                for name in ("viewer", "hook"):
                    self.assertEqual(config.ignore_spec.match_file(f"others/{name}.py"), desktop == "no-gui")
                self.assertEqual(config.ignore_spec.match_file("others/capture.py"), desktop == "wayland")

    def test_input_tools_have_elevation_labels_only_on_windows(self) -> None:
        config_name = "launcher-config.yaml"
        (self.root / config_name).write_bytes((ROOT / config_name).read_bytes())
        for platform_key in ("windows", "macos"):
            with self.subTest(platform=platform_key), patch("launcher.catalog._platform_key", return_value=platform_key):
                config = launcher._load_launcher_config(str(self.root))
                for entry in ("input-and-text/auto-typer.py", "input-and-text/screen-keyboard.py"):
                    label = launcher._format_script_path(entry, config)
                    self.assertIn("[GUI]", label)
                    self.assertEqual("[SUDO]" in label, platform_key == "windows")
                self.assertIn("[SUDO]", launcher._format_script_path("filesystem/path-in-use.py", config))

    def test_gui_list_patch_replaces_base_list_and_invalid_types_are_reported(self) -> None:
        """Use normal YAML patch semantics and reject malformed GUI declarations."""
        path = self.root / "launcher-config.yaml"
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        document["gui-tools-list"] = ["others/old.py"]
        path.write_text(yaml.safe_dump(document), encoding="utf-8")
        (self.root / "launcher-config.patch.yaml").write_text("invalid: [", encoding="utf-8")
        config = launcher._load_launcher_config(str(self.root))
        self.assertIn("[GUI]", launcher._format_script_path("others/old.py", config))
        patch_path = self.root / "user-config" / "launcher-config.patch.yaml"
        patch_path.parent.mkdir(exist_ok=True)
        patch_path.write_text(yaml.safe_dump({"gui-tools-list": ["others/new.py"]}), encoding="utf-8")
        config = launcher._load_launcher_config(str(self.root))
        self.assertIn("[GUI]", launcher._format_script_path("others/new.py", config))
        self.assertNotIn("[GUI]", launcher._format_script_path("others/old.py", config))
        patch_path.write_text(yaml.safe_dump({"gui-tools-list": "not a list"}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "gui-tools-list"):
            launcher._load_launcher_config(str(self.root))

    def test_config_and_additional_directories_use_shared_resolution(self) -> None:
        config = launcher._load_launcher_config(str(self.root))
        self.assertEqual(config.script_root, str(self.root / "tools"))
        self.assertEqual(config.test_root, str(self.root / "test"))
        self.assertEqual(config.requirements_file, str(self.root / "requirements.txt"))
        self.assertEqual(config.extra_env_paths, (str(self.root / "deps"),))
        raw = os.pathsep.join([" deps ", "", "./deps", "missing", "./missing", "tools"])
        stderr = io.StringIO()
        with patch.object(launcher.ConfigStore, "load", return_value={"additional-paths": ["deps", "./deps", "missing", "./missing", "tools"]}), contextlib.redirect_stderr(stderr):
            paths = launcher._resolve_additional_directories(str(self.root), config)
        self.assertEqual(paths, [str(self.root / "deps"), str(self.root / "tools")])
        self.assertEqual(stderr.getvalue().count("Ignoring missing additional directory:"), 1)

    def test_prepend_path_preserves_duplicates_order_and_empty_path_behavior(self) -> None:
        for original in (None, "", "old-path"):
            with self.subTest(original=original), patch.dict(os.environ, clear=True):
                if original is not None:
                    os.environ["PATH"] = original
                launcher.Environment.prepend_path(())
                self.assertEqual(os.environ.get("PATH"), original)
                launcher.Environment.prepend_path(("first", "first", "second"))
                expected = os.pathsep.join(["first", "first", "second", *([original] if original else [])])
                self.assertEqual(os.environ["PATH"], expected)


class CondaTests(ScratchCase):
    """Preserve environment selection, JSON discovery, errors, and the fast path."""

    def test_current_environment_needs_no_conda_or_version_probe(self) -> None:
        with patch.object(launcher.Environment, "get_conda_env", return_value="base"), \
                patch.object(launcher.Environment, "find_conda") as find, \
                patch.object(subprocess, "run") as run:
            self.assertEqual(launcher.Environment.resolve_conda_python("base"), os.path.abspath(sys.executable))
            find.assert_not_called()
            run.assert_not_called()

    def test_discovery_honors_custom_env_dirs_and_base_root(self) -> None:
        base = self.root / "conda-base"
        selected = self.root / "custom-env-dir" / "research"
        for directory in (base, selected):
            (directory / "conda-meta").mkdir(parents=True)
            executable = directory / ("python.exe" if sys.platform in ("win32", "cygwin", "msys") else "bin/python")
            executable.parent.mkdir(exist_ok=True)
            executable.touch()
        response = subprocess.CompletedProcess([], 0, json.dumps({"root_prefix": str(base), "envs": [str(base), str(selected)]}), "")
        with patch.object(launcher.Environment, "get_conda_env", return_value=None), \
                patch.object(launcher.Environment, "find_conda", return_value="conda-test"), \
                patch.object(subprocess, "run", return_value=response) as run:
            for name, directory in (("base", base), ("research", selected)):
                with self.subTest(name=name):
                    expected = directory / ("python.exe" if sys.platform in ("win32", "cygwin", "msys") else "bin/python")
                    self.assertEqual(launcher.Environment.resolve_conda_python(name), str(expected))
            self.assertEqual(run.call_args.args[0], ["conda-test", "info", "--envs", "--json"])
            self.assertEqual(run.call_args.kwargs["timeout"], 15)

    def test_missing_conda_and_query_failure_errors_are_preserved(self) -> None:
        with patch.object(launcher.Environment, "get_conda_env", return_value=None), \
                patch.object(launcher.Environment, "find_conda", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "conda is not in PATH"):
                launcher.Environment.resolve_conda_python("research")
        cases = [
            (subprocess.CompletedProcess([], 3, "", "query failed\nmore detail"), "query failed more detail"),
            (subprocess.CompletedProcess([], 2, "", ""), "conda exited with code 2"),
            (subprocess.CompletedProcess([], 0, "invalid-json", ""), "invalid environment data"),
            (subprocess.CompletedProcess([], 0, "[]", ""), "invalid environment data"),
            (subprocess.CompletedProcess([], 0, "{}", ""), "incomplete environment data"),
        ]
        for response, message in cases:
            with self.subTest(message=message), patch.object(launcher.Environment, "get_conda_env", return_value=None), \
                    patch.object(launcher.Environment, "find_conda", return_value="conda-test"), \
                    patch.object(subprocess, "run", return_value=response), self.assertRaisesRegex(RuntimeError, message):
                launcher.Environment.resolve_conda_python("research")

    def test_missing_ambiguous_invalid_and_pythonless_environment_fail(self) -> None:
        first = self.root / "a/research"
        second = self.root / "b/research"
        for envs, has_meta, message in (([], False, "does not exist"), ([str(first), str(second)], False, "Multiple Conda"),
                                        ([str(first)], False, "is invalid"), ([str(first)], True, "no Python executable")):
            if has_meta:
                (first / "conda-meta").mkdir(parents=True)
            response = subprocess.CompletedProcess([], 0, json.dumps({"root_prefix": str(self.root), "envs": envs}), "")
            with self.subTest(message=message), patch.object(launcher.Environment, "get_conda_env", return_value=None), \
                    patch.object(launcher.Environment, "find_conda", return_value="conda-test"), \
                    patch.object(subprocess, "run", return_value=response), self.assertRaisesRegex(RuntimeError, message):
                launcher.Environment.resolve_conda_python("research")


class LauncherTests(ScratchCase):
    """Protect pass-through arguments, shell policy, stdin support, and exit codes."""

    def test_pause_follows_tool_exit_and_preserves_arguments_and_status(self) -> None:
        script = self.root / "exit probe.py"
        result = self.root / "arguments.json"
        script.write_text(
            "import sys, json\nfrom pathlib import Path\n"
            "def main():\n    Path(sys.argv[1]).write_text(json.dumps(sys.argv[2:]), encoding='utf-8')\n"
            "    raise SystemExit(17)\n", encoding="utf-8",
        )
        args = ["", "with space", "a;b", "--keep-terminal-after-exit"]

        def close_terminal(message: str) -> str:
            self.assertIn("code 17", message)
            self.assertEqual(json.loads(result.read_text(encoding="utf-8")), args)
            return ""

        with (patch.object(dispatcher.Console, "has_interactive_input", return_value=True),
              patch.object(dispatcher.Input, "prompt", side_effect=close_terminal) as prompt):
            self.assertEqual(dispatcher._run_with_terminal_open([str(script), str(result), *args]), 17)
            prompt.assert_called_once()
        reply = subprocess.run(
            [sys.executable, dispatcher.__file__, "--keep-terminal-after-exit", str(script), str(result), *args],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
        )
        self.assertEqual(reply.returncode, 17, reply.stderr)
        self.assertNotIn(b"Press Enter", reply.stdout)

    def test_select_by_displayed_number_or_bare_name_with_arguments(self) -> None:
        config_path = self.root / "launcher-config.yaml"
        config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        config["launcher"]["test"]["enabled"] = True
        config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
        paths = [self.root / rel for rel in (
            "tools/sample.py", "tools/category/sample.py", "test/nested/test-probe.py",
            "extra/category/extra-probe.py",
        )]
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

        args = ["--list", "--help", "--env-info", "--", r"C:\a b\文.txt", 'a"b', ""]
        quote = subprocess.list2cmdline if os.name == "nt" else shlex.join
        self.enterContext(patch.object(launcher, "_get_project_dir", return_value=str(self.root)))
        self.enterContext(patch.object(launcher.Environment, "print_env_info"))
        self.enterContext(patch.object(launcher.ConfigStore, "load", return_value={"additional-paths": ["extra"]}))
        self.enterContext(patch.dict(os.environ))
        for selector, index in (("0", 0), ("1", 1), ("2", 2), ("3", 3),
                                ("test-probe", 2), ("extra-probe.py", 3), ("sample", 0)):
            for interactive in (True, False):
                argv = [] if interactive else [selector, *args]
                answer = quote([selector, *args]) + "\n" if interactive else ""
                if selector == "sample":
                    answer += "1\n"  # Choose the second matching basename.
                with self.subTest(selector=selector, interactive=interactive), \
                        patch.object(sys, "argv", ["run-script.py", *argv]), \
                        patch.object(sys, "stdin", io.StringIO(answer)), \
                        patch.object(launcher, "execute", return_value=17) as execute, \
                        contextlib.redirect_stdout(io.StringIO()) as stdout:
                    self.assertEqual(launcher.main(), 17)
                    self.assertEqual(execute.call_args.args[:2], (str(paths[index]), args))
                    self.assertEqual("multiple scripts match" in stdout.getvalue(), selector == "sample")

    def test_shell_selection_flags_and_exit_codes_are_unchanged(self) -> None:
        response = subprocess.CompletedProcess([], 23)
        with patch.object(launcher.Environment, "find_bash", return_value="selected-bash"), \
                patch.object(launcher.Environment, "find_pwsh", return_value="selected-powershell"), \
                patch.object(subprocess, "run", return_value=response) as run:
            self.assertEqual(launcher.run_sh_script("script.sh", ["a b", ""]), 23)
            self.assertEqual(run.call_args.args[0], ["selected-bash", "script.sh", "a b", ""])
            self.assertEqual(launcher.run_ps1_script("script.ps1", ["a b", ""]), 23)
            self.assertEqual(run.call_args.args[0], ["selected-powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "script.ps1", "a b", ""])

    def test_main_accepts_piped_selection_and_keeps_in_process_python(self) -> None:
        (self.root / "tools/example.py").write_text("import sys\ndef main() -> int:\n    print(repr(sys.argv[1:]))\n    return 19\n", encoding="utf-8")
        stdout = io.StringIO()
        with patch.object(launcher, "_get_project_dir", return_value=str(self.root)), \
                patch.object(launcher.Environment, "resolve_conda_python") as resolve, \
                patch.object(launcher.Environment, "print_env_info") as info, \
                patch.object(sys, "argv", ["run-script.py"]), \
                patch.object(sys, "stdin", io.StringIO("example --env=target-argument value\n")), \
                patch.object(sys, "path", list(sys.path)), patch.object(launcher.ConfigStore, "load", return_value={"conda-environment": "legacy"}), \
                patch.object(subprocess, "run") as run, contextlib.redirect_stdout(stdout):
            self.assertEqual(launcher.main(), 19)
            resolve.assert_not_called()
            info.assert_called_once_with(probe_versions=False, show_elevation=True)
            run.assert_not_called()
        self.assertIn("['--env=target-argument', 'value']", stdout.getvalue())

    def test_direct_tool_gets_current_interpreter_and_arguments(self) -> None:
        script = self.root / "tools/example.py"
        (script.parent / "launcher_test_sibling.py").write_text("STATUS = 29\n", encoding="utf-8")
        self.addCleanup(sys.modules.pop, "launcher_test_sibling", None)
        script.write_text("import sys\nfrom launcher_test_sibling import STATUS\n"
                          "def main():\n    print(sys.executable, repr(sys.argv))\n    return STATUS\n", encoding="utf-8")
        args = ["a b", 'a"b', "", "--env=tool-option"]
        stdout = io.StringIO()
        with patch.object(sys, "argv", ["run-script.py", "--env-info", "example", *args]), patch.object(sys, "path", sys.path.copy()), \
                patch.object(launcher, "_get_project_dir", return_value=str(self.root)), \
                patch.object(launcher.Environment, "print_env_info") as info, contextlib.redirect_stdout(stdout):
            self.assertEqual(launcher.main(), 29)
        self.assertIn(f"{sys.executable} {[str(script), *args]!r}", stdout.getvalue())
        info.assert_called_once_with(probe_versions=True, show_elevation=True)

    def test_default_list_has_no_subprocess_version_probes(self) -> None:
        (self.root / "tools/example.py").touch()
        with patch.object(launcher, "_get_project_dir", return_value=str(self.root)), \
                patch.object(sys, "argv", ["run-script.py", "--list"]), \
                patch.dict(os.environ, {"LAUNCHER_TEST_PATHS": ""}), \
                patch.object(subprocess, "run") as run, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(launcher.main(), 0)
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
